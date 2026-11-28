"""Entry veto study (production audit 2026-11-29, PR 3 item 5): can a remove-only model predict
which of the engine's own entries reach +0.5R before their stop? 47% of holdout trades never do.

Pre-registered, chosen on TRAIN only:
  population  every trade the engine took (DAY_TRADING, SWING, H4_SWING), train window
  label       MFE >= 0.5R before the trade ended (stop, target or time)
  features    known at entry: engine score, master score, planned RR, side, hour, weekday,
              style, asset class, regime, H1 ATR ratio (14 vs 100), D1 trend agreement,
              stop distance in H1 ATR
  model       gradient boosting (depth 2), uniqueness sample weights, purged 5-fold CV
  reject      purged-CV AUC <= 0.55, or the veto lowers holdout net R
  second trial  label = trade closes positive (--label win)
  veto rule   drop the bottom 30% of predicted probability; the cut-off is the 30th percentile of
              the TRAIN out-of-fold predictions, then frozen and applied to the holdout

Usage: python tools/entry_veto_study.py --train DIR --holdout DIR [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.loss_audit_eval import _atr, _d1_trend, _side, _stop, _t, load_run  # noqa: E402

STYLES = ("DAY_TRADING", "SWING", "H4_SWING")
VETO_SHARE = 0.30
AUC_FLOOR = 0.55
MASTER = {"WEAK": 0, "MODERATE": 1, "STRONG": 2, "ELITE": 3}


def _mfe_r(tr) -> float:
    rd = float(tr.get("risk_dist") or 0.0)
    return abs(float(tr.get("mfe") or 0.0)) / rd if rd > 0 else 0.0


def rows(run: Dict[Tuple[str, str], Dict[str, Any]]) -> List[Dict[str, Any]]:
    from jarvis.data.symbol_registry import resolve
    out = []
    for (sym, st), cell in run.items():
        if st not in STYLES:
            continue
        ac = str(getattr(resolve(sym), "asset_class", "") or "").upper()
        for tr in cell.get("trades") or []:
            out.append({"sym": sym, "style": st, "asset": ac, "tr": tr, "t": _t(tr)})
    out.sort(key=lambda r: r["t"])
    return out


def features(rs: List[Dict[str, Any]], regimes: List[str]) -> np.ndarray:
    X = []
    for r in rs:
        tr, t, sym = r["tr"], r["t"], r["sym"]
        a14, a100 = _atr(sym, "H1", t, 14), _atr(sym, "H1", t, 100)
        side = _side(tr)
        X.append([
            float(tr.get("score") or 0.0),
            MASTER.get(str(tr.get("master_score") or "").upper(), 1),
            float(tr.get("planned_rr") or 0.0),
            side, t.hour, t.weekday(),
            *[1.0 if r["style"] == s else 0.0 for s in STYLES],
            *[1.0 if r["asset"] == a else 0.0 for a in ("FOREX", "METALS", "CRYPTO", "INDICES")],
            *[1.0 if str(tr.get("regime")) == g else 0.0 for g in regimes],
            (a14 / a100) if a14 and a100 else 1.0,
            _d1_trend(sym, t) * side,
            (_stop(tr) / a14) if a14 else 0.0,
        ])
    return np.asarray(X, dtype=float)


def weights(rs: List[Dict[str, Any]]) -> np.ndarray:
    from jarvis.learning.sample_weights import SampleUniquenessWeightEngine as W
    t0 = min(r["t"] for r in rs)
    trades = []
    for r in rs:
        import pandas as pd
        end = pd.Timestamp(r["tr"].get("exit_time") or r["t"])
        trades.append({"entry_bar": int((r["t"] - t0).total_seconds() // 3600),
                       "duration_bars": max(1, int((end - r["t"]).total_seconds() // 3600) + 1)})
    u = W.average_uniqueness(trades)
    return u / u.mean()


def model():
    from sklearn.ensemble import GradientBoostingClassifier
    return GradientBoostingClassifier(n_estimators=200, max_depth=2, learning_rate=0.05, subsample=0.8,
                                      random_state=0)


LABELS = {"half_r": lambda tr: _mfe_r(tr) >= 0.5,              # primary, pre-registered
          "win": lambda tr: float(tr.get("pnl_r") or 0.0) > 0.0}  # second trial: closes positive


def study(train_dir: str, hold_dir: str, label: str = "half_r") -> Dict[str, Any]:
    from sklearn.metrics import roc_auc_score
    from jarvis.learning.walk_forward import PurgedKFold
    tr_rows, ho_rows = rows(load_run(train_dir)), rows(load_run(hold_dir))
    regimes = sorted({str(r["tr"].get("regime")) for r in tr_rows})
    Xtr, Xho = features(tr_rows, regimes), features(ho_rows, regimes)
    lab = LABELS[label]
    ytr = np.array([lab(r["tr"]) for r in tr_rows], dtype=int)
    yho = np.array([lab(r["tr"]) for r in ho_rows], dtype=int)
    w = weights(tr_rows)
    oof = np.full(len(ytr), np.nan)
    for a, b in PurgedKFold(n_splits=5, embargo_frac=0.02).split(len(ytr)):
        m = model().fit(Xtr[a], ytr[a], sample_weight=w[a])
        oof[b] = m.predict_proba(Xtr[b])[:, 1]
    ok = ~np.isnan(oof)
    cv_auc = float(roc_auc_score(ytr[ok], oof[ok]))
    res: Dict[str, Any] = {"label": label, "n_train": int(len(ytr)), "n_holdout": int(len(yho)),
                           "train_label_rate": round(float(ytr.mean()), 3),
                           "holdout_label_rate": round(float(yho.mean()), 3),
                           "purged_cv_auc": round(cv_auc, 3), "auc_floor": AUC_FLOOR}
    full = model().fit(Xtr, ytr, sample_weight=w)
    p_ho = full.predict_proba(Xho)[:, 1]
    res["holdout_auc"] = round(float(roc_auc_score(yho, p_ho)), 3)
    cut = float(np.quantile(oof[ok], VETO_SHARE))
    keep = p_ho >= cut
    r_all = np.array([float(r["tr"].get("pnl_r") or 0.0) for r in ho_rows])
    res["veto"] = {"cutoff": round(cut, 4), "kept_share": round(float(keep.mean()), 3),
                   "all": {"n": int(len(r_all)), "net_r": round(float(r_all.sum()), 2),
                           "exp_r": round(float(r_all.mean()), 3)},
                   "kept": {"n": int(keep.sum()), "net_r": round(float(r_all[keep].sum()), 2),
                            "exp_r": round(float(r_all[keep].mean()), 3) if keep.any() else None},
                   "vetoed": {"n": int((~keep).sum()), "net_r": round(float(r_all[~keep].sum()), 2)}}
    cells: Dict[str, Dict[str, Any]] = {}
    for r, k, x in zip(ho_rows, keep, r_all):
        c = cells.setdefault(f"{r['sym']}|{r['style']}", {"n": 0, "net_r": 0.0, "kept_n": 0, "kept_net_r": 0.0})
        c["n"] += 1
        c["net_r"] = round(c["net_r"] + x, 3)
        if k:
            c["kept_n"] += 1
            c["kept_net_r"] = round(c["kept_net_r"] + x, 3)
    res["cells"] = cells
    gain = res["veto"]["kept"]["net_r"] - res["veto"]["all"]["net_r"]
    res["verdict"] = ("REJECT: purged-CV AUC <= floor" if cv_auc <= AUC_FLOOR else
                      f"REJECT: the veto lowers holdout net R by {-gain:.1f}R" if gain <= 0 else
                      "PASS: CV AUC above floor and holdout net R rises; ship per cell where it rises")
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", required=True)
    ap.add_argument("--holdout", required=True)
    ap.add_argument("--label", choices=sorted(LABELS), default="half_r")
    ap.add_argument("--json")
    a = ap.parse_args()
    res = study(a.train, a.holdout, a.label)
    print(json.dumps({k: v for k, v in res.items() if k != "cells"}, indent=1))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
