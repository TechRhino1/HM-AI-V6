"""Train-vs-holdout study of a revalidate grid's trades (read-only).

    python tools/book_study.py reports/staging/cells/<fingerprint> [--with-scalp]

Reads <dir>/train/*.json and <dir>/holdout/*.json (or train_lock/holdout_lock) as written by
tools/revalidate.py and prints, per window: book totals, per-symbol and per-bucket expectancy
(symbol, style, side, weekday, hour, score, master, strategy x regime, exit reason) and the
pre-registered structural filters. Buckets are for inspection only: choose on train, measure on
holdout; the count of tests is printed so multiple testing is visible.
"""
import argparse
import glob
import json
import math
import os
from collections import defaultdict
from datetime import datetime


def load(base, win, with_scalp=False):
    out = []
    for f in sorted(glob.glob(os.path.join(base, win, "*.json"))):
        with open(f) as fh:
            d = json.load(fh)
        if d["style"] == "SCALP" and not with_scalp:
            continue
        out += [dict(t, _style=d["style"]) for t in d.get("trades", [])]
    return out


def stats(rs):
    n = len(rs)
    if n == 0:
        return 0, 0.0, 0.0, 0.0
    m = sum(rs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in rs) / (n - 1)) if n > 1 else 0.0
    return n, sum(rs), m, (m / sd * math.sqrt(n) if sd else 0.0)


def _q(x, cuts):
    return next((i for i, c in enumerate(cuts) if x < c), len(cuts))


_dt = lambda t: datetime.fromisoformat(t["open_time"])
FEATS = {
    "symbol": lambda t: t["symbol"],
    "style": lambda t: t["_style"],
    "side": lambda t: t["type"],
    "weekday": lambda t: _dt(t).strftime("%a"),
    "hour_utc_4h": lambda t: _dt(t).hour // 4 * 4,
    "score_q(<70,80,90,95)": lambda t: _q(t["score"] or 0, [70, 80, 90, 95]),
    "master": lambda t: t["master_score"],
    "strategy_x_regime": lambda t: f"{t['strategy']}x{t['regime']}",
    "exit_reason": lambda t: t["exit_reason"],
}
RULES = {
    "baseline": lambda t: True,
    "A no CHOCH/BEAR_MARKET_SHORT": lambda t: t["strategy"] not in ("CHOCH_STRUCTURAL_REVERSAL", "BEAR_MARKET_SHORT"),
    "B no Monday": lambda t: _dt(t).weekday() != 0,
    "A+B": lambda t: RULES["A no CHOCH/BEAR_MARKET_SHORT"](t) and _dt(t).weekday() != 0,
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cells_dir")
    ap.add_argument("--with-scalp", action="store_true")
    ap.add_argument("--min-n", type=int, default=30)
    a = ap.parse_args()
    wins = [w for w in ("train", "holdout") if os.path.isdir(os.path.join(a.cells_dir, w))] or ["train_lock", "holdout_lock"]
    W = {w: load(a.cells_dir, w, a.with_scalp) for w in wins}
    tr, ho = wins
    fmt = lambda s: f"n={s[0]:5} R={s[1]:+8.2f} e={s[2]:+.3f} t={s[3]:+.2f}"

    print("== book")
    for w in W:
        rs = [t["pnl_r"] or 0 for t in W[w]]
        wins_ = [x for x in rs if x > 0]
        loss = [x for x in rs if x <= 0]
        mfe = sorted(t["mfe"] / t["risk_dist"] for t in W[w] if t.get("risk_dist"))
        print(f"  {w:8} {fmt(stats(rs))}  wr={len(wins_) / max(len(rs), 1):.1%}"
              f" avgW={sum(wins_) / max(len(wins_), 1):+.3f} avgL={sum(loss) / max(len(loss), 1):+.3f}"
              f" medMFE={mfe[len(mfe) // 2] if mfe else 0:.2f}R")

    tests = 0
    for name, f in FEATS.items():
        agg = {w: defaultdict(list) for w in W}
        for w in W:
            for t in W[w]:
                agg[w][f(t)].append(t["pnl_r"] or 0)
        print(f"\n== {name}  ({tr} | {ho})")
        for k in sorted(set(agg[tr]) | set(agg[ho]), key=str):
            s1, s2 = stats(agg[tr][k]), stats(agg[ho][k])
            if s1[0] < a.min_n and s2[0] < a.min_n:
                continue
            tests += 1
            flag = "BOTH+" if s1[2] > 0 and s2[2] > 0 else ("BOTH-" if s1[2] < 0 and s2[2] < 0 else "")
            print(f"  {str(k):42} {fmt(s1)} | {fmt(s2)} {flag}")
    print(f"\nbucket tests printed: {tests}")

    print("\n== pre-registered structural filters")
    for name, f in RULES.items():
        print(f"  {name:30} " + " | ".join(f"{w[:5]} {fmt(stats([t['pnl_r'] or 0 for t in W[w] if f(t)]))}" for w in W))


if __name__ == "__main__":
    main()
