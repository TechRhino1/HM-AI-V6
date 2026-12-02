"""Carry + trend study (reports/CARRY_TREND_PREREG_2026-12-01.md).

Every XM Ultra Low FX pair and metal with a positive-swap side: hold that side, rebalanced weekly, only while
the 252-day trend agrees. Real D1 bars from data/market/research, cost and swap model of tools/strategy_lab.

    python tools/carry_trend_study.py [--fetch]
"""
from __future__ import annotations

import glob
import json
import math
import os
import sys
from typing import Dict, Tuple

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from tools import strategy_lab as lab  # noqa: E402
from tools.fresh_universe_test import RESEARCH, pip_of, snapshot_specs  # noqa: E402

RESULTS = os.path.join(REPO, "reports", "carry_trend_results.json")
LOOKBACK, VOL_WIN, VOL_TARGET, CAP = 252, 126, 0.10, 5.0
LAST_12M = pd.Timestamp("2025-12-01")
MIN_YEARS = 3.0


def carry_side(spec: Dict) -> int:
    sl, ss = float(spec["swap_long"]), float(spec["swap_short"])
    if sl > 0 and sl >= ss:
        return 1
    if ss > 0 and ss > sl:
        return -1
    return 0


def positions(close: pd.Series, side: int, week_key: pd.Series) -> np.ndarray:
    """Carry side while the 252-bar trend agrees, set on each week's last bar and held (no look-ahead)."""
    trend = np.sign(close / close.shift(LOOKBACK) - 1.0).fillna(0.0)
    target = np.where(trend == side, float(side), 0.0)
    last_of_week = (week_key != week_key.shift(-1)).to_numpy(copy=True)   # pandas CoW hands back a read-only view
    last_of_week[-1] = False                                    # the current week is not over
    return pd.Series(np.where(last_of_week, target, np.nan)).ffill().fillna(0.0).to_numpy()


def d1_files() -> Dict[str, Tuple[str, str]]:
    """broker name -> (folder, parquet) for every fetched D1 research series."""
    out = {}
    for man in glob.glob(os.path.join(RESEARCH, "*", "*_D1_5475d.manifest.json")):
        m = json.load(open(man, encoding="utf-8"))
        if m.get("provenance") == "MT5_TERMINAL_REAL" and not m.get("synthetic"):
            out[m["broker_symbol"]] = (os.path.basename(os.path.dirname(man)), man.replace(".manifest.json", ".parquet"))
    return out


def fetch() -> None:
    """Deepest real D1 history for the pre-registered universe into RESEARCH (provenance-checked by the fetcher)."""
    import MetaTrader5 as mt5
    from jarvis.data.broker_symbols import ensure_mt5_terminal
    from jarvis.data.mt5_history import MT5HistoryFetcher
    if not (ensure_mt5_terminal(mt5) or mt5.initialize()):
        raise SystemExit("MT5 terminal unavailable: bars must come from the broker")
    names = [s.name for s in mt5.symbols_get() if s.path.startswith("Forex\\Standard Ultra Low\\")]
    names += ["GOLD.i#", "SILVER.i#", "XPTUSD.i#", "XPDUSD.i#"]
    have = set(d1_files())
    with MT5HistoryFetcher(cache_root=RESEARCH) as f:
        for n in (n for n in names if n not in have):
            for attempt in (1, 2):
                try:
                    m = f.fetch_and_cache(n, days=5475, timeframe="D1")
                    print(f"  {n:12s} {m['rows']} bars {m['start'][:10]} -> {m['end'][:10]}")
                    break
                except Exception as e:                             # too short / no history: reported, not traded
                    if attempt == 1:                               # a dropped IPC link never recovers on its own
                        mt5.shutdown()
                        mt5.initialize()
                        continue
                    print(f"  {n:12s} NOT FETCHED: {e}")


def load_d1(path: str, point: float) -> pd.DataFrame:
    df = pd.read_parquet(path, columns=["time", "open", "high", "low", "close", "spread"])
    df["time"] = pd.to_datetime(df["time"], utc=True)
    df = lab.fill_missing_spread(df.set_index("time").sort_index(), point)
    df.index = lab.broker_clock(df.index).normalize()           # one bar per broker day
    return df[~df.index.duplicated(keep="last")]


def symbol_series(name: str, path: str, spec: Dict) -> Dict[str, pd.Series]:
    b = load_d1(path, float(spec["point"]))
    side = carry_side(spec)
    iso = b.index.isocalendar()
    pos = positions(b["close"], side, pd.Series(iso["year"].to_numpy() * 100 + iso["week"].to_numpy()))
    half = dict(spec, swap_long=spec["swap_long"] / 2 if spec["swap_long"] > 0 else spec["swap_long"],
                swap_short=spec["swap_short"] / 2 if spec["swap_short"] > 0 else spec["swap_short"])
    noswap = dict(spec, swap_long=0.0, swap_short=0.0)
    pip = pip_of(spec)
    full = lab.net_daily(b, pos, spec, pip)
    vol = b["close"].pct_change().rolling(VOL_WIN, min_periods=60).std().shift(1) * math.sqrt(252)
    scale = (VOL_TARGET / vol).clip(upper=CAP).reindex(full.index).fillna(0.0)
    return {"full": full * scale, "half_swap": lab.net_daily(b, pos, half, pip) * scale,
            "price": lab.net_daily(b, pos, noswap, pip) * scale, "unscaled": full,
            "in_market": pd.Series(np.abs(pos), index=b.index)}


def stats(x: pd.Series) -> Dict:
    return {"ann_pct": round(float(x.mean()) * 252 * 100, 2),
            "sharpe": round(float(x.mean() / x.std() * math.sqrt(252)), 2) if x.std() > 0 else 0.0,
            "t": round(lab.tstat(x), 2)}


def main() -> int:
    if "--fetch" in sys.argv:
        fetch()
    files = d1_files()
    specs = snapshot_specs(sorted(files))
    per, cols = {}, {k: {} for k in ("full", "half_swap", "price")}
    for name, (folder, path) in sorted(files.items()):
        spec = specs.get(name)
        if spec is None or carry_side(spec) == 0:
            continue
        s = symbol_series(name, path, spec)
        yrs = (s["full"].index[-1] - s["full"].index[0]).days / 365.25
        if yrs < MIN_YEARS:
            per[name] = f"dropped: {yrs:.1f} years"
            continue
        for k in cols:
            cols[k][name] = s[k]
        u = s["unscaled"]
        per[name] = {"side": "long" if carry_side(spec) > 0 else "short", "years": round(yrs, 1),
                     "in_market_pct": round(float(s["in_market"].mean()) * 100, 1),
                     "net_pct_unit": round(float(u.sum()) * 100, 2), "t": round(lab.tstat(u), 2),
                     "last12m_pct_unit": round(float(u[u.index >= LAST_12M].sum()) * 100, 2)}
    books = {k: pd.DataFrame(v).sort_index().mean(axis=1, skipna=True).fillna(0.0) for k, v in cols.items()}
    bk = books["full"]
    yrs = bk.groupby(bk.index.year).sum()
    traded = [n for n, p in per.items() if isinstance(p, dict)]
    pos_syms = sum(1 for n in traded if per[n]["net_pct_unit"] > 0)
    last = float(bk[bk.index >= LAST_12M].sum())
    checks = {"t>=2": bool(bk.mean() > 0 and lab.tstat(bk) >= 2.0),
              "years+>=60%": bool((yrs > 0).sum() >= 0.6 * len(yrs)),
              "last12m>0": last > 0,
              "half_swap_t>=1": bool(lab.tstat(books["half_swap"]) >= 1.0),
              "symbols+>=55%": pos_syms >= 0.55 * len(traded)}
    out = {"book": stats(bk), "book_half_swap": stats(books["half_swap"]), "book_price_only": stats(books["price"]),
           "years_positive": f"{int((yrs > 0).sum())}/{len(yrs)}", "last12m_pct": round(last * 100, 2),
           "symbols_positive": f"{pos_syms}/{len(traded)}", "by_year_pct": {int(k): round(float(v) * 100, 2) for k, v in yrs.items()},
           "checks": checks, "ACCEPT": all(checks.values()), "per_symbol": per}
    for n, p in per.items():
        print(f"  {n:12s} {p}")
    print(json.dumps({k: v for k, v in out.items() if k != "per_symbol"}, indent=1))
    json.dump(out, open(RESULTS, "w", encoding="utf-8"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
