"""Apply the pre-registered gate (reports/STYLE_REDESIGN_PREREG_2026-12-02.md) to every Phase A config.

Reads <OUT>/<family>/<config>.parquet (daily r1, r15, rs2) and writes <OUT>/verdict.json. Gate lines:
 1 walk-forward: each calendar year trades the family's config with the best trailing 3-year Sharpe (stand
   aside if none > 0); stream OOS t >= 2 at 1x and 1.5x
 2 the config: OOS t >= 2 at 1x and 1.5x; deflated Sharpe > 0.95 against every config of its style
 3 >= 60% positive OOS years; holdout > 0
 4 fresh-set check: run separately (tools.research.fresh) for configs passing 1-3
 5 multi-day holds: OOS mean > 0 with swap x2
"""
from __future__ import annotations

import glob
import json
import math
import os
import sys

import numpy as np
import pandas as pd

from tools.research.stats import HOLDOUT_START, deflated_sharpe, stats, tstat
from tools.research.studies import OUT

STYLE = {"S1": "SCALP", "S2": "SCALP", "S3": "SCALP", "S4": "SCALP", "S5": "SCALP",
         "D1": "DAY_TRADING", "D2": "DAY_TRADING", "W2": "SWING",
         "H1": "H4_SWING", "H2": "H4_SWING", "X1": "D1_SWING", "X2": "D1_SWING"}
MULTI_DAY = {"W2", "H1", "H2", "X1", "X2"}  # D1 overnight is handled per config


def load() -> dict:
    out = {}
    for fam in STYLE:
        for p in sorted(glob.glob(os.path.join(OUT, fam, "*.parquet"))):
            df = pd.read_parquet(p)
            df = df.loc[df.index[(df["r1"] != 0).to_numpy().nonzero()[0][0]]:] if (df["r1"] != 0).any() else df
            out[(fam, os.path.basename(p)[:-8])] = df
    return out


def walk_forward(cfgs: dict, col: str) -> pd.Series:
    """Per calendar year, the config with the best trailing-3-year Sharpe (on r1), else flat."""
    idx = sorted(set().union(*[set(v.index) for v in cfgs.values()]))
    wide = pd.DataFrame({k: v["r1"] for k, v in cfgs.items()}, index=idx).fillna(0.0)
    pick_col = pd.DataFrame({k: v[col] for k, v in cfgs.items()}, index=idx).fillna(0.0)
    out = []
    for y in sorted(set(wide.index.year)):
        tr = wide[(wide.index.year >= y - 3) & (wide.index.year < y)]
        cur = pick_col[pick_col.index.year == y]
        if tr.index.year.nunique() < 3 or cur.empty:
            continue
        sh = tr.mean() / tr.std().replace(0, np.nan)
        best = sh.idxmax() if sh.max() > 0 else None
        out.append(cur[best] if best is not None else cur.iloc[:, 0] * 0.0)
    return pd.concat(out) if out else pd.Series(dtype=float)


def oos(s: pd.Series) -> pd.Series:
    return s[s.index < HOLDOUT_START]


def main() -> int:
    data = load()
    rows = []
    trials = {}
    for (fam, cfg), df in data.items():
        trials.setdefault(STYLE[fam], []).append(float(oos(df["r1"]).mean() / (oos(df["r1"]).std() or np.nan)))
    wf = {}
    for fam in STYLE:
        cfgs = {c: d for (f, c), d in data.items() if f == fam}
        if cfgs:
            wf[fam] = {"t1": round(tstat(oos(walk_forward(cfgs, "r1"))), 2),
                       "t15": round(tstat(oos(walk_forward(cfgs, "r15"))), 2)}
    for (fam, cfg), df in data.items():
        s1, s15 = stats(df["r1"]), stats(df["r15"])
        multi = fam in MULTI_DAY or (fam == "D1" and "overnight" in cfg)
        swap2_ok = (not multi) or float(oos(df["rs2"]).mean()) > 0
        dsr = deflated_sharpe(oos(df["r1"]).to_numpy(), [t for t in trials[STYLE[fam]] if np.isfinite(t)])
        g = {
            "1_walkforward": wf[fam]["t1"] >= 2 and wf[fam]["t15"] >= 2,
            "2_config_t": s1["t"] >= 2 and s15["t"] >= 2,
            "2_dsr": bool(np.isfinite(dsr) and dsr > 0.95),
            "3_years": s1["ypct"] >= 0.6,
            "3_holdout": s1["ho"] > 0,
            "5_swap2": bool(swap2_ok),
        }
        rows.append({"style": STYLE[fam], "family": fam, "config": cfg, "start": str(df.index[0].date()),
                     "ann": s1["ann"], "sh": s1["sh"], "t": s1["t"], "t15": s15["t"], "yrs": s1["yrs"],
                     "ho": s1["ho"], "mdd": s1["mdd"], "dsr": round(float(dsr), 3) if np.isfinite(dsr) else None,
                     "wf_t": wf[fam]["t1"], "wf_t15": wf[fam]["t15"], "multi_day": multi, "gate": g,
                     "PASS_1_3_5": all(g.values())})
    rows.sort(key=lambda r: (r["style"], r["family"], -r["t"]))
    json.dump({"rows": rows, "walk_forward": wf, "trials_per_style": {k: len(v) for k, v in trials.items()}},
              open(os.path.join(OUT, "verdict.json"), "w", encoding="utf-8"), indent=1)
    for r in rows:
        print(f"{r['style']:11s} {r['family']:3s} {r['config']:28s} t={r['t']:+5.2f} t15={r['t15']:+5.2f} "
              f"ann={r['ann']:+6.2f} yrs={r['yrs']:6s} ho={r['ho']:+6.2f} dsr={r['dsr']} wf={r['wf_t']:+.2f} "
              f"{'PASS' if r['PASS_1_3_5'] else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
