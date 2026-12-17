"""Descriptive scan of FRESH forward shadow journals (live paper lab + strategy sleeves).

    python -m tools.research.fresh_shadow_scan [--out <dir>]

Reads every *_shadow.jsonl in data/forward_tests, reports per journal: trade count, date
range, mean net %, simple t and day-clustered t (one observation per exit date), and the
first/second-half means. This is purely descriptive: it does NOT promote a rule, change a
gate, or feed a backtest. Any rule that looks good must be pre-registered and then judged
only on trades dated AFTER that pre-registration.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import defaultdict
from typing import Any, Dict, List

import pandas as pd

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE = os.path.join(_REPO, "data", "forward_tests")


def _t(x: pd.Series) -> float:
    if len(x) < 2 or float(x.std()) <= 0:
        return 0.0
    return round(float(x.mean()) / (float(x.std()) / math.sqrt(len(x))), 3)


def scan(state_dir: str = STATE) -> List[Dict[str, Any]]:
    out = []
    for name in sorted(os.listdir(state_dir)):
        if not name.endswith("_shadow.jsonl"):
            continue
        path = os.path.join(state_dir, name)
        rows = []
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("net_pct") is None or not r.get("exit_utc"):
                    continue
                rows.append(r)
        if not rows:
            continue
        df = pd.DataFrame(rows)
        df["exit"] = pd.to_datetime(df["exit_utc"], utc=True, errors="coerce")
        df = df.dropna(subset=["exit"]).sort_values("exit")
        net = df["net_pct"].astype(float)
        daily = net.groupby(df["exit"].dt.normalize()).sum()
        half = len(net) // 2
        module = name[: -len("_shadow.jsonl")]
        out.append({
            "module": module,
            "n": int(len(net)),
            "from": str(df["exit"].min().date()),
            "to": str(df["exit"].max().date()),
            "mean_pct": round(float(net.mean()), 4),
            "sum_pct": round(float(net.sum()), 3),
            "t_trade": _t(net),
            "days": int(len(daily)),
            "t_day": _t(daily),
            "first_half_pct": round(float(net.iloc[:half].mean()), 4) if half else None,
            "second_half_pct": round(float(net.iloc[half:].mean()), 4) if half else None,
        })
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(_REPO, "research_out", "fresh_shadow_scan"))
    args = ap.parse_args()
    rows = scan()
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "fresh_shadow_scan.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1, default=str)
    hdr = f"{'module':28} {'n':>4} {'days':>4} {'mean%':>8} {'t(trade)':>9} {'t(day)':>8} {'1st':>8} {'2nd':>8}"
    print(hdr)
    for r in sorted(rows, key=lambda x: -x["t_day"]):
        print(f"{r['module'][:28]:28} {r['n']:4d} {r['days']:4d} {r['mean_pct']:8.4f} "
              f"{r['t_trade']:9.3f} {r['t_day']:8.3f} {r['first_half_pct'] or 0:8.4f} {r['second_half_pct'] or 0:8.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
