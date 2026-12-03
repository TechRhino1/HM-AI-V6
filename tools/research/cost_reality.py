"""What this account REALLY pays, per symbol, from its MT5 deal history -> research_out/cost_reality/.

Two separate files, never merged:
  <server>_<login>_measured.json  swap / commission / fee actually charged on THIS account over the observed
                                  period (position-nights, totals, sample limits). Zero swap over >= 10
                                  position-nights is reported as zero FOR THAT SAMPLE ONLY - not a promise.
  <server>_<login>_spec_<date>.json  the broker's current symbol specification (swap mode/rates, contract,
                                  tick size/value, rollover day), as MT5 reported it at snapshot time.

Also: modelled-at-spec vs actual swap, commission per lot per side (and minimum charge), measured slippage of
pending-order fills (market-order requested prices are not recorded, so their slippage is unmeasurable), and
--check: order_calc_profit vs tick-value maths vs the symbol registry per symbol (> 1% mismatch is flagged).

Positions are rebuilt from position_id (entry, partial and final closes, commission, fee, swap together);
a partial close is never a separate trade. Nights = broker-date rollovers crossed (deal times are broker
time); Saturday/Sunday dates count only for symbols that roll every day (crypto, rollover3days = 7).

    python -m tools.research.cost_reality [--snapshot D:\\HM_V5.0\\research_copies\\2026-12-03] [--check]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from typing import Dict

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(REPO, "research_out", "cost_reality")
SNAP = r"D:\HM_V5.0\research_copies\2026-12-03"
MIN_NIGHTS = 10


def positions(deals: pd.DataFrame) -> pd.DataFrame:
    """One row per MT5 position: lifecycle totals. Deal 'time' is broker time (epoch seconds)."""
    d = deals[(deals["position_id"] > 0) & (deals["symbol"] != "")]
    g = d.groupby("position_id")
    ins = d[d["entry"] == 0].groupby("position_id")
    out = pd.DataFrame({
        "symbol": g["symbol"].first(), "magic": g["magic"].max(),
        "t_open": g["time"].min(), "t_close": g["time"].max(),
        "volume": ins["volume"].sum(), "side": ins["type"].first(),
        "profit": g["profit"].sum(), "commission": g["commission"].sum(),
        "fee": g["fee"].sum(), "swap": g["swap"].sum(),
        "closed": g["entry"].apply(lambda e: bool((e.isin([1, 3])).any())),
    })
    out["net"] = out[["profit", "commission", "fee", "swap"]].sum(axis=1)
    return out.dropna(subset=["volume"])


def nights(t_open: float, t_close: float, daily: bool, triple_weekday: int) -> tuple:
    """(rollovers crossed, swap-days incl. the triple day) between two broker-time epochs."""
    d0 = dt.datetime.fromtimestamp(t_open, dt.timezone.utc).date()
    d1 = dt.datetime.fromtimestamp(t_close, dt.timezone.utc).date()
    n = days = 0
    d = d0
    while d < d1:  # the rollover at the end of broker date d
        if daily or d.weekday() < 5:
            n += 1
            days += 3 if (not daily and d.weekday() == triple_weekday) else 1
        d += dt.timedelta(days=1)
    return n, days


def spec_swap_ccy(sp: Dict, side: int, lots: float, swap_days: int) -> float:
    """Swap the CURRENT spec would charge (account ccy, approximate for non-USD margin currencies)."""
    rate = sp["swap_long"] if side == 0 else sp["swap_short"]
    mode = int(sp["swap_mode"])
    if mode == 0:
        return 0.0
    if mode == 1:
        return rate * sp["trade_tick_value"] / sp["trade_tick_size"] * sp["point"] * lots * swap_days
    if mode in (2, 3, 4):
        return rate * lots * swap_days
    return float("nan")


def legacy_swap_ccy(sp: Dict, side: int, lots: float, swap_days: int) -> float:
    """What the old research harnesses charged: mode 0 treated as points (kept only for the before/after)."""
    if int(sp["swap_mode"]) != 0:
        return spec_swap_ccy(sp, side, lots, swap_days)
    rate = sp["swap_long"] if side == 0 else sp["swap_short"]
    return rate * sp["trade_tick_value"] / sp["trade_tick_size"] * sp["point"] * lots * swap_days


def measured(deals: pd.DataFrame, orders: pd.DataFrame, specs: Dict) -> Dict:
    pos = positions(deals)
    pos = pos[pos["closed"]]
    rows = {}
    for sym, g in pos.groupby("symbol"):
        sp = specs.get(sym)
        daily = bool(sp and int(sp.get("swap_rollover3days", 3)) == 7)
        triple = (int(sp["swap_rollover3days"]) - 1) % 7 if sp and not daily else 2
        nn = [nights(a, b, daily, triple) for a, b in zip(g["t_open"], g["t_close"])]
        n_nights = int(sum(x[0] for x in nn))
        lot_nights = float(sum(x[0] * v for x, v in zip(nn, g["volume"])))
        trip = list(zip(g["side"], g["volume"], nn))
        model = float(sum(spec_swap_ccy(sp, int(s), float(v), x[1]) for s, v, x in trip)) if sp else None
        legacy = float(sum(legacy_swap_ccy(sp, int(s), float(v), x[1]) for s, v, x in trip)) if sp else None
        sym_deals = deals[deals["symbol"] == sym]
        comm = sym_deals.loc[sym_deals["commission"] != 0]
        rows[sym] = {
            "positions": int(len(g)), "positions_held_overnight": int(sum(1 for x in nn if x[0] > 0)),
            "position_nights": n_nights, "lot_nights": round(lot_nights, 4),
            "swap_total": round(float(g["swap"].sum()), 2),
            "swap_at_current_spec": None if model is None else round(model, 2),
            "swap_old_research_model": None if legacy is None else round(legacy, 2),
            "measured_swap_zero": bool(n_nights >= MIN_NIGHTS and float(g["swap"].abs().sum()) == 0.0),
            "commission_total": round(float(g["commission"].sum()), 2),
            "commission_per_lot_side": (round(float((comm["commission"].abs() / comm["volume"]).median()), 4)
                                        if len(comm) else 0.0),
            "commission_min_charge": round(float(comm["commission"].abs().min()), 2) if len(comm) else 0.0,
            "fee_total": round(float(g["fee"].sum()), 2),
            "period": [str(pd.to_datetime(g["t_open"].min(), unit="s")), str(pd.to_datetime(g["t_close"].max(), unit="s"))],
            "sample_limits": ("one account, one period; zero here does not mean zero in future or on another account"
                              + ("" if n_nights >= MIN_NIGHTS else f"; < {MIN_NIGHTS} position-nights: inconclusive")),
        }
    # pending-order fill slippage (+ = adverse), in price units and account ccy at the spec tick value
    m = deals[deals["entry"] == 0].merge(orders[["ticket", "price_open", "type"]], left_on="order",
                                         right_on="ticket", suffixes=("", "_ord"))
    m = m[m["price_open"] > 0]
    slip = {}
    for sym, g in m.groupby("symbol"):
        sgn = np.where(g["type"] == 0, 1.0, -1.0)
        px = (g["price"] - g["price_open"]).to_numpy() * sgn
        sp = specs.get(sym)
        ccy = px / sp["trade_tick_size"] * sp["trade_tick_value"] * g["volume"].to_numpy() if sp else px * np.nan
        slip[sym] = {"n": int(len(g)), "median_px": float(np.median(px)), "mean_px": float(np.mean(px)),
                     "adverse_share": float((px > 0).mean()), "mean_ccy": float(np.nanmean(ccy))}
    n_market = int((orders["type"].isin([0, 1]) & (orders["price_open"] <= 0)).sum())
    return {"by_symbol": rows, "pending_fill_slippage": slip,
            "market_order_slippage": f"unmeasurable: {n_market} market orders carry no requested price"}


def check_units(specs: Dict) -> Dict:
    """order_calc_profit (truth) vs tick-value maths vs the registry's pip value, for 1 lot over 100 ticks."""
    import MetaTrader5 as mt5
    from jarvis.data.symbol_registry import get_dollar_risk_per_price_unit, is_registered

    if not mt5.initialize():
        raise SystemExit(f"MT5 not available: {mt5.last_error()}")
    out = {}
    try:
        for sym, sp in specs.items():
            tick = mt5.symbol_info_tick(sym)
            if not sp.get("trade_tick_size") or tick is None or not tick.bid:
                continue
            move = 100 * sp["trade_tick_size"]
            truth = mt5.order_calc_profit(mt5.ORDER_TYPE_BUY, sym, 1.0, tick.bid, tick.bid + move)
            tv = 100 * mt5.symbol_info(sym).trade_tick_value
            row = {"order_calc_profit": truth, "tick_value_maths": tv}
            # the registry's own $/price-unit (what performance.net_r_multiple uses), no live symbol_info
            row["registry"] = move * get_dollar_risk_per_price_unit(sym, None) if is_registered(sym) else None
            for k in ("tick_value_maths", "registry"):
                v = row.get(k)
                row[k + "_err_pct"] = None if (v is None or not truth) else round(100 * (v - truth) / truth, 2)
            row["flag"] = any(abs(row[k]) > 1.0 for k in ("tick_value_maths_err_pct", "registry_err_pct")
                              if row.get(k) is not None)
            out[sym] = row
    finally:
        mt5.shutdown()
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--snapshot", default=SNAP)
    ap.add_argument("--check", action="store_true", help="also cross-check money maths against live MT5")
    a = ap.parse_args(argv)
    deals = pd.read_parquet(os.path.join(a.snapshot, "mt5_deals.parquet"))
    orders = pd.read_parquet(os.path.join(a.snapshot, "mt5_orders.parquet"))
    snap = json.load(open(os.path.join(a.snapshot, "mt5_specs.json"), encoding="utf-8"))
    acct, specs = snap["account"], snap["specs"]
    tag = f"{acct['server'].replace(' ', '_')}_{acct['login']}"
    os.makedirs(OUT, exist_ok=True)
    meas = dict(measured(deals, orders, specs), account=acct, snapshot=a.snapshot,
                note="historical charges on this account only; demo (trade_mode 0)" if acct["trade_mode"] == 0 else "")
    keep = ("swap_mode", "swap_long", "swap_short", "swap_rollover3days", "trade_contract_size", "trade_tick_size",
            "trade_tick_value", "point", "digits", "spread", "currency_profit", "currency_margin", "volume_min")
    spec = {"account": acct, "taken_utc": snap.get("taken_utc"),
            "symbols": {s: {k: v.get(k) for k in keep} for s, v in specs.items()}}
    if a.check:
        spec["unit_check"] = check_units(specs)
    date = str(snap.get("taken_utc", ""))[:10]
    json.dump(meas, open(os.path.join(OUT, f"{tag}_measured.json"), "w", encoding="utf-8"), indent=1, default=str)
    json.dump(spec, open(os.path.join(OUT, f"{tag}_spec_{date}.json"), "w", encoding="utf-8"), indent=1, default=str)
    for sym, r in sorted(meas["by_symbol"].items(), key=lambda kv: -kv[1]["position_nights"]):
        if r["position_nights"]:
            print(f"{sym:12s} nights={r['position_nights']:4d} swap={r['swap_total']:9.2f} "
                  f"spec={r['swap_at_current_spec']} old_model={r['swap_old_research_model']} "
                  f"zero={r['measured_swap_zero']} comm={r['commission_total']}")
    if a.check:
        bad = {s: r for s, r in spec["unit_check"].items() if r["flag"]}
        print(f"unit check: {len(spec['unit_check'])} symbols, {len(bad)} flagged > 1%")
        for s, r in bad.items():
            print(f"  {s}: truth={r['order_calc_profit']} tv={r['tick_value_maths_err_pct']}% registry={r['registry_err_pct']}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
