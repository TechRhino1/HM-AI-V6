"""Tests for SOLUSD# risk/profit optimization (SL/TP geometry + FT_SOL_H4 multi-day module)."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pandas as pd

from jarvis.config.settings import SETTINGS
from jarvis.data.schemas import (
    LiquidityContext,
    MarketContext,
    MarketRegime,
    MomentumContext,
    PositionSnapshot,
    RegimeOutput,
    SessionContext,
    StructureContext,
    VolatilityContext,
)
from jarvis.execution.position_monitor import JARVIS_MAGIC_NUMBER, PositionMonitorEngine
from jarvis.forward_tests.solusd_h4_trend import (
    SL_CAP_PCT,
    TAG,
    TP_RR,
    SOLUSDTrendH4ForwardTest,
    evaluate,
)
from jarvis.intelligence.dynamic_levels import DynamicRiskAndLevelsEngine
from jarvis.intelligence.institutional_entry_engine import cap_sl_distance
from jarvis.intelligence.symbol_profile_config import SYMBOL_PROFILES


def _make_df(closes, atr_spread=1.0):
    c = np.asarray(closes, dtype=float)
    return pd.DataFrame({
        "time": [1_700_000_000 + i * 14400 for i in range(len(c))],
        "open": c,
        "high": c + atr_spread,
        "low": c - atr_spread,
        "close": c,
        "tick_volume": np.full(len(c), 100.0),
    })


def test_solusd_sl_cap_and_tp_ceiling_allow_4r_targets():
    # SOLUSD SL cap tightened to 4% SCALP / 5% DAY / 6% SWING+HTF; BTCUSD unchanged (8% HTF)
    assert cap_sl_distance("SOLUSD", "SCALP", 10.0, 0.30, 58.0) == 58.0 * 0.04 + 0.30
    assert cap_sl_distance("SOLUSD", "DAY_TRADING", 10.0, 0.30, 58.0) == 58.0 * 0.05 + 0.30
    assert cap_sl_distance("SOLUSD", "H4_SWING", 10.0, 0.30, 58.0) == 58.0 * 0.06 + 0.30
    assert cap_sl_distance("BTCUSD", "H4_SWING", 10000.0, 20.0, 48000.0) == 3600.0 + 20.0

    # DynamicRiskAndLevelsEngine must allow SOLUSD to reach >= 3.5R within 28% ceiling (not clipped at 20%)
    engine = DynamicRiskAndLevelsEngine()
    ctx = MarketContext(
        symbol="SOLUSD",
        timestamp=datetime.now(timezone.utc),
        ask=58.15,
        bid=57.85,
        current_price=58.00,
        structure=StructureContext(bias="BEARISH", supply_zone=(64.0, 65.0), demand_zone=(41.0, 42.0)),
        liquidity=LiquidityContext(buy_side_liquidity=64.0, sell_side_liquidity=41.5),
        volatility=VolatilityContext(atr=2.0, current_spread_pips=30.0),
        momentum=MomentumContext(trend_score=-45.0, adx=28.0),
        session=SessionContext(is_prime_session=True),
        trade_style="H4_SWING",
    )
    regime = RegimeOutput(primary_regime=MarketRegime.TREND_BEAR, probabilities={"TREND_BEAR": 0.8}, confidence=0.8)
    mtf = {"H1": _make_df([58.0] * 30, 1.5), "H4": _make_df([58.0] * 30, 2.5), "D1": _make_df([58.0] * 30, 4.5)}
    lv = engine.calculate_levels(ctx, regime, tentative_bias="SELL", trade_style="H4_SWING", mtf_data=mtf)
    assert lv["risk_dist"] <= 58.0 * 0.06 + 0.35
    assert lv["rr_ratio"] >= 3.5


def test_solusd_profile_has_optimal_risk_reward_parameters():
    p = SYMBOL_PROFILES["SOLUSD"]
    assert p.sl_atr_multiplier == 2.00
    assert p.min_target_rr == 2.5
    assert p.asym_rr == 4.5


def test_solusd_h4_trend_evaluate_signals_and_adx_gate():
    # Downtrend followed by reversal -> exact EMA20 > EMA50 crossover bar with ADX >= 20 -> BUY (+1)
    bull_seq = [100.0 - 0.8 * i for i in range(55)] + [56.0 + 3.0 * i for i in range(14)]
    sig_bull = evaluate(_make_df(bull_seq, atr_spread=1.2))
    assert sig_bull["entry"] == 1
    assert sig_bull["adx"] >= 20.0

    # Uptrend followed by reversal -> exact EMA20 < EMA50 crossover bar -> SELL (-1)
    bear_seq = [50.0 + 0.8 * i for i in range(55)] + [94.0 - 3.0 * i for i in range(14)]
    sig_bear = evaluate(_make_df(bear_seq, atr_spread=1.2))
    assert sig_bear["entry"] == -1
    assert sig_bear["adx"] >= 20.0

    # Flat range -> low ADX -> 0 even if tiny wiggle
    flat_seq = [60.0 + (0.05 if i % 2 else -0.05) for i in range(70)]
    sig_flat = evaluate(_make_df(flat_seq, atr_spread=0.5))
    assert sig_flat["entry"] == 0


def test_solusd_h4_trend_step_respects_demo_mode_halted_and_rollover_exempt(monkeypatch, tmp_path):
    monkeypatch.setattr(SETTINGS.forward_tests, "sol_h4_trend", True)
    monkeypatch.setattr(SETTINGS.trading, "forward_test_modes", ["demo"])
    monkeypatch.setattr(SETTINGS.risk, "max_risk_per_trade_pct", 1.0)
    monkeypatch.setattr(SETTINGS.risk, "min_lot_max_risk_pct", 2.5)

    bull_seq = [100.0 - 0.8 * i for i in range(55)] + [56.0 + 3.0 * i for i in range(14)]
    df_bull = _make_df(bull_seq, atr_spread=1.2)

    orch = SimpleNamespace(
        mode="demo",
        data_feed=SimpleNamespace(fetch_rates=lambda *a, **k: df_bull),
        mt5_client=SimpleNamespace(
            magic_number=JARVIS_MAGIC_NUMBER,
            get_open_positions=lambda: [],
            get_account_snapshot=lambda: SimpleNamespace(equity=500.0, balance=500.0, login=101, server="Demo"),
            get_symbol_trading_spec=lambda sym: {
                "name": "SOLUSD#", "volume_min": 0.05, "volume_step": 0.01,
                "volume_max": 100.0, "trade_contract_size": 10.0,
                "trade_tick_value": 0.1, "trade_tick_size": 0.01,
            },
            get_tick=lambda sym: {"bid": 107.0, "ask": 107.30},
        ),
        circuit_breaker=SimpleNamespace(check_status=lambda: {"active": False}),
        drawdown_guard=SimpleNamespace(check_limits=lambda eq, bal: {"passed": True}),
    )

    sent = []
    from jarvis.forward_tests import base as ft_base
    monkeypatch.setattr(ft_base, "gated_forward_entry", lambda *a, **k: sent.append((a, k)) or {"status": "BLOCKED"})

    ft = SOLUSDTrendH4ForwardTest(orch)
    ft.step()
    assert len(sent) == 1
    args, kwargs = sent[0]
    _o, sym, order, lots, stop, tp, ref = args
    assert sym == "SOLUSD"
    assert order == "BUY"
    assert kwargs["comment"] == TAG
    # Stop respects 6% cap (+ 0.30 spread) and TP targets 4.5R
    sl_d = ref - stop
    assert sl_d <= ref * SL_CAP_PCT + 0.35
    assert abs((tp - ref) / sl_d - TP_RR) < 0.02

    # Non-demo mode must not trade
    sent.clear()
    orch.mode = "live"
    ft._last_bar = None
    ft.step()
    assert sent == []

    # Rollover flatten in PositionMonitor leaves FT_SOL_H4 untouched
    m = PositionMonitorEngine(
        mt5_client=MagicMock(magic_number=JARVIS_MAGIC_NUMBER),
        data_feed=MagicMock(), context_engine=MagicMock(),
        state_manager=MagicMock(positions=[], account=None), event_bus=MagicMock(),
    )
    m._execute_exit = MagicMock(return_value=True)
    ft_pos = PositionSnapshot(
        ticket=99, symbol="SOLUSD#", type="BUY", volume=0.05, open_price=58.0,
        current_price=60.0, sl=54.5, tp=73.75, profit=10.0, swap=0.0, commission=0.0,
        open_time="2026-12-13 18:00:00", magic=JARVIS_MAGIC_NUMBER, comment=TAG,
    )
    m._apply_position_protocols([ft_pos], SimpleNamespace(margin_level=5000.0), 500.0, 500.0,
                                now=datetime(2026, 12, 13, 21, 50, tzinfo=timezone.utc))
    assert not any(c.kwargs.get("reason") == "ROLLOVER_FLATTEN" for c in m._execute_exit.call_args_list)
