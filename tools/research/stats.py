"""Statistics for research verdicts: OOS/holdout split, paired differences, deflated Sharpe."""
from __future__ import annotations

import math
from typing import Dict, Sequence

import numpy as np
import pandas as pd

from jarvis.learning.deflated_sharpe import deflated_sharpe_ratio, sharpe_stats

HOLDOUT_START = pd.Timestamp("2025-12-01")  # no longer blind (viewed repeatedly 2026-12-01/02): necessary, not sufficient


def tstat(x: pd.Series) -> float:
    sd = float(x.std())
    return float(x.mean()) / (sd / math.sqrt(len(x))) if sd > 0 and len(x) > 1 else 0.0


def stats(r: pd.Series, holdout_start: pd.Timestamp = HOLDOUT_START) -> Dict:
    """OOS (before holdout_start) and holdout numbers for a daily return series."""
    tr, ho = r[r.index < holdout_start], r[r.index >= holdout_start]
    if len(tr) < 250 or tr.std() <= 0:
        return {"ok": False, "ann": 0.0, "sh": 0.0, "t": 0.0, "yrs": "0/0", "ypct": 0.0, "ho": 0.0, "mdd": 0.0}
    yrs = tr.groupby(tr.index.year).sum()
    eq = (1.0 + tr).cumprod()
    return {
        "ok": True, "ann": round(float(tr.mean() * 252 * 100), 2),
        "sh": round(float(tr.mean() / tr.std() * math.sqrt(252)), 2), "t": round(tstat(tr), 2),
        "yrs": f"{int((yrs > 0).sum())}/{len(yrs)}", "ypct": float((yrs > 0).mean()),
        "ho": round(float(ho.sum() * 100), 2) if len(ho) else 0.0,
        "mdd": round(float((eq / eq.cummax() - 1.0).min() * 100), 2),
    }


def diff_t(a: pd.Series, b: pd.Series, holdout_start: pd.Timestamp = HOLDOUT_START) -> tuple:
    """Paired daily difference a - b: (OOS t, holdout sum %)."""
    d = (a - b).fillna(0.0)
    tr, ho = d[d.index < holdout_start], d[d.index >= holdout_start]
    return round(tstat(tr), 2), round(float(ho.sum() * 100), 2)


def deflated_sharpe(r: pd.Series, trial_sharpes: Sequence[float]) -> float:
    """Probability the daily Sharpe of `r` beats the best of `len(trial_sharpes)` unskilled trials
    (Bailey & Lopez de Prado). trial_sharpes: per-period Sharpe of every config tried for this family."""
    s = sharpe_stats(np.asarray(r, dtype=float))
    trials = np.asarray(list(trial_sharpes), dtype=float)
    return float(deflated_sharpe_ratio(sr=s["sr"], n=int(s["n"]), skew=s["skew"], kurt=s["kurt"],
                                       n_trials=max(len(trials), 1),
                                       var_of_trial_sharpes=float(np.var(trials, ddof=1)) if len(trials) > 1 else 0.0))
