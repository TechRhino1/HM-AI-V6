"""Tail risk of the open book: one-day expected shortfall and a gap stress.

Shown and alerted, not a blocking limit. The shortfall is a historical simulation on real daily
bars only: a symbol without them makes the number unavailable (None), never an estimate. A position's
simulated day loses at most what is left to its broker stop; stops that gap are the stress figure.
"""
from datetime import datetime, timezone
from math import ceil
import threading
from typing import Any, Callable, Dict, Iterable, Optional, Sequence, Tuple

BARS = 250          # daily returns replayed against today's positions
MIN_BARS = 60
LEVEL = 0.975       # Basel market-risk standard
GAP_MULTIPLE = 3.0  # a non-crypto stop is assumed to fill at three times its distance

_MEMO_LOCK = threading.Lock()
_memo: Dict[Tuple, Any] = {}


def expected_shortfall(pnl: Sequence[float], level: float = LEVEL) -> float:
    """Mean of the worst (1 - level) share of outcomes, as a positive loss (0 when that tail is a gain)."""
    worst = sorted(pnl)[: max(1, ceil(len(pnl) * (1.0 - level) - 1e-9))]  # 200 x 0.025 is 5, not 5.000000000000004
    return max(0.0, -sum(worst) / len(worst))


def from_feed(data_feed: Any) -> Callable[[str], Any]:
    """Daily bars for one symbol from the engine's feed; None when they are missing or generated."""
    def bars(symbol: str):
        df = data_feed.fetch_rates(symbol, timeframe="D1", num_bars=BARS + 1)
        if df is None or len(df) == 0 or (getattr(df, "attrs", None) or {}).get("data_source") == "SYNTHETIC_FALLBACK":
            return None
        return df
    return bars


def _day_moves(symbol: str, daily_bars: Callable[[str], Any]):
    """Last BARS daily closes' price moves for one symbol, cached per day (the bars only change at the
    daily close); None when there are no real bars (not cached, so the next pass retries)."""
    import pandas as pd
    import pandas.api.types as ptypes
    key = (datetime.now(timezone.utc).date(), symbol)
    with _MEMO_LOCK:
        if key in _memo:
            return _memo[key]
    df = daily_bars(symbol)
    if df is None or len(df) < MIN_BARS + 1:
        return None
    t_raw = df["time"]
    t_dt = pd.to_datetime(t_raw, unit="s", utc=True) if ptypes.is_numeric_dtype(t_raw) else pd.to_datetime(t_raw, utc=True)
    close = pd.Series(df["close"].astype(float).values, index=t_dt.dt.tz_convert(None).dt.normalize())
    moves = close.pct_change().dropna().tail(BARS) * float(close.iloc[-1])
    with _MEMO_LOCK:
        if len(_memo) >= 64:
            _memo.clear()
        _memo[key] = moves
    return moves


def _loss_to_stop(p: Any, per_unit: float) -> Optional[float]:
    """Loss from the current price to the broker stop (0 when the stop locks in a gain); None without a stop."""
    sl = float(getattr(p, "sl", 0.0) or 0.0)
    if sl <= 0:
        return None
    px = float(getattr(p, "current_price", 0.0) or p.open_price)
    dist = (px - sl) if str(p.type).upper() == "BUY" else (sl - px)
    return max(0.0, dist) * float(p.volume) * per_unit


def _shortfall(positions: list, daily_bars: Callable[[str], Any]) -> Tuple[Optional[float], int, str]:
    from jarvis.data.symbol_registry import get_dollar_risk_per_price_unit
    pnl = None
    for p in positions:
        moves = _day_moves(p.symbol, daily_bars)
        if moves is None:
            return None, 0, f"no real daily bars for {p.symbol}"
        side = 1.0 if str(p.type).upper() == "BUY" else -1.0
        per_unit = get_dollar_risk_per_price_unit(p.symbol)
        leg = moves * side * float(p.volume) * per_unit
        cap = _loss_to_stop(p, per_unit)
        if cap is not None:
            leg = leg.clip(lower=-cap)  # a day past the stop closes the trade there; gaps are the stress test's job
        pnl = leg if pnl is None else pnl.add(leg, fill_value=0.0)  # a day one market was closed moves it by 0
    return expected_shortfall(list(pnl)), len(pnl), ""


def book_tail_risk(positions: Iterable[Any], daily_bars: Callable[[str], Any], equity: float) -> Dict[str, Any]:
    from jarvis.data.symbol_registry import resolve
    from jarvis.observability.system_monitor import position_risk_usd
    positions = list(positions)
    stress = sum(position_risk_usd(p) * (1.0 if getattr(resolve(p.symbol), "is_crypto", False) else GAP_MULTIPLE)
                 for p in positions)
    es, days, detail = (_shortfall(positions, daily_bars) if positions else (0.0, 0, ""))
    return _result(es, days, detail, stress, equity, len(positions))


def _result(es, days, detail, stress, equity, n) -> Dict[str, Any]:
    pct = (lambda v: round(v / equity * 100.0, 2) if equity > 0 else 0.0)
    return {"positions": n, "level": LEVEL, "days": days, "detail": detail,
            "es_usd": None if es is None else round(es, 2), "es_pct": None if es is None else pct(es),
            "stress_loss_usd": round(stress, 2), "stress_loss_pct": pct(stress), "gap_multiple": GAP_MULTIPLE}
