"""Per-symbol evidence from the broker-backed live journal (descriptive; promotes nothing).

    python -m tools.research.live_symbol_evidence [--min-trades 30]

For every symbol with closed broker trades: count, win rate, profit factor, net P&L,
mean R (from the recorded entry stop), and the t-stat of R multiples. A symbol is marked
ELIGIBLE only if it clears ALL of the pre-set gates below. This tool never edits config
or enables trading; it states what the live record supports.

Gates (fixed here before reading the data): n >= 30, PF >= 1.2, mean R > 0, t(R) >= 2.0.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import defaultdict

from jarvis.analytics.performance import entry_stop_sql, net_r_multiple
from jarvis.data import database

MIN_TRADES, MIN_PF, MIN_R, MIN_T = 30, 1.2, 0.0, 2.0


def scan() -> list:
    con = database.TRADE_DB._get_conn()
    cols = {r[1] for r in con.execute("PRAGMA table_info(executed_trades)").fetchall()}
    extra = [c for c in ("strategy", "execution_mode") if c in cols]
    rows = con.execute(
        "SELECT symbol, realized_pnl, volume, entry_price, " + entry_stop_sql(con)
        + ", action" + "".join(f", {c}" for c in extra)
        + " FROM executed_trades WHERE closed_at IS NOT NULL AND realized_pnl IS NOT NULL "
          "AND origin = 'broker' ORDER BY closed_at"
    ).fetchall()
    by = defaultdict(list)
    for r in rows:
        vals = list(r[:6])
        sym, pnl, vol, entry, sl, action = vals
        extras = dict(zip(extra, r[6:]))
        rr = net_r_multiple(sym, entry, sl, vol, pnl)
        if rr is not None:
            by[str(sym)].append((float(pnl), float(rr), extras))
    out = []
    for sym, trades in by.items():
        pnls = [t[0] for t in trades]
        rs = [t[1] for t in trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        pf = (sum(wins) / abs(sum(losses))) if losses and sum(losses) != 0 else None
        mean_r = sum(rs) / len(rs)
        sd = math.sqrt(sum((x - mean_r) ** 2 for x in rs) / (len(rs) - 1)) if len(rs) > 1 else 0.0
        t = mean_r / (sd / math.sqrt(len(rs))) if sd > 0 else 0.0
        ok = len(trades) >= MIN_TRADES and pf is not None and pf >= MIN_PF and mean_r > MIN_R and t >= MIN_T
        out.append({"symbol": sym, "n": len(trades), "win_pct": round(100 * len(wins) / len(trades), 1),
                    "profit_factor": round(pf, 3) if pf is not None else None,
                    "net_pnl": round(sum(pnls), 2), "mean_r": round(mean_r, 4), "t_r": round(t, 3),
                    "eligible": bool(ok)})
    return sorted(out, key=lambda x: -x["net_pnl"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    rows = scan()
    if args.out:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump({"gates": {"min_trades": MIN_TRADES, "min_pf": MIN_PF, "min_r": MIN_R, "min_t": MIN_T},
                       "symbols": rows}, f, indent=1)
    print(f"{'symbol':12} {'n':>5} {'win%':>6} {'PF':>7} {'net$':>10} {'meanR':>8} {'t(R)':>7}  eligible")
    for r in rows:
        pf = r["profit_factor"] if r["profit_factor"] is not None else float("nan")
        print(f"{r['symbol'][:12]:12} {r['n']:5d} {r['win_pct']:6.1f} {pf:7.2f} {r['net_pnl']:10.2f} "
              f"{r['mean_r']:8.4f} {r['t_r']:7.3f}  {'YES' if r['eligible'] else 'no'}")
    print(f"\nEligible symbols: {[r['symbol'] for r in rows if r['eligible']] or 'NONE'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
