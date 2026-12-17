"""Symbol-specific market-condition ("conduction") assessment.

This does NOT create an edge. Every symbol in the live record currently has negative
expectancy (`tools/research/live_symbol_evidence.py`: 0 of 21 eligible), and no
condition→outcome mapping has been validated. What this module does is:

  1. turn the indicators the engine already computes into one per-symbol reading of
     whether the market is CLEAN enough to trade (clear structure, normal volatility,
     acceptable spread, liquid session);
  2. ride on each decision journal row, so a condition can later be tested on FRESH forward data;
  3. expose a gate that is OFF until such a test passes (VALIDATED = False).

A hostile-condition veto reduces losses even with negative expectancy because it trades
less. A conducive reading is permission to *consider* a setup, never evidence of profit.
Promotion requires a pre-registered, out-of-sample condition study (see the report).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from jarvis.data.symbol_registry import is_registered, resolve

VALIDATED = False  # a condition gate may not veto/allow orders until its own prereg passes
CONDUCE_MIN = 60   # fixed before any forward validation; changing it needs a new prereg
HARD_BLOCK_MIN_QUALITY = 50.0
SPREAD_ATR_LIMIT = 0.20   # spread > 20% of ATR: cost dominates a typical move


@dataclass
class Conduction:
    symbol: str
    score: int
    conducive: bool
    reasons: List[str] = field(default_factory=list)
    features: Dict[str, Any] = field(default_factory=dict)
    hard_block: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return {"symbol": self.symbol, "score": self.score, "conducive": self.conducive,
                "reasons": self.reasons, "features": self.features, "hard_block": self.hard_block,
                "validated": VALIDATED}


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def assess(context: Any, regime: Any = None) -> Conduction:
    """Pure assessment from an existing MarketContext (no I/O, no new indicators)."""
    sym = str(getattr(context, "symbol", "") or "UNKNOWN")
    v = getattr(context, "volatility", None)
    m = getattr(context, "momentum", None)
    s = getattr(context, "structure", None)
    sess = getattr(context, "session", None)
    reasons: List[str] = []
    hard = False

    adx = float(getattr(m, "adx", 0.0) or 0.0)
    di_gap = abs(float(getattr(m, "plus_di", 0.0) or 0.0) - float(getattr(m, "minus_di", 0.0) or 0.0))
    bias = str(getattr(s, "bias", "NEUTRAL") or "NEUTRAL").upper()
    clarity = 0
    if adx >= 25:
        clarity += 2; reasons.append(f"ADX {adx:.0f}: clear directional strength")
    elif adx >= 20:
        clarity += 1; reasons.append(f"ADX {adx:.0f}: developing direction")
    if di_gap >= 10:
        clarity += 1; reasons.append(f"DI spread {di_gap:.0f}: directional pressure")
    if bias in ("BULLISH", "BEARISH"):
        clarity += 1; reasons.append(f"structure bias {bias}")
    if getattr(s, "bos", False) or getattr(s, "choch", False):
        clarity += 1; reasons.append("confirmed break of structure / change of character")

    vstate = str(getattr(v, "state", "NORMAL") or "NORMAL").upper()
    vol = 0
    if vstate == "NORMAL":
        vol += 2; reasons.append("volatility normal")
    elif vstate == "COMPRESSION":
        vol += 1; reasons.append("volatility compressed (expansion risk)")
    elif vstate == "EXPANSION":
        vol -= 1; reasons.append("volatility expanding (wide stops)")
    elif vstate == "EXTREME":
        vol -= 3; hard = True; reasons.append("volatility EXTREME: hostile")
    if getattr(v, "volatility_spike_breaker", False):
        vol -= 3; hard = True; reasons.append("volatility spike breaker active")
    if getattr(v, "is_excessive_spread", False):
        vol -= 3; hard = True; reasons.append("broker spread excessive")

    spread_pips = float(getattr(context, "live_spread_pips", 0.0) or 0.0
                        or getattr(v, "current_spread_pips", 0.0) or 0.0)
    # Both sides in price: the spread in the symbol's own pips (gold 0.1, JPY 0.01, indices 1.0), ATR from
    # atr_percent. An unregistered symbol or a missing ATR skips the check (no invention).
    atr_pct = float(getattr(v, "atr_percent", 0.0) or 0.0)
    price = abs(float(getattr(context, "current_price", 0.0) or 0.0))
    atr = atr_pct / 100.0 * price
    spread_atr = round(spread_pips * resolve(sym).pip_size / atr, 4) if atr > 0 and is_registered(sym) else None
    cost = 0
    if spread_atr is not None:
        if spread_atr > SPREAD_ATR_LIMIT:
            cost -= 3; hard = True; reasons.append(f"spread {spread_atr:.0%} of ATR > {SPREAD_ATR_LIMIT:.0%}: cost dominates")
        elif spread_atr < 0.08:
            cost += 2; reasons.append(f"spread {spread_atr:.0%} of ATR: cost-efficient")

    prime = bool(getattr(sess, "is_prime_session", False))
    session_name = str(getattr(sess, "current_session", "OFF_HOURS") or "OFF_HOURS")
    timing = 2 if prime else (-1 if session_name in ("ASIAN", "OFF_HOURS") else 0)
    reasons.append(f"{session_name} session" + (" (prime)" if prime else ""))

    quality = float(getattr(context, "context_quality", 100.0) or 0.0)
    if quality < HARD_BLOCK_MIN_QUALITY:
        hard = True; reasons.append(f"context quality {quality:.0f} < {HARD_BLOCK_MIN_QUALITY:.0f}")

    score = int(_clamp(50 + 6 * clarity + 5 * vol + 3 * cost + 3 * timing, 0, 100))
    conducive = (not hard) and score >= CONDUCE_MIN
    if conducive:
        reasons.insert(0, f"score {score} >= {CONDUCE_MIN}: clean conditions to consider a setup")
    elif not hard:
        reasons.insert(0, f"score {score} < {CONDUCE_MIN}: conditions not clean enough")
    return Conduction(sym, score, conducive, reasons,
                      {"adx": round(adx, 1), "di_gap": round(di_gap, 1), "bias": bias,
                       "volatility_state": vstate, "spread_atr": spread_atr,
                       "session": session_name, "prime": prime, "context_quality": quality},
                      hard)


def gate(c: Conduction) -> Optional[str]:
    """A veto reason for hostile conditions, or None. OFF until VALIDATED: before a
    pre-registered condition study passes, this never blocks a real order."""
    if not VALIDATED:
        return None
    if c.hard_block:
        return "CONDUCTION_HOSTILE: " + "; ".join(c.reasons)
    if not c.conducive:
        return f"CONDUCTION_NOT_CLEAN: score {c.score} < {CONDUCE_MIN}"
    return None
