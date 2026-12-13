"""One direction for BTC and ETH: the H4 trend, the same definition the chart uses for its trend state.

It describes the trend and is NOT a tested prediction: in the pre-registered 2025-26 test
(reports/CRYPTO_DIRECTION_RESULT_2026-12-13.md) trading it lost 13 bp a day after costs. So it is shown on the chart and
journaled on paper, and it never opens a trade. The one thing that reaches the engine is `block_disagreement`, which only
blocks: BTC and ETH move together in 83-88% of bars, so opposite calls on one style mean at least one is wrong.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

PAIR = ("BTCUSD", "ETHUSD")
TF = "H4"
CHECK = "BTC/ETH Direction Agreement"
VETO = "BTC_ETH_DISAGREE"
NOTE = "Trend on H4, not a tested prediction: trades that followed it won 42% of the time in 2025-26 and lost after costs."
MIN_BARS = 200


def trend(closes: Sequence[float]) -> Optional[str]:
    """up / down / mixed from CLOSED H4 closes, oldest first; None without enough history."""
    if len(closes) < MIN_BARS:
        return None
    from jarvis.markets.levels import _ema, _trend_state
    ema = _ema(list(closes), 50)
    return _trend_state(closes[-1], ema[-1], ema[-6])


def view(symbol: str, closes_of: Callable[[str], Sequence[float]]) -> Optional[Dict[str, Any]]:
    """Both coins' trend for the chart of either; None for any other symbol. A coin without data reads None."""
    if symbol not in PAIR:
        return None
    out: Dict[str, Optional[str]] = {}
    for s in PAIR:
        try:
            out[s] = trend(closes_of(s))
        except Exception:  # noqa: BLE001 - no bars for one coin: no call for it
            out[s] = None
    return {"tf": TF, "call": out[symbol], "pair": out, "disagree": set(out.values()) == {"up", "down"}, "note": NOTE}


def block_disagreement(candidates: Iterable[Any]) -> List[Any]:
    """Where the engine has BTC and ETH on opposite sides in the same style, neither may open. Returns the blocked ones."""
    side: Dict[str, Dict[str, Any]] = {}
    for c in candidates:
        sym = str(c.symbol).upper()
        if sym in PAIR and c.bias in ("BUY", "SELL"):
            side.setdefault(c.trade_style, {})[sym] = c
    blocked = []
    for pair in side.values():
        if len(pair) < 2 or pair[PAIR[0]].bias == pair[PAIR[1]].bias:
            continue
        for c in pair.values():
            d = c.decision_obj
            c.is_actionable = False
            d.dispatch_vetoes = [*(getattr(d, "dispatch_vetoes", None) or []), VETO]
            gate = getattr(d, "quality_gate", None)
            if gate is not None:
                gate.failing_reasons = [CHECK, *(gate.failing_reasons or [])]
            blocked.append(c)
    return blocked
