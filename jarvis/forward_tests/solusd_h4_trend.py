"""Demo-only forward test: SOLUSD# H4 EMA(20/50) Trend Follow + ADX(14) >= 20 (H4_SWING).

Unproven. Replayed 2026-12-14 on real XM M5 bars (2021-09..2026-12, spread and swap charged): n=78, win rate 25.6%,
+0.22R per trade, t 0.85, 2022 -8.0R and 2024 -0.4R, BUY +0.39R, SELL +0.07R. An earlier note here claimed +0.461R,
PF 1.56 and a profit in all six years; that did not reproduce. Four variants were tested on 2026-12-15
(reports/GOLD_LOCK_SOL_PREREG_2026-12-15.md): an H4 EMA(200) side filter was best, +0.57R on 2025-26, but on 17
trades (t 0.93), so it did not pass and the rule is unchanged.

* Signal: completed H4 EMA(20) crosses EMA(50) with ADX(14) >= 20.0.
* Geometry: SL = min(2.0 * ATR(14), 6% * close) + spread, TP = 4.5 * SL, hold to SL/TP (no early
  BE/trail, exempt from daily 22:00 UTC rollover flatten as an FT_ strategy).
"""
from __future__ import annotations

import logging
from typing import Any, Dict

import numpy as np
import pandas as pd

from jarvis.forward_tests.base import _LeadBase

logger = logging.getLogger("JARVIS_ForwardTest")

SYMBOL = "SOLUSD"
TAG = "FT_SOL_H4"
STRATEGY = "SOLUSD_H4_EMA_TREND"
STYLE = "H4_SWING"
STOP_ATR = 2.0
SL_CAP_PCT = 0.06
TP_RR = 4.5
MIN_ADX = 20.0
ENABLED_MODES = ("demo",)


def evaluate(df: pd.DataFrame) -> Dict[str, Any]:
    """Compute completed-H4 EMA(20/50) crossover + ADX(14) signal on oldest-first OHLCV DataFrame."""
    if df is None or len(df) < 60:
        return {"entry": 0, "close": 0.0, "atr": 0.0, "adx": 0.0}
    h = df["high"].astype(float)
    l = df["low"].astype(float)
    c = df["close"].astype(float)
    pc = c.shift(1)
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    atr14 = tr.rolling(14).mean()
    ema20 = c.ewm(span=20, adjust=False).mean()
    ema50 = c.ewm(span=50, adjust=False).mean()

    up, dn = h.diff(), -l.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    atr_e = tr.ewm(alpha=1.0 / 14.0, adjust=False).mean().replace(0, np.nan)
    pdi = 100.0 * pdm.ewm(alpha=1.0 / 14.0, adjust=False).mean() / atr_e
    mdi = 100.0 * mdm.ewm(alpha=1.0 / 14.0, adjust=False).mean() / atr_e
    dx = 100.0 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    adx14 = dx.ewm(alpha=1.0 / 14.0, adjust=False).mean()

    a_val = float(atr14.iloc[-1]) if not np.isnan(atr14.iloc[-1]) else 0.0
    adx_val = float(adx14.iloc[-1]) if not np.isnan(adx14.iloc[-1]) else 0.0
    c_val = float(c.iloc[-1])
    entry = 0
    if a_val > 0 and c_val > 0 and adx_val >= MIN_ADX:
        e20_cur, e50_cur = float(ema20.iloc[-1]), float(ema50.iloc[-1])
        e20_prv, e50_prv = float(ema20.iloc[-2]), float(ema50.iloc[-2])
        if e20_cur > e50_cur and e20_prv <= e50_prv:
            entry = 1
        elif e20_cur < e50_cur and e20_prv >= e50_prv:
            entry = -1
    return {"entry": entry, "close": c_val, "atr": a_val, "adx": adx_val}


class SOLUSDTrendH4ForwardTest:
    """Executes completed H4 EMA(20/50) trend crossovers on SOLUSD# in demo mode."""

    def __init__(self, orchestrator):
        self.orch = orchestrator
        self._last_bar = None

    _halted = _LeadBase._halted

    def _has_open(self) -> bool:
        for p in self.orch.mt5_client.get_open_positions() or []:
            if str(getattr(p, "comment", "") or "").startswith(TAG):
                return True
        return False

    def step(self) -> None:
        """Evaluate once per completed H4 bar. Never raises into the orchestration loop."""
        try:
            from jarvis.config.settings import SETTINGS
            from jarvis.forward_tests.base import forward_test_enabled
            if not getattr(SETTINGS.forward_tests, "sol_h4_trend", False):
                return
            if not forward_test_enabled(self.orch):
                return
            df = self.orch.data_feed.fetch_rates(SYMBOL, timeframe="H4", num_bars=250, include_current_bar=False)
            if df is None or len(df) < 60 or "SYNTHETIC" in str(getattr(df, "attrs", {}).get("data_source", "")).upper():
                return
            bar = df["time"].iloc[-1] if "time" in df.columns else df.index[-1]
            if bar == self._last_bar:
                return
            self._last_bar = bar
            sig = evaluate(df)
            if sig["entry"] == 0 or self._has_open() or self._halted():
                return
            self._enter(sig["entry"], sig["close"], sig["atr"])
        except Exception as e:
            logger.warning("Forward test %s step failed: %s", TAG, e)

    def _enter(self, side: int, close: float, atr: float) -> None:
        from jarvis.config.settings import SETTINGS
        from jarvis.data.symbol_registry import resolve
        from jarvis.forward_tests.base import gated_forward_entry
        from jarvis.risk.position_sizing import PositionSizer

        client = self.orch.mt5_client
        acct = client.get_account_snapshot()
        spec = client.get_symbol_trading_spec(SYMBOL) or {}
        reg = resolve(SYMBOL)
        tick = client.get_tick(SYMBOL) if hasattr(client, "get_tick") else None
        spread_dist = 0.0
        if isinstance(tick, dict) and tick.get("ask", 0) > tick.get("bid", 0) > 0:
            spread_dist = float(tick["ask"]) - float(tick["bid"])
        max_spread_dist = float(reg.max_spread_pips) * float(reg.pip_size)
        if spread_dist > max_spread_dist > 0:
            logger.info("%s entry skipped: live spread %.2f > max %.2f", TAG, spread_dist, max_spread_dist)
            return

        ref = float(tick["ask"] if side == 1 else tick["bid"]) if (isinstance(tick, dict) and tick.get("ask", 0) > 0 and tick.get("bid", 0) > 0) else close
        sl_dist = min(STOP_ATR * atr, ref * SL_CAP_PCT) + spread_dist
        digits = int(getattr(reg, "digits", 2) or 2)
        stop = round(ref - sl_dist if side == 1 else ref + sl_dist, digits)
        tp = round(ref + sl_dist * TP_RR if side == 1 else ref - sl_dist * TP_RR, digits)

        lots = PositionSizer.calculate_lot_size(
            account_balance=float(getattr(acct, "equity", 0.0) or 0.0),
            entry_price=ref,
            sl_price=stop,
            risk_pct=float(SETTINGS.risk.max_risk_per_trade_pct),
            symbol_info={**spec, "name": SYMBOL},
            target_rr=TP_RR,
            trade_style=STYLE,
        )
        if lots <= 0:
            logger.info("%s entry skipped: minimum lot exceeds risk policy.", TAG)
            return

        order = "BUY" if side == 1 else "SELL"
        res = gated_forward_entry(
            self.orch, SYMBOL, order, lots, stop, tp, ref,
            comment=TAG, style=STYLE, strategy=STRATEGY,
        )
        logger.info("%s %s %.2f lots @~%.2f SL=%.2f TP=%.2f: %s", TAG, order, lots, ref, stop, tp, res)
        if res and res.get("status") in ("FILLED", "PARTIAL", "POSITION_CONFIRMED"):
            from jarvis.data import database
            database.TRADE_DB.log_trade(
                ticket=res.get("ticket"), position_id=res.get("position_id"), symbol=SYMBOL, action=order,
                entry=float(res.get("price") or ref), sl=float(res.get("sl") or stop), tp=float(res.get("tp") or tp),
                volume=lots, score=0.0, regime="FORWARD_TEST", ev=0.22, origin="broker",
                execution_mode=str(getattr(self.orch, "mode", "demo")).lower(),
                account_login=getattr(acct, "login", None), server=getattr(acct, "server", None),
                strategy=STRATEGY, trade_style=STYLE, planned_rr=TP_RR, **(res.get("fill_quality") or {}),
            )


def build(orchestrator) -> list:
    return [SOLUSDTrendH4ForwardTest(orchestrator)]
