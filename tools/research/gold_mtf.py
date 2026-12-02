"""Gold Asia dynamic multi-timeframe prediction (prereg addendum 4) -> <OUT>/gold_mtf.json

Features known at the 01:00 broker entry from D1/H4/H1/EURUSD bars that closed before it; each calendar
year's trades are predicted by a model fit on every earlier trade (expanding, refit yearly). Judged as a
paired overlay against the unfiltered gold Asia sleeve.

    python -m tools.research.gold_mtf
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.preprocessing import StandardScaler

from tools.research import baselines as BL, data as D, replay as R
from tools.research.stats import HOLDOUT_START, deflated_sharpe, diff_t, stats
from tools.research.studies import OUT


def _at_close(df_or_s, bar: pd.Timedelta):
    """Re-index bars by their CLOSE time, so an as-of lookup at the entry never sees a bar still open."""
    out = df_or_s.copy()
    out.index = out.index + bar
    return out


def _asof(s: pd.Series, t: pd.Timestamp) -> float:
    v = s.loc[:t]
    return float(v.iloc[-1]) if len(v) else np.nan


def features(m5: pd.DataFrame, entries: pd.DatetimeIndex) -> pd.DataFrame:
    d1 = _at_close(D.resample(m5, "1D"), pd.Timedelta(days=1))
    h4 = _at_close(D.resample(m5, "4h")["close"], pd.Timedelta(hours=4))
    h1 = _at_close(D.resample(m5, "1h")["close"], pd.Timedelta(hours=1))
    eu = _at_close(D.resample(D.bars("EURUSD"), "1h")["close"], pd.Timedelta(hours=1))
    bm = m5.index.hour * 60 + m5.index.minute
    us = m5[(bm >= 990) & (bm < 1380)]
    g = us.groupby(us.index.normalize())
    us_ret = g["close"].last() / g["open"].first() - 1
    us_ret.index = us_ret.index + pd.Timedelta(hours=23)               # known once the US cash session closes
    rv = h1.pct_change().rolling(120).std()
    series = {
        "d1_trend": d1["close"] / d1["close"].rolling(50).mean() - 1,
        "h4_mom": h4.pct_change(6),
        "h1_mom": h1.pct_change(4),
        "us_ret": us_ret,
        "vol_regime": rv / rv.rolling(24 * 260, min_periods=24 * 60).median(),
        "eurusd_24h": eu.pct_change(24),
        "prev_ibs": (d1["close"] - d1["low"]) / (d1["high"] - d1["low"]).replace(0, np.nan),
    }
    f = pd.DataFrame({k: [_asof(s, t) for t in entries] for k, s in series.items()}, index=entries)
    wd = pd.get_dummies(pd.Series(entries.weekday, index=entries), prefix="wd")
    return pd.concat([f, wd.reindex(columns=[f"wd_{i}" for i in range(5)], fill_value=0).astype(float)], axis=1)


def main() -> int:
    m5 = D.bars("XAUUSD")
    m5 = m5[m5.index >= "2014-06-01"]                                     # real M5 from here (data validation)
    B = R.Bars("XAUUSD", m5)
    recs = R.run_trades(B, BL.gold_trades(B), {}, None, BL.GOLD_STOP)
    tr = R.trade_returns(B, recs)
    entries, exits = pd.DatetimeIndex(tr["entry"]), pd.DatetimeIndex(tr["exit"])
    X = features(m5, entries)
    y = tr["net"].to_numpy() * 100
    keep = {"V1_logistic": np.ones(len(tr), bool), "V2_ridge": np.ones(len(tr), bool)}
    for Y in sorted(set(entries.year)):
        if Y < 2016:
            continue
        fit = (exits < pd.Timestamp(f"{Y}-01-01")) & X.notna().all(axis=1).to_numpy()
        test = entries.year == Y
        sc = StandardScaler().fit(X[fit])
        Xt = sc.transform(X[test].fillna(X[fit].median()))
        Xf = sc.transform(X[fit])
        keep["V1_logistic"][test] = LogisticRegression(C=1.0, max_iter=2000).fit(Xf, (y[fit] > 0).astype(int)).predict_proba(Xt)[:, 1] >= 0.5
        keep["V2_ridge"][test] = Ridge(alpha=1.0).fit(Xf, y[fit]).predict(Xt) > 0
    keep["V3_d1_and_h4_up"] = ((X["d1_trend"] > 0) & (X["h4_mom"] > 0)).to_numpy()

    oos_from = pd.Timestamp("2016-01-01")
    clip = lambda s: s[s.index >= oos_from]
    base = {k: clip(R.book(B, recs, m)) for k, m in (("r1", 1.0), ("r15", 1.5))}
    books = {}
    for name, k in keep.items():
        sel = [r for r, kk in zip(recs, k) if kk]
        books[name] = {kk: clip(R.book(B, sel, m)) for kk, m in (("r1", 1.0), ("r15", 1.5))}
    pre = lambda s: s[s.index < HOLDOUT_START]
    trial_sh = [float(pre(b["r1"]).mean() / pre(b["r1"]).std()) for b in books.values()]
    out = []
    for name, b in books.items():
        dt, dho = diff_t(b["r1"], base["r1"])
        s1, s15 = stats(b["r1"]), stats(b["r15"])
        dsr = deflated_sharpe(pre(b["r1"]).to_numpy(), trial_sh)
        out.append({"name": name, "taken_%": round(100 * float(np.mean(keep[name][entries >= oos_from])), 1),
                    "paired_t": dt, "holdout_diff": dho, "t": s1["t"], "t15": s15["t"], "ann": s1["ann"],
                    "ho": s1["ho"], "dsr": round(dsr, 3), "base_t": stats(base["r1"])["t"],
                    "base_ann": stats(base["r1"])["ann"], "base_ho": stats(base["r1"])["ho"],
                    "PASS": bool(dt >= 2 and dho >= 0 and s1["t"] >= 2 and s15["t"] >= 2 and dsr > 0.95)})
    json.dump(out, open(os.path.join(OUT, "gold_mtf.json"), "w", encoding="utf-8"), indent=1)
    print(pd.DataFrame(out).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
