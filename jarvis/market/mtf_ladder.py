"""One M1-to-D1 read per symbol (2026-12-04).

Each frame is read with the engines the live path already uses: the structure bias, refined by
the EMA20/50 check, averaged with the momentum trend score. The six reads are weighted into one
score from -100 (every frame down) to +100 (every frame up). Real closed bars only: a frame that
is missing or too short gives NO read (never a partial or filled-in one).

The score is NOT a measured predictor. Four earlier multi-timeframe gates and 149 M1/M5 overlays
failed after costs (reports/ROUND5_RESULTS, LOWTF_RESEARCH). It is therefore enforced on demo and
only recorded on a live account (trading.mtf_ladder), with thresholds fixed in advance, not tuned.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

import pandas as pd

FRAMES = (("D1", 25), ("H4", 25), ("H1", 20), ("M15", 15), ("M5", 10), ("M1", 5))  # weights sum to 100
BARS = 300
MIN_BARS = 60
AGAINST, MEDIUM, FULL = -20.0, 30.0, 60.0  # score in the trade's direction
HOLD_SEC = 900.0  # an "against" read holds its veto this long (one M15 bar): the score flickers at the limit


def refine_bias_with_ema(df: pd.DataFrame, bias: str) -> str:
    """Structure bias corrected by price vs EMA20/50 (moved verbatim from market_context)."""
    if df is not None and not df.empty and len(df) >= 20 and "close" in df.columns:
        c = df["close"]
        c_last = float(c.iloc[-1])
        ema20 = float(c.ewm(span=20, adjust=False).mean().iloc[-1])
        ema50 = float(c.ewm(span=min(50, len(df)), adjust=False).mean().iloc[-1])
        # Direct moving average trend direction (prevents neutral blindness in clear trends)
        if c_last < min(ema20, ema50) and ema20 <= ema50:
            return "BEARISH"
        elif c_last > max(ema20, ema50) and ema20 >= ema50:
            return "BULLISH"
        elif bias == "BEARISH":
            if c_last > max(ema20, ema50) and ema20 > ema50:
                return "BULLISH"
            elif c_last > ema20:
                return "NEUTRAL"
        elif bias == "BULLISH":
            if c_last < min(ema20, ema50) and ema20 < ema50:
                return "BEARISH"
            elif c_last < ema20:
                return "NEUTRAL"
        elif bias == "NEUTRAL":
            if c_last < ema20 and ema20 <= ema50:
                return "BEARISH"
            elif c_last > ema20 and ema20 >= ema50:
                return "BULLISH"
    return bias


def read_ladder(fetch: Callable[[str, str], Any], symbol: str, structure_engine=None,
                momentum_engine=None) -> Optional[Dict[str, Any]]:
    """{"score": -100..100, "frames": {tf: {"bias", "trend", "read"}}}, or None when any frame is
    missing. `fetch(symbol, timeframe)` returns that frame's closed bars."""
    if structure_engine is None:
        from jarvis.market.market_structure import MarketStructureEngine
        structure_engine = MarketStructureEngine()
    if momentum_engine is None:
        from jarvis.market.momentum import MomentumEngine
        momentum_engine = MomentumEngine()
    frames: Dict[str, Dict[str, Any]] = {}
    score = 0.0
    for tf, weight in FRAMES:
        df = fetch(symbol, tf)
        if df is None or len(df) < MIN_BARS:
            return None
        bias = refine_bias_with_ema(df, structure_engine.analyze_structure(df).bias)
        trend = float(getattr(momentum_engine.analyze_momentum(df), "trend_score", 0.0) or 0.0)
        read = 0.5 * (100.0 if bias == "BULLISH" else -100.0 if bias == "BEARISH" else 0.0) + 0.5 * trend
        frames[tf] = {"bias": bias, "trend": round(trend, 1), "read": round(read, 1)}
        score += weight / 100.0 * read
    return {"score": round(score, 1), "frames": frames}


def verdict(ladder: Optional[Dict[str, Any]], side: Any) -> Optional[Dict[str, Any]]:
    """How the read treats a BUY or SELL: {"side_score", "tier", "mult", "veto"}. The same rule for
    both sides. None when there is no read or no side."""
    side = str(side or "").upper()
    if not ladder or side not in ("BUY", "SELL"):
        return None
    s = float(ladder["score"]) * (1.0 if side == "BUY" else -1.0)
    if s <= AGAINST:
        tier, mult = "against", 0.0
    elif s < MEDIUM:
        tier, mult = "small", 0.5
    elif s < FULL:
        tier, mult = "medium", 0.75
    else:
        tier, mult = "full", 1.0
    return {"side_score": round(s, 1), "tier": tier, "mult": mult, "veto": tier == "against"}


def hold_veto(seen: Dict[Any, float], symbol: str, side: str, v: Dict[str, Any], now: float) -> Dict[str, Any]:
    """Keep vetoing a side until its reads have stayed clear for HOLD_SEC. `seen` holds the time of each
    symbol and side's last "against" read."""
    if v["tier"] == "against":
        seen[(symbol, side)] = now
    elif not v["veto"] and now - seen.get((symbol, side), float("-inf")) < HOLD_SEC:
        return {**v, "tier": "against_held", "mult": 0.0, "veto": True}
    return v


def ladder_mode(run_mode: Any) -> str:
    """off | shadow | enforce. "auto" (the default) enforces on demo and only records elsewhere."""
    from jarvis.config.settings import SETTINGS
    m = str(getattr(SETTINGS.trading, "mtf_ladder", "auto") or "auto").lower()
    if m == "auto":
        return "enforce" if str(run_mode or "").lower() == "demo" else "shadow"
    return m if m in ("off", "shadow", "enforce") else "shadow"
