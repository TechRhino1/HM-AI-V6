"""Phase A studies: every candidate of reports/STYLE_REDESIGN_PREREG_2026-12-02.md (+ addendum 1).

Each family writes one daily book per config to <OUT>/<family>/<config>.parquet with columns
r1 (1x cost), r15 (1.5x cost), rs2 (1x cost, swap x2), plus <config>.json with per-symbol trade counts.
Trade rules replay through tools.research.replay (daily mark-to-market, fixed lots); position rules
through tools.strategy_lab.net_daily. Books are the equal-weight mean over the symbols a rule trades.

    python -m tools.research.studies S1 S2 ...      (families: S1-S5 D1 D2 W2 H1 H2 X1 X2 SLEEVES)
"""
from __future__ import annotations

import itertools
import json
import math
import os
import sys
import time
from typing import Callable, Dict, List

import numpy as np
import pandas as pd

from tools import strategy_lab as lab
from tools.research import baselines as BL, data as D, replay as R

OUT = os.environ.get("HM_RESEARCH_OUT", r"D:\HM_V5.0\research_out\phase_a")
FX = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD"]
METALS = ["XAUUSD", "XAGUSD"]
US_IDX = ["US500", "NAS100", "US30"]
EU_IDX = ["GER40", "UK100"]
DESIGN = FX + METALS + US_IDX + EU_IDX
FRESH = ["AUS200CASH", "CHN50CASH", "EU50CASH", "FRA40CASH", "HK50CASH", "IT40CASH", "JP225CASH", "NETH25CASH",
         "SPAINCASH", "SWI20CASH", "US2000CASH", "CHINAHCASH", "SING30CASH"]
FRESH_EU = ["EU50CASH", "FRA40CASH", "IT40CASH", "SPAINCASH", "NETH25CASH", "SWI20CASH"]
XS = US_IDX + EU_IDX + FRESH
# (open, close) minute-of-day on the broker clock
SESSION = {**{s: (990, 1380) for s in US_IDX}, **{s: (600, 1110) for s in EU_IDX + FRESH_EU},
           **{s: (600, 1140) for s in FX + METALS}}


# ── plumbing ───────────────────────────────────────────────────────────────────────
def cfg_name(g: dict) -> str:
    return "_".join(f"{k}{v}" for k, v in sorted(g.items()))


def _save(family: str, cfg: str, per_sym: Dict[str, Dict[str, pd.Series]], meta: Dict) -> None:
    os.makedirs(os.path.join(OUT, family), exist_ok=True)
    cols = {}
    for k in ("r1", "r15", "rs2"):
        cols[k] = pd.DataFrame({s: v[k] for s, v in per_sym.items()}).fillna(0.0).mean(axis=1)
    pd.DataFrame(cols).sort_index().to_parquet(os.path.join(OUT, family, f"{cfg}.parquet"))
    json.dump(meta, open(os.path.join(OUT, family, f"{cfg}.json"), "w", encoding="utf-8"), indent=1, default=str)


def _trade_series(B: R.Bars, recs: List[R.TradeRec]) -> Dict[str, pd.Series]:
    return {"r1": R.book(B, recs, 1.0), "r15": R.book(B, recs, 1.5), "rs2": R.book(B, recs, 1.0, swap_mult=2.0)}


def _pos_series(b: pd.DataFrame, pos: np.ndarray, sym: str) -> Dict[str, pd.Series]:
    sp = D.spec(sym)
    s15 = dict(sp, spread_points=sp["spread_points"] * 1.5)
    sw2 = dict(sp, swap_long=sp["swap_long"] * 2, swap_short=sp["swap_short"] * 2)
    r1 = lab.net_daily(b, pos, sp, sp["pip"])
    # 1.5x: the spread and the slippage (through the pip argument) both scaled
    r15 = lab.net_daily(b.assign(spread=b["spread"] * 1.5), pos, s15, sp["pip"] * 1.5)
    return {"r1": r1, "r15": r15, "rs2": lab.net_daily(b, pos, sw2, sp["pip"])}


def _run_trade_family(family: str, syms: List[str], tf: str, grid: List[dict],
                      gen: Callable[[R.Bars, str, dict], list], full: bool = True,
                      prep: Callable[[str], pd.DataFrame] = None) -> None:
    acc = {cfg_name(g): ({}, {}) for g in grid}
    for sym in syms:
        try:
            m = prep(sym) if prep else D.bars(sym, tf, full=full)
        except FileNotFoundError:
            continue
        B = R.Bars(sym, m)
        B._m = m
        for g in grid:
            recs = R.run_trades(B, gen(B, sym, g))
            acc[cfg_name(g)][0][sym] = _trade_series(B, recs)
            acc[cfg_name(g)][1][sym] = len(recs)
        print(f"{family} {sym} done", flush=True)
        del m, B
    for g in grid:
        per, meta = acc[cfg_name(g)]
        _save(family, cfg_name(g), per, {"config": g, "trades": meta, "tf": tf})


def day_slices(B: R.Bars):
    starts = np.searchsorted(B.dayi, B.days)
    return zip(starts, np.append(starts[1:], len(B.dayi)))


def atr_d1(B: R.Bars) -> np.ndarray:
    """ATR14 of broker-day bars, known before each day (shifted), mapped onto every intraday bar."""
    if not hasattr(B, "_atr_d1"):
        d = D.resample(B._m, "1D")
        pc = d["close"].shift(1)
        tr = pd.concat([d["high"] - d["low"], (d["high"] - pc).abs(), (d["low"] - pc).abs()], axis=1).max(axis=1)
        B._atr_d1 = tr.rolling(14, min_periods=14).mean().shift(1).reindex(B.day).to_numpy()
    return B._atr_d1


# ── SCALP ──────────────────────────────────────────────────────────────────────────
def s1_gen(B, sym, g):
    ob, cb = SESSION[sym]
    out = []
    for s, t in day_slices(B):
        bm = B.bm[s:t]
        i0 = int(np.searchsorted(bm, ob))
        if i0 + g["N"] + 1 >= t - s or bm[i0] > ob + 2:
            continue
        r0, r1 = s + i0, s + i0 + g["N"]
        if B.bm[r1 - 1] - ob > g["N"] + 2:
            continue
        hi, lo = B.h[r0:r1].max(), B.l[r0:r1].min()
        if (hi - lo) / B.o[r1] < 10 * 2 * B.costu[r1]:
            continue
        k = r1
        while k < t - 1 and B.bm[k] < cb:
            if B.c[k] > hi or B.c[k] < lo:
                side = 1 if B.c[k] > hi else -1
                e = k + 1
                x = s + min(int(np.searchsorted(bm, B.bm[e] + g["H"])), t - s - 1)
                if x > e:
                    out.append((e, x, side, lo if side > 0 else hi))
                break
            k += 1
    return out


LIQ = {**{s: (990, 1380) for s in US_IDX}, **{s: (600, 1110) for s in EU_IDX}, **{s: (600, 1140) for s in FX + METALS}}


def s2_gen(B, sym, g):
    ob, cb = LIQ[sym]
    c, atr, n = B.c, B.atr, len(B.c)
    mv = np.zeros(n)
    mv[5:] = c[5:] - c[:-5]
    ok5 = np.zeros(n, bool)
    ok5[5:] = (B.dayi[5:] == B.dayi[:-5]) & (B.bm[5:] - B.bm[:-5] == 5)
    cand = np.nonzero(ok5 & (np.abs(mv) >= g["k"] * atr) & (B.bm >= ob) & (B.bm < cb) & ~np.isnan(atr))[0]
    out, nxt = [], 0
    for i in cand:
        e, x = i + 1, i + 1 + g["H"]
        if i < nxt or x >= n or B.dayi[x] != B.dayi[i]:
            continue
        side = -1 if mv[i] > 0 else 1
        out.append((e, x, side, B.o[e] - side * g["k"] * atr[i]))
        nxt = x
    return out


_EVENTS = None


def _events() -> np.ndarray:
    global _EVENTS
    if _EVENTS is None:
        repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        dj = json.load(open(os.path.join(repo, "data", "news_history_usd.json"), encoding="utf-8"))
        t = pd.DatetimeIndex(pd.to_datetime([e["utc_iso"] for e in dj["events"]
                                             if str(e.get("impact", "")).upper() == "HIGH"], utc=True))
        _EVENTS = np.sort(D.broker_clock(t).to_numpy().astype("datetime64[ns]").astype(np.int64))
    return _EVENTS


def s3_gen(B, sym, g):
    ns = B.idx.to_numpy().astype("datetime64[ns]").astype(np.int64)
    out = []
    for ev in _events():
        j = int(np.searchsorted(ns, ev))
        if j < 15 or j + 31 >= len(ns) or ns[j] - ev >= 60 * 10**9 or ns[j + 30] - ev > 40 * 60 * 10**9:
            continue
        d = np.sign(B.c[j + g["M"] - 1] - B.o[j])
        if d == 0 or np.isnan(B.atr[j - 1]):
            continue
        side = int(d if g["mode"] == "cont" else -d)
        e = j + g["M"]
        out.append((e, j + 30, side, B.o[e] - side * 2 * B.atr[j - 1]))
    return out


def s4_gen(B, sym, g, session=None):
    ob, cb = (session or SESSION)[sym]
    ad = atr_d1(B)
    out, prev_close = [], np.nan
    for s, t in day_slices(B):
        bm = B.bm[s:t]
        i0 = int(np.searchsorted(bm, ob))
        if i0 < t - s and bm[i0] <= ob + 5 and not np.isnan(prev_close) and not np.isnan(ad[s]):
            e = s + i0
            gap = B.o[e] - prev_close
            if abs(gap) >= g["g"] * ad[s]:
                side = -1 if gap > 0 else 1
                xi = int(np.searchsorted(bm, ob + 90 if g["T"] == "90" else cb))
                x = s + min(xi, t - s - 1)
                if x > e:
                    out.append((e, x, side, B.o[e] - side * ad[s], prev_close))
        ci = int(np.searchsorted(bm, cb)) - 1
        if ci >= 0:
            prev_close = B.c[s + ci]
    return out


def s5_gen(B, sym, g):
    ad, n = atr_d1(B), len(B.o)
    hb = int(g["H"] / 5)
    out = []
    pdh = pdl = np.nan
    for s, t in day_slices(B):
        if not (np.isnan(pdh) or np.isnan(ad[s])):
            up = np.nonzero(B.h[s:t] > pdh + g["x"] * ad[s])[0]
            dn = np.nonzero(B.l[s:t] < pdl - g["x"] * ad[s])[0]
            for side, hits, lvl in ((-1, up, pdh), (1, dn, pdl)):
                if not len(hits):
                    continue
                k = s + hits[0]
                for j in range(k, min(k + 3, t - 2)):
                    if (B.c[j] < lvl) if side < 0 else (B.c[j] > lvl):
                        e = j + 1
                        ext = B.h[k:j + 1].max() if side < 0 else B.l[k:j + 1].min()
                        x = min(e + hb, t - 1, n - 1)
                        if x > e:
                            out.append((e, x, side, ext))
                        break
        pdh, pdl = B.h[s:t].max(), B.l[s:t].min()
    return out


# ── DAY_TRADING ────────────────────────────────────────────────────────────────────
def d1_gen(B, sym, g, session=None):
    ob, cb = (session or SESSION)[sym]
    out, last_down = [], None
    sl = list(day_slices(B))
    for di, (s, t) in enumerate(sl):
        bm = B.bm[s:t]
        i0, i1 = int(np.searchsorted(bm, ob)), int(np.searchsorted(bm, cb))
        if i0 >= t - s or i1 >= t - s or bm[i0] > ob + 10 or i1 <= i0:
            continue
        o_bar, c_bar = s + i0, s + i1
        if g["leg"] == "intraday" and (g["filt"] == "all" or last_down):
            out.append((o_bar, c_bar, 1, np.nan))
        session_down = B.c[c_bar - 1] < B.o[o_bar]
        if g["leg"] == "overnight" and di + 1 < len(sl) and (g["filt"] == "all" or session_down):
            s2, t2 = sl[di + 1]
            j0 = int(np.searchsorted(B.bm[s2:t2], ob))
            if j0 < t2 - s2:
                out.append((c_bar, s2 + j0, 1, np.nan))
        last_down = session_down
    return out


def d2_gen(B, sym, g):
    out, ranges = [], []
    for s, t in day_slices(B):
        bm = B.bm[s:t]
        a1, x_i = int(np.searchsorted(bm, 600)), int(np.searchsorted(bm, 1140))
        if a1 < 8 or x_i >= t - s:
            ranges.append(np.nan)
            continue
        hi, lo = B.h[s:s + a1].max(), B.l[s:s + a1].min()
        rng = hi - lo
        med = np.nanmedian(ranges[-60:]) if len(ranges) >= 20 else np.nan
        ranges.append(rng)
        if g["filt"] == "narrow" and not (rng < med):
            continue
        for k in range(s + a1, s + x_i - 1):
            if B.c[k] > hi or B.c[k] < lo:
                d = 1 if B.c[k] > hi else -1
                if g["mode"] == "follow":
                    side, stop = d, (lo if d > 0 else hi)
                else:  # addendum 1: one range width beyond the breakout
                    side, stop = -d, ((hi + rng) if d > 0 else (lo - rng))
                out.append((k + 1, s + x_i, side, stop))
                break
    return out


# ── position rules ─────────────────────────────────────────────────────────────────
def pair_positions(a: pd.DataFrame, b: pd.DataFrame, L: int, ent: float):
    la, lb = np.log(a["close"]), np.log(b["close"])
    beta = la.rolling(L).cov(lb) / lb.rolling(L).var()
    sp = la - beta * lb
    z = ((sp - sp.rolling(L).mean()) / sp.rolling(L).std()).to_numpy()
    bt = beta.to_numpy()
    pa, pb = np.zeros(len(z)), np.zeros(len(z))
    pos, b0, locked = 0, 0.0, False
    for i in range(len(z)):
        zi = z[i]
        if np.isnan(zi) or np.isnan(bt[i]):
            pos = 0
        elif pos != 0 and abs(zi) > 4:
            pos, locked = 0, True        # stopped: wait for the spread to come back before re-entering
        elif pos != 0 and zi * pos >= 0:
            pos = 0                       # z crossed zero
        elif pos == 0:
            if locked and abs(zi) < 0.5:
                locked = False
            if not locked and abs(zi) > ent:
                pos, b0 = (-1 if zi > 0 else 1), bt[i]
        pa[i], pb[i] = pos, -pos * b0     # hedge ratio fixed at entry (no daily re-hedging costs)
    return pa, pb


def run_pairs(family: str, pairs, tf: str, grid: List[dict]) -> None:
    rule = {"H1": "1h", "D1": "1D"}[tf]
    frames = {}
    for A, Bn in pairs:
        a, b = D.resample(D.bars(A, "M5"), rule), D.resample(D.bars(Bn, "M5"), rule)
        j = a.index.intersection(b.index)
        frames[(A, Bn)] = (a.loc[j], b.loc[j])
    for g in grid:
        per, meta = {}, {}
        for (A, Bn), (a, b) in frames.items():
            pa, pb = pair_positions(a, b, g["L"], g["e"])
            sa, sb = _pos_series(a, pa, A), _pos_series(b, pb, Bn)
            per[f"{A}/{Bn}"] = {k: sa[k].add(sb[k], fill_value=0.0) for k in sa}
            meta[f"{A}/{Bn}"] = int(np.sum(np.diff(pa, prepend=0) != 0))
        _save(family, cfg_name(g), per, {"config": g, "changes": meta, "tf": tf})
        print(f"{family} {cfg_name(g)} done", flush=True)


def compression_positions(b: pd.DataFrame, S: int, both: bool) -> np.ndarray:
    c = b["close"]
    bw = 4 * c.rolling(20).std() / c.rolling(20).mean()
    squeeze = (bw <= bw.rolling(S, min_periods=S).quantile(0.2)).to_numpy()
    hi20, lo20 = b["high"].rolling(20).max().shift(1).to_numpy(), b["low"].rolling(20).min().shift(1).to_numpy()
    hi10, lo10 = b["high"].rolling(10).max().shift(1).to_numpy(), b["low"].rolling(10).min().shift(1).to_numpy()
    cc = c.to_numpy()
    pos, p = np.zeros(len(cc)), 0
    for i in range(1, len(cc)):
        if (p == 1 and cc[i] < lo10[i]) or (p == -1 and cc[i] > hi10[i]):
            p = 0
        if p == 0 and squeeze[i - 1]:
            if cc[i] > hi20[i]:
                p = 1
            elif both and cc[i] < lo20[i]:
                p = -1
        pos[i] = p
    return pos


def vol_target(r: pd.Series, n: int = 60, target: float = 0.10, cap: float = 5.0) -> pd.Series:
    """Weight that scales a unit position to `target` annualized vol on a trailing n-day estimate (known at t)."""
    return (target / (r.rolling(n, min_periods=20).std() * math.sqrt(252))).clip(upper=cap)


def h2_positions(d1: pd.DataFrame, L: int) -> np.ndarray:
    c = d1["close"]
    w = (np.sign(c / c.shift(L) - 1.0) * vol_target(c.pct_change())).fillna(0.0)
    wk = pd.Series(d1.index.to_period("W"), index=d1.index)
    return w.where(wk != wk.shift(1)).ffill().fillna(0.0).to_numpy()   # rebalanced weekly


def run_h1(grid, syms=US_IDX + EU_IDX + METALS, family="H1"):
    bars = {s: D.resample(D.bars(s, "M5"), "4h") for s in syms}
    for g in grid:
        per, meta = {}, {}
        for s, b in bars.items():
            pos = compression_positions(b, g["S"], g["side"] == "both")
            per[s] = _pos_series(b, pos, s)
            meta[s] = int(np.sum(np.diff(pos, prepend=0) != 0))
        _save(family, cfg_name(g), per, {"config": g, "changes": meta})
        print(f"{family} {cfg_name(g)} done", flush=True)


def run_h2(grid):
    d1 = {s: D.bars(s, "D1") for s in DESIGN}
    for g in grid:
        _save("H2", cfg_name(g), {s: _pos_series(d, h2_positions(d, g["L"]), s) for s, d in d1.items()}, {"config": g})
        print(f"H2 {cfg_name(g)} done", flush=True)


def _has(s: str) -> bool:
    try:
        D.path_of(s, "M5")
        return s in D.specs()
    except FileNotFoundError:
        return False


def run_x1(grid):
    d1 = {s: D.bars(s, "D1") for s in XS if _has(s)}
    closes = pd.DataFrame({s: d["close"] for s, d in d1.items()}).sort_index().ffill()
    vol = {s: vol_target(d["close"].pct_change()) for s, d in d1.items()}
    month = closes.index.to_period("M")
    rebal = closes.index[np.r_[True, month[1:] != month[:-1]]]
    for g in grid:
        n = 3
        score = closes.shift(21) / closes.shift(21 + g["L"]) - 1.0
        wts = pd.DataFrame(0.0, index=rebal, columns=closes.columns)
        for d in rebal:
            sc = score.loc[d].dropna()
            if len(sc) < 2 * n:
                continue
            wts.loc[d, sc.nlargest(n).index] = 1.0
            if g["side"] == "ls":
                wts.loc[d, sc.nsmallest(n).index] = -1.0
        per = {}
        for s, d in d1.items():
            w = wts[s].reindex(d.index, method="ffill").fillna(0.0) * vol[s].reindex(d.index).fillna(0.0)
            per[s] = _pos_series(d, w.to_numpy(), s)
        held = n * (2 if g["side"] == "ls" else 1)
        # the book is the sum over held positions / number held (a mean over all 18 would dilute it)
        scale = len(per) / held
        _save("X1", cfg_name(g), {k: {c: v[c] * scale for c in v} for k, v in per.items()}, {"config": g})
        print(f"X1 {cfg_name(g)} done", flush=True)


# ── live sleeves (baselines for X3, A1, A2 and the M1 refinement) ─────────────────
SLEEVES = ["GOLD", "USDJPY", "IBS_US500", "IBS_NAS100"]


def sleeve_trades(name: str, tf: str = "M5"):
    full = tf == "M1"
    if name == "GOLD":
        m = D.bars("XAUUSD", tf, full=full)
        B = R.Bars("XAUUSD", m)
        return B, R.run_trades(B, BL.gold_trades(B), {}, None, BL.GOLD_STOP)
    if name == "USDJPY":
        m = D.bars("USDJPY", tf, full=full)
        B = R.Bars("USDJPY", m)
        tr, sp = BL.usdjpy_trades(B, m)
        return B, R.run_trades(B, tr, {"be_r": 1.0}, sp)
    sym = {"IBS_US500": "US500", "IBS_NAS100": "NAS100"}[name]
    B = R.Bars(sym, D.bars(sym, tf, full=full))
    return B, BL.run_ibs(B, D.resample(D.bars(sym, "M5"), "1D"), BL.IBS_STOPS[sym])


def run_sleeves() -> None:
    os.makedirs(os.path.join(OUT, "SLEEVE"), exist_ok=True)
    for name in SLEEVES:
        for tf in ("M5", "M1"):
            B, recs = sleeve_trades(name, tf)
            _save("SLEEVE", f"{name}_{tf}", {name: _trade_series(B, recs)}, {"trades": len(recs)})
            R.trade_returns(B, recs).to_parquet(os.path.join(OUT, "SLEEVE", f"{name}_{tf}_trades.parquet"))
            print(f"SLEEVE {name} {tf}: {len(recs)} trades", flush=True)


GRIDS = {
    "S1": [{"N": n, "H": h} for n, h in itertools.product((5, 15), (30, 60))],
    "S2": [{"k": k, "H": h} for k, h in itertools.product((3, 4), (15, 30))],
    "S3": [{"M": m, "mode": md} for m, md in itertools.product((1, 5), ("cont", "fade"))],
    "S4": [{"g": g, "T": t} for g, t in itertools.product((0.25, 0.5), ("90", "close"))],
    "S5": [{"x": x, "H": h} for x, h in itertools.product((0.1, 0.2), (60, 240))],
    "D1": [{"leg": l, "filt": f} for l, f in itertools.product(("intraday", "overnight"), ("all", "afterdown"))],
    "D2": [{"mode": m, "filt": f} for m, f in itertools.product(("follow", "fade"), ("all", "narrow"))],
    "W2": [{"L": l, "e": e} for l, e in itertools.product((120, 480), (2.0, 2.5))],
    "H1": [{"S": s, "side": d} for s, d in itertools.product((120, 250), ("long", "both"))],
    "H2": [{"L": l} for l in (63, 126, 252)],
    "X1": [{"L": l, "side": d} for l, d in itertools.product((63, 126, 252), ("long", "ls"))],
    "X2": [{"L": l, "e": e} for l, e in itertools.product((60, 120), (2.0, 2.5))],
}


def run(family: str) -> None:
    t0 = time.time()
    if family == "S1":
        _run_trade_family("S1", DESIGN, "M1", GRIDS["S1"], s1_gen)
    elif family == "S2":
        _run_trade_family("S2", DESIGN, "M1", GRIDS["S2"], s2_gen)
    elif family == "S3":
        _run_trade_family("S3", ["EURUSD", "USDJPY", "XAUUSD", "US500"], "M1", GRIDS["S3"], s3_gen)
    elif family == "S4":
        _run_trade_family("S4", US_IDX + EU_IDX, "M1", GRIDS["S4"], s4_gen)
    elif family == "S5":
        _run_trade_family("S5", DESIGN, "M5", GRIDS["S5"], s5_gen, full=False)
    elif family == "D1":
        _run_trade_family("D1", US_IDX + EU_IDX, "M5", GRIDS["D1"], d1_gen, full=False)
    elif family == "D2":
        _run_trade_family("D2", FX + ["XAUUSD"], "M15", GRIDS["D2"], d2_gen,
                          prep=lambda s: D.resample(D.bars(s, "M5"), "15min"))
    elif family == "W2":
        run_pairs("W2", [("EURUSD", "GBPUSD"), ("AUDUSD", "NZDUSD"), ("US500", "NAS100"), ("XAUUSD", "XAGUSD")],
                  "H1", GRIDS["W2"])
    elif family == "H1":
        run_h1(GRIDS["H1"])
    elif family == "H2":
        run_h2(GRIDS["H2"])
    elif family == "X1":
        run_x1(GRIDS["X1"])
    elif family == "X2":
        run_pairs("X2", [("US500", "NAS100"), ("US30", "US500"), ("GER40", "EU50CASH")], "D1", GRIDS["X2"])
    elif family == "SLEEVES":
        run_sleeves()
    else:
        raise SystemExit(f"unknown family {family}")
    print(f"== {family} finished in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    for fam in sys.argv[1:]:
        run(fam)
