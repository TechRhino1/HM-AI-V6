"""Demo-only forward test: gold long in Asian hours (R-GOLDASIA, reports/CALENDAR_EDGES_PREREG_2026-12-01.md).

Passed every pre-registered check on 15 years of real XM M5 net of spread (t 3.40, 11/16 years, +15.26% last
12 months, +75.69% since 2019, t 2.18 with costs doubled; the rule was taken from the literature, not fit on
XM data). Rule, unchanged: on each broker weekday, long gold from 18:00 to 03:00 New York time (01:00-10:00
on the broker clock = New York + 7 h; the London open). Flat otherwise; no rollover is held.

The only live addition is a protective stop sized by the account, not by the data: the widest stop whose
0.01-lot loss stays inside the gold minimum-lot risk cap (3.5% of equity at >= $250), capped at 1.0% of price.
At $449 that is ~0.423% ($15.4, 3.4% of equity); at >= ~$1,070 it reaches the 1.0% cap. The stop is a risk
overlay on the same entry/exit. Independent 2011-2026 real-M5 replication: +4.68%/yr at 0.423% (t 2.56,
11/14 years, +21.0% last 12 months) versus +7.79%/yr without it, with the worst account day falling from
-7.7% to -2.1%. Wider stops retain more edge; the account size is what binds. See
reports/GOLD_ASIA_DEPLOYMENT_2026-12-01.md.

The module never moves the real stop. The position monitor does: from +1R it locks 0.3R and trails 0.7R behind the
peak (operator choice 2026-12-15; 2012-2026 replay +76.9% vs +76.5% for holding to 10:00). The tighter lock of
2026-12-14 and the added 2.5R target are off (reports/GOLD_LOCK_SOL_PREREG_2026-12-15.md).

1. SHADOW: entry at the live ask on the first fresh tick in [01:00, 01:30) broker, exit at the live bid at 10:00
   broker (or the stop, or the first fresh tick after a missed exit). Rows go to
   data/forward_tests/gold_asia_shadow.jsonl. No orders. This is the main result.
2. REAL: a demo order only when PositionSizer fits the broker minimum lot inside the risk policy, with the
   account-sized stop above, through gated_forward_entry.

3. P1 VARIANT (prereg addendum 5, reports/GOLD_AUDIT_2026-12-02.md): the same entry with a virtual exit at the
   first fresh tick at or after 03:00 broker (or the live exit if earlier), written to
   data/forward_tests/gold_asia_exit0300_shadow.jsonl. No orders. `p1_verdict()` applies the fixed rule.

Pre-registered reading: after >= 60 shadow trades, keep only if the mean net return per trade is > 0.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from jarvis.forward_tests.index_dipbuy import rollovers, swap_frac

logger = logging.getLogger("JARVIS_ForwardTest")

TAG = "FT_GAS"
STRATEGY = "GOLD_ASIA_SESSION"
STYLE = "INTRADAY_SESSION"
SYMBOL = "GOLD.i#"
ENTRY_AT, ENTRY_LATEST, EXIT_AT = "01:00", "01:30", "10:00"
# P1 (prereg addendum 5): a virtual 03:00 exit booked on the same entries, judged forward only.
VARIANT_EXIT_AT = "03:00"
P1_MIN_TRADES = 120
STOP_CAP_PCT = 0.010      # never wider than 1% of price
STOP_FLOOR_PCT = 0.003    # below this the minimum lot risks more than the cap: shadow only
STOP_CAP_USE = 0.98       # leave headroom under the minimum-lot risk cap (float comparisons)
CHECK_SEC = 10.0
FRESH_TICK_S = 120.0
_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_DIR = os.path.join(_REPO, "data", "forward_tests")


def broker_time(now_utc: datetime) -> datetime:
    """New York wall clock + 7 h (naive): the broker day starts at the 17:00 New York rollover."""
    import zoneinfo
    return (now_utc.astimezone(zoneinfo.ZoneInfo("America/New_York")) + timedelta(hours=7)).replace(tzinfo=None)


def action(bt: datetime, open_day: Optional[str], last_day: Optional[str]) -> Optional[str]:
    """BUY, EXIT or None for broker time ``bt`` given the open trade's broker day and the last entry day."""
    day, hm = bt.date().isoformat(), bt.strftime("%H:%M")
    if open_day:
        return "EXIT" if (open_day != day or hm >= EXIT_AT) else None
    if bt.weekday() < 5 and ENTRY_AT <= hm < ENTRY_LATEST and last_day != day:
        return "BUY"
    return None


def _market_closed(res: Any) -> bool:
    return isinstance(res, dict) and "market closed" in str(res.get("reason", "")).lower()


def stop_pct_for_equity(equity: float, price: float, symbol_info: Optional[Dict[str, Any]] = None) -> float:
    """Widest stop whose 0.01-lot loss stays under the gold minimum-lot risk cap, capped at 1%.

    Returns 0.0 when even STOP_FLOOR_PCT would breach the cap: the order must not be sent.
    This is a risk-budget rule, not a fitted parameter: at $449 it is ~0.42%, at >= $1,070 it is 1%.
    """
    if equity <= 0 or price <= 0:
        return 0.0
    info = symbol_info or {}
    contract = float(info.get("trade_contract_size") or 100.0)
    min_lot = float(info.get("volume_min") or 0.01)
    notional = price * contract * min_lot
    if notional <= 0:
        return 0.0
    try:
        from jarvis.risk.account_tier import min_lot_risk_cap
        cap_usd, _ = min_lot_risk_cap(float(equity), SYMBOL, STYLE)
    except Exception:  # noqa: BLE001 - never block the shadow on a risk-module import
        cap_usd = 0.035 * float(equity)
    pct = STOP_CAP_USE * float(cap_usd) / notional
    if pct < STOP_FLOOR_PCT:
        return 0.0
    return round(min(STOP_CAP_PCT, pct), 5)


class GoldAsiaForwardTest:
    def __init__(self, orchestrator, state_dir: str = STATE_DIR):
        self.orch = orchestrator
        self.state_path = os.path.join(state_dir, "gold_asia_state.json")
        self.journal_path = os.path.join(state_dir, "gold_asia_shadow.jsonl")
        self.variant_path = os.path.join(state_dir, "gold_asia_exit0300_shadow.jsonl")
        self._last_check = 0.0
        try:
            with open(self.state_path, encoding="utf-8") as f:
                self.state = json.load(f)
        except (OSError, ValueError):
            self.state = {"open": None, "last_day": None}

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=1)
        os.replace(tmp, self.state_path)

    def step(self) -> None:
        """Every CHECK_SEC: enter or exit on a fresh tick. Never raises."""
        try:
            from jarvis.forward_tests.research_leads import forward_test_enabled
            if not forward_test_enabled(self.orch) or time.time() - self._last_check < CHECK_SEC:
                return
            self._last_check = time.time()
            if self.state.get("exit_due") and not self._retry_exit():
                return                                                   # no new trade until the old one is closed
            now = datetime.now(timezone.utc)
            o = self.state.get("open")
            bt = broker_time(now)
            act = action(bt, o and o["day"], self.state.get("last_day"))
            variant_due = bool(o and o.get("v_pending") and (o["day"] != bt.date().isoformat()
                                                             or bt.strftime("%H:%M") >= VARIANT_EXIT_AT))
            if act is None and not variant_due and not (o and o.get("stop_px")):
                return
            tick = self.orch.mt5_client.get_tick(SYMBOL)
            if not isinstance(tick, dict) or float(tick.get("age_s", 1e9)) > FRESH_TICK_S:
                return                                                   # market shut: wait for a quote
            if o and o.get("stop_px") and float(tick["bid"]) <= float(o["stop_px"]):
                # Protective stop: the broker stop should have closed the real order; close the
                # shadow at the stop (or the gapped bid) so both layers stay comparable.
                self._close_shadow(o, min(float(o["stop_px"]), float(tick["bid"])), now, stopped=True)
                self.state["exit_due"] = None if self._real_exit(stopped=True) else "stop"
                self._save()
                return
            if variant_due and act != "EXIT":                            # an EXIT books both rows below
                self._append(self.variant_path, self._row(o, float(tick["bid"]), now))
                o["v_pending"] = False
            if act == "BUY":
                day = broker_time(now).date().isoformat()
                ask = float(tick["ask"])
                equity, spec = self._account_and_spec()
                stop_pct = stop_pct_for_equity(equity, ask, spec)
                stop_px = ask * (1.0 - stop_pct) if stop_pct > 0 else None
                self.state["open"] = {"entry_ask": ask, "entry_utc": now.isoformat(), "day": day,
                                      "stop_pct": stop_pct, "stop_px": stop_px, "v_pending": True}
                self.state["last_day"] = day
                self.state["open"]["real_retry"] = _market_closed(self._real_entry(ask, stop_pct))
            elif act == "EXIT":  # only an explicit exit closes (a stopped trade with no action used to close here)
                self._close_shadow(o, float(tick["bid"]), now)
                self.state["exit_due"] = None if self._real_exit() else "session"
            elif o and o.get("real_retry") and broker_time(now).strftime("%H:%M") < ENTRY_LATEST:
                # XM quotes gold from 01:00 but rejected the 01:00:21 order as "Market closed" (2026-12-01):
                # retry the real leg inside the entry window instead of losing the day
                o["real_retry"] = _market_closed(self._real_entry(float(tick["ask"]), float(o.get("stop_pct") or 0.0)))
            self._save()
        except Exception as e:  # noqa: BLE001
            logger.warning("Forward test %s step failed: %s", TAG, e)

    def _account_and_spec(self):
        """(equity, symbol_spec) with safe fallbacks: the shadow must never depend on either."""
        equity, spec = 0.0, {}
        try:
            acct = self.orch.mt5_client.get_account_snapshot()
            equity = float(getattr(acct, "equity", 0.0) or 0.0)
        except Exception:  # noqa: BLE001
            pass
        try:
            spec = self.orch.mt5_client.get_symbol_trading_spec(SYMBOL) or {}
        except Exception:  # noqa: BLE001
            spec = {}
        return equity, spec

    def _close_shadow(self, o: Dict[str, Any], bid: float, now: datetime, stopped: bool = False) -> None:
        row = self._row(o, bid, now, stopped)
        if o.get("v_pending"):                       # closed before 03:00: the variant took the same exit
            self._append(self.variant_path, row)
        self._append(self.journal_path, row)
        self.state["open"] = None
        logger.info("%s shadow closed: %s", TAG, row)

    @staticmethod
    def _append(path: str, row: Dict[str, Any]) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")

    def _row(self, o: Dict[str, Any], bid: float, now: datetime, stopped: bool = False) -> Dict[str, Any]:
        info = self._symbol_info()
        nights = rollovers(datetime.fromisoformat(o["entry_utc"]), now, int(getattr(info, "swap_rollover3days", 3)))
        sl = swap_frac(o["entry_ask"], float(getattr(info, "swap_long", 0.0)), int(getattr(info, "swap_mode", 1)),
                       float(getattr(info, "point", 0.01)), float(getattr(info, "trade_contract_size", 100.0))) if info else 0.0
        gross = bid / o["entry_ask"] - 1.0                               # the spread is inside ask -> bid
        return {"symbol": SYMBOL, "entry_utc": o["entry_utc"], "exit_utc": now.isoformat(), "entry_ask": o["entry_ask"],
                "exit_bid": bid, "gross_pct": round(gross * 100, 4), "nights": nights, "stopped": stopped,
                "stop_px": o.get("stop_px"), "net_pct": round((gross + nights * sl) * 100, 4)}

    # ── real layer ──────────────────────────────────────────────────────────────
    def _symbol_info(self):
        try:
            import MetaTrader5 as mt5
            from jarvis.execution.broker_lock import locked
            return locked(mt5.symbol_info, SYMBOL)
        except Exception:  # noqa: BLE001
            return None

    def _real_position(self):
        fn = getattr(getattr(self.orch, "mt5_client", None), "get_open_positions", None)
        if fn is None:
            return None
        for pos in fn() or []:
            if str(getattr(pos, "comment", "") or "").startswith(TAG):
                return pos
        return None

    def _retry_exit(self) -> bool:
        """The shadow has booked its exit but the broker has not confirmed the real one: try again on a live quote."""
        tick = self.orch.mt5_client.get_tick(SYMBOL)
        if not isinstance(tick, dict) or float(tick.get("age_s", 1e9)) > FRESH_TICK_S:
            return False
        if not self._real_exit(stopped=self.state["exit_due"] == "stop"):
            return False
        self.state["exit_due"] = None
        self._save()
        return True

    def _real_exit(self, stopped: bool = False) -> bool:
        """True once no real position is left; False when the close failed or the broker could not be read."""
        pos = self._real_position()
        if pos is None:  # already closed by the broker stop, the target or the monitor's lock
            return getattr(self.orch.mt5_client, "last_positions_ok", True) is not False   # a failed read is not "flat"
        reason = f"{TAG}_STOP" if stopped else f"{TAG}_SESSION_EXIT"
        res = self.orch.mt5_client.close_position(pos.ticket)
        if res and res.get("status") in ("CLOSED", "PARTIALLY_CLOSED"):
            from jarvis.data import database
            database.TRADE_DB.set_exit_reason(pos.ticket, reason)
        logger.info("%s #%s: %s", reason, pos.ticket, res)
        return bool(res and res.get("status") == "CLOSED")

    def _real_entry(self, ask: float, stop_pct: float) -> Optional[Dict[str, Any]]:
        """Send the real min-lot order; returns the broker result (None when skipped before sending)."""
        from jarvis.forward_tests.modes import real_allowed
        ok, why = real_allowed("gold_asia")
        if not ok:
            logger.info("%s real entry skipped: %s (shadow continues)", TAG, why)
            return None
        client = self.orch.mt5_client
        if stop_pct <= 0:
            logger.info("%s real entry skipped: even the tightest stop breaches the risk cap (shadow continues)", TAG)
            return
        if self._real_position() is not None or self.orch.circuit_breaker.check_status().get("active"):
            return
        acct = client.get_account_snapshot()
        if not self.orch.drawdown_guard.check_limits(acct.equity, acct.balance).get("passed", False):
            return
        spec = client.get_symbol_trading_spec(SYMBOL) or {}
        from jarvis.config.settings import SETTINGS
        from jarvis.risk.position_sizing import PositionSizer
        stop = ask * (1.0 - stop_pct)
        lots = PositionSizer.calculate_lot_size(account_balance=acct.equity, entry_price=ask, sl_price=stop,
                                                risk_pct=float(SETTINGS.risk.max_risk_per_trade_pct),
                                                symbol_info={**spec, "name": SYMBOL})
        if lots <= 0:
            logger.info("%s real entry skipped: minimum lot exceeds the risk policy (shadow continues)", TAG)
            return
        from jarvis.forward_tests.research_leads import gated_forward_entry
        res = gated_forward_entry(self.orch, SYMBOL, "BUY", lots, stop, 0.0, ask, comment=TAG, style=STYLE, strategy=STRATEGY,
                                  engine_target=False)  # exit is 10:00 or the stop; a 2.5R target did not help
        logger.info("%s BUY %.2f lots @~%.2f stop %.2f (%.2f%%): %s", TAG, lots, ask, stop, stop_pct * 100, res)
        if res and res.get("status") in ("FILLED", "PARTIAL", "POSITION_CONFIRMED"):
            # tag the fill so performance-by-strategy and the cost calibration see it (it was never logged)
            from jarvis.data import database
            database.TRADE_DB.log_trade(
                ticket=res.get("ticket"), position_id=res.get("position_id"), symbol=SYMBOL, action="BUY",
                entry=float(res.get("price") or ask), sl=float(res.get("sl") or stop), tp=float(res.get("tp") or 0.0), volume=lots, score=0.0,
                regime="FORWARD_TEST", ev=None, origin="broker",
                execution_mode=str(getattr(self.orch, "mode", "demo")).lower(),
                account_login=getattr(acct, "login", None), server=getattr(acct, "server", None),
                strategy=STRATEGY, trade_style=STYLE, planned_rr=None, **(res.get("fill_quality") or {}),
            )
        return res


def p1_verdict(state_dir: str = STATE_DIR) -> Dict[str, Any]:
    """Prereg addendum 5: pair 10:00 (live) and 03:00 (variant) rows by entry and apply the fixed rule."""
    def load(name):
        try:
            with open(os.path.join(state_dir, name), encoding="utf-8") as f:
                return {r["entry_utc"]: float(r["net_pct"]) for r in map(json.loads, filter(str.strip, f))}
        except OSError:
            return {}
    live, var = load("gold_asia_shadow.jsonl"), load("gold_asia_exit0300_shadow.jsonl")
    keys = sorted(set(live) & set(var))
    out: Dict[str, Any] = {"paired": len(keys), "needed": P1_MIN_TRADES, "verdict": "PENDING"}
    if len(keys) < 2:
        return out
    import statistics as st
    lv, vv = [live[k] for k in keys], [var[k] for k in keys]
    sd_l = st.stdev(lv)
    out.update(mean_diff=round(st.mean(v - l for v, l in zip(vv, lv)), 4),
               sd_ratio=round(st.stdev(vv) / sd_l, 3) if sd_l else None, worst_live=min(lv), worst_variant=min(vv))
    if len(keys) >= P1_MIN_TRADES:
        ok = out["mean_diff"] >= 0 and out["sd_ratio"] is not None and out["sd_ratio"] <= 0.60 \
            and out["worst_variant"] >= out["worst_live"]
        out["verdict"] = "ADOPT (needs operator OK)" if ok else "DROP"
    return out


def build(orchestrator) -> List[GoldAsiaForwardTest]:
    """Off unless forward_tests.gold_asia is true (config/settings.json); demo mode only."""
    from jarvis.config.settings import SETTINGS
    from jarvis.forward_tests.modes import runs
    return [GoldAsiaForwardTest(orchestrator)] if runs("gold_asia") else []
