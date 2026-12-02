"""Per-symbol data validation for the research history -> reports/DATA_VALIDATION_<date>.md

Checks every M5 (frozen 5475d) and M1 (*_full, when fetched) file under DATA_ROOT:
rows and span, raw zero-spread share (filled later at the median), OHLC consistency, duplicate stamps,
weekday gaps (> 1 h for 24h markets outside 21:00-01:59 broker), the D1 file vs the broker-day M5 high,
and the modal first bar of the week on the broker clock (expected 00:xx-01:xx).

    python -m tools.research.validate_data [--tf M5,M1]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date

import numpy as np
import pandas as pd

from tools.research import data as D

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def check(sym: str, tf: str, full: bool) -> dict:
    p = D.path_of(sym, tf, full)
    man = json.load(open(p.replace(".parquet", ".manifest.json"), encoding="utf-8"))
    raw = pd.read_parquet(p, columns=["time", "open", "high", "low", "close", "spread"])
    raw["time"] = pd.to_datetime(raw["time"], utc=True)
    dup = int(raw["time"].duplicated().sum())
    t = D.broker_clock(pd.DatetimeIndex(raw["time"]))
    o, h, l, c = (raw[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    bad_ohlc = int(np.sum((h < np.maximum(o, c) - 1e-9) | (l > np.minimum(o, c) + 1e-9) | (h < l)))
    step = pd.Timedelta(minutes=1 if tf == "M1" else 5)
    gaps = pd.Series(t[1:] - t[:-1], index=t[1:])
    wk = (gaps.index.weekday < 5) & (gaps.index.hour >= 2) & (gaps.index.hour < 21)
    big = gaps[wk & (gaps > pd.Timedelta(hours=1))]
    # MT5 back-fills coarse (D1/H1) bars where no fine history exists: report when bars are really `tf`
    gap_min = pd.Series(np.r_[np.nan, np.diff(t.values) / np.timedelta64(1, "m")], index=t)  # unit-safe (us or ns)
    med = gap_min.groupby(t.to_period("M")).median()
    fine = med[med <= (1 if tf == "M1" else 5)]
    first_week = pd.Series(t).groupby(t.to_period("W")).min()
    mode_first = first_week.dt.strftime("%H:%M").mode()
    row = {"symbol": sym, "tf": tf + ("_full" if full and "_full" in p else ""), "rows": len(raw),
           "start": str(t[0].date()), "end": str(t[-1].date()),
           "true_res_from": str(fine.index[0]) if len(fine) else "never", "provenance": man.get("provenance"),
           "zero_spread%": round(100 * float((raw["spread"] <= 0).mean()), 1), "dup": dup, "bad_ohlc": bad_ohlc,
           "gaps>1h": len(big), "max_gap_h": round(float(big.max() / pd.Timedelta(hours=1)), 1) if len(big) else 0.0,
           "week_open": mode_first.iloc[0] if len(mode_first) else "-", "d1_match%": "-"}
    if tf == "M5":
        for sub in D.FOLDERS:
            d1p = os.path.join(D.DATA_ROOT, sub, sym, f"{sym}_D1_5475d.parquet")
            if os.path.exists(d1p):
                d1 = pd.read_parquet(d1p, columns=["time", "high"])
                d1.index = D.broker_clock(pd.DatetimeIndex(pd.to_datetime(d1["time"], utc=True))).normalize()
                mh = pd.Series(h, index=t).groupby(t.normalize()).max()
                j = d1["high"].reindex(mh.index).dropna()
                pt = float(D.spec(sym)["point"]) if sym in D.specs() else 0.0
                row["d1_match%"] = round(100 * float((np.abs(j - mh.reindex(j.index)) <= 20 * pt).mean()), 1)
                break
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tf", default="M5,M1")
    a = ap.parse_args(argv)
    rows = []
    for tf in a.tf.split(","):
        full = tf == "M1"
        syms = [s for s in D.available(tf) if not full or os.path.exists(D.path_of(s, tf, True).replace(".parquet", ".manifest.json"))]
        if full:
            syms = [s for s in syms if D.path_of(s, tf, True).endswith("_full.parquet")]
        for s in syms:
            try:
                rows.append(check(s, tf, full))
            except Exception as e:  # noqa: BLE001 - one bad file must not hide the others
                rows.append({"symbol": s, "tf": tf, "error": str(e)[:120]})
            print(rows[-1], flush=True)
    df = pd.DataFrame(rows)
    out = os.path.join(REPO, "reports", f"DATA_VALIDATION_{date.today().isoformat()}.md")
    flags = df[(df.get("dup", 0) > 0) | (df.get("bad_ohlc", 0) > 0) | df.get("error", pd.Series(dtype=str)).notna()] \
        if "error" in df else df[(df["dup"] > 0) | (df["bad_ohlc"] > 0)]
    with open(out, "w", encoding="utf-8") as f:
        f.write(f"# Research data validation ({date.today().isoformat()})\n\n")
        f.write(f"Source: `{D.DATA_ROOT}`. Tool: `python -m tools.research.validate_data`.\n\n")
        f.write("Zero spreads are filled with the symbol's median relative spread before any backtest (only ever "
                "raises cost). `true_res_from`: the first month whose median bar spacing is really the file's "
                "timeframe; before it MT5 back-filled daily/hourly bars (intraday rules cannot trade there). "
                "`gaps>1h`: weekday gaps between 02:00 and 21:00 broker. `week_open`: modal first bar "
                "of the week on the broker clock. `d1_match%`: D1-file high equals the broker-day M5 high.\n\n")
        f.write(f"**Files needing attention:** {len(flags)} of {len(df)}.\n\n")
        cols = list(df.columns)
        f.write("| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n")
        for _, r in df.iterrows():
            f.write("| " + " | ".join("" if pd.isna(r[c]) else str(r[c]) for c in cols) + " |\n")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
