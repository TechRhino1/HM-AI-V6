"""Research round 7 (reports/ROUND7_PREREG_2026-12-09.md): A) pension month-end rebalancing on US500,
B) contrarian COT Index extremes on FX#/gold/silver. One fixed config each; nothing is selected.

    python -m tools.research.round7 --freeze   -> research_out/prereg/FREEZE_2026-12-09.json (before the first run)
    python -m tools.research.round7            -> <OUT>/round7.json + a printed verdict
Set HM_MARKET_DATA=D:\\HM_V5.0\\market_traded for both.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from typing import Dict, List

import numpy as np
import pandas as pd

from tools.research import data as D, replay as R
from tools.research.round6 import _sha
from tools.research.stats import HOLDOUT_START, deflated_sharpe, tstat

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.environ.get("HM_RESEARCH_OUT7", r"D:\HM_V5.0\research_out\round7")
FREEZE = os.path.join(REPO, "research_out", "prereg", "FREEZE_2026-12-09.json")
DATA_ROOT = r"D:\HM_V5.0\market_traded"
EXT = os.path.join(DATA_ROOT, "external", "round7")
COT_YEARS = range(2008, 2027)
START = pd.Timestamp("2012-01-01")
RECENCY = {"A": pd.Timestamp("2025-03-01"), "B": pd.Timestamp("2021-01-01")}
DURATION, W0 = 8.5, 0.60
COT_LOOKBACK, HI, LO = 156, 80.0, 20.0
# CFTC contract market code -> (symbol, side multiplier: -1 where the futures asset is the quote currency)
COT_MAP = {"099741": ("EURUSD", 1), "096742": ("GBPUSD", 1), "097741": ("USDJPY", -1), "232741": ("AUDUSD", 1),
           "112741": ("NZDUSD", 1), "088691": ("XAUUSD", 1), "084691": ("XAGUSD", 1)}
CODE = ["tools/research/round7.py", "tools/research/replay.py", "tools/research/data.py",
        "tools/research/stats.py", "reports/ROUND7_PREREG_2026-12-09.md"]


# ---------- Rule A: pension rebalancing ----------
def dgs10() -> pd.Series:
    y = pd.read_csv(os.path.join(EXT, "DGS10.csv"), index_col=0, parse_dates=True, na_values=".")["DGS10"]
    return y.dropna() / 100.0


def pension_trades(B: R.Bars, y: pd.Series) -> List[tuple]:
    """(e, x, side, nan): enter at the open of the month's 5th-to-last bar, exit at the next month's first bar."""
    days = B.idx.normalize()
    yd = y.reindex(y.index.union(days)).ffill().reindex(days).to_numpy()  # latest FRED date <= broker date
    c = B.c
    month = days.to_period("M")
    starts = np.flatnonzero(np.r_[True, month[1:] != month[:-1]])   # first bar of each month
    out = []
    for m in range(1, len(starts) - 1):
        a, b = starts[m], starts[m + 1]          # this month's bars are a .. b-1
        if b - a < 7 or np.isnan(yd[a - 1]):
            continue
        sig = b - 6                              # 6th-to-last bar: its close is the signal
        w = W0                                   # reset at the close of the prior month's last bar (a-1)
        for t in range(a, sig + 1):
            r_eq = c[t] / c[t - 1] - 1.0
            r_bd = yd[t - 1] / 252.0 - DURATION * (yd[t] - yd[t - 1])
            w = w * (1 + r_eq) / (w * (1 + r_eq) + (1 - w) * (1 + r_bd))
        if w != W0:
            out.append((b - 5, b, -1 if w > W0 else 1, np.nan))
    return out


# ---------- Rule B: COT extremes ----------
def cot() -> pd.DataFrame:
    cols = {"As of Date in Form YYYY-MM-DD": "date", "CFTC Contract Market Code": "code",
            "Noncommercial Positions-Long (All)": "lng", "Noncommercial Positions-Short (All)": "sht"}
    frames = [pd.read_csv(os.path.join(EXT, f"deacot{y}.zip"), usecols=list(cols), dtype=str, encoding="latin-1")
              for y in COT_YEARS]
    df = pd.concat(frames).rename(columns=cols)
    df["code"] = df["code"].str.strip()
    df = df[df["code"].isin(COT_MAP)].copy()
    df["date"] = pd.to_datetime(df["date"].str.strip())
    df["net"] = df["lng"].astype(float) - df["sht"].astype(float)
    return df.drop_duplicates(["code", "date"]).sort_values(["code", "date"])


def cot_positions(c: pd.DataFrame) -> pd.Series:
    """Per report date: -1 (index >= 80), +1 (<= 20), 0 otherwise, on the futures asset; NaN without a full window."""
    n = c.set_index("date")["net"]
    lo, hi = n.rolling(COT_LOOKBACK).min(), n.rolling(COT_LOOKBACK).max()
    idx = 100.0 * (n - lo) / (hi - lo).replace(0.0, np.nan)
    return pd.Series(np.where(idx >= HI, -1.0, np.where(idx <= LO, 1.0, 0.0)), index=n.index).where(idx.notna())


def cot_trades(B: R.Bars, pos: pd.Series, mult: int) -> List[tuple]:
    days = B.idx.normalize()
    dates = list(pos.index)
    out = []
    for i in range(len(dates) - 1):
        p = pos.iloc[i]
        if np.isnan(p) or p == 0:
            continue
        e = int(np.searchsorted(days, dates[i] + pd.Timedelta(days=6)))
        x = int(np.searchsorted(days, dates[i + 1] + pd.Timedelta(days=6)))
        if x < len(days) and x > e:
            out.append((e, x, int(p) * mult, np.nan))
    return out


# ---------- shared verdict ----------
def d1(sym: str) -> pd.DataFrame:
    """Broker-clock D1 bars without the weekend-dated stubs of the pre-2016 back-fill (prereg, data section)."""
    b = D.bars(sym, "D1")
    return b[b.index.weekday < 5]


def _trade_frame(B: R.Bars, recs) -> pd.DataFrame:
    t = R.trade_returns(B, recs)
    t["gross"] = (t["exit_px"] / t["entry_px"] - 1.0) * t["side"]
    t["cost"] = t["gross"] - t["net"]
    t["sym"] = B.sym
    return t


def _test(r: pd.Series) -> pd.Series:
    return r[(r.index >= START) & (r.index < HOLDOUT_START)]


def verdict(r1: pd.Series, r15: pd.Series, tdf: pd.DataFrame, recency: pd.Timestamp, trial_sh) -> Dict:
    o1, o15 = _test(r1), _test(r15)
    ent = pd.DatetimeIndex(tdf["entry"]).normalize()
    tt = tdf[(ent >= START) & (ent < HOLDOUT_START)]
    yrs = o1.groupby(o1.index.year).sum()
    res = {
        "trades_test": len(tt), "t_1x": round(tstat(o1), 2), "t_15x": round(tstat(o15), 2),
        "ann_pct": round(float(o1.mean() * 252 * 100), 2),
        "sharpe": round(float(o1.mean() / o1.std() * np.sqrt(252)), 2) if o1.std() > 0 else 0.0,
        "gross_bp_per_trade": round(float(tt["gross"].mean() * 1e4), 2),
        "cost_bp_per_trade": round(float(tt["cost"].mean() * 1e4), 2),
        "net_bp_per_trade": round(float(tt["net"].mean() * 1e4), 2),
        "years": {int(k): round(float(v * 100), 2) for k, v in yrs.items()},
        "years_pos": f"{int((yrs > 0).sum())}/{len(yrs)}",
        "recency_pct": round(float(r1[(r1.index >= recency) & (r1.index < HOLDOUT_START)].sum() * 100), 2),
        "holdout_pct": round(float(r1[r1.index >= HOLDOUT_START].sum() * 100), 2),
        "dsr": round(deflated_sharpe(o1, trial_sh), 3),
        "worst_trade_pct": round(float(tdf["net"].min() * 100), 2),
    }
    gate = {
        "1_t_1x_and_15x": res["t_1x"] >= 2.0 and res["t_15x"] >= 2.0,
        "2_gross_3x_cost": res["gross_bp_per_trade"] >= 3.0 * res["cost_bp_per_trade"],
        "3_years_60pct": float((yrs > 0).mean()) >= 0.6,
        "4_recency_pos": res["recency_pct"] > 0,
        "5_holdout_pos": res["holdout_pct"] > 0,
        "6_dsr": res["dsr"] > 0.95,
        "7_trades_30": res["trades_test"] >= 30,
    }
    res["gate"], res["verdict"] = gate, "PASS" if all(gate.values()) else "FAIL"
    return res


def run() -> Dict:
    B = R.Bars("US500", d1("US500"))
    recs = R.run_trades(B, pension_trades(B, dgs10()))
    a1, a15, at = R.book(B, recs, 1.0), R.book(B, recs, 1.5), _trade_frame(B, recs)
    c = cot()
    legs1, legs15, tlist, per_sym = {}, {}, [], {}
    for code, (sym, mult) in COT_MAP.items():
        Bs = R.Bars(sym, d1(sym))
        rs = R.run_trades(Bs, cot_trades(Bs, cot_positions(c[c["code"] == code]), mult))
        legs1[sym], legs15[sym] = R.book(Bs, rs, 1.0), R.book(Bs, rs, 1.5)
        tlist.append(_trade_frame(Bs, rs))
        s = _test(legs1[sym])
        per_sym[sym] = {"trades": len(rs), "t": round(tstat(s), 2), "sum_pct": round(float(s.sum() * 100), 2)}
    pool = lambda legs: pd.DataFrame(legs).fillna(0.0).mean(axis=1)
    b1, b15, bt = pool(legs1), pool(legs15), pd.concat(tlist, ignore_index=True)
    trials = [float(_test(r).mean() / _test(r).std()) for r in (a1, b1)]
    resA = verdict(a1, a15, at, RECENCY["A"], trials)
    resB = verdict(b1, b15, bt, RECENCY["B"], trials)
    resB["per_symbol"] = per_sym
    return {"A_pension_us500": resA, "B_cot_extremes": resB,
            "_series": {"A": (a1, a15), "B": (b1, b15)}, "_trades": {"A": at, "B": bt}}


def _hashes() -> Dict[str, Dict[str, str]]:
    ext = {f: _sha(os.path.join(EXT, f)) for f in sorted(os.listdir(EXT))}
    bars = {s: _sha(D.path_of(s, "M5")) for s in ["US500"] + [v[0] for v in COT_MAP.values()]}
    return {"code": {p: _sha(os.path.join(REPO, p)) for p in CODE}, "external": ext, "bars": bars}


def freeze() -> int:
    if os.path.exists(FREEZE):
        print(f"already frozen: {FREEZE}")
        return 1
    doc = {"frozen_utc": datetime.now(timezone.utc).isoformat(), "prereg": "reports/ROUND7_PREREG_2026-12-09.md",
           "data_root": D.DATA_ROOT, "sha256": _hashes(),
           "acceptance": "the gate in the prereg, per rule; 2 configs; nothing selected"}
    os.makedirs(os.path.dirname(FREEZE), exist_ok=True)
    json.dump(doc, open(FREEZE, "w", encoding="utf-8"), indent=1)
    print(f"frozen: {FREEZE}")
    return 0


def main(argv) -> int:
    if os.path.normcase(D.DATA_ROOT) != os.path.normcase(DATA_ROOT):
        print(f"set HM_MARKET_DATA={DATA_ROOT} (the prereg's data root); got {D.DATA_ROOT}")
        return 2
    if "--freeze" in argv:
        return freeze()
    if not os.path.exists(FREEZE) or json.load(open(FREEZE, encoding="utf-8"))["sha256"] != _hashes():
        print("refusing to run: no freeze, or the code/prereg/data changed since the freeze")
        return 2
    out = run()
    os.makedirs(OUT, exist_ok=True)
    for k, (r1, r15) in out.pop("_series").items():
        pd.DataFrame({"r1": r1, "r15": r15}).to_parquet(os.path.join(OUT, f"rule{k}_daily.parquet"))
    for k, t in out.pop("_trades").items():
        t.to_csv(os.path.join(OUT, f"rule{k}_trades.csv"), index=False)
    json.dump({"run_utc": datetime.now(timezone.utc).isoformat(), "freeze": FREEZE, **out},
              open(os.path.join(OUT, "round7.json"), "w", encoding="utf-8"), indent=1, default=str)
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
