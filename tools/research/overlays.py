"""Paired overlays on the live sleeves (prereg X3, A1, A2 and the M1 execution refinement) -> <OUT>/overlays.json

Every variant is compared with the same sleeve unmodified, day by day. Pass (prereg): paired OOS t >= 2,
holdout difference >= 0, variant OOS t >= 2 at 1x and 1.5x.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from jarvis.learning.walk_forward import PurgedKFold
from tools.research import data as D, replay as R
from tools.research.stats import HOLDOUT_START, diff_t, stats
from tools.research.studies import OUT, SLEEVES, sleeve_trades

SYM = {"GOLD": "XAUUSD", "USDJPY": "USDJPY", "IBS_US500": "US500", "IBS_NAS100": "NAS100"}


def judge(name: str, base: dict, var: dict) -> dict:
    """base/var: {'r1': series, 'r15': series} on the same calendar."""
    b1, v1 = base["r1"].align(var["r1"], fill_value=0.0)
    dt, dho = diff_t(v1, b1)
    s1, s15 = stats(v1), stats(var["r15"])
    ok = dt >= 2.0 and dho >= 0 and s1["t"] >= 2.0 and s15["t"] >= 2.0
    return {"name": name, "paired_t": dt, "holdout_diff": dho, "t": s1["t"], "t15": s15["t"], "ann": s1["ann"],
            "ho": s1["ho"], "base_t": stats(b1)["t"], "base_ann": stats(b1)["ann"], "PASS": bool(ok)}


def entry_features(sym: str, B: R.Bars, recs) -> pd.DataFrame:
    """Features known at each trade's entry (prereg A1/A2), from the symbol's own real bars."""
    m5 = D.bars(sym, "M5")
    d1 = D.resample(m5, "1D")
    r = d1["close"].pct_change()
    rv = r.rolling(20).std()
    f = pd.DataFrame({
        "rv_pct": rv.rolling(252, min_periods=120).rank(pct=True),
        "rv_p80": rv.rolling(252, min_periods=120).quantile(0.8),
        "rv": rv,
        "trend": np.sign(d1["close"] - d1["close"].rolling(50).mean()),
        "er": (d1["close"] - d1["close"].shift(60)).abs() / d1["close"].diff().abs().rolling(60).sum(),
    })
    f["er_med"] = f["er"].rolling(252, min_periods=120).median()
    f = f.shift(1)  # only what was known before the entry day
    med20 = m5["spread"].groupby(m5.index.normalize()).median().rolling(20, min_periods=10).median().shift(1)
    rows = []
    for k, rec in enumerate(recs):
        day = B.day[rec.e]
        fr = f.loc[day] if day in f.index else pd.Series(dtype=float)
        rows.append({"day": day, "rv_pct": fr.get("rv_pct", np.nan), "trend": fr.get("trend", np.nan),
                     "a2a": fr.get("rv", np.nan) < fr.get("rv_p80", np.nan),
                     "a2b": fr.get("er", np.nan) > fr.get("er_med", np.nan),
                     "spread_ratio": B.sp_pts[rec.e] / med20.get(day, np.nan) if day in med20.index else np.nan,
                     "weekday": day.weekday()})
    return pd.DataFrame(rows)


def meta_label(B: R.Bars, recs, feats: pd.DataFrame) -> list:
    """Prereg A1: purged 5-fold out-of-fold probabilities on OOS trades; holdout scored by a model fit on all OOS."""
    net = R.trade_returns(B, recs)["net"].to_numpy()
    X = feats[["rv_pct", "spread_ratio", "trend"]].copy()
    X = pd.concat([X, pd.get_dummies(feats["weekday"], prefix="wd").astype(float)], axis=1)
    X["prev20"] = pd.Series(net).rolling(20, min_periods=5).mean().shift(1).to_numpy()
    X = X.fillna(X.median(numeric_only=True)).to_numpy(float)
    y = (net > 0).astype(int)
    is_oos = np.array([B.idx[r.x] < HOLDOUT_START for r in recs])
    p = np.full(len(recs), 1.0)
    io = np.nonzero(is_oos)[0]
    for tr, te in PurgedKFold(n_splits=5, embargo_frac=0.05).split(len(io)):
        mdl = LogisticRegression(C=1.0, max_iter=1000).fit(X[io[tr]], y[io[tr]])
        p[io[te]] = mdl.predict_proba(X[io[te]])[:, 1]
    ih = np.nonzero(~is_oos)[0]
    if len(ih):
        mdl = LogisticRegression(C=1.0, max_iter=1000).fit(X[io], y[io])
        p[ih] = mdl.predict_proba(X[ih])[:, 1]
    return [r for r, pi in zip(recs, p) if pi >= 0.5]


def series(B, recs) -> dict:
    return {"r1": R.book(B, recs, 1.0), "r15": R.book(B, recs, 1.5)}


def main() -> int:
    res = []
    for name in SLEEVES:
        B, recs = sleeve_trades(name, "M5")
        base = series(B, recs)
        # X3 vol-managed scaling
        for W in (21, 63):
            r = base["r1"]
            target = r[r.index < pd.Timestamp("2016-01-01")].std()
            w = (target ** 2 / r.rolling(W, min_periods=W // 2).std().shift(1) ** 2).clip(upper=2.0).fillna(1.0)
            res.append(judge(f"X3_{name}_W{W}", base, {"r1": r * w, "r15": base["r15"] * w}))
        feats = entry_features(SYM[name], B, recs)
        res.append(judge(f"A1_{name}_metalabel", base, series(B, meta_label(B, recs, feats))))
        for col in ("a2a", "a2b"):
            keep = [r for r, k in zip(recs, feats[col].to_numpy()) if bool(k)]
            res.append(judge(f"A2_{name}_{col}", base, series(B, keep)))
        # M1 execution refinement: same rule filled and stopped on M1, compared over the M1 period
        B1, recs1 = sleeve_trades(name, "M1")
        m1 = series(B1, recs1)
        start = m1["r1"].index[0]
        res.append(judge(f"M1EXEC_{name}", {k: v[v.index >= start] for k, v in base.items()},
                         {k: v[v.index >= start] for k, v in m1.items()}))
        for r in res[-6:]:
            print(r, flush=True)
    json.dump(res, open(os.path.join(OUT, "overlays.json"), "w", encoding="utf-8"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
