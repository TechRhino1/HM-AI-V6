"""Real XM MT5 bars and broker specs for research.

The 15-year M5 and 1-year M1 histories live outside this checkout (set HM_MARKET_DATA to override):
<root>/real/<SYM>/<SYM>_<TF>_<days>d.parquet and <root>/research/..., each with a manifest whose provenance
must be MT5_TERMINAL_REAL. Bars come back on the broker clock (New York + 7 h: the broker day starts at the
17:00 New York rollover), naive, with zero spreads filled from the symbol's median relative spread.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Dict, List

import pandas as pd

DATA_ROOT = os.environ.get("HM_MARKET_DATA", r"D:\HM_V5.0\HM_scalp_impl\data\market")
FOLDERS = ("real", "research")
DAYS = {"M1": ("365d", "183d"), "M5": ("5475d",), "D1": ("5475d",)}
# research-folder specs are keyed by the broker name; the bars by the canonical folder name
_FOLDER_OF = {"US500Cash#": "US500", "OILCash#": "WTI"}


def folder_of(broker_name: str) -> str:
    return _FOLDER_OF.get(broker_name, broker_name.replace("#", "").upper())


def broker_clock(idx_utc: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return (idx_utc.tz_convert("America/New_York") + pd.Timedelta(hours=7)).tz_localize(None)


@lru_cache(maxsize=1)
def specs() -> Dict[str, Dict]:
    """Broker specs (snapshotted from the live terminal) keyed by canonical symbol; real/ wins over research/."""
    out: Dict[str, Dict] = {}
    for sub, name in (("research", "broker_specs_fresh.json"), ("real", "broker_specs.json")):
        p = os.path.join(DATA_ROOT, sub, name)
        if os.path.exists(p):
            for k, v in json.load(open(p, encoding="utf-8"))["symbols"].items():
                out[folder_of(k)] = dict(v)
    for v in out.values():
        v["pip"] = v["point"] * 10 if int(v["digits"]) in (3, 5) else v["point"]
    return out


def spec(sym: str) -> Dict:
    s = specs().get(sym)
    if s is None:
        raise KeyError(f"{sym}: no broker spec under {DATA_ROOT}")
    return s


def path_of(sym: str, tf: str, full: bool = False) -> str:
    """full=True: the multi-year *_full file written by tools.research.fetch_history (falls back to frozen)."""
    for sub in FOLDERS:
        for days in (("full",) if full else ()) + DAYS[tf]:
            p = os.path.join(DATA_ROOT, sub, sym, f"{sym}_{tf}_{days}.parquet")
            if os.path.exists(p):
                return p
    raise FileNotFoundError(f"{sym} {tf}: no history under {DATA_ROOT}")


def available(tf: str) -> List[str]:
    out = set()
    for sub in FOLDERS:
        root = os.path.join(DATA_ROOT, sub)
        if os.path.isdir(root):
            for sym in os.listdir(root):
                try:
                    path_of(sym, tf)
                    out.add(sym)
                except FileNotFoundError:
                    pass
    return sorted(out)


def fill_missing_spread(df: pd.DataFrame, point: float) -> pd.DataFrame:
    """XM records spread = 0 for years on many symbols; those bars were never free. Fill them with the
    symbol's median recorded spread as a fraction of price (only ever raises cost)."""
    sp = df["spread"].astype(float)
    known = sp > 0
    if known.all() or not known.any():
        return df
    rel = float((sp[known] * point / df["close"][known]).median())
    out = df.copy()
    out["spread"] = sp
    out.loc[~known, "spread"] = rel * df["close"][~known] / point
    return out


def bars(sym: str, tf: str = "M5", full: bool = False) -> pd.DataFrame:
    """Real bars on the broker clock. D1 is built from M5 by broker day (one clock for every timeframe)."""
    if tf == "D1":
        return resample(bars(sym, "M5", full), "1D")
    p = path_of(sym, tf, full)
    man = json.load(open(p.replace(".parquet", ".manifest.json"), encoding="utf-8"))
    if man.get("provenance") != "MT5_TERMINAL_REAL" or man.get("synthetic"):
        raise ValueError(f"{sym} {tf}: not real MT5 bars ({man.get('provenance')})")
    df = pd.read_parquet(p, columns=["time", "open", "high", "low", "close", "spread"])
    df["time"] = pd.to_datetime(df["time"], utc=True)
    df = df.set_index("time").sort_index()
    df = df[~df.index.duplicated(keep="last")]
    df = fill_missing_spread(df, float(spec(sym)["point"]))
    df.index = broker_clock(df.index)
    return df


def resample(b: pd.DataFrame, rule: str) -> pd.DataFrame:
    """OHLC on the broker clock; the spread is the bucket's first recorded spread (what a fill at the open pays)."""
    return b.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "spread": "first"}).dropna(subset=["open"])
