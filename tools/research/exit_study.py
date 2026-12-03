"""Exit study on the account's real trades, from their real fills and ORIGINAL stops (cost audit 2026-12-03).

Every candidate exit is replayed on real M1 bars with ONE execution model:
  * entry = the real fill (the spread paid at entry is already inside it);
  * long exits at the bid (bar prices), short exits at the ask (bid + that bar's spread);
  * a stop that gaps fills at the worse open; stops pay SLIP_PIPS of adverse slippage (market-order
    slippage is unmeasurable on this account, so a fixed conservative figure is used for every candidate);
  * a bar that touches both the stop and the target is AMBIGUOUS: resolved from real MT5 ticks when the
    terminal still has them, else the stop is assumed first. Ambiguous bars are counted per candidate;
  * swap: measured scenario (this account charged none on FX/metals; crypto at its spec rate per night).
The ACTUAL outcome (the live locks, real fills) is reported beside them as a reference only - its execution
is the real one, so it is not compared as if it were replayed.

Candidates (fixed before looking at any result; the freeze file lists them):
  fixed      original stop and original target, nothing else
  be1        stop to entry once +1R is reached
  trail1     after +1R, trail the stop 1R behind the best price
  partial1   half off at +1R, stop to entry, the rest to the target
  loose_lock after +1.5R, lock 25% of the best excursion (vs the live 50% retrace lock)
Time limit per style (MAX_HOLD_MIN, as tools.research.counterfactual).

    python -m tools.research.exit_study --period dev        # development halves only
    python -m tools.research.exit_study --period diag       # once, inside the consolidated evaluation
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from tools.research import data as D
from tools.research.cost_reality import SNAP
from tools.research.counterfactual import MAX_HOLD_MIN

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(REPO, "research_out", "cost_audit")
SPLIT = pd.Timestamp("2026-11-01")
SLIP_PIPS = 0.5
CANDIDATES = ("fixed", "be1", "trail1", "partial1", "loose_lock")
FOLDER = {"GOLD.i#": "XAUUSD", "SILVER.i#": "XAGUSD", "OILCash#": "WTI", "US30Cash#": "US30",
          "US500Cash#": "US500", "US100Cash#": "NAS100", "GER40Cash#": "GER40", "UK100Cash#": "UK100"}


def folder(sym: str) -> str:
    return FOLDER.get(sym, sym.replace("#", "").upper())


def tick_order(mt5, sym: str, t0: pd.Timestamp, stop: float, tp: float, side: int, spread: float) -> Optional[str]:
    """'stop' / 'target' from real ticks inside the ambiguous minute; None when the terminal has no ticks."""
    if mt5 is None:
        return None
    try:
        tk = mt5.copy_ticks_range(sym, t0.to_pydatetime(), (t0 + pd.Timedelta(minutes=1)).to_pydatetime(),
                                  mt5.COPY_TICKS_ALL)
    except Exception:  # noqa: BLE001
        return None
    if tk is None or len(tk) == 0:
        return None
    for t in tk:
        px = float(t["bid"]) if side > 0 else float(t["ask"] or (t["bid"] + spread))
        if (side > 0 and px <= stop) or (side < 0 and px >= stop):
            return "stop"
        if (side > 0 and px >= tp) or (side < 0 and px <= tp):
            return "target"
    return None


def replay(b: pd.DataFrame, e: int, x: int, side: int, entry: float, stop0: float, tp: float, cand: str,
           point: float, pip: float, sym: str, mt5=None) -> Tuple[float, float, int]:
    """(price R, MFE R, ambiguous bars) of one candidate. Prices: bid bars; shorts exit at bid + spread."""
    R = abs(entry - stop0)
    o, h, l = b["open"].to_numpy(), b["high"].to_numpy(), b["low"].to_numpy()
    sp = b["spread"].to_numpy() * point
    stop, open_frac, banked, peak, amb = stop0, 1.0, 0.0, 0.0, 0
    slip = SLIP_PIPS * pip
    for k in range(e, x):
        ask_adj = sp[k] if side < 0 else 0.0           # shorts see the ask
        hi, lo, op = h[k] + ask_adj, l[k] + ask_adj, o[k] + ask_adj
        hit_stop = (lo <= stop) if side > 0 else (hi >= stop)
        hit_tp = (hi >= tp) if side > 0 else (lo <= tp)
        if hit_stop and hit_tp:
            amb += 1
            first = tick_order(mt5, sym, b.index[k], stop, tp, side, sp[k]) or "stop"
            hit_tp = first == "target"
            hit_stop = not hit_tp
        if hit_stop:
            fill = (min(op, stop) if side > 0 else max(op, stop)) if k > e else stop
            fill -= side * slip
            return banked + open_frac * (fill - entry) * side / R, peak, amb
        if hit_tp:
            fill = (max(op, tp) if side > 0 else min(op, tp)) if k > e else tp
            return banked + open_frac * (fill - entry) * side / R, max(peak, (tp - entry) * side / R), amb
        best = (hi - entry) / R if side > 0 else (entry - lo) / R
        peak = max(peak, best)
        if cand == "be1" and peak >= 1.0:
            stop = max(stop, entry) if side > 0 else min(stop, entry)
        elif cand == "trail1" and peak >= 1.0:
            trail = entry + side * (peak - 1.0) * R
            stop = max(stop, trail) if side > 0 else min(stop, trail)
        elif cand == "partial1" and peak >= 1.0 and open_frac == 1.0:
            banked, open_frac = 0.5 * 1.0, 0.5          # half closed exactly at +1R (a limit at that price)
            stop = max(stop, entry) if side > 0 else min(stop, entry)
        elif cand == "loose_lock" and peak >= 1.5:
            lock = entry + side * 0.25 * peak * R
            stop = max(stop, lock) if side > 0 else min(stop, lock)
    last = o[x] + (sp[x] if side < 0 else 0.0)
    return banked + open_frac * (last - entry) * side / R, peak, amb


def summarise(r: np.ndarray, mfe: np.ndarray, seed: int = 7) -> Dict:
    r = r[~np.isnan(r)]
    n = len(r)
    if n == 0:
        return {"n": 0}
    rng = np.random.default_rng(seed)
    boots = rng.choice(r, size=(2000, n), replace=True).mean(axis=1)
    eq = np.cumsum(r)
    dd = float(np.max(np.maximum.accumulate(np.r_[0, eq]) - np.r_[0, eq]))
    wins, losses = r[r > 0].sum(), -r[r < 0].sum()
    reached = mfe >= 1.0
    cap = float(r[reached[: len(r)]].sum() / mfe[reached].sum()) if reached.any() and mfe[reached].sum() > 0 else None
    return {"n": int(n), "mean_R": round(float(r.mean()), 4),
            "ci95": [round(float(np.percentile(boots, 2.5)), 4), round(float(np.percentile(boots, 97.5)), 4)],
            "profit_factor": round(float(wins / losses), 3) if losses > 0 else None,
            "max_dd_R": round(dd, 2), "capture": None if cap is None else round(cap, 3),
            "reached_1R": int(reached.sum()),
            "winners_to_breakeven": int(((mfe >= 1.0) & (np.abs(r) <= 0.1)).sum())}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--period", choices=("dev", "diag"), required=True)
    ap.add_argument("--snapshot", default=SNAP)
    ap.add_argument("--no-ticks", action="store_true")
    a = ap.parse_args(argv)
    led = pd.read_parquet(os.path.join(OUT, "ledger.parquet"))
    orders = pd.read_parquet(os.path.join(a.snapshot, "mt5_orders.parquet"))
    deals = pd.read_parquet(os.path.join(a.snapshot, "mt5_deals.parquet"))
    opening = deals[deals["entry"] == 0].sort_values("time").groupby("position_id").first()["order"]
    tp_of = opening.map(orders.set_index("ticket")["tp"])
    k = led[(~led["manual"]) & led["initial_sl"].notna() & led["price_r"].notna()].copy()
    k = k[(k["t_open"] < SPLIT) if a.period == "dev" else (k["t_open"] >= SPLIT)]
    k["tp"] = k["position_id"].map(tp_of)
    mt5 = None
    if not a.no_ticks:
        try:
            import MetaTrader5 as mt5mod
            mt5 = mt5mod if mt5mod.initialize() else None
        except Exception:  # noqa: BLE001
            mt5 = None
    rows: List[Dict] = []
    skipped: Dict[str, int] = {}
    for sym, g in k.groupby("symbol"):
        try:
            b = D.bars(folder(sym), "M1", full=True)
            sp = D.spec(folder(sym))
        except (FileNotFoundError, KeyError, ValueError):
            skipped[f"no_m1:{sym}"] = len(g)
            continue
        idx = b.index
        for t in g.itertuples():
            if not (t.tp and t.tp == t.tp and t.tp > 0) or (t.tp - t.entry) * t.side <= 0:
                skipped["no_original_target"] = skipped.get("no_original_target", 0) + 1
                continue
            e = int(idx.searchsorted(t.t_open, side="right"))     # first full minute after the fill
            hold = MAX_HOLD_MIN.get(str(t.style or "DAY_TRADING"), 1440)
            x = min(int(idx.searchsorted(t.t_open + pd.Timedelta(minutes=hold))), len(idx) - 1)
            if e >= x or idx[e] - t.t_open > pd.Timedelta(minutes=30):
                skipped["no_bars"] = skipped.get("no_bars", 0) + 1
                continue
            row = {"position_id": t.position_id, "symbol": sym, "t_open": t.t_open, "actual_R": t.price_r,
                   "actual_money_R": t.money_r}
            for c in CANDIDATES:
                r, mfe, amb = replay(b, e, x, t.side, t.entry, t.initial_sl, t.tp, c, sp["point"], sp["pip"],
                                     sym, mt5)
                row[c], row[f"{c}_mfe"], row[f"{c}_amb"] = r, mfe, amb
            rows.append(row)
    if mt5 is not None:
        mt5.shutdown()
    res = pd.DataFrame(rows).sort_values("t_open")
    res.to_parquet(os.path.join(OUT, f"exit_study_{a.period}.parquet"))
    halves = {"all": res}
    if a.period == "dev":
        mid = res["t_open"].iloc[len(res) // 2]
        halves = {"first_half": res[res["t_open"] < mid], "second_half": res[res["t_open"] >= mid], "all": res}
    out = {"period": a.period, "trades": int(len(res)), "skipped": skipped, "slip_pips": SLIP_PIPS,
           "ticks_used": mt5 is not None, "halves": {}}
    for name, h in halves.items():
        mfe = h["fixed_mfe"].to_numpy()
        out["halves"][name] = {"actual_live": summarise(h["actual_R"].to_numpy(), mfe),
                               **{c: dict(summarise(h[c].to_numpy(), h[f"{c}_mfe"].to_numpy()),
                                          ambiguous_bars=int(h[f"{c}_amb"].sum())) for c in CANDIDATES}}
    json.dump(out, open(os.path.join(OUT, f"exit_study_{a.period}.json"), "w"), indent=1, default=str)
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
