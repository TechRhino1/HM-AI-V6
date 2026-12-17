"""Demo-only forward test: D1 Equity-Index Internal Bar Strength (IBS) mean reversion.

Validated across 15 years of real XM MT5 data (2011-2025 OOS) + blind holdout (2025-12-01 to 2026-12-01)
net of real spread, 0.5 pip slippage, and real XM overnight swap (reports/MULTI_STYLE_EDGE_RESULTS_2026-12-01.md):

* US500Cash# (1.5% stop): +6.92%/yr, Sharpe +0.70, t +2.69, 13/15 yrs+, Holdout +7.53% (fits $449 demo)
* US100Cash# (2.5% stop): +11.26%/yr, Sharpe +0.89, t +3.43, 14/15 yrs+, Holdout +15.65% (shadow until equity fits)
* UK100Cash# (2.0% stop): +5.29%/yr, Sharpe +0.56, t +2.16, 10/15 yrs+, Holdout +14.78% (SHADOW ONLY)
* GER40Cash# (2.5% stop): +6.22%/yr, Sharpe +0.53, t +2.02, 11/15 yrs+, Holdout +14.91% (SHADOW ONLY)
  UK100/GER40 never trade real: a live-faithful M5 replay gives t 0.95 / 1.37 (reports/LOWTF_RESEARCH_2026-12-02.md).

Rule on completed D1 broker bar (17:00 New York rollover):
* Entry: IBS = (close - low) / (high - low) < 0.25 -> LONG at live ask.
* Exit: close > prev_high OR IBS > 0.75 (or symbol-specific protective hard stop).
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from jarvis.forward_tests.gold_asia import _market_closed
from jarvis.forward_tests.index_dipbuy import rollovers, shadow_result, swap_frac

logger = logging.getLogger("JARVIS_ForwardTest")

TAG = "FT_IBS"
STRATEGY = "INDEX_IBS_D1"
STYLE = "D1_SWING"
IBS_ENTRY = 0.25
IBS_EXIT = 0.75
MAX_REAL_OPEN = 3
CHECK_SEC = 300.0
FRESH_TICK_S = 120.0
PENDING_MAX_H = 36.0
REAL_RETRY_MAX_H = 1.0      # a "Market closed" order is retried this long after the paper entry
# Paper only, journalled beside the market fill (reports/LOWTF_RESEARCH_2026-12-02.md, next step 2):
# a buy limit ALT_K x ATR14(M5) under the ask for ALT_BARS M5 bars, then a market entry.
ALT_K, ALT_BARS = 0.5, 6

# Symbol-customized protective stops validated with intrabar lows on 15y XM history.
SYMBOL_STOPS: Dict[str, float] = {
    "US500Cash#": 0.015,
    "UK100Cash#": 0.020,
    "US100Cash#": 0.025,
    "GER40Cash#": 0.025,
}
SYMBOLS = tuple(SYMBOL_STOPS.keys())
# Never real: under a live-faithful M5 replay these are t 0.95 / 1.37 (reports/LOWTF_RESEARCH_2026-12-02.md).
SHADOW_ONLY = frozenset({"UK100Cash#", "GER40Cash#"})

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_DIR = os.path.join(_REPO, "data", "forward_tests")


def signal(df: pd.DataFrame) -> Dict[str, Any]:
    """IBS signal on the last completed D1 bar of `df` (oldest first)."""
    if df is None or len(df) < 2:
        return {"entry": False, "exit": False, "ibs": float("nan"), "close": 0.0}
    h = df["high"].astype(float).to_numpy()
    l = df["low"].astype(float).to_numpy()
    c = df["close"].astype(float).to_numpy()
    rng = h[-1] - l[-1]
    if not (rng > 0 and np.isfinite(c[-1]) and np.isfinite(h[-2])):
        return {"entry": False, "exit": False, "ibs": float("nan"), "close": float(c[-1])}
    ibs = float((c[-1] - l[-1]) / rng)
    return {
        "close": float(c[-1]),
        "prev_high": float(h[-2]),
        "ibs": ibs,
        "entry": bool(ibs < IBS_ENTRY),
        "exit": bool(c[-1] > h[-2] or ibs > IBS_EXIT),
    }


class IndexIBSForwardTest:
    def __init__(self, orchestrator, symbols=SYMBOLS, state_dir: str = STATE_DIR):
        self.orch = orchestrator
        self.symbols = tuple(symbols)
        self.state_path = os.path.join(state_dir, "index_ibs_state.json")
        self.journal_path = os.path.join(state_dir, "index_ibs_shadow.jsonl")
        self._last_check = 0.0
        self.state = self._load()

    def _load(self) -> Dict[str, Any]:
        try:
            with open(self.state_path, encoding="utf-8") as f:
                s = json.load(f)
            return {"last_bar": s.get("last_bar", {}), "open": s.get("open", {}), "pending": s.get("pending", {})}
        except (OSError, ValueError):
            return {"last_bar": {}, "open": {}, "pending": {}}

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=1)
        os.replace(tmp, self.state_path)

    def _journal(self, row: Dict[str, Any]) -> None:
        os.makedirs(os.path.dirname(self.journal_path), exist_ok=True)
        with open(self.journal_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")

    def step(self) -> None:
        """Every CHECK_SEC: check protective stops, completed D1 bars, and execute on fresh ticks."""
        try:
            from jarvis.forward_tests.research_leads import forward_test_enabled
            if not forward_test_enabled(self.orch) or time.time() - self._last_check < CHECK_SEC:
                return
            self._last_check = time.time()
            for sym in self.symbols:
                try:
                    self._check_stop(sym)
                    self._scan(sym)
                    self._act(sym)
                    self._alt_fill(sym)
                except Exception as e:  # noqa: BLE001
                    logger.warning("%s %s: %s", TAG, sym, e)
            self._save()
        except Exception as e:  # noqa: BLE001
            logger.warning("Forward test %s step failed: %s", TAG, e)

    def _check_stop(self, sym: str) -> None:
        o = self.state["open"].get(sym)
        if not o or not o.get("stop_px"):
            return
        tick = self.orch.mt5_client.get_tick(sym)
        if not isinstance(tick, dict) or float(tick.get("age_s", 1e9)) > FRESH_TICK_S:
            return
        bid = float(tick["bid"])
        if bid <= float(o["stop_px"]):
            now = datetime.now(timezone.utc)
            self._close_shadow(sym, o, min(float(o["stop_px"]), bid), now, exit_bar=o.get("entry_bar", ""), stopped=True)
            if self._real_exit(sym, reason=f"{TAG}_STOP_EXIT"):
                self.state["pending"].pop(sym, None)
            else:                                        # _act tries again until the broker confirms
                self.state["pending"][sym] = {"action": "EXIT", "bar": o.get("entry_bar", ""), "at": now.isoformat()}

    def _scan(self, sym: str) -> None:
        df = self.orch.data_feed.fetch_rates(sym, timeframe="D1", num_bars=15, include_current_bar=False)
        if df is None or len(df) < 3 or "SYNTHETIC" in str(getattr(df, "attrs", {}).get("data_source", "")).upper():
            return
        bar = str(df["time"].iloc[-1] if "time" in df.columns else df.index[-1])
        if self.state["last_bar"].get(sym) == bar:
            return
        self.state["last_bar"][sym] = bar
        sig = signal(df)
        is_open = sym in self.state["open"] or self._real_position(sym) is not None
        if sig["entry"] and not is_open:
            self.state["pending"][sym] = {"action": "BUY", "bar": bar, "ibs": round(sig["ibs"], 4),
                                          "at": datetime.now(timezone.utc).isoformat()}
        elif sig["exit"] and is_open:
            self.state["pending"][sym] = {"action": "EXIT", "bar": bar, "ibs": round(sig["ibs"], 4),
                                          "at": datetime.now(timezone.utc).isoformat()}

    def _act(self, sym: str) -> None:
        p = self.state["pending"].get(sym)
        if not p:
            self._retry_entry(sym)
            return
        if datetime.now(timezone.utc) - datetime.fromisoformat(p["at"]) > timedelta(hours=PENDING_MAX_H):
            self.state["pending"].pop(sym, None)
            return
        tick = self.orch.mt5_client.get_tick(sym)
        if not isinstance(tick, dict) or float(tick.get("age_s", 1e9)) > FRESH_TICK_S:
            return
        now = datetime.now(timezone.utc)
        if p["action"] == "BUY":
            ask = float(tick["ask"])
            stop_pct = SYMBOL_STOPS.get(sym, 0.025)
            stop_px = ask * (1.0 - stop_pct)
            self.state["open"][sym] = {
                "entry_ask": ask, "entry_utc": now.isoformat(), "entry_bar": p["bar"],
                "stop_pct": stop_pct, "stop_px": stop_px,
            }
            self._alt_arm(sym, ask, float(tick["bid"]))
            self.state["open"][sym]["real_retry"] = _market_closed(self._real_entry(sym, ask, stop_px))
        else:
            o = self.state["open"].get(sym)
            if o is not None:
                self._close_shadow(sym, o, float(tick["bid"]), now, exit_bar=p["bar"], stopped=False)
            if not self._real_exit(sym, reason=f"{TAG}_IBS_EXIT"):
                return                                   # stays pending: tried again until the broker confirms
        self.state["pending"].pop(sym, None)

    def _retry_entry(self, sym: str) -> None:
        """XM quotes the index at the reopen but rejected the 2026-12-10 and 12-15 orders as "Market closed"."""
        o = self.state["open"].get(sym)
        if not o or not o.get("real_retry"):
            return
        if datetime.now(timezone.utc) - datetime.fromisoformat(o["entry_utc"]) > timedelta(hours=REAL_RETRY_MAX_H):
            o["real_retry"] = False
            logger.info("%s %s real entry given up: market still closed (shadow continues)", TAG, sym)
            return
        tick = self.orch.mt5_client.get_tick(sym)
        if not isinstance(tick, dict) or float(tick.get("age_s", 1e9)) > FRESH_TICK_S:
            return
        ask = float(tick["ask"])
        o["real_retry"] = _market_closed(self._real_entry(sym, ask, ask * (1.0 - float(o["stop_pct"]))))

    def _m5(self, sym: str, n: int) -> Optional[pd.DataFrame]:
        df = self.orch.data_feed.fetch_rates(sym, timeframe="M5", num_bars=n, include_current_bar=False)
        if df is None or not len(df) or "SYNTHETIC" in str(getattr(df, "attrs", {}).get("data_source", "")).upper():
            return None
        return df.assign(_t=[str(x) for x in (df["time"] if "time" in df.columns else df.index)])

    def _alt_arm(self, sym: str, ask: float, bid: float) -> None:
        """Paper only: note the limit-then-chase price beside the market fill. Nothing is ordered."""
        try:
            from jarvis.backtesting.signal_scan import compute_atr
            df = self._m5(sym, 60)
            if df is None or len(df) < 20:
                return
            self.state["open"][sym].update(alt_limit=ask - ALT_K * float(compute_atr(df).iloc[-1]),
                                           alt_spread=ask - bid, alt_bar0=df["_t"].iloc[-1])
        except Exception as e:  # noqa: BLE001  the paper note must never block the entry
            logger.warning("%s %s limit-then-chase note failed: %s", TAG, sym, e)

    def _alt_fill(self, sym: str) -> None:
        """Resolve the paper limit once ALT_BARS M5 bars after the entry bar are complete."""
        o = self.state["open"].get(sym)
        if not o or "alt_limit" not in o or "alt_entry" in o:
            return
        df = self._m5(sym, ALT_BARS + 14)
        if df is None:
            return
        if df["_t"].iloc[0] > o["alt_bar0"]:        # the window is older than the bars on hand: unmeasured
            o["alt_entry"] = None
            return
        # The bar forming at entry is skipped (part of it is before the order), so fills are not flattered.
        w = df[df["_t"] > o["alt_bar0"]].iloc[1:ALT_BARS + 1]
        if len(w) < ALT_BARS:
            return
        spread, limit = float(o["alt_spread"]), float(o["alt_limit"])
        o["alt_filled"] = bool(float(w["low"].astype(float).min()) + spread <= limit)   # bars are bid prices
        o["alt_entry"] = limit if o["alt_filled"] else float(w["close"].astype(float).iloc[-1]) + spread

    def _close_shadow(self, sym: str, o: Dict[str, Any], bid: float, now: datetime,
                      exit_bar: str, stopped: bool) -> None:
        self.state["open"].pop(sym, None)
        info = self._symbol_info(sym)
        nights = rollovers(datetime.fromisoformat(o["entry_utc"]), now, int(getattr(info, "swap_rollover3days", 3)))
        sl = swap_frac(o["entry_ask"], float(getattr(info, "swap_long", 0.0)), int(getattr(info, "swap_mode", 1)),
                       float(getattr(info, "point", 0.01)), float(getattr(info, "trade_contract_size", 1.0))) if info else 0.0
        self._journal({
            "symbol": sym, "entry_utc": o["entry_utc"], "exit_utc": now.isoformat(),
            "entry_ask": o["entry_ask"], "exit_bid": bid, "entry_bar": o["entry_bar"],
            "exit_bar": exit_bar, "stopped": stopped, "stop_px": o.get("stop_px"),
            "alt_entry": o.get("alt_entry"), "alt_filled": o.get("alt_filled"),
            **shadow_result(o["entry_ask"], bid, nights, sl),
        })

    def _symbol_info(self, sym: str):
        try:
            import MetaTrader5 as mt5
            from jarvis.execution.broker_lock import locked
            return locked(mt5.symbol_info, sym)
        except Exception:  # noqa: BLE001
            return None

    def _real_position(self, sym: str):
        client = self.orch.mt5_client
        want = client.resolve_symbol_name(sym) if hasattr(client, "resolve_symbol_name") else sym
        for pos in client.get_open_positions() or []:
            if str(getattr(pos, "comment", "") or "").startswith(TAG) and getattr(pos, "symbol", "") in (sym, want):
                return pos
        return None

    def _real_exit(self, sym: str, reason: str) -> bool:
        """True once no real position is left; False when the close failed or the broker could not be read."""
        pos = self._real_position(sym)
        if pos is None:
            return getattr(self.orch.mt5_client, "last_positions_ok", True) is not False   # a failed read is not "flat"
        res = self.orch.mt5_client.close_position(pos.ticket)
        if res and res.get("status") in ("CLOSED", "PARTIALLY_CLOSED"):
            from jarvis.data import database
            database.TRADE_DB.set_exit_reason(pos.ticket, reason)
        logger.info("%s %s exit #%s (%s): %s", TAG, sym, pos.ticket, reason, res)
        return bool(res and res.get("status") == "CLOSED")

    def _halted(self) -> bool:
        acct = self.orch.mt5_client.get_account_snapshot()
        if self.orch.circuit_breaker.check_status().get("active"):
            return True
        return not self.orch.drawdown_guard.check_limits(acct.equity, acct.balance).get("passed", False)

    def _real_entry(self, sym: str, ask: float, stop: float) -> Optional[Dict[str, Any]]:
        """Send the real order; returns the broker result (None when skipped before sending)."""
        from jarvis.config.settings import SETTINGS
        from jarvis.forward_tests.modes import real_allowed
        if sym in SHADOW_ONLY or not real_allowed("index_ibs")[0]:
            return None
        client = self.orch.mt5_client
        mine = [p for p in (client.get_open_positions() or []) if str(getattr(p, "comment", "") or "").startswith(TAG)]
        if len(mine) >= MAX_REAL_OPEN or self._real_position(sym) is not None or self._halted():
            return None
        spec = client.get_symbol_trading_spec(sym) or {}
        if int(spec.get("digits", 5)) >= 4:
            logger.info("%s %s real entry skipped: no live index spec", TAG, sym)
            return None
        from jarvis.risk.position_sizing import PositionSizer
        acct = client.get_account_snapshot()
        lots = PositionSizer.calculate_lot_size(
            account_balance=acct.equity, entry_price=ask, sl_price=stop,
            risk_pct=float(SETTINGS.risk.max_risk_per_trade_pct),
            symbol_info={**spec, "name": sym}, trade_style=STYLE,
        )
        if lots <= 0:
            logger.info("%s %s real entry skipped: min lot exceeds risk policy (shadow continues)", TAG, sym)
            return None
        from jarvis.forward_tests.research_leads import gated_forward_entry
        res = gated_forward_entry(self.orch, sym, "BUY", lots, stop, 0.0, ask, comment=TAG, style=STYLE, strategy=STRATEGY)
        logger.info("%s %s BUY %.2f lots @~%.2f stop %.2f: %s", TAG, sym, lots, ask, stop, res)
        if res and res.get("status") in ("FILLED", "PARTIAL", "POSITION_CONFIRMED"):
            from jarvis.data import database
            database.TRADE_DB.log_trade(
                ticket=res.get("ticket"), position_id=res.get("position_id"), symbol=sym, action="BUY",
                entry=float(res.get("price") or ask), sl=float(res.get("sl") or stop), tp=0.0, volume=lots, score=0.0,
                regime="FORWARD_TEST", ev=None, origin="broker",
                execution_mode=str(getattr(self.orch, "mode", "demo")).lower(),
                account_login=getattr(acct, "login", None), server=getattr(acct, "server", None),
                strategy=STRATEGY, trade_style=STYLE, planned_rr=None, **(res.get("fill_quality") or {}),
            )
        return res


def build(orchestrator) -> List[IndexIBSForwardTest]:
    from jarvis.config.settings import SETTINGS
    from jarvis.forward_tests.modes import runs
    return [IndexIBSForwardTest(orchestrator)] if runs("index_ibs") else []
