"""Gold session profile on real M1 (2015-01 -> 2026-12): per broker-clock session, the long-hold drift,
its significance, the typical range and how much of it XM's round-trip cost takes.

    python -m tools.research.gold_sessions      -> printed table (reports/GOLD_AUDIT_2026-12-02.md)
"""
import math
import numpy as np
import pandas as pd
from tools.research import data as D, replay as R
from tools.research.stats import HOLDOUT_START

SESSIONS = {"Asia 01:00-10:00": (60, 600), "London 10:00-16:30": (600, 990), "Overlap 16:30-19:00": (990, 1140),
            "NY late 19:00-23:00": (1140, 1380), "NY full 16:30-23:00": (990, 1380)}


def main():
    m = D.bars("XAUUSD", "M1", full=True)
    B = R.Bars("XAUUSD", m)
    bm, day = B.bm, B.dayi
    rows = []
    for name, (a, b) in SESSIONS.items():
        ok = (bm >= a) & (bm < b) & (B.wd < 5)
        df = pd.DataFrame({"d": day[ok], "o": B.o[ok], "h": B.h[ok], "l": B.l[ok], "c": B.c[ok], "cost": 2 * B.costu[ok]})
        g = df.groupby("d").agg(o=("o", "first"), c=("c", "last"), h=("h", "max"), l=("l", "min"), cost=("cost", "first"), n=("o", "size"))
        g = g[g["n"] >= 0.8 * (b - a)]
        g.index = pd.to_datetime(g.index.to_numpy() * 86400, unit="s")
        r = (g["c"] / g["o"] - 1) * 100
        oos, ho = r[r.index < HOLDOUT_START], r[r.index >= HOLDOUT_START]
        rng = (g["h"] - g["l"]) / g["o"] * 100
        cost = g["cost"] * 100
        yrs = oos.groupby(oos.index.year).sum()
        rows.append({"session": name, "days": len(oos), "long drift %/day": round(oos.mean(), 4),
                     "t": round(oos.mean() / (oos.std() / math.sqrt(len(oos))), 2), "yrs+": f"{(yrs > 0).sum()}/{len(yrs)}",
                     "holdout %": round(ho.sum(), 1), "avg range %": round(rng.mean(), 3),
                     "rt cost %": round(cost.median(), 4), "cost/range": f"{cost.median() / rng.median():.1%}",
                     "net long %/yr": round((oos.mean() - cost.median()) * 252, 2)})
    print(pd.DataFrame(rows).to_string(index=False))

    # Round-trip cost as a share of the median bar range, per timeframe: what a scalp must overcome.
    df = pd.DataFrame({"h": m["high"].to_numpy(), "l": m["low"].to_numpy(), "c": 2 * B.costu * B.o}, index=m.index)
    tf_rows = []
    for tf in ("1min", "5min", "15min", "1h"):
        r = df if tf == "1min" else df.resample(tf).agg({"h": "max", "l": "min", "c": "mean"}).dropna()
        rng, rbm = (r["h"] - r["l"]).to_numpy(), r.index.hour * 60 + r.index.minute
        row = {"tf": tf}
        for name, (a, b) in list(SESSIONS.items())[:3]:
            k = (rbm >= a) & (rbm < b) & (rng > 0)
            row[name.split()[0]] = f"{np.median(r['c'].to_numpy()[k] / rng[k]):.1%}"
        tf_rows.append(row)
    print("\nround-trip cost / median bar range\n" + pd.DataFrame(tf_rows).to_string(index=False))

    # Hour-by-hour long drift (pre-holdout), to see where the Asia drift starts and ends.
    hr = pd.DataFrame({"d": day, "h": B.bm // 60, "o": B.o, "c": B.c})[B.wd < 5]
    g = hr.groupby(["d", "h"]).agg(o=("o", "first"), c=("c", "last"))
    ret = (g["c"] / g["o"] - 1) * 100
    dates = pd.to_datetime(ret.index.get_level_values(0).to_numpy() * 86400, unit="s")
    ret = ret[dates < HOLDOUT_START].groupby(level=1)
    print("\nhourly long drift (broker hour, pre-holdout)\n" + pd.DataFrame(
        {"mean bp": (ret.mean() * 100).round(2), "t": (ret.mean() / ret.std() * np.sqrt(ret.count())).round(2)}).T.to_string())


if __name__ == "__main__":
    main()
