"""Pre-registered intraday edge study (reports/INTRADAY_EDGE_PREREG_2026-12-01.md).

S1 opening-range breakout on indices, S2 London 4pm fix reversal on USD pairs, S3 crypto 08:00 UTC
session reversal. Real MT5 M5 bars only, net of the real per-bar spread + 0.5 pip slippage.

    python tools/intraday_edge_study.py [--data data/market/real] [--holdout-start 2025-12-01]
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import sys
from collections import defaultdict
from datetime import time as dtime, timedelta
from typing import Dict, List, Optional

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from jarvis.data.symbol_registry import resolve  # noqa: E402

SLIPPAGE_PIPS = 0.5
COST_MULT = 1.0  # what-if only (--cost-mult); acceptance is judged at 1.0, the real XM spread
ORB = {"NAS100": ("America/New_York", dtime(9, 30), dtime(16, 0)), "US30": ("America/New_York", dtime(9, 30), dtime(16, 0)),
       "GER40": ("Europe/Berlin", dtime(9, 0), dtime(17, 30)), "UK100": ("Europe/London", dtime(8, 0), dtime(16, 30))}
FIX_PAIRS = ["EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDCAD", "USDCHF", "USDJPY"]
CRYPTO = ["BTCUSD", "ETHUSD", "SOLUSD"]


def trade_cost(direction: int, entry_spread: float, exit_spread: float, pip: float) -> float:
    """Price cost of one round trip on bid bars: a long buys at the ask, a short buys back at the ask."""
    return COST_MULT * ((entry_spread if direction > 0 else exit_spread) + SLIPPAGE_PIPS * pip)


def load(sym: str, data_dir: str) -> Optional[pd.DataFrame]:
    files = sorted(glob.glob(os.path.join(data_dir, sym, f"{sym}_M5_*d.parquet")),
                   key=lambda p: int(p.rsplit("_", 1)[1][:-9]))
    if not files:
        return None
    man = files[-1].replace(".parquet", ".manifest.json")
    if not os.path.exists(man) or json.load(open(man, encoding="utf-8")).get("synthetic", True):
        raise SystemExit(f"{sym}: no manifest proving real MT5 data")
    df = pd.read_parquet(files[-1])
    df["time"] = pd.to_datetime(df["time"], utc=True)
    from tools.strategy_lab import fill_missing_spread      # XM history has years of spread = 0
    point = 10.0 ** (-int(resolve(sym).digits))
    df = fill_missing_spread(df, point)
    df["spread_px"] = df["spread"].astype(float) * point
    return df.set_index("time").sort_index()


def _at(df: pd.DataFrame, ts: pd.Timestamp):
    try:
        return df.loc[ts.tz_convert("UTC")]
    except KeyError:
        return None


def s1_orb(sym: str, df: pd.DataFrame) -> List[dict]:
    tz, t_open, t_close = ORB[sym]
    pip = resolve(sym).pip_size
    local = df.tz_convert(tz)
    out = []
    for day, bars in local.groupby(local.index.date):
        o = pd.Timestamp.combine(day, t_open).tz_localize(tz)
        c = pd.Timestamp.combine(day, t_close).tz_localize(tz)
        if o not in bars.index or o + timedelta(minutes=5) not in bars.index:
            continue
        b0, b1 = bars.loc[o], bars.loc[o + timedelta(minutes=5)]
        d = 1 if b0["close"] > b0["open"] else -1 if b0["close"] < b0["open"] else 0
        entry, stop = float(b1["open"]), float(b0["low"] if d > 0 else b0["high"])
        risk = (entry - stop) * d
        if d == 0 or risk <= 0:
            continue
        path = bars[(bars.index >= o + timedelta(minutes=5)) & (bars.index < c)]
        exit_px, exit_spread = float(path["close"].iloc[-1]), float(path["spread_px"].iloc[-1])
        for _, b in path.iterrows():
            if (d > 0 and b["low"] <= stop) or (d < 0 and b["high"] >= stop):
                exit_px = min(stop, float(b["open"])) if d > 0 else max(stop, float(b["open"]))
                exit_spread = float(b["spread_px"])
                break
        gross = d * (exit_px - entry)
        net = gross - trade_cost(d, float(b1["spread_px"]), exit_spread, pip)
        out.append({"sym": sym, "date": str(day), "gross_bp": gross / entry * 1e4, "net_bp": net / entry * 1e4,
                    "net_r": net / risk})
    return out


def s2_fix(sym: str, df: pd.DataFrame) -> List[dict]:
    pip, usd_base = resolve(sym).pip_size, sym.startswith("USD")
    out = []
    for day in sorted(set(df.tz_convert("Europe/London").index.date)):
        p10 = _at(df, pd.Timestamp.combine(day, dtime(10, 0)).tz_localize("Europe/London"))
        p16 = _at(df, pd.Timestamp.combine(day, dtime(16, 0)).tz_localize("Europe/London"))
        px = _at(df, pd.Timestamp.combine(day, dtime(16, 0)).tz_localize("America/New_York"))
        if p10 is None or p16 is None or px is None:
            continue
        usd_move = (float(p16["open"]) - float(p10["open"])) * (1 if usd_base else -1)
        if usd_move == 0:
            continue
        d = -int(math.copysign(1, usd_move)) * (1 if usd_base else -1)     # trade the USD reversal
        entry, exit_px = float(p16["open"]), float(px["open"])
        gross = d * (exit_px - entry)
        net = gross - trade_cost(d, float(p16["spread_px"]), float(px["spread_px"]), pip)
        out.append({"sym": sym, "date": str(day), "gross_bp": gross / entry * 1e4, "net_bp": net / entry * 1e4})
    return out


def s3_crypto(sym: str, df: pd.DataFrame) -> List[dict]:
    pip = resolve(sym).pip_size
    out = []
    for day in sorted(set(df.index.date)):
        p_prev = _at(df, pd.Timestamp.combine(day - timedelta(days=1), dtime(20, 0)).tz_localize("UTC"))
        p8 = _at(df, pd.Timestamp.combine(day, dtime(8, 0)).tz_localize("UTC"))
        p20 = _at(df, pd.Timestamp.combine(day, dtime(20, 0)).tz_localize("UTC"))
        if p_prev is None or p8 is None or p20 is None:
            continue
        night = float(p8["open"]) - float(p_prev["open"])
        if night == 0:
            continue
        d = -int(math.copysign(1, night))
        entry, exit_px = float(p8["open"]), float(p20["open"])
        gross = d * (exit_px - entry)
        net = gross - trade_cost(d, float(p8["spread_px"]), float(p20["spread_px"]), pip)
        out.append({"sym": sym, "date": str(day), "gross_bp": gross / entry * 1e4, "net_bp": net / entry * 1e4})
    return out


def stats(x: List[float]) -> Dict[str, float]:
    n = len(x)
    if n < 2:
        return {"n": n, "mean": sum(x) / n if n else 0.0, "t": 0.0}
    m = sum(x) / n
    sd = math.sqrt(sum((v - m) ** 2 for v in x) / (n - 1)) or 1e-12
    return {"n": n, "mean": m, "t": m / (sd / math.sqrt(n))}


def verdict(rows: List[dict], holdout_start: str) -> Dict[str, object]:
    tr = [r["net_bp"] for r in rows if r["date"] < holdout_start]
    ho = [r["net_bp"] for r in rows if r["date"] >= holdout_start]
    years = defaultdict(list)
    for r in rows:
        years[r["date"][:4]].append(r["net_bp"])
    pos_years = sum(1 for v in years.values() if sum(v) > 0)
    s_tr, s_ho = stats(tr), stats(ho)
    ok = s_tr["mean"] > 0 and s_tr["t"] >= 2.0 and s_ho["mean"] > 0 and pos_years >= 0.6 * len(years)
    return {"train": s_tr, "holdout": s_ho, "gross_train": stats([r["gross_bp"] for r in rows if r["date"] < holdout_start]),
            "years_positive": f"{pos_years}/{len(years)}", "ACCEPT": ok}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=os.path.join(REPO, "data", "market", "real"))
    ap.add_argument("--holdout-start", default="2025-12-01")
    ap.add_argument("--cost-mult", type=float, default=1.0, help="what-if: scale every cost (lower-cost account)")
    ap.add_argument("--only", default="", help="comma list of studies, e.g. S1_ORB")
    a = ap.parse_args(argv)
    global COST_MULT
    COST_MULT = a.cost_mult
    studies = {"S1_ORB": (list(ORB), s1_orb), "S2_FIX": (FIX_PAIRS, s2_fix), "S3_CRYPTO": (CRYPTO, s3_crypto)}
    for name, (syms, fn) in studies.items():
        if a.only and name not in a.only.split(","):
            continue
        rows, spans = [], {}
        for sym in syms:
            df = load(sym, a.data)
            if df is None:
                print(f"{name} {sym}: no M5 data")
                continue
            spans[sym] = f"{df.index[0].date()}..{df.index[-1].date()}"
            r = fn(sym, df)
            rows += r
            v = verdict(r, a.holdout_start)
            print(f"{name} {sym:7s} {spans[sym]}  train n={v['train']['n']:4d} net={v['train']['mean']:+7.2f}bp "
                  f"t={v['train']['t']:+5.2f} gross={v['gross_train']['mean']:+7.2f}bp | holdout n={v['holdout']['n']:4d} "
                  f"net={v['holdout']['mean']:+7.2f}bp t={v['holdout']['t']:+5.2f} | yrs+ {v['years_positive']}")
        if name == "S1_ORB":
            r_tr = stats([r["net_r"] for r in rows if r["date"] < a.holdout_start])
            r_ho = stats([r["net_r"] for r in rows if r["date"] >= a.holdout_start])
            print(f"{name} in R: train {r_tr['mean']:+.3f}R t={r_tr['t']:+.2f} | holdout {r_ho['mean']:+.3f}R t={r_ho['t']:+.2f}")
        print(f"== {name} BOOK: {json.dumps(verdict(rows, a.holdout_start), default=str)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
