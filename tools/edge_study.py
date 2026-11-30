"""Per-cell edge study (production audit 2026-11-29, PR 3).

Reads engine run directories (one JSON per symbol x style, tools/backtests/run_mode_backtest.py)
and prints/writes the evidence the deployment decision needs, with no parameter chosen on the
holdout:

  cells      train/holdout R, PF, stall rate, train MFE p70, both-windows verdict, affordability
  tp_mfe     pre-registered hypothesis: TP at the TRAIN-window MFE p70 per cell, replayed on the
             holdout trade records (exact for a first touch; see replay_tp)
  regime     holdout R bucketed by the trade's regime (regime-luck check)
  pbo        probability of backtest overfitting (CSCV, Bailey et al. 2017) across exit variants,
             only where train n >= max(100, 8 x variants)

Usage:
  python tools/edge_study.py --train reports/parity/train_lock --holdout reports/parity/holdout_lock \
      [--variants lock=DIR,default=DIR,...] [--equity 466] [--json out.json]
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import sys
from statistics import median
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.loss_audit_eval import dsr, load_run  # noqa: E402


def _r(tr) -> float:
    return float(tr.get("pnl_r") or 0.0)


def _mfe_r(tr) -> Optional[float]:
    rd = float(tr.get("risk_dist") or 0.0)
    return abs(float(tr.get("mfe") or 0.0)) / rd if rd > 0 else None


def _gross_r(tr) -> Optional[float]:
    rd = float(tr.get("risk_dist") or 0.0)
    if rd <= 0:
        return None
    side = 1.0 if str(tr.get("type", "")).upper() == "BUY" else -1.0
    return (float(tr["exit"]) - float(tr["entry"])) * side / rd


def pct(xs: List[float], q: float) -> Optional[float]:
    xs = sorted(xs)
    return xs[int(q * (len(xs) - 1))] if xs else None


def stats(trades: List[dict]) -> Dict[str, Any]:
    rs = [_r(t) for t in trades]
    if not rs:
        return {"n": 0}
    wins, losses = [r for r in rs if r > 0], [r for r in rs if r <= 0]
    mfes = [m for m in (_mfe_r(t) for t in trades) if m is not None]
    return {"n": len(rs), "exp_r": round(sum(rs) / len(rs), 3), "net_r": round(sum(rs), 2),
            "pf": round(sum(wins) / abs(sum(losses)), 2) if losses and sum(losses) else None,
            "stall": round(sum(m < 0.5 for m in mfes) / len(mfes), 2) if mfes else None,
            "mfe_p70": round(pct(mfes, 0.70), 2) if mfes else None}


def replay_tp(trades: List[dict], tp_r: float) -> List[float]:
    """R per trade with a take-profit at +tp_r: a trade whose MFE reached tp_r books tp_r less its
    own cost (gross - net); otherwise its recorded outcome stands. Exact for the first touch except
    that a bar spanning both the stop and the target is booked at the target (the engine books the
    stop), so this is an upper bound on bars where both printed."""
    out = []
    for t in trades:
        m, g = _mfe_r(t), _gross_r(t)
        if m is not None and g is not None and m >= tp_r:
            out.append(tp_r - (g - _r(t)))
        else:
            out.append(_r(t))
    return out


def affordability(trades: List[dict], symbol: str, style: str, equity: float) -> Dict[str, Any]:
    """Min-lot risk at `equity` for the cell's median stop vs the executor's min-lot cap."""
    from jarvis.risk.account_tier import min_lot_risk_cap
    per_lot = [float(t["risk_dollars"]) / float(t["lots"]) for t in trades
               if float(t.get("lots") or 0) > 0 and float(t.get("risk_dollars") or 0) > 0]
    if not per_lot:
        return {"min_lot_risk_pct": None, "cap_pct": None, "affordable": None}
    risk = 0.01 * median(per_lot)  # 0.01 lot = broker minimum on this account
    cap_usd, cap_pct = min_lot_risk_cap(equity, symbol, style)
    pct_ = 100.0 * risk / equity
    return {"min_lot_risk_pct": round(pct_, 2), "cap_pct": round(cap_pct, 2),
            "affordable": bool(risk <= cap_usd + 1e-9 and pct_ <= cap_pct + 1e-9)}


def pbo_cscv(series: Dict[str, List[Tuple[str, float]]], blocks: int = 8) -> Optional[float]:
    """CSCV probability of backtest overfitting over variants (each a list of (time, R)).
    Trades are binned into `blocks` equal-count time blocks; for every half/half split the variant
    with the best in-sample mean R is ranked out of sample; PBO = share of splits where it ranks in
    the bottom half (logit <= 0)."""
    names = list(series)
    if len(names) < 2:
        return None
    times = sorted(t for v in series.values() for t, _ in v)
    if len(times) < blocks:
        return None
    edges = [times[int(i * (len(times) - 1) / blocks)] for i in range(blocks + 1)]

    def block_of(t):
        for i in range(blocks):
            if t <= edges[i + 1]:
                return i
        return blocks - 1
    per = {n: [[] for _ in range(blocks)] for n in names}
    for n, v in series.items():
        for t, r in v:
            per[n][block_of(t)].append(r)

    def mean(n, bs):
        xs = [r for b in bs for r in per[n][b]]
        return sum(xs) / len(xs) if xs else -math.inf
    worse = total = 0
    for ins in itertools.combinations(range(blocks), blocks // 2):
        oos = [b for b in range(blocks) if b not in ins]
        best = max(names, key=lambda n: mean(n, ins))
        rank = sorted(names, key=lambda n: mean(n, oos)).index(best) + 1  # 1 = worst out of sample
        w = rank / (len(names) + 1)
        total += 1
        worse += math.log(w / (1 - w)) <= 0
    return round(worse / total, 3) if total else None


def study(train_dir: str, hold_dir: str, equity: float, variants: Dict[str, str]) -> Dict[str, Any]:
    train, hold = load_run(train_dir), load_run(hold_dir)
    var_runs = {k: load_run(v) for k, v in variants.items()}
    n_trials = max(1, len(hold)) * (2 + len(variants))  # cells x (lock + tp_mfe + variants)
    cells: Dict[str, Any] = {}
    for key in sorted(set(hold) | set(train)):
        sym, st = key
        ht = (hold.get(key) or {}).get("trades") or []
        tt = (train.get(key) or {}).get("trades") or []
        hs, ts = stats(ht), stats(tt)
        row: Dict[str, Any] = {"holdout": hs, "train": ts,
                               "both_positive": bool(ts.get("n", 0) >= 10 and hs.get("n", 0) >= 10
                                                     and ts["exp_r"] > 0 and hs["exp_r"] > 0),
                               "dsr": dsr([_r(t) for t in ht], n_trials, 0.01) if ht else None,
                               "afford": affordability(ht or tt, sym, st, equity)}
        tp = ts.get("mfe_p70")
        if tp and tp > 0.3 and ht and tt:  # chosen on train only
            rs = replay_tp(ht, tp)
            row["tp_mfe"] = {"tp_r": tp, "exp_r": round(sum(rs) / len(rs), 3), "net_r": round(sum(rs), 2),
                             "delta_net_r": round(sum(rs) - hs["net_r"], 2),
                             "train_exp_r": round(sum(replay_tp(tt, tp)) / len(tt), 3)}
        if ht:
            buckets: Dict[str, List[float]] = {}
            for t in ht:
                buckets.setdefault(str(t.get("regime") or "UNKNOWN"), []).append(_r(t))
            row["regime"] = {k: {"n": len(v), "net_r": round(sum(v), 2)} for k, v in
                             sorted(buckets.items(), key=lambda kv: -len(kv[1]))}
        v_series = {name: [(str(t.get("open_time")), _r(t)) for t in ((run.get(key) or {}).get("trades") or [])]
                    for name, run in var_runs.items()}
        v_series = {k: v for k, v in v_series.items() if v}
        if len(v_series) >= 2 and min(len(v) for v in v_series.values()) >= max(100, 8 * len(v_series)):
            row["pbo"] = pbo_cscv(v_series)
        cells[f"{sym}|{st}"] = row
    book = {w: round(sum(c[w].get("net_r", 0) for c in cells.values()), 2) for w in ("train", "holdout")}
    return {"train_dir": train_dir, "holdout_dir": hold_dir, "equity": equity, "n_trials": n_trials,
            "book_net_r": book, "cells": cells}


def fmt(res: Dict[str, Any]) -> str:
    lines = ["| Cell | n hold | Train R | Hold R | PF | Stall | Train MFE p70 | TP@p70 hold R (Δ net) | "
             "Both + | DSR | Min-lot risk @$%g | Affordable |" % res["equity"],
             "|---|---:|---:|---:|---:|---:|---:|---:|:-:|---:|---:|:-:|"]
    for k, c in res["cells"].items():
        h, t, a, tp = c["holdout"], c["train"], c["afford"], c.get("tp_mfe")
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            k.replace("|", " "), h.get("n", 0), t.get("exp_r", "—"), h.get("exp_r", "—"), h.get("pf", "—"),
            h.get("stall", "—"), t.get("mfe_p70", "—"),
            f"{tp['exp_r']} ({tp['delta_net_r']:+})" if tp else "—", "yes" if c["both_positive"] else "",
            c["dsr"] if c["dsr"] is not None else "—",
            f"{a['min_lot_risk_pct']}% / cap {a['cap_pct']}%" if a["min_lot_risk_pct"] is not None else "—",
            {True: "yes", False: "no", None: "—"}[a["affordable"]]))
    lines.append(f"\nBook net R: train {res['book_net_r']['train']}, holdout {res['book_net_r']['holdout']}")
    return "\n".join(lines)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # the table has Δ and —; cp1252 consoles cannot print them
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", required=True)
    ap.add_argument("--holdout", required=True)
    ap.add_argument("--variants", default="", help="name=train_dir,... for PBO across exit variants")
    ap.add_argument("--equity", type=float, default=466.0)
    ap.add_argument("--json")
    a = ap.parse_args()
    variants = dict(kv.split("=", 1) for kv in a.variants.split(",") if "=" in kv)
    res = study(a.train, a.holdout, a.equity, variants)
    print(fmt(res))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
