"""The deployed forward-test rules, as replay inputs (ported from scratch/exp10-exp11).

gold_trades:    jarvis/forward_tests/gold_asia.py    long 01:00 -> 10:00 broker, account-sized stop
usdjpy_trades:  jarvis/forward_tests/usdjpy_carry.py H1 SuperTrend(10,3) long-only, ratcheting band stop
run_ibs:        jarvis/forward_tests/index_ibs.py    D1 IBS < 0.25, exit close > prior high or IBS > 0.75,
                after an early exit flat until the next IBS < 0.25 close (the live re-entry rule)
dipbuy_pos:     jarvis/forward_tests/index_dipbuy.py close < SMA50 - 2.5 SD50, exit close >= SMA50
"""
from __future__ import annotations

from typing import List, Optional

import numpy as np
import pandas as pd

from tools.research.data import resample
from tools.research.replay import Bars, TradeRec, do_trade

GOLD_STOP = 0.00423   # the account-sized stop at $449 (gold_asia.stop_pct_for_equity)
IBS_STOPS = {"US500": 0.015, "NAS100": 0.025, "UK100": 0.020, "GER40": 0.025}


def _day_slices(B: Bars):
    starts = np.searchsorted(B.dayi, B.days)
    return zip(starts, np.append(starts[1:], len(B.dayi)))


def gold_trades(B: Bars, exit_bm: int = 600, day_ok=None) -> list:
    """exit_bm: broker minute of the exit (600 = 10:00); day_ok(day) -> bool filters entry days."""
    trades = []
    for s, t in _day_slices(B):
        bm = B.bm[s:t]
        ein = np.where((bm >= 60) & (bm < 90))[0]
        if not len(ein) or (day_ok is not None and not day_ok(B.day[s])):
            continue
        xin = np.where(bm >= exit_bm)[0]
        x = s + xin[0] if len(xin) else t  # missed exit -> first bar of the next day
        if x < len(B.o):
            trades.append((s + ein[0], x, 1, np.nan))
    return trades


def supertrend_band(h1: pd.DataFrame, n: int = 10, mult: float = 3.0):
    h, l, c = h1["high"].to_numpy(float), h1["low"].to_numpy(float), h1["close"].to_numpy(float)
    tr = pd.concat([h1["high"] - h1["low"], (h1["high"] - h1["close"].shift(1)).abs(),
                    (h1["low"] - h1["close"].shift(1)).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1.0 / n, adjust=False).mean().to_numpy()
    hl2 = (h + l) / 2.0
    upper, lower = hl2 + mult * atr, hl2 - mult * atr
    dirs, flb = np.zeros(len(c)), np.full(len(c), np.nan)
    d, f_ub, f_lb = 1, upper[0], lower[0]
    for i in range(1, len(c)):
        f_lb = lower[i] if (lower[i] > f_lb or c[i - 1] < f_lb) else f_lb
        f_ub = upper[i] if (upper[i] < f_ub or c[i - 1] > f_ub) else f_ub
        if d == 1 and c[i] < f_lb:
            d = -1
        elif d == -1 and c[i] > f_ub:
            d = 1
        dirs[i], flb[i] = d, f_lb
    dirs[: n * 2] = 0
    return dirs, flb, c


def usdjpy_trades(B: Bars, m5: pd.DataFrame, n: int = 10, mult: float = 3.0, rule: str = "1h"):
    """Trades plus the per-M5-bar stop path (the band known after each bar's close)."""
    h1 = resample(m5, rule)
    dirs, flb, c = supertrend_band(h1, n, mult)
    sig_stop = np.minimum(flb, c * (1.0 - 0.002))
    close_t = (h1.index + pd.Timedelta(rule)).to_numpy()
    bar_t = B.idx.to_numpy()
    k = np.searchsorted(close_t, bar_t, side="right") - 1
    stop_path = np.where(k >= 0, sig_stop[np.clip(k, 0, None)], np.nan)
    trades, i_open = [], None
    for i in range(1, len(dirs)):
        if i_open is None and dirs[i] == 1 and dirs[i - 1] != 1:
            i_open = i
        elif i_open is not None and dirs[i] != 1:
            e, x = int(np.searchsorted(bar_t, close_t[i_open])), int(np.searchsorted(bar_t, close_t[i]))
            if e < x < len(bar_t):
                trades.append((e, x, 1, float(sig_stop[i_open])))
            i_open = None
    return trades, stop_path


def run_ibs(B: Bars, d1: pd.DataFrame, stop_pct: float, ov: Optional[dict] = None, events=None,
            entry_ibs: float = 0.25, exit_ibs: Optional[float] = 0.75) -> List[TradeRec]:
    """Sequential replay of index_ibs.py; orders decided at a D1 close fill at the next day's first M5 bar."""
    c, h, l = d1["close"].to_numpy(float), d1["high"].to_numpy(float), d1["low"].to_numpy(float)
    rng = np.where(h > l, h - l, np.nan)
    ibs = (c - l) / rng
    entry_ok = ibs < entry_ibs
    exit_ok = np.r_[False, (c[1:] > h[:-1]) | ((ibs[1:] > exit_ibs) if exit_ibs is not None else False)]
    days = d1.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    fill = lambda d: int(np.searchsorted(B.dayi, d + 1))
    recs, i = [], 1
    while i < len(c):
        if not entry_ok[i]:
            i += 1
            continue
        j = i + 1
        while j < len(c) and not exit_ok[j]:
            j += 1
        if j >= len(c):
            break
        x = fill(days[j])
        r = do_trade(B, fill(days[i]), x, 1, np.nan, ov, None, stop_pct, events)
        if r is None:
            i += 1
            continue
        recs.append(r)
        i = max(int(np.searchsorted(days, B.dayi[r.x])), i + 1) if r.x < x else j + 1
    return recs


def dipbuy_trades(B: Bars, d1: pd.DataFrame, n: int = 50, z: float = 2.5) -> list:
    c = d1["close"]
    m, sd = c.rolling(n, min_periods=n).mean(), c.rolling(n, min_periods=n).std()
    zz, ex = ((c - m) / sd).to_numpy(), (c >= m).to_numpy()
    days = d1.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    trades, i = [], 0
    while i < len(c):
        if not (zz[i] < -z):
            i += 1
            continue
        j = i + 1
        while j < len(c) and not ex[j]:
            j += 1
        if j >= len(c):
            break
        e, x = int(np.searchsorted(B.dayi, days[i] + 1)), int(np.searchsorted(B.dayi, days[j] + 1))
        if e < x < len(B.o):
            trades.append((e, x, 1, np.nan))
        i = j + 1
    return trades
