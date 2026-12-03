"""Position-level ledger of the account's real trades, measured against the ORIGINAL stop (cost audit 2026-12-03).

1. backfill(db): fill executed_trades.initial_sl in a RESEARCH COPY (it refuses the live data/ folder) from
   verified records only, never from the `sl` column:
     mt5_order  the stop on the broker's opening order of that position          confidence high
     sl_events  the first logged stop change's old_sl for that ticket            confidence medium
     journal    an authorized/EXECUTE decision, same symbol & side, <= 120 s before the
                trade, entry within 0.2%                                         confidence low
   Anything else stays NULL (unknown) and is excluded from R analytics, counted.
2. ledger(): one row per MT5 position_id - entry, partial and final closes, commission, fee and swap
   together (a partial close is never a separate trade). Weighted price R uses the original stop and the
   closed volume of each exit; money R = net P&L / initial risk in the account currency. Non-USD profit
   currencies convert at the conversion symbol's M1 close at or before the entry (max 5 min in market
   hours, 72 h across a weekend); a missing or stale quote leaves the money R UNRESOLVED - today's rate is
   never used. Each position's deal sum is reconciled with executed_trades.realized_pnl (<= $0.01).

    python -m tools.research.trade_ledger [--db <research copy>] [--snapshot <dir>]
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import os
import sqlite3
import sys
from typing import Dict, Optional

import numpy as np
import pandas as pd

from tools.research.cost_reality import SNAP, positions

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(REPO, "research_out", "cost_audit")
MAX_GAP = pd.Timedelta(minutes=5)
MAX_GAP_WEEKEND = pd.Timedelta(hours=72)
RECONCILE_TOL = 0.01
# profit currency -> (conversion symbol, invert): account ccy = profit x rate (invert: profit / rate)
CONVERT = {"EUR": ("EURUSD", False), "GBP": ("GBPUSD", False), "NZD": ("NZDUSD", False),
           "AUD": ("AUDUSD", False), "JPY": ("USDJPY", True), "CAD": ("USDCAD", True), "CHF": ("USDCHF", True)}


def _refuse_live(db_path: str) -> None:
    if os.path.abspath(db_path).lower().startswith(os.path.join(REPO, "data").lower()):
        raise SystemExit(f"refusing to write the live journal {db_path}: run on a research copy")


def _journal(since: str = "20260101") -> pd.DataFrame:
    rows = []
    for p in sorted(glob.glob(os.path.join(REPO, "data", "decisions", "decisions_*.jsonl*"))):
        if os.path.basename(p)[10:18] < since:
            continue
        with (gzip.open if p.endswith(".gz") else open)(p, "rt", encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if (r.get("decision") == "EXECUTE" or r.get("authorized")) and r.get("sl") and r.get("entry"):
                    rows.append({"ts": r["ts"], "symbol": str(r["symbol"]).upper(), "bias": str(r.get("bias")).upper(),
                                 "entry": float(r["entry"]), "sl": float(r["sl"])})
    df = pd.DataFrame(rows)
    if not df.empty:
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return df


def backfill(db_path: str, deals: pd.DataFrame, orders: pd.DataFrame) -> Dict[str, int]:
    _refuse_live(db_path)
    conn = sqlite3.connect(db_path)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(executed_trades)")}
    if "initial_sl" not in cols:  # the research copy predates migration 9: apply it the same way
        from jarvis.data.database import _migration_9
        _migration_9(conn)
    t = pd.read_sql("SELECT id, ticket, position_id, symbol, action, entry_price, timestamp FROM executed_trades "
                    "WHERE initial_sl IS NULL", conn)
    opening = deals[deals["entry"] == 0].sort_values("time").groupby("position_id").first()["order"]
    order_sl = orders.set_index("ticket")["sl"]
    by_pos = opening.map(order_sl)
    ev = pd.read_sql("SELECT ticket, old_sl FROM sl_events ORDER BY id", conn).groupby("ticket")["old_sl"].first()
    jr = _journal()
    counts = {"mt5_order": 0, "sl_events": 0, "journal": 0, "unknown": 0}
    for r in t.itertuples():
        pid = int(r.position_id) if r.position_id == r.position_id and r.position_id else int(r.ticket or 0)
        val, src, conf = None, None, None
        v = by_pos.get(pid)
        if v is not None and v == v and v > 0:
            val, src, conf = float(v), "mt5_order", "high"
        elif (ev.get(r.ticket, 0) or ev.get(pid, 0) or 0) > 0:
            val, src, conf = float(ev.get(r.ticket, 0) or ev.get(pid)), "sl_events", "medium"
        elif not jr.empty and r.entry_price:
            ts = pd.to_datetime(r.timestamp, utc=True, errors="coerce", format="mixed")
            side = "BUY" if str(r.action).upper().startswith("B") else "SELL"
            m = jr[(jr["symbol"] == str(r.symbol).upper()) & (jr["bias"] == side) & (jr["ts"] <= ts)
                   & (jr["ts"] >= ts - pd.Timedelta(seconds=120))
                   & ((jr["entry"] - float(r.entry_price)).abs() <= 0.002 * float(r.entry_price))]
            if len(m):
                val, src, conf = float(m.iloc[-1]["sl"]), "journal", "low"
        if val is None:
            counts["unknown"] += 1
            continue
        conn.execute("UPDATE executed_trades SET initial_sl = ?, initial_sl_source = ?, initial_sl_confidence = ? "
                     "WHERE id = ? AND initial_sl IS NULL", (val, src, conf, int(r.id)))
        counts[src] += 1
    conn.commit()
    conn.close()
    return counts


class Converter:
    """Account-ccy rate of a profit currency at a broker-time instant: at-or-before quote with a max gap."""

    def __init__(self):
        self._bars: Dict[str, Optional[pd.Series]] = {}

    def _series(self, sym: str) -> Optional[pd.Series]:
        if sym not in self._bars:
            from tools.research import data as D
            try:
                self._bars[sym] = D.bars(sym, "M1", full=True)["close"]
            except (FileNotFoundError, KeyError, ValueError):
                self._bars[sym] = None
        return self._bars[sym]

    def rate(self, ccy: str, when: pd.Timestamp) -> Optional[float]:
        if ccy == "USD":
            return 1.0
        if ccy not in CONVERT:
            return None
        sym, inv = CONVERT[ccy]
        s = self._series(sym)
        if s is None:
            return None
        i = s.index.searchsorted(when, side="right") - 1
        if i < 0:
            return None
        gap = when - s.index[i]
        if gap > (MAX_GAP_WEEKEND if when.weekday() in (5, 6, 0) else MAX_GAP) or not s.iloc[i] > 0:
            return None
        return 1.0 / float(s.iloc[i]) if inv else float(s.iloc[i])


def ledger(db_path: str, deals: pd.DataFrame, specs: Dict) -> pd.DataFrame:
    pos = positions(deals)
    pos = pos[pos["closed"]]
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    rows = pd.read_sql("SELECT position_id, ticket, initial_sl, initial_sl_source, initial_sl_confidence, "
                       "realized_pnl, executor, trade_style, strategy, timestamp FROM executed_trades "
                       "WHERE COALESCE(exit_reason, '') != 'UNFILLED'", conn)
    conn.close()
    rows["pid"] = rows["position_id"].fillna(rows["ticket"]).astype("int64")
    rows = rows.drop_duplicates("pid", keep="first").set_index("pid")
    conv = Converter()
    d = deals[deals["position_id"].isin(pos.index)]
    out = []
    for pid, p in pos.iterrows():
        sp = specs.get(p["symbol"], {})
        g = d[d["position_id"] == pid].sort_values("time")
        ins, outs = g[g["entry"] == 0], g[g["entry"].isin([1, 3])]
        v0 = float(ins["volume"].sum())
        entry = float((ins["price"] * ins["volume"]).sum() / v0)
        side = 1.0 if int(p["side"]) == 0 else -1.0
        r = rows.loc[pid] if pid in rows.index else None
        sl0 = float(r["initial_sl"]) if r is not None and r["initial_sl"] == r["initial_sl"] and r["initial_sl"] else None
        risk_px = abs(entry - sl0) if sl0 else None
        if risk_px is not None and (sl0 - entry) * side >= 0:
            risk_px = None  # stop on the wrong side of the fill: not a usable original risk
        price_r = (float((outs["volume"] * (outs["price"] - entry) * side).sum()) / (v0 * risk_px)
                   if risk_px else None)
        when = pd.Timestamp(int(ins["time"].iloc[0]), unit="s")
        rate = conv.rate(str(sp.get("currency_profit", "USD")), when)
        contract = float(sp.get("trade_contract_size") or 0)
        risk_ccy = risk_px * contract * v0 * rate if (risk_px and rate and contract) else None
        db_pnl = float(r["realized_pnl"]) if r is not None and r["realized_pnl"] == r["realized_pnl"] else None
        out.append({
            "position_id": int(pid), "symbol": p["symbol"], "side": int(side), "magic": int(p["magic"]),
            "manual": bool(p["magic"] == 0), "t_open": when, "t_close": pd.Timestamp(int(p["t_close"]), unit="s"),
            "volume": v0, "entry": entry, "initial_sl": sl0,
            "sl_source": None if r is None else r["initial_sl_source"],
            "sl_confidence": None if r is None else r["initial_sl_confidence"],
            "n_exits": int(len(outs)), "net_ccy": float(p["net"]), "profit_ccy": float(p["profit"]),
            "swap_ccy": float(p["swap"]), "commission_ccy": float(p["commission"]), "fee_ccy": float(p["fee"]),
            "price_r": price_r, "initial_risk_ccy": risk_ccy, "money_r": (float(p["net"]) / risk_ccy) if risk_ccy else None,
            "conversion": "unresolved" if rate is None else ("none" if rate == 1.0 else "historical_m1"),
            "db_realized_pnl": db_pnl,
            "reconciled": None if db_pnl is None else bool(abs(db_pnl - float(p["net"])) <= RECONCILE_TOL),
            "style": None if r is None else r["trade_style"], "strategy": None if r is None else r["strategy"],
        })
    return pd.DataFrame(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--snapshot", default=SNAP)
    ap.add_argument("--db", default=os.path.join(SNAP, "jarvis_history.db"))
    a = ap.parse_args(argv)
    deals = pd.read_parquet(os.path.join(a.snapshot, "mt5_deals.parquet"))
    orders = pd.read_parquet(os.path.join(a.snapshot, "mt5_orders.parquet"))
    specs = json.load(open(os.path.join(a.snapshot, "mt5_specs.json"), encoding="utf-8"))["specs"]
    counts = backfill(a.db, deals, orders)
    led = ledger(a.db, deals, specs)
    os.makedirs(OUT, exist_ok=True)
    led.to_parquet(os.path.join(OUT, "ledger.parquet"))
    summary = {"backfill": counts, "positions": int(len(led)),
               "with_initial_sl": int(led["initial_sl"].notna().sum()),
               "money_r_resolved": int(led["money_r"].notna().sum()),
               "conversion_unresolved": int((led["conversion"] == "unresolved").sum()),
               "reconciled": led["reconciled"].value_counts(dropna=False).to_dict()}
    json.dump(summary, open(os.path.join(OUT, "ledger_summary.json"), "w"), indent=1, default=str)
    print(json.dumps(summary, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
