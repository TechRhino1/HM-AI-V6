"""Regression tests for Gold risk management, FT_GAS stop handling, and demo-override SELL dispatch."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

from jarvis.config.settings import SETTINGS, consistent_floor
from jarvis.data.schemas import (
    LiquidityContext,
    MarketContext,
    MarketRegime,
    MomentumContext,
    RegimeOutput,
    SessionContext,
    StructureContext,
    VolatilityContext,
)
from jarvis.forward_tests import gold_asia as ga
from jarvis.intelligence.dynamic_levels import DynamicRiskAndLevelsEngine
from jarvis.intelligence.institutional_entry_engine import cap_sl_distance


def test_gold_asia_real_leg_never_moves_its_stop():
    # No lock beat holding to 10:00 in replay (reports/GOLD_LOCK_SOL_PREREG_2026-12-15.md): the module must not edit the SL.
    import inspect
    assert "modify_position" not in inspect.getsource(ga)


def test_gold_intraday_sl_capped_to_fit_3_5pct_risk_cap():
    assert cap_sl_distance("XAUUSD", "SCALP", 27.0, 0.25, 3732.0) == 10.25
    assert cap_sl_distance("XAUUSD", "DAY_TRADING", 22.23, 0.25, 3732.0) == 12.75
    assert cap_sl_distance("XAUUSD", "SWING", 18.0, 0.25, 3732.0) == 18.0

    # DynamicRiskAndLevelsEngine respects 14pt+spread cap on DAY_TRADING Gold SELL
    import pandas as pd, numpy as np
    df = pd.DataFrame({
        "time": [1_700_000_000 + i * 900 for i in range(30)],
        "open": np.full(30, 3735.0),
        "high": np.full(30, 3762.0),
        "low": np.full(30, 3725.0),
        "close": np.full(30, 3732.0),
        "tick_volume": np.full(30, 100.0),
    })
    ctx = MarketContext(
        symbol="XAUUSD",
        timestamp=datetime.now(timezone.utc),
        ask=3732.25,
        bid=3732.00,
        current_price=3732.10,
        structure=StructureContext(bias="BEARISH", supply_zone=(3755.0, 3762.0), demand_zone=(3685.0, 3690.0)),
        liquidity=LiquidityContext(buy_side_liquidity=3758.0, sell_side_liquidity=3695.0),
        volatility=VolatilityContext(atr=12.0, current_spread_pips=25.0),
        momentum=MomentumContext(trend_score=-45.0, adx=28.0),
        session=SessionContext(is_prime_session=True),
        trade_style="DAY_TRADING",
    )
    regime = RegimeOutput(primary_regime=MarketRegime.TREND_BEAR, probabilities={"TREND_BEAR": 0.85}, confidence=0.85)
    lv = DynamicRiskAndLevelsEngine().calculate_levels(
        ctx, regime, tentative_bias="SELL", trade_style="DAY_TRADING", mtf_data={"M15": df, "H1": df}
    )
    assert lv["risk_dist"] <= 12.80
    assert lv["rr_ratio"] >= 1.8


def test_consistent_floor_honors_demo_override_with_measured_required(monkeypatch):
    monkeypatch.setattr(SETTINGS.gates, "consistent_probability_gates", True)
    demo_sell = SimpleNamespace(
        quality_gate=SimpleNamespace(consistent={"passes": False, "required": 0.2905, "demo_override": True})
    )
    real_sell = SimpleNamespace(
        quality_gate=SimpleNamespace(consistent={"passes": False, "required": 0.2905})
    )
    assert consistent_floor(demo_sell, 0.45) == 0.2905
    assert consistent_floor(real_sell, 0.45) == 0.45
