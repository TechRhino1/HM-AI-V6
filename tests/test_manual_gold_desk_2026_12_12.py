"""Dashboard (manual desk) gold orders, 2026-12-12.

Levels: the engine caches ONE context per symbol for whatever style it last analysed (AUTO put
gold on SCALP/M5), and the desk's SWING plan was computed on it: live #2026503084 got a 6.89 stop
(0.85 x ATR(M15)) with a 4.26R target, and a BUY entry one spread above the ask. With no cached
context the levels came from generated bars. Trail: a desk trade inherited the engine-only
policies (exit_hold_symbols: never trail; gold's fixed_target_r: be/fast-cash/trail at 1e9, which
also drew a "TP1" at 6,890,003,720.6).
"""
from datetime import datetime, timezone

import pytest

from jarvis.application import state_manager as sm
from jarvis.data.schemas import (LiquidityContext, MarketContext, MomentumContext, PositionSnapshot,
                                 SessionContext, StructureContext, VolatilityContext)
from jarvis.intelligence.dynamic_levels import DynamicRiskAndLevelsEngine
from tests.test_exit_state_and_clamp_fixes import _monitor


def _ctx(style, atr, price=3720.0):
    return MarketContext(
        symbol="XAUUSD", timestamp=datetime.now(timezone.utc), current_price=price, bid=price, ask=price + 0.26,
        structure=StructureContext(bias="NEUTRAL"), liquidity=LiquidityContext(),
        volatility=VolatilityContext(atr=atr, current_spread_pips=2.6), momentum=MomentumContext(trend_score=0.0, adx=20.0),
        session=SessionContext(), trade_style=style)


@pytest.fixture
def cached(monkeypatch):
    box = {}
    monkeypatch.setattr(sm.GLOBAL_STATE, "get_market_context", lambda s: box.get("ctx"))
    return box


def test_engine_context_of_another_style_is_not_used_and_nothing_is_generated(cached):
    cached["ctx"] = _ctx("SCALP", atr=3.5)  # what the engine held at the 19:28 fill
    with pytest.raises(ValueError, match="no real SWING market data"):
        DynamicRiskAndLevelsEngine().calculate_manual_trade_levels("GOLD.i#", "BUY", 3720.6)


def test_levels_use_the_matching_context_and_the_fill_quote(cached):
    cached["ctx"] = swing = _ctx("SWING", atr=22.2)
    eng = DynamicRiskAndLevelsEngine()
    buy = eng.calculate_manual_trade_levels("GOLD.i#", "BUY", 3720.6)
    assert buy["entry_price"] == pytest.approx(3720.6)       # was ask + spread (3720.80)
    assert buy["sl"] < 3720.6 < buy["tp"]
    assert 3720.6 - buy["sl"] > 8.09                          # wider than one M15 ATR; live was 6.89
    sell = eng.calculate_manual_trade_levels("GOLD.i#", "SELL", 3720.34)
    assert sell["entry_price"] == pytest.approx(3720.34)
    assert sell["tp"] < 3720.34 < sell["sl"]
    assert swing.current_price == 3720.0 and swing.ask == 3720.26  # the engine's cached context untouched


def test_synthetic_bars_from_the_feed_are_refused(cached):
    import pandas as pd

    class Feed:
        def fetch_multi_timeframe(self, symbol, trade_style):
            df = pd.DataFrame({"open": [1.0], "high": [1.0], "low": [1.0], "close": [1.0]})
            df.attrs["data_source"] = "SYNTHETIC_FALLBACK"
            return {"primary": df}

    with pytest.raises(ValueError):
        DynamicRiskAndLevelsEngine().calculate_manual_trade_levels("GOLD.i#", "BUY", 3720.6, data_feed=Feed())


@pytest.fixture
def live_routing(monkeypatch):
    """Route exits as the live engine does (tests run offline, which skips the exit-mode routing)."""
    from jarvis.config import runtime
    from jarvis.execution import exit_policy
    monkeypatch.setattr(runtime, "is_offline", lambda: False)
    exit_policy._RESOLVED_POLICY_CACHE.clear()
    yield
    exit_policy._RESOLVED_POLICY_CACHE.clear()


def _desk(mon, client, symbol, entry, sl, px, mode, ticket=2026503084, atr=22.2):
    mon.set_manual_mode(ticket, mode)
    ctx, _ = mon._ctx_cache["XAUUSD"]
    ctx.volatility.atr = atr
    ctx.current_price, ctx.bid, ctx.ask = px, px, px + 0.26
    from jarvis.data.symbol_registry import resolve
    mon._ctx_cache[resolve(symbol).canonical] = mon._ctx_cache["XAUUSD"]
    pos = PositionSnapshot(ticket=ticket, symbol=symbol, type="BUY", volume=0.01, open_price=entry, current_price=px,
                           sl=sl, tp=entry + 4.26 * (entry - sl), profit=0.0, swap=0.0, commission=0.0,
                           open_time="2020-01-01T00:00:00+00:00", magic=888999, comment="HMAlgo2_ManualDesk")
    mon._manage_single_position(pos)
    return [c.kwargs.get("sl", c.args[1] if len(c.args) > 1 else None) for c in client.modify_position.call_args_list]


@pytest.mark.parametrize("mode", ["AUTO_PILOT", "TRAIL"])
def test_desk_gold_trails_even_when_the_exit_mode_is_not_the_lock(monkeypatch, live_routing, mode):
    from jarvis.config.settings import SETTINGS
    monkeypatch.setattr(SETTINGS.trading, "exit_mode", "legacy")  # gold's fixed target alone: all 1e9
    mon, client = _monitor({"sl": 3713.71, "volume_initial": 0.01})
    client.get_symbol_trading_spec.return_value = {"volume_min": 0.01, "volume_step": 0.001}
    sls = _desk(mon, client, "GOLD.i#", 3720.6, 3713.71, 3731.0, mode)  # +1.5R
    assert sls and max(sls) > 3720.6
    assert mon._position_milestones[2026503084]["tp1"] is None  # not entry + 1e9 R


def test_desk_trade_on_a_hold_list_symbol_still_trails(monkeypatch, live_routing):
    from jarvis.config.settings import SETTINGS
    monkeypatch.setattr(SETTINGS.trading, "exit_mode", "institutional_lock")  # the live setting
    # ETHUSD (hold list) resolves live to be_at_r=inf: #2018813830 peaked at +1.9R, no engine stop move.
    mon, client = _monitor({"sl": 1324.07, "volume_initial": 0.01})
    client.get_symbol_trading_spec.return_value = {"volume_min": 0.01, "volume_step": 0.01}
    sls = _desk(mon, client, "ETHUSD#", 1391.0, 1324.07, 1391.0 + 1.5 * 66.93, "AUTO_PILOT", ticket=2018813830, atr=45.0)
    assert sls and max(sls) > 1391.0


def test_protect_only_desk_trade_is_still_left_alone(live_routing):
    mon, client = _monitor({"sl": 3713.71, "volume_initial": 0.01})
    client.get_symbol_trading_spec.return_value = {"volume_min": 0.01, "volume_step": 0.001}
    assert not _desk(mon, client, "GOLD.i#", 3720.6, 3713.71, 3731.0, "PROTECT_ONLY")
