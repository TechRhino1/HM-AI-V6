"""Paired Brier comparison of the two trading.probability_layer methods on closed trades (read-only).

    python tools/probability_layer_brier.py [--db data/jarvis_trade_memory.db]

Every trade since 2026-11-30 journals the base win probability under both methods in
trade_records.reasoning (win_p_bayes, win_p_logodds). This scores both against the outcome on the
SAME trades and bootstraps the paired difference.

Pre-registered rule (fixed before any row existed): switch the setting to "logodds" only when
n >= 100 closed trades AND the 95% bootstrap upper bound of Brier(logodds) - Brier(bayes) is < 0.
Otherwise keep "bayes".
"""
import argparse
import json
import os
import sqlite3
import sys

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIN_N = 100


def rows(db: str):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    out = []
    for reasoning, is_win in con.execute(
            "SELECT reasoning, is_win FROM trade_records WHERE is_win IS NOT NULL ORDER BY timestamp"):
        try:
            r = json.loads(reasoning or "{}")
        except ValueError:
            continue
        if isinstance(r.get("win_p_bayes"), (int, float)) and isinstance(r.get("win_p_logodds"), (int, float)):
            out.append((float(r["win_p_bayes"]), float(r["win_p_logodds"]), int(bool(is_win))))
    return out


def compare(data, n_boot: int = 10000, seed: int = 0):
    """-> dict(n, brier_bayes, brier_logodds, diff, lo, hi, switch). diff = logodds - bayes (negative = better)."""
    a = np.asarray(data, dtype=float)
    if len(a) == 0:
        return {"n": 0, "switch": False}
    d = (a[:, 1] - a[:, 2]) ** 2 - (a[:, 0] - a[:, 2]) ** 2
    boots = d[np.random.default_rng(seed).integers(0, len(d), size=(n_boot, len(d)))].mean(axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"n": len(a), "brier_bayes": float(((a[:, 0] - a[:, 2]) ** 2).mean()),
            "brier_logodds": float(((a[:, 1] - a[:, 2]) ** 2).mean()), "diff": float(d.mean()),
            "lo": float(lo), "hi": float(hi), "switch": bool(len(a) >= MIN_N and hi < 0)}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(REPO, "data", "jarvis_trade_memory.db"))
    r = compare(rows(ap.parse_args().db))
    if r["n"] == 0:
        print("no closed trades with both probabilities journalled yet: keep probability_layer = bayes")
        return 0
    print(f"n={r['n']}  Brier bayes {r['brier_bayes']:.4f}  logodds {r['brier_logodds']:.4f}  "
          f"diff {r['diff']:+.4f}  95% CI [{r['lo']:+.4f}, {r['hi']:+.4f}]")
    print(f"decision: {'switch to logodds' if r['switch'] else 'keep bayes'}"
          f"{'' if r['n'] >= MIN_N else f' (n < {MIN_N})'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
