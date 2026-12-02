"""Research-only intraday index momentum study on real MT5 M30 bars (plan Step 5).

Gao, Han, Li & Zhou (2018) "Market intraday momentum", JFE 129(2): the return from the previous
16:00 ET close to 10:00 ET predicts the 15:30-16:00 ET return. Off the trading path: it reads bars
and symbol info, never sends an order, never touches settings. Also measures one gate on the
current intraday book: keep a grid trade only if its side agrees with the D1 252-bar trend.

    python tools/intraday_momentum_study.py [--no-fetch] [--cells reports/staging/cells/<fp>]

Rules are PRE_REGISTERED below, fixed before any return was computed, and printed in the report.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from tools.loss_audit_eval import dsr  # noqa: E402  (the DSR edge_study.py uses)

SYMBOLS = ("NAS100", "US30")
SPLIT = pd.Timestamp("2024-07-01")
MIN_YEAR_DAYS = 100
TSMOM_LOOKBACK = 252
VARIANTS = ("primary", "first30", "r12")

PRE_REGISTERED = f"""\
Pre-registered rules (fixed before any return was computed)
- Universe: {', '.join(SYMBOLS)}; real MT5 M30 bars (provenance MT5_TERMINAL_REAL), deepest history the
  broker serves. Times converted to America/New_York (DST-exact); bar label = bar open time.
- Day: an ET weekday with a 09:30 bar, a 15:00 bar and a 15:30 bar, and a previous day with a 15:30 bar.
- Signal (primary): r1 = close(09:30 bar, i.e. price at 10:00) / close(previous day's 15:30 bar, i.e.
  the 16:00 close) - 1. Variants, reported only and counted as DSR trials (trials = {len(VARIANTS)}):
  first30 = close(09:30 bar)/open(09:30 bar) - 1; r12 = close(15:00 bar)/open(15:00 bar) - 1.
- Trade: sign(signal) at open of the 15:30 bar, exit at its close (16:00 ET). Flat when signal = 0.
  No overnight hold, so no swap (the broker rollover is 17:00 ET).
- Cost: one full spread per trade, spread = max(the 15:30 bar's own spread, today's symbol_info.spread),
  as a fraction of the entry price. Return = side * r_last - cost (fraction of notional).
- Book: equal weight, daily mean over the symbols that traded. Sharpe x sqrt(252). DSR on the daily
  book, trials = {len(VARIANTS)}, variance = across the variants' daily Sharpe.
- Windows: train = days before {SPLIT.date()}, holdout = from {SPLIT.date()}. Years with >= {MIN_YEAR_DAYS}
  days count.
- ACCEPT only if (primary): book DSR >= 0.95 AND net positive on train AND on holdout AND positive in
  >= 60% of counted years AND net positive on every symbol.
- Gate (one rule, on the current grid book): keep a trade only if its side = sign of the D1 close-to-close
  {TSMOM_LOOKBACK}-bar return at the last D1 close before entry. Accept only if it improves train AND
  holdout and the gated book is positive on both.
"""


# ── pure computation (unit-tested) ──────────────────────────────────────────
def daily_table(df: pd.DataFrame, spread_now_points: float, point: float) -> pd.DataFrame:
    """One row per ET trading day: primary, first30, r12, r_last, cost. df: M30 bars, time in UTC."""
    t = pd.to_datetime(df["time"], utc=True).dt.tz_convert("America/New_York")
    d = df.assign(date=t.dt.date, hm=t.dt.strftime("%H:%M"))[t.dt.weekday < 5]
    piv = {hm: d[d.hm == hm].set_index("date") for hm in ("09:30", "15:00", "15:30")}
    last = piv["15:30"]
    closes = sorted(last.index)
    prev_of = dict(zip(closes[1:], closes[:-1]))
    rows = []
    for day in sorted(set(piv["09:30"].index) & set(piv["15:00"].index) & set(prev_of)):
        b930, b1500, b1530 = piv["09:30"].loc[day], piv["15:00"].loc[day], last.loc[day]
        entry = float(b1530["open"])
        rows.append({
            "date": pd.Timestamp(day),
            "primary": float(b930["close"]) / float(last.loc[prev_of[day], "close"]) - 1.0,
            "first30": float(b930["close"]) / float(b930["open"]) - 1.0,
            "r12": float(b1500["close"]) / float(b1500["open"]) - 1.0,
            "r_last": float(b1530["close"]) / entry - 1.0,
            "cost": max(float(b1530["spread"]), float(spread_now_points)) * point / entry,
        })
    return pd.DataFrame(rows)


def trade_returns(tab: pd.DataFrame, variant: str) -> pd.Series:
    side = np.sign(tab[variant])
    net = side * tab["r_last"] - side.abs() * tab["cost"]
    return pd.Series(net.values, index=tab["date"])[side.values != 0]


def sharpe(x: pd.Series) -> float:
    return float(x.mean() / x.std() * math.sqrt(252)) if len(x) > 1 and x.std() > 0 else 0.0


def tsmom_side(d1: pd.DataFrame, when: pd.Timestamp) -> float:
    """Sign of the 252-bar close-to-close return at the last D1 bar that had closed by `when`."""
    closed_at = pd.to_datetime(d1["time"], utc=True) + pd.Timedelta(days=1)  # bar labelled T closes at T+1d
    i = int(np.searchsorted(closed_at.values, np.datetime64(when.tz_convert("UTC").tz_localize(None)), side="right")) - 1
    c = d1["close"].astype(float).values
    return float(np.sign(c[i] / c[i - TSMOM_LOOKBACK] - 1.0)) if i - TSMOM_LOOKBACK >= 0 else 0.0


# ── MT5 I/O ─────────────────────────────────────────────────────────────────
def load(fetcher, sym: str, tf: str, days: int, no_fetch: bool):
    path = fetcher.cache_path(sym, days, tf)
    if no_fetch:
        with open(path.replace(".parquet", ".manifest.json"), encoding="utf-8") as f:
            man = json.load(f)
    else:
        man = fetcher.fetch_and_cache(sym, days=days, timeframe=tf)
    if man.get("provenance") != "MT5_TERMINAL_REAL" or man.get("synthetic"):
        raise RuntimeError(f"{sym} {tf}: cached bars are not real MT5 bars ({man.get('provenance')})")
    return pd.read_parquet(path), man


def momentum_section(fetcher, no_fetch: bool) -> tuple[list[str], bool]:
    import MetaTrader5 as mt5
    out, books, per_sym = [], {v: [] for v in VARIANTS}, {}
    for s in SYMBOLS:
        df, man = load(fetcher, s, "M30", 5475, no_fetch)
        info = mt5.symbol_info(man["broker_symbol"])
        tab = daily_table(df, info.spread, info.point)
        out.append(f"- {s} ({man['broker_symbol']}): {len(df)} M30 bars {man['start'][:10]} -> {man['end'][:10]}, "
                   f"{len(tab)} days, median cost {tab['cost'].median() * 1e4:.2f} bp, "
                   f"min lot {info.volume_min} = ${info.volume_min * info.trade_tick_value / info.trade_tick_size:.2f}/point")
        for v in VARIANTS:
            books[v].append(trade_returns(tab, v).rename(s))
        per_sym[s] = books["primary"][-1]
    book = {v: pd.concat(books[v], axis=1).mean(axis=1).sort_index() for v in VARIANTS}
    var_tr = float(np.var([sharpe(book[v]) / math.sqrt(252) for v in VARIANTS], ddof=1))
    out += ["", "| variant | days | mean bp/day | Sharpe | train mean bp (n) | holdout mean bp (n) | DSR |",
            "|---|---|---|---|---|---|---|"]
    for v in VARIANTS:
        b = book[v]
        tr, ho = b[b.index < SPLIT], b[b.index >= SPLIT]
        out.append(f"| {v} | {len(b)} | {b.mean() * 1e4:+.2f} | {sharpe(b):+.2f} | {tr.mean() * 1e4:+.2f} ({len(tr)}) "
                   f"| {ho.mean() * 1e4:+.2f} ({len(ho)}) | {dsr(list(b.values), len(VARIANTS), var_tr)} |")
    out += ["", "Primary per symbol (net):", ""] + [
        f"- {s}: {len(r)} trades, mean {r.mean() * 1e4:+.2f} bp, Sharpe {sharpe(r):+.2f}, hit rate {(r > 0).mean():.1%}"
        for s, r in per_sym.items()]
    b = book["primary"]
    yrs = {y: (g.sum(), len(g)) for y, g in b.groupby(b.index.year)}
    counted = {y: v for y, (v, n) in yrs.items() if n >= MIN_YEAR_DAYS}
    out += ["", "Primary per year (net, sum of daily bp): " + ", ".join(
        f"{y} {v * 1e4:+.0f}{'' if y in counted else ' (stub)'}" for y, (v, _) in yrs.items())]
    d = dsr(list(b.values), len(VARIANTS), var_tr)
    tr, ho = b[b.index < SPLIT].mean(), b[b.index >= SPLIT].mean()
    pos_years = sum(v > 0 for v in counted.values())
    checks = {
        "DSR >= 0.95": (d is not None and d >= 0.95, f"DSR {d}"),
        "train > 0": (tr > 0, f"{tr * 1e4:+.2f} bp"),
        "holdout > 0": (ho > 0, f"{ho * 1e4:+.2f} bp"),
        ">= 60% years > 0": (pos_years >= 0.6 * len(counted), f"{pos_years}/{len(counted)}"),
        "every symbol > 0": (all(r.mean() > 0 for r in per_sym.values()),
                             ", ".join(f"{s} {r.mean() * 1e4:+.2f} bp" for s, r in per_sym.items())),
    }
    ok = all(c[0] for c in checks.values())
    out += ["", f"**Verdict: {'ACCEPT' if ok else 'REJECT'}**", ""] + [
        f"- {'PASS' if c[0] else 'FAIL'} {k}: {c[1]}" for k, c in checks.items()]
    return out, ok


def gate_section(fetcher, cells: str, no_fetch: bool) -> list[str]:
    from tools.book_study import load as load_cells, stats
    W = {w: load_cells(cells, w) for w in ("train", "holdout")}
    d1 = {s: load(fetcher, s, "D1", 1095, no_fetch)[0] for s in sorted({t["symbol"] for w in W.values() for t in w})}
    out = ["| window | book R / n | gated R / n | gated e | gated t | dropped R / n |", "|---|---|---|---|---|---|"]
    for w, ts in W.items():
        keep, drop = [], []
        for t in ts:
            side = 1.0 if t["type"] == "BUY" else -1.0
            agree = tsmom_side(d1[t["symbol"]], pd.Timestamp(t["open_time"], tz="UTC")) == side
            (keep if agree else drop).append(t["pnl_r"] or 0)
        a, k, dr = stats([t["pnl_r"] or 0 for t in ts]), stats(keep), stats(drop)
        out.append(f"| {w} | {a[1]:+.1f} / {a[0]} | {k[1]:+.1f} / {k[0]} | {k[2]:+.3f} | {k[3]:+.2f} | {dr[1]:+.1f} / {dr[0]} |")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--cells", default=None, help="revalidate cells dir for the D1 trend gate")
    ap.add_argument("--out", default=os.path.join(REPO, "reports", f"INTRADAY_MOMENTUM_STUDY_{dt.date.today()}.md"))
    a = ap.parse_args()
    from jarvis.data.mt5_history import MT5HistoryFetcher
    md = [f"# Intraday index momentum study ({dt.date.today()})", "", "```", PRE_REGISTERED, "```", "",
          "## Last-half-hour momentum", ""]
    with MT5HistoryFetcher() as f:
        sec, _ = momentum_section(f, a.no_fetch)
        md += sec
        if a.cells:
            md += ["", f"## D1 trend gate on the grid book (`{a.cells}`)", ""] + gate_section(f, a.cells, a.no_fetch)
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))
    print(f"\nreport -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
