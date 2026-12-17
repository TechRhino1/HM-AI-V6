"""Demo-only forward test: D1 equity-index dip buying (R-IDX, reports/FRESH_UNIVERSE_RESULTS_2026-12-01.md).

Not a proven edge. Net of XM Ultra Low spread and swap it made money on 18 of 19 indices it had never seen
and on 17 of them in the last 12 months, but the book's t was 0.95 (the pre-registered bar was 2.0). It runs
on demo to collect a real, live, cost-included sample. Research rule, unchanged:

* on a COMPLETED D1 bar (broker day, 17:00 New York): long when the close is below SMA50 - 2.5 x SD50;
* exit on the first completed D1 bar whose close is at or above SMA50. No target.

Two layers, both on live MT5 prices:
1. SHADOW, every index in SYMBOLS: each signal is filled at the live ask (entry) and bid (exit) on the first
   fresh tick after the bar closes, plus today's swap for every rollover held. Rows go to
   data/forward_tests/index_dipbuy_shadow.jsonl. No orders. This is the main result.
2. REAL, registered indices only (symbol_registry asset class INDEX): a demo order when PositionSizer fits
   the broker minimum lot inside the risk policy (target max_risk_per_trade_pct / 4; a minimum lot may
   risk up to min_lot_max_risk_pct, else skipped), through gated_forward_entry (the shared hard risk gates).
   A protective stop 3 x ATR14 below entry is added (the research rule has none); at most MAX_REAL_OPEN.
   The real layer is additionally gated by forward_tests.index_dipbuy_real (default true); set it false
   to keep collecting the shadow sample without an unproven min-lot book.

Pre-registered reading: after >= 40 closed shadow trades, the rule is worth keeping only if the mean net
return per trade is > 0 and the real layer's live mean is >= 0 (GET /api/analytics/performance?by=strategy).
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from jarvis.forward_tests.base import _LeadBase

logger = logging.getLogger("JARVIS_ForwardTest")

TAG = "FT_IDB"
STRATEGY = "INDEX_DIPBUY_D1"
STYLE = "D1_DIPBUY"
N, Z = 50, 2.5
STOP_ATR = 3.0
MAX_REAL_OPEN = 3
CHECK_SEC = 300.0
FRESH_TICK_S = 120.0
PENDING_MAX_H = 36.0
SYMBOLS = ("GER40Cash#", "UK100Cash#", "US100Cash#", "US30Cash#", "US500Cash#", "US2000Cash#", "JP225Cash#",
           "FRA40Cash#", "EU50Cash#", "AUS200Cash#", "HK50Cash#", "IT40Cash#", "NETH25Cash#", "SWI20Cash#",
           "SpainCash#", "CA60Cash#", "ChinaHCash#", "CHN50Cash#", "Sing30Cash#", "TaiwanCash#", "GerMid50Cash#")
# Not traded: SA40Cash# and GerTech30Cash# (trade_mode 0 on the account, stale bars, 2026-12-01).
_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_DIR = os.path.join(_REPO, "data", "forward_tests")


def signal(df: pd.DataFrame) -> Dict[str, Any]:
    """The rule on the LAST bar of ``df`` (completed D1 bars, oldest first). Same maths as
    tools/strategy_lab.boll(b, 50, 2.5): z = (close - SMA50) / SD50 (sample SD)."""
    c = df["close"].astype(float)
    m, sd = c.rolling(N, min_periods=N).mean(), c.rolling(N, min_periods=N).std()
    h, l = df["high"].astype(float).to_numpy(), df["low"].astype(float).to_numpy()
    pc = np.r_[np.nan, c.to_numpy()[:-1]]
    tr = np.nanmax(np.c_[h - l, np.abs(h - pc), np.abs(l - pc)], axis=1)
    atr = float(pd.Series(tr).ewm(alpha=1 / 14, adjust=False).mean().iloc[-1])
    close, mean, sdev = float(c.iloc[-1]), float(m.iloc[-1]), float(sd.iloc[-1])
    ok = not (np.isnan(mean) or np.isnan(sdev) or sdev <= 0)
    return {"close": close, "sma": mean, "atr": atr,
            "entry": bool(ok and (close - mean) / sdev < -Z), "exit": bool(ok and close >= mean)}


def swap_frac(ref_price: float, swap: float, mode: int, point: float, contract: float) -> float:
    """One night's swap as a signed fraction of notional (+ = credit); same conversion as tools/strategy_lab."""
    if mode in (0, 1):
        return swap * point / ref_price
    if mode in (2, 3, 4):
        return swap / (ref_price * contract)
    if mode in (5, 6):
        return swap / 100.0 / 360.0
    return 0.0


def rollovers(entry_utc: datetime, exit_utc: datetime, triple_mt5_weekday: int) -> int:
    """Swap nights between two instants: one per weekday 17:00 New York rollover crossed, three on the
    broker's triple day (MT5 weekday, Sunday = 0)."""
    import zoneinfo
    ny = zoneinfo.ZoneInfo("America/New_York")
    day = lambda t: (t.astimezone(ny) + timedelta(hours=7)).date()          # broker date
    d, end, nights = day(entry_utc), day(exit_utc), 0
    triple = (triple_mt5_weekday - 1) % 7 if 0 <= triple_mt5_weekday <= 6 else -1
    while d < end:
        if d.weekday() < 5:
            nights += 3 if d.weekday() == triple else 1
        d += timedelta(days=1)
    return nights


def shadow_result(entry_ask: float, exit_bid: float, nights: int, swap_long_frac: float) -> Dict[str, float]:
    gross = exit_bid / entry_ask - 1.0                                   # the spread is inside ask -> bid
    return {"net_pct": round((gross + nights * swap_long_frac) * 100, 4), "gross_pct": round(gross * 100, 4),
            "swap_pct": round(nights * swap_long_frac * 100, 4), "nights": nights}


class IndexDipBuyForwardTest:
    def __init__(self, orchestrator, symbols=SYMBOLS, state_dir: str = STATE_DIR):
        self.orch = orchestrator
        self.symbols = tuple(symbols)
        self.state_path = os.path.join(state_dir, "index_dipbuy_state.json")
        self.journal_path = os.path.join(state_dir, "index_dipbuy_shadow.jsonl")
        self._last_check = 0.0
        self.state = self._load()

    # ── persistence ─────────────────────────────────────────────────────────────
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

    # ── loop ────────────────────────────────────────────────────────────────────
    def step(self) -> None:
        """Scan every CHECK_SEC: new completed D1 bars -> pending actions; act on fresh ticks. Never raises."""
        try:
            from jarvis.forward_tests.research_leads import forward_test_enabled
            if not forward_test_enabled(self.orch) or time.time() - self._last_check < CHECK_SEC:
                return
            self._last_check = time.time()
            for sym in self.symbols:
                try:
                    self._scan(sym)
                    self._act(sym)
                except Exception as e:  # noqa: BLE001 - one symbol must not stop the others
                    logger.warning("%s %s: %s", TAG, sym, e)
            self._save()
        except Exception as e:  # noqa: BLE001
            logger.warning("Forward test %s step failed: %s", TAG, e)

    def _scan(self, sym: str) -> None:
        df = self.orch.data_feed.fetch_rates(sym, timeframe="D1", num_bars=120, include_current_bar=False)
        if df is None or len(df) < N + 15 or "SYNTHETIC" in str(getattr(df, "attrs", {}).get("data_source", "")).upper():
            return
        bar = str(df["time"].iloc[-1] if "time" in df.columns else df.index[-1])
        if self.state["last_bar"].get(sym) == bar:
            return
        self.state["last_bar"][sym] = bar
        sig = signal(df)
        is_open = sym in self.state["open"] or self._real_position(sym) is not None
        if sig["entry"] and not is_open:
            self.state["pending"][sym] = {"action": "BUY", "atr": sig["atr"], "bar": bar, "close": sig["close"],
                                          "at": datetime.now(timezone.utc).isoformat()}
        elif sig["exit"] and is_open:
            self.state["pending"][sym] = {"action": "EXIT", "bar": bar, "at": datetime.now(timezone.utc).isoformat()}

    def _act(self, sym: str) -> None:
        p = self.state["pending"].get(sym)
        if not p:
            return
        if datetime.now(timezone.utc) - datetime.fromisoformat(p["at"]) > timedelta(hours=PENDING_MAX_H):
            logger.info("%s %s %s expired: no fresh quote within %.0fh", TAG, sym, p["action"], PENDING_MAX_H)
            self.state["pending"].pop(sym, None)
            return
        tick = self.orch.mt5_client.get_tick(sym)
        if not isinstance(tick, dict) or float(tick.get("age_s", 1e9)) > FRESH_TICK_S:
            return                                                       # market shut: wait for the open
        now = datetime.now(timezone.utc)
        if p["action"] == "BUY":
            self.state["open"][sym] = {"entry_ask": float(tick["ask"]), "entry_utc": now.isoformat(), "bar": p["bar"]}
            self._real_entry(sym, float(tick["ask"]), float(p["atr"]))
        else:
            o = self.state["open"].pop(sym, None)
            if o is not None:
                info = self._symbol_info(sym)
                nights = rollovers(datetime.fromisoformat(o["entry_utc"]), now, int(getattr(info, "swap_rollover3days", 3)))
                sl = swap_frac(o["entry_ask"], float(getattr(info, "swap_long", 0.0)), int(getattr(info, "swap_mode", 1)),
                               float(getattr(info, "point", 0.01)), float(getattr(info, "trade_contract_size", 1.0))) if info else 0.0
                self._journal({"symbol": sym, "entry_utc": o["entry_utc"], "exit_utc": now.isoformat(),
                               "entry_ask": o["entry_ask"], "exit_bid": float(tick["bid"]), "entry_bar": o["bar"],
                               "exit_bar": p["bar"], **shadow_result(o["entry_ask"], float(tick["bid"]), nights, sl)})
            if not self._real_exit(sym):
                return                                                   # stays pending until the broker confirms
        self.state["pending"].pop(sym, None)

    # ── real layer ──────────────────────────────────────────────────────────────
    def _symbol_info(self, sym: str):
        try:
            import MetaTrader5 as mt5
            return mt5.symbol_info(sym)
        except Exception:  # noqa: BLE001
            return None

    def _real_position(self, sym: str):
        client = self.orch.mt5_client
        want = client.resolve_symbol_name(sym) if hasattr(client, "resolve_symbol_name") else sym
        for pos in client.get_open_positions() or []:
            if str(getattr(pos, "comment", "") or "").startswith(TAG) and getattr(pos, "symbol", "") in (sym, want):
                return pos
        return None

    def _real_exit(self, sym: str) -> bool:
        """True once no real position is left; False when the close failed or the broker could not be read."""
        pos = self._real_position(sym)
        if pos is None:
            return getattr(self.orch.mt5_client, "last_positions_ok", True) is not False   # a failed read is not "flat"
        res = self.orch.mt5_client.close_position(pos.ticket)
        if res and res.get("status") in ("CLOSED", "PARTIALLY_CLOSED"):
            from jarvis.data import database
            database.TRADE_DB.set_exit_reason(pos.ticket, f"{TAG}_MEAN_EXIT")
        logger.info("%s %s mean exit #%s: %s", TAG, sym, pos.ticket, res)
        return bool(res and res.get("status") == "CLOSED")

    _halted = _LeadBase._halted  # the same check, one copy (forward_tests.base)

    def _real_entry(self, sym: str, ask: float, atr: float) -> None:
        from jarvis.config.settings import SETTINGS
        from jarvis.forward_tests.modes import real_allowed
        if not real_allowed("index_dipbuy")[0]:
            return                                                       # shadow only, or the kill switch
        from jarvis.data.symbol_registry import asset_class_of
        if asset_class_of(sym) != "INDEX":
            return                                                       # shadow only: no registered spec
        client = self.orch.mt5_client
        mine = [p for p in (client.get_open_positions() or []) if str(getattr(p, "comment", "") or "").startswith(TAG)]
        if len(mine) >= MAX_REAL_OPEN or self._real_position(sym) is not None or self._halted():
            return
        spec = client.get_symbol_trading_spec(sym) or {}
        if int(spec.get("digits", 5)) >= 4:
            logger.info("%s %s real entry skipped: no live index spec (FX-shaped fallback)", TAG, sym)
            return
        from jarvis.config.settings import SETTINGS
        from jarvis.risk.position_sizing import PositionSizer
        acct = client.get_account_snapshot()
        stop = ask - STOP_ATR * atr
        lots = PositionSizer.calculate_lot_size(account_balance=acct.equity, entry_price=ask, sl_price=stop,
                                                risk_pct=float(SETTINGS.risk.max_risk_per_trade_pct) / 4.0,
                                                symbol_info={**spec, "name": sym})
        if lots <= 0:
            logger.info("%s %s real entry skipped: minimum lot exceeds the risk policy (shadow continues)", TAG, sym)
            return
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


def build(orchestrator) -> List[IndexDipBuyForwardTest]:
    """Off unless forward_tests.index_dipbuy is true (config/settings.json); demo mode only."""
    from jarvis.config.settings import SETTINGS
    from jarvis.forward_tests.modes import runs
    return [IndexDipBuyForwardTest(orchestrator)] if runs("index_dipbuy") else []
