"""Demo-only forward test: USDJPY# H1 Carry-Aligned SuperTrend(10, 3.0) (SWING).

Validated across 15 years of real XM MT5 data (2011-2025 OOS) + blind holdout (2025-12-01 to 2026-12-01)
net of real spread, 0.5 pip slippage, and real XM swap (reports/MULTI_STYLE_EDGE_RESULTS_2026-12-01.md):

* +4.54%/yr unit notional, Sharpe +0.70, t +2.64, Holdout +2.45%, 1.5x cost t +2.27.
* Positive carry alignment: LONG ONLY (earns +0.13 bp/day swap; avoids -1.84 bp/day short swap bleed).
* Median SuperTrend stop distance 0.48% (~$4.81 at 0.01 lot) -> fits $449 demo account immediately.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from jarvis.forward_tests.index_dipbuy import rollovers, shadow_result, swap_frac

logger = logging.getLogger("JARVIS_ForwardTest")

TAG = "FT_UJST"
STRATEGY = "USDJPY_H1_SUPERTREND_CARRY"
STYLE = "SWING"
SYMBOL = "USDJPY#"
ST_PERIOD = 10
ST_MULT = 3.0
CHECK_SEC = 60.0
FRESH_TICK_S = 120.0
MAX_HOLD_ST_MIN_DIST_PCT = 0.002  # minimum 0.20% stop distance to avoid spread noise
BE_TRIGGER_R = 1.0  # move the stop to entry once bid >= entry + 1R

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_DIR = os.path.join(_REPO, "data", "forward_tests")


def supertrend_signal(df: pd.DataFrame, period: int = ST_PERIOD, mult: float = ST_MULT) -> Dict[str, Any]:
    """Compute SuperTrend(period, mult) on completed H1 bars (oldest first).

    Returns {"dir": 1|-1, "stop_px": float, "close": float, "entry": bool, "exit": bool}.
    """
    if df is None or len(df) < period + 10:
        return {"dir": 0, "stop_px": 0.0, "close": 0.0, "entry": False, "exit": False}
    h = df["high"].astype(float).to_numpy()
    l = df["low"].astype(float).to_numpy()
    c = df["close"].astype(float).to_numpy()
    tr = pd.concat([
        df["high"].astype(float) - df["low"].astype(float),
        (df["high"].astype(float) - df["close"].astype(float).shift(1)).abs(),
        (df["low"].astype(float) - df["close"].astype(float).shift(1)).abs(),
    ], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1.0 / period, adjust=False).mean().to_numpy()
    hl2 = (h + l) / 2.0
    upper = hl2 + mult * atr
    lower = hl2 - mult * atr

    dir_ = 1
    f_ub, f_lb = float(upper[0]), float(lower[0])
    for i in range(1, len(c)):
        if np.isnan(atr[i]):
            continue
        f_lb = float(lower[i]) if (lower[i] > f_lb or c[i - 1] < f_lb) else f_lb
        f_ub = float(upper[i]) if (upper[i] < f_ub or c[i - 1] > f_ub) else f_ub
        if dir_ == 1 and c[i] < f_lb:
            dir_ = -1
        elif dir_ == -1 and c[i] > f_ub:
            dir_ = 1

    stop_px = min(f_lb, float(c[-1]) * (1.0 - MAX_HOLD_ST_MIN_DIST_PCT))
    return {
        "dir": dir_,
        "stop_px": float(stop_px),
        "close": float(c[-1]),
        "entry": bool(dir_ == 1),
        "exit": bool(dir_ == -1),
    }


class USDJPYCarryForwardTest:
    def __init__(self, orchestrator, state_dir: str = STATE_DIR, period: int = ST_PERIOD, mult: float = ST_MULT,
                 name: str = "usdjpy_carry", real: bool = True):
        self.orch = orchestrator
        # real=False is a paper-only variant (paper_lab): it journals and never reaches the order code.
        self.period, self.mult, self.real = int(period), float(mult), bool(real)
        self.state_path = os.path.join(state_dir, f"{name}_state.json")
        self.journal_path = os.path.join(state_dir, f"{name}_shadow.jsonl")
        self._last_check = 0.0
        self.state = self._load()

    def _load(self) -> Dict[str, Any]:
        try:
            with open(self.state_path, encoding="utf-8") as f:
                s = json.load(f)
            return {"last_bar": s.get("last_bar"), "open": s.get("open"), "leg_entered": bool(s.get("leg_entered", False))}
        except (OSError, ValueError):
            return {"last_bar": None, "open": None, "leg_entered": False}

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
        try:
            from jarvis.forward_tests.research_leads import forward_test_enabled
            if not forward_test_enabled(self.orch) or time.time() - self._last_check < CHECK_SEC:
                return
            self._last_check = time.time()
            self._check_stop()
            self._scan()
            self._save()
        except Exception as e:  # noqa: BLE001
            logger.warning("Forward test %s step failed: %s", TAG, e)

    def _check_stop(self) -> None:
        o = self.state.get("open")
        if not o or not o.get("stop_px"):
            return
        tick = self.orch.mt5_client.get_tick(SYMBOL)
        if not isinstance(tick, dict) or float(tick.get("age_s", 1e9)) > FRESH_TICK_S:
            return
        bid = float(tick["bid"])
        if bid <= float(o["stop_px"]):
            now = datetime.now(timezone.utc)
            self._close_shadow(o, min(float(o["stop_px"]), bid), now, exit_bar=o.get("entry_bar", ""), stopped=True)
            self._real_exit(reason=f"{TAG}_STOP_EXIT")
            return
        # Break-even at +1R (the one M5 overlay that passed, reports/LOWTF_RESEARCH_2026-12-02.md).
        # shortcut: trades opened before r0 was stored take R from the current stop, which may already be ratcheted.
        entry = float(o["entry_ask"])
        r0 = float(o.setdefault("r0", entry - float(o["stop_px"])))
        if r0 > 0 and bid >= entry + BE_TRIGGER_R * r0 and float(o["stop_px"]) < entry:
            o["stop_px"] = entry

    def _scan(self) -> None:
        df = self.orch.data_feed.fetch_rates(SYMBOL, timeframe="H1", num_bars=250, include_current_bar=False)
        if df is None or len(df) < self.period + 20 or "SYNTHETIC" in str(getattr(df, "attrs", {}).get("data_source", "")).upper():
            return
        bar = str(df["time"].iloc[-1] if "time" in df.columns else df.index[-1])
        if self.state.get("last_bar") == bar:
            return
        self.state["last_bar"] = bar
        sig = supertrend_signal(df, self.period, self.mult)
        tick = self.orch.mt5_client.get_tick(SYMBOL)
        if not isinstance(tick, dict) or float(tick.get("age_s", 1e9)) > FRESH_TICK_S:
            return
        now = datetime.now(timezone.utc)
        o = self.state.get("open")
        real_pos = self._real_position()

        if sig["entry"] and not self.state.get("leg_entered") and o is None and real_pos is None:
            ask = float(tick["ask"])
            stop_px = min(sig["stop_px"], ask * (1.0 - MAX_HOLD_ST_MIN_DIST_PCT))
            if stop_px <= 0 or stop_px >= ask:
                return
            self.state["open"] = {"entry_ask": ask, "entry_utc": now.isoformat(), "entry_bar": bar, "stop_px": stop_px,
                                  "r0": ask - stop_px}
            self.state["leg_entered"] = True
            self._real_entry(ask, stop_px)
        elif sig["entry"] and o is not None:
            # Ratchet shadow stop upward along SuperTrend lower band (never loosen)
            new_stop = max(float(o.get("stop_px") or 0.0), sig["stop_px"])
            if new_stop < float(tick["bid"]):
                o["stop_px"] = new_stop
        elif sig["exit"]:
            self.state["leg_entered"] = False
            if o is not None:
                self._close_shadow(o, float(tick["bid"]), now, exit_bar=bar, stopped=False)
            if real_pos is not None:
                self._real_exit(reason=f"{TAG}_ST_FLIP_EXIT")

    def _close_shadow(self, o: Dict[str, Any], bid: float, now: datetime, exit_bar: str, stopped: bool) -> None:
        self.state["open"] = None
        info = self._symbol_info()
        nights = rollovers(datetime.fromisoformat(o["entry_utc"]), now, int(getattr(info, "swap_rollover3days", 3)))
        sl = swap_frac(o["entry_ask"], float(getattr(info, "swap_long", 0.0)), int(getattr(info, "swap_mode", 0)),
                       float(getattr(info, "point", 0.001)), float(getattr(info, "trade_contract_size", 100000.0))) if info else 0.0
        self._journal({
            "symbol": SYMBOL, "entry_utc": o["entry_utc"], "exit_utc": now.isoformat(),
            "entry_ask": o["entry_ask"], "exit_bid": bid, "entry_bar": o["entry_bar"],
            "exit_bar": exit_bar, "stopped": stopped, "stop_px": o.get("stop_px"),
            **shadow_result(o["entry_ask"], bid, nights, sl),
        })

    def _symbol_info(self):
        try:
            import MetaTrader5 as mt5
            return mt5.symbol_info(SYMBOL)
        except Exception:  # noqa: BLE001
            return None

    def _real_position(self):
        if not self.real:  # a paper variant must not see, hold off for, or close the live rule's position
            return None
        client = self.orch.mt5_client
        want = client.resolve_symbol_name(SYMBOL) if hasattr(client, "resolve_symbol_name") else SYMBOL
        for pos in client.get_open_positions() or []:
            if str(getattr(pos, "comment", "") or "").startswith(TAG) and getattr(pos, "symbol", "") in (SYMBOL, want):
                return pos
        return None

    def _real_exit(self, reason: str) -> None:
        pos = self._real_position()
        if pos is None:
            return
        res = self.orch.mt5_client.close_position(pos.ticket)
        if res and res.get("status") in ("CLOSED", "PARTIALLY_CLOSED"):
            from jarvis.data import database
            database.TRADE_DB.set_exit_reason(pos.ticket, reason)
        logger.info("%s exit #%s (%s): %s", TAG, pos.ticket, reason, res)

    def _halted(self) -> bool:
        acct = self.orch.mt5_client.get_account_snapshot()
        if self.orch.circuit_breaker.check_status().get("active"):
            return True
        return not self.orch.drawdown_guard.check_limits(acct.equity, acct.balance).get("passed", False)

    def _real_entry(self, ask: float, stop: float) -> None:
        from jarvis.forward_tests.modes import real_allowed
        if not self.real or not real_allowed("usdjpy_carry")[0] or self._real_position() is not None or self._halted():
            return
        client = self.orch.mt5_client
        spec = client.get_symbol_trading_spec(SYMBOL) or {}
        from jarvis.config.settings import SETTINGS
        from jarvis.risk.position_sizing import PositionSizer
        acct = client.get_account_snapshot()
        lots = PositionSizer.calculate_lot_size(
            account_balance=acct.equity, entry_price=ask, sl_price=stop,
            risk_pct=float(SETTINGS.risk.max_risk_per_trade_pct),
            symbol_info={**spec, "name": SYMBOL}, trade_style=STYLE,
        )
        if lots <= 0:
            logger.info("%s real entry skipped: min lot exceeds risk policy (shadow continues)", TAG)
            return
        from jarvis.forward_tests.research_leads import gated_forward_entry
        res = gated_forward_entry(self.orch, SYMBOL, "BUY", lots, stop, 0.0, ask, comment=TAG, style=STYLE, strategy=STRATEGY)
        logger.info("%s BUY %.2f lots @~%.3f stop %.3f: %s", TAG, lots, ask, stop, res)
        if res and res.get("status") in ("FILLED", "PARTIAL", "POSITION_CONFIRMED"):
            from jarvis.data import database
            database.TRADE_DB.log_trade(
                ticket=res.get("ticket"), position_id=res.get("position_id"), symbol=SYMBOL, action="BUY",
                entry=float(res.get("price") or ask), sl=float(res.get("sl") or stop), tp=0.0, volume=lots, score=0.0,
                regime="FORWARD_TEST", ev=None, origin="broker",
                execution_mode=str(getattr(self.orch, "mode", "demo")).lower(),
                account_login=getattr(acct, "login", None), server=getattr(acct, "server", None),
                strategy=STRATEGY, trade_style=STYLE, planned_rr=None, **(res.get("fill_quality") or {}),
            )


def build(orchestrator) -> List[USDJPYCarryForwardTest]:
    from jarvis.config.settings import SETTINGS
    from jarvis.forward_tests.modes import runs
    return [USDJPYCarryForwardTest(orchestrator)] if runs("usdjpy_carry") else []
