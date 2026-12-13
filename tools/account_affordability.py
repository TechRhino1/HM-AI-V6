"""What a given balance can trade: minimum-lot risk per symbol and style, from live broker specs.

For each symbol and style it takes the median stop distance of the engine's own 365-day candidates
(data/signals), prices one broker-minimum lot at that stop with the account's live MT5 symbol_info,
and compares it with the executor's ceiling (jarvis.risk.account_tier.min_lot_risk_cap).
"Needs" is the balance at which that minimum lot fits the ceiling.

    python -m tools.account_affordability --balance 100
    python -m tools.account_affordability --balance 100 --balance 422
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from jarvis.data.broker_symbols import resolve_broker_symbol  # noqa: E402
from jarvis.risk.account_tier import min_lot_fit  # noqa: E402

SIGNAL_DIR = os.path.join(REPO, "data", "signals")
STYLE_TF = (("SCALP", "M5"), ("DAY_TRADING", "M15"), ("SWING", "H1"), ("H4_SWING", "H4"))
SYMBOLS = ("AUDUSD BTCUSD ETHUSD EURUSD GBPUSD GER40 NAS100 NZDUSD SOLUSD UK100 US30 USDCAD USDCHF USDJPY "
           "XAGUSD XAUUSD").split()


def median_stop(symbol: str, tf: str) -> float:
    p = os.path.join(SIGNAL_DIR, f"{symbol}_{tf}_365d_candidates.parquet")
    if not os.path.exists(p):
        return float("nan")
    c = pd.read_parquet(p, columns=["fill", "sl"])
    return float(np.median(np.abs(c["fill"] - c["sl"])))


def table(mt5, balances):
    rows = []
    for sym in SYMBOLS:
        name = resolve_broker_symbol(sym, mt5_module=mt5) or sym
        info = mt5.symbol_info(name)
        if info is None or not info.trade_tick_size:
            continue
        usd_per_price = info.trade_tick_value / info.trade_tick_size
        for style, tf in STYLE_TF:
            stop = median_stop(sym, tf)
            if not np.isfinite(stop):
                continue
            fit = {b: min_lot_fit(b, sym, style, stop, info.volume_min, usd_per_price) for b in balances}
            first = fit[balances[0]]
            row = {"symbol": sym, "broker": name, "style": style, "min_lot": info.volume_min,
                   "risk_usd": first["risk_usd"], "needs_usd": first["needs_usd"]}
            for b in balances:
                row[f"fits_{b:g}"] = fit[b]["fits"]
            rows.append(row)
    return pd.DataFrame(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--balance", type=float, action="append", help="account balance in USD (repeatable)")
    a = ap.parse_args(argv)
    balances = a.balance or [100.0]
    import MetaTrader5 as mt5
    if not mt5.initialize():
        print("MT5 terminal not available")
        return 1
    df = table(mt5, balances)
    with pd.option_context("display.width", 200, "display.max_rows", 200):
        print(df.sort_values("needs_usd").to_string(index=False))
    for b in balances:
        ok = df[df[f"fits_{b:g}"]]
        print(f"\n${b:g}: {len(ok)} of {len(df)} symbol/style pairs fit the minimum-lot ceiling"
              + (": " + ", ".join(f"{r.symbol} {r.style}" for r in ok.itertuples()) if len(ok) else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
