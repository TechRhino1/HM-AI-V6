"""
HM Algo 2.0 — Continuous Position Monitor Engine.

A dedicated background thread that independently monitors and dynamically manages
EVERY open position (AI-opened and manually opened) at a 2-second resolution,
completely decoupled from the 15-60s orchestration scan cycle.

Management capabilities:
  - Emergency SL placement for manual trades with no SL or dangerously wide SL
  - 3-Stage micro breakeven + profit lock (Stages 1/2/3)
  - Structural S/R ratchet trailing (Higher-Low / Lower-High)
  - Regime-invalidation exit (regime flips against trade → tighten to 80% lock)
  - VWAP cross alert + optional tighten
  - Drawdown emergency brake (floating DD > 5% equity → all positions → breakeven)
  - Spread blowout protection (pauses modifications during extreme spread)
  - Momentum exhaustion exit (trend_score flip against trade)
"""
import time
import logging
import threading
from typing import Dict, List, Optional, Any, Set, Tuple
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from jarvis.data.schemas import PositionSnapshot, MarketContext, AccountSnapshot, MarketRegime
from jarvis.execution.mt5_client import MT5Client
from jarvis.execution.exit_policy import ExitPolicy, evaluate_exit, institutional_lock
from jarvis.application.state_manager import StateManager, GLOBAL_STATE
from jarvis.application.event_bus import EventBus, GLOBAL_EVENT_BUS
from jarvis.market.market_context import MarketContextEngine
from jarvis.market.data_feed import DataFeedEngine
from jarvis.common.phases import PhaseDone
from jarvis.data.symbol_registry import volume_decimals


def _style_from_comment(comment) -> str:
    """Trade style from the order comment tag; SWING (the legacy context) when untagged."""
    c = str(comment or "").upper()
    if "SWNG" in c or "SWING" in c:
        return "SWING"
    if "SCLP" in c or "SCALP" in c:
        return "SCALP"
    if "DAY" in c or "INTRADAY" in c:
        return "DAY_TRADING"
    return "SWING"


def _pending_order_age(setup_time: float, now: float, server_now: float, raw_setup=None) -> float:
    """Seconds since a pending order was placed; see broker_time.pending_order_age."""
    from jarvis.data.broker_time import pending_order_age
    return pending_order_age(setup_time, now, server_now, raw_setup)


def _can_split(volume: float, pct: float, vol_min: float, vol_step: float) -> bool:
    """True when a pct partial leaves both legs >= the broker min lot."""
    vol_min = vol_min if isinstance(vol_min, (int, float)) and vol_min > 0 else 0.01
    vol_step = vol_step if isinstance(vol_step, (int, float)) and vol_step > 0 else 0.01
    v_dec = volume_decimals(vol_step)
    close = round(round((volume * pct) / vol_step) * vol_step, v_dec)
    return close >= vol_min and round(volume - close, v_dec) >= vol_min


def _decision_first_target(decision, pos_type: str, pos_style: str, open_price: float) -> Optional[float]:
    """TP1 from the symbol's latest decision, only if that decision is for THIS position:
    same side, same style, and on the profit side of entry. latest_decisions holds the last
    decision of ANY style/side, so a later SELL's TP1 could otherwise close half a losing BUY."""
    try:
        tp = float(getattr(decision, "first_target_price", None) or 0.0)
    except (TypeError, ValueError):
        return None
    def _s(v):
        return str(getattr(v, "value", v) or "").upper()
    if tp <= 0 or _s(getattr(decision, "bias", "")) != _s(pos_type):
        return None
    if _s(getattr(decision, "trade_style", "")) != _s(pos_style):
        return None
    return tp if (tp > open_price if str(pos_type).upper() == "BUY" else tp < open_price) else None

logger = logging.getLogger("JARVIS_PositionMonitor")

# ─── Constants ─────────────────────────────────────────────────────────────────
MONITOR_INTERVAL_SEC      = 2.0    # Monitor loop tick rate
CONTEXT_CACHE_TTL_SEC     = 10.0   # Re-fetch market context every 10s per symbol
# shortcut: a fixed 5 min (30 missed refreshes) for every style; make it per-timeframe if scalps return.
STALE_CONTEXT_MAX_SEC     = 300.0
EMERGENCY_SL_ATR_MULT     = 1.8    # Auto-SL for manual trades: 1.8× ATR from entry
DANGEROUS_SL_ATR_MULT     = 3.5    # SL wider than 3.5× ATR → tighten to 2.0× ATR

# Profit-lock / trailing thresholds are NO LONGER defined here.
# Every stop-ratchet decision is delegated to jarvis.execution.exit_policy, which
# is the single source of truth shared with the backtester. The module-level
# STAGE1/2/3 and STD_ATR_TRIGGER constants that used to live here drifted away
# from the backtest values, which is precisely what made live results
# irreproducible. Only the partial-exit defaults remain.
PARTIAL_TP_TRIGGER_R       = 1.0    # Default partial TP trigger fallback (1.0R)
PARTIAL_CLOSE_PCT          = 0.50   # 50% scale out at partial target

# Regime invalidation triggers
REGIME_INVALIDATION_CONFIDENCE = 0.70   # Regime confidence required to act
FLOAT_DD_EMERGENCY_PCT         = 5.0    # % of equity — triggers emergency brake

# Magic number used by HM Algo 2.0 orders (manual trades have different magic)
JARVIS_MAGIC_NUMBER        = 888999

# Spread blowout: pause modifications if spread > 2× typical
SPREAD_BLOWOUT_MULT        = 2.0

# 180s Post-entry discretionary grace period (Spec v2.1 Refinement 3)
DISCRETIONARY_GRACE_PERIOD_SEC = 180.0

# Manual trade isolation mode (Spec v2.1 Refinement 4)
MANUAL_MANAGEMENT_MODE         = "PROTECT_ONLY"

# ── Institutional position protocols (2026-10-21 research round) ─────────────
# 1. EVENT-WINDOW DE-RISK: a desk never carries open P&L through a scheduled
#    high-impact release. When a HIGH-impact calendar event window opens
#    (NEWS_DE_RISK_PRE_MIN before the release, mirroring the live shock window
#    that extends NEWS_DE_RISK_POST_MIN after it) on a symbol the position
#    trades, a trade whose PEAK excursion reached NEWS_BANK_R and still holds
#    at least NEWS_BANK_CURRENT_R is BANKED at market; a flat/small-profit
#    trade gets its stop ratcheted to a NEWS_PROTECT_FLOOR_R below entry;
#    an underwater trade keeps its own stop (stops are never widened).
# 2. WEEKEND FLOOR: gap risk is not a trading edge. From Friday
#    WEEKEND_DE_RISK_HOUR UTC, deep winners (>= WEEKEND_BANK_R) close; any
#    trade in profit gets its stop moved to breakeven+buffer so the worst
#    weekend scenario is a small giveback, not a gap through the stop.
# 3. MARGIN LADDER: equity is not the only stop condition — margin level is.
#    Below MARGIN_LEVEL_TIGHTEN all algo positions get a breakeven floor;
#    below MARGIN_LEVEL_FLATTEN the single largest floating loser is closed
#    (controlled de-risking instead of a margin-call cascade).
NEWS_DE_RISK_PRE_MIN   = 10.0
NEWS_DE_RISK_POST_MIN  = 15.0
NEWS_BANK_R            = 0.60   # peak excursion required to bank after the release
NEWS_BANK_CURRENT_R    = 0.20   # current R required to bank (don't choke runners)
NEWS_PROTECT_FLOOR_R   = -0.25  # SL level for protected (flat) trades
NEWS_CALENDAR_TTL_SEC  = 45.0
NEWS_MAX_WAIT_SEC      = 2.0    # bounded call; calendar is TTL-cached upstream

WEEKEND_DE_RISK_HOUR   = 20     # Friday, from this UTC hour
WEEKEND_BANK_R         = 0.90   # deep winner: close outright
WEEKEND_FLOOR_MIN_R    = 0.05   # protect via breakeven floor
WEEKEND_FLATTEN_MIN    = 30.0   # close every non-crypto algo position this close to its weekend close
WEEKEND_CARRY_SETTLE_MIN = 60.0  # a position that carried a weekend closes this long after the reopen

MARGIN_LEVEL_TIGHTEN   = 250.0
MARGIN_LEVEL_FLATTEN   = 150.0


class PositionMonitorEngine:
    """
    Dedicated 2-second loop that manages all open positions independently of
    the main orchestration cycle. Covers both AI-placed and manual trades.
    """

    def __init__(
        self,
        mt5_client: MT5Client,
        data_feed: DataFeedEngine,
        context_engine: MarketContextEngine,
        state_manager: StateManager = GLOBAL_STATE,
        event_bus: EventBus = GLOBAL_EVENT_BUS,
        ml_predictor: Optional[Any] = None,
        manual_mode: Optional[str] = None,
    ):
        self.mt5_client     = mt5_client
        self.data_feed      = data_feed
        self.context_engine = context_engine
        self.state_manager  = state_manager
        self.event_bus      = event_bus
        self.ml_predictor   = ml_predictor
        import os
        self.manual_mode    = (manual_mode or os.environ.get("JARVIS_MANUAL_MANAGEMENT_MODE", MANUAL_MANAGEMENT_MODE)).upper()

        self._running       = False
        self._thread: Optional[threading.Thread] = None
        # Phase-1 (2026-11-25) per-ticket state: M1 peak refresh time, modify backoff.
        self._bar_peak_at: Dict[int, float] = {}
        self._modify_backoff: Dict[int, Tuple[float, int]] = {}   # ticket -> (retry_after_ts, failures)
        self._modify_times: Dict[int, List[float]] = {}           # ticket -> recent modify send times
        self._margin_ladder_at: float = 0.0
        self._layer_last: Dict[Tuple[int, str], Tuple] = {}
        self.last_tick_ms: float = 0.0
        # Proof of life: the monitor logs nothing while idle, so the watchdog reads these.
        self.last_tick_at: float = 0.0
        self.tick_errors: int = 0
        self.last_tick_error: str = ""

        # Per-symbol context cache  {symbol: (context, fetched_at)}
        self._ctx_cache: Dict[str, tuple] = {}
        self._ctx_lock = threading.Lock()

        # Per-ticket tracking: last action taken (to avoid log spam)
        self._last_action: Dict[int, str] = {}
        # Per-ticket tracking for partial closes (§B-2 / §B-3)
        self._partially_closed_tickets: Set[int] = set()
        # Per-ticket live MFE high-water mark tracking (E2)
        self._peak_favorable_price: Dict[int, float] = {}
        # Per-ticket manual trade mode registry: {ticket: "AUTO_PILOT"|"TRAIL"|"PROTECT_ONLY"|"OFF"}
        self._manual_trade_modes: Dict[int, str] = {}
        # Autonomous dynamic trailing tracking
        self._initial_risk_dist: Dict[int, float] = {}
        self._highest_favorable_price: Dict[int, float] = {}
        # Pending limit order near-touch micro-nudge tracking (one-shot per ticket)
        self._pending_best_gap: Dict[int, float] = {}
        self._pending_near_first_ts: Dict[int, float] = {}
        self._pending_nudged: Set[int] = set()

        # D19 — the trade's own path, kept as excursions in PRICE UNITS.
        #
        # Stored as distances rather than as prices because a price cannot be
        # interpreted without `open_price`, and by the time a close is handled the
        # position (and therefore its open price) is gone.
        self._peak_mfe: Dict[int, float] = {}
        self._peak_mae: Dict[int, float] = {}
        # Opposite extreme to `_highest_favorable_price`: for a BUY the running
        # low, for a SELL the running high. Adverse, so the sense is reversed.
        self._lowest_adverse_price: Dict[int, float] = {}
        # Excursions of tickets that closed recently, so the close handler can
        # still read them. Bounded: the monitor runs for the life of the process,
        # so an unbounded map grows with every trade the account ever takes.
        self._closed_excursions: Dict[int, tuple] = {}
        # Forward test of the pre-registered exit variants: virtual stops only, never sent.
        from jarvis.execution.exit_shadow import ExitShadow
        self.exit_shadow = ExitShadow()
        self._closed_excursions_order: list = []
        self._closed_excursions_cap = 512

        # ── Canonical exit-policy state (shared arithmetic with the backtest) ──
        # 1R must be frozen at position open, otherwise every stop-ratchet would
        # rescale R against the *current* stop and thresholds would silently drift.
        self._initial_sl: Dict[int, float] = {}
        self._initial_tp: Dict[int, float] = {}
        self._initial_risk_usd: Dict[int, float] = {}
        self._entry_ml_prob: Dict[int, float] = {}
        self._exit_policy: Dict[int, ExitPolicy] = {}
        self._no_ctx_warned: set = set()
        self._be_locked: Set[int] = set()
        self._position_milestones: Dict[int, Dict[str, Any]] = {}
        self._last_modify_time: Dict[int, float] = {}
        self._m5_bar_cache: Dict[str, Tuple[float, float, float]] = {}

    # ─── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self):
        if not self._running:
            self._running = True
            self._thread = threading.Thread(
                target=self._monitor_loop, daemon=True, name="position_monitor"
            )
            self._thread.start()
            logger.info("PositionMonitorEngine started (2s resolution).")

    def stop(self):
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        logger.info("PositionMonitorEngine stopped.")

    # ─── Helpers ───────────────────────────────────────────────────────────────

    def _remember_closed_excursions(self, ticket: int) -> None:
        """Retire a closed ticket's MFE/MAE into the bounded history map."""
        mfe = self._peak_mfe.get(ticket)
        mae = self._peak_mae.get(ticket)
        if mfe is None and mae is None:
            return
        self._closed_excursions[ticket] = (mfe, mae)
        self._closed_excursions_order.append(ticket)
        while len(self._closed_excursions_order) > self._closed_excursions_cap:
            oldest = self._closed_excursions_order.pop(0)
            self._closed_excursions.pop(oldest, None)

    def pop_excursions(self, ticket: int) -> Optional[tuple]:
        """The measured (mfe, mae) for a ticket that has just closed, in price units.

        Returns `None` when the monitor never sampled this ticket's path — the
        position was opened before this process started, or closed before the
        first scan. `None` must be written as NULL, never as 0.0: "not measured"
        and "measured, no excursion" are different facts, and a learner that
        cannot tell them apart is being fed a fabricated zero.

        The value is removed once read, so a ticket cannot be credited twice.
        The close handler usually runs before the monitor's next tick has retired the ticket
        (broker-side SL/TP closes, and the last position closing, which ends the tick early), so
        the live peak maps are read too: before 2026-11-27 that left 54 of 55 broker closes NULL.
        """
        try:
            t = int(ticket)
        except (TypeError, ValueError):
            return None
        mfe, mae = self._peak_mfe.pop(t, None), self._peak_mae.pop(t, None)   # always cleared: one credit per ticket
        if t in self._closed_excursions:
            return self._closed_excursions.pop(t)
        return None if mfe is None and mae is None else (mfe, mae)

    @staticmethod
    def _coerce_positive_float(value: Any, default: Optional[float] = None) -> Optional[float]:
        """Return ``value`` as a positive float, or ``default`` if that is impossible.

        Guards the monitoring loop against malformed decision payloads: a mocked
        or partially populated decision object used to raise TypeError on
        comparison and abort management of the position entirely.
        """
        if value is None or isinstance(value, bool):
            return default
        try:
            f = float(value)
        except (TypeError, ValueError):
            return default
        if not (f > 0.0):
            return default
        if f != f or f in (float("inf"), float("-inf")):   # NaN / inf
            return default
        return f

    # ─── Main loop ─────────────────────────────────────────────────────────────

    def _monitor_loop(self):
        while self._running:
            start = time.monotonic()
            try:
                self._run_monitor_tick()
                self.consecutive_tick_errors = 0
                self.last_ok_at = time.time()
            except Exception as e:
                self.tick_errors += 1
                self.consecutive_tick_errors = getattr(self, "consecutive_tick_errors", 0) + 1
                self.last_tick_error = f"{type(e).__name__}: {e}"[:200]
                logger.error(f"PositionMonitor tick error: {e}", exc_info=True)
            self.last_tick_at = time.time()  # a completed tick, ok or not (last_ok_at = last good one)
            self.last_tick_ms = (time.monotonic() - start) * 1000.0
            elapsed = time.monotonic() - start
            sleep_time = max(0.0, MONITOR_INTERVAL_SEC - elapsed)
            time.sleep(sleep_time)

    def _run_monitor_tick(self):
        # 1. Continuous Pending Order Staleness & Invalidation Management (every 2s)
        self._manage_pending_orders_tick()

        positions: List[PositionSnapshot] = self.state_manager.positions
        if not positions:
            return

        account: Optional[AccountSnapshot] = self.state_manager.account
        if account is None:
            return

        equity = account.equity
        balance = account.balance

        # ── Drawdown Emergency Brake ────────────────────────────────────────
        total_float_pnl = sum(p.profit for p in positions)
        float_dd_pct = abs(total_float_pnl / equity * 100) if (total_float_pnl < 0 and equity > 0) else 0.0
        emergency_brake = float_dd_pct >= FLOAT_DD_EMERGENCY_PCT

        if emergency_brake:
            logger.warning(
                f"🚨 EMERGENCY BRAKE: Floating DD={float_dd_pct:.1f}% exceeds {FLOAT_DD_EMERGENCY_PCT}% threshold. "
                f"Tightening ALL positions to breakeven."
            )

        # ── Prune memory for closed tickets ─────────────────────────────────
        active_tickets = {p.ticket for p in positions}
        self._partially_closed_tickets = {t for t in self._partially_closed_tickets if t in active_tickets}
        self._last_action = {t: act for t, act in self._last_action.items() if t in active_tickets}
        self._peak_favorable_price = {t: pr for t, pr in self._peak_favorable_price.items() if t in active_tickets}
        self._initial_risk_dist = {t: r for t, r in self._initial_risk_dist.items() if t in active_tickets}
        self._highest_favorable_price = {t: pr for t, pr in self._highest_favorable_price.items() if t in active_tickets}
        self._initial_sl = {t: v for t, v in self._initial_sl.items() if t in active_tickets}
        self._exit_policy = {t: v for t, v in self._exit_policy.items() if t in active_tickets}
        self._be_locked = {t for t in self._be_locked if t in active_tickets}
        self._no_ctx_warned = {t for t in self._no_ctx_warned if t in active_tickets}
        self._lowest_adverse_price = {t: v for t, v in self._lowest_adverse_price.items() if t in active_tickets}
        self._position_milestones = {t: v for t, v in self._position_milestones.items() if t in active_tickets}
        self._manual_trade_modes = {t: m for t, m in self._manual_trade_modes.items() if t in active_tickets}
        self._layer_last = {k: v for k, v in getattr(self, "_layer_last", {}).items() if k[0] in active_tickets}
        for _name in ("_initial_tp", "_initial_risk_usd", "_entry_ml_prob", "_last_modify_time", "_bar_peak_at",
                      "_modify_backoff", "_modify_times"):  # _peak_mfe/_peak_mae are retired below, not dropped
            _d = getattr(self, _name, None)
            if isinstance(_d, dict):
                for _t in [t for t in _d if t not in active_tickets]:
                    _d.pop(_t, None)

        # D19 — a closed ticket's excursions are the ONLY record of its path, so
        # they are retired into a bounded map instead of dropped here. Dropping
        # them is why `update_closed_trade` had nothing to write and hardcoded 0.0.
        for t in list(self._peak_mfe):
            if t in active_tickets:
                continue
            self._remember_closed_excursions(t)
            self._peak_mfe.pop(t, None)
            self._peak_mae.pop(t, None)

        # ── Institutional position protocols (event window / weekend / margin) ──
        self._apply_position_protocols(positions, account, equity, balance)

        # ── Portfolio-level protections (2026-11-25): also cover forward tests ──
        self._apply_portfolio_protections(positions, emergency_brake)

        # ── Per-position management ─────────────────────────────────────────
        for pos in positions:
            try:
                self._manage_single_position(pos, equity, balance, emergency_brake)
            except Exception as e:
                logger.error(f"Error managing position #{pos.ticket}: {e}", exc_info=True)

    def set_manual_mode(self, ticket: Optional[int] = None, mode: str = "AUTO_PILOT") -> str:
        clean_mode = str(mode or "AUTO_PILOT").upper().strip()
        if clean_mode not in ("AUTO_PILOT", "TRAIL", "PROTECT_ONLY", "OFF"):
            clean_mode = "AUTO_PILOT"
        if ticket is not None:
            self._manual_trade_modes[ticket] = clean_mode
            self._exit_policy.pop(ticket, None)  # re-resolved next tick for the new mode
            if self.state_manager:
                self.state_manager.enrich_position_telemetry(ticket, {"monitoring_mode": clean_mode})
            logger.info(f"🎯 Manual Trade #{ticket} mode set to {clean_mode}")
        else:
            self.manual_mode = clean_mode
            logger.info(f"🎯 Global manual trade monitoring mode set to {clean_mode}")
        return clean_mode

    def get_manual_mode(self, ticket: Optional[int] = None) -> str:
        if ticket:
            if ticket in self._manual_trade_modes:
                return self._manual_trade_modes[ticket]
            if hasattr(self, "state_manager") and self.state_manager and isinstance(getattr(self.state_manager, "_position_telemetry_cache", None), dict):
                cache = self.state_manager._position_telemetry_cache
                ticket_dict = cache.get(ticket)
                if isinstance(ticket_dict, dict):
                    cached_mode = ticket_dict.get("monitoring_mode")
                    if isinstance(cached_mode, str) and cached_mode.strip():
                        self._manual_trade_modes[ticket] = cached_mode.upper().strip()
                        return self._manual_trade_modes[ticket]
        return getattr(self, "manual_mode", MANUAL_MANAGEMENT_MODE)

    # Exit reasons owned by a registry layer (jarvis.config.settings.MonitorLayerSettings).
    LAYER_OF_REASON = {"NEWS_EVENT_BANK": "news_bank", "WEEKEND_BANK": "weekend_bank",
                       "WEEKEND_FLATTEN": "weekend_flatten", "ROLLOVER_FLATTEN": "rollover_flatten",
                       "TP_ZONE_HARVEST": "tp_zone_harvest", "SCALP_STAGNATION": "scalp_stagnation"}
    WEEKEND_LAYERS = ("weekend_floor", "weekend_bank", "weekend_flatten")

    def _layer_gate(self, pos: PositionSnapshot, layer: str, action: str, detail: str = "") -> bool:
        """True when ``layer`` may act on ``pos`` now; records the verdict either way.

        off -> nothing; shadow -> a SHADOW record ("would have <action>") and no action;
        enforce -> an ENFORCE record and the action. The crypto hold list is exempt from
        every registry layer (it holds to its original stop/target by research), and crypto
        is exempt from the weekend layers (it trades through the weekend).
        """
        try:
            from jarvis.config.settings import SETTINGS
            from jarvis.data.symbol_registry import resolve as _res
            spec = _res(pos.symbol)
            canon = spec.canonical.upper()
            hold = {str(s).upper() for s in (getattr(SETTINGS.trading, "exit_hold_symbols", None) or [])}
            if canon in hold and layer != "rollover_flatten":  # the hold list still pays nightly swap
                return False
            if layer in self.WEEKEND_LAYERS and (getattr(spec, "is_crypto", False)
                                                 or str(getattr(spec, "asset_class", "")).upper() == "CRYPTO"):
                return False
            mode = str(getattr(SETTINGS.monitor_layers, layer, "shadow")).lower()
        except Exception:
            mode = "shadow"  # unknown state: record, never act
        if mode == "off":
            return False
        key = (pos.ticket, layer, action, detail)
        if self._layer_last.get((pos.ticket, layer)) != key:
            self._layer_last[(pos.ticket, layer)] = key
            self._record_action(pos, rule=layer, kind=action, detail=detail,
                                status="ENFORCE" if mode == "enforce" else "SHADOW")
        return mode == "enforce"

    def _record_action(self, pos: PositionSnapshot, rule: str, kind: str, detail: str = "",
                       status: str = "", old_sl: Optional[float] = None, new_sl: Optional[float] = None,
                       reason: str = "") -> None:
        """Audit trail of every monitor action (and shadow verdict) -> decision journal."""
        try:
            from jarvis.observability import decision_journal as _dj
            _dj.record_monitor({"ticket": pos.ticket, "symbol": pos.symbol, "side": pos.type,
                                "comment": pos.comment, "rule": rule, "action": kind, "detail": detail,
                                "status": status, "old_sl": old_sl, "new_sl": new_sl, "reason": reason,
                                "price": getattr(pos, "current_price", None)})
        except Exception:
            pass

    def _execute_exit(self, pos: PositionSnapshot, reason: str) -> bool:
        _layer = self.LAYER_OF_REASON.get(str(reason or "").upper())
        if _layer and not self._layer_gate(pos, _layer, "CLOSE", reason):
            return False  # registry layer off/shadow: verdict recorded, position untouched
        if self._is_manual_trade(pos):
            eff_mode = self.get_manual_mode(pos.ticket)
            if eff_mode in ("AUTO_PILOT", "FULL"):
                pass  # Full AI lifecycle management permits institutional exits
            elif eff_mode == "TRAIL" and reason in ("PROXIMITY_TP_HARVEST", "NEWS_EVENT_BANK", "WEEKEND_BANK",
                                                    "WEEKEND_FLATTEN"):
                pass  # Institutional profit banking near TP or risk windows is allowed
            else:
                logger.debug(f"🛡️ Discretionary exit '{reason}' suppressed for manual trade #{pos.ticket} (mode={eff_mode})")
                return False

        # Proximity TP harvest is an institutional target fulfillment; the
        # news-window bank is a scheduled-risk protection; never suppress
        # either with the entry grace period
        open_dur_sec = self._get_position_duration_sec(pos)
        upper_reason = str(reason or "").upper()
        grace_exempt_reason = (
            reason in ("PROXIMITY_TP_HARVEST", "NEWS_EVENT_BANK", "WEEKEND_FLATTEN", "ROLLOVER_FLATTEN")
            or "REVERSAL" in upper_reason
            or "STRUCTURAL" in upper_reason
            or "DIRECTION" in upper_reason
            or "PROFIT_BANK" in upper_reason
            or "PROFIT_HARVEST" in upper_reason
            or "FLIP" in upper_reason
            or "MOMENTUM_EXHAUST" in upper_reason
        )
        is_scalp_trade = "SCALP" in str(getattr(pos, "comment", "")).upper()
        effective_grace_sec = 30.0 if is_scalp_trade else DISCRETIONARY_GRACE_PERIOD_SEC
        if not grace_exempt_reason and open_dur_sec < effective_grace_sec:
            logger.info(
                f"🛡️ GRACE PERIOD: Discretionary exit '{reason}' suppressed for #{pos.ticket} "
                f"({pos.symbol}) — age {open_dur_sec:.1f}s < {effective_grace_sec:.0f}s."
            )
            return False

        logger.info(
            f"🚪 CANONICAL EXIT: Closing #{pos.ticket} {pos.symbol} {pos.type} @ {pos.current_price:.5f} | "
            f"Reason={reason} | Duration={open_dur_sec/60:.1f}m | Floating PnL=${pos.profit:.2f}"
        )
        res = self.mt5_client.close_position(pos.ticket)
        if res and res.get("status") in ("CLOSED", "PARTIALLY_CLOSED"):
            self._remember_closed_excursions(pos.ticket)
            from jarvis.data import database
            database.TRADE_DB.set_exit_reason(pos.ticket, reason)  # why the ENGINE closed it
            return True
        return False

    # ─── Institutional Position Protocols (event window / weekend / margin) ────

    def _apply_position_protocols(self, positions, account, equity, balance, now=None):
        """Event-window de-risk, weekend floor, margin ladder.

        Runs once per monitor tick on JARVIS-magic positions only (MANUAL_MANAGEMENT_MODE
        isolation still applies to manual trades). Uses the same one-way,
        dedup-by-action-key conventions as the canonical loop, plus the broker
        stop-distance clamp via ``modify_position``'s own validation.
        """
        if now is None:
            now = datetime.now(timezone.utc)
        try:
            calendar = self._get_news_calendar_cached(now)
        except Exception:
            calendar = []

        margin_level = float(getattr(account, "margin_level", 0.0) or 0.0)

        for pos in positions:
            try:
                if self._is_manual_trade(pos):
                    eff_m = self.get_manual_mode(pos.ticket)
                    if eff_m not in ("AUTO_PILOT", "FULL", "TRAIL"):
                        continue
                symbol = pos.symbol
                # 0a. Rollover flatten: no main-engine position pays the 17:00 New York swap. Forward
                # tests keep their pre-registered exits; manual trades are never closed by this rule.
                if not str(getattr(pos, "comment", "") or "").startswith("FT_") and not self._is_manual_trade(pos):
                    from jarvis.market.sessions import minutes_to_rollover, ROLLOVER_FLATTEN_MIN
                    if ((minutes_to_rollover(now) <= ROLLOVER_FLATTEN_MIN or self._carried_over_rollover(pos, now))
                            and self._execute_exit(pos, reason="ROLLOVER_FLATTEN")):
                        continue
                # 0. Weekend flatten (highest priority, forward tests included): no algo position
                # carries a weekend gap. Retried every tick while this symbol's market is open; while
                # it is shut nothing can fill, so the operator is alerted instead. A position that
                # carried anyway is closed once the reopen spread has settled.
                from jarvis.market.sessions import SessionEngine
                to_close = SessionEngine.minutes_to_week_close(symbol, now)
                if to_close is not None:
                    if to_close <= 0.0:
                        self._alert_weekend_carry(pos)
                        continue
                    if ((to_close <= WEEKEND_FLATTEN_MIN or self._carried_over_weekend(pos, now))
                            and self._execute_exit(pos, reason="WEEKEND_FLATTEN")):
                        continue
                    # off/shadow (or a refused close) falls through to the other protocols

                digits = 5
                pip_size = 0.0001
                try:
                    from jarvis.data.symbol_registry import resolve as _res
                    _spec = _res(symbol)
                    digits = int(_spec.digits)
                    pip_size = float(_spec.pip_size)
                except Exception:
                    pass

                risk_dist = self._initial_risk_dist.get(pos.ticket, 0.0)
                if risk_dist <= 1e-6:
                    risk_dist = abs(pos.open_price - pos.sl) if pos.sl > 0 else 0.0
                if risk_dist <= 1e-6:
                    continue

                current_r = (
                    (pos.current_price - pos.open_price) if pos.type == "BUY"
                    else (pos.open_price - pos.current_price)
                ) / risk_dist
                peak_dist = self._peak_favorable_price.get(pos.ticket, pos.open_price)
                peak_r = (
                    (peak_dist - pos.open_price) if pos.type == "BUY"
                    else (pos.open_price - peak_dist)
                ) / risk_dist
                is_buy = str(pos.type).upper() == "BUY"
                new_sl = pos.sl

                # 1. Event-window de-risk
                # Forward tests keep their pre-registered exits: no event/weekend edits (margin ladder still applies).
                _is_ft = str(getattr(pos, "comment", "") or "").startswith("FT_")
                verdict = None if _is_ft else self._event_window_verdict(symbol, calendar, now)
                # Bank only once the release is out. Pre-release closing was tested and rejected
                # (reports/NEWS_RESEARCH_2026-11-17.md, N2: closing >= +0.5R before the release lost
                # on both M15 and H1), so open trades hold through the release.
                if verdict == "BANK" and peak_r >= NEWS_BANK_R and current_r >= NEWS_BANK_CURRENT_R:
                    logger.info(
                        f"📅 NEWS_WINDOW_BANK: #{pos.ticket} ({symbol} {pos.type}) "
                        f"peak={peak_r:.2f}R now={current_r:.2f}R — banking the post-release move."
                    )
                    self._execute_exit(pos, reason="NEWS_EVENT_BANK")
                    continue
                if verdict in ("BANK", "PROTECT") and current_r >= NEWS_PROTECT_FLOOR_R:
                    pos_dur = self._get_position_duration_sec(pos)
                    if pos_dur > 0 and pos_dur < 900.0:
                        # Fresh trades (< 15 min old) need room to breathe and must not be choked by pre-release ratchets
                        continue

                    buffer_dist = max(pip_size * 2.5, risk_dist * 0.05)
                    # NEWS_PROTECT_FLOOR_R is -0.25 (capping loss to 0.25R instead of 1.0R).
                    # For BUY: SL moves up to open_price - (0.25 * risk_dist) + buffer_dist
                    # For SELL: SL moves down to open_price + (0.25 * risk_dist) - buffer_dist
                    if is_buy:
                        floor = round(pos.open_price - (risk_dist * abs(NEWS_PROTECT_FLOOR_R)) + buffer_dist, digits)
                        improves = (floor > new_sl)
                    else:
                        floor = round(pos.open_price + (risk_dist * abs(NEWS_PROTECT_FLOOR_R)) - buffer_dist, digits)
                        improves = (new_sl == 0 or floor < new_sl)

                    # Sanity guard: Floor must maintain minimum distance from current price to prevent spread stop-outs
                    min_market_dist = max(pip_size * 10, risk_dist * 0.35)
                    if is_buy and (pos.current_price - floor) < min_market_dist:
                        improves = False
                    elif not is_buy and (floor - pos.current_price) < min_market_dist:
                        improves = False

                    if improves:
                        action_key = f"{floor:.{digits}f}_EVENTFLOOR"
                        if self._last_action.get(pos.ticket) != action_key:
                            logger.info(
                                f"📅 NEWS_WINDOW_FLOOR: #{pos.ticket} ({symbol} {pos.type}) "
                                f"r={current_r:.2f}R -> SL {pos.sl:.{digits}f} -> {floor:.{digits}f} "
                                "(pre-release protection floor)."
                            )
                            if self._layer_gate(pos, "news_floor", "SL", f"{floor:.{digits}f}"):
                                res = self.mt5_client.modify_position(pos.ticket, sl=floor, tp=pos.tp)
                                if res and res.get("status") in ("MODIFIED", "SUCCESS", True):
                                    self._last_action[pos.ticket] = action_key
                        continue

                # 2. Weekend floor (Friday UTC evening)
                weekend = None if _is_ft else self._weekend_verdict(pos, risk_dist, now)
                if weekend == "BANK" and current_r >= WEEKEND_BANK_R:
                    logger.info(
                        f"🧹 WEEKEND_BANK: #{pos.ticket} ({symbol} {pos.type}) r={current_r:.2f}R "
                        ">= WEEKEND_BANK_R — closing before the weekend gap."
                    )
                    self._execute_exit(pos, reason="WEEKEND_BANK")
                    continue
                if weekend == "FLOOR" and current_r >= WEEKEND_FLOOR_MIN_R:
                    buffer_dist = max(pip_size * 2.5, risk_dist * 0.05)
                    floor = round(
                        pos.open_price + buffer_dist if is_buy else pos.open_price - buffer_dist,
                        digits,
                    )
                    improves = (
                        (floor > new_sl) if is_buy
                        else (new_sl == 0 or floor < new_sl)
                    )
                    if improves:
                        action_key = f"{floor:.{digits}f}_WEEKENDFLOOR"
                        if self._last_action.get(pos.ticket) != action_key:
                            logger.info(
                                f"🧹 WEEKEND_FLOOR: #{pos.ticket} ({symbol} {pos.type}) "
                                f"r={current_r:.2f}R -> SL {pos.sl:.{digits}f} -> {floor:.{digits}f} "
                                "(breakeven floor against the weekend gap)."
                            )
                            if self._layer_gate(pos, "weekend_floor", "SL", f"{floor:.{digits}f}"):
                                res = self.mt5_client.modify_position(pos.ticket, sl=floor, tp=pos.tp)
                                if res and res.get("status") in ("MODIFIED", "SUCCESS", True):
                                    self._last_action[pos.ticket] = action_key

            except Exception as e:
                logger.error(f"Position protocol error for #{pos.ticket}: {e}", exc_info=True)

        # 3. Margin ladder (dataset-level guard; evaluated once per tick)
        self._apply_margin_ladder(positions, margin_level)

    @staticmethod
    def _carried_over_rollover(pos, now) -> bool:
        """True once ROLLOVER_CARRY_SETTLE_MIN has passed since a rollover that `pos` was open through."""
        try:
            import pandas as pd
            from jarvis.market.sessions import last_rollover, ROLLOVER_CARRY_SETTLE_MIN
            if not getattr(pos, "open_time", None):
                return False
            opened = pd.Timestamp(pos.open_time)
            opened = opened.tz_localize("UTC") if opened.tzinfo is None else opened.tz_convert("UTC")
            last = last_rollover(now)
            return opened < last and now >= last + timedelta(minutes=ROLLOVER_CARRY_SETTLE_MIN)
        except Exception:
            return False

    @staticmethod
    def _carried_over_weekend(pos, now) -> bool:
        """True once the market has been open WEEKEND_CARRY_SETTLE_MIN after a weekend that `pos`
        was open through (opened before that weekend's close)."""
        try:
            import pandas as pd
            from jarvis.market.sessions import SessionEngine
            win = SessionEngine.week_window(pos.symbol, now - timedelta(days=7))  # the weekend just past
            if win is None or not getattr(pos, "open_time", None):
                return False
            opened = pd.Timestamp(pos.open_time)
            opened = opened.tz_localize("UTC") if opened.tzinfo is None else opened.tz_convert("UTC")
            return opened < win[0] and now >= win[1] + timedelta(minutes=WEEKEND_CARRY_SETTLE_MIN)
        except Exception:
            return False

    def _alert_weekend_carry(self, pos):
        """A non-crypto algo position is still open after the weekend close: tell the operator."""
        try:
            from jarvis.config.settings import SETTINGS
            if str(getattr(SETTINGS.monitor_layers, "weekend_flatten", "enforce")).lower() != "enforce":
                return  # shadow/off chose not to act; the layer verdict is already recorded
            from jarvis.observability.alerting import AlertSeverity, dispatch_alert
            dispatch_alert(title="Position open over the weekend",
                           message=f"#{pos.ticket} {pos.symbol} {pos.type} could not be flattened before the close.",
                           severity=AlertSeverity.CRITICAL, source="PositionMonitor",
                           details={"ticket": pos.ticket, "symbol": pos.symbol},
                           event_key=f"weekend_carry_{pos.ticket}", debounce_seconds=3600.0)
        except Exception as e:
            logger.error(f"Weekend carry alert failed for #{pos.ticket}: {e}")

    def _get_news_calendar_cached(self, now):
        cached = getattr(self, "_news_calendar_cache", None)
        if cached is not None:
            fetched_at, events = cached
            if (now.timestamp() - fetched_at) < NEWS_CALENDAR_TTL_SEC:
                return events
        from jarvis.market.news import GLOBAL_NEWS_ENGINE

        events = GLOBAL_NEWS_ENGINE.get_news_calendar(
            force_refresh=False, max_wait=NEWS_MAX_WAIT_SEC
        )
        self._news_calendar_cache = (now.timestamp(), events or [])
        return self._news_calendar_cache[1]

    def _event_window_verdict(self, symbol, calendar, now):
        """BANK/PROTECT/None from the live macro calendar for this symbol.

        Only real feed events qualify (source == live_feed): acting on the
        synthetic fallback calendar would let an invented schedule decide the
        fate of real P&L.
        """
        if not calendar:
            return None
        canon = str(symbol).upper()
        try:
            from jarvis.data.symbol_registry import resolve as _res
            canon = _res(symbol).canonical.upper()
        except Exception:
            pass

        best = None
        for e in calendar:
            try:
                if str(e.get("impact", "")).upper() != "HIGH":
                    continue
                if e.get("is_fallback", False) or str(e.get("source", "")) != "live_feed":
                    continue
                if str(e.get("time_quality") or "") != "exact":
                    continue  # same rule as the entry gate: never de-risk on a guessed time
                pairs = {str(p).upper() for p in (e.get("affected_pairs") or [])}
                if canon not in pairs:
                    continue
                event_dt = datetime.fromisoformat(str(e.get("timestamp_iso")))
                start = event_dt - timedelta(minutes=NEWS_DE_RISK_PRE_MIN)
                end = event_dt + timedelta(minutes=NEWS_DE_RISK_POST_MIN)
                if start <= now <= end:
                    best = e
                    break
            except Exception:
                continue
        if best is None:
            return None
        try:
            if datetime.fromisoformat(str(best.get("timestamp_iso"))) <= now:
                return "BANK"   # release already out: bank into the aftermath
        except Exception:
            pass
        return "PROTECT"

    def _weekend_verdict(self, pos, risk_dist, now):
        current_r = (
            (pos.current_price - pos.open_price) if pos.type == "BUY"
            else (pos.open_price - pos.current_price)
        ) / max(risk_dist, 1e-6)
        if now.weekday() == 4 and now.hour >= WEEKEND_DE_RISK_HOUR:
            if current_r >= WEEKEND_BANK_R:
                return "BANK"
            if current_r >= 0.0:
                return "FLOOR"
        return None

    def _apply_margin_ladder(self, positions, margin_level):
        try:
            if margin_level > 0 and margin_level < MARGIN_LEVEL_FLATTEN:
                if time.time() - self._margin_ladder_at < 60.0:
                    return  # one close per minute: let margin recompute before the next
                algo = [p for p in positions if (not self._is_manual_trade(p)) or (self.get_manual_mode(p.ticket) in ('AUTO_PILOT', 'FULL'))]
                worst = min(algo, key=lambda p: p.profit) if algo else None
                if worst is not None and worst.profit < 0:
                    logger.warning(
                        f"🪜 MARGIN_LADDER: margin_level={margin_level:.0f}% < {MARGIN_LEVEL_FLATTEN:.0f}% — "
                        f"closing largest floating loser #{worst.ticket} ({worst.symbol})."
                    )
                    self._margin_ladder_at = time.time()
                    _res = self.mt5_client.close_position(worst.ticket)
                    if _res and _res.get("status") in ("CLOSED", "PARTIALLY_CLOSED"):
                        from jarvis.data import database
                        database.TRADE_DB.set_exit_reason(worst.ticket, "MARGIN_LADDER")  # else it reads "ENGINE"
            elif margin_level > 0 and margin_level < MARGIN_LEVEL_TIGHTEN:
                logger.warning(
                    f"🪜 MARGIN_LADDER: margin_level={margin_level:.0f}% < {MARGIN_LEVEL_TIGHTEN:.0f}% — "
                    "alert only (no automatic action below the flatten level)."
                )
        except Exception as e:
            logger.debug(f"Margin ladder skipped: {e}")

    def _maybe_nudge_near_touch_pending(
        self,
        ticket: Any,
        sym: str,
        otype: str,
        open_price: float,
        sl_price: float,
        tp_price: float,
        ctx: Any,
    ) -> None:
        """One-shot micro-nudge when price kisses within near-touch tolerance without filling and bounces."""
        if ticket is None or not hasattr(self.mt5_client, "modify_pending_order"):
            return
        try:
            t_id = int(ticket)
        except (TypeError, ValueError):
            return
        if t_id in self._pending_nudged or otype not in ("BUY_LIMIT", "SELL_LIMIT"):
            return

        c_price = getattr(ctx, "current_price", None)
        bid_px = getattr(ctx, "bid", None)
        ask_px = getattr(ctx, "ask", None)
        vol = getattr(ctx, "volatility", None)
        raw_atr = getattr(vol, "atr", None) if vol else None

        if not isinstance(c_price, (int, float)) or isinstance(c_price, bool) or c_price <= 0:
            return
        bid_val = float(bid_px) if (isinstance(bid_px, (int, float)) and not isinstance(bid_px, bool) and bid_px > 0) else float(c_price)
        ask_val = float(ask_px) if (isinstance(ask_px, (int, float)) and not isinstance(ask_px, bool) and ask_px > 0) else float(c_price)
        atr = float(raw_atr) if (isinstance(raw_atr, (int, float)) and not isinstance(raw_atr, bool) and raw_atr > 0) else (float(c_price) * 0.005)

        try:
            from jarvis.data.symbol_registry import resolve as resolve_symbol
            spec = resolve_symbol(sym)
            pip_sz = float(spec.pip_size) if getattr(spec, "pip_size", 0) > 0 else 0.0001
            digits = int(getattr(spec, "digits", 5) or 5)
            typ_spread_dist = float(getattr(spec, "typical_spread_pips", 1.5) or 1.5) * pip_sz
        except Exception:
            pip_sz, digits, typ_spread_dist = 0.0001, 5, 0.00015

        spread_dist = max(0.0, ask_val - bid_val) if ask_val > bid_val else typ_spread_dist
        near_touch_tol = min(max(pip_sz * 4.0, spread_dist * 1.5), atr * 0.15)
        bounce_retrace = max(pip_sz * 0.5, spread_dist * 0.25)

        curr_gap = (open_price - bid_val) if otype == "SELL_LIMIT" else (ask_val - open_price)
        if curr_gap <= 0:
            return

        prev_best = self._pending_best_gap.get(t_id, curr_gap)
        best_gap = min(prev_best, curr_gap)
        self._pending_best_gap[t_id] = best_gap

        now_mono = time.monotonic()
        if 0 < curr_gap <= near_touch_tol:
            self._pending_near_first_ts.setdefault(t_id, now_mono)
        first_near_ts = self._pending_near_first_ts.get(t_id)
        dwelled_near_touch = (
            first_near_ts is not None
            and (now_mono - first_near_ts) >= 45.0
            and 0 < curr_gap <= near_touch_tol * 2.5
        )
        bounced_after_touch = (
            0 < best_gap <= near_touch_tol
            and curr_gap > best_gap + bounce_retrace
            and curr_gap <= near_touch_tol * 2.5
        )
        if not (bounced_after_touch or dwelled_near_touch):
            return

        # Compute nudged limit inside near-touch range while preserving broker validity & RR >= 1.5
        shift = min(near_touch_tol, best_gap + max(pip_sz * 0.5, spread_dist * 0.25))
        if sl_price > 0:
            sl_dist_orig = abs(open_price - sl_price)
            if sl_dist_orig <= 0:
                return
            shift = min(shift, sl_dist_orig * 0.15)

        if otype == "SELL_LIMIT":
            nudged_px = round(max(ask_val + bounce_retrace, open_price - shift), digits)
            if nudged_px >= open_price:
                return
        else:
            # BUY_LIMIT fills on Ask; anchor upper bound below Ask (not Bid - retrace)
            # so tight spread pairs aren't stranded 1+ spread below Ask fill price.
            nudged_px = round(min(ask_val - bounce_retrace, open_price + shift), digits)
            if nudged_px <= open_price:
                return

        if sl_price > 0 and tp_price > 0:
            new_risk = abs(nudged_px - sl_price)
            new_reward = abs(tp_price - nudged_px)
            if new_risk <= 0 or (new_reward / new_risk) < 1.50:
                return

        self._pending_nudged.add(t_id)
        res = self.mt5_client.modify_pending_order(t_id, price=nudged_px)
        if res and res.get("status") == "MODIFIED":
            logger.info(
                f"🎯 Near-touch limit nudge #{t_id} ({sym} {otype}): {open_price:.{digits}f} -> {nudged_px:.{digits}f} "
                f"(best_gap={best_gap:.{digits}f} <= tol={near_touch_tol:.{digits}f})"
            )

    def _manage_pending_orders_tick(self):
        """Scans resting pending orders every 2s for TTL expiration, near-touch capture, runaway price, or invalidation."""
        if not hasattr(self.mt5_client, "get_pending_orders"):
            return
        try:
            pending = self.mt5_client.get_pending_orders()
            if not pending:
                self._pending_best_gap.clear()
                self._pending_near_first_ts.clear()
                self._pending_nudged.clear()
                return

            now = time.time()
            server_now = self.mt5_client.get_broker_time() if hasattr(self.mt5_client, "get_broker_time") else now
            active_tickets: Set[int] = set()
            for o in pending:
                ticket = o.get("ticket")
                if ticket is not None:
                    try:
                        active_tickets.add(int(ticket))
                    except (TypeError, ValueError):
                        pass
                setup_time = o.get("time_setup", 0)
                # Compute age: use local clock if paper mode (abs diff < 1800s), otherwise synchronize to broker server clock
                age = _pending_order_age(setup_time, now, server_now, o.get("time_setup_raw"))

                sym = o.get("symbol", "UNKNOWN")
                otype = str(o.get("type", "")).upper()
                if otype in ("2", "0") or otype == "ORDER_TYPE_BUY_LIMIT":
                    otype = "BUY_LIMIT"
                elif otype in ("3", "1") or otype == "ORDER_TYPE_SELL_LIMIT":
                    otype = "SELL_LIMIT"
                open_price = float(o.get("price_open") or o.get("price", 0.0) or 0.0)
                sl_price = float(o.get("sl", 0.0) or 0.0)
                tp_price = float(o.get("tp", 0.0) or 0.0)
                comment = str(o.get("comment", "")).upper()

                # Dynamic TTL: Scalp orders expire in 10m (600s), Day Trading in 20m (1200s), Swing in 40m (2400s)
                allowed_age = 1200.0
                if "SCALP" in comment or "SCLP" in comment:
                    allowed_age = 600.0
                elif "DAY" in comment:
                    allowed_age = 1200.0
                elif "SWING" in comment or "SWNG" in comment:
                    allowed_age = 2400.0

                cancel_reason = None
                from jarvis.market.sessions import SessionEngine
                _to_close = SessionEngine.minutes_to_week_close(sym)
                if _to_close is not None and 0.0 < _to_close <= WEEKEND_FLATTEN_MIN:  # shut: cannot cancel
                    cancel_reason = f"Weekend flatten ({_to_close:.0f} min to the week close)"
                elif age > allowed_age:
                    cancel_reason = (f"TTL expired ({age / 60.0:.1f}m > {allowed_age / 60.0:.1f}m; "
                                     f"setup={setup_time} raw={o.get('time_setup_raw')} server={server_now:.0f})")

                ctx = self._get_context(sym)
                if ctx and not cancel_reason and open_price > 0:
                    c_price = ctx.current_price
                    atr = getattr(ctx.volatility, "atr", 0.0) or (c_price * 0.005)
                    st = getattr(ctx, "structure", None)
                    mom = getattr(ctx, "momentum", None)
                    trend_score = float(getattr(mom, "trend_score", 0.0) or 0.0) if mom else 0.0

                    if "BUY" in otype:
                        # Invalidation 1: Price has dumped below stop loss before order filled
                        if sl_price > 0 and c_price <= sl_price:
                            cancel_reason = f"Structural invalidation: price ({c_price:.4f}) dropped below SL ({sl_price:.4f})"
                        # Invalidation 2: Price ran away to target or > 85% of target after placement without filling limit
                        elif tp_price > 0 and c_price >= tp_price:
                            cancel_reason = f"Runaway target reached without fill ({c_price:.4f} >= TP {tp_price:.4f})"
                        elif tp_price > 0 and tp_price > open_price and c_price >= (open_price + 0.85 * (tp_price - open_price)) and age > 60.0:
                            cancel_reason = f"Runaway target 85% reached without fill ({c_price:.4f} near TP {tp_price:.4f})"
                        # Invalidation 3: Sustained adverse structure + momentum shift after initial placement grace (90s)
                        elif (
                            age >= 90.0
                            and getattr(st, "choch", False)
                            and getattr(st, "bias", "") == "BEARISH"
                            and trend_score <= -55.0
                        ):
                            cancel_reason = f"Adverse market structure shift (choch_bear, trend_score={trend_score:.1f})"

                    elif "SELL" in otype:
                        # Invalidation 1: Price has spiked above stop loss before order filled
                        if sl_price > 0 and c_price >= sl_price:
                            cancel_reason = f"Structural invalidation: price ({c_price:.4f}) surged above SL ({sl_price:.4f})"
                        # Invalidation 2: Price ran away to target or > 85% of target after placement without filling limit
                        elif tp_price > 0 and c_price <= tp_price:
                            cancel_reason = f"Runaway target reached without fill ({c_price:.4f} <= TP {tp_price:.4f})"
                        elif tp_price > 0 and tp_price < open_price and c_price <= (open_price - 0.85 * (open_price - tp_price)) and age > 60.0:
                            cancel_reason = f"Runaway target 85% reached without fill ({c_price:.4f} near TP {tp_price:.4f})"
                        # Invalidation 3: Sustained adverse structure + momentum shift after initial placement grace (90s)
                        elif (
                            age >= 90.0
                            and getattr(st, "choch", False)
                            and getattr(st, "bias", "") == "BULLISH"
                            and trend_score >= 55.0
                        ):
                            cancel_reason = f"Adverse market structure shift (choch_bull, trend_score={trend_score:.1f})"

                    if not cancel_reason:
                        self._maybe_nudge_near_touch_pending(ticket, sym, otype, open_price, sl_price, tp_price, ctx)

                if cancel_reason:
                    logger.info(f"⏳ Auto-cancelling pending limit order #{ticket} ({sym} {otype}): {cancel_reason}")
                    cancel_res = self.mt5_client.cancel_pending_order(ticket)
                    if cancel_res and cancel_res.get("status") in ("CANCELLED", "SUCCESS", True) and getattr(self, "event_bus", None):
                        try:
                            self.event_bus.publish("PENDING_ORDER_CANCELLED", {"ticket": ticket, "symbol": sym, "reason": cancel_reason})
                        except Exception:
                            pass

            for old_t in list(self._pending_best_gap):
                if old_t not in active_tickets:
                    self._pending_best_gap.pop(old_t, None)
                    self._pending_near_first_ts.pop(old_t, None)
                    self._pending_nudged.discard(old_t)
        except Exception as e:
            logger.debug(f"_manage_pending_orders_tick error: {e}")

    def _partial_executable(self, pos: PositionSnapshot, policy) -> bool:
        """Partial possible at the broker's real min lot/step (was a hard-coded volume >= 0.02)."""
        getter = getattr(self.mt5_client, "get_symbol_trading_spec", None)
        try:
            spec = getter(pos.symbol) if callable(getter) else {}
        except Exception:
            spec = {}
        spec = spec if isinstance(spec, dict) else {}
        return _can_split(float(pos.volume), float(getattr(policy, "fast_cash_volume_pct", 0.5) or 0.5),
                          spec.get("volume_min", 0.01), spec.get("volume_step", 0.01))

    def _ensure_valid_initial_sl_dist(
        self,
        pos: PositionSnapshot,
        assigned_sl: float = 0.0,
        fallback_atr: float = 0.0,
        pip_size: float = 0.0001,
    ) -> float:
        """
        Guarantees that _initial_risk_dist[ticket] is valid, positive, and non-degenerate.
        Prevents division-by-zero or infinite R-multiples if manual or algorithmic positions
        have pos.sl == 0 or sl placed too close to open price.
        """
        sl_cand = assigned_sl if assigned_sl > 0 else pos.sl
        dist = abs(pos.open_price - sl_cand) if sl_cand > 0 else 0.0
        # A real stop defines 1R even when tight (a scalp stop is often < 0.5 ATR); only a missing
        # or degenerate stop (< 5 pips) falls back to ATR. The old 0.5-ATR floor inflated a tight
        # scalp's 1R to 1.5 ATR, so every R-based layer fired ~3-4x too late.
        min_floor = max(pip_size * 5, 1e-4)
        if dist < min_floor:
            dist = max(fallback_atr * 1.5, min_floor)
        self._initial_risk_dist[pos.ticket] = dist
        return dist

    # ── Phase-1 helpers ─────────────────────────────────────────────────────
    BAR_PEAK_REFRESH_SEC = 60.0
    MODIFY_MAX_PER_MIN = 6
    MODIFY_BACKOFF_MAX_SEC = 300.0

    def _fold_bar_extremes(self, pos: PositionSnapshot, symbol: str) -> None:
        """Widen the stored excursion extremes with M1 high/low of bars opened after entry.

        At most once per BAR_PEAK_REFRESH_SEC per ticket. M1 prices are bid; for a SELL the
        favourable low is raised by the current spread (closing side = ask), so the peak is
        never overstated. Fails quietly: the sampled peak remains the lower bound.
        """
        now = time.time()
        if now - self._bar_peak_at.get(pos.ticket, 0.0) < self.BAR_PEAK_REFRESH_SEC or not self.data_feed:
            return
        self._bar_peak_at[pos.ticket] = now
        try:
            import pandas as pd
            opened = pd.Timestamp(pos.open_time)
            opened = opened.tz_localize("UTC") if opened.tzinfo is None else opened.tz_convert("UTC")
            minutes = int(max(2, min(1440, (pd.Timestamp.now(tz="UTC") - opened).total_seconds() // 60 + 2)))
            df = self.data_feed.fetch_rates(symbol, timeframe="M1", num_bars=minutes, include_current_bar=True)
            if df is None or len(df) == 0 or "high" not in df or "low" not in df:
                return
            if "SYNTHETIC" in str((getattr(df, "attrs", None) or {}).get("data_source", "")):
                return  # generated bars must not set the peak that arms the lock and trail
            t = pd.to_datetime(df["time"], utc=True)
            after = df[t > opened]
            if len(after) == 0:
                return
            hi, lo = float(after["high"].max()), float(after["low"].min())
            spread_px = 0.0
            if "spread" in after and float(after["spread"].iloc[-1] or 0) > 0:
                pt = float((self.mt5_client.get_symbol_trading_spec(pos.symbol) or {}).get("point", 0.0) or 0.0)
                spread_px = float(after["spread"].iloc[-1]) * pt
            if pos.type == "BUY":
                self._highest_favorable_price[pos.ticket] = max(self._highest_favorable_price.get(pos.ticket, pos.open_price), hi)
                self._lowest_adverse_price[pos.ticket] = min(self._lowest_adverse_price.get(pos.ticket, pos.open_price), lo)
            else:
                fav = lo + spread_px
                self._highest_favorable_price[pos.ticket] = min(self._highest_favorable_price.get(pos.ticket, pos.open_price), fav)
                self._lowest_adverse_price[pos.ticket] = max(self._lowest_adverse_price.get(pos.ticket, pos.open_price), hi + spread_px)
        except Exception as e:
            logger.debug(f"bar-peak fold skipped for #{pos.ticket}: {e}")

    def _one_way_vs_broker(self, pos: PositionSnapshot, new_sl: float, digits: int) -> float:
        """Clamp a candidate SL so it is never looser than the broker's latest stop."""
        try:
            live = self.mt5_client.get_open_positions(pos.symbol) or []
            broker_sl = next((float(p.sl) for p in live if getattr(p, "ticket", None) == pos.ticket), 0.0)
        except Exception:
            broker_sl = 0.0
        known = [x for x in (broker_sl, float(pos.sl or 0.0)) if x > 0]
        if not known or new_sl <= 0:
            return new_sl
        ref = max(known) if pos.type == "BUY" else min(known)
        return round(max(new_sl, ref), digits) if pos.type == "BUY" else round(min(new_sl, ref), digits)

    def _modify_allowed(self, ticket: int) -> bool:
        now = time.time()
        until, _ = self._modify_backoff.get(ticket, (0.0, 0))
        if now < until:
            return False
        recent = [t for t in self._modify_times.get(ticket, []) if now - t < 60.0]
        self._modify_times[ticket] = recent
        return len(recent) < self.MODIFY_MAX_PER_MIN

    def _note_modify_result(self, ticket: int, res: Optional[Dict[str, Any]]) -> None:
        """Record a send; exponential backoff on failure (a failed modify was re-sent every 2 s)."""
        now = time.time()
        self._modify_times.setdefault(ticket, []).append(now)
        status = (res or {}).get("status")
        reason = str((res or {}).get("reason", ""))
        if status == "MODIFIED" or "No changes" in reason:
            self._modify_backoff.pop(ticket, None)
            return
        _, fails = self._modify_backoff.get(ticket, (0.0, 0))
        fails += 1
        frozen = "frozen" in reason.lower() or "freeze" in reason.lower()
        delay = min(self.MODIFY_BACKOFF_MAX_SEC, (10.0 if frozen else 4.0) * (2 ** (fails - 1)))
        self._modify_backoff[ticket] = (now + delay, fails)
        logger.warning(f"Modify #{ticket} failed ({reason or status}); backing off {delay:.0f}s (failure {fails}).")

    def _recover_open_state(self, pos: PositionSnapshot, atr: float, pip_size: float) -> None:
        """Rebuild 1R and the partial-taken flag from the broker on first sight.

        That state lives only in memory, so after a restart 1R was re-derived from
        the already-ratcheted stop (thresholds fired ~5x early, the stop jumped)
        and the partial close was taken a second time.
        """
        getter = getattr(self.mt5_client, "get_opening_order", None)
        try:
            order = getter(pos.ticket) if callable(getter) else None
        except Exception as e:  # noqa: BLE001
            order = e
        if not isinstance(order, dict):
            if getattr(self.mt5_client, "is_paper_or_offline", None) is False:
                logger.warning(f"Opening order of #{pos.ticket} not recovered ({order!r}): "
                               f"1R is taken from the current stop, which may already have been moved.")
            return
        if order["sl"] > 0:
            self._ensure_valid_initial_sl_dist(pos, order["sl"], atr, pip_size)
            self._initial_sl[pos.ticket] = order["sl"]
        if order["volume_initial"] > 0 and pos.volume < order["volume_initial"] - 1e-9:
            self._partially_closed_tickets.add(pos.ticket)

    def _should_harvest_proximity(
        self,
        progress_to_tp: float,
        current_r: float,
        bias: str,
        last_bar_open: float = 0.0,
        last_bar_close: float = 0.0,
    ) -> bool:
        """
        Prevent premature harvesting while candle momentum is still expanding into
        the resting broker TP limit order, and never clip winners below +1.15R.
        """
        if progress_to_tp < 0.92 or current_r < 1.15:
            return False
        # Only harvest early if the latest bar shows rejection/stall against our bias
        if bias == "BUY" and last_bar_open > 0 and last_bar_close > 0 and last_bar_close < last_bar_open:
            return True
        if bias == "SELL" and last_bar_open > 0 and last_bar_close > 0 and last_bar_close > last_bar_open:
            return True
        # If progress >= 97% (within spread noise of TP), harvest unconditionally
        return progress_to_tp >= 0.97

    # ─── Single-Position Logic ──────────────────────────────────────────────────


    def _extract_position_trade_style(self, pos: PositionSnapshot, atr: float = 0.0) -> str:
        """Extract trade style (SCALP, DAY_TRADING, SWING) from position comment, state, or stop geometry."""
        comment = str(getattr(pos, "comment", "") or "").upper()
        if "SCLP" in comment or "SCALP" in comment:
            return "SCALP"
        if "SWNG" in comment or "SWING" in comment:
            return "SWING"
        if "DAY" in comment or "INTRADAY" in comment:
            return "DAY_TRADING"

        if atr <= 1e-6:
            try:
                cached = self._ctx_cache.get(pos.symbol)
                if cached and cached[0] and getattr(cached[0], "volatility", None):
                    atr = float(cached[0].volatility.atr or 0.0)
                elif self.context_engine:
                    ctx_obj = self.context_engine.get_context(pos.symbol)
                    if ctx_obj and getattr(ctx_obj, "volatility", None):
                        atr = float(ctx_obj.volatility.atr or 0.0)
            except Exception:
                atr = 0.0

        # Dynamic ATR stop distance classification if manual trade
        sl_val = getattr(pos, "sl", 0.0)
        open_val = getattr(pos, "open_price", 0.0)
        try:
            sl_f = float(sl_val)
            open_f = float(open_val)
        except (TypeError, ValueError):
            sl_f = 0.0
            open_f = 0.0

        if self._is_manual_trade(pos) and sl_f > 0 and open_f > 0 and atr > 1e-6:
            sl_dist = abs(open_f - sl_f)
            atr_ratio = sl_dist / atr
            if atr_ratio < 0.85:
                return "SCALP"
            elif atr_ratio <= 2.20:
                return "DAY_TRADING"
            else:
                return "SWING"

        # Fallback to decision object if available
        decision_obj = self.state_manager.latest_decisions.get(pos.symbol) if (self.state_manager and hasattr(self.state_manager, "latest_decisions")) else None
        if decision_obj:
            d_style = str(getattr(decision_obj, "trade_style", "") or "").upper()
            if "SCALP" in d_style or "SCLP" in d_style:
                return "SCALP"
            if "DAY" in d_style or "INTRADAY" in d_style:
                return "DAY_TRADING"
            if "SWING" in d_style or "SWNG" in d_style:
                return "SWING"

        return "DAY_TRADING" if self._is_manual_trade(pos) else "SWING"

    def _manage_single_position(
        self,
        pos: PositionSnapshot,
        equity: float = 10000.0,
        balance: float = 10000.0,
        emergency_brake: bool = False,
    ):
        # Forward-test positions (comment "FT_...") follow their own pre-registered
        # rules (jarvis/forward_tests); discretionary layers here would change them.
        _phase_ret = self._pos_refresh_state(pos)
        if not isinstance(_phase_ret, PhaseDone):
            return _phase_ret
        (symbol, canon_sym, is_manual, regime, ctx, c_price, atr, spread, live_spread, spec, typical_spread,
         pip_size, digits, new_sl, new_tp, actions) = _phase_ret
        (effective_manual_mode, new_sl, new_tp, spread_blowout, open_dur_sec,
         in_grace_period, brake_floor) = self._pos_protocols(
            pos, is_manual, ctx, c_price, atr, equity, spec, digits, pip_size, new_sl, actions, new_tp,
            spread, typical_spread, emergency_brake
        )

        # The brake used to REPLACE everything below (no evaluate_exit, no peak tracking),
        # freezing the trail during the worst moments. The policy now always runs; the
        # brake's breakeven is re-applied afterwards as a one-way floor.
        _run_policy = True
        if _run_policy:
            _phase_ret = self._pos_partials_and_shield(
                pos, atr, pip_size, in_grace_period, is_manual, effective_manual_mode, symbol, regime,
                c_price, spec, digits, new_sl, actions, ctx, open_dur_sec
            )
            if not isinstance(_phase_ret, PhaseDone):
                return _phase_ret
            spec, new_sl, _lock = _phase_ret
            _phase_ret = self._pos_exit_policy(
                pos, atr, pip_size, spec, regime, symbol, digits, canon_sym, c_price, ctx, spread, new_sl,
                open_dur_sec, actions
            )
            if not isinstance(_phase_ret, PhaseDone):
                return _phase_ret
            risk_dist, pos_style, policy, favorable_dist, new_sl = _phase_ret
            _phase_ret = self._pos_milestones_and_locks(
                c_price, pos, risk_dist, policy, favorable_dist, digits, pos_style, effective_manual_mode,
                is_manual, in_grace_period, spread, pip_size, atr, symbol, canon_sym, new_sl, actions, ctx,
                open_dur_sec
            )
            if not isinstance(_phase_ret, PhaseDone):
                return _phase_ret
            discretionary, new_sl = _phase_ret
            new_sl, ml_prob, style, current_r, new_tp = self._pos_ml_adaptation(
                discretionary, new_sl, pos, ctx, regime, c_price, atr, digits, pip_size, actions, symbol,
                risk_dist, new_tp, policy
            )
            _phase_ret = self._pos_time_decay(
                pos, style, current_r, _lock, regime, ctx, balance, policy, risk_dist, digits, c_price,
                new_sl, actions, symbol
            )
            if not isinstance(_phase_ret, PhaseDone):
                return _phase_ret
            new_sl = _phase_ret[0]
        _phase_ret = self._pos_broker_clamp(
            pos, new_sl, symbol, pip_size, spread, live_spread, c_price, digits, new_tp, spec, brake_floor
        )
        if not isinstance(_phase_ret, PhaseDone):
            return _phase_ret
        new_sl, new_tp = _phase_ret
        self._pos_dispatch(
            new_sl, pos, pip_size, new_tp, is_manual, effective_manual_mode, digits, spread_blowout, actions,
            ml_prob, c_price, risk_dist, symbol
        )

    def _pos_refresh_state(self, pos):
        """Cached context, live price, ATR / spread, starting SL / TP. Forward-test positions are
        managed like any other bot position (2026-12-04: they used to be skipped, so they had no
        lock, no trail and no excursion record; their paper copies keep the unmanaged rule)."""
        symbol  = pos.symbol
        from jarvis.data.symbol_registry import resolve as _res
        try:
            canon_sym = _res(symbol).canonical
        except Exception:
            canon_sym = symbol

        is_manual = self._is_manual_trade(pos)
        regime  = self._get_cached_regime(canon_sym) or self._get_cached_regime(symbol)

        # ── Fetch (or reuse cached) market context ──────────────────────────
        ctx_style = _style_from_comment(getattr(pos, "comment", ""))
        ctx = self._get_context(canon_sym, ctx_style) or self._get_context(symbol, ctx_style)
        if ctx is None:
            if pos.ticket not in self._no_ctx_warned:  # once per position: an unmanaged trade must be visible
                self._no_ctx_warned.add(pos.ticket)
                logger.warning(f"No market context for {symbol} ({canon_sym}): #{pos.ticket} is NOT managed "
                               f"(broker stop only) until its symbol is analysed")
            return
        self._no_ctx_warned.discard(pos.ticket)

        c_price = ctx.current_price
        # A SELL closes (and its stop triggers) on the ASK: measuring it from the bid made every
        # SELL trail/lock one spread tighter than the mirror BUY.
        _ask, _bid = getattr(ctx, "ask", 0.0), getattr(ctx, "bid", 0.0)
        if (str(pos.type).upper() == "SELL" and isinstance(_ask, (int, float)) and isinstance(_bid, (int, float))
                and _ask > _bid > 0):
            c_price = float(c_price) + (float(_ask) - float(_bid))
        # Prefer the broker's own position price: MT5 reports it on the CLOSING side
        # (bid for a BUY, ask for a SELL) and the synchronizer refreshes it every 1 s,
        # while ctx.current_price is a bar close behind a 10 s context + 8 s rates cache.
        _live_px = getattr(pos, "current_price", None)
        if isinstance(_live_px, (int, float)) and _live_px > 0:
            c_price = float(_live_px)
        atr     = ctx.volatility.atr if ctx.volatility.atr > 0 else (c_price * 0.005)
        spread  = ctx.volatility.current_spread_pips

        # ── Spread blowout guard ────────────────────────────────────────────
        from jarvis.data.symbol_registry import resolve as _res
        try:
            spec = _res(symbol)
            typical_spread = spec.typical_spread_pips
            pip_size = spec.pip_size if spec.pip_size > 0 else 0.0001
            digits = spec.digits
        except Exception:
            spec = None  # readers take None (ExitPolicy.for_symbol's default); unbound crashed the tick
            typical_spread = 3.0
            pip_size = 0.0001
            digits = 5

        # The context's spread is the last bar's: one wide rollover bar deferred every stop move on
        # USDJPY for the next hour (2026-12-16). The live quote decides; the bar is the fallback.
        _live = self.mt5_client.get_live_spread(symbol) if hasattr(self.mt5_client, "get_live_spread") else None
        live_spread = isinstance(_live, (int, float)) and not isinstance(_live, bool)
        if live_spread:
            spread = float(_live) / pip_size

        new_sl  = pos.sl
        new_tp  = pos.tp
        actions = []
        return PhaseDone((
            symbol, canon_sym, is_manual, regime, ctx, c_price, atr, spread, live_spread, spec, typical_spread,
            pip_size, digits, new_sl, new_tp, actions
        ))

    def _pos_protocols(
        self, pos, is_manual, ctx, c_price, atr, equity, spec, digits, pip_size, new_sl, actions, new_tp,
        spread, typical_spread, emergency_brake
    ):
        """Manual-trade isolation, spread-blowout flag, grace period and the emergency brake."""

        # ── Manual Trade Isolation & Trailing (Master Trader AI Engine) ──────
        effective_manual_mode = self.get_manual_mode(pos.ticket) if is_manual else "ALGO"
        pos.is_manual = is_manual
        pos.monitoring_mode = effective_manual_mode
        if is_manual:
            if effective_manual_mode == "OFF":
                # Pure manual override: telemetry computed, but no auto-modifications
                pass
            else:
                missing_sl = (pos.sl <= 0 or pos.sl < 0.0001)
                missing_tp = (pos.tp <= 0 or pos.tp < 0.0001) and (missing_sl or effective_manual_mode != "PROTECT_ONLY")
                dangerously_wide_sl = False

                if not missing_sl:
                    # Loss side only: abs() read a stop trailed deep into profit as "wide" and replaced it
                    # with a stop back on the losing side of entry.
                    sl_dist = (pos.open_price - pos.sl) if pos.type == "BUY" else (pos.sl - pos.open_price)
                    dangerously_wide_sl = (sl_dist > (atr * DANGEROUS_SL_ATR_MULT)) and (effective_manual_mode != "PROTECT_ONLY")

                if missing_sl or missing_tp or dangerously_wide_sl:
                    ai_sl, ai_tp, ai_reason = self._calculate_master_trader_sl_tp(
                        pos=pos, ctx=ctx, c_price=c_price, atr=atr,
                        equity=equity, spec=spec, digits=digits, pip_size=pip_size
                    )
                    manual_modified = False
                    target_sl = pos.sl
                    target_tp = pos.tp

                    if missing_sl or dangerously_wide_sl:
                        target_sl = ai_sl
                        new_sl = ai_sl
                        actions.append(f"AI_MANUAL_SL@{new_sl:.{digits}f}")
                        manual_modified = True

                    if missing_tp:
                        target_tp = ai_tp
                        new_tp = ai_tp
                        actions.append(f"AI_MANUAL_TP@{new_tp:.{digits}f}")
                        manual_modified = True

                    # Dispatch immediate protection if SL/TP changed
                    if manual_modified and (target_sl != pos.sl or target_tp != pos.tp):
                        now_ts = time.time()
                        last_mod = self._last_modify_time.get(pos.ticket, 0.0)
                        if ((now_ts - last_mod) >= 2.0 or missing_sl or missing_tp) and self._modify_allowed(pos.ticket):
                            logger.info(
                                f"🎯 MASTER TRADER AI: Auto-placed SL/TP on Manual Trade #{pos.ticket} "
                                f"({pos.symbol} {pos.type}) -> SL: {pos.sl:.{digits}f}→{target_sl:.{digits}f} | "
                                f"TP: {pos.tp:.{digits}f}→{target_tp:.{digits}f} | Reason: {ai_reason}"
                            )
                            res = self.mt5_client.modify_position(ticket=pos.ticket, sl=target_sl, tp=target_tp)
                            self._note_modify_result(pos.ticket, res)
                            if res and res.get("status") in ("MODIFIED", "SUCCESS", True):
                                pos.sl = target_sl
                                pos.tp = target_tp
                                self._last_action[pos.ticket] = f"{target_sl:.{digits}f}_{target_tp:.{digits}f}"
                                self._last_modify_time[pos.ticket] = now_ts
                                self._ensure_valid_initial_sl_dist(pos, target_sl, atr, pip_size)
                                self._initial_tp[pos.ticket] = target_tp

        # A blowout used to `return` here, freezing peak tracking and the trail exactly
        # when the market moved fastest. Now the policy keeps running and only the broker
        # send is deferred (see dispatch); the broker-side stop still protects meanwhile.
        spread_blowout = spread > (typical_spread * SPREAD_BLOWOUT_MULT)
        if spread_blowout:
            logger.warning(f"⚠️ Spread blowout {spread:.1f} pips on #{pos.ticket} — deferring modifications.")

        # ── 180s Post-Entry Discretionary Grace Period (Spec v2.1 Refinement 3, 30s for scalps) ──
        open_dur_sec = self._get_position_duration_sec(pos)
        is_scalp_pos = "SCALP" in str(getattr(pos, "comment", "")).upper()
        effective_grace = 30.0 if is_scalp_pos else DISCRETIONARY_GRACE_PERIOD_SEC
        in_grace_period = (open_dur_sec < effective_grace)

        # ─────────────────────────────────────────────────────────────────────
        # EMERGENCY BRAKE: tighten everything to breakeven
        # ─────────────────────────────────────────────────────────────────────
        brake_floor = None
        if emergency_brake:
            new_sl = self._emergency_breakeven(pos, c_price, atr, new_sl)
            if new_sl != pos.sl:
                brake_floor = new_sl
                actions.append(f"EMERGENCY_BRAKE→BE@{new_sl:.4f}")
        return (
            effective_manual_mode, new_sl, new_tp, spread_blowout, open_dur_sec, in_grace_period,
            brake_floor
        )

    def _pos_partials_and_shield(
        self, pos, atr, pip_size, in_grace_period, is_manual, effective_manual_mode, symbol, regime, c_price,
        spec, digits, new_sl, actions, ctx, open_dur_sec
    ):
        """Steps 0-1.5: partial profit-taking and the adversarial order-flow shield."""
        if pos.ticket not in self._initial_risk_dist:
            self._recover_open_state(pos, atr, pip_size)
        # ── 0. Partial Profit-Taking (§B-2 / §B-3, Suppressed in Grace Period) ──
        if not in_grace_period and (not is_manual or effective_manual_mode in ("AUTO_PILOT", "FULL")) and pos.ticket not in self._partially_closed_tickets:  # split checked at the broker's min lot/step below
            decision_obj = self.state_manager.latest_decisions.get(symbol)
            pos_style = self._extract_position_trade_style(pos, atr=atr)
            reg_name = (regime.primary_regime.value if hasattr(regime, "primary_regime") else str(regime)) if regime else None
            _p = self._exit_policy.get(pos.ticket) or ExitPolicy.for_symbol(symbol, spec, trade_style=pos_style, regime=reg_name)
            first_target = _decision_first_target(decision_obj, pos.type, pos_style, pos.open_price)
            target_pct = self._coerce_positive_float(
                getattr(decision_obj, "first_target_volume_pct", None),
                default=getattr(_p, "fast_cash_volume_pct", PARTIAL_CLOSE_PCT),
            )
            if not (0.0 < target_pct < 1.0):
                target_pct = getattr(_p, "fast_cash_volume_pct", PARTIAL_CLOSE_PCT)

            # Frozen 1R: the live stop has already been ratcheted by milestones,
            # and measuring R against it fired the partial ~5x too early.
            risk_dist_init = self._initial_risk_dist.get(pos.ticket) or (
                abs(pos.open_price - pos.sl) if pos.sl > 0 else (atr * 1.5)
            )
            current_r = ((c_price - pos.open_price) if pos.type == "BUY" else (pos.open_price - c_price)) / max(risk_dist_init, 1e-6)
            p_trigger_r = getattr(_p, "fast_cash_r", PARTIAL_TP_TRIGGER_R)
            if first_target is None:
                first_target = (pos.open_price + (risk_dist_init * p_trigger_r)) if pos.type == "BUY" else (pos.open_price - (risk_dist_init * p_trigger_r))

            is_target_hit = getattr(_p, "profit_locks", True) and ((c_price >= first_target) if pos.type == "BUY" else (c_price <= first_target))
            if is_target_hit:
                spec = self.mt5_client.get_symbol_trading_spec(pos.symbol) if hasattr(self.mt5_client, "get_symbol_trading_spec") else {}
                vol_min = spec.get("volume_min", 0.01) if isinstance(spec, dict) else 0.01
                vol_step = spec.get("volume_step", 0.01) if isinstance(spec, dict) else 0.01
                if not isinstance(vol_min, (int, float)) or vol_min <= 0:
                    vol_min = 0.01
                if not isinstance(vol_step, (int, float)) or vol_step <= 0:
                    vol_step = 0.01
                v_dec = volume_decimals(vol_step)
                close_volume = round(round((pos.volume * target_pct) / vol_step) * vol_step, v_dec)
                remaining_volume = round(pos.volume - close_volume, v_dec)
                if close_volume >= vol_min and remaining_volume >= vol_min:
                    p_res = self.mt5_client.close_position(pos.ticket, volume=close_volume)
                    if p_res and p_res.get("status") in ("PARTIALLY_CLOSED", "CLOSED"):
                        self._partially_closed_tickets.add(pos.ticket)
                        if p_res.get("status") == "PARTIALLY_CLOSED":
                            pos.volume = remaining_volume
                        # CRITICAL FIX: Do NOT set self._be_locked here!
                        # Locking full breakeven (+buffer) immediately upon partial take chokes 40% of runners on minor pullbacks.
                        # Instead, de-risk the remaining runner by moving SL to -0.25R cushion (75% risk reduction).
                        # Because 33%-50% profit was banked at fast_cash_r (1.50R), the trade is GUARANTEED net positive:
                        # e.g., (0.33 * +1.5R) - (0.67 * 0.25R) = +0.33R net profit even on a worst-case stop-out.
                        # True breakeven (+buffer) is locked only when price achieves policy.be_trigger_r (1.80R+).
                        cushion_dist = risk_dist_init * 0.25
                        cushion_sl = round(
                            pos.open_price - cushion_dist if pos.type == "BUY" else pos.open_price + cushion_dist,
                            digits,
                        )
                        if pos.type == "BUY" and cushion_sl > new_sl and cushion_sl < c_price:
                            new_sl = cushion_sl
                            actions.append(f"PARTIAL_DERISK_SL@{new_sl:.4f}")
                        elif pos.type == "SELL" and (new_sl == 0 or cushion_sl < new_sl) and cushion_sl > c_price:
                            new_sl = cushion_sl
                            actions.append(f"PARTIAL_DERISK_SL@{new_sl:.4f}")
                else:
                    # Unsplittable at broker min lot (e.g. 0.01 lot position).
                    # Synthetic profit lock: ratchet SL to lock +0.20R cushion (or breakeven + buffer)
                    # so gains at TP1/Fast-cash R do not round-trip back into a full loss.
                    cushion_dist = risk_dist_init * 0.20
                    synth_sl = round(
                        pos.open_price + cushion_dist if pos.type == "BUY" else pos.open_price - cushion_dist,
                        digits,
                    )
                    if pos.type == "BUY" and synth_sl > new_sl and synth_sl < c_price:
                        new_sl = synth_sl
                        actions.append(f"SYNTH_PROFIT_LOCK_SL@{new_sl:.4f}")
                        self._partially_closed_tickets.add(pos.ticket)
                    elif pos.type == "SELL" and (new_sl == 0 or synth_sl < new_sl) and synth_sl > c_price:
                        new_sl = synth_sl
                        actions.append(f"SYNTH_PROFIT_LOCK_SL@{new_sl:.4f}")
                        self._partially_closed_tickets.add(pos.ticket)

        # ── 1.5 Adversarial Order Flow Shield (Suppressed in Grace Period) ────
        # The institutional lock (trading.exit_mode) manages the stop by one measured rule only.
        # Lock mode read from config too: the per-ticket policy is created further below,
        # so on a ticket's first tick the shield used to act in lock mode.
        from jarvis.config.settings import SETTINGS as _S
        _lock = (getattr(self._exit_policy.get(pos.ticket), "lock_floor_r", None) is not None
                 or str(getattr(_S.trading, "exit_mode", "")).lower() == "institutional_lock")
        if not in_grace_period and not _lock:
            shield_triggered, shield_action = self._check_adversarial_order_flow_shield(pos, ctx, c_price, atr, digits)
            if shield_triggered:
                if shield_action == "CLOSE":
                    logger.warning(
                        f"🛡️ ADVERSARIAL ORDER FLOW SHIELD: Closing underwater/flat #{pos.ticket} ({pos.symbol} {pos.type}) "
                        f"to prevent full stop-out."
                    )
                    if self._execute_exit(pos, reason="ADVERSARIAL_ORDER_FLOW_SHIELD"):
                        return
                elif shield_action is not None and isinstance(shield_action, (int, float)):
                    shield_sl = float(shield_action)
                    if pos.type == "BUY" and shield_sl > new_sl and shield_sl < c_price:
                        new_sl = shield_sl
                        actions.append(f"ADVERSARIAL_SHIELD@{new_sl:.4f}")
                    elif pos.type == "SELL" and (new_sl == 0 or shield_sl < new_sl) and shield_sl > c_price:
                        new_sl = shield_sl
                        actions.append(f"ADVERSARIAL_SHIELD@{new_sl:.4f}")
        else:
            logger.debug(f"🛡️ [GRACE_PERIOD] #{pos.ticket} ({symbol}): Discretionary shield suppressed ({open_dur_sec:.1f}s / {DISCRETIONARY_GRACE_PERIOD_SEC:.0f}s).")
        return PhaseDone((spec, new_sl, _lock))

    def _pos_exit_policy(
        self, pos, atr, pip_size, spec, regime, symbol, digits, canon_sym, c_price, ctx, spread, new_sl,
        open_dur_sec, actions
    ):
        """Step 2: canonical R-multiple stop management through the exit policy."""

        # ── 2. Canonical R-multiple stop management ─────────────────────────
        # ALL stop-ratchet arithmetic is delegated to
        # jarvis.execution.exit_policy.evaluate_exit(), which the backtester
        # also calls. Previously this block held its own horizon-adaptive
        # Stage 0/1/2 table with values that disagreed with both the backtest
        # and order_manager, so live results could never reproduce a backtest.
        #
        # 1R is frozen here on first sight of the position and never
        # recomputed, otherwise every ratchet would rescale R against the
        # *current* stop and the thresholds would silently drift.
        if pos.ticket not in self._initial_risk_dist or self._initial_risk_dist[pos.ticket] <= 1e-6:
            self._ensure_valid_initial_sl_dist(pos, pos.sl, atr, pip_size)
        risk_dist = max(self._initial_risk_dist[pos.ticket], pip_size * 5)

        # Freeze the original stop, which defines 1R for the policy.
        if pos.ticket not in self._initial_sl or self._initial_sl[pos.ticket] == 0.0:
            self._initial_sl[pos.ticket] = (
                pos.sl if pos.sl > 0
                else (pos.open_price - risk_dist if pos.type == "BUY"
                      else pos.open_price + risk_dist)
            )

        # Freeze initial Take Profit and initial monetary risk ceiling
        if pos.ticket not in self._initial_tp:
            self._initial_tp[pos.ticket] = pos.tp
        if pos.ticket not in self._initial_risk_usd:
            _pip_val = float(getattr(spec, "pip_value_per_lot", 10.0) or 10.0) if spec else 10.0
            _p_sz = float(getattr(spec, "pip_size", pip_size) or pip_size)
            _d_unit = (_pip_val / max(_p_sz, 1e-9)) if _p_sz > 0 else 100_000.0
            self._initial_risk_usd[pos.ticket] = risk_dist * _d_unit * pos.volume

        pos_style = self._extract_position_trade_style(pos, atr=atr)
        reg_name = (regime.primary_regime.value if hasattr(regime, "primary_regime") else str(regime)) if regime else None
        if pos.ticket not in self._exit_policy:
            _pol = ExitPolicy.for_symbol(symbol, spec, trade_style=pos_style, regime=reg_name)
            if getattr(pos, "is_manual", False) and getattr(pos, "monitoring_mode", "") in ("AUTO_PILOT", "FULL", "TRAIL"):
                # The hold list and gold's fixed target (be/fast-cash/trail at 1e9) are research on the
                # engine's own entries; a desk trade put on auto-pilot or trail asked for the trail.
                _pol = institutional_lock(_pol)
            elif (_pol.be_at_r == float("inf") and not getattr(pos, "is_manual", False)
                  and not str(getattr(pos, "comment", "") or "").startswith("FT_")):
                # Engine crypto closes before every rollover since 2026-12-10, so holding for the far target no
                # longer wins; this wider trail beat it in both halves of 178 live trades
                # (reports/GOLD_LOCK_SOL_PREREG_2026-12-15.md).
                # Overnight FT_ crypto keeps holding: there the hold still wins.
                _pol = replace(_pol, be_at_r=1.5, trail_r=1.0)
            self._exit_policy[pos.ticket] = _pol
        policy = self._exit_policy[pos.ticket]
        if isinstance(spread, (int, float)) and spread > 0:
            policy.spread_dist = float(spread) * pip_size  # break-even buffers cover this symbol's current spread

        if pos.ticket not in self._position_milestones:
            # 3-Tier AI Milestone initialization (TP1: Scale-Out / Fast Cash, TP2: Structure / Take Profit, TP3: Macro Runner)
            # A fixed-target policy disables fast cash with a 1e9 R sentinel: no TP1 then, not a
            # price 1e9 R away (gold drew a "TP1" line at 6,890,003,720.6 on the chart).
            m_tp1 = (None if policy.fast_cash_r >= 1e6 else
                     (pos.open_price + (risk_dist * policy.fast_cash_r)) if pos.type == "BUY" else (pos.open_price - (risk_dist * policy.fast_cash_r)))
            tp2_ratio = getattr(policy, "tp2_r", 2.0)
            tp3_ratio = getattr(policy, "tp3_r", 3.5)
            m_tp2 = pos.tp if pos.tp > 0 else ((pos.open_price + (risk_dist * tp2_ratio)) if pos.type == "BUY" else (pos.open_price - (risk_dist * tp2_ratio)))
            # A broker TP wider than tp3_r used to put the runner target BELOW TP2; keep the ladder ordered.
            tp2_dist = abs(m_tp2 - pos.open_price)
            tp3_dist = max(risk_dist * tp3_ratio, tp2_dist + 0.5 * risk_dist)
            m_tp3 = (pos.open_price + tp3_dist) if pos.type == "BUY" else (pos.open_price - tp3_dist)
            _rd = max(risk_dist, 1e-9)
            self._position_milestones[pos.ticket] = {
                "tp1": None if m_tp1 is None else round(m_tp1, digits),
                "tp2": round(m_tp2, digits),
                "tp3": round(m_tp3, digits),
                "tp2_r": tp2_dist / _rd,
                "tp3_r": tp3_dist / _rd,
                "status": "OPEN"
            }

        # Fold real M1 high/low since entry into the excursion (the research the lock
        # was tuned on replayed M1 bars; a 2 s sample misses spikes, and a restart
        # used to reset the peak to the open price).
        self._fold_bar_extremes(pos, canon_sym)

        # Track the running favourable excursion in price units.
        if pos.type == "BUY":
            prev_high = self._highest_favorable_price.get(pos.ticket, pos.open_price)
            high_price = max(prev_high, c_price)
            self._highest_favorable_price[pos.ticket] = high_price
            self._peak_favorable_price[pos.ticket] = high_price
            favorable_dist = max(0.0, high_price - pos.open_price)

            prev_low = self._lowest_adverse_price.get(pos.ticket, pos.open_price)
            low_price = min(prev_low, c_price)
            self._lowest_adverse_price[pos.ticket] = low_price
            adverse_dist = max(0.0, pos.open_price - low_price)
        else:
            prev_low = self._highest_favorable_price.get(pos.ticket, pos.open_price)
            low_price = min(prev_low, c_price)
            self._highest_favorable_price[pos.ticket] = low_price
            self._peak_favorable_price[pos.ticket] = low_price
            favorable_dist = max(0.0, pos.open_price - low_price)

            prev_high = self._lowest_adverse_price.get(pos.ticket, pos.open_price)
            high_price = max(prev_high, c_price)
            self._lowest_adverse_price[pos.ticket] = high_price
            adverse_dist = max(0.0, high_price - pos.open_price)

        # D19 — accumulate both excursions for the life of the position.
        #
        # These are SAMPLED at monitor cadence, not read from bar high/low, so
        # a spike between two scans is missed: the result is a LOWER BOUND on
        # the true intrabar extreme. That is still a measurement. The 0.0 the
        # close handler used to write was a fabricated one, and it read to any
        # downstream learner as "measured, no excursion".
        self._peak_mfe[pos.ticket] = max(self._peak_mfe.get(pos.ticket, 0.0), favorable_dist)
        self._peak_mae[pos.ticket] = max(self._peak_mae.get(pos.ticket, 0.0), adverse_dist)

        # Structural reference for the ratchet (higher-low support for a BUY,
        # lower-high resistance for a SELL). Falls back to None when the
        # structure context is unavailable, in which case the ATR trail and
        # the R-milestones still provide progressive locking.
        from jarvis.execution.exit_policy import struct_level_for
        struct_level = struct_level_for(pos.type, pos.open_price, getattr(ctx, "structure", None))

        regime_str = (regime.primary_regime.value if hasattr(regime, "primary_regime") else str(regime)) if regime else None
        exit_dec = evaluate_exit(
            side=pos.type,
            entry=pos.open_price,
            initial_sl=self._initial_sl[pos.ticket],
            current_sl=new_sl,
            tp=pos.tp,
            price=c_price,
            favorable_dist=favorable_dist,
            atr=atr,
            policy=policy,
            partial_already_taken=pos.ticket in self._partially_closed_tickets,
            be_already_locked=pos.ticket in self._be_locked,
            struct_level=struct_level,
            regime=regime_str,
            partial_executable=self._partial_executable(pos, policy),
            hold_minutes=(open_dur_sec / 60.0) if open_dur_sec else None,
            peak_favorable_dist=self._peak_mfe.get(pos.ticket),
        )
        self.exit_shadow.update(
            ticket=pos.ticket, symbol=symbol, style=pos_style, side=pos.type, entry=pos.open_price,
            initial_sl=self._initial_sl[pos.ticket], price=c_price, favorable_dist=favorable_dist, atr=atr,
            policy=policy, struct_level=struct_level, regime=regime_str,
            partial_executable=self._partial_executable(pos, policy), open_dur_sec=open_dur_sec,
            peak_favorable_dist=self._peak_mfe.get(pos.ticket))

        if exit_dec.should_close:
            _ts_r = favorable_dist / max(risk_dist, 1e-6)
            logger.info(
                f"⏰ TIME_STOP: closing #{pos.ticket} ({symbol} {pos.type}) at market "
                f"(R={_ts_r:.2f}, age={open_dur_sec/60.0:.0f} min >= policy limit "
                f"{policy.time_stop_minutes:.0f} min). Reason: {exit_dec.close_reason}"
            )
            if self._execute_exit(pos, reason="TIME_STOP"):
                return

        if exit_dec.partial_close_pct > 0.0 and pos.ticket not in self._partially_closed_tickets:
            if getattr(policy, "lock_partial_pct", 0.0) > 0.0:
                # Institutional lock: bank the half here (step 0's TP1 partial is off in this mode).
                _spec = self.mt5_client.get_symbol_trading_spec(pos.symbol) if hasattr(self.mt5_client, "get_symbol_trading_spec") else {}
                _vmin = float((_spec or {}).get("volume_min", 0.01) or 0.01) if isinstance(_spec, dict) else 0.01
                _vstep = float((_spec or {}).get("volume_step", 0.01) or 0.01) if isinstance(_spec, dict) else 0.01
                _v_dec = volume_decimals(_vstep)
                _close = round(int(pos.volume * exit_dec.partial_close_pct / _vstep + 1e-9) * _vstep, _v_dec)
                _rem = round(pos.volume - _close, _v_dec)
                if _close >= _vmin and _rem >= _vmin - 1e-9:
                    _res = self.mt5_client.close_position(pos.ticket, volume=_close)
                    if _res and _res.get("status") in ("PARTIALLY_CLOSED", "CLOSED"):
                        self._partially_closed_tickets.add(pos.ticket)
                        if _res.get("status") == "PARTIALLY_CLOSED":
                            pos.volume = _rem
                        actions.append(f"LOCK_PARTIAL_CLOSED_{_close}")
            else:
                # evaluate_exit signals *that* a partial is due; the actual lot
                # split is executed in step 0 above, so only record the intent.
                actions.append(f"PARTIAL_DUE_{exit_dec.partial_close_pct:.2f}")

        if exit_dec.new_sl and exit_dec.new_sl != new_sl:
            # Ratchets are one-way; evaluate_exit already enforces this, but we
            # re-assert it because new_sl may have been tightened upstream by
            # the emergency-brake / manual-SL / adversarial-shield steps.
            if pos.type == "BUY":
                new_sl = max(new_sl, exit_dec.new_sl) if new_sl > 0 else exit_dec.new_sl
            else:
                new_sl = min(new_sl, exit_dec.new_sl) if new_sl > 0 else exit_dec.new_sl

        if exit_dec.be_locked:
            self._be_locked.add(pos.ticket)

        for act in exit_dec.actions:
            actions.append(f"{act}@{new_sl:.{digits}f}")
        return PhaseDone((risk_dist, pos_style, policy, favorable_dist, new_sl))

    def _pos_milestones_and_locks(
        self, c_price, pos, risk_dist, policy, favorable_dist, digits, pos_style, effective_manual_mode,
        is_manual, in_grace_period, spread, pip_size, atr, symbol, canon_sym, new_sl, actions, ctx,
        open_dur_sec
    ):
        """Steps 6, 3.2-3.8: milestones, telemetry, TP locks, MFE scale-out, reversal guard."""

        # Compute current R-multiple for early defense and milestone evaluation
        current_r = ((c_price - pos.open_price) if pos.type == "BUY" else (pos.open_price - c_price)) / max(risk_dist, 1e-6)

        # ── 6. 3-Tier Milestone Progression Tracking ────────────────────
        if pos.ticket in self._position_milestones:
            # Status must follow the milestone PRICES shown to the user, not the generic policy ratios.
            _ms = self._position_milestones[pos.ticket]
            tp3_thresh = _ms.get("tp3_r", getattr(policy, "tp3_r", 3.0))
            tp2_thresh = _ms.get("tp2_r", getattr(policy, "tp2_r", 2.0))
            if current_r >= tp3_thresh:
                self._position_milestones[pos.ticket]["status"] = "TP3_RUNNER_TRAILING"
            elif current_r >= tp2_thresh:
                self._position_milestones[pos.ticket]["status"] = "TP2_HIT_PROFIT_LOCKED"
            elif current_r >= policy.fast_cash_r or pos.ticket in self._be_locked or pos.ticket in self._partially_closed_tickets:
                self._position_milestones[pos.ticket]["status"] = "TP1_HIT_BE_LOCKED"
            else:
                self._position_milestones[pos.ticket]["status"] = "OPEN"

            pos.tp1 = self._position_milestones[pos.ticket]["tp1"]
            pos.tp2 = self._position_milestones[pos.ticket]["tp2"]
            pos.tp3 = self._position_milestones[pos.ticket]["tp3"]
            pos.milestone_status = self._position_milestones[pos.ticket]["status"]

        # Push live algorithmic telemetry to StateManager so API & UI always display active status
        if self.state_manager:
            mfe_val = round(max(0.0, favorable_dist), digits)
            mae_val = round(max(0.0, self._peak_mae.get(pos.ticket, 0.0)), digits)
            self.state_manager.enrich_position_telemetry(pos.ticket, {
                "tp1": pos.tp1,
                "tp2": pos.tp2,
                "tp3": pos.tp3,
                "milestone_status": pos.milestone_status,
                "is_be_locked": pos.ticket in self._be_locked,
                "mfe": mfe_val,
                "mae": mae_val,
                "current_r": round(current_r, 2),
                "trade_style": pos_style,
                "monitoring_mode": effective_manual_mode,
                "is_manual": is_manual,
            })

        # ── 3.2 Near-TP Proximity Harvesting & Lock (Institutional TP Protection) ────
        # When price achieves >= 94% of the planned target move OR comes within proximity buffer
        # of TP (e.g. 1.5x spread or 0.10x ATR), prevent missed fills and sudden givebacks.
        #
        # A fixed-target policy (profit_locks=False, e.g. gold's 2.5R) is what the
        # backtest validated: stop and target stay put. Every discretionary lock,
        # harvest, reversal exit and TP rewrite below is live-only and would make
        # the live trade a different strategy from the one that was tested.
        locks_on = getattr(policy, "profit_locks", True)
        discretionary = locks_on and not in_grace_period
        if locks_on and pos.tp > 0:
            tp_distance = abs(pos.tp - pos.open_price)
            if tp_distance > 1e-6:
                dist_to_tp = (pos.tp - c_price) if pos.type == "BUY" else (c_price - pos.tp)
                tp_prog = favorable_dist / tp_distance
                spread_dist_val = spread * pip_size if pip_size > 0 else 0.0001
                prox_thresh = max(pip_size * 2.5, spread_dist_val * 1.5, atr * 0.10)
                if "XAU" in symbol or "GOLD" in symbol:
                    prox_thresh = max(prox_thresh, 0.40, atr * 0.12)

                target_r = tp_distance / max(risk_dist, 1e-6)
                # Issue 1 Institutional Fix: Proximity Harvesting Guard
                # Fetch latest closed bar open and close to detect stall/rejection
                last_bar_open = 0.0
                last_bar_close = 0.0
                try:
                    now_mono = time.monotonic()
                    with self._ctx_lock:
                        cached_entry = self._m5_bar_cache.get(canon_sym)
                    if cached_entry and (now_mono - cached_entry[0] < 15.0):
                        _, last_bar_open, last_bar_close = cached_entry
                    elif self.data_feed:
                        df_m5 = self.data_feed.fetch_rates(canon_sym, timeframe="M5", num_bars=2, include_current_bar=False)
                        if (df_m5 is not None and not df_m5.empty
                                and "SYNTHETIC" not in str(df_m5.attrs.get("data_source", ""))):
                            last_bar_open = float(df_m5["open"].iloc[-1])
                            last_bar_close = float(df_m5["close"].iloc[-1])
                            with self._ctx_lock:
                                if len(self._m5_bar_cache) >= 256:
                                    oldest_k = min(self._m5_bar_cache, key=lambda k: self._m5_bar_cache[k][0])
                                    self._m5_bar_cache.pop(oldest_k, None)
                                self._m5_bar_cache[canon_sym] = (now_mono, last_bar_open, last_bar_close)
                except Exception:
                    pass

                if self._should_harvest_proximity(
                    progress_to_tp=tp_prog,
                    current_r=current_r,
                    bias=pos.type,
                    last_bar_open=last_bar_open,
                    last_bar_close=last_bar_close,
                ):
                    logger.info(
                        f"🎯 PROXIMITY_TP_HARVEST: #{pos.ticket} ({pos.symbol} {pos.type}) "
                        f"within {dist_to_tp:.4f} of TP (progress={tp_prog*100:.1f}%, gain={current_r:.2f}R). "
                        f"Harvesting at market {c_price:.{digits}f} to bank profits."
                    )
                    if self._execute_exit(pos, reason="PROXIMITY_TP_HARVEST"):
                        return
                elif (dist_to_tp <= prox_thresh) or (tp_prog >= 0.92):
                    # Tight Proximity Ratchet: Lock at least 82% of target move
                    raw_prox_sl = round(
                        pos.open_price + (tp_distance * 0.82) if pos.type == "BUY"
                        else pos.open_price - (tp_distance * 0.82),
                        digits,
                    )
                    _buf = policy.buffer_distance(risk_dist)
                    if pos.type == "BUY":
                        prox_locked_sl = min(raw_prox_sl, round(c_price - _buf, digits))
                        if prox_locked_sl > new_sl and prox_locked_sl > pos.open_price:
                            new_sl = prox_locked_sl
                            actions.append(f"PROX_LOCK_82%@{new_sl:.{digits}f}")
                    else:
                        prox_locked_sl = max(raw_prox_sl, round(c_price + _buf, digits))
                        if (new_sl == 0 or prox_locked_sl < new_sl) and prox_locked_sl < pos.open_price:
                            new_sl = prox_locked_sl
                            actions.append(f"PROX_LOCK_82%@{new_sl:.{digits}f}")

        # ── 3.5 Live MFE Scale-Out & Retracement Protection (E2) ───────────
        if not locks_on:
            pass
        elif pos.type == "BUY":
            peak_mfe = self._peak_favorable_price[pos.ticket] - pos.open_price
            if peak_mfe >= (atr * 1.5):
                current_gain = c_price - pos.open_price
                giveback_pct = (peak_mfe - current_gain) / (peak_mfe + 1e-9)
                if giveback_pct >= 0.40:
                    mfe_locked_sl = round(pos.open_price + (peak_mfe * 0.50), digits)
                    if mfe_locked_sl > new_sl and mfe_locked_sl < c_price:
                        new_sl = mfe_locked_sl
                        actions.append(f"MFE_RETRACE_50%_LOCK@{new_sl:.4f}")
        elif pos.type == "SELL":
            peak_mfe = pos.open_price - self._peak_favorable_price[pos.ticket]
            if peak_mfe >= (atr * 1.5):
                current_gain = pos.open_price - c_price
                giveback_pct = (peak_mfe - current_gain) / (peak_mfe + 1e-9)
                if giveback_pct >= 0.40:
                    mfe_locked_sl = round(pos.open_price - (peak_mfe * 0.50), digits)
                    if (new_sl == 0 or mfe_locked_sl < new_sl) and mfe_locked_sl > c_price:
                        new_sl = mfe_locked_sl
                        actions.append(f"MFE_RETRACE_50%_LOCK@{new_sl:.4f}")

        # ── 3.8 Market Direction Reversal & Structural Invalidation Guard ────
        if discretionary:
            rev_sl, rev_act, should_close, rev_reason = self._check_market_direction_reversal(
                pos=pos,
                ctx=ctx,
                c_price=c_price,
                atr=atr,
                risk_dist=risk_dist,
                current_r=current_r,
                digits=digits,
                current_sl=new_sl,
                policy=policy,
                open_dur_sec=open_dur_sec,
            )
            if should_close:
                logger.warning(
                    f"🚨 MARKET DIRECTION REVERSAL EXIT: Closing #{pos.ticket} {pos.symbol} {pos.type} "
                    f"at {c_price:.5f} | Profit: +{current_r:.2f}R | Reason: {rev_reason}"
                )
                if self._execute_exit(pos, reason=rev_reason):
                    return
            elif rev_sl != new_sl and rev_act:
                new_sl = rev_sl
                actions.append(rev_act)
        return PhaseDone((discretionary, new_sl))

    def _pos_ml_adaptation(
        self, discretionary, new_sl, pos, ctx, regime, c_price, atr, digits, pip_size, actions, symbol,
        risk_dist, new_tp, policy
    ):
        """Steps 4-5.2: regime / VWAP checks and ML-driven SL / TP adaptation."""

        # ── 4. Regime, VWAP & Momentum discretionary checks (Suppressed in Grace Period) ──
        if discretionary:
            new_sl, act = self._check_regime_invalidation(
                pos, ctx, regime, c_price, atr, new_sl, digits=digits, pip_size=pip_size
            )
            if act:
                actions.append(act)

            new_sl, act = self._check_vwap_cross(pos, ctx, c_price, atr, new_sl)
            if act:
                actions.append(act)

            new_sl, act = self._check_momentum_exhaustion(pos, ctx, c_price, atr, new_sl)
            if act:
                actions.append(act)

        # ── 5. Live ML Prediction & Dynamic SL/TP Adaptation ────────────
        ml_prob: Optional[float] = None
        style = self._determine_position_style(pos, ctx)
        if self.ml_predictor is not None and ctx is not None:
            try:
                ml_feats = self.ml_predictor.extract_features(
                    context=ctx,
                    regime=regime,
                    trade_style=style,
                    tentative_bias=pos.type,
                )
                ml_prob = float(self.ml_predictor.predict_probability(ml_feats))
                if pos.ticket not in self._entry_ml_prob:
                    self._entry_ml_prob[pos.ticket] = ml_prob
            except Exception as e:
                logger.debug(f"Live ML prediction failed for #{pos.ticket} ({symbol}): {e}")
                ml_prob = None

        # ── 5.1 Dynamic Take Profit (TP) Adaptation ─────────────────────
        current_r = ((c_price - pos.open_price) if pos.type == "BUY" else (pos.open_price - c_price)) / max(risk_dist, 1e-6)
        if discretionary and ml_prob is not None:
            init_tp = self._initial_tp.get(pos.ticket, pos.tp)
            init_tp_r = abs(init_tp - pos.open_price) / max(risk_dist, 1e-6) if init_tp > 0 else 2.5
            adx_val = float(getattr(ctx.momentum, "adx", 20.0) or 20.0)
            trend_score = float(getattr(ctx.momentum, "trend_score", 0.0) or 0.0)
            trend_aligned = (pos.type == "BUY" and trend_score > 25.0) or (pos.type == "SELL" and trend_score < -25.0)

            # High ML Confidence (>=0.68) + Strong Trend: Extend TP to let winners run
            if ml_prob >= 0.68 and adx_val >= 25.0 and trend_aligned and current_r >= 1.0:
                extension_r = max(init_tp_r, min(4.5, current_r + 2.0))
                extended_tp = round(
                    pos.open_price + (risk_dist * extension_r) if pos.type == "BUY"
                    else pos.open_price - (risk_dist * extension_r),
                    digits,
                )
                if pos.type == "BUY" and (new_tp == 0 or extended_tp > new_tp):
                    new_tp = extended_tp
                    actions.append(f"ML_TP_EXTEND_{extension_r:.1f}R(p={ml_prob:.2f})")
                elif pos.type == "SELL" and (new_tp == 0 or extended_tp < new_tp):
                    new_tp = extended_tp
                    actions.append(f"ML_TP_EXTEND_{extension_r:.1f}R(p={ml_prob:.2f})")

            # (Micro runner TP extension removed: planned TP target must remain reachable)

            # Low ML Confidence (<=0.45) or Macro Divergence Check: Contract TP when in profit (>=1.0R) to bank gains before reversal
            elif (ml_prob <= 0.45 or (getattr(ctx.momentum, "divergence", "NONE") not in ("NONE", None, ""))) and current_r >= 1.0:
                contracted_r = max(current_r + 0.40, 1.50)
                if contracted_r < init_tp_r:
                    contracted_tp = round(
                        pos.open_price + (risk_dist * contracted_r) if pos.type == "BUY"
                        else pos.open_price - (risk_dist * contracted_r),
                        digits,
                    )
                    if pos.type == "BUY" and (new_tp == 0 or (contracted_tp < new_tp and contracted_tp > c_price)):
                        new_tp = contracted_tp
                        actions.append(f"ML_TP_CONTRACT_{contracted_r:.1f}R(p={ml_prob:.2f})")
                    elif pos.type == "SELL" and (new_tp == 0 or (contracted_tp > new_tp and contracted_tp < c_price)):
                        new_tp = contracted_tp
                        actions.append(f"ML_TP_CONTRACT_{contracted_r:.1f}R(p={ml_prob:.2f})")

        # ── 5.2 Dynamic ML Stop Loss (SL) Tightening ───────────────────
        if discretionary and ml_prob is not None:
            entry_prob = self._entry_ml_prob.get(pos.ticket, ml_prob)
            prob_deteriorated = (ml_prob < 0.40) or (entry_prob - ml_prob >= 0.18)

            if prob_deteriorated:
                # Require minimum +1.50R profit before allowing ML deterioration BE lock
                if current_r >= 1.50:
                    be_buf = policy.buffer_distance(risk_dist)
                    be_level = round(
                        pos.open_price + be_buf if pos.type == "BUY" else pos.open_price - be_buf,
                        digits,
                    )
                    if pos.type == "BUY" and be_level > new_sl and be_level < c_price:
                        new_sl = be_level
                        actions.append(f"ML_DETERIORATION_BE@{new_sl:.4f}(p={ml_prob:.2f})")
                    elif pos.type == "SELL" and (new_sl == 0 or be_level < new_sl) and be_level > c_price:
                        new_sl = be_level
                        actions.append(f"ML_DETERIORATION_BE@{new_sl:.4f}(p={ml_prob:.2f})")
        return new_sl, ml_prob, style, current_r, new_tp

    def _pos_time_decay(
        self, pos, style, current_r, _lock, regime, ctx, balance, policy, risk_dist, digits, c_price, new_sl,
        actions, symbol
    ):
        """Step 7: horizon-adaptive stagnation and time-decay exit."""
                # (Underwater SL halving removed: trades must be allowed structural breathing room)


        # ── 7. Horizon-Adaptive Stagnation & Time-Decay Auto-Exit ────────
        open_dur_sec = self._get_position_duration_sec(pos)
        if open_dur_sec > 0:
            # Scalp: 45 min max hold without progress (R <= 0.0) -> Close position
            from jarvis.config.settings import SETTINGS as _S
            _stag_sec = 60.0 * float(getattr(_S.trading, "scalp_stagnation_minutes", 45))  # 0 = hold to SL/TP
            if style == "SCALP" and 0 < _stag_sec <= open_dur_sec and current_r <= 0.0:
                if self._execute_exit(pos, reason="SCALP_STAGNATION"):
                    return
                # Refused (layer shadow/off, or the close failed): keep managing the stop this tick.

            # Institutional lock: only the scalp stagnation exit above is kept (measured helpful).
            elif _lock:
                pass
            # Day: 14 hours (full session) max hold without progress (R < 0.10R) -> Close position
            elif style in ("DAY_TRADING", "DAY", "INTRADAY") and open_dur_sec >= 50400.0 and current_r < 0.10:
                if self._execute_exit(pos, reason="DAY_STAGNATION"):
                    return

            # Swing: 48 hours max hold in compression -> Close position
            elif style == "SWING" and open_dur_sec >= 172800.0:
                is_comp = (
                    (getattr(ctx.volatility, "state", None) or "").upper() == "COMPRESSION"
                    or (regime and hasattr(regime, "primary_regime") and regime.primary_regime in (
                        MarketRegime.COMPRESSION, MarketRegime.CONSOLIDATION, MarketRegime.LOW_VOLATILITY, MarketRegime.RANGE
                    ))
                    or getattr(ctx.momentum, "adx", 0.0) < 18.0
                )
                if is_comp:
                    if self._execute_exit(pos, reason="SWING_COMPRESSION_STAGNATION"):
                        return

            # Fallback Regime-Adaptive Time-Decay Stale Trade Exit
            try:
                if _lock:
                    pass  # institutional lock: no time-decay exit or time-decay breakeven
                else:
                    regime_str = getattr(regime, "primary_regime", None)
                    r_name = getattr(regime_str, "value", str(regime_str or "DEFAULT")).upper()
                    if "TREND" in r_name:
                        max_stall_sec = 43200.0
                    elif "RANGE" in r_name or "LOW_VOLATILITY" in r_name:
                        max_stall_sec = 28800.0
                    elif "BREAKOUT" in r_name:
                        max_stall_sec = 21600.0
                    else:
                        max_stall_sec = 86400.0

                    if open_dur_sec >= max_stall_sec:
                        trend_score = getattr(ctx.momentum, "trend_score", 0.0)
                        profit_ratio = abs(pos.profit / (balance + 1e-9))
                        if profit_ratio < 0.005 and abs(trend_score) < 20.0:
                            if self._execute_exit(pos, reason=f"REGIME_TIME_DECAY_{r_name}"):
                                return
                        elif profit_ratio >= 0.005:
                            # Protect a stale-but-profitable trade with a breakeven floor
                            be_buffer = policy.buffer_distance(risk_dist)
                            be_cand = round(
                                pos.open_price + be_buffer if pos.type == "BUY"
                                else pos.open_price - be_buffer,
                                digits,
                            )
                            if pos.type == "BUY" and be_cand > new_sl and be_cand < c_price:
                                new_sl = be_cand
                                actions.append(f"TIME_DECAY_BE@{new_sl:.4f}")
                            elif pos.type == "SELL" and (new_sl == 0 or be_cand < new_sl) and be_cand > c_price:
                                new_sl = be_cand
                                actions.append(f"TIME_DECAY_BE@{new_sl:.4f}")
            except Exception as e:
                logger.debug(f"Regime time-decay evaluation failed for #{pos.ticket} ({symbol}): {e}")
        return PhaseDone((new_sl,))

    def _pos_broker_clamp(
        self, pos, new_sl, symbol, pip_size, spread, live_spread, c_price, digits, new_tp, spec, brake_floor
    ):
        """Step 8: monotonic ratchet, broker stop / freeze levels, risk ceiling and brake floor."""

        # Monotonic ratchet enforcement (SL can only move closer to price, NEVER loosen or move backward)
        if pos.type == "BUY":
            if pos.sl > 0 and new_sl < pos.sl:
                new_sl = pos.sl
        elif pos.type == "SELL":
            if pos.sl > 0 and new_sl > pos.sl:
                new_sl = pos.sl

        # ── 8. Broker Constraints, Clamping & Pre-Dispatch Risk Verification ─
        spec_info = {}
        if hasattr(self.mt5_client, "get_symbol_trading_spec"):
            try:
                res_spec = self.mt5_client.get_symbol_trading_spec(symbol)
                if isinstance(res_spec, dict):
                    spec_info = res_spec
            except Exception:
                spec_info = {}

        def _val_float(val, fallback: float) -> float:
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
            return fallback

        def _val_int(val, fallback: int) -> int:
            if isinstance(val, int) and not isinstance(val, bool):
                return int(val)
            return fallback

        point = _val_float(spec_info.get("point"), pip_size * 0.1 if pip_size > 0 else 0.00001)
        stops_level = _val_int(spec_info.get("trade_stops_level"), 0)
        freeze_level = _val_int(spec_info.get("trade_freeze_level"), 0)
        # the spec is cached for an hour, so its spread is only the fallback
        spread_pts = (int(round(spread * pip_size / point)) if live_spread and point > 0
                      else _val_int(spec_info.get("spread"), int(spread * 10) if spread > 0 else 0))
        min_stop_pts = max(stops_level, freeze_level, spread_pts * 2, 10)
        min_stop_dist = min_stop_pts * point

        # Ensure new_sl does not encroach inside broker stop distance
        if pos.type == "BUY":
            if new_sl >= c_price - min_stop_dist:
                new_sl = round(c_price - min_stop_dist, digits)
            if pos.sl > 0 and new_sl < pos.sl:
                new_sl = pos.sl
        else:
            if new_sl <= c_price + min_stop_dist and new_sl > 0:
                new_sl = round(c_price + min_stop_dist, digits)
            if pos.sl > 0 and new_sl > pos.sl:
                new_sl = pos.sl

        # Price is inside the broker's stop zone of the target: it has arrived. Bank it instead of
        # pushing the TP away (it used to step away on every tick and almost never fill).
        if new_tp > 0 and ((new_tp - c_price) if pos.type == "BUY" else (c_price - new_tp)) <= min_stop_dist:
            if self._execute_exit(pos, reason="TP_ZONE_HARVEST"):
                return
            new_tp = pos.tp

        # Pre-dispatch monetary risk check: modification must never increase monetary risk!
        init_risk = self._initial_risk_usd.get(pos.ticket)
        if init_risk and init_risk > 0 and new_sl > 0:
            _pip_val = float(getattr(spec, "pip_value_per_lot", 10.0) or 10.0) if spec else 10.0
            _p_sz = float(getattr(spec, "pip_size", pip_size) or pip_size)
            dollar_per_unit = (_pip_val / max(_p_sz, 1e-9)) if _p_sz > 0 else 100_000.0
            if "trade_tick_value" in spec_info and "trade_tick_size" in spec_info:
                tv = _val_float(spec_info.get("trade_tick_value"), 0.0)
                ts = _val_float(spec_info.get("trade_tick_size"), 0.0)
                if tv > 0 and ts > 0:
                    dollar_per_unit = tv / ts
            downside_dist = (pos.open_price - new_sl) if pos.type == "BUY" else (new_sl - pos.open_price)
            current_projected_risk = max(0.0, downside_dist) * dollar_per_unit * pos.volume
            is_sl_tightened = (new_sl >= pos.sl - 1e-5) if pos.type == "BUY" else (new_sl <= pos.sl + 1e-5)
            if pos.sl > 0 and is_sl_tightened:
                pass  # Structural stop distance is tighter or identical to current SL; never block tightening
            elif current_projected_risk > init_risk * 1.05:
                logger.warning(
                    f"🛡️ RISK GATE BLOCKED MODIFICATION on #{pos.ticket}: "
                    f"Projected risk ${current_projected_risk:.2f} > initial risk ${init_risk:.2f}."
                )
                new_sl = pos.sl

        # Brake floor is one-way on top of whatever the policy produced.
        if brake_floor is not None and brake_floor > 0:
            new_sl = max(new_sl, brake_floor) if pos.type == "BUY" else (min(new_sl, brake_floor) if new_sl > 0 else brake_floor)
        return PhaseDone((new_sl, new_tp))

    def _pos_dispatch(
        self, new_sl, pos, pip_size, new_tp, is_manual, effective_manual_mode, digits, spread_blowout,
        actions, ml_prob, c_price, risk_dist, symbol
    ):
        """Send the SL / TP modification when it moved enough, honouring the manual mode."""

        # ── Apply modifications if SL changes by >= 1.0 pip or TP changes by >= 2.0 pips ────
        sl_pip_diff = abs(new_sl - pos.sl) / (pip_size if pip_size > 0 else 1.0)
        sl_changed = (sl_pip_diff >= 1.0) or (pos.sl == 0 and new_sl > 0)
        tp_pip_diff = abs(new_tp - pos.tp) / (pip_size if pip_size > 0 else 1.0) if new_tp > 0 and pos.tp > 0 else 0.0
        tp_changed = tp_pip_diff >= 2.0 or (pos.tp == 0 and new_tp > 0)

        if is_manual and effective_manual_mode in ("PROTECT_ONLY", "OFF"):
            # Telemetry is fully computed, but trailing modification to broker is suppressed by policy
            pass
        elif sl_changed or tp_changed:
            new_sl = round(new_sl, digits)
            new_tp = round(new_tp, digits) if tp_changed else pos.tp
            # Loosen-proof: an earlier step this tick (news/weekend floor, brake) may have
            # moved the broker stop; never send anything looser than the broker's latest SL.
            new_sl = self._one_way_vs_broker(pos, new_sl, digits)
            action_key = f"{new_sl:.{digits}f}_{new_tp:.{digits}f}"
            if spread_blowout:
                pass  # deferred: re-evaluated next tick once the spread normalises
            elif not self._modify_allowed(pos.ticket):
                pass  # backing off after failures / per-ticket rate cap
            elif self._last_action.get(pos.ticket) != action_key:
                res = self.mt5_client.modify_position(pos.ticket, sl=new_sl, tp=new_tp)
                status = res.get("status") if res else "FAILED"
                self._note_modify_result(pos.ticket, res)
                self._record_action(pos, rule=",".join(actions) or "policy", kind="SL/TP",
                                    status=str(status), old_sl=pos.sl, new_sl=new_sl,
                                    reason=str((res or {}).get("reason", "")))
                if status == "MODIFIED":
                    # Trailing / break-even / de-risk history, one row per change.
                    from jarvis.data import database
                    database.TRADE_DB.log_sl_event(pos.ticket, pos.sl, new_sl, pos.tp, new_tp, ",".join(actions))
                if status == "MODIFIED" or (status == "FAILED" and "No changes" in str(res.get("reason", ""))):
                    self._last_action[pos.ticket] = action_key
                    log_tag = "[MANUAL]" if is_manual else "[AI-ML]"
                    ml_str = f"ML_p={ml_prob:.2f}" if ml_prob is not None else "ML_p=N/A"
                    r_now = ((c_price - pos.open_price) if pos.type == "BUY" else (pos.open_price - c_price)) / max(risk_dist, 1e-6)
                    r_str = f"R={r_now:.2f}"
                    logger.info(
                        f"✅ {log_tag} #{pos.ticket} {pos.symbol} {pos.type} | "
                        f"SL: {pos.sl:.{digits}f}→{new_sl:.{digits}f} | "
                        f"TP: {pos.tp:.{digits}f}→{new_tp:.{digits}f} | "
                        f"{ml_str} | {r_str} | Actions: {', '.join(actions)}"
                    )
                    self.event_bus.publish_sync("position_managed", {
                        "ticket": pos.ticket,
                        "symbol": symbol,
                        "is_manual": is_manual,
                        "old_sl": pos.sl,
                        "new_sl": new_sl,
                        "old_tp": pos.tp,
                        "new_tp": new_tp,
                        "ml_prob": ml_prob,
                        "current_r": round(r_now, 2),
                        "actions": actions,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    })
                else:
                    logger.warning(f"⚠️ Modify failed for #{pos.ticket}: {res}")

    # ─── SL Trailing Core ──────────────────────────────────────────────────────

    def _trail_sl(
        self,
        pos: PositionSnapshot,
        ctx: MarketContext,
        c_price: float,
        atr: float,
        current_sl: float,
        equity: float,
    ):
        """Legacy adapter over the canonical exit policy.

        Retained because external callers/tests use its ``(new_sl, actions)``
        signature. It contains NO exit arithmetic of its own — it resolves the
        policy, computes the favourable excursion, and forwards to
        :func:`jarvis.execution.exit_policy.evaluate_exit`, so any caller of this
        method gets byte-identical behaviour to the backtester.
        """
        spec = None
        try:
            from jarvis.data.symbol_registry import resolve as _res
            spec = _res(pos.symbol)
        except Exception:
            spec = None

        pos_style = self._extract_position_trade_style(pos, atr=atr)
        policy = ExitPolicy.for_symbol(pos.symbol, spec, trade_style=pos_style)
        digits = policy.digits

        if pos.type == "BUY":
            favorable_dist = max(0.0, c_price - pos.open_price)
        else:
            favorable_dist = max(0.0, pos.open_price - c_price)

        # The caller passes the *live* stop; the immutable 1R reference comes from
        # the tracking dict when available, else we fall back to the caller's stop.
        initial_sl = self._initial_sl.get(pos.ticket, current_sl)

        st = getattr(ctx, "structure", None)
        struct_level = None
        if st is not None:
            if pos.type == "BUY" and getattr(st, "higher_lows", False) and getattr(st, "demand_zone", (0, 0))[0] > 0:
                struct_level = float(st.demand_zone[0])
            elif pos.type == "SELL" and getattr(st, "lower_highs", False) and getattr(st, "supply_zone", (0, 0))[1] > 0:
                struct_level = float(st.supply_zone[1])

        dec = evaluate_exit(
            side=pos.type,
            entry=pos.open_price,
            initial_sl=initial_sl,
            current_sl=current_sl,
            tp=pos.tp,
            price=c_price,
            favorable_dist=favorable_dist,
            atr=atr,
            policy=policy,
            partial_already_taken=pos.ticket in self._partially_closed_tickets,
            be_already_locked=pos.ticket in self._be_locked,
            struct_level=struct_level,
        )
        actions = [f"{a}@{dec.new_sl:.{digits}f}" for a in dec.actions]
        return dec.new_sl, actions

    # ─── Manual Trade Handler (Master Trader AI Engine) ─────────────────────────

    def _calculate_master_trader_sl_tp(
        self,
        pos: PositionSnapshot,
        ctx: Optional[MarketContext],
        c_price: float,
        atr: float,
        equity: float,
        spec: Any,
        digits: int,
        pip_size: float,
    ) -> Tuple[float, float, str]:
        """
        Institutional Master Trader Initial SL & TP Engine for Manual Trades.
        - Structural invalidation anchor (Swing Low for BUY, Swing High for SELL on M15/H1)
        - Anti-wick volatility buffer (max(atr * 1.2, pip_size * 10))
        - Max 2.0% account equity risk ceiling (clamps SL if dollar risk exceeds safe limit)
        - Institutional opposing liquidity target (BSL/SSL) or 1:2.5 Risk-Reward ratio
        - MT5 broker stop level & tick size quantization
        """
        is_buy = (pos.type == "BUY")
        entry = float(pos.open_price if pos.open_price > 0 else c_price)
        st = getattr(ctx, "structure", None) if ctx else None
        liq = getattr(ctx, "liquidity", None) if ctx else None

        # 1. Structural Anchor for SL
        anti_wick_buffer = max(atr * 1.2, pip_size * 10.0)
        struct_sl = 0.0

        if is_buy:
            cand_levels = []
            if st is not None:
                try:
                    sw_l = float(getattr(st, "swing_low", 0.0) or 0.0)
                    if 0 < sw_l < entry:
                        cand_levels.append(sw_l)
                except (TypeError, ValueError):
                    pass
                try:
                    dz = getattr(st, "demand_zone", None)
                    if dz and isinstance(dz, (list, tuple)) and len(dz) > 0:
                        dz_val = float(dz[0])
                        if 0 < dz_val < entry:
                            cand_levels.append(dz_val)
                except (TypeError, ValueError):
                    pass
                try:
                    obs = getattr(st, "order_blocks", None)
                    if isinstance(obs, list):
                        for ob in obs:
                            if isinstance(ob, dict) and ob.get("type") == "BULLISH_ORDER_BLOCK":
                                ob_low = float(ob.get("low", 0.0) or 0.0)
                                if 0 < ob_low < entry:
                                    cand_levels.append(ob_low)
                except (TypeError, ValueError):
                    pass
            if liq is not None:
                try:
                    ssl = float(getattr(liq, "sell_side_liquidity", 0.0) or 0.0)
                    if 0 < ssl < entry:
                        cand_levels.append(ssl)
                except (TypeError, ValueError):
                    pass

            levels_in_range = [l for l in cand_levels if (entry - l) <= 3.0 * atr]
            anchor = max(levels_in_range) if levels_in_range else (entry - (atr * 1.5))
            struct_sl = anchor - anti_wick_buffer
        else:
            cand_levels = []
            if st is not None:
                try:
                    sw_h = float(getattr(st, "swing_high", 0.0) or 0.0)
                    if sw_h > entry:
                        cand_levels.append(sw_h)
                except (TypeError, ValueError):
                    pass
                try:
                    sz = getattr(st, "supply_zone", None)
                    if sz and isinstance(sz, (list, tuple)) and len(sz) > 1:
                        sz_val = float(sz[1])
                        if sz_val > entry:
                            cand_levels.append(sz_val)
                except (TypeError, ValueError):
                    pass
                try:
                    obs = getattr(st, "order_blocks", None)
                    if isinstance(obs, list):
                        for ob in obs:
                            if isinstance(ob, dict) and ob.get("type") == "BEARISH_ORDER_BLOCK":
                                ob_high = float(ob.get("high", 0.0) or 0.0)
                                if ob_high > entry:
                                    cand_levels.append(ob_high)
                except (TypeError, ValueError):
                    pass
            if liq is not None:
                try:
                    bsl = float(getattr(liq, "buy_side_liquidity", 0.0) or 0.0)
                    if bsl > entry:
                        cand_levels.append(bsl)
                except (TypeError, ValueError):
                    pass

            levels_in_range = [l for l in cand_levels if (l - entry) <= 3.0 * atr]
            anchor = min(levels_in_range) if levels_in_range else (entry + (atr * 1.5))
            struct_sl = anchor + anti_wick_buffer

        # 2. Maximum Account Risk Cap (Max 2.0% Equity Loss)
        try:
            from jarvis.data.symbol_registry import get_dollar_risk_per_price_unit
            dollar_per_unit = get_dollar_risk_per_price_unit(pos.symbol)
        except Exception:
            dollar_per_unit = 100_000.0

        if equity < 250.0:
            max_risk_usd = max(equity * 0.05, 12.0)
        elif equity < 500.0:
            max_risk_usd = max(equity * 0.04, 18.0)
        elif equity < 1000.0:
            max_risk_usd = max(equity * 0.03, 25.0)
        else:
            max_risk_usd = max(equity * 0.02, 50.0)
        max_dist = max_risk_usd / max(dollar_per_unit * pos.volume, 1e-6)

        if is_buy:
            final_sl = max(struct_sl, entry - max_dist)
        else:
            final_sl = min(struct_sl, entry + max_dist)

        # 3. Take Profit Calculation (Opposing Liquidity or 1:2.5+ R:R)
        effective_sl = pos.sl if pos.sl > 0 else final_sl
        risk_dist = max(abs(entry - effective_sl), pip_size * 10.0)

        target_tp = 0.0
        if is_buy:
            min_tp = entry + (risk_dist * 2.5)
            cand_tp = []
            try:
                bsl = float(getattr(liq, "buy_side_liquidity", 0.0) or 0.0) if liq else 0.0
                if bsl >= min_tp:
                    cand_tp.append(bsl)
            except (TypeError, ValueError):
                pass
            try:
                sz = getattr(st, "supply_zone", None) if st else None
                if sz and isinstance(sz, (list, tuple)) and len(sz) > 1:
                    sz_top = float(sz[1])
                    if sz_top >= min_tp:
                        cand_tp.append(sz_top)
            except (TypeError, ValueError):
                pass
            target_tp = (min(cand_tp) - (atr * 0.2)) if cand_tp else min_tp
        else:
            min_tp = entry - (risk_dist * 2.5)
            cand_tp = []
            try:
                ssl = float(getattr(liq, "sell_side_liquidity", 0.0) or 0.0) if liq else 0.0
                if 0 < ssl <= min_tp:
                    cand_tp.append(ssl)
            except (TypeError, ValueError):
                pass
            try:
                dz = getattr(st, "demand_zone", None) if st else None
                if dz and isinstance(dz, (list, tuple)) and len(dz) > 0:
                    dz_bot = float(dz[0])
                    if 0 < dz_bot <= min_tp:
                        cand_tp.append(dz_bot)
            except (TypeError, ValueError):
                pass
            target_tp = (max(cand_tp) + (atr * 0.2)) if cand_tp else min_tp

        # 4. Broker Stops Level & Quantization
        if hasattr(self.mt5_client, "get_symbol_trading_spec"):
            sym_info = self.mt5_client.get_symbol_trading_spec(pos.symbol)
        elif hasattr(self.mt5_client, "get_symbol_info"):
            sym_info = self.mt5_client.get_symbol_info(pos.symbol)
        else:
            sym_info = {}
        if not isinstance(sym_info, dict):
            sym_info = {}
        try:
            point = float(sym_info.get("point") or (10 ** -digits))
        except (TypeError, ValueError):
            point = 10 ** -digits
        try:
            tick_sz = float(sym_info.get("trade_tick_size") or sym_info.get("point") or point)
        except (TypeError, ValueError):
            tick_sz = point
        try:
            stops_lvl = float(sym_info.get("trade_stops_level") or 0.0)
        except (TypeError, ValueError):
            stops_lvl = 0.0
        try:
            freeze_lvl = float(sym_info.get("freeze_level") or 0.0)
        except (TypeError, ValueError):
            freeze_lvl = 0.0
        min_dist = max(stops_lvl, freeze_lvl, 5.0) * point + (pip_size * 2.0)

        if is_buy:
            final_sl = min(final_sl, c_price - min_dist)
            target_tp = max(target_tp, c_price + min_dist)
        else:
            final_sl = max(final_sl, c_price + min_dist)
            target_tp = min(target_tp, c_price - min_dist)

        def _quantize(p: float) -> float:
            if tick_sz > 0:
                return round(round(p / tick_sz) * tick_sz, digits)
            return round(p, digits)

        final_sl = _quantize(final_sl)
        target_tp = _quantize(target_tp)
        rr = abs(target_tp - entry) / max(risk_dist, 1e-6)
        reason = f"MASTER_TRADER_AI(SL={final_sl}, TP={target_tp}, R:R={rr:.1f})"
        return final_sl, target_tp, reason

    # ─── Regime Invalidation ────────────────────────────────────────────────────

    def _check_regime_invalidation(
        self,
        pos: PositionSnapshot,
        ctx: MarketContext,
        regime: Optional[Any],
        c_price: float,
        atr: float,
        current_sl: float,
        digits: int = 4,
        pip_size: float = 0.0001,
    ):
        """If the market regime flips strongly against a winning trade (>= +0.75R), lock 50% of floating profit."""
        if regime is None:
            return current_sl, None

        try:
            regime_str = regime.primary_regime.value if hasattr(regime, "primary_regime") else str(regime)
            confidence = getattr(regime, "confidence", 0.0)

            if confidence < REGIME_INVALIDATION_CONFIDENCE:
                return current_sl, None

            is_invalidated = False
            if pos.type == "BUY" and ("BEAR" in regime_str or "REVERSAL" in regime_str):
                is_invalidated = True
            elif pos.type == "SELL" and ("BULL" in regime_str or "REVERSAL" in regime_str):
                is_invalidated = True

            if is_invalidated:
                profit_pips = (c_price - pos.open_price) if pos.type == "BUY" else (pos.open_price - c_price)
                risk_dist = self._initial_risk_dist.get(pos.ticket, atr * 1.5)
                min_sl_step = max(float(pip_size or 0.0001), 10.0 ** (-digits))
                # Ratchet on regime invalidation once secured >= 0.75R profit;
                # underwater positions retain structural SL breathing room (no half-SL choking).
                if profit_pips >= (risk_dist * 0.75):
                    if pos.type == "BUY":
                        candidate = round(pos.open_price + (profit_pips * 0.50), digits)
                        if candidate > current_sl and (candidate - current_sl) >= min_sl_step:
                            logger.info(
                                f"🔄 Regime invalidation for #{pos.ticket} ({regime_str} conf={confidence:.2f}) → "
                                f"50% profit lock @ {candidate:.{digits}f}"
                            )
                            return candidate, f"REGIME_INVALIDATION@{candidate:.{digits}f}"
                    else:
                        candidate = round(pos.open_price - (profit_pips * 0.50), digits)
                        if (current_sl == 0 or (candidate < current_sl and (current_sl - candidate) >= min_sl_step)):
                            logger.info(
                                f"🔄 Regime invalidation for #{pos.ticket} ({regime_str} conf={confidence:.2f}) → "
                                f"50% profit lock @ {candidate:.{digits}f}"
                            )
                            return candidate, f"REGIME_INVALIDATION@{candidate:.{digits}f}"
        except Exception as e:
            logger.debug(f"Regime invalidation check failed for #{pos.ticket}: {e}")

        return current_sl, None

    # ─── VWAP Cross Awareness ───────────────────────────────────────────────────

    def _check_vwap_cross(
        self,
        pos: PositionSnapshot,
        ctx: MarketContext,
        c_price: float,
        atr: float,
        current_sl: float,
    ):
        """If price crosses VWAP against the trade direction, warn and optionally tighten once in solid profit (>=1.5R)."""
        vwap = getattr(ctx, "vwap", 0.0)
        if not isinstance(vwap, (int, float)) or isinstance(vwap, bool) or vwap <= 0:
            return current_sl, None

        risk_dist = self._initial_risk_dist.get(pos.ticket, atr * 1.5)
        min_profit_dist = max(risk_dist * 0.80, atr * 0.60)

        if pos.type == "BUY" and c_price < vwap:
            profit_pips = c_price - pos.open_price
            if profit_pips >= min_profit_dist:
                candidate = pos.open_price + (profit_pips * 0.50)
                if candidate > current_sl:
                    logger.info(f"📊 VWAP cross (below) on BUY #{pos.ticket} → 50% profit lock @ {candidate:.4f}")
                    return candidate, f"VWAP_CROSS_50%@{candidate:.4f}"

        elif pos.type == "SELL" and c_price > vwap:
            profit_pips = pos.open_price - c_price
            if profit_pips >= min_profit_dist:
                candidate = pos.open_price - (profit_pips * 0.50)
                if current_sl == 0 or candidate < current_sl:
                    logger.info(f"📊 VWAP cross (above) on SELL #{pos.ticket} → 50% profit lock @ {candidate:.4f}")
                    return candidate, f"VWAP_CROSS_50%@{candidate:.4f}"

        return current_sl, None

    # ─── Momentum Exhaustion ───────────────────────────────────────────────────

    def _check_momentum_exhaustion(
        self,
        pos: PositionSnapshot,
        ctx: MarketContext,
        c_price: float,
        atr: float,
        current_sl: float,
    ):
        """If trend_score flips sign against trade once in solid profit (>=1.5R), lock 50% profit safely."""
        raw_score = getattr(ctx.momentum, "trend_score", 0.0) if hasattr(ctx, "momentum") else 0.0
        trend_score = float(raw_score) if isinstance(raw_score, (int, float)) and not isinstance(raw_score, bool) else 0.0
        profit_pips = (
            (c_price - pos.open_price) if pos.type == "BUY"
            else (pos.open_price - c_price)
        )
        risk_dist = self._initial_risk_dist.get(pos.ticket, atr * 1.5)
        min_profit_dist = max(risk_dist * 0.65, atr * 0.50)

        if profit_pips < min_profit_dist:
            return current_sl, None

        if pos.type == "BUY" and trend_score < -20:
            candidate = pos.open_price + (profit_pips * 0.50)
            if candidate > current_sl:
                logger.info(f"⚡ Momentum exhaustion (score={trend_score}) BUY #{pos.ticket} → 50% lock @ {candidate:.4f}")
                return candidate, f"MOMENTUM_EXHAUST@{candidate:.4f}"

        elif pos.type == "SELL" and trend_score > 20:
            candidate = pos.open_price - (profit_pips * 0.50)
            if current_sl == 0 or candidate < current_sl:
                logger.info(f"⚡ Momentum exhaustion (score={trend_score}) SELL #{pos.ticket} → 50% lock @ {candidate:.4f}")
                return candidate, f"MOMENTUM_EXHAUST@{candidate:.4f}"

        return current_sl, None

    # ─── Market Direction Reversal & Structural Invalidation Guard ───────────

    def _check_market_direction_reversal(
        self,
        pos: PositionSnapshot,
        ctx: Optional[MarketContext],
        c_price: float,
        atr: float,
        risk_dist: float,
        current_r: float,
        digits: int,
        current_sl: float,
        policy: Any,
        open_dur_sec: float = 9999.0,
    ) -> Tuple[float, Optional[str], bool, Optional[str]]:
        """
        Institutional Profit Booking & Direction Reversal Defense:
        Detects Change of Character (CHoCH), Break of Structure (BOS),
        candlestick reversal, macro divergence, liquidity sweeps, and momentum shifts against an active trade.

        Guarantees:
        - Phase 0 (-0.75R <= current_r < 0.20R): Early Structural Thesis Invalidation.
          If an open trade suffers confirmed opposite CHoCH/BOS + sweep rejection/adverse momentum,
          executes early discretionary market exit to CUT LOSS EARLY (saving 60-75% stop loss capital).
        - Phase 1 (+0.50R <= current_r < 1.0R): On opposite CHoCH / structural shift or
          adverse momentum, immediately move SL to breakeven + buffer (locks zero-loss).
        - Phase 2 (+1.0R <= current_r < 1.80R): On multi-factor reversal (e.g. CHoCH +
          divergence/momentum), executes discretionary market exit to BANK solid profit.
          On single reversal factor, ratchets SL to lock >= +0.50R profit.
        - Phase 3 (current_r >= 1.80R): On opposite structural shift, executes discretionary
          market exit or locks >= 70% of peak floating profit.

        Returns: (candidate_sl, action_str, should_close, close_reason)
        """
        if ctx is None:
            return current_sl, None, False, None

        try:
            is_buy = (pos.type == "BUY")
            reversal_signals: List[str] = []

            # 1. Structure: Change of Character (CHoCH) or Break of Structure (BOS)
            struct = getattr(ctx, "structure", None)
            if struct is not None:
                choch = getattr(struct, "choch", False)
                choch_type = str(getattr(struct, "choch_type", "NONE") or "").upper()
                bos = getattr(struct, "bos", False)
                bos_type = str(getattr(struct, "bos_type", "NONE") or "").upper()
                struct_bias = str(getattr(struct, "bias", "NEUTRAL") or "").upper()

                # CHoCH, BOS and bias all derive from the same close-beyond-last-swing
                # test (market_structure.py), so one adverse break is ONE signal.
                # Counted as three, a single H1 wick satisfied the multi-factor
                # thresholds alone and closed trades at market in every profit phase.
                adverse = "BEAR" if is_buy else "BULL"
                hits = [
                    name for name, on in (
                        (f"CHOCH({choch_type})", choch and adverse in choch_type),
                        (f"BOS({bos_type})", bos and adverse in bos_type),
                        ("BIAS", struct_bias == f"{adverse}ISH"),
                    ) if on
                ]
                if hits:
                    reversal_signals.append(f"{adverse}ISH_STRUCT_BREAK({'+'.join(hits)})")

            # 2. Momentum: Strong Trend Score Inversion & Divergence
            mom = getattr(ctx, "momentum", None)
            if mom is not None:
                trend_score = float(getattr(mom, "trend_score", 0.0) or 0.0)
                divergence = str(getattr(mom, "divergence", "NONE") or "").upper()

                if is_buy:
                    if trend_score <= -25.0:
                        reversal_signals.append(f"ADVERSE_MOMENTUM({trend_score:.0f})")
                    if "BEAR" in divergence:
                        reversal_signals.append(f"DIVERGENCE({divergence})")
                else:
                    if trend_score >= 25.0:
                        reversal_signals.append(f"ADVERSE_MOMENTUM(+{trend_score:.0f})")
                    if "BULL" in divergence:
                        reversal_signals.append(f"DIVERGENCE({divergence})")

            # 3. Candlestick Price Action Reversal
            candle = getattr(ctx, "candlestick_pattern", {})
            if isinstance(candle, dict) and candle:
                c_dir = str(candle.get("direction", "") or candle.get("bias", "")).upper()
                c_pat = candle.get("pattern_name", candle.get("pattern", "UNKNOWN"))
                if is_buy and "BEAR" in c_dir:
                    reversal_signals.append(f"CANDLE_REVERSAL({c_pat})")
                elif (not is_buy) and "BULL" in c_dir:
                    reversal_signals.append(f"CANDLE_REVERSAL({c_pat})")

            # 4. Multi-Timeframe Alignment Flip
            mtf = getattr(ctx, "mtf_alignment", {})
            if isinstance(mtf, dict) and mtf:
                m5_bias = str(mtf.get("M5", "")).upper()
                m15_bias = str(mtf.get("M15", "")).upper()
                if is_buy and ("BEAR" in m5_bias and "BEAR" in m15_bias):
                    reversal_signals.append("MTF_M5_M15_BEARISH")
                elif (not is_buy) and ("BULL" in m5_bias and "BULL" in m15_bias):
                    reversal_signals.append("MTF_M5_M15_BULLISH")

            # 5. Liquidity Sweep Rejection (SMC/ICT §1)
            liq = getattr(ctx, "liquidity", None)
            if liq is not None and getattr(liq, "sweep_detected", False):
                sweep_type = str(getattr(liq, "sweep_type", "") or "").upper()
                if is_buy and "BEARISH_SWEEP" in sweep_type:
                    reversal_signals.append("BSL_SWEEP_REJECTION")
                elif (not is_buy) and "BULLISH_SWEEP" in sweep_type:
                    reversal_signals.append("SSL_SWEEP_REJECTION")

            # 6. Order Flow Counter-Delta & Absorption (Institutional Tape)
            of_data = getattr(ctx, "order_flow", {})
            if isinstance(of_data, dict) and of_data:
                delta_score = float(of_data.get("delta_score", 0.0) or 0.0)
                absorption_trap = str(of_data.get("absorption_trap", "") or "").upper()
                if is_buy and (delta_score <= -45.0 or "SELLER_ABSORPTION" in absorption_trap or "BEARISH_ABSORPTION" in absorption_trap):
                    reversal_signals.append(f"ORDER_FLOW_ABSORPTION({delta_score:.0f})")
                elif (not is_buy) and (delta_score >= 45.0 or "BUYER_ABSORPTION" in absorption_trap or "BULLISH_ABSORPTION" in absorption_trap):
                    reversal_signals.append(f"ORDER_FLOW_ABSORPTION(+{delta_score:.0f})")

            if not reversal_signals:
                return current_sl, None, False, None

            sig_summary = ", ".join(reversal_signals)
            has_structural_break = any("CHOCH" in s or "BOS" in s for s in reversal_signals)
            signal_count = len(reversal_signals)

            # ── PHASE 0: Early Structural Thesis Invalidation (current_r < 0.20R) ──
            if current_r < 0.20:
                # Decisive structural breakdown only after minimum setup dwell (>= 15m)
                # and meaningful adverse move (<= -0.50R) so normal noise cannot whipsaw.
                is_momentum_wreck = (
                    open_dur_sec >= 900.0
                    and "ADVERSE_MOMENTUM" in sig_summary
                    and "MTF" in sig_summary
                    and signal_count >= 3
                    and current_r <= -0.55
                )
                if (open_dur_sec >= 900.0 and has_structural_break and signal_count >= 3 and current_r <= -0.50) or is_momentum_wreck:
                    return current_sl, None, True, f"STRUCTURAL_THESIS_INVALIDATION({current_r:.2f}R | {sig_summary})"
                return current_sl, None, False, None

            # ── PHASE 0.5: Early Profit Protection (+0.20R <= current_r < +0.50R) ─
            # When trade has positive gain and confirmed structural reversal forms:
            # Lock breakeven or bank remaining profit so it never becomes a loss.
            if current_r < 0.50:
                if has_structural_break and signal_count >= 3:
                    return current_sl, None, True, f"DIRECTION_REVERSAL_PROFIT_HARVEST(+{current_r:.2f}R | {sig_summary})"
                elif has_structural_break or signal_count >= 2:
                    buf = policy.buffer_distance(risk_dist) if hasattr(policy, "buffer_distance") else min(atr * 0.10, risk_dist * 0.10)
                    be_sl = round(pos.open_price + buf if is_buy else pos.open_price - buf, digits)
                    if (is_buy and be_sl > current_sl) or ((not is_buy) and (current_sl == 0 or be_sl < current_sl)):
                        return be_sl, f"REVERSAL_DEFENSE_BE@{be_sl:.4f}({sig_summary})", False, None
                return current_sl, None, False, None

            # ── PHASE 3: High Profit Runner (current_r >= 1.80R) ──────────────────
            if current_r >= 1.80:
                if has_structural_break or signal_count >= 2:
                    return current_sl, None, True, f"RUNNER_REVERSAL_EXIT(+{current_r:.2f}R | {sig_summary})"
                profit_dist = (c_price - pos.open_price) if is_buy else (pos.open_price - c_price)
                lock_dist = profit_dist * 0.70
                candidate = round(pos.open_price + lock_dist if is_buy else pos.open_price - lock_dist, digits)
                if (is_buy and candidate > current_sl) or ((not is_buy) and (current_sl == 0 or candidate < current_sl)):
                    return candidate, f"RUNNER_REVERSAL_LOCK_70%@{candidate:.4f}", False, None

            # ── PHASE 2: Solid Profit (+1.0R <= current_r < 1.80R) ───────────────
            elif current_r >= 1.0:
                # Discretionary market close on confirmed reversal (structural break + 2+ signals, or 3+ signals)
                if (has_structural_break and signal_count >= 2) or signal_count >= 3:
                    return current_sl, None, True, f"DIRECTION_REVERSAL_BANK(+{current_r:.2f}R | {sig_summary})"

                # Otherwise ratchet SL to lock at least +0.50R profit
                profit_dist = (c_price - pos.open_price) if is_buy else (pos.open_price - c_price)
                lock_dist = max(risk_dist * 0.50, profit_dist * 0.50)
                candidate = round(pos.open_price + lock_dist if is_buy else pos.open_price - lock_dist, digits)
                if (is_buy and candidate > current_sl) or ((not is_buy) and (current_sl == 0 or candidate < current_sl)):
                    return candidate, f"REVERSAL_LOCK_50%@{candidate:.4f}", False, None

            # ── PHASE 1: Established Profit (+0.50R <= current_r < 1.0R) ─────────
            else:
                # Discretionary market close on strong confluent reversal to bank profit
                if signal_count >= 3 or (has_structural_break and any("MOMENTUM" in s or "SWEEP" in s or "ABSORPTION" in s for s in reversal_signals)):
                    return current_sl, None, True, f"DIRECTION_REVERSAL_PROFIT_HARVEST(+{current_r:.2f}R | {sig_summary})"
                # Ratchet to breakeven if there is an opposite structural shift or confluent reversal
                if has_structural_break or signal_count >= 2:
                    buf = policy.buffer_distance(risk_dist) if hasattr(policy, "buffer_distance") else min(atr * 0.10, risk_dist * 0.10)
                    be_sl = round(pos.open_price + buf if is_buy else pos.open_price - buf, digits)
                    if (is_buy and be_sl > current_sl) or ((not is_buy) and (current_sl == 0 or be_sl < current_sl)):
                        return be_sl, f"REVERSAL_DEFENSE_BE@{be_sl:.4f}({sig_summary})", False, None

        except Exception as e:
            logger.debug(f"_check_market_direction_reversal error for #{pos.ticket}: {e}")

        return current_sl, None, False, None

    # ─── Emergency Breakeven ───────────────────────────────────────────────────

    def _apply_portfolio_protections(self, positions: List[PositionSnapshot], emergency_brake: bool) -> None:
        """Protections that apply to EVERY algo position, forward tests included.

        1. Missing broker stop -> place an emergency SL (EMERGENCY_SL_ATR_MULT x ATR):
           the broker-side stop is the real protection while the bot or terminal is down.
        2. Emergency brake (floating DD >= FLOAT_DD_EMERGENCY_PCT): forward-test positions in
           profit get the same breakeven floor as bot positions. Their own exits are untouched
           otherwise (they follow pre-registered research rules).
        Manual trades are left to their own mode.
        """
        for pos in positions:
            try:
                if self._is_manual_trade(pos):
                    continue
                is_ft = str(getattr(pos, "comment", "") or "").startswith("FT_")
                if float(pos.sl or 0.0) <= 0:
                    self._place_emergency_stop(pos)
                elif emergency_brake and is_ft:
                    ctx = self._get_context(self._canon(pos.symbol), self._style_of(pos))
                    atr = float(getattr(getattr(ctx, "volatility", None), "atr", 0.0) or 0.0) if ctx else 0.0
                    if atr <= 0:
                        continue
                    target = self._emergency_breakeven(pos, float(pos.current_price), atr, float(pos.sl))
                    target = self._one_way_vs_broker(pos, target, self._digits(pos.symbol))
                    if abs(target - float(pos.sl)) > 1e-12 and self._modify_allowed(pos.ticket):
                        res = self.mt5_client.modify_position(pos.ticket, sl=target, tp=pos.tp)
                        self._note_modify_result(pos.ticket, res)
                        self._record_action(pos, rule="EMERGENCY_BRAKE_FT", kind="SL",
                                            status=str((res or {}).get("status")), old_sl=pos.sl, new_sl=target,
                                            reason=str((res or {}).get("reason", "")))
            except Exception as e:
                logger.error(f"Portfolio protection error for #{pos.ticket}: {e}", exc_info=True)

    def _place_emergency_stop(self, pos: PositionSnapshot) -> None:
        if not self._modify_allowed(pos.ticket):
            return
        ctx = self._get_context(self._canon(pos.symbol), self._style_of(pos))
        atr = float(getattr(getattr(ctx, "volatility", None), "atr", 0.0) or 0.0) if ctx else 0.0
        if atr <= 0:
            logger.error(f"🚨 MISSING_SL: #{pos.ticket} ({pos.symbol}) has no broker stop and no ATR to place one.")
            return
        dist = EMERGENCY_SL_ATR_MULT * atr
        sl = round(pos.open_price - dist if pos.type == "BUY" else pos.open_price + dist, self._digits(pos.symbol))
        px = float(pos.current_price or pos.open_price)
        # Already beyond that level: protect from the current price instead of an instant stop-out.
        if (pos.type == "BUY" and sl >= px) or (pos.type == "SELL" and sl <= px):
            sl = round(px - dist if pos.type == "BUY" else px + dist, self._digits(pos.symbol))
        logger.error(f"🚨 MISSING_SL: #{pos.ticket} ({pos.symbol} {pos.type}) had no broker stop; placing {sl}.")
        res = self.mt5_client.modify_position(pos.ticket, sl=sl, tp=pos.tp)
        self._note_modify_result(pos.ticket, res)
        self._record_action(pos, rule="MISSING_SL_EMERGENCY", kind="SL", status=str((res or {}).get("status")),
                            old_sl=pos.sl, new_sl=sl, reason=str((res or {}).get("reason", "")))

    def _canon(self, symbol: str) -> str:
        try:
            from jarvis.data.symbol_registry import resolve as _res
            return _res(symbol).canonical
        except Exception:
            return symbol

    def _style_of(self, pos: PositionSnapshot) -> str:
        try:
            return self._extract_position_trade_style(pos)
        except Exception:
            return "SWING"

    def _digits(self, symbol: str) -> int:
        try:
            return int((self.mt5_client.get_symbol_trading_spec(symbol) or {}).get("digits", 5) or 5)
        except Exception:
            return 5

    def _emergency_breakeven(
        self,
        pos: PositionSnapshot,
        c_price: float,
        atr: float,
        current_sl: float,
    ) -> float:
        """Tighten SL to breakeven (entry ± small buffer) as fast as possible."""
        if pos.type == "BUY":
            # If trade is underwater, setting SL to entry+buffer places SL above current price!
            if c_price <= pos.open_price:
                return current_sl
            be = pos.open_price + (atr * 0.05)
            cand = min(c_price - (atr * 0.1), max(be, current_sl))
            return max(cand, current_sl) if current_sl > 0 else cand
        else:
            # If trade is underwater, setting SL to entry-buffer places SL below current price!
            if c_price >= pos.open_price:
                return current_sl
            be = pos.open_price - (atr * 0.05)
            target = min(be, current_sl) if current_sl > 0 else be
            cand = max(c_price + (atr * 0.1), target)
            return min(cand, current_sl) if current_sl > 0 else cand

    # ─── Helpers ───────────────────────────────────────────────────────────────

    def _is_manual_trade(self, pos: PositionSnapshot) -> bool:
        """Identifies trades NOT placed by HM Algo 2.0 (manual dashboard or MT5 terminal)."""
        # The client's configured magic, not the default: an overridden
        # trading.magic_number otherwise flagged every bot position as manual.
        own_magic = getattr(self.mt5_client, "magic_number", None)
        if not isinstance(own_magic, int):
            own_magic = JARVIS_MAGIC_NUMBER
        is_wrong_magic = (pos.magic != own_magic)
        has_manual_comment = any(
            tag in (pos.comment or "").upper()
            for tag in ("MANUAL", "DESK")
        )
        return is_wrong_magic or (pos.magic == 0) or has_manual_comment

    def _determine_position_style(self, pos: PositionSnapshot, ctx: Optional[MarketContext] = None) -> str:
        """
        Determine position style (SCALP, DAY_TRADING, SWING) from comment, tag, duration, or structural geometry.
        """
        comment = (pos.comment or "").upper()
        tag = str(getattr(pos, "tag", "") or "").upper()
        trade_style = str(getattr(pos, "trade_style", "") or "").upper()

        for text in (comment, tag, trade_style):
            if "SCALP" in text or "SCLP" in text:
                return "SCALP"
            if "SWING" in text or "SWNG" in text:
                return "SWING"
            if "DAY" in text or "INTRADAY" in text:
                return "DAY_TRADING"

        # Check structural risk and target geometry (Swing orders have wide stops and targets)
        if pos.sl > 0 and pos.open_price > 0:
            risk_dist = abs(pos.open_price - pos.sl)
            if pos.tp > 0:
                tp_dist = abs(pos.tp - pos.open_price)
                if (tp_dist / max(risk_dist, 1e-6)) >= 2.5:
                    return "SWING"
            if ctx is not None:
                atr = getattr(ctx.volatility, "atr", 0.0) or 0.0
                if atr > 0 and risk_dist >= (2.5 * atr):
                    return "SWING"

        # Check duration
        dur_sec = self._get_position_duration_sec(pos)
        if dur_sec > 24.0 * 3600:
            return "SWING"
        elif dur_sec > 4.0 * 3600:
            return "DAY_TRADING"

        return "LEGACY"

    def _get_position_duration_sec(self, pos: PositionSnapshot) -> float:
        """Returns elapsed open duration of a position in seconds."""
        if not hasattr(pos, "open_time") or not pos.open_time:
            return 0.0
        try:
            if isinstance(pos.open_time, str):
                if "T" in pos.open_time:
                    open_dt = datetime.fromisoformat(pos.open_time.replace("Z", "+00:00"))
                else:
                    open_dt = datetime.strptime(pos.open_time, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            elif isinstance(pos.open_time, datetime):
                open_dt = pos.open_time if pos.open_time.tzinfo else pos.open_time.replace(tzinfo=timezone.utc)
            else:
                return 0.0
            now = datetime.now(timezone.utc)
            if open_dt.tzinfo is None:
                open_dt = open_dt.replace(tzinfo=timezone.utc)
            elapsed = (now - open_dt).total_seconds()
            if elapsed < 0:
                # A negative holding time means open_time is on a different clock to
                # `now`. The old `max(0.0, ...)` turned that into a silent zero, and
                # because the stagnation exits below are gated on `open_dur_sec > 0`
                # it DISABLED them entirely - which is how a 2-3h broker-server-time
                # mislabel stayed invisible. Clamp, but say so.
                logger.warning(
                    f"Negative holding time for position #{getattr(pos, 'ticket', '?')}: "
                    f"open_time {open_dt.isoformat()} is in the future. Treating as 0. "
                    "open_time is probably on the broker's clock rather than UTC."
                )
                return 0.0
            return elapsed
        except Exception:
            return 0.0

    def _check_adversarial_order_flow_shield(
        self,
        pos: PositionSnapshot,
        ctx: MarketContext,
        c_price: float,
        atr: float,
        digits: int
    ) -> Tuple[bool, Optional[Any]]:
        """
        Adversarial Order Flow Shield:
        If counter volume delta > 35% or absorption trap detected while holding open trade:
          - If in profit: Immediately ratchet SL to Bid/Ask +/- 0.15x ATR.
          - If underwater / flat: Close position to prevent full stop-out.
        """
        of_data = getattr(ctx, "order_flow", {})
        if not of_data or not isinstance(of_data, dict):
            return False, None

        delta_score = float(of_data.get("delta_score", 0.0))
        delta_ratio = float(of_data.get("delta_ratio", 0.0))
        absorption_trap = of_data.get("absorption_trap")

        # Require decisive confirmation: BOTH extreme counter delta AND confirmed trap
        is_adversarial = False
        if pos.type == "BUY":
            counter_delta = (delta_score < -60.0) or (delta_ratio < -0.60)
            counter_trap = absorption_trap in ("SELLER_ABSORPTION_TRAP", "BEARISH_ABSORPTION_TRAP")
            if counter_delta and counter_trap:
                is_adversarial = True
        elif pos.type == "SELL":
            counter_delta = (delta_score > 60.0) or (delta_ratio > 0.60)
            counter_trap = absorption_trap in ("BUYER_ABSORPTION_TRAP", "BULLISH_ABSORPTION_TRAP")
            if counter_delta and counter_trap:
                is_adversarial = True

        if not is_adversarial:
            return False, None

        profit_pips = (c_price - pos.open_price) if pos.type == "BUY" else (pos.open_price - c_price)
        # Only tighten to a sensible trailing distance (0.75*ATR) if already significantly in profit (>= +1.0R equivalent)
        # Never close underwater trades at market arbitrarily; the structural stop loss must govern.
        if profit_pips > (atr * 0.8):
            if pos.type == "BUY":
                bid_price = getattr(ctx, "bid", c_price)
                cand_sl = round(bid_price - (0.75 * atr), digits)
                return True, cand_sl
            else:
                ask_price = getattr(ctx, "ask", c_price)
                cand_sl = round(ask_price + (0.75 * atr), digits)
                return True, cand_sl
        else:
            return False, None

    def _get_context(self, symbol: str, trade_style: str = "SWING") -> Optional[MarketContext]:
        """Returns cached context or fetches fresh context if TTL expired.

        The context (and so its ATR) is built on the position's OWN style timeframes:
        scalps were trailed with the SWING/H1 ATR, ~2x their real volatility."""
        now = time.monotonic()
        from jarvis.data.symbol_registry import resolve as _res
        try:
            canon = _res(symbol).canonical
        except Exception:
            canon = symbol
        style = (trade_style or "SWING").upper()
        if style != "SWING":  # SWING keeps the legacy bare-symbol keys other readers use
            canon, symbol = f"{canon}|{style}", f"{symbol}|{style}"

        with self._ctx_lock:
            cached = self._ctx_cache.get(canon) or self._ctx_cache.get(symbol)
            if cached:
                ctx, fetched_at = cached
                if (now - fetched_at) < CONTEXT_CACHE_TTL_SEC:
                    return ctx

        # Fetch fresh context
        try:
            base = canon.split("|")[0]
            mtf_data = self.data_feed.fetch_multi_timeframe(base, trade_style=style)
            try:
                spread_pips = _res(base).typical_spread_pips
            except Exception:
                spread_pips = 3.0
            ctx = self.context_engine.build_context(
                base, mtf_data, current_spread_pips=spread_pips, trade_style=style
            )
            with self._ctx_lock:
                if len(self._ctx_cache) >= 256:
                    oldest_k = min(self._ctx_cache, key=lambda k: self._ctx_cache[k][1])
                    self._ctx_cache.pop(oldest_k, None)
                self._ctx_cache[canon] = (ctx, now)
                self._ctx_cache[symbol] = (ctx, now)
            self.__dict__.setdefault("_ctx_fail_warned", set()).discard(canon)
            return ctx
        except Exception as e:
            with self._ctx_lock:
                cached = self._ctx_cache.get(canon) or self._ctx_cache.get(symbol)
            # The last context is served only while it is recent. It was returned however old it was,
            # at DEBUG, so trailing and time exits ran on a market picture that had stopped updating.
            # Without one the caller skips discretionary management; the broker-side stop still holds.
            usable = bool(cached) and (now - cached[1]) < STALE_CONTEXT_MAX_SEC
            warned = self.__dict__.setdefault("_ctx_fail_warned", set())
            if canon not in warned:  # once per outage, not every 10 s
                warned.add(canon)
                logger.warning("Context refresh failed for %s (%s): %s. Managing on the last context for up "
                               "to %ds, then on the broker stop only.", symbol, canon, e, int(STALE_CONTEXT_MAX_SEC))
            return cached[0] if usable else None

    def _get_cached_regime(self, symbol: str) -> Optional[Any]:
        """Get the last known regime from state manager decisions."""
        try:
            decisions = self.state_manager.latest_decisions  # type: ignore
            dec = decisions.get(symbol)
            if not dec:
                from jarvis.data.symbol_registry import resolve as _res
                try:
                    canon = _res(symbol).canonical
                    dec = decisions.get(canon)
                except Exception:
                    pass
            if dec and hasattr(dec, "regime"):
                return dec.regime
        except Exception as e:
            logger.debug(f"_get_cached_regime({symbol}) fell back to None: {e}")
        return None

    def get_position_milestones(self, ticket: int) -> Dict[str, Any]:
        """Returns the 3-tier milestone prices and progression status for an active position."""
        return self._position_milestones.get(ticket, {"status": "OPEN", "tp1": None, "tp2": None, "tp3": None})

    def get_status(self) -> Dict[str, Any]:
        return {
            "running": self._running,
            "thread_alive": bool(self._thread and self._thread.is_alive()),
            "last_tick_at": self.last_tick_at,
            "tick_errors": self.tick_errors,
            "consecutive_tick_errors": getattr(self, "consecutive_tick_errors", 0),
            "last_ok_at": getattr(self, "last_ok_at", 0.0),
            "last_tick_error": self.last_tick_error,
            "last_tick_ms": round(self.last_tick_ms, 1),
            "monitored_symbols": list(self._ctx_cache.keys()),
            "last_actions": dict(self._last_action),
            "milestones": dict(self._position_milestones),
        }