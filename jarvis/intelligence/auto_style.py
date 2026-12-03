"""Trade Style AUTO: pick, per symbol, the style+strategy that has actually earned its keep.

Score per (style, strategy) on a symbol = the backtest trust weight (ModeReliabilityModel) pulled
toward this symbol's live record by sample size, with the same tanh/K=30 shape mode_aggregator uses.
A combination with >= EXCLUDE_MIN_TRADES live trades and negative expectancy is excluded outright.
"""
from __future__ import annotations

import json
import math
import os
import time
from collections import defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

SHRINK_K = 30            # same shrinkage constant as mode_aggregator
EXCLUDE_MIN_TRADES = 20
REGIME_MIN_TRADES = 10   # use the regime-specific record only once it has this many trades
_CACHE_TTL = 60.0


def auto_style_live() -> bool:
    """AUTO trades on its own picks (news/AI checks enforced) unless JARVIS_AUTO_STYLE_LIVE is set to
    0/false/no/off, which makes it shadow-only. On by default since 2026-11-23 (user: every feature live)."""
    return os.environ.get("JARVIS_AUTO_STYLE_LIVE", "1").strip().lower() not in ("0", "false", "no", "off")


def strat_name(x: Any) -> str:
    """Strategy enums and their stored str() forms ("StrategyType.X") compare as the bare name."""
    return str(getattr(x, "value", x) or "UNKNOWN").split(".")[-1].upper()


def _style_of(row: Dict[str, Any]) -> str:
    r = row.get("reasoning")
    try:
        r = json.loads(r) if isinstance(r, str) else (r or {})
    except (TypeError, ValueError):
        r = {}
    return str((r or {}).get("trade_style") or "").upper() if isinstance(r, dict) else ""


def r_multiple(row: Dict[str, Any]) -> Optional[float]:
    """Realised R of a closed trade; None when it can't be measured.

    Net R (P&L over all deals / dollar risk at the entry stop, analytics.performance.net_r_multiple)
    when the row carries P&L and size; the price R from the final exit only as a fallback, since it
    misreads a position half-closed at +1R and ignores costs."""
    from jarvis.analytics.performance import net_r_multiple
    pnl = row.get("realized_pnl", row.get("pnl"))
    size = row.get("volume", row.get("lots"))
    net = net_r_multiple(row.get("symbol"), row.get("entry_price"), row.get("sl"), size, pnl)
    if net is not None:
        return net
    try:
        entry, exit_, sl = float(row["entry_price"]), float(row["exit_price"]), float(row["sl"])
    except (KeyError, TypeError, ValueError):
        return None
    risk = abs(entry - sl)
    if not (risk > 0 and math.isfinite(exit_)):
        return None
    sign = 1.0 if str(row.get("trade_type", "")).upper() == "BUY" else -1.0
    return sign * (exit_ - entry) / risk


def _stats(rs: List[float]) -> Tuple[int, float, float]:
    n = len(rs)
    if not n:
        return 0, 0.0, 0.0
    wins, losses = sum(r for r in rs if r > 0), -sum(r for r in rs if r < 0)
    return n, sum(rs) / n, (wins / losses if losses > 0 else float("inf") if wins > 0 else 0.0)


def score(symbol: str, style: str, strategy: str, rs: List[float], prior=None, source: str = "symbol") -> Dict[str, Any]:
    p = float(prior.weight(style, symbol)) if prior is not None else 0.5
    n, exp, pf = _stats(rs)
    raw = 0.5 + 0.5 * math.tanh(exp / 0.25)
    s = p + (raw - p) * n / (n + SHRINK_K)
    return {"style": style, "strategy": strategy, "score": round(s, 4), "n": n, "expectancy_r": round(exp, 3),
            "profit_factor": None if math.isinf(pf) else round(pf, 2), "prior": round(p, 4),
            "source": source if n else "backtest", "excluded": n >= EXCLUDE_MIN_TRADES and exp < 0}


def rank(symbol: str, regime: Optional[str], trades: Iterable[Dict[str, Any]], prior=None) -> List[Dict[str, Any]]:
    """Every (style, strategy) seen live for `symbol`, best score first."""
    sym = str(symbol).upper()
    pooled: Dict[Tuple[str, str], List[float]] = defaultdict(list)
    by_regime: Dict[Tuple[str, str], List[float]] = defaultdict(list)
    for t in trades:
        if str(t.get("symbol", "")).upper() != sym:
            continue
        r, style = r_multiple(t), _style_of(t)
        if r is None or not style:
            continue
        key = (style, strat_name(t.get("strategy")))
        pooled[key].append(r)
        if regime and str(t.get("regime") or "") == regime:
            by_regime[key].append(r)
    out = []
    for (style, strat), rs in pooled.items():
        reg = by_regime[(style, strat)]
        use_regime = len(reg) >= REGIME_MIN_TRADES
        out.append(score(sym, style, strat, reg if use_regime else rs, prior, "regime" if use_regime else "symbol"))
    return sorted(out, key=lambda d: d["score"], reverse=True)


def live_allowed(c: Any, equity: float = 0.0) -> Optional[str]:
    """Why AUTO must not pick candidate `c` live, or None: the deployment gate for its symbol x
    style, then whether the account can carry its stop at the broker minimum lot (the same cap the
    sizer enforces). A pick the gate or sizer would refuse cost the symbol its trade that sweep."""
    from jarvis.backtesting.exit_geometry import deployment_refusal
    style = str(getattr(c, "trade_style", "") or "").upper()
    why = deployment_refusal(c.symbol, style)
    if why:
        return "refused_by_gate"
    from jarvis.backtesting.exit_geometry import primary_style
    from jarvis.market.data_feed import normalise_style
    sym, norm = str(c.symbol).upper(), normalise_style(style)
    d = getattr(c, "decision_obj", None)
    bal = float(equity or 0.0)
    entry, sl = float(getattr(d, "entry_price", 0.0) or 0.0), float(getattr(d, "stop_loss", 0.0) or 0.0)
    if bal > 0 and entry > 0 and sl > 0:
        from jarvis.data.symbol_registry import LIVE_SPECS, get_dollar_risk_per_price_unit, resolve
        from jarvis.risk.account_tier import min_lot_risk_cap
        # The broker's own minimum lot: it is 0.1 on the cash indices, so a hard-coded 0.01 called
        # index styles affordable that the sizer then refused.
        vol_min = float((LIVE_SPECS.get(resolve(c.symbol).canonical) or {}).get("volume_min") or 0.01)
        risk = abs(entry - sl) * float(get_dollar_risk_per_price_unit(c.symbol) or 0.0) * vol_min
        if risk > min_lot_risk_cap(bal, c.symbol, style)[0] + 1e-9:
            _UNAFFORDABLE[(sym, norm)] = (bal, time.time())
            return "unaffordable"
        _UNAFFORDABLE.pop((sym, norm), None)
    # One style per symbol, among the styles this account can carry: a primary whose last setup was
    # unaffordable at this equity (within a day) hands over to the next-best train cell.
    now = time.time()
    skip = {st for (s, st), (eq, at) in _UNAFFORDABLE.items()
            if s == sym and now - at < UNAFFORDABLE_TTL_S and bal <= eq + 1e-9}
    primary = primary_style(c.symbol, skip=skip)
    if primary is not None and norm != normalise_style(primary):
        return "not_primary_style"
    return None


# (symbol, style) -> (equity, time) of the last setup the min-lot cap refused.
_UNAFFORDABLE: Dict[Tuple[str, str], Tuple[float, float]] = {}
UNAFFORDABLE_TTL_S = 86400.0


def choose(symbol: str, candidates: List[Any], ranking: List[Dict[str, Any]], prior=None,
           allowed: Optional[Callable[[Any], Optional[str]]] = None) -> Dict[str, Any]:
    """Among this cycle's actionable candidates for `symbol`, keep the one with the best
    arbiter utility x earned score. `allowed(c)` returning a reason skips that candidate (counted
    in detail["skipped"]). Returns {"pick": candidate|None, "detail": {...}}."""
    by_key = {(r["style"], r["strategy"]): r for r in ranking}
    best, best_val, best_info, considered = None, -1.0, None, 0
    skipped: Dict[str, int] = {}
    for c in candidates:
        if c.symbol.upper() != symbol.upper() or not c.is_actionable or c.bias not in ("BUY", "SELL"):
            continue
        considered += 1
        if allowed is not None:
            why = allowed(c)
            if why:
                skipped[why] = skipped.get(why, 0) + 1
                continue
        st = strat_name(c.strategy)
        info = by_key.get((c.trade_style.upper(), st)) or score(symbol, c.trade_style.upper(), st, [], prior)
        if info["excluded"]:
            continue
        val = max(0.0, float(c.utility_score or 0.0)) * info["score"]
        if val > best_val:
            best, best_val, best_info = c, val, info
    if best is None:
        why = ("no actionable setup" if not considered
               else "every actionable style is refused by the gate or unaffordable" if sum(skipped.values()) == considered
               else "every actionable style/strategy is excluded by its live record")
        return {"pick": None, "detail": {"reason": why, "considered": considered, "skipped": skipped}}
    return {"pick": best, "detail": dict(best_info, bias=best.bias, utility=round(float(best.utility_score or 0.0), 3),
                                         considered=considered, skipped=skipped, reason="best utility x earned score")}


class AutoStyleSelector:
    """Holds the closed-trade history and backtest prior, refreshed at most once a minute."""

    def __init__(self, trade_memory=None, prior=None, execution_mode: Optional[str] = None):
        self._memory, self._prior, self._trades, self._at = trade_memory, prior, [], 0.0
        self._mode = str(execution_mode).lower() if execution_mode else None

    def _load(self) -> List[Dict[str, Any]]:
        if time.time() - self._at > _CACHE_TTL:
            try:
                rows = [t for t in (self._memory.fetch_all_trades() if self._memory else [])
                        if t.get("exit_price") is not None]
                self._trades = self._only_this_mode(rows) if self._mode else rows
            except Exception:
                self._trades = []
            if self._prior is None:
                try:
                    from jarvis.intelligence.mode_aggregator import ModeReliabilityModel
                    self._prior = ModeReliabilityModel.from_report()
                except Exception:
                    self._prior = None
            self._at = time.time()
        return self._trades

    def _only_this_mode(self, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Keep trades the journal confirms were taken in this engine's mode, with the journal's net
        P&L and size. trade_memory has no mode or account column, so paper, demo and old 'live'-
        labelled rows were pooled into one record."""
        import sqlite3
        from jarvis.config.paths import resolve_db_path
        con = sqlite3.connect(f"file:{resolve_db_path('jarvis_history.db')}?mode=ro", uri=True)
        try:
            from jarvis.analytics.performance import entry_stop_sql
            by_ticket = {int(t): (str(m or "").lower(), p, v, s) for t, m, p, v, s in con.execute(
                f"SELECT ticket, execution_mode, realized_pnl, volume, {entry_stop_sql(con)} FROM executed_trades "
                "WHERE ticket IS NOT NULL AND COALESCE(regime, '') <> 'FORWARD_TEST'").fetchall()}
        finally:
            con.close()
        out = []
        for r in rows:
            j = by_ticket.get(int(r.get("ticket") or 0))
            if j is None or j[0] != self._mode:
                continue
            out.append(dict(r, realized_pnl=j[1] if j[1] is not None else r.get("pnl"),
                            volume=j[2] if j[2] else r.get("lots"), sl=j[3] or r.get("sl")))
        return out

    def choose(self, symbol: str, candidates: List[Any],
               allowed: Optional[Callable[[Any], Optional[str]]] = None) -> Dict[str, Any]:
        trades = self._load()
        regime = next((c.regime for c in candidates if c.symbol.upper() == symbol.upper() and c.is_actionable), None)
        return choose(symbol, candidates, rank(symbol, regime, trades, self._prior), self._prior, allowed)
