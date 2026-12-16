"""Best trades: the setups the engine would really send, announced once each and kept for the chart.

A best trade is one the dispatch loop would send on (the orchestrator decides that, with the same test it
trades on). This module only remembers which ones were already announced, says whether the balance can
afford them, and raises the alert. It never sends, blocks or sizes an order.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from jarvis.config.settings import SETTINGS
from jarvis.market.data_feed import STYLE_TIMEFRAMES, normalise_style
from jarvis.risk.account_tier import min_lot_fit
from jarvis.risk.position_sizing import PositionSizer

logger = logging.getLogger("JARVIS_BestTrade")

TF_SEC = {"M1": 60, "M5": 300, "M15": 900, "H1": 3600, "H4": 14400, "D1": 86400}
MIN_HOLD_SEC = 900.0  # a setup flickers in and out between scans; keep it at least this long after it was last seen

# Why a setup the engine liked was not sent, in plain words (gate name from the dispatch trace).
PLAIN = {
    "STYLE_DISPATCH_OFF": "this trading style is set to watch only in your settings",
    "SCALP_DEMO_ONLY": "scalps trade on a demo account only",
    "STRATEGY_PAPER_ONLY": "this strategy is set to watch only in your settings",
    "PENDING_ORDER_EXISTS": "an order for this symbol is already waiting",
    "HARD_SYMBOL_LIMIT": "this symbol already has its maximum trades",
    "DEDUP_COOLDOWN": "this symbol traded recently; cooling down",
    "COOLDOWN_GUARD": "this symbol traded recently; cooling down",
    "NEWS_BLACKOUT": "high-impact news is close",
    "UNSPLIT_RR_GATE": "the target is too close for the smallest lot",
}


def _num(v: float) -> str:
    return f"{v:.10g}"


def setup_row(c: Any, equity: float, spec: Dict[str, Any], trace: Any, execution: Optional[Dict[str, Any]],
              lots: Optional[float]) -> Dict[str, Any]:
    """One candidate as the chart and the alert show it. `status`: opened | too_small | waiting."""
    tick = float(spec.get("trade_tick_size") or 0.0)
    per_price = float(spec.get("trade_tick_value") or 0.0) / tick if tick > 0 else 0.0
    min_lot = float(spec.get("volume_min") or 0.01)
    stop = abs(float(c.entry_price) - float(c.stop_loss))
    fit = min_lot_fit(equity, c.symbol, c.trade_style, stop, min_lot, per_price)
    if not lots:  # not sent: the lot the sizer gives this balance (the live drawdown scaling may still cut it)
        lots = PositionSizer.calculate_lot_size(equity, c.entry_price, c.stop_loss, SETTINGS.risk.max_risk_per_trade_pct,
                                                {"name": c.symbol, **spec}, trade_style=c.trade_style) or min_lot
    row = {"symbol": c.symbol, "style": c.trade_style, "side": c.bias,
           "timeframe": STYLE_TIMEFRAMES[normalise_style(c.trade_style)]["primary"],  # the chart the setup is read on
           "entry": c.entry_price, "stop": c.stop_loss, "target": c.take_profit, "rr": round(float(c.risk_reward_ratio), 2),
           "lots": lots, "risk_usd": round(lots * stop * per_price, 2), "needs_usd": None}
    gate = getattr(getattr(getattr(c, "decision_obj", None), "quality_gate", None), "consistent", None) or {}
    practice = " (demo practice: it did not pass the profit check)" if gate.get("demo_override") else ""
    if (execution or {}).get("status") in ("FILLED", "PARTIAL", "PLACED"):
        for key, got in (("entry", "price"), ("stop", "sl"), ("target", "tp")):  # the broker's levels, not the plan's
            row[key] = execution.get(got) or row[key]
        return {**row, "status": "opened",
                "note": ("order placed" if execution["status"] == "PLACED" else "trade opened") + practice}
    if (execution or {}).get("status") == "UNKNOWN":
        return {**row, "status": "waiting", "note": "order sent, broker has not confirmed it; check Portfolio"}
    if not fit["fits"]:
        need = f"about ${fit['needs_usd']:.0f}" if fit["needs_usd"] else "a larger balance"
        return {**row, "status": "too_small", "needs_usd": fit["needs_usd"], "note": f"needs {need} for the smallest lot"}
    held = trace.blocked_by() if trace is not None else None
    return {**row, "status": "waiting", "note": PLAIN.get(held, f"held by {held.replace('_', ' ').lower()}" if held
                                                        else "not picked in this scan") + practice}


def message(r: Dict[str, Any]) -> str:
    return (f"{r['side']} {r['symbol']} on {r['timeframe']}: entry {_num(r['entry'])}, stop {_num(r['stop'])}, "
            f"target {_num(r['target'])}. {r['lots']:g} lots, risk ${r['risk_usd']:.2f}. {r['note'].capitalize()}.")


class BestTrades:
    """Current best trades and which of them were announced.

    shortcut: kept in memory, so an engine restart announces a still-valid setup once more; persist it if that annoys.
    """

    def __init__(self) -> None:
        self._live: Dict[Tuple[str, str, str], Dict[str, Any]] = {}

    def update(self, rows: List[Dict[str, Any]], now: Optional[float] = None) -> Tuple[List[Dict[str, Any]], List[Tuple[str, Dict[str, Any]]]]:
        """(best trades to show, events to announce). Events: found (once), opened (once), expired (never-opened only)."""
        now = time.time() if now is None else now
        events: List[Tuple[str, Dict[str, Any]]] = []
        for r in rows:
            key = (r["symbol"], r["style"], r["side"])
            old = self._live.get(key)
            if old is None:
                self._live[key] = new = {**r, "found_at": now, "seen_at": now}
                events.append(("opened" if r["status"] == "opened" else "found", new))
                continue
            if old["status"] == "opened":  # keep the levels that were traded
                old["seen_at"] = now
                continue
            old.update(r, seen_at=now)
            if r["status"] == "opened":
                events.append(("opened", old))
        for key, r in list(self._live.items()):
            if now - r["seen_at"] > max(MIN_HOLD_SEC, TF_SEC.get(str(r["timeframe"]).upper(), 0)):
                del self._live[key]
                if r["status"] != "opened":
                    events.append(("expired", r))
        return [{k: v for k, v in r.items() if k != "seen_at"} for r in self._live.values()], events


def announce(event: str, r: Dict[str, Any]) -> None:
    """Dashboard alert (pop-up, badge, history) and the system alert channel (log, webhook). Never raises."""
    try:
        from jarvis.config.runtime import is_offline
        if is_offline():  # tests and replays must not write the live alert history
            return
        from jarvis.markets.alerts import fire
        from jarvis.observability.alerting import dispatch_alert
        text = message(r) if event != "expired" else f"{r['side']} {r['symbol']} on {r['timeframe']}: the setup is no longer valid."
        fire(f"best_trade_{event}", text, r)
        dispatch_alert(title=f"Best trade {event}: {r['side']} {r['symbol']} ({r['timeframe']})", message=text,
                       source="BestTrade", details=r, event_key=f"best:{event}:{r['symbol']}:{r['style']}:{r['side']}")
    except Exception as exc:  # noqa: BLE001 - an alert must never stop the trading loop
        logger.warning("best-trade alert failed: %s", exc)
