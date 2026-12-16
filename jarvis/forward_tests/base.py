"""Shared plumbing for the demo forward tests: mode gating, the gated entry and `_LeadBase`.

Moved verbatim from research_leads.py (2026-12-01), which still re-exports every name defined here.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

logger = logging.getLogger("JARVIS_ForwardTest")


ENABLED_MODES = ("demo",)  # fallback only; trading.forward_test_modes decides


STALE_DRIFT_R = 0.5  # live price moved more than half the stop distance since the signal close


def _reprice(client, sym: str, order: str, stop: float, tp: float, ref: float):
    """Move the bracket from the signal bar's close to the executable price, keeping its distances.

    Forward tests size and place stops off the last closed bar; an entry taken later (engine
    restart, a lifted halt) filled away from that price with the stop still anchored to it
    (ETHUSD #2007190343: signal 1631.18, fill 1638.57). Returns (stop, tp, ref, stale_reason)."""
    tick = client.get_tick(sym) if hasattr(client, "get_tick") else None
    if not isinstance(tick, dict):
        return stop, tp, ref, None  # no live quote (paper/offline): the signal price stands
    live = float(tick["ask"] if order == "BUY" else tick["bid"])
    sd = abs(float(ref) - float(stop))
    shift = live - float(ref)
    if sd > 0 and abs(shift) > STALE_DRIFT_R * sd:
        return stop, tp, ref, (f"STALE_SIGNAL: {sym} moved {shift:+.5g} since the signal close "
                               f"(> {STALE_DRIFT_R:.0%} of the {sd:.5g} stop distance)")
    return float(stop) + shift, (float(tp) + shift if tp else 0.0), live, None


def fill_quality(sym: str, order: str, ref: float, res: Dict[str, Any], tick0: Any, latency_ms: float) -> Dict[str, Any]:
    """{requested_price, fill_price, spread_at_fill (pips, quoted just before sending), fill_latency_ms}
    for TRADE_DB.log_trade, so live costs can calibrate the research cost model. Never raises."""
    out: Dict[str, Any] = {"requested_price": None, "fill_price": None, "spread_at_fill": None, "fill_latency_ms": None}
    try:
        buy = str(order).upper().startswith("BUY")
        if isinstance(tick0, dict):
            out["requested_price"] = float(tick0["ask"] if buy else tick0["bid"])
            from jarvis.data.symbol_registry import resolve
            out["spread_at_fill"] = round((float(tick0["ask"]) - float(tick0["bid"])) / float(resolve(sym).pip_size), 2)
        else:
            out["requested_price"] = float(ref)
        out["fill_price"] = float(res["price"]) if res.get("price") else None
        out["fill_latency_ms"] = round(float(latency_ms), 1)
    except Exception as e:  # noqa: BLE001
        logger.debug("fill quality not measured for %s: %s", sym, e)
    return out


def gated_forward_entry(orch, sym: str, order: str, lots: float, stop: float, tp: float,
                        ref: float, comment: str, style: str = "SWING", strategy: str = "",
                        engine_target: bool = True) -> Optional[Dict[str, Any]]:
    """Send a forward-test entry through the SAME hard risk gates and execution path as the
    main engine (forward_tests.gated). Returns the broker/engine result; a refusal returns
    {"status": "BLOCKED", "reason": ...}. Journaled with origin=forward_test:<comment>.
    """
    from datetime import datetime, timezone
    from jarvis.config.settings import SETTINGS
    from jarvis.observability import decision_journal as _dj

    client = orch.mt5_client
    stop, tp, ref, stale = _reprice(client, sym, order, stop, tp, ref)
    if engine_target and not tp and ref and stop:
        # No target from the module: use the engine's per-symbol target (execution_engine does the
        # same), so a forward-test order is not left without a take-profit where one is measured.
        from jarvis.backtesting.exit_geometry import live_target_r
        _r = live_target_r(sym)
        if _r:
            tp = float(ref) + (1 if order == "BUY" else -1) * float(_r) * abs(float(ref) - float(stop))
    if stale:
        if SETTINGS.forward_tests.gated:
            trace = _dj.GateTrace(sym, style, order, origin=f"forward_test:{comment}")
            trace.reject("STALE_SIGNAL", stale)
            _dj.record_attempt(trace, status="BLOCKED", lots=lots)
        logger.info("%s %s skipped: %s", comment, order, stale)
        return {"status": "BLOCKED", "reason": stale}
    cap = int(getattr(SETTINGS.forward_tests, "max_real_positions", 0) or 0)
    if cap > 0:
        mine = [p for p in (client.get_open_positions() or []) if str(getattr(p, "comment", "") or "").startswith("FT_")]
        if len(mine) >= cap:
            reason = f"MAX_REAL_POSITIONS: {len(mine)} forward-test position(s) open, cap {cap}"
            if SETTINGS.forward_tests.gated:
                trace = _dj.GateTrace(sym, style, order, origin=f"forward_test:{comment}")
                trace.reject("MAX_REAL_POSITIONS", reason)
                _dj.record_attempt(trace, status="BLOCKED", lots=lots)
            logger.info("%s %s skipped: %s", comment, order, reason)
            return {"status": "BLOCKED", "reason": reason}
    if not SETTINGS.forward_tests.gated:  # explicit opt-out only
        return client.send_market_order(sym, order, lots, sl_price=stop, tp_price=tp,
                                        comment=comment, reference_price=ref)
    trace = _dj.GateTrace(sym, style, order, origin=f"forward_test:{comment}")
    acct = client.get_account_snapshot()
    positions = list(client.get_open_positions() or [])
    if getattr(client, "last_positions_ok", True) is False:
        # [] after a failed read is not "flat": the duplicate and cap guards would pass on it.
        trace.reject("POSITIONS_UNREAD", "broker positions could not be read")
        _dj.record_attempt(trace, status="BLOCKED", lots=lots)
        return {"status": "BLOCKED", "reason": "POSITIONS_UNREAD: broker positions could not be read"}
    from jarvis.execution.execution_engine import WEEKEND_ENTRY_CUTOFF_MIN
    from jarvis.market.sessions import SessionEngine
    to_close = SessionEngine.minutes_to_week_close(sym)
    if to_close is not None and to_close <= WEEKEND_ENTRY_CUTOFF_MIN:  # same cut-off as the engine's own orders
        reason = f"WEEKEND_ENTRY_CUTOFF: {to_close:.0f} min to the week close (cut-off {WEEKEND_ENTRY_CUTOFF_MIN:.0f})"
        trace.reject("WEEKEND_ENTRY_CUTOFF", reason)
        _dj.record_attempt(trace, status="BLOCKED", lots=lots)
        return {"status": "BLOCKED", "reason": reason}
    spec = client.get_symbol_trading_spec(sym) or {}
    need = client.calc_margin(sym, order, float(lots), float(ref)) if hasattr(client, "calc_margin") else None
    auth = orch.risk_engine.authorize_forward_test(sym, order, ref, stop, lots, acct, positions,
                                                   symbol_info=spec, strategy=strategy, trace=trace, style=style,
                                                   margin_needed=need if isinstance(need, (int, float)) else None)
    if not auth.get("authorized"):
        _dj.record_attempt(trace, status="BLOCKED", lots=lots)
        logger.info("%s %s blocked by hard risk gates: %s", comment, order, auth.get("reasons"))
        return {"status": "BLOCKED", "reason": "; ".join(auth.get("reasons") or [])}
    if getattr(getattr(orch, "state_manager", None), "is_safe_mode", False):
        trace.reject("SAFE_MODE", "safe mode active")
        _dj.record_attempt(trace, status="BLOCKED", lots=lots)
        return {"status": "BLOCKED", "reason": "Safe mode active"}
    from types import SimpleNamespace
    # Minimal order intent for the verifier; the forward test keeps its own geometry
    # (tp=0 runners included), so the order is sent as-is, not via the main engine's TP rewrite.
    decision = SimpleNamespace(
        symbol=sym, bias=order, entry_price=float(ref), stop_loss=float(stop), take_profit=float(tp or 0.0),
        trade_style=style, strategy=strategy, order_type="MARKET", execution_authorized=True,
        timestamp=datetime.now(timezone.utc), origin=f"forward_test:{comment}",
        dispatch_vetoes=[], gate_trace=trace, context=None)
    blocked = orch.execution_engine._pre_send_verify(decision, lots, spec)
    if blocked is not None:
        _dj.record_attempt(trace, status="BLOCKED", lots=lots)
        return blocked
    import time as _time
    tick0 = client.get_tick(sym) if hasattr(client, "get_tick") else None
    t0 = _time.perf_counter()
    res = client.send_market_order(sym, order, lots, sl_price=stop, tp_price=tp,
                                   comment=comment, reference_price=ref)
    if isinstance(res, dict):
        res["fill_quality"] = fill_quality(sym, order, ref, res, tick0, (_time.perf_counter() - t0) * 1000.0)
    if (res or {}).get("status") in _dj.SENT_STATUSES:
        try:  # telemetry must never cost the caller its TRADE_DB log of a real fill
            from jarvis.risk.trade_guard import note_sent
            note_sent(sym, order, f"forward_test:{comment}")
        except Exception as e:
            logger.debug("note_sent failed for %s: %s", comment, e)
    elif trace.blocked_by() is None:
        trace.reject("BROKER", str((res or {}).get("reason") or (res or {}).get("status")))
    _dj.record_attempt(trace, status=(res or {}).get("status"), ticket=(res or {}).get("ticket"), lots=lots)
    return res


def forward_test_enabled(orchestrator) -> bool:
    """Whether FT_ forward tests trade in the orchestrator's mode (trading.forward_test_modes)."""
    try:
        from jarvis.config.settings import SETTINGS
        modes = tuple(getattr(SETTINGS.trading, "forward_test_modes", None) or ENABLED_MODES)
    except Exception:
        modes = ENABLED_MODES
    return str(getattr(orchestrator, "mode", "")).lower() in modes
RISK_SPLIT = 3            # each test risks 1/3 of the per-trade risk budget, like the Donchian test


# ── shared plumbing ─────────────────────────────────────────────────────────

class _LeadBase:
    TAG = ""
    STRATEGY = ""
    STYLE = ""
    SYMBOLS: tuple = ()
    TF = "H1"

    def __init__(self, orchestrator):
        self.orch = orchestrator
        self._last_bar: Dict[str, Any] = {}

    def step(self) -> None:
        """Act once per newly completed bar per symbol. Never raises into the trading loop."""
        if not forward_test_enabled(self.orch):
            return
        for sym in self.SYMBOLS:
            try:
                df = self.orch.data_feed.fetch_rates(sym, timeframe=self.TF, num_bars=600, include_current_bar=False)
                if df is None or len(df) < 200 or "SYNTHETIC" in str(getattr(df, "attrs", {}).get("data_source", "")).upper():
                    continue
                bar = df["time"].iloc[-1]
                if self._last_bar.get(sym) == bar:
                    continue
                self._last_bar[sym] = bar
                self._on_bar(sym, df.reset_index(drop=True))
            except Exception as e:
                logger.warning("Forward test %s %s step failed: %s", self.TAG, sym, e)

    def _mine(self, sym: str):
        for p in self.orch.mt5_client.get_open_positions() or []:
            if str(getattr(p, "comment", "") or "").startswith(f"{self.TAG}_{sym}"):
                return p
        return None

    def _halted(self) -> bool:
        acct = self.orch.mt5_client.get_account_snapshot()
        if self.orch.circuit_breaker.check_status().get("active"):
            return True
        return not self.orch.drawdown_guard.check_limits(acct.equity, acct.balance).get("passed", False)

    def _spread_px(self, sym: str, df: pd.DataFrame) -> np.ndarray:
        spec = self.orch.mt5_client.get_symbol_trading_spec(sym) or {}
        point = float(spec.get("point") or 0.0)
        s = df["spread"].to_numpy(float) * point if ("spread" in df.columns and point > 0) else np.zeros(len(df))
        fallback = float(np.median(s[s > 0])) if (s > 0).any() else 0.0
        return np.where(s > 0, s, fallback)

    def _enter(self, sym: str, side: int, ref: float, sd: float, tp_r: Optional[float],
               comment: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Send the market order; returns the broker result, or None when the min lot is unaffordable."""
        from jarvis.config.settings import SETTINGS
        from jarvis.risk.position_sizing import PositionSizer

        client = self.orch.mt5_client
        acct = client.get_account_snapshot()
        spec = client.get_symbol_trading_spec(sym) or {}
        stop = ref - side * sd
        tp = (ref + side * tp_r * sd) if tp_r else 0.0
        lots = PositionSizer.calculate_lot_size(
            account_balance=acct.equity, entry_price=ref, sl_price=stop,
            risk_pct=float(SETTINGS.risk.max_risk_per_trade_pct) / RISK_SPLIT,
            symbol_info={**spec, "name": sym},
        )
        if lots <= 0:
            logger.info("%s %s entry skipped: minimum lot exceeds the risk policy.", self.TAG, sym)
            return None
        order = "BUY" if side == 1 else "SELL"
        res = gated_forward_entry(self.orch, sym, order, lots, stop, tp, ref,
                                  comment=comment or f"{self.TAG}_{sym}", style=self.STYLE,
                                  strategy=self.STRATEGY)
        logger.info("%s %s %s %.2f lots @~%.5f stop %.5f tp %.5f: %s", self.TAG, sym, order, lots, ref, stop, tp, res)
        if res and res.get("status") in ("FILLED", "PARTIAL", "POSITION_CONFIRMED"):
            from jarvis.data import database
            database.TRADE_DB.log_trade(
                ticket=res.get("ticket"), position_id=res.get("position_id"), symbol=sym, action=order,
                entry=float(res.get("price") or ref), sl=float(res.get("sl") or stop), tp=float(res.get("tp") or tp), volume=lots, score=0.0,
                regime="FORWARD_TEST", ev=None, origin="broker",
                execution_mode=str(getattr(self.orch, "mode", "demo")).lower(),
                account_login=getattr(acct, "login", None), server=getattr(acct, "server", None),
                strategy=self.STRATEGY, trade_style=self.STYLE, planned_rr=tp_r, **(res.get("fill_quality") or {}),
            )
        return res

    def _close(self, pos, reason: str) -> None:
        from jarvis.market.sessions import SessionEngine
        # Nothing fills while the symbol's market is shut; the next completed bar after the reopen retries.
        if SessionEngine.minutes_to_week_close(pos.symbol) == 0.0:
            logger.info("%s close #%s (%s) deferred: market closed.", self.TAG, pos.ticket, reason)
            return
        res = self.orch.mt5_client.close_position(pos.ticket)
        if res and res.get("status") in ("CLOSED", "PARTIALLY_CLOSED"):
            from jarvis.data import database
            database.TRADE_DB.set_exit_reason(pos.ticket, f"{self.TAG}_{reason}")
        logger.info("%s close #%s (%s): %s", self.TAG, pos.ticket, reason, res)
