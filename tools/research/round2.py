"""Profit research round 2 (prereg addendum 3): R2 lower-turnover overlays, R3 literature families, R4 account size.

    python -m tools.research.round2 R2 R3 R4      -> <OUT>/round2_<study>.json + printed tables
(R1, the cost break-even, is computed from the saved Phase A runs: <OUT>/r1_cost_breakeven.csv.)
"""
from __future__ import annotations

import json
import math
import os
import sys

import numpy as np
import pandas as pd

from tools.research import account as AC, baselines as BL, data as D, replay as R
from tools.research.stats import HOLDOUT_START, deflated_sharpe, diff_t, stats
from tools.research.studies import OUT, US_IDX, EU_IDX, FRESH_EU, _pos_series, vol_target


def _ser(B, recs):
    return {"r1": R.book(B, recs, 1.0), "r15": R.book(B, recs, 1.5)}


def _judge(name, base, var):
    b1, v1 = base["r1"].align(var["r1"], fill_value=0.0)
    dt, dho = diff_t(v1, b1)
    s1, s15 = stats(v1), stats(var["r15"])
    ok = dt >= 2.0 and dho >= 0 and s1["t"] >= 2.0 and s15["t"] >= 2.0
    return {"name": name, "paired_t": dt, "holdout_diff": dho, "t": s1["t"], "t15": s15["t"], "ann": s1["ann"],
            "ho": s1["ho"], "base_t": stats(b1)["t"], "base_ann": stats(b1)["ann"], "PASS": bool(ok)}


def _sum(series):
    return {k: pd.concat([s[k] for s in series], axis=1).fillna(0.0).mean(axis=1) for k in ("r1", "r15")}


# ── R2 lower turnover ────────────────────────────────────────────────────────────────
def r2() -> list:
    out = []
    ibs = {}
    for sym in ("US500", "NAS100"):
        m = D.bars(sym)
        ibs[sym] = (R.Bars(sym, m), D.resample(m, "1D"))
    run = lambda **kw: _sum([_ser(B, BL.run_ibs(B, d1, BL.IBS_STOPS[s], **kw)) for s, (B, d1) in ibs.items()])
    base = run()
    out.append(_judge("L1_IBS_entry0.15", base, run(entry_ibs=0.15)))
    out.append(_judge("L2_IBS_exit_prev_high_only", base, run(exit_ibs=None)))
    m = D.bars("USDJPY")
    B = R.Bars("USDJPY", m)
    tr, sp = BL.usdjpy_trades(B, m)
    base = _ser(B, R.run_trades(B, tr, {"be_r": 1.0}, sp))
    for name, kw in (("L3_USDJPY_ST20x4_H1", dict(n=20, mult=4.0)), ("L4_USDJPY_ST10x3_H4", dict(rule="4h"))):
        tr, sp = BL.usdjpy_trades(B, m, **kw)
        out.append(_judge(name, base, _ser(B, R.run_trades(B, tr, {"be_r": 1.0}, sp))))
    m = D.bars("XAUUSD")
    B = R.Bars("XAUUSD", m)
    base = _ser(B, R.run_trades(B, BL.gold_trades(B), {}, None, BL.GOLD_STOP))
    d1 = D.resample(m, "1D")["close"]
    above = (d1 > d1.rolling(20).mean()).shift(1)       # known before the entry day
    ok = lambda day: bool(above.get(day, False))
    out.append(_judge("L5_GOLD_above_SMA20", base,
                      _ser(B, R.run_trades(B, BL.gold_trades(B, day_ok=ok), {}, None, BL.GOLD_STOP))))
    out.append(_judge("L6_GOLD_exit_1630", base,
                      _ser(B, R.run_trades(B, BL.gold_trades(B, exit_bm=990), {}, None, BL.GOLD_STOP))))
    return out


# ── R3 literature families ───────────────────────────────────────────────────────────
FX = {"EURUSD": 1, "GBPUSD": 1, "AUDUSD": 1, "NZDUSD": 1, "USDJPY": -1, "USDCAD": -1, "USDCHF": -1}


def _book(per: dict, held: int) -> dict:
    """Sum over held positions / number held (a mean over every symbol would dilute it)."""
    return {k: pd.DataFrame({s: v[k] for s, v in per.items()}).fillna(0.0).sum(axis=1) / held
            for k in ("r1", "r15", "rs2")}


def n1_fx_momentum(L: int) -> dict:
    d1 = {s: D.bars(s, "D1") for s in FX}
    foreign = pd.DataFrame({s: d["close"] ** FX[s] for s, d in d1.items()}).sort_index().ffill()
    month = foreign.index.to_period("M")
    rebal = foreign.index[np.r_[True, month[1:] != month[:-1]]]
    score = foreign / foreign.shift(L) - 1.0
    wts = pd.DataFrame(0.0, index=rebal, columns=foreign.columns)
    for d in rebal:
        sc = score.loc[d].dropna()
        if len(sc) < 4:
            continue
        wts.loc[d, sc.nlargest(2).index] = 1.0
        wts.loc[d, sc.nsmallest(2).index] = -1.0
    per = {}
    for s, d in d1.items():
        w = wts[s].reindex(d.index, method="ffill").fillna(0.0) * FX[s]      # back to pair terms
        per[s] = _pos_series(d, (w * vol_target(d["close"].pct_change()).reindex(d.index).fillna(0.0)).to_numpy(), s)
    return _book(per, 4)


def _calendar_book(syms, pos_fn) -> dict:
    per = {}
    for s in syms:
        d = D.bars(s, "D1")
        per[s] = _pos_series(d, pos_fn(d).astype(float), s)
    return _book(per, len(per))


def n2_tom(k: int):
    def pos(d):
        g = pd.Series(1, index=d.index).groupby(d.index.to_period("M"))
        from_start = g.cumcount() + 1
        from_end = g.transform("size") - from_start + 1
        # pos[i] is held from bar i+1's open: flagging the last k days and the first 2 covers the close of
        # the k-th last day to (about) the close of the 3rd trading day of the next month
        return ((from_end <= k) | (from_start <= 2)).to_numpy()
    return _calendar_book(US_IDX, pos)


def _nyse_holidays(start, end) -> set:
    from pandas.tseries.holiday import (AbstractHolidayCalendar, GoodFriday, Holiday, USLaborDay, USMartinLutherKingJr,
                                        USMemorialDay, USPresidentsDay, USThanksgivingDay, nearest_workday)

    class NYSE(AbstractHolidayCalendar):
        rules = [Holiday("NewYear", month=1, day=1, observance=nearest_workday), USMartinLutherKingJr, USPresidentsDay,
                 GoodFriday, USMemorialDay, Holiday("Juneteenth", month=6, day=19, start_date="2022-01-01",
                                                    observance=nearest_workday),
                 Holiday("July4", month=7, day=4, observance=nearest_workday), USLaborDay, USThanksgivingDay,
                 Holiday("Christmas", month=12, day=25, observance=nearest_workday)]
    return set(NYSE().holidays(start, end).normalize())


def n3_preholiday():
    def pos(d):
        hol = _nyse_holidays(d.index[0], d.index[-1] + pd.Timedelta(days=10))
        bdays = pd.bdate_range(d.index[0], d.index[-1] + pd.Timedelta(days=10))
        nxt = {b: bdays[i + 1] for i, b in enumerate(bdays[:-1])}
        # decided at the close before the holiday, held through the next session's close
        return np.array([nxt.get(day) in hol for day in d.index])
    return _calendar_book(US_IDX, pos)


def n4_halloween(syms=US_IDX + EU_IDX):
    return _calendar_book(syms, lambda d: d.index.month.isin([11, 12, 1, 2, 3, 4]))


def r3() -> list:
    configs = [(f"N1_FX_xs_mom_L{L}", lambda L=L: n1_fx_momentum(L)) for L in (21, 63, 126)]
    configs += [(f"N2_TOM_k{k}", lambda k=k: n2_tom(k)) for k in (1, 4)]
    configs += [("N3_preholiday", n3_preholiday), ("N4_halloween", n4_halloween)]
    books = {n: f() for n, f in configs}
    oos = lambda s: s[s.index < HOLDOUT_START]
    trial_sh = [float(oos(b["r1"]).mean() / oos(b["r1"]).std()) for b in books.values()]
    out = []
    for n, b in books.items():
        start = b["r1"].ne(0).idxmax()
        r1, r15 = b["r1"].loc[start:], b["r15"].loc[start:]
        s1, s15 = stats(r1), stats(r15)
        dsr = deflated_sharpe(oos(r1).to_numpy(), trial_sh)
        swap2 = float(oos(b["rs2"]).mean()) > 0
        row = {"name": n, "ann": s1["ann"], "sh": s1["sh"], "t": s1["t"], "t15": s15["t"], "yrs": s1["yrs"],
               "ho": s1["ho"], "dsr": round(dsr, 3), "swap2_ok": swap2,
               "PASS_1_3_5": bool(s1["t"] >= 2 and s15["t"] >= 2 and dsr > 0.95 and s1["ypct"] >= 0.6
                                  and s1["ho"] > 0 and swap2)}
        if n == "N4_halloween":
            f = stats(n4_halloween(FRESH_EU)["r1"])
            row["fresh_eu_ann"], row["fresh_eu_t"] = f["ann"], f["t"]
        out.append(row)
    return out


# ── R4 account size ─────────────────────────────────────────────────────────────────
SLEEVES = {"GOLD": ("XAUUSD", BL.GOLD_STOP), "USDJPY": ("USDJPY", 0.0048), "IBS_US500": ("US500", 0.015),
           "IBS_NAS100": ("NAS100", 0.025)}


def r4() -> list:
    sl = os.path.join(OUT, "SLEEVE")
    r = pd.DataFrame({k: pd.read_parquet(os.path.join(sl, f"{k}_M5.parquet"))["r1"] for k in SLEEVES}).fillna(0.0)
    r = r[r.index >= "2016-10-01"]
    out = []
    for E in (449, 1000, 2000, 5000, 10000):
        for sizing in ("min_lot", "risk_1pct"):
            notional = {}
            for k, (s, stop) in SLEEVES.items():
                sp = D.spec(s)
                if not AC.feasible(sp, sp["bid"], stop, E, 3.5):
                    continue
                unit = sp["money_per_price_lot"] * sp["bid"]                 # account $ per 1.0 lot per 100% move
                lots = sp["volume_min"]
                if sizing == "risk_1pct":
                    step = float(sp.get("volume_step") or sp["volume_min"])
                    lots = max(sp["volume_min"], math.floor(E * 0.01 / (unit * stop) / step) * step)
                notional[k] = lots * unit
            pct = r[list(notional)].mul(pd.Series(notional)).sum(axis=1) / E * 100
            mon = pct.groupby(pct.index.to_period("M")).sum()
            yr = pct.groupby(pct.index.year).sum()
            cum = pct.cumsum()
            out.append({"equity": E, "sizing": sizing, "sleeves": list(notional), "pct_yr": round(pct.mean() * 252, 1),
                        "worst_day": round(pct.min(), 1), "worst_month": round(mon.min(), 1),
                        "worst_year": round(yr.min(), 1), "max_dd": round(float((cum - cum.cummax()).min()), 1),
                        "leverage_x": round(sum(notional.values()) / E, 1)})
    return out


def main(argv) -> int:
    os.makedirs(OUT, exist_ok=True)
    for study in argv or ["R2", "R3", "R4"]:
        res = {"R2": r2, "R3": r3, "R4": r4}[study]()
        json.dump(res, open(os.path.join(OUT, f"round2_{study}.json"), "w", encoding="utf-8"), indent=1, default=str)
        print(f"== {study}")
        print(pd.DataFrame(res).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
