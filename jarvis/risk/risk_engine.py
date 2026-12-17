"""
HM Algo 2.0 — Master Adaptive Risk Management Engine.
Enforces multi-tier portfolio protection:
  - Base Soft Limit: 1 trade per symbol
  - AI-Adaptive Second Trade Gate: 15-condition validation for high-conviction pyramiding
  - Hard Ceiling: Max 2 trades per symbol, Max 3 total concurrent positions
  - Unified 0-100 Portfolio Heat scoring and atomic multi-threaded risk reservation.
"""
import time
import logging
import threading
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional
from jarvis.data.schemas import DecisionObject, AccountSnapshot, PositionSnapshot, MarketContext
from jarvis.data.symbol_registry import resolve as resolve_symbol, get_dollar_risk_per_price_unit
from jarvis.config.paths import mode_scoped_db_path
from jarvis.config.settings import SETTINGS, practice_floor, consistent_floor
from jarvis.risk.account_tier import min_lot_override_pct
from jarvis.risk.position_sizing import PositionSizer
from jarvis.risk.drawdown import DrawdownGuard
from jarvis.risk.exposure import ExposureManager, HARD_MAX_TRADES_PER_SYMBOL, is_forward_test
from jarvis.risk.circuit_breaker import CircuitBreaker
from jarvis.risk.trade_guard import TradeGuard
from jarvis.risk.portfolio_heat import PortfolioHeatEngine, PortfolioHeatResult
from jarvis.risk.loss_cooldown import LossCooldownManager
from jarvis.market.correlations import DynamicCorrelationEngine

logger = logging.getLogger("JARVIS_RiskEngine")

def _normalize_pos_side(pos: Any) -> str:
    raw = getattr(pos, "side", getattr(pos, "type", "BUY"))
    if isinstance(raw, int):
        return "BUY" if raw == 0 else "SELL"
    return str(raw or "BUY").upper()


def loss_cooldown_state_path(mode: str) -> str:
    """Where the loss-streak cooldowns persist for `mode` (tests swap this for a temp file)."""
    from jarvis.config.paths import ensure_data_dir, resolve_db_path
    ensure_data_dir()
    return resolve_db_path(mode_scoped_db_path("jarvis_loss_cooldown.json", mode, False))


class RiskEngine:
    def __init__(
        self,
        max_daily_loss_pct: Optional[float] = None,
        max_drawdown_pct: Optional[float] = None,
        max_open_positions: Optional[int] = None,
        max_symbol_positions: Optional[int] = None,
        max_risk_per_trade_pct: Optional[float] = None,
        max_portfolio_risk_pct: Optional[float] = None,
        is_backtest: bool = False,
        mode: str = "live"
    ):
        self._lock = threading.RLock()
        self.mode = mode
        # config/settings.json is the single source of truth for these limits.
        # They used to be hardcoded here AND declared in that file, and only the
        # hardcoded copy was ever read — so editing the config silently did
        # nothing, and the two drifted apart in the looser direction
        # (max_open_positions declared 2, effective 3). A None default means
        # "take it from the config"; an explicit argument still wins, which is
        # what the backtest engine and the risk tests rely on.
        risk = SETTINGS.risk
        max_daily_loss_pct = risk.max_daily_loss_pct if max_daily_loss_pct is None else max_daily_loss_pct
        max_drawdown_pct = risk.max_drawdown_pct if max_drawdown_pct is None else max_drawdown_pct
        max_open_positions = risk.max_open_positions if max_open_positions is None else max_open_positions
        max_symbol_positions = risk.max_symbol_positions if max_symbol_positions is None else max_symbol_positions
        max_risk_per_trade_pct = risk.max_risk_per_trade_pct if max_risk_per_trade_pct is None else max_risk_per_trade_pct
        max_portfolio_risk_pct = risk.max_portfolio_risk_pct if max_portfolio_risk_pct is None else max_portfolio_risk_pct

        self.max_daily_loss_pct = max_daily_loss_pct
        self.max_drawdown_pct = max_drawdown_pct
        self.max_open_positions = max_open_positions
        self.max_symbol_positions = max_symbol_positions
        self.max_sector_exposure_count = int(getattr(risk, "max_sector_exposure_count", 2) or 2)
        self.correlation_scaling_enabled = bool(getattr(risk, "correlation_scaling_enabled", True))
        self.correlation_scaling_floor = float(getattr(risk, "correlation_scaling_floor", 0.40) or 0.40)
        self.breakeven_clears_correlation = bool(getattr(risk, "breakeven_clears_correlation", True))
        self.max_risk_per_trade_pct = max_risk_per_trade_pct
        self.max_portfolio_risk_pct = max_portfolio_risk_pct
        self.recovery_channel_enabled = bool(getattr(risk, "recovery_channel_enabled", False))
        self.recovery_risk_pct = float(getattr(risk, "recovery_risk_pct", 0.5) or 0.5)
        self.recovery_max_daily_loss_pct = float(getattr(risk, "recovery_max_daily_loss_pct", 6.5) or 6.5)
        self.recovery_max_attempts_per_day = int(getattr(risk, "recovery_max_attempts_per_day", 1) or 1)
        self._recovery_day = ""
        self._recovery_attempts = 0
        # Persistence is scoped to the execution mode. Paper measures equity on a
        # 10000.0 base while live may hold a few hundred dollars, so a shared file
        # let a paper peak become the live account's peak — and `peak_equity` only
        # ever moves up, so live then refused every trade as a >90% drawdown.
        # See jarvis.config.paths.mode_scoped_db_path.
        self.drawdown_guard = DrawdownGuard(
            max_daily_loss_pct, max_drawdown_pct,
            db_path=mode_scoped_db_path("jarvis_drawdown_state.db", mode, is_backtest),
            max_weekly_loss_pct=float(getattr(risk, "max_weekly_loss_pct", 10.0) or 10.0),
            lookback_days=int(getattr(risk, "drawdown_lookback_days", 0) or 0),
        )
        self.exposure_manager = ExposureManager(
            max_open_positions=max_open_positions,
            max_symbol_positions=max_symbol_positions,
            max_portfolio_risk_pct=max_portfolio_risk_pct
        )
        self.portfolio_heat_engine = PortfolioHeatEngine(
            max_portfolio_risk_pct=max_portfolio_risk_pct,
            max_daily_loss_pct=max_daily_loss_pct,
            max_open_positions=max_open_positions
        )
        self.circuit_breaker = CircuitBreaker(
            db_path=mode_scoped_db_path("jarvis_circuit_state.db", mode, is_backtest)
        )
        # Injectable clock so a backtest can advance on BAR time instead of wall
        # time (see CircuitBreaker.set_clock). Risk reservations (below) expire on
        # a real-time TTL; in a backtest that made portfolio-heat gating depend on
        # machine speed, so it must use the same injected clock.
        self._now = time.time
        self.position_sizer = PositionSizer()
        self.trade_guard = TradeGuard()
        # Loss-streak cooldowns persist per mode (a restart used to clear them); backtests never persist.
        self.loss_cooldown = LossCooldownManager(
            drawdown_guard=self.drawdown_guard,
            state_path=None if is_backtest else loss_cooldown_state_path(mode))
        self.correlation_engine = DynamicCorrelationEngine()

        # Atomic Risk Reservation table: {symbol: (reserved_usd, expiry_time)}
        self._reserved_risk: Dict[str, tuple] = {}
        self._reserved_lock = threading.Lock()

    def set_clock(self, clock) -> None:
        """Inject the time source used for pauses and reservation TTLs.

        Backtests pass bar time; with no caller it stays the real wall clock, so
        live behaviour is unchanged.
        """
        self._now = clock if clock is not None else time.time
        self.circuit_breaker.set_clock(clock)
        # The daily-loss cap rolls over on the guard's "today"; without bar time a
        # backtest stayed on one wall-clock day and halted for good after one bad day.
        self.drawdown_guard.set_clock(
            None if clock is None else (lambda: datetime.fromtimestamp(clock(), timezone.utc))
        )

    # ─── Atomic Risk Reservation (Thread-Safe Execution) ───────────────────────

    def reserve_risk(self, symbol: str, risk_usd: float, ttl_sec: float = 15.0) -> bool:
        """Atomically reserves monetary risk capacity before placing order to prevent race conditions."""
        canon = resolve_symbol(symbol).canonical
        with self._reserved_lock:
            now = self._now()
            self._prune_expired_reservations(now)
            self._reserved_risk[canon] = (risk_usd, now + ttl_sec)
            return True

    def release_risk(self, symbol: str):
        """Releases reserved risk if order execution fails or is cancelled."""
        canon = resolve_symbol(symbol).canonical
        with self._reserved_lock:
            self._reserved_risk.pop(canon, None)

    def commit_risk(self, symbol: str):
        """The order filled: keep its reservation until the broker sync (every second) lists the position,
        so an order on another symbol in between still counts it. Two seconds, then it expires."""
        canon = resolve_symbol(symbol).canonical
        with self._reserved_lock:
            if canon in self._reserved_risk:
                self._reserved_risk[canon] = (self._reserved_risk[canon][0], self._now() + 2.0)

    def get_total_reserved_risk_usd(self) -> float:
        """Returns total unexpired reserved monetary risk across pending orders."""
        with self._reserved_lock:
            now = self._now()
            self._prune_expired_reservations(now)
            return sum(r[0] for r in self._reserved_risk.values())

    def _prune_expired_reservations(self, now: float):
        expired = [k for k, v in self._reserved_risk.items() if now > v[1]]
        for k in expired:
            self._reserved_risk.pop(k, None)

    # ─── 15-Condition Adaptive Second-Trade Validation ─────────────────────────

    def _validate_adaptive_second_trade(
        self,
        decision: DecisionObject,
        account: AccountSnapshot,
        positions: List[PositionSnapshot],
        context: Optional[MarketContext] = None,
        current_spread_pips: float = 2.0,
        max_allowed_spread_pips: float = 35.0,
        heat_res: Optional[PortfolioHeatResult] = None
    ) -> Dict[str, Any]:
        """
        Evaluates all 15 institutional conditions required to authorize a 2nd trade on the same symbol.
        """
        breaches = []
        symbol = decision.symbol
        canon = resolve_symbol(symbol).canonical
        existing_sym_positions = [p for p in positions if resolve_symbol(p.symbol).canonical == canon]

        # Condition 1: High Calibrated Win Probability (>= 60.0%)
        min_adaptive_prob = 0.60
        if decision.model_confidence < min_adaptive_prob:
            breaches.append(f"ADAPTIVE_GATE_1: Calibrated win probability ({decision.model_confidence*100:.1f}%) below adaptive threshold ({min_adaptive_prob*100:.1f}%).")

        # Condition 2: Positive Expected Value
        if decision.expected_value <= 0.0:
            breaches.append(f"ADAPTIVE_GATE_2: Expected Value (${decision.expected_value:.2f}) must be strictly positive.")

        # Condition 3: Risk / Reward Ratio >= 1.50
        # The TP is rewritten to the calibrated live target at dispatch; judge that one.
        from jarvis.backtesting.exit_geometry import live_target_r
        _rr = live_target_r(decision.symbol) or decision.risk_reward_ratio
        if _rr < 1.50:
            breaches.append(f"ADAPTIVE_GATE_3: Risk/Reward ratio (1:{_rr:.2f}) below 1:1.50 minimum.")

        # Condition 4: Market Regime Supports Setup
        regime = decision.regime
        if regime and hasattr(regime, "primary_regime"):
            r_val = getattr(regime.primary_regime, "value", str(regime.primary_regime)).upper()
            if "VOLATILITY" in r_val or "EVENT_RISK" in r_val:
                breaches.append(f"ADAPTIVE_GATE_4: Market regime '{r_val}' is too volatile for same-symbol scaling.")
            if getattr(regime, "confidence", 1.0) < 0.60:
                breaches.append(f"ADAPTIVE_GATE_4: Regime classification confidence ({regime.confidence*100:.1f}%) is below 60%.")

        # Condition 5: Multi-Timeframe Structure Confirms Direction
        if context and hasattr(context, "structure") and context.structure.bias != "NEUTRAL":
            expected_struct_bias = "BULLISH" if decision.bias == "BUY" else "BEARISH"
            if context.structure.bias != expected_struct_bias:
                breaches.append(f"ADAPTIVE_GATE_5: Higher timeframe structure ({context.structure.bias}) conflicts with trade bias ({decision.bias}).")

        # Condition 6: Momentum & Trend Score Alignment
        if context and hasattr(context, "momentum"):
            trend_score = getattr(context.momentum, "trend_score", 0.0)
            if decision.bias == "BUY" and trend_score < 0:
                breaches.append(f"ADAPTIVE_GATE_6: Momentum trend score ({trend_score:.1f}) is negative for BUY setup.")
            elif decision.bias == "SELL" and trend_score > 0:
                breaches.append(f"ADAPTIVE_GATE_6: Momentum trend score ({trend_score:.1f}) is positive for SELL setup.")

        # Condition 7: Anti-Averaging Down Guard
        # NOTE (dead-code cleanup): this guard was previously documented as allowing an adverse
        # excursion of "up to 0.30R", and a 0.30R dollar figure was computed here — but that
        # value was never used. The *enforced* threshold is the fixed dollar rule
        # `max(2.0, account.equity * 0.005)` below. The dead 0.30R calculation has been removed;
        # the enforced threshold was deliberately left unchanged. The comment/behaviour mismatch
        # is reported rather than silently "fixed".
        for p in existing_sym_positions:
            p_side = _normalize_pos_side(p)
            if (p_side == "BUY" and decision.bias == "BUY") or (p_side == "SELL" and decision.bias == "SELL"):
                # Allow pyramiding unless the existing position is deeply in drawdown.
                # Enforced rule: block once unrealised loss exceeds -$2 or -0.5% of equity.
                max_dd_dollars = max(2.0, account.equity * 0.005)
                if p.profit < -max_dd_dollars:
                    breaches.append(
                        f"ADAPTIVE_GATE_7_ANTI_AVERAGING_DOWN: Existing #{p.ticket} {p.symbol} position is deeply in drawdown (${p.profit:.2f} > ${max_dd_dollars:.2f} limit). "
                        f"Adding to losing position is strictly prohibited."
                    )

        # Condition 8: Portfolio Risk Budget Capacity
        from jarvis.data.symbol_registry import get_dollar_risk_per_price_unit
        dollar_per_unit = get_dollar_risk_per_price_unit(symbol)
        risk_dist = abs(decision.entry_price - decision.stop_loss)
        est_new_risk_usd = 0.01 * dollar_per_unit * risk_dist
        open_risk_usd = self.exposure_manager.calculate_portfolio_monetary_risk(positions, account)
        total_projected_risk_usd = open_risk_usd + self.get_total_reserved_risk_usd() + est_new_risk_usd
        if account.equity > 0:
            proj_risk_pct = (total_projected_risk_usd / account.equity) * 100.0
            effective_portfolio_risk_cap = self.max_portfolio_risk_pct
            max_acceptable_dollar_risk = float('inf')
            if account.equity < 250.0:
                effective_portfolio_risk_cap = max(self.max_portfolio_risk_pct, 16.0)
                max_acceptable_dollar_risk = 35.0
            elif account.equity < 500.0:
                effective_portfolio_risk_cap = max(self.max_portfolio_risk_pct, 12.0)
                max_acceptable_dollar_risk = 45.0
            elif account.equity < 1000.0:
                effective_portfolio_risk_cap = max(self.max_portfolio_risk_pct, 8.0)
                max_acceptable_dollar_risk = 60.0

            if proj_risk_pct > effective_portfolio_risk_cap and total_projected_risk_usd > max_acceptable_dollar_risk:
                breaches.append(f"ADAPTIVE_GATE_8: Projected portfolio risk ({proj_risk_pct:.2f}% / ${total_projected_risk_usd:.2f}) exceeds budget ({effective_portfolio_risk_cap:.1f}% / ${max_acceptable_dollar_risk:.2f}).")

        # Condition 9: Margin Utilization Safe
        if account.equity > 0:
            margin_pct = (account.margin / account.equity) * 100.0
            if margin_pct >= 40.0:
                breaches.append(f"ADAPTIVE_GATE_9: Margin utilization ({margin_pct:.1f}%) is at or above 40% threshold.")

        # Condition 10: Daily Drawdown Safe
        dd_check = self.drawdown_guard.check_limits(account.equity, account.balance)
        if not dd_check.get("passed"):
            breaches.append(f"ADAPTIVE_GATE_10: Daily drawdown guard breached: {dd_check.get('breaches')}")

        # Condition 11: Portfolio Heat Safe — softened thresholds (was 70/85, now 75/85)
        if heat_res:
            if heat_res.score >= 85.0:
                breaches.append(f"ADAPTIVE_GATE_11: Extreme portfolio heat ({heat_res.score:.1f}/100). Same-symbol scaling blocked.")
            elif heat_res.score >= 75.0 and decision.model_confidence < 0.72:
                breaches.append(f"ADAPTIVE_GATE_11: High portfolio heat ({heat_res.score:.1f}/100) requires >=72% win probability (got {decision.model_confidence*100:.1f}%).")

        # Condition 12: Currency & Asset Concentration Safe
        curr_check = self.exposure_manager.check_currency_directional_exposure(symbol, decision.bias, positions)
        if not curr_check.get("passed"):
            breaches.extend([f"ADAPTIVE_GATE_12: {b}" for b in curr_check.get("breaches", [])])

        # Condition 13: Volatility & Spread Acceptable
        if current_spread_pips > max_allowed_spread_pips:
            breaches.append(f"ADAPTIVE_GATE_13: Current spread ({current_spread_pips} pips) exceeds allowed ({max_allowed_spread_pips} pips).")

        # Condition 14: Liquidity & Session Active
        if context and hasattr(context, "session"):
            if not getattr(context.session, "is_prime_session", True) and decision.adversarial_penalty > 15.0:
                breaches.append(f"ADAPTIVE_GATE_14: Off-hours session with elevated adversarial penalty (-{decision.adversarial_penalty:.1f} pts).")

        # Condition 15: Valid Independent Entry Geometry — softened to 0.15R (was 0.25R) to allow tighter pyramiding in trends
        for p in existing_sym_positions:
            price_diff = abs(decision.entry_price - p.open_price)
            if price_diff < (risk_dist * 0.15):
                breaches.append(f"ADAPTIVE_GATE_15: New entry price ({decision.entry_price}) is too close to existing entry #{p.ticket} ({p.open_price}). Requires independent structural level.")

        return {
            "passed": len(breaches) == 0,
            "breaches": breaches
        }

    # ─── Master Authorization Pipeline ─────────────────────────────────────────

    def authorize_execution(
        self,
        decision: DecisionObject,
        account: AccountSnapshot,
        positions: List[PositionSnapshot],
        symbol_info: Dict[str, Any],
        current_spread_pips: float = 2.0,
        max_allowed_spread_pips: float = 35.0,
        **kwargs
    ) -> Dict[str, Any]:
        """Master Authorization Pipeline (see ``_authorize_execution_impl``).

        Records each refusal reason and the sizing multipliers on the decision's
        GateTrace when one rides on it; decisions without a trace are unaffected.
        """
        t0 = time.perf_counter()
        res = self._authorize_execution_impl(
            decision, account, positions, symbol_info,
            current_spread_pips=current_spread_pips,
            max_allowed_spread_pips=max_allowed_spread_pips, **kwargs)
        try:
            from jarvis.observability.decision_journal import trace_of
            trace = trace_of(decision)
            if trace is not None:
                ms = (time.perf_counter() - t0) * 1000.0
                if res.get("authorized"):
                    for name, mult in (res.get("size_factors") or {}).items():
                        if mult is not None and float(mult) < 1.0:
                            trace.add(f"SIZE_{name.upper()}", "SCALE", value=round(float(mult), 3))
                else:
                    for reason in res.get("reasons") or ["Risk constraints"]:
                        trace.reject(gate_for_reason(str(reason)), str(reason), ms=ms)
        except Exception:  # telemetry never reaches the trading path
            pass
        return res

    def authorize_forward_test(self, symbol: str, side: str, entry: float, sl: float, lots: float,
                               account: AccountSnapshot, positions: List[PositionSnapshot],
                               symbol_info: Optional[Dict[str, Any]] = None,
                               strategy: str = "", trace: Any = None, style: str = "",
                               margin_needed: Optional[float] = None) -> Dict[str, Any]:
        """Hard risk gates for a forward-test entry (2026-11-25: they used to send unchecked).

        Same components as ``authorize_execution`` -- circuit breaker, drawdown guard,
        per-symbol cap (forward-test positions included), portfolio budget / margin with
        THIS order's risk, portfolio heat, quarantine -- but not the deployment gate or
        the sizing multipliers: forward tests are research experiments with their own sizing.
        """
        from jarvis.risk.exposure import HARD_MAX_TRADES_PER_SYMBOL, MAX_MARGIN_UTILIZATION_PCT
        reasons: List[str] = []

        def _gate(name: str, failed: List[str]) -> None:
            if trace is not None:
                if failed:
                    for r in failed:
                        trace.reject(name, r)
                else:
                    trace.add(name, "PASS")
            reasons.extend(failed)

        with self._lock:
            cb = self.circuit_breaker.check_status()
            _gate("CIRCUIT_BREAKER", [f"Circuit Breaker active: {cb.get('reason')}"] if cb.get("active") else [])
            dd = self.drawdown_guard.check_limits(account.equity, account.balance)
            _gate("DRAWDOWN_GUARD", [] if dd.get("passed") else list(dd.get("breaches") or ["drawdown limit"]))
            canon = resolve_symbol(symbol).canonical
            n_sym = sum(1 for p in positions if resolve_symbol(getattr(p, "symbol", "")).canonical == canon)
            _gate("HARD_SYMBOL_LIMIT", [f"HARD_SYMBOL_LIMIT: {symbol} already has {n_sym} position(s) incl. forward tests "
                                        f"(limit {HARD_MAX_TRADES_PER_SYMBOL})."] if n_sym >= HARD_MAX_TRADES_PER_SYMBOL else [])
            incoming = abs(float(entry) - float(sl)) * float(lots) * get_dollar_risk_per_price_unit(symbol, symbol_info)
            _budget_left = self.drawdown_guard.daily_budget_breach(float(getattr(account, "equity", 0.0) or 0.0), incoming)
            _gate("DAILY_LOSS_BUDGET", [_budget_left] if _budget_left else [])
            exp = self.exposure_manager.check_exposure(symbol=symbol, positions=positions, account=account,
                                                       is_second_trade_approved=True, incoming_risk_usd=incoming)
            _gate("PORTFOLIO_RISK_BUDGET", [b for b in exp.get("breaches", [])
                                            if b.startswith(("Portfolio Risk Budget", "High Margin", "Max Notional"))])
            # The executor's per-order ceilings (execution_engine): a broker-minimum lot may use the
            # min-lot allowance, any larger size must fit the per-trade target.
            equity = float(getattr(account, "equity", 0.0) or 0.0)
            if float(lots) <= float((symbol_info or {}).get("volume_min") or 0.01) + 1e-9:
                from jarvis.risk.account_tier import min_lot_risk_cap
                cap_usd, cap_pct = min_lot_risk_cap(equity, canon, style)
                budget = min(cap_usd, equity * cap_pct / 100.0)
            else:
                budget = equity * float(self.max_risk_per_trade_pct) / 100.0
            _gate("RISK_CEILING", [f"RISK_CEILING: risk ${incoming:.2f} is over the ${budget:.2f} per-order ceiling "
                                   f"({lots} lots on {symbol})."] if incoming > budget * 1.01 + 0.01 else [])
            if margin_needed is not None and equity > 0:
                used = (float(getattr(account, "margin", 0.0) or 0.0) + float(margin_needed)) / equity * 100.0
                _gate("MARGIN_AFTER_ORDER", [f"MARGIN_AFTER_ORDER: margin after this order {used:.1f}% of equity "
                                             f"(limit {MAX_MARGIN_UTILIZATION_PCT:.0f}%)."]
                      if used > MAX_MARGIN_UTILIZATION_PCT else [])
            open_risk = self.exposure_manager.calculate_portfolio_monetary_risk(positions, account) + self.get_total_reserved_risk_usd()
            heat = self.portfolio_heat_engine.calculate_heat(account=account, positions=positions,
                                                             open_monetary_risk_usd=open_risk)
            _gate("PORTFOLIO_HEAT", [] if heat.allow_new_risk else
                  [f"PORTFOLIO_HEAT_BLOCK: Portfolio Heat is {heat.score:.1f}/100 (EXTREME)."])
            q: List[str] = []
            if strategy:
                try:
                    from jarvis.execution.strategy_quarantine import is_quarantined, ledger_modes
                    if any(is_quarantined(canon, strategy, execution_mode=m) for m in ledger_modes(self.mode)):
                        q = [f"STRATEGY_QUARANTINE: {canon} {strategy}"]
                except Exception as exc:  # fail closed: an unreadable quarantine ledger is not a pass
                    logger.error("Strategy quarantine check failed for %s %s: %s", canon, strategy, exc)
                    q = [f"STRATEGY_QUARANTINE_UNAVAILABLE: {canon} {strategy} ({type(exc).__name__})"]
            _gate("STRATEGY_QUARANTINE", q)
        return {"authorized": not reasons, "lots": float(lots) if not reasons else 0.0, "reasons": reasons}

    def _authorize_execution_impl(
        self,
        decision: DecisionObject,
        account: AccountSnapshot,
        positions: List[PositionSnapshot],
        symbol_info: Dict[str, Any],
        current_spread_pips: float = 2.0,
        max_allowed_spread_pips: float = 35.0,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Master Authorization Pipeline.
        Evaluates Circuit Breaker, Drawdown, Exposure, Quality Guard, Heat, and Adaptive 2nd Trade conditions.
        """
        if "spread_pips" in kwargs:
            current_spread_pips = float(kwargs["spread_pips"])
        context: Optional[MarketContext] = kwargs.get("context")
        # Entry-selection authority: None => read the legacy decision verdict;
        # True/False => the calibrated entry policy already decided.
        entry_authorized_override: Optional[bool] = kwargs.get("entry_authorized_override")

        with self._lock:
            rejection_reasons = []
            symbol = decision.symbol
            canon = resolve_symbol(symbol).canonical

            # Count active positions on this symbol (including canonical aliases)
            existing_sym_positions = [
                p for p in positions if resolve_symbol(p.symbol).canonical == canon and not is_forward_test(p)
            ]
            symbol_count = len(existing_sym_positions)
            
            # Count pending orders on this symbol to prevent duplicate order stacking
            pending_orders = kwargs.get("pending_orders", [])
            pending_count = len([
                o for o in pending_orders
                if resolve_symbol(o.get("symbol", "")).canonical == canon and not is_forward_test(o)
            ])
            total_symbol_exposure = symbol_count + pending_count
            is_second_trade = total_symbol_exposure == 1
            is_over_hard_limit = total_symbol_exposure >= HARD_MAX_TRADES_PER_SYMBOL
            if is_over_hard_limit:
                rejection_reasons.append(
                    f"HARD_SYMBOL_LIMIT: Symbol {symbol} already has {symbol_count} position(s) "
                    f"and {pending_count} pending order(s) (limit {HARD_MAX_TRADES_PER_SYMBOL})."
                )

            # 0. Deployment bar: only symbols with validated out-of-sample expectancy trade live.
            from jarvis.backtesting.exit_geometry import deployment_refusal
            # Judged per style: the evidence is per symbol x style (exit_geometry.deployment_refusal).
            _deploy = deployment_refusal(symbol, getattr(decision, "trade_style", None))
            if _deploy:
                rejection_reasons.append(_deploy)

            # 1. Circuit Breaker & Consecutive Loss Cooldown status (Global + Per-Symbol / Per-Regime)
            cb = self.circuit_breaker.check_status()
            if cb.get("active"):
                rejection_reasons.append(f"Circuit Breaker active: {cb.get('reason')} (Cooldown: {cb.get('remaining_cooldown_sec', 0)}s)")
            if self.circuit_breaker.is_symbol_paused(symbol):
                rejection_reasons.append(f"Symbol {symbol} is temporarily paused due to recent consecutive losses.")
            if decision.regime and hasattr(decision.regime, "primary_regime") and self.circuit_breaker.is_regime_paused(decision.regime.primary_regime.value):
                rejection_reasons.append(f"Regime {decision.regime.primary_regime.value} is temporarily paused due to consecutive losses.")
            should_skip, skip_reason = self.loss_cooldown.should_skip_trade(symbol)
            if should_skip:
                rejection_reasons.append(f"LOSS_COOLDOWN: {skip_reason}")

            # 2. Drawdown & Daily Loss limits
            # The recovery channel is opt-in and off by default. It may waive a
            # daily-loss halt only for a perfect setup, never a portfolio DD halt.
            recovery_candidate = (
                self.recovery_channel_enabled
                and self._is_perfect_recovery_setup(decision)
            )
            dd = self.drawdown_guard.check_limits(
                account.equity,
                account.balance,
                allow_recovery=recovery_candidate,
                recovery_max_pct=self.recovery_max_daily_loss_pct,
            )
            recovery_mode = bool(
                recovery_candidate
                and dd.get("passed")
                and float(dd.get("daily_loss_pct", 0.0) or 0.0) >= self.max_daily_loss_pct
                and float(dd.get("daily_loss_pct", 0.0) or 0.0) <= self.recovery_max_daily_loss_pct + 1e-9
                and float(dd.get("total_dd_pct", 0.0) or 0.0) < self.max_drawdown_pct
            )
            if not dd.get("passed"):
                rejection_reasons.extend(dd.get("breaches", []))
            elif recovery_mode and not self._can_take_recovery_attempt():
                rejection_reasons.append(
                    "RECOVERY_CHANNEL: daily attempt limit already used "
                    f"({self.recovery_max_attempts_per_day}/day)."
                )

            # 3. Portfolio Heat Evaluation
            open_monetary_risk = self.exposure_manager.calculate_portfolio_monetary_risk(positions, account) + self.get_total_reserved_risk_usd()
            heat_res = self.portfolio_heat_engine.calculate_heat(
                account=account,
                positions=positions,
                open_monetary_risk_usd=open_monetary_risk
            )
            # Patch 3.4: Minimum-Lot (0.01) Portfolio Heat Allowance for Gold at $4,151/oz
            # Allowing up to 3.5% portfolio heat / 92.0 score when decision.lot_size <= sym_min_lot (0.01)
            # prevents check_portfolio_heat from rejecting minimum-lot Gold entries.
            is_gold_symbol = any(k in symbol.upper() for k in ["XAU", "GOLD"])
            sym_min_lot = symbol_info.get("volume_min", 0.01) if symbol_info else 0.01
            lot_val = float(getattr(decision, "lot_size", 0.0) or 0.0)
            is_min_lot = (0.0 < lot_val <= (sym_min_lot + 1e-4)) or (
                lot_val == 0.0 and float(getattr(account, "equity", 0.0) or 0.0) < 2500.0
            )
            if not heat_res.allow_new_risk:
                if is_gold_symbol and is_min_lot and heat_res.score < 92.0:
                    logger.info(
                        f"✨ MIN_LOT GOLD HEAT ALLOWANCE: Portfolio Heat {heat_res.score:.1f}/100 "
                        f"permitted for {sym_min_lot} minimum-lot Gold entry at $4,151/oz."
                    )
                else:
                    rejection_reasons.append(f"PORTFOLIO_HEAT_BLOCK: Portfolio Heat is {heat_res.score:.1f}/100 (EXTREME). All new risk blocked.")

            # 4. Hard Same-Symbol & Portfolio Position Limits
            # (Same condition already refused above as HARD_SYMBOL_LIMIT; not appended twice.)

            # 5. Adaptive Second-Trade 15-Point Validation
            is_second_trade_approved = False
            if is_second_trade and not is_over_hard_limit:
                adaptive_check = self._validate_adaptive_second_trade(
                    decision=decision,
                    account=account,
                    positions=positions,
                    context=context,
                    current_spread_pips=current_spread_pips,
                    max_allowed_spread_pips=max_allowed_spread_pips,
                    heat_res=heat_res
                )
                if not adaptive_check.get("passed"):
                    rejection_reasons.extend(adaptive_check.get("breaches", []))
                else:
                    is_second_trade_approved = True
                    logger.info(f"✨ ADAPTIVE 2ND TRADE APPROVED for {symbol}: All 15 quality/risk conditions passed.")

            # 6. Portfolio Exposure & Margin limits
            exp = self.exposure_manager.check_exposure(
                symbol=symbol,
                positions=positions,
                account=account,
                is_second_trade_approved=is_second_trade_approved,
                trade_style=str(getattr(decision, "trade_style", "") or ""),
            )
            if not exp.get("passed"):
                rejection_reasons.extend(exp.get("breaches", []))

            # 6b. A correlated group (metals, crypto, indices) and a currency are one bet each, for a
            # first order too: this ran only inside the second-trade check above, so a first ETH long
            # beside an open BTC long never met it.
            if not is_second_trade:
                _conc = self.exposure_manager.check_currency_directional_exposure(symbol, decision.bias, positions)
                rejection_reasons.extend(f"CONCENTRATION: {b}" for b in _conc.get("breaches", []))

            # 7. Pre-Execution Geometry & Gate validation
            guard = self.trade_guard.validate_pre_execution(
                decision, account, positions, max_allowed_spread_pips, current_spread_pips,
                entry_authorized_override=entry_authorized_override,
            )
            if not guard.get("passed"):
                rejection_reasons.extend(guard.get("reasons", []))

            # 7b. Off-Hours Single-Trade Quality Floor (e.g. SYDNEY_PACIFIC dead zone)
            # Prevents low-confidence (<50%) or heavily penalised counter-trend FX/CFD
            # entries (e.g. USDJPY conf=0.30, SOLUSD TREND_BULL SELL) from riding overrides.
            if context is not None and hasattr(context, "session"):
                _sess = getattr(context, "session", None)
                _is_prime_sess = getattr(_sess, "is_prime_session", True)
                _is_crypto_sym = (
                    getattr(resolve_symbol(symbol), "asset_class", "").upper() == "CRYPTO"
                    or any(k in symbol.upper() for k in ("BTC", "ETH", "SOL"))
                )
                if isinstance(_is_prime_sess, bool) and not _is_prime_sess:
                    _conf_v = float(getattr(decision, "model_confidence", 0.0) or 0.0)
                    _adv_v = float(getattr(decision, "adversarial_penalty", 0.0) or 0.0)
                    _min_off_conf = consistent_floor(decision, practice_floor(
                        self.mode, getattr(decision, "risk_reward_ratio", 0.0), 0.50))
                    if (not _is_crypto_sym or _adv_v > 32.0) and _conf_v < _min_off_conf:
                        rejection_reasons.append(
                            f"OFF_HOURS_QUALITY_GATE: Off-session {symbol} confidence "
                            f"({_conf_v*100:.1f}%) below {_min_off_conf*100:.0f}% floor."
                        )
                    elif _adv_v > 32.0 and _conf_v < 0.62:
                        rejection_reasons.append(
                            f"OFF_HOURS_ADVERSARIAL_GATE: Off-session adversarial penalty "
                            f"(-{_adv_v:.1f} pts) requires >=62% confidence (got {_conf_v*100:.1f}%)."
                        )

            # 8. Cross-Asset Directional Correlation check with Dynamic Risk Sizing
            target_side = getattr(decision, "bias", "BUY").upper()
            corr_scaling_factor = 1.0
            for pos in positions:
                if resolve_symbol(pos.symbol).canonical == canon:
                    continue  # Same-symbol is governed by adaptive same-symbol validator
                pos_side = _normalize_pos_side(pos)
                corr = self.correlation_engine.get_correlation(symbol, pos.symbol)
                # Directional correlation: same direction with positive corr OR opposite direction with negative corr
                same_direction = (target_side == pos_side)
                directional_heat = corr if same_direction else -corr

                # Break-Even Risk Clearance: If existing position is already risk-free, downside risk is mathematically $0.
                pos_open_px = float(getattr(pos, "price_open", 0.0) or getattr(pos, "open_price", 0.0) or 0.0)
                pos_sl = float(getattr(pos, "sl", 0.0) or 0.0)
                pos_side_upper = str(pos_side).upper()
                is_be_secured = False
                if pos_open_px > 0 and pos_sl > 0:
                    if pos_side_upper in ("BUY", "LONG", "0") and pos_sl >= pos_open_px:
                        is_be_secured = True
                    elif pos_side_upper in ("SELL", "SHORT", "1") and pos_sl <= pos_open_px:
                        is_be_secured = True
                if is_be_secured and self.breakeven_clears_correlation:
                    logger.info(
                        "CORRELATION_GATE: Existing %s position %s has SL secured at BE (open=%.4f, sl=%.4f); exempt from correlation penalty.",
                        pos.symbol, pos_side, pos_open_px, pos_sl
                    )
                    continue

                if directional_heat > 0.70:
                    incoming_sym_spec = resolve_symbol(symbol)
                    incoming_asset_class = getattr(incoming_sym_spec, "asset_class", "UNKNOWN")
                    sector_count = sum(
                        1 for p in positions
                        if getattr(resolve_symbol(p.symbol), "asset_class", "") == incoming_asset_class
                    )
                    max_sec_limit = getattr(self, "max_sector_exposure_count", 2)
                    is_market_anchor = any(k in str(symbol).upper() for k in ["BTC", "ETH", "XAU", "GOLD"])

                    if self.correlation_scaling_enabled and (sector_count < max_sec_limit or is_market_anchor):
                        # Dynamic Correlation Sizing: Proportional lot scale down instead of fatal rejection
                        scale_f = max(self.correlation_scaling_floor, 1.0 - (directional_heat - 0.70) * 1.5)
                        corr_scaling_factor = min(corr_scaling_factor, scale_f)
                        logger.info(
                            "CORRELATION_SCALING: Correlated exposure (%.2f) between %s and %s. "
                            "Sector count %d/%d permits entry with sizing scaled to %.2fx.",
                            directional_heat, symbol, pos.symbol, sector_count, max_sec_limit, scale_f
                        )
                    else:
                        rejection_reasons.append(
                            f"CORRELATION_GATE: Excessive correlated directional exposure ({directional_heat:.2f}) "
                            f"between incoming {target_side} {symbol} and existing {pos_side} {pos.symbol} (sector cap {sector_count}/{max_sec_limit} reached)."
                        )

            if rejection_reasons:
                return {
                    "authorized": False,
                    "lots": 0.0,
                    "reasons": rejection_reasons,
                    "heat_score": heat_res.score,
                    "heat_zone": heat_res.zone
                }

            # Volatility ratio: realised ATR vs the symbol's own typical ATR — the same
            # normalisation dynamic_levels uses. Drives volatility-targeted sizing in
            # PositionSizer. No caller passed this before, so it silently defaulted to
            # 1.0 and the volatility adjustment never did anything.
            atr_ratio = 1.0
            if context is not None:
                try:
                    _vol = getattr(context, "volatility", None)
                    _atr = float(getattr(_vol, "atr", 0.0) or 0.0)
                    _price = float(getattr(context, "current_price", 0.0) or 0.0)
                    _typ = float(getattr(resolve_symbol(decision.symbol), "typical_atr_pct", 0.0) or 0.0)
                    if _atr > 0 and _price > 0 and _typ > 0:
                        atr_ratio = min(3.0, max(0.33, (_atr / _price) * 100.0 / _typ))
                    if hasattr(_vol, "volatility_ratio") and _vol.volatility_ratio > 0:
                        atr_ratio = min(3.0, max(atr_ratio, float(_vol.volatility_ratio)))
                except Exception:
                    atr_ratio = 1.0

            # 8b. Drawdown Tier Multiplier — graduated sizing reduction.
            # The drawdown guard now returns a minimum of 0.15 (micro) or 0.25
            # (standard) instead of 0.0.  Daily-loss and max-drawdown circuit
            # breakers in step 2 already provide hard halts at their configured
            # limits; the tier multiplier only scales down position sizes.
            dd_risk_mult = self.drawdown_guard.get_risk_multiplier(account.equity)
            daily_risk_mult = float(
                self.drawdown_guard.get_daily_risk_multiplier(account.equity)
            )
            if dd_risk_mult < 0.50:
                logger.warning(
                    "DRAWDOWN_TIER_WARNING: Drawdown tier multiplier is %.2f. "
                    "Position sizing severely reduced (peak=%.2f, equity=%.2f).",
                    dd_risk_mult, self.drawdown_guard.peak_equity, account.equity,
                )
            if daily_risk_mult < 1.0:
                logger.warning(
                    "DAILY_LOSS_TIER: day is down %.2f%% (start=%.2f, equity=%.2f); "
                    "risk multiplier %.2f.",
                    float(dd.get("daily_loss_pct", 0.0) or 0.0),
                    self.drawdown_guard.daily_start_equity, account.equity,
                    daily_risk_mult,
                )

            # 9. Dynamic Position Sizing with Heat, Drawdown Tier, Streak Deleveraging & 2nd Position Scaling
            sample_size = getattr(decision, "pattern_sample_size", 0)
            streak_mult = self.circuit_breaker.get_streak_risk_multiplier() if hasattr(self, "circuit_breaker") else 1.0
            if streak_mult < 1.0:
                logger.info(
                    "STREAK_DELEVERAGING: Consecutive losses = %d; scaling position size to %.2fx.",
                    self.circuit_breaker.consecutive_losses, streak_mult
                )
            # The recovery channel trades through a daily-loss halt under its own hard cap (step below),
            # so the daily tier's 0.0 must not zero it; every other halt still applies.
            _daily_for_size = 1.0 if recovery_mode else daily_risk_mult
            combined_multiplier = heat_res.risk_multiplier * dd_risk_mult * _daily_for_size * streak_mult * corr_scaling_factor
            # Operator choice 2026-12-18, demo only: the drawdown cut does not shrink the minimum-lot allowance of
            # min_lot_override_symbols (gold). Their one lot cannot shrink, so the cut refused every trade.
            # A zero multiplier still halts, and the daily, streak, heat and correlation cuts still apply.
            _min_lot_mult = None
            if dd_risk_mult > 0 and str(getattr(self, "mode", "")).lower() == "demo" and min_lot_override_pct(decision.symbol) > 0:
                _min_lot_mult = combined_multiplier / dd_risk_mult

            # One target for every account size (risk policy 2026-11-16). The old
            # micro boost (0.5% x 3.5 under $250) is gone: a small account that
            # cannot fit a minimum lot within min_lot_max_risk_pct skips the trade.
            base_risk = self.max_risk_per_trade_pct
            if recovery_mode:
                # The channel is explicitly capped at 0.5% regardless of the
                # micro-account risk boost; the lot cap below enforces it.
                base_risk = min(float(self.recovery_risk_pct), self.max_risk_per_trade_pct)

            # 2026-10-20 learned sizing: the live ledger's expectancy for this
            # (symbol, strategy) pair tints the risk budget — positive edge
            # earns up to ×1.15, mildly negative ×0.80, a still-condemned
            # quarantined pair ×0.00. Offline/backtest contexts return 1.0
            # inside the module itself, so simulations are untouched.
            try:
                from jarvis.execution.strategy_quarantine import (
                    expectancy_risk_multiplier,
                    ledger_modes,
                    SIZING_MIN_TRADES,
                )

                # The account's own ledger, never looser than demo (min across ledgers).
                _learned_mult = min(
                    float(expectancy_risk_multiplier(decision.symbol, getattr(decision, "strategy", "") or "",
                                                     execution_mode=_m))
                    for _m in ledger_modes(getattr(self, "mode", "demo"))
                )
                if _learned_mult != 1.0:
                    base_risk = max(0.001, base_risk * _learned_mult)
                    logger.info(
                        "Learned sizing: %s × %s ledger expectancy biased → risk ×%.2f.",
                        decision.symbol, getattr(decision, "strategy", "?"), _learned_mult,
                    )
            except Exception as _learned_exc:
                logger.debug("Learned sizing unavailable: %s", _learned_exc)

            # LLM governor may only reduce risk (orchestrator sets this; it used to be written
            # to calculated_risk_percent, which nothing reads).
            _raw_gov = getattr(decision, "governor_risk_mult", None)
            _gov_mult = 1.0 if _raw_gov is None else min(1.0, max(0.0, float(_raw_gov)))
            # M1-to-D1 ladder tier (0.5 / 0.75 / 1.0), reduce-only like the governor
            _raw_lad = getattr(decision, "ladder_risk_mult", None)
            _gov_mult *= 1.0 if _raw_lad is None else min(1.0, max(0.0, float(_raw_lad)))
            if _gov_mult <= 0.0:
                return {
                    "authorized": False,
                    "lots": 0.0,
                    "reasons": ["GOVERNOR_OR_LADDER_HALT: risk multiplier reduced to 0.0x."],
                    "heat_score": heat_res.score,
                    "heat_zone": heat_res.zone,
                }
            base_risk *= _gov_mult

            sym_info_enriched = dict(symbol_info) if symbol_info else {}
            if "name" not in sym_info_enriched and "symbol" not in sym_info_enriched:
                sym_info_enriched["name"] = decision.symbol

            lots = self.position_sizer.calculate_lot_size(
                account_balance=account.equity,
                entry_price=decision.entry_price,
                sl_price=decision.stop_loss,
                risk_pct=base_risk,
                symbol_info=sym_info_enriched,
                invalidation_risk_coefficient=max(0.20, 1.0 - (float(decision.adversarial_penalty or 0.0) / 60.0)),
                model_confidence=decision.model_confidence,
                pattern_sample_size=sample_size,
                portfolio_heat_multiplier=combined_multiplier,
                is_second_trade=is_second_trade,
                target_rr=decision.risk_reward_ratio,
                atr_ratio=atr_ratio,
                trade_style=str(getattr(decision, "trade_style", "") or ""),
                min_lot_multiplier=_min_lot_mult,
            )

            if recovery_mode:
                # PositionSizer applies the micro-account 1.25–2.5% floor, which
                # would silently exceed the recovery cap. Enforce ≤0.5% here and
                # fail closed if the broker minimum lot cannot fit.
                _risk_dist = abs(float(decision.entry_price) - float(decision.stop_loss))
                _dollars_per_unit = get_dollar_risk_per_price_unit(
                    decision.symbol, sym_info_enriched
                )
                _risk_per_lot = _risk_dist * _dollars_per_unit
                _max_recovery_usd = account.equity * (float(self.recovery_risk_pct) / 100.0)
                if _risk_per_lot <= 0:
                    return {
                        "authorized": False,
                        "lots": 0.0,
                        "reasons": ["RECOVERY_CHANNEL: invalid stop distance/contract value."],
                    }
                _step = float(sym_info_enriched.get("volume_step", 0.01) or 0.01)
                _min_lot = float(sym_info_enriched.get("volume_min", 0.01) or 0.01)
                _cap_lots = int((_max_recovery_usd / _risk_per_lot) / _step + 1e-9) * _step
                from jarvis.data.symbol_registry import volume_decimals as _vol_dec
                _cap_lots = round(_cap_lots, _vol_dec(_step))
                lots = min(lots, _cap_lots)
                if lots < _min_lot - 1e-9:
                    return {
                        "authorized": False,
                        "lots": 0.0,
                        "reasons": [
                            "RECOVERY_CHANNEL: minimum lot would risk "
                            f"${_min_lot * _risk_per_lot:.2f}, above the "
                            f"{self.recovery_risk_pct:.2f}% (${_max_recovery_usd:.2f}) recovery cap."
                        ],
                    }
                logger.warning(
                    "RECOVERY_CHANNEL: perfect setup authorized at %.2f lots "
                    "(≤%.2f%% / $%.2f risk) during a daily-loss halt.",
                    lots, self.recovery_risk_pct, _max_recovery_usd,
                )

            if lots <= 0.0:
                return {
                    "authorized": False,
                    "lots": 0.0,
                    "reasons": ["Risk Ceiling Exceeded: Minimum tradeable lot size exceeds safe account risk limits."],
                    "heat_score": heat_res.score,
                    "heat_zone": heat_res.zone
                }

            # Portfolio budget INCLUDING this trade. Step 6 runs before sizing, so it
            # only saw open risk: a book at 2.4% took a 1% trade to 3.4% vs a 2.5% cap.
            _incoming_usd = (abs(float(decision.entry_price) - float(decision.stop_loss)) * lots
                             * get_dollar_risk_per_price_unit(decision.symbol, sym_info_enriched))
            # Resting orders are risk too: three pullback limits each passed against an empty book.
            _pending_usd = 0.0
            for _o in kwargs.get("pending_orders") or []:
                try:
                    _sl, _px = float(_o.get("sl") or 0.0), float(_o.get("price_open") or 0.0)
                    if _sl > 0 and _px > 0:
                        _pending_usd += (abs(_px - _sl) * float(_o.get("volume") or 0.0)
                                         * get_dollar_risk_per_price_unit(str(_o.get("symbol") or "")))
                except (AttributeError, TypeError, ValueError) as _p_exc:
                    logger.warning("Pending order %r left out of the risk budget: %s", _o, _p_exc)
                    continue
            _budget = self.exposure_manager.check_exposure(
                symbol=symbol, positions=positions, account=account,
                is_second_trade_approved=True, incoming_risk_usd=_incoming_usd,
                pending_risk_usd=_pending_usd + self.get_total_reserved_risk_usd(),
                trade_style=str(getattr(decision, "trade_style", "") or ""),
            )
            _budget_breaches = [b for b in _budget.get("breaches", []) if b.startswith("Portfolio Risk Budget")]
            if _budget_breaches:
                return {
                    "authorized": False,
                    "lots": 0.0,
                    "reasons": _budget_breaches,
                    "heat_score": heat_res.score,
                    "heat_zone": heat_res.zone,
                }

            # Final backstop checks
            cb_final = self.circuit_breaker.check_status()
            if cb_final.get("active"):
                return {
                    "authorized": False,
                    "lots": 0.0,
                    "reasons": [f"Circuit Breaker tripped during authorization: {cb_final.get('reason')}"]
                }
                
            dd_final = self.drawdown_guard.check_limits(
                account.equity,
                account.balance,
                allow_recovery=recovery_mode,
                recovery_max_pct=self.recovery_max_daily_loss_pct,
            )
            if not dd_final.get("passed"):
                return {
                    "authorized": False,
                    "lots": 0.0,
                    "reasons": dd_final.get("breaches", [])
                }
            _day_budget = self.drawdown_guard.daily_budget_breach(
                account.equity, _incoming_usd,
                cap_pct=self.recovery_max_daily_loss_pct if recovery_mode else None,
            )
            if _day_budget:
                return {"authorized": False, "lots": 0.0, "reasons": [_day_budget]}
            if recovery_mode:
                self._note_recovery_attempt()

            return {
                "authorized": True,
                "lots": lots,
                "reasons": [],
                "is_second_trade": is_second_trade,
                "heat_score": heat_res.score,
                "heat_zone": heat_res.zone,
                "recovery_mode": recovery_mode,
                "size_factors": {
                    "heat": heat_res.risk_multiplier, "drawdown": dd_risk_mult,
                    "daily": _daily_for_size, "streak": streak_mult,
                    "correlation": corr_scaling_factor, "governor": _gov_mult,
                },
            }

    def _recovery_today(self) -> str:
        # The injected clock (bar time in backtests), not the wall clock.
        return datetime.fromtimestamp(self._now(), timezone.utc).date().isoformat()

    def _can_take_recovery_attempt(self) -> bool:
        today = self._recovery_today()
        if today != self._recovery_day:
            self._recovery_day = today
            self._recovery_attempts = 0
        return self._recovery_attempts < self.recovery_max_attempts_per_day

    def _note_recovery_attempt(self) -> None:
        today = self._recovery_today()
        if today != self._recovery_day:
            self._recovery_day = today
            self._recovery_attempts = 0
        self._recovery_attempts += 1

    @staticmethod
    def _is_perfect_recovery_setup(decision: DecisionObject) -> bool:
        """A+ only: no gate exceptions, no softened gates, real strategy/edge.

        A daily-loss halt is a capital-preservation control, so the exception is
        deliberately narrow and must never be reachable through SOFTEN.
        """
        if getattr(decision, "decision", "") != "EXECUTE":
            return False
        qg = getattr(decision, "quality_gate", None)
        if qg is None:
            return False
        effective = getattr(qg, "effective_passed", None)
        if effective is None:
            effective = getattr(qg, "passed", False)
        if not effective:
            return False
        if list(getattr(qg, "failing_reasons", []) or []):
            return False
        if list(getattr(qg, "softened_gates", []) or []):
            return False
        if getattr(decision, "gate_policy_decision", "BLOCK") != "PASS":
            return False
        if getattr(decision, "master_confluence_tier", "") != "A+":
            return False
        if float(getattr(decision, "expected_value", 0.0) or 0.0) <= 0.0:
            return False
        if float(getattr(decision, "model_confidence", 0.0) or 0.0) < 0.70:
            return False
        if float(getattr(decision, "risk_reward_ratio", 0.0) or 0.0) < 2.0:
            return False
        if getattr(decision, "strategy", "NO_STRATEGY") in ("", "NO_STRATEGY"):
            return False
        return True

    def check_portfolio_heat(
        self,
        account: AccountSnapshot,
        positions: List[PositionSnapshot],
        decision: Optional[Any] = None,
        symbol: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Patch 3.4: Portfolio Heat Evaluation with Minimum-Lot (0.01) Gold Allowance.
        Prevents rejection of minimum-lot Gold entries when gold trades at $4,151/oz.
        """
        sym = symbol or (getattr(decision, "symbol", "") if decision else "")
        open_monetary_risk = self.exposure_manager.calculate_portfolio_monetary_risk(positions, account) + self.get_total_reserved_risk_usd()
        heat_res = self.portfolio_heat_engine.calculate_heat(
            account=account,
            positions=positions,
            open_monetary_risk_usd=open_monetary_risk
        )
        is_gold = any(k in sym.upper() for k in ["XAU", "GOLD"])
        # The allowance is ONLY for an explicitly-sized minimum lot. `decision`
        # frequently has no lot_size at all (it is computed downstream), and
        # `getattr(..., 0.0)` then made `is_min_lot` unconditionally True for
        # every gold entry -- i.e. the heat gate was effectively disabled for
        # gold. Require the size to be actually known and at the broker floor.
        lot_val = getattr(decision, "lot_size", None) if decision is not None else None
        try:
            lot_val = float(lot_val) if lot_val is not None else None
        except (TypeError, ValueError):
            lot_val = None
        is_min_lot = lot_val is not None and 0.0 < lot_val <= 0.011
        passed = heat_res.allow_new_risk
        if not passed and is_gold and is_min_lot and heat_res.score < 92.0:
            passed = True
            logger.info(
                f"✨ MIN_LOT GOLD HEAT ALLOWANCE: Portfolio Heat {heat_res.score:.1f}/100 "
                f"permitted for 0.01 minimum-lot Gold entry at $4,151/oz."
            )
        return {
            "passed": passed,
            "score": heat_res.score,
            "zone": heat_res.zone,
            "risk_multiplier": heat_res.risk_multiplier,
            "reasons": heat_res.reasons if not passed else []
        }

    def get_risk_status(
        self,
        account_equity: float,
        account_balance: float,
        account: Any = None,
        positions: Any = None,
        tail: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Returns comprehensive risk status including DD%, CB state, multiplier, and portfolio heat."""
        dd = self.drawdown_guard.check_limits(account_equity, account_balance)
        dd_mult = self.drawdown_guard.get_risk_multiplier(account_equity)
        cb = self.circuit_breaker.check_status()
        now = self._now()
        paused = [s for s, t in self.circuit_breaker.symbol_paused_until.items() if now < t]

        # Calculate live Portfolio Heat (0-100 cockpit speedometer)
        from jarvis.data.schemas import AccountSnapshot
        acc_obj = account
        if not acc_obj or not hasattr(acc_obj, "equity"):
            acc_obj = AccountSnapshot(
                login=0,
                server="live",
                balance=account_balance,
                equity=account_equity,
                margin=0.0,
                free_margin=account_equity,
                margin_level=100.0,
                leverage=100,
            )

        pos_list = positions if isinstance(positions, list) else []
        try:
            open_risk = self.exposure_manager.calculate_portfolio_monetary_risk(pos_list, acc_obj) + self.get_total_reserved_risk_usd()
        except Exception as risk_exc:
            logger.error("Open risk could not be measured: %s", risk_exc)
            open_risk = 0.0
        try:
            heat_res = self.portfolio_heat_engine.calculate_heat(
                account=acc_obj,
                positions=pos_list,
                open_monetary_risk_usd=open_risk,
            )
            heat_score = round(float(heat_res.score), 1)
            heat_zone = str(heat_res.zone)
            heat_mult = float(heat_res.risk_multiplier)
            allow_risk = bool(heat_res.allow_new_risk)
            heat_components = heat_res.components
            heat_reasons = heat_res.reasons
        except Exception as heat_exc:
            # Fail CLOSED. Reporting "heat 0 / allow_new_risk True" on an
            # evaluation error told the cockpit and any caller that risk was
            # fine precisely when the heat engine was broken.
            heat_score = 100.0
            heat_zone = "UNKNOWN"
            heat_mult = 0.0
            allow_risk = False
            heat_components = {}
            heat_reasons = [f"Portfolio heat unavailable: {heat_exc}"]
            logger.error("Portfolio heat evaluation failed; failing closed: %s", heat_exc)

        margin_val = getattr(acc_obj, "margin", 0.0) or 0.0
        margin_util_pct = round((margin_val / account_equity * 100.0) if account_equity > 0 else 0.0, 1)

        # No HRP allocation is computed on the live path; the fixed weights that used to sit
        # here were placeholders presented as data (audit 2026-11-24). Empty = not computed.
        hrp_weights: Dict[str, float] = {}

        # Every limit against its use now, for the Risk page.
        from jarvis.risk.account_tier import min_lot_risk_cap
        from jarvis.risk.exposure import MAX_MARGIN_UTILIZATION_PCT
        guard = self.drawdown_guard

        def _row(name: str, value: float, limit: float, unit: str = "%", note: str = "") -> Dict[str, Any]:
            state = "over" if value >= limit else ("near" if value >= 0.75 * limit else "ok")
            return {"name": name, "value": round(float(value), 2), "limit": float(limit), "unit": unit,
                    "state": state, "note": note}

        limits = [
            _row("Daily loss", dd.get("daily_loss_pct", 0.0), self.max_daily_loss_pct, note="resets each day (UTC)"),
            _row("Weekly loss", dd.get("weekly_loss_pct", 0.0), guard.max_weekly_loss_pct, note="resets each week"),
            _row("Drawdown from the all-time peak", dd.get("total_dd_pct", 0.0), self.max_drawdown_pct,
                 note=f"peak {guard.peak_equity:.2f}; trading stops at the limit"),
            _row("Open risk to stops", open_risk / account_equity * 100.0 if account_equity > 0 else 0.0,
                 self.max_portfolio_risk_pct, note=f"{open_risk:.2f} at risk across open positions and orders"),
            _row("Open positions", len(pos_list), self.max_open_positions, unit="count"),
            _row("Margin in use", margin_util_pct, MAX_MARGIN_UTILIZATION_PCT),
            _row("Losses in a row", self.circuit_breaker.consecutive_losses,
                 self.circuit_breaker.consecutive_loss_limit, unit="count"),
        ]
        if tail:
            if tail.get("es_pct") is not None:
                limits.append(_row("Expected shortfall, one day at 97.5%", tail["es_pct"], self.max_daily_loss_pct,
                                   note=f"alert only; {tail.get('days', 0)} real daily bars against the open book"))
            limits.append(_row("Loss if every stop gaps to 3x its distance", tail.get("stress_loss_pct", 0.0),
                               self.max_drawdown_pct, note="alert only; crypto stops counted at 1x"))
        daily_mult = float(guard.get_daily_risk_multiplier(account_equity))
        streak_mult = float(self.circuit_breaker.get_streak_risk_multiplier())
        account_mult = heat_mult * dd_mult * daily_mult * streak_mult
        rolling_peak = guard.rolling_peak()
        _, min_lot_pct = min_lot_risk_cap(account_equity, "", "")
        sizing = {
            "drawdown": round(dd_mult, 3), "daily": round(daily_mult, 3), "streak": round(streak_mult, 3),
            "heat": round(heat_mult, 3), "combined": round(account_mult, 3),
            "per_trade_risk_pct": self.max_risk_per_trade_pct,
            "min_lot_allowance_pct": round(min_lot_pct * max(0.25, min(1.0, account_mult)), 2),
            "lookback_days": guard.lookback_days, "rolling_peak": round(rolling_peak, 2),
            "rolling_drawdown_pct": round(max(0.0, (rolling_peak - account_equity) / rolling_peak * 100.0)
                                          if rolling_peak > 0 else 0.0, 2),
        }

        return {
            "daily_loss_pct": dd.get("daily_loss_pct", 0.0),
            "max_daily_loss_pct": self.max_daily_loss_pct,
            "total_dd_pct": dd.get("total_dd_pct", 0.0),
            "max_drawdown_pct": self.max_drawdown_pct,
            "daily_start_equity": round(self.drawdown_guard.daily_start_equity, 2),
            "peak_equity": round(self.drawdown_guard.peak_equity, 2),
            "drawdown_multiplier": dd_mult,
            "circuit_breaker_active": cb.get("active", False),
            "circuit_breaker_reason": cb.get("reason", ""),
            "circuit_breaker_cooldown_sec": cb.get("remaining_cooldown_sec", 0),
            "consecutive_losses": self.circuit_breaker.consecutive_losses,
            "paused_symbols": paused,
            "portfolio_heat_score": heat_score,
            "portfolio_heat_zone": heat_zone,
            "heat_risk_multiplier": heat_mult,
            "allow_new_risk": allow_risk,
            "margin_utilization_pct": margin_util_pct,
            "heat_components": heat_components,
            "heat_reasons": heat_reasons,
            "hrp_weights": hrp_weights,
            "weekly_loss_pct": dd.get("weekly_loss_pct", 0.0),
            "max_weekly_loss_pct": guard.max_weekly_loss_pct,
            "limits": limits,
            "sizing": sizing,
            "tail_risk": tail,
        }


# Reason text -> stable gate name for GateTrace / GATE_VERDICTS (bounded label set).
_REASON_GATES = (
    ("HOLDOUT_GATE", "HOLDOUT_GATE"), ("EXPECTANCY_GATE", "EXPECTANCY_GATE"),
    ("NO_VALIDATED_PROFILE", "NO_VALIDATED_PROFILE"), ("CORRELATION_GATE", "CORRELATION_GATE"),
    ("ADAPTIVE_GATE", "ADAPTIVE_SECOND_TRADE"), ("RECOVERY_CHANNEL", "RECOVERY_CHANNEL"),
    ("Max Daily Loss", "DRAWDOWN_GUARD"), ("Max Weekly Loss", "DRAWDOWN_GUARD"),
    ("Max Portfolio Drawdown", "DRAWDOWN_GUARD"), ("Circuit Breaker", "CIRCUIT_BREAKER"),
    ("Portfolio Risk Budget", "PORTFOLIO_RISK_BUDGET"), ("Hard Max Exposure", "SYMBOL_EXPOSURE"),
    ("Base Exposure", "SYMBOL_EXPOSURE"), ("SYMBOL_EXPOSURE", "SYMBOL_EXPOSURE"),
    ("HARD_SYMBOL_LIMIT", "SYMBOL_EXPOSURE"), ("Max Concurrent", "MAX_CONCURRENT"),
    ("Max Notional", "MARGIN_NOTIONAL"), ("High Margin", "MARGIN_NOTIONAL"),
    ("PORTFOLIO_HEAT", "PORTFOLIO_HEAT"), ("Risk Ceiling", "RISK_CEILING"),
    ("Sub-minimum Risk:Reward", "RR_FLOOR"), ("Spread", "SPREAD_GUARD"),
    ("LOSS_COOLDOWN", "LOSS_COOLDOWN"), ("OFF_HOURS", "OFF_HOURS_QUALITY"),
    ("ADVERSARIAL", "ADVERSARIAL_GATE"), ("CONCENTRATION", "CONCENTRATION"),
)


def gate_for_reason(reason: str) -> str:
    """Stable gate name for a risk-engine refusal reason (unknown -> RISK_OTHER)."""
    for needle, gate in _REASON_GATES:
        if needle.lower() in reason.lower():
            return gate
    return "RISK_OTHER"
