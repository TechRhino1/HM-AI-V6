"""Accuracy of the Trade chart's forecast cone (jarvis.markets.levels.forecast_from) on real MT5 bars.

    python tools/research/forecast_cone.py            # all symbols x timeframes, writes a JSON + table

Rolling origin, exactly as the chart runs live: at each origin the method sees only the trailing
FX_BARS closed bars, then the next 12 closes are scored. Origins step 12 bars, so scored windows do not overlap.
Methods are chosen on the first half of origins (design) and reported on the second half (holdout).
Scores are in units of the origin's ATR(14), so symbols and timeframes can be pooled:
pinball loss over p10/p25/p50/p75/p90 (lower is better) and coverage of the 50% and 80% bands.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Dict, List

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
from jarvis.markets.levels import FX_BARS, FX_INTERVALS, atr_series, forecast_from  # noqa: E402

ROOT = os.path.join(os.environ.get("HM_MARKET_DATA", r"D:\HM_V5.0\market_traded"), "real")
OUT = os.environ.get("FORECAST_CONE_OUT", r"D:\HM_V5.0\HM_arch_scratch\forecast_cone")
H, WARM, Q = 12, 60, np.array([0.10, 0.25, 0.50, 0.75, 0.90])
# The chart needs FX_BARS (1500) bars of history before its first forecast, so H4 is built from the 2-year H1
# file (4-hour UTC buckets, not the broker's H4 boundaries) and D1 uses only the 15-year broker D1 file.
FILES = {"M1": "M1_365d", "M5": "M5_365d", "M15": "M15_365d", "H1": "H1_730d", "H4": "H1_730d", "D1": "D1_5475d"}
GROUPS = {"gold": ["XAUUSD"], "fx": ["EURUSD", "USDJPY", "GBPUSD"], "index": ["NAS100", "GER40"],
          "crypto": ["BTCUSD", "ETHUSD"]}


def load(sym: str, tf: str) -> pd.DataFrame:
    p = os.path.join(ROOT, sym, f"{sym}_{FILES[tf]}.parquet")
    man = json.load(open(p.replace(".parquet", ".manifest.json")))
    assert not man.get("synthetic") and man.get("provenance") == "MT5_TERMINAL_REAL", p
    df = pd.read_parquet(p)
    if tf == "M1":
        df = df.tail(60000).reset_index(drop=True)  # last ~2 months: 4,900 scored windows per symbol is plenty
    if tf == "H4":
        df = (df.set_index("time").resample("4h").agg({"open": "first", "high": "max", "low": "min", "close": "last"})
              .dropna().reset_index())
    return df


def evaluate(df: pd.DataFrame, sec: int) -> Dict[str, np.ndarray]:
    c = df["close"].to_numpy(float)
    hi, lo_ = df["high"].to_numpy(float), df["low"].to_numpy(float)
    atr = np.asarray(atr_series(df[["high", "low", "close"]].to_dict("records")))
    tr = np.r_[hi[0] - lo_[0], np.maximum.reduce([hi[1:] - lo_[1:], np.abs(hi[1:] - c[:-1]), np.abs(lo_[1:] - c[:-1])])]
    recs = [{"time": int(x.timestamp()), "high": h_, "low": l_, "close": c_}
            for x, h_, l_, c_ in zip(df["time"], hi, lo_, c)]
    t = (df["time"] - pd.Timestamp(0, tz="UTC")).dt.total_seconds().to_numpy().astype(np.int64)
    n = len(c)
    move = np.full((n, H), np.nan)  # move[i, k-1] = c[i+k] - c[i]
    for k in range(1, H + 1):
        move[:n - k, k - 1] = c[k:] - c[:n - k]
    intraday = sec < 86400
    # hour-of-day of the next H bars (assumed consecutive, as live must) and of each bar itself
    fut = (((t[:, None] + sec * np.arange(1, H + 1)[None, :]) % 86400) // 3600).astype(int)
    hb = ((t % 86400) // 3600).astype(int)
    past = np.stack([np.roll(hb, m) for m in range(14)], axis=1)
    res: Dict[str, List[np.ndarray]] = {}
    for o in range(FX_BARS - 1, n - H, H):
        lo = o - FX_BARS + 1
        hist = np.arange(lo + WARM, o - H + 1)  # windows fully realised by the origin, as forecast_from
        y = move[o] / atr[o]
        a = atr[hist]
        hist, a = hist[a > 0], a[a > 0]
        z = move[hist] / a[:, None]
        preds = {}
        qz = np.quantile(z, Q, axis=0, method="nearest")  # (5, H)
        preds["current"] = qz
        preds["no_drift"] = qz - qz[2:3]
        qa = np.quantile(np.abs(z), [0.5, 0.8], axis=0, method="nearest")
        preds["symmetric"] = np.stack([-qa[1], -qa[0], 0 * qa[0], qa[0], qa[1]])
        a_long = tr[lo:o + 1].mean()  # long-run scale over the trailing window: vol mean-reverts across the horizon
        s_hist = np.sqrt(0.5 * a ** 2 + 0.5 * a_long ** 2)
        s_now = np.sqrt(0.5 * atr[o] ** 2 + 0.5 * a_long ** 2)
        qb = np.quantile(move[hist] / s_hist[:, None], Q, axis=0, method="nearest")
        preds["blend"] = (qb - qb[2:3]) * s_now / atr[o]
        if intraday:
            w = slice(lo, o + 1)
            cnt = np.bincount(hb[w], minlength=24)
            prof = np.bincount(hb[w], weights=tr[w], minlength=24) / np.maximum(cnt, 1)
            prof[cnt < 3] = tr[w].mean()  # thin bucket: fall back to the window mean
            p2 = prof ** 2

            def seas(ii):
                f = np.sqrt(np.cumsum(p2[fut[ii]], axis=1) / np.arange(1, H + 1))
                return f / prof[past[ii]].mean(axis=1)[:, None]
            r_hist, r_now = seas(hist), seas(np.array([o]))[0]
            qs = np.quantile(move[hist] / (a[:, None] * r_hist), Q, axis=0, method="nearest")
            preds["seasonal"] = (qs - qs[2:3]) * r_now
            qbs = np.quantile(move[hist] / (s_hist[:, None] * r_hist), Q, axis=0, method="nearest")
            preds["blend_seasonal"] = (qbs - qbs[2:3]) * r_now * s_now / atr[o]
        # the shipped function on the same trailing bars ("current" above replicates the code before this change)
        f = forecast_from(recs[lo:o + 1], [], sec, H)
        preds["live"] = np.array([[(p[f"p{q}"] - c[o]) / atr[o] for p in f["band"]] for q in (10, 25, 50, 75, 90)])
        for name, p in preds.items():
            res.setdefault(name, []).append(score(p, y))
    return {k: np.stack(v) for k, v in res.items()}


def score(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Per origin: [pinball avg over quantiles and k, pinball at k=12, in50 avg, in80 avg, in50@12, in80@12, width80@12]."""
    e = y[None, :] - p
    pin = np.maximum(Q[:, None] * e, (Q[:, None] - 1) * e)  # (5, H)
    in50 = (y >= p[1]) & (y <= p[3])
    in80 = (y >= p[0]) & (y <= p[4])
    return np.array([pin.mean(), pin[:, -1].mean(), in50.mean(), in80.mean(), in50[-1], in80[-1], p[4, -1] - p[0, -1]])


COLS = ["pinball", "pinball_k12", "cov50", "cov80", "cov50_k12", "cov80_k12", "width80_k12"]


def row(s: np.ndarray, base: np.ndarray) -> Dict:
    d = s[:, 0] - base[:, 0]
    return {**{c: round(float(x), 4) for c, x in zip(COLS, s.mean(axis=0))}, "n": int(len(s)),
            "d_vs_current": round(float(d.mean()), 5), "t": round(float(d.mean() / (d.std(ddof=1) / np.sqrt(len(d)) + 1e-12)), 2)}


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    only = os.environ.get("FORECAST_CONE_GROUPS")  # e.g. "gold,fx": run groups in parallel processes
    tag = "_" + "_".join(sys.argv[1:] + ([only.replace(",", "_")] if only else [])) if sys.argv[1:] or only else ""
    per, pooled = {}, {}
    for grp, syms in GROUPS.items():
        if only and grp not in only.split(","):
            continue
        for sym in syms:
            for tf in (sys.argv[1:] or FILES):
                try:
                    df = load(sym, tf)
                except FileNotFoundError:
                    continue
                if len(df) < FX_BARS + 4 * H:
                    continue
                r = evaluate(df, FX_INTERVALS[tf])
                m = len(r["current"]) // 2
                halves = {"design": slice(0, m), "holdout": slice(m, None)}
                per[f"{sym}_{tf}"] = {h: {k: row(v[sl], r["current"][sl]) for k, v in r.items()} for h, sl in halves.items()}
                for name, v in r.items():
                    for h, sl in halves.items():
                        pooled.setdefault((grp, tf, h, name), []).append(v[sl])
                print(sym, tf, len(df), {k: (v["pinball"], v["cov50"], v["cov80"], v["t"])
                                         for k, v in per[f"{sym}_{tf}"]["holdout"].items()}, flush=True)
    table = [{"group": g, "tf": tf, "half": h, "method": name,
              **row(np.concatenate(parts), np.concatenate(pooled[(g, tf, h, "current")]))}
             for (g, tf, h, name), parts in pooled.items()]
    json.dump({"per_series": per, "pooled": table}, open(os.path.join(OUT, f"forecast_cone{tag}.json"), "w"), indent=1)
    df = pd.DataFrame(table)
    df.to_csv(os.path.join(OUT, f"pooled{tag}.csv"), index=False)
    print(df.sort_values(["half", "group", "tf", "pinball"]).to_string(index=False))


if __name__ == "__main__":
    main()
