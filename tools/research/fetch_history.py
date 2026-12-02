"""Fetch real MT5 history month by month into <DATA_ROOT>/<real|research>/<SYM>/<SYM>_<TF>_full.parquet.

XM serves M1 back to at least 2015 on gold and the majors (probe 2026-12-02), far more than the one year on
disk. This downloads it in monthly chunks with a pause between calls so a live engine on the same terminal
keeps priority, converts broker wall-clock times to UTC per bar (DST-aware, jarvis.data.broker_time), and
writes a manifest with provenance MT5_TERMINAL_REAL. The frozen *_5475d files are never touched, so
published results stay reproducible; research opts into *_full via tools.research.data.bars(..., full=True).

    python -m tools.research.fetch_history --tf M1 --symbols XAUUSD,EURUSD --start 2015-01-01
    python -m tools.research.fetch_history --tf M1 --append          # daily: only bars after the last one
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import pandas as pd

from tools.research.data import DATA_ROOT, FOLDERS

LOW_COST = ("EURUSD,GBPUSD,USDJPY,AUDUSD,USDCAD,USDCHF,NZDUSD,XAUUSD,XAGUSD,US500,NAS100,US30,GER40,UK100")
PAUSE_S = 0.3


def out_path(sym: str, tf: str) -> str:
    for sub in FOLDERS:  # next to the symbol's existing history
        if os.path.isdir(os.path.join(DATA_ROOT, sub, sym)):
            return os.path.join(DATA_ROOT, sub, sym, f"{sym}_{tf}_full.parquet")
    return os.path.join(DATA_ROOT, "real", sym, f"{sym}_{tf}_full.parquet")


def fetch(mt5, sym: str, tf: str, start: datetime, end: datetime) -> pd.DataFrame:
    from jarvis.data.broker_time import broker_bar_times_to_utc, broker_utc_offset
    from jarvis.data.mt5_history import _mt5_timeframe, resolve_broker_symbol
    broker = resolve_broker_symbol(sym)
    mt5.symbol_select(broker, True)
    mt5_tf, off = _mt5_timeframe(tf), broker_utc_offset(mt5_module=mt5, symbols=[broker])
    parts, t = [], start
    while t < end:
        t2 = min((t.replace(day=1) + timedelta(days=32)).replace(day=1), end)
        r = mt5.copy_rates_range(broker, mt5_tf, t, t2)
        if r is not None and len(r):
            parts.append(pd.DataFrame(r))
        t = t2
        time.sleep(PAUSE_S)
    if not parts:
        return pd.DataFrame()
    df = pd.concat(parts, ignore_index=True)
    df["time"] = broker_bar_times_to_utc(df["time"], off)
    df = df[~df["time"].duplicated(keep="last")].sort_values("time")
    return df[["time", "open", "high", "low", "close", "tick_volume", "spread", "real_volume"]].reset_index(drop=True)


def write(sym: str, tf: str, df: pd.DataFrame, broker: str) -> str:
    p = out_path(sym, tf)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    df.to_parquet(tmp, index=False)
    os.replace(tmp, p)
    man = {"provenance": "MT5_TERMINAL_REAL", "synthetic": False, "symbol": sym, "broker": broker, "timeframe": tf,
           "rows": int(len(df)), "start": str(df["time"].iloc[0]), "end": str(df["time"].iloc[-1]),
           "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "method": "copy_rates_range monthly chunks; broker wall clock -> UTC per bar (BROKER_TZ)"}
    json.dump(man, open(p.replace(".parquet", ".manifest.json"), "w", encoding="utf-8"), indent=1)
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tf", default="M1")
    ap.add_argument("--symbols", default=LOW_COST)
    ap.add_argument("--start", default="2015-01-01")
    ap.add_argument("--append", action="store_true", help="only fetch bars after each file's last bar")
    a = ap.parse_args(argv)
    import MetaTrader5 as mt5
    from jarvis.data.mt5_history import resolve_broker_symbol
    if not mt5.initialize():  # attach to the running terminal; no login
        print(f"MT5 attach failed: {mt5.last_error()}")
        return 1
    try:
        end = datetime.now(timezone.utc)
        for sym in a.symbols.split(","):
            p = out_path(sym, a.tf)
            old = pd.read_parquet(p) if (a.append and os.path.exists(p)) else None
            start = (old["time"].iloc[-1].to_pydatetime() + timedelta(minutes=1)) if old is not None and len(old) \
                else datetime.fromisoformat(a.start).replace(tzinfo=timezone.utc)
            t0 = time.time()
            new = fetch(mt5, sym, a.tf, start, end)
            df = pd.concat([old, new], ignore_index=True) if old is not None else new
            if df.empty:
                print(f"{sym} {a.tf}: no bars")
                continue
            df = df[~df["time"].duplicated(keep="last")].sort_values("time").reset_index(drop=True)
            write(sym, a.tf, df, resolve_broker_symbol(sym))
            print(f"{sym} {a.tf}: +{len(new)} bars -> {len(df)} ({df['time'].iloc[0]} .. {df['time'].iloc[-1]}) "
                  f"in {time.time() - t0:.0f}s", flush=True)
    finally:
        mt5.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
