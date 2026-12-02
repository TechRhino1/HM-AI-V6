"""Trade-by-trade replay on M5 (or M1) bars, with daily mark-to-market booking.

A trade is (entry_bar, planned_exit_bar, side, stop_abs_or_nan). `do_trade` walks it bar by bar applying a
stop (fixed or a per-bar ratchet path) and optional overlays, and returns a TradeRec. `book` turns TradeRecs
into a daily return series per unit notional:

* mode="mtm" (default): each trade is marked at every broker-day close it holds through, so the daily series
  carries the open-trade swings; costs on the fill days, swap on each rollover day.
* mode="exit": the whole trade on its exit day (the exp10/exp11 booking; kept only to reproduce them).

Costs: half the bar's recorded spread + half of SLIPPAGE_PIPS per side, times cost_mult. Swap: today's XM
rate per rollover, tripled on the broker's triple day (swap_mult scales it for sensitivity tests).
Ported from scratch/exp10_lowtf_overlays.py (walk/do_trade unchanged).
"""
from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional

import numpy as np
import pandas as pd

from tools.research.data import spec as _spec

SLIPPAGE_PIPS = 0.5


def swap_frac(ref_price: float, swap: float, mode: int, point: float, contract: float) -> float:
    """One night's swap as a signed fraction of notional (+ = credit)."""
    if ref_price <= 0 or contract <= 0:
        return 0.0
    if mode in (0, 1):
        return swap * point / ref_price
    if mode in (2, 3, 4):
        return swap / (ref_price * contract)
    if mode in (5, 6):
        return swap / 100.0 / 360.0
    return 0.0


class Bars:
    """Numpy views of one symbol's bars on the broker clock, plus the cost and swap model."""

    def __init__(self, sym: str, df: pd.DataFrame, spec: Optional[Dict] = None):
        sp = spec or _spec(sym)
        self.sym, self.spec, self.idx = sym, sp, df.index
        self.o, self.h, self.l, self.c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        pts = df["spread"].to_numpy(float)
        self.sp_pts = np.where(pts > 0, pts, float(sp["spread_points"]))
        pip = sp["point"] * 10 if int(sp["digits"]) in (3, 5) else sp["point"]
        # per-side cost as a fraction of the bar's open, at 1x
        self.costu = 0.5 * (self.sp_pts * float(sp["point"]) + SLIPPAGE_PIPS * pip) / self.o
        pc = np.roll(self.c, 1)
        tr = np.maximum(self.h - self.l, np.maximum(np.abs(self.h - pc), np.abs(self.l - pc)))
        tr[0] = self.h[0] - self.l[0]
        self.atr = pd.Series(tr).rolling(14, min_periods=14).mean().to_numpy()
        self.bm = (df.index.hour * 60 + df.index.minute).to_numpy()
        self.day = df.index.normalize()
        self.dayi = self.day.to_numpy().astype("datetime64[D]").astype(np.int64)
        self.wd = df.index.weekday.to_numpy()
        ref = float(sp.get("bid") or self.o[-1])
        self.swap_l = swap_frac(ref, sp["swap_long"], sp["swap_mode"], sp["point"], sp["contract"])
        self.swap_s = swap_frac(ref, sp["swap_short"], sp["swap_mode"], sp["point"], sp["contract"])
        r3 = int(sp["rollover3days"])
        self.triple_wd = (r3 - 1) % 7 if 0 <= r3 <= 6 else -1
        dh = df["high"].groupby(self.day).max()
        self.prev_day_high = dh.shift(1).reindex(self.day).to_numpy()
        dmed = df["spread"].groupby(self.day).median().rolling(20, min_periods=10).median().shift(1)
        self.spread_med20 = dmed.reindex(self.day).to_numpy()
        self.days = np.unique(self.dayi)
        self.all_days = pd.DatetimeIndex(self.days.astype("datetime64[D]"))


class TradeRec(NamedTuple):
    e: int        # entry bar (filled at ep)
    x: int        # exit bar (filled at xp)
    side: int
    ep: float
    xp: float


def walk(B: Bars, e: int, x: int, side: int, ep: float, stop: float, R: float, ov: dict,
         stop_path: Optional[np.ndarray] = None, tp: float = np.nan) -> tuple:
    """Hold from bar e (filled at ep) to the open of bar x unless an exit fires. Returns (exit_bar, exit_px).
    tp: optional absolute take-profit; filled at tp (or the open if it gapped through). If a bar touches
    both the stop and the tp, the stop wins (the conservative reading of an M1/M5 bar)."""
    o, h, l, c, atr = B.o, B.h, B.l, B.c, B.atr
    be_r, trail, ts_bm, ibs_exit = ov.get("be_r"), ov.get("trail_atr"), ov.get("time_stop_bm"), ov.get("ibs_intraday")
    peak, ts_done = ep, False
    k = e
    while k < x:
        if k > e:
            if stop_path is not None and not np.isnan(stop_path[k]):
                stop = max(stop, stop_path[k]) if side > 0 else min(stop, stop_path[k])
            if ts_bm is not None and not ts_done and B.bm[k] >= ts_bm and B.dayi[k] == B.dayi[e]:
                ts_done = True
                if (o[k] - ep) * side < 0:
                    return k, o[k]
        if not np.isnan(stop):
            if side > 0 and l[k] <= stop:
                return k, (min(o[k], stop) if k > e else stop)
            if side < 0 and h[k] >= stop:
                return k, (max(o[k], stop) if k > e else stop)
        if not np.isnan(tp):
            if side > 0 and h[k] >= tp:
                return k, (max(o[k], tp) if k > e else tp)
            if side < 0 and l[k] <= tp:
                return k, (min(o[k], tp) if k > e else tp)
        peak = max(peak, h[k]) if side > 0 else min(peak, l[k])
        run = (peak - ep) * side
        if be_r is not None and R > 0 and run >= be_r * R:
            stop = max(stop, ep) if side > 0 else (ep if np.isnan(stop) else min(stop, ep))
        if trail is not None and R > 0 and run >= R and not np.isnan(atr[k]):
            cand = peak - side * trail * atr[k]
            stop = max(stop, cand) if side > 0 else min(stop, cand)
        if ibs_exit and k + 1 < x and not np.isnan(B.prev_day_high[k]) and c[k] > B.prev_day_high[k]:
            return k + 1, o[k + 1]
        k += 1
    return x, o[x]


def do_trade(B: Bars, e: int, x: int, side: int, stop0: float, ov: Optional[dict] = None,
             stop_path=None, stop_pct=None, events=None, tp: float = np.nan) -> Optional[TradeRec]:
    """One trade with overlays (entry vetoes, limit entry, stop, exits). None if the trade is not taken."""
    ov = ov or {}
    if e < 2 or x <= e or x >= len(B.o):
        return None
    if ov.get("veto_spread") and not np.isnan(B.spread_med20[e]) and B.sp_pts[e] > 2.0 * B.spread_med20[e]:
        return None
    if ov.get("veto_shock") and not np.isnan(B.atr[e - 2]) and (B.h[e - 1] - B.l[e - 1]) > 3.0 * B.atr[e - 2]:
        return None
    if ov.get("veto_event") and events is not None:
        t0 = B.idx[e].value
        j = np.searchsorted(events, t0 - 15 * 60 * 10**9)
        if j < len(events) and events[j] <= t0 + 15 * 60 * 10**9:
            return None
    ep = B.o[e]
    lim_k, lim_n, lim_mode = ov.get("lim_k"), ov.get("lim_n"), ov.get("lim_mode")
    if lim_k is not None:
        if np.isnan(B.atr[e - 1]):
            return None
        lim = B.o[e] - side * lim_k * B.atr[e - 1]
        filled = None
        for j in range(e, min(e + lim_n, x)):
            if (side > 0 and B.l[j] <= lim) or (side < 0 and B.h[j] >= lim):
                filled = (j, min(B.o[j], lim) if side > 0 else max(B.o[j], lim))
                break
        if filled is None:
            if lim_mode == "skip":
                return None
            j = min(e + lim_n, x - 1)
            filled = (j, B.o[j])
        e, ep = filled
    if stop_pct is not None:
        stop0 = ep * (1.0 - side * stop_pct)
    R = abs(ep - stop0) if not np.isnan(stop0) else 0.0
    xb, xp = walk(B, e, x, side, ep, stop0, R, ov, stop_path, tp)
    return TradeRec(e, xb, side, ep, xp)


def run_trades(B: Bars, trades: list, ov: Optional[dict] = None, stop_path=None, stop_pct=None,
               events=None) -> List[TradeRec]:
    """trades: (e, x, side, stop0) or (e, x, side, stop0, tp) tuples."""
    out = []
    for t in trades:
        e, x, side, stop0 = t[:4]
        r = do_trade(B, e, x, side, stop0, ov, stop_path, stop_pct, events, t[4] if len(t) > 4 else np.nan)
        if r is not None:
            out.append(r)
    return out


def book(B: Bars, recs: List[TradeRec], cost_mult: float = 1.0, mode: str = "mtm",
         swap_mult: float = 1.0) -> pd.Series:
    """Daily net return per unit notional over every broker day with bars (no-trade days are 0)."""
    acc = np.zeros(len(B.days))
    pos = lambda k: np.searchsorted(B.days, B.dayi[k])
    for r in recs:
        e, x, s, ep, xp = r
        sw = (B.swap_l if s > 0 else B.swap_s) * swap_mult
        # day-end bars held through (a rollover happens after each of them)
        ends = np.nonzero(B.dayi[e + 1:x + 1] != B.dayi[e:x])[0] + e
        cost = cost_mult * (B.costu[e] * B.o[e] / ep + B.costu[x] * B.o[x] / xp)
        if mode == "exit":
            nights = float(np.sum(np.where(B.wd[ends] == B.triple_wd, 3.0, 1.0)))
            acc[pos(x)] += s * (xp / ep - 1.0) - cost + sw * nights
            continue
        # fixed lots: each day's P&L is the price change over the ENTRY price, so the days sum to the trade
        prev = ep
        acc[pos(e)] -= cost_mult * B.costu[e] * B.o[e] / ep
        for k in ends:
            acc[pos(k)] += s * (B.c[k] - prev) / ep + sw * (3.0 if B.wd[k] == B.triple_wd else 1.0)
            prev = B.c[k]
        acc[pos(x)] += s * (xp - prev) / ep - cost_mult * B.costu[x] * B.o[x] / xp
    return pd.Series(acc, index=B.all_days)


def trade_returns(B: Bars, recs: List[TradeRec], cost_mult: float = 1.0) -> pd.DataFrame:
    """One row per trade (entry/exit time, net return incl. swap) for journals and per-trade stats."""
    rows = []
    for e, x, s, ep, xp in recs:
        ends = np.nonzero(B.dayi[e + 1:x + 1] != B.dayi[e:x])[0] + e
        nights = float(np.sum(np.where(B.wd[ends] == B.triple_wd, 3.0, 1.0)))
        net = s * (xp / ep - 1.0) - cost_mult * (B.costu[e] * B.o[e] / ep + B.costu[x] * B.o[x] / xp) \
            + (B.swap_l if s > 0 else B.swap_s) * nights
        rows.append((B.idx[e], B.idx[x], s, ep, xp, net))
    return pd.DataFrame(rows, columns=["entry", "exit", "side", "entry_px", "exit_px", "net"])
