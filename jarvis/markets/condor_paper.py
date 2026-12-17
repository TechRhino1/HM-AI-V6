"""PAPER-ONLY forward test of a one-week index iron condor. There is no order code here.

Rules, costs and verdict are fixed in reports/CONDOR_PREREG_2026-12-17.md; changing one needs a new
pre-registration. The recorder passes in every index chain it fetches. `python -m jarvis.markets.condor_paper`
prints the scoreboard.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import statistics
from datetime import date, datetime
from itertools import takewhile
from typing import Any, Dict, List, Optional, Tuple

from . import ledger
from .data.models import OptionChain
from .data.nse import IST
from .data.store import _db, _lock

logger = logging.getLogger(__name__)
SYMBOLS = ("NIFTY", "SENSEX", "BANKNIFTY")
ENTRY_DAYS, ENTRY_HOURS, EXIT_HOURS = (3, 7), ("10:00", "15:00"), ("09:20", "15:30")
MAX_SPREAD_PCT = 2.0                         # per leg at entry; the adviser's limit for index options
TARGET, STOP = 0.5, 2.0                      # cost to close, as a multiple of the credit
BROKERAGE, STT, SEBI, STAMP, GST = 20.0, 0.0015, 1e-6, 0.00003, 0.18    # zerodha.com/charges, 2026-12-17
EXCHANGE = {"NSE": 0.0003553, "BSE": 0.000325}
LOOKS, T_PASS, LOSS_LIMIT_R = (26, 52), 2.18, -3.0
COLS = ("symbol", "expiry", "entry_ts", "lot", "legs", "credit", "max_loss", "entry_fees", "entry_slip", "adviser_ok",
        "status", "exit_ts", "reason", "exit_cost", "exit_fees", "exit_slip", "net", "net_stress", "r")


def _con() -> sqlite3.Connection:
    con = _db()
    con.execute(f"CREATE TABLE IF NOT EXISTS condor_paper ({', '.join(COLS)}, PRIMARY KEY (symbol, expiry))")
    return con


def trades() -> List[Dict[str, Any]]:
    with _lock, _con() as con:
        rows = con.execute(f"SELECT {', '.join(COLS)} FROM condor_paper ORDER BY entry_ts").fetchall()
    return [{**dict(zip(COLS, r)), "legs": json.loads(r[COLS.index("legs")])} for r in rows]


def charges(orders: List[Tuple[str, float]], lot: int, symbol: str) -> float:
    """Every charge on these (side, premium) orders, one lot each."""
    sells = sum(p for s, p in orders if s == "SELL") * lot
    buys = sum(p for s, p in orders if s == "BUY") * lot
    brokerage, turnover = BROKERAGE * len(orders), sells + buys
    levies = turnover * (EXCHANGE["BSE" if symbol == "SENSEX" else "NSE"] + SEBI)
    return brokerage + levies + sells * STT + buys * STAMP + GST * (brokerage + levies)


def _expiry(text: str) -> date:
    return datetime.strptime(text, "%d-%b-%Y").date()


def _adviser_ok(symbol: str, expiry: str) -> Optional[bool]:
    """Would the adviser have passed this condor too? A label for later reading, never a filter."""
    from .adviser import fno
    row = next((s for s in fno.advise(symbol, expiry).get("strategies") or [] if s["name"] == "Iron condor"), None)
    return None if row is None else not row["rejected"]


def on_chain(chain: OptionChain) -> None:
    """Open or close this index's paper condor on one live chain."""
    if chain.symbol not in SYMBOLS or chain.prov.kind != "live":
        return
    now = datetime.fromtimestamp(chain.prov.as_of, IST)
    with _lock, _con() as con:
        row = con.execute("SELECT status, legs, credit, lot FROM condor_paper WHERE symbol=? AND expiry=?",
                          (chain.symbol, chain.expiry)).fetchone()
    hm = now.strftime("%H:%M")
    if row is None:
        days = (_expiry(chain.expiry) - now.date()).days
        if ENTRY_DAYS[0] <= days <= ENTRY_DAYS[1] and ENTRY_HOURS[0] <= hm <= ENTRY_HOURS[1]:
            _open(chain)
    elif row[0] == "OPEN" and EXIT_HOURS[0] <= hm <= EXIT_HOURS[1]:
        legs, credit = json.loads(row[1]), row[2]
        quote = _cost_to_close(legs, chain)
        if quote is None:
            return
        cost, slip, orders = quote
        reason = "target" if cost <= TARGET * credit else "stop" if cost >= STOP * credit else None
        if reason:
            _close(chain.symbol, chain.expiry, chain.prov.as_of, reason, cost, charges(orders, row[3], chain.symbol), slip)


def _open(chain: OptionChain) -> None:
    from .options import chain_analytics, strategies
    condor = next((c for c in strategies.candidates(chain_analytics.analyse(chain)) if c["name"] == "Iron condor"), None)
    if condor is None or not chain.lot_size or any(l["spread_pct"] is None or l["spread_pct"] > MAX_SPREAD_PCT for l in condor["legs"]):
        return
    legs, lot = condor["legs"], chain.lot_size
    credit = sum((1 if l["side"] == "SELL" else -1) * l["price"] for l in legs)
    strikes = {kind: [l["strike"] for l in legs if l["type"] == kind] for kind in ("PE", "CE")}
    max_loss = (max(max(k) - min(k) for k in strikes.values()) - credit) * lot
    if credit <= 0 or max_loss <= 0:
        return
    try:
        ok = _adviser_ok(chain.symbol, chain.expiry)
    except Exception as exc:
        logger.info("condor paper label %s: %s", chain.symbol, exc)
        ok = None
    kept = [{k: l[k] for k in ("strike", "type", "side", "price")} for l in legs]
    fees = charges([(l["side"], l["price"]) for l in legs], lot, chain.symbol)
    values = (chain.symbol, chain.expiry, chain.prov.as_of, lot, json.dumps(kept), credit, max_loss, fees,
              sum(abs(l["price"] - l["mid"]) for l in legs), ok, "OPEN")
    with _lock, _con() as con:
        con.execute(f"INSERT OR IGNORE INTO condor_paper ({', '.join(COLS[:11])}) VALUES ({', '.join('?' * 11)})", values)
    logger.info("condor paper opened %s %s credit %.2f", chain.symbol, chain.expiry, credit)


def _cost_to_close(legs: List[Dict[str, Any]], chain: OptionChain) -> Optional[Tuple[float, float, List[Tuple[str, float]]]]:
    """(executable cost, half-spreads paid, orders), or None when a leg cannot be priced."""
    rows = {r.strike: r for r in chain.rows}
    cost, slip, orders = 0.0, 0.0, []
    for l in legs:
        r = rows.get(l["strike"])
        q = (r.call if l["type"] == "CE" else r.put) if r else None
        bid = (q.bid if q else None) or 0.0  # no bid: nothing to collect for a wing
        if not q or not q.ask or q.ask < bid:
            return None
        side = "BUY" if l["side"] == "SELL" else "SELL"
        price = q.ask if side == "BUY" else bid
        cost += price if side == "BUY" else -price
        slip += (q.ask - bid) / 2
        orders.append((side, price))
    return cost, slip, orders


def _close(symbol: str, expiry: str, ts: float, reason: str, cost: float, fees: float, slip: float) -> None:
    with _lock, _con() as con:
        credit, lot, entry_fees, entry_slip, max_loss = con.execute(
            "SELECT credit, lot, entry_fees, entry_slip, max_loss FROM condor_paper WHERE symbol=? AND expiry=?", (symbol, expiry)).fetchone()
        net = (credit - cost) * lot - entry_fees - fees
        con.execute("UPDATE condor_paper SET status='CLOSED', exit_ts=?, reason=?, exit_cost=?, exit_fees=?, exit_slip=?, net=?, "
                    "net_stress=?, r=? WHERE symbol=? AND expiry=?",
                    (ts, reason, cost, fees, slip, net, net - (entry_slip + slip) * lot, net / max_loss, symbol, expiry))
    logger.info("condor paper closed %s %s: %s, net Rs %.0f", symbol, expiry, reason, net)


def settle_due(today: date) -> None:
    """Settle trades whose expiry day is over on that day's index close."""
    for t in trades():
        exp = _expiry(t["expiry"])
        if t["status"] != "OPEN" or exp >= today:
            continue
        s = ledger.expiry_close(t["symbol"], t["expiry"])
        if s is None:
            continue
        worth = [(l["side"], max(0.0, s - l["strike"]) if l["type"] == "CE" else max(0.0, l["strike"] - s)) for l in t["legs"]]
        cost = sum(v if side == "SELL" else -v for side, v in worth)
        tax = sum(v for side, v in worth if side == "BUY") * t["lot"] * STT
        ts = datetime(exp.year, exp.month, exp.day, 15, 30, tzinfo=IST).timestamp()
        _close(t["symbol"], t["expiry"], ts, "expiry", cost, tax, 0.0)


def _t(x: List[float]) -> float:
    sd = statistics.stdev(x)
    return statistics.mean(x) / (sd / len(x) ** 0.5) if sd else 0.0


def verdict(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The pre-registered verdict. Entry weeks count in order, up to the first one still open; each look uses its first 26 or 52 weeks."""
    by: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(tuple(datetime.fromtimestamp(r["entry_ts"], IST).isocalendar()[:2]), []).append(r)
    weeks = list(takewhile(lambda w: all(r["status"] == "CLOSED" for r in w), (w for _, w in sorted(by.items()))))
    net = [statistics.mean(r["r"] for r in w) for w in weeks]
    stress = [statistics.mean(r["net_stress"] / r["max_loss"] for r in w) for w in weeks]
    out = {"weeks": len(weeks), "mean_r": statistics.mean(net) if net else None, "t": _t(net) if len(net) > 1 else None}
    total = 0.0
    for r in sorted((r for r in rows if r["status"] == "CLOSED"), key=lambda r: r["exit_ts"]):
        total += r["r"]
        if total <= LOSS_LIMIT_R:
            return {**out, "verdict": "STOPPED", "why": f"cumulative loss reached {LOSS_LIMIT_R:g} R"}
    for look in LOOKS:
        if len(weeks) < look:
            return {**out, "verdict": "COLLECTING", "why": f"{len(weeks)} of {look} complete weeks"}
        x = net[:look]
        if _t(x) >= T_PASS and statistics.mean(stress[:look]) > 0 and sum(x) - 1.0 > 0:
            return {**out, "verdict": "PASS", "why": f"all three conditions met at week {look}: review by a person, no orders"}
        if statistics.mean(x) <= 0:
            return {**out, "verdict": "FAIL", "why": f"mean weekly R not above zero at week {look}"}
    return {**out, "verdict": "FAIL", "why": f"pass conditions not met by week {LOOKS[-1]}"}


def main() -> None:
    rows = trades()
    v = verdict(rows)
    num = lambda x, f: "-" if x is None else format(x, f)  # noqa: E731
    print(f"{v['verdict']}: {v['why']} | mean weekly R {num(v['mean_r'], '+.3f')}, t {num(v['t'], '.2f')}")
    for r in rows:
        opened = datetime.fromtimestamp(r["entry_ts"], IST).strftime("%d %b %H:%M")
        print(f"{r['symbol']:<10} {r['expiry']}  opened {opened}  credit {r['credit']:.2f}  max loss Rs {r['max_loss']:,.0f}  "
              f"{r['reason'] or 'open':<7} net Rs {num(r['net'], ',.0f')}  R {num(r['r'], '+.3f')}")


if __name__ == "__main__":
    main()
