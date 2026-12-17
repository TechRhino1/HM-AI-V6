"""Server-side performance analytics over the canonical journal (executed_trades).

Groups CLOSED broker rows by account, symbol, strategy, style or exit reason and
reports the standard metrics (PerformanceMetricsCalculator) plus average R, where
R = realised P&L / the dollar risk at entry (|entry - initial stop| x volume x the
symbol's dollar value per price unit). Rows without a usable stop have no R.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Optional

GROUPS = ("account_login", "symbol", "strategy", "trade_style", "exit_reason", "symbol_style")
# SQL for groups that are not a single column.
_GROUP_SQL = {"symbol_style": "symbol || '|' || COALESCE(trade_style, '?')"}


def entry_stop_sql(conn) -> str:
    """SQL for a journal row's entry stop: `initial_sl` (write-once, schema v9) when recorded, else `sl`.
    Broker sync overwrites `sl` with the trailed stop, so R measured from it was wrong on 82% of rows."""
    has = any(c[1] == "initial_sl" for c in conn.execute("PRAGMA table_info(executed_trades)"))
    return "COALESCE(initial_sl, sl)" if has else "sl"


def net_r_multiple(symbol: Any, entry: Any, sl: Any, volume: Any, pnl: Any) -> Optional[float]:
    """THE live R of a closed trade: net realised P&L over the dollar risk at the entry stop.

    The close event's P&L is the sum over EVERY deal of the position (partial closes, swap and
    both commissions included), and executed_trades keeps the entry volume and entry stop, so
    this is right for a position half-closed at +1R and trailed out, which a price R from the
    final exit misreads (+0.65R recorded as +0.3R). None when it cannot be measured.
    One definition for the performance report, AUTO, quarantine, drift, ML/bandit and probation.
    """
    try:
        if pnl is None or not entry or not sl or not volume:
            return None
        from jarvis.data.symbol_registry import get_dollar_risk_per_price_unit
        risk_usd = abs(float(entry) - float(sl)) * float(volume) * float(get_dollar_risk_per_price_unit(symbol, None) or 0.0)
        if not (risk_usd > 0):
            return None
        return float(pnl) / risk_usd
    except (TypeError, ValueError):
        return None


_PAYOFF_CACHE: Dict[str, Any] = {}
PAYOFF_MIN_TRADES = 30
PAYOFF_TTL_SEC = 600.0


def realistic_ev_r(win_prob, style) -> Optional[Dict[str, Any]]:
    """Shadow ranking figure (audit 2026-12-04): p x measured average win R - (1 - p) x measured average
    loss R, both net of costs, over this journal's closed broker trades in `style` (every recorded style
    pooled while the style has under PAYOFF_MIN_TRADES). The live EV pays the planned RR (2.2-2.8) on a
    win; the measured average win is about 0.6R. None when p is missing or the history is too short."""
    import time
    try:
        p = float(win_prob)
    except (TypeError, ValueError):
        return None
    if not 0.0 < p < 1.0:
        return None
    if time.time() - _PAYOFF_CACHE.get("at", 0.0) > PAYOFF_TTL_SEC:
        import sqlite3
        from jarvis.config.paths import resolve_db_path
        by: Dict[str, list] = defaultdict(list)
        con = sqlite3.connect(f"file:{resolve_db_path('jarvis_history.db')}?mode=ro", uri=True)
        try:
            for st, sym, entry, sl, vol, pnl in con.execute(
                    f"SELECT trade_style, symbol, entry_price, {entry_stop_sql(con)}, volume, realized_pnl "
                    "FROM executed_trades WHERE closed_at IS NOT NULL AND realized_pnl IS NOT NULL "
                    "AND origin = 'broker' AND trade_style IS NOT NULL AND COALESCE(regime, '') <> 'FORWARD_TEST'"):
                r = net_r_multiple(sym, entry, sl, vol, pnl)
                if r is not None:
                    by[str(st).upper()].append(r)
        finally:
            con.close()
        by["ALL"] = [r for rs in list(by.values()) for r in rs]
        _PAYOFF_CACHE.update(at=time.time(), by=by)
    by = _PAYOFF_CACHE["by"]
    basis = str(style or "").upper()
    if len(by.get(basis, ())) < PAYOFF_MIN_TRADES:
        basis = "ALL"
    rs = by.get(basis, ())
    wins, losses = [r for r in rs if r > 0], [-r for r in rs if r <= 0]
    if len(rs) < PAYOFF_MIN_TRADES or not wins or not losses:
        return None
    return {"ev_r": round(p * sum(wins) / len(wins) - (1.0 - p) * sum(losses) / len(losses), 3),
            "n": len(rs), "basis": basis}


def excursion_stats(pairs) -> Dict[str, Any]:
    """Profit protection over (mfe_r, exit_r) pairs, both price R against the entry stop:
    give-back = MFE - exit R over the trades that reached +1R; capture = their exit R / MFE;
    missed protection = reached +1R and still closed at or below 0R. Exit audit 2026-11-27."""
    pairs = [(float(m), float(x)) for m, x in pairs if m is not None and x is not None]
    reached = [(m, x) for m, x in pairs if m >= 1.0]
    gb = [m - x for m, x in reached]
    n = len(gb)
    mean_gb = sum(gb) / n if n else None
    sd = (sum((g - mean_gb) ** 2 for g in gb) / (n - 1)) ** 0.5 if n > 1 else None
    return {"measured": len(pairs), "mean_mfe_r": round(sum(m for m, _ in pairs) / len(pairs), 3) if pairs else None,
            "reached_1r": n, "giveback_r": round(mean_gb, 3) if n else None, "giveback_sd": round(sd, 3) if sd else None,
            "capture_pct": round(100.0 * sum(x for _, x in reached) / sum(m for m, _ in reached), 1) if n else None,
            "missed_protection": sum(1 for m, x in reached if x <= 0.0)}


def performance_report(db, group_by: str = "symbol", execution_mode: Optional[str] = None,
                       account_login: Optional[int] = None) -> Dict[str, Any]:
    from jarvis.backtesting.metrics import PerformanceMetricsCalculator
    from jarvis.data.symbol_registry import resolve

    if group_by not in GROUPS:
        raise ValueError(f"group_by must be one of {GROUPS}")
    where = ["closed_at IS NOT NULL", "realized_pnl IS NOT NULL", "origin = 'broker'"]
    params: list = []
    if execution_mode:
        where.append("lower(execution_mode) = ?"); params.append(str(execution_mode).lower())
    if account_login is not None:
        where.append("account_login = ?"); params.append(int(account_login))
    conn = db._get_conn()
    cols = {r[1] for r in conn.execute("PRAGMA table_info(executed_trades)").fetchall()}
    xq = [c for c in ("requested_price", "fill_price", "spread_at_fill", "fill_latency_ms", "mfe", "exit_price")
          if c in cols]
    key_sql = _GROUP_SQL.get(group_by, group_by)
    rows = conn.execute(
        f"SELECT {key_sql}, symbol, entry_price, {entry_stop_sql(conn)}, volume, realized_pnl, action"
        + "".join(f", {c}" for c in xq)
        + f" FROM executed_trades WHERE {' AND '.join(where)} ORDER BY closed_at", params,
    ).fetchall()

    buckets: Dict[str, list] = defaultdict(list)
    quality: Dict[str, Dict[str, list]] = defaultdict(lambda: defaultdict(list))
    excursions: Dict[str, list] = defaultdict(list)
    for row in rows:
        key, sym, entry, sl, vol, pnl, action = row[:7]
        extra = dict(zip(xq, row[7:]))
        trade = {"pnl": float(pnl)}
        r = net_r_multiple(sym, entry, sl, vol, pnl)
        if r is not None:
            trade["r_multiple"] = r
        k = "UNKNOWN" if key is None else str(key)
        if group_by == "symbol" and key is not None:  # USDJPY and USDJPY# are one market
            k = resolve(k).canonical
        buckets[k].append(trade)
        req, fill = extra.get("requested_price"), extra.get("fill_price")
        if req and fill and sl and entry:
            # adverse slippage in R: positive = filled worse than requested
            sign = 1.0 if str(action or "BUY").upper().startswith("BUY") else -1.0
            quality[k]["slippage_r"].append(sign * (float(fill) - float(req)) / abs(float(entry) - float(sl)))
        for c in ("spread_at_fill", "fill_latency_ms"):
            if extra.get(c) is not None:
                quality[k][c].append(float(extra[c]))
        if extra.get("mfe") is not None and extra.get("exit_price") and sl and entry and float(entry) != float(sl):
            risk = abs(float(entry) - float(sl))
            sgn = 1.0 if str(action or "BUY").upper().startswith("BUY") else -1.0
            excursions[k].append((float(extra["mfe"]) / risk, sgn * (float(extra["exit_price"]) - float(entry)) / risk))

    groups = {k: PerformanceMetricsCalculator.calculate_metrics(v, initial_balance=1.0)
              for k, v in sorted(buckets.items())}
    for k, m in groups.items():  # % figures need a real starting equity; report $ and R only
        for drop in ("max_drawdown_pct", "risk_of_ruin_pct", "multi_objective_fitness"):
            m.pop(drop, None)
        if not any(t["pnl"] < 0 for t in buckets[k]):  # no loss: undefined, not the metrics' 99.0 stand-in
            m["profit_factor"] = None
        m["execution"] = {f"avg_{c}": round(sum(v) / len(v), 4) for c, v in quality[k].items() if v}
        m["execution"]["measured_fills"] = len(quality[k].get("slippage_r", []))
        m["excursion"] = excursion_stats(excursions.get(k, []))
    return {"group_by": group_by, "execution_mode": execution_mode, "account_login": account_login,
            "closed_trades": len(rows), "groups": groups}
