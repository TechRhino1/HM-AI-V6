"""Per-symbol market conduction: descriptive, shadow-only until validated."""
import json
from types import SimpleNamespace

import pytest

from jarvis.intelligence import symbol_market_conduction as C


def _ctx(**over):
    base = {
        "symbol": "EURUSD", "current_price": 1.10, "live_spread_pips": 0.5,
        "context_quality": 100.0,
        "volatility": SimpleNamespace(atr=0.005, atr_percent=0.45, state="NORMAL",
                                      current_spread_pips=0.5, is_excessive_spread=False,
                                      volatility_spike_breaker=False),
        "momentum": SimpleNamespace(adx=28.0, plus_di=32.0, minus_di=18.0),
        "structure": SimpleNamespace(bias="BULLISH", bos=True, choch=False),
        "session": SimpleNamespace(current_session="LONDON", is_prime_session=True),
    }
    base.update(over)
    return SimpleNamespace(**base)


def test_clean_symbol_is_conducive_with_reasons():
    c = C.assess(_ctx())
    assert c.conducive is True and c.hard_block is False
    assert c.score >= C.CONDUCE_MIN
    assert any("prime" in r for r in c.reasons)


def test_excessive_spread_is_a_hard_block_even_with_a_high_score():
    ctx = _ctx()
    ctx.volatility.is_excessive_spread = True
    c = C.assess(ctx)
    assert c.hard_block is True and c.conducive is False
    assert any("spread" in r.lower() for r in c.reasons)


def test_extreme_volatility_is_a_hard_block():
    ctx = _ctx()
    ctx.volatility.state = "EXTREME"
    c = C.assess(ctx)
    assert c.hard_block is True and c.conducive is False


def test_low_context_quality_is_a_hard_block():
    c = C.assess(_ctx(context_quality=20.0))
    assert c.hard_block is True and c.conducive is False


def test_gate_is_off_until_validated(monkeypatch):
    c = C.assess(_ctx())
    assert C.gate(c) is None
    monkeypatch.setattr(C, "VALIDATED", True)
    c2 = C.assess(_ctx(context_quality=20.0))
    assert C.gate(c2) is not None and "CONDUCTION" in C.gate(c2)


@pytest.mark.parametrize("symbol,price,atr,spread_pips,ratio", [
    ("XAUUSD", 3660.0, 6.0, 2.6, 0.0433),        # pip 0.1: 26 cents of spread on a $6 ATR
    ("BTCUSD", 44000.0, 100.0, 3000.0, 0.30),    # pip 0.01: $30 on $100, cost dominates
    ("USDJPY", 160.0, 0.10, 0.8, 0.08),          # pip 0.01: JPY pairs were skipped
])
def test_spread_is_measured_in_the_symbols_own_pips(symbol, price, atr, spread_pips, ratio):
    ctx = _ctx(symbol=symbol, current_price=price, live_spread_pips=spread_pips)
    ctx.volatility.atr_percent = atr / price * 100
    c = C.assess(ctx)
    assert c.features["spread_atr"] == pytest.approx(ratio, abs=1e-3)
    assert c.hard_block is (ratio > C.SPREAD_ATR_LIMIT)


def test_a_reading_is_journaled_once_per_verdict_change(tmp_path, monkeypatch):
    """It used to be written on every scan: 49,970 rows (26 MB) in four hours on 2026-12-16."""
    from jarvis.config import runtime
    from jarvis.observability import decision_journal as dj
    monkeypatch.setattr(runtime, "is_offline", lambda: False)
    monkeypatch.setattr(dj, "_dir", lambda: str(tmp_path))
    monkeypatch.setattr(dj, "_LAST", {})
    calls = []
    real = C.assess
    monkeypatch.setattr(C, "assess", lambda ctx: calls.append(1) or real(ctx))
    d = SimpleNamespace(decision="WAIT", context=_ctx())
    for _ in range(5):
        dj.record({"symbol": "EURUSD", "trade_style": "SWING", "decision": d})
    rows = [json.loads(x) for p in tmp_path.glob("*.jsonl") for x in p.read_text().splitlines()]
    assert len(rows) == len(calls) == 1
    assert rows[0]["market_conduction"]["symbol"] == "EURUSD" and rows[0]["style"] == "SWING"
