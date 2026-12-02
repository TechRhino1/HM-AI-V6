"""Counterfactual outcomes of the legacy engine's setups -> <OUT>/counterfactual.json (+ a printed summary).

Every setup the engine journaled (data/decisions/decisions_*.jsonl[.gz]) with a side, entry, stop and target
is replayed as if it had been sent at market: filled at the open of the first real M1 bar after the decision,
exited at the journaled stop or target (the stop wins a bar that touches both) or at a time limit per style.
Results are in R (stop distance), net of half the recorded spread + 0.5 pip per side. A setup re-journaled
every scan is counted once per (symbol, style, strategy, side) per hour.

This is how a switched-off legacy style earns or loses evidence (prereg Phase B "counterfactual tracker").
Only symbols with M1 history (tools.research.fetch_history) can be evaluated; the rest are counted as skipped.

    python -m tools.research.counterfactual [--since 2026-11-18]
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import os
import sys
from collections import defaultdict

import numpy as np
import pandas as pd

from tools.research import data as D, replay as R
from tools.research.studies import OUT

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MAX_HOLD_MIN = {"SCALP": 240, "DAY_TRADING": 1440, "SWING": 7200, "H4_SWING": 7200, "D1_SWING": 14400}


def setups(since: str) -> pd.DataFrame:
    rows = []
    for p in sorted(glob.glob(os.path.join(REPO, "data", "decisions", "decisions_*.jsonl*"))):
        if os.path.basename(p)[10:18] < since.replace("-", ""):
            continue
        opener = gzip.open if p.endswith(".gz") else open
        with opener(p, "rt", encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if str(r.get("bias", "")).upper() not in ("BUY", "SELL") or not r.get("style"):
                    continue
                try:
                    e, sl, tp = float(r["entry"]), float(r["sl"]), float(r["tp"])
                except (TypeError, ValueError, KeyError):
                    continue
                if not (e > 0 and sl > 0 and tp > 0) or e == sl:
                    continue
                rows.append({"ts": r["ts"], "symbol": str(r["symbol"]).upper(), "style": r["style"],
                             "strategy": r.get("strategy"), "side": 1 if r["bias"].upper() == "BUY" else -1,
                             "decision": r.get("decision"), "authorized": bool(r.get("authorized")),
                             "entry": e, "sl": sl, "tp": tp})
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    df["hour"] = df["ts"].dt.floor("h")
    return df.sort_values("ts").drop_duplicates(["symbol", "style", "strategy", "side", "hour"])


def evaluate(df: pd.DataFrame) -> pd.DataFrame:
    out = []
    for sym, g in df.groupby("symbol"):
        try:
            m = D.bars(sym, "M1", full=True)
        except (FileNotFoundError, KeyError):
            out += [dict(r, status="no_m1_data") for r in g.to_dict("records")]
            continue
        B = R.Bars(sym, m)
        ns = B.idx.to_numpy().astype("datetime64[ns]").astype(np.int64)
        for r in g.to_dict("records"):
            t0 = D.broker_clock(pd.DatetimeIndex([r["ts"]]))[0].value
            e = int(np.searchsorted(ns, t0, side="right"))
            if e >= len(ns) - 1 or ns[e] - t0 > 30 * 60 * 10**9:
                out.append(dict(r, status="no_bars_after"))
                continue
            hold = MAX_HOLD_MIN.get(r["style"], 1440)
            x = min(int(np.searchsorted(ns, ns[e] + hold * 60 * 10**9)), len(ns) - 1)
            if x <= e:
                out.append(dict(r, status="no_bars_after"))
                continue
            # the journaled bracket, shifted with the fill (the engine re-anchors its stop/target to the fill)
            shift = B.o[e] - r["entry"]
            stop, tp = r["sl"] + shift, r["tp"] + shift
            if (stop - B.o[e]) * r["side"] >= 0 or (tp - B.o[e]) * r["side"] <= 0:
                out.append(dict(r, status="bad_bracket"))
                continue
            xb, xp = R.walk(B, e, x, r["side"], B.o[e], stop, abs(B.o[e] - stop), {}, None, tp)
            cost = B.costu[e] * B.o[e] + B.costu[xb] * xp
            out.append(dict(r, status="done", R=float((r["side"] * (xp - B.o[e]) - cost) / abs(B.o[e] - stop)),
                            exit=("tp" if abs(xp - tp) < 1e-9 else "sl" if abs(xp - stop) < 1e-9 else "time"),
                            open_at_data_end=bool(x == len(ns) - 1 and xb == x)))
    return pd.DataFrame(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default="2026-11-18")
    a = ap.parse_args(argv)
    res = evaluate(setups(a.since))
    done = res[(res["status"] == "done") & ~res["open_at_data_end"].fillna(False).astype(bool)]
    summary = defaultdict(dict)
    ready = done["decision"].isin(["BUY", "SELL", "TRADE"]) | done["authorized"]
    for (style, rdy), g in done.groupby(["style", ready]):
        sd = g["R"].std(ddof=1)
        summary[style]["engine_ready" if rdy else "engine_rejected"] = {
            "n": int(len(g)), "mean_R": round(float(g["R"].mean()), 3),
            "t": round(float(g["R"].mean() / (sd / np.sqrt(len(g)))), 2) if len(g) > 1 and sd > 0 else 0.0,
            "win_pct": round(100 * float((g["R"] > 0).mean()), 1)}
    os.makedirs(OUT, exist_ok=True)
    res.to_parquet(os.path.join(OUT, "counterfactual.parquet"))
    payload = {"since": a.since, "setups": int(len(res)), "status": res["status"].value_counts().to_dict(),
               "by_style": summary}
    json.dump(payload, open(os.path.join(OUT, "counterfactual.json"), "w", encoding="utf-8"), indent=1, default=str)
    print(json.dumps(payload, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
