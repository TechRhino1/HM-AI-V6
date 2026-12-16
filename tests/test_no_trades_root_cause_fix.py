"""Regression tests for the 2026-12-13 no-trades root cause fixes:
1. InstitutionalEntryEngine + DynamicRiskAndLevelsEngine no longer blow crypto/silver SL past
   bounds and crush R:R below 1.5 on SWING/H4_SWING/XAGUSD.
2. Verified demo accounts honor active, unstopped gates.deployment_overrides in DecisionEngine
   when consistent_probability_gates is enabled; real/unknown/offline/stopped accounts stay closed.
"""
from datetime import datetime, timezone
from types import SimpleNamespace
import pandas as pd
import numpy as np
import pytest

from jarvis.backtesting import exit_geometry
from jarvis.config.settings import SETTINGS
from jarvis.data.schemas import (
    AnalystReport, AnalystRole, DevilAdvocateReport, LiquidityContext, MarketContext,
    MarketRegime, MomentumContext, RegimeOutput, SessionContext, StructureContext,
    VolatilityContext,
)
from jarvis.intelligence.decision_engine import DecisionEngine
from jarvis.intelligence.dynamic_levels import DynamicRiskAndLevelsEngine
from jarvis.intelligence.self_learning import SelfLearningEngine


def _make_df(base_price: float, step: float, n: int = 40) -> pd.DataFrame:
    idx = pd.date_range("2026-12-01", periods=n, freq="h", tz="UTC")
    closes = base_price + np.sin(np.linspace(0, 6, n)) * step
    return pd.DataFrame({
        "time": idx,
        "open": closes - step * 0.2,
        "high": closes + step * 0.6,
        "low": closes - step * 0.6,
        "close": closes,
        "tick_volume": np.full(n, 100.0),
    })


def test_crypto_swing_and_silver_keep_bounded_sl_and_valid_rr():
    engine = DynamicRiskAndLevelsEngine()
    regime = RegimeOutput(primary_regime=MarketRegime.TREND_BEAR, probabilities={"TREND_BEAR": 0.8}, confidence=0.8)

    # BTCUSD SWING with large D1 ATR ($4000) and wide HTF range must stay <= 1200 + spread and RR >= 1.8
    btc_ctx = MarketContext(
        symbol="BTCUSD",
        timestamp=datetime.now(timezone.utc),
        ask=48011.25,
        bid=47988.75,
        current_price=48000.0,
        structure=StructureContext(bias="BEARISH", supply_zone=(55000.0, 57000.0), demand_zone=(38000.0, 39000.0)),
        liquidity=LiquidityContext(buy_side_liquidity=57500.0, sell_side_liquidity=38500.0),
        volatility=VolatilityContext(atr=450.0, current_spread_pips=2250.0),
        momentum=MomentumContext(trend_score=-35.0, adx=28.0),
        session=SessionContext(is_prime_session=True),
        trade_style="SWING",
    )
    btc_mtf = {"H1": _make_df(48000.0, 350.0), "H4": _make_df(48000.0, 900.0), "D1": _make_df(48000.0, 3500.0)}
    btc_lv = engine.calculate_levels(btc_ctx, regime, tentative_bias="SELL", trade_style="SWING", mtf_data=btc_mtf)
    assert btc_lv["risk_dist"] <= 1225.0
    assert btc_lv["rr_ratio"] >= 1.8

    # ETHUSD SWING must stay <= 38 + spread and RR >= 1.8
    eth_ctx = MarketContext(
        symbol="ETHUSD",
        timestamp=datetime.now(timezone.utc),
        ask=1479.0,
        bid=1475.5,
        current_price=1477.25,
        structure=StructureContext(bias="BEARISH", supply_zone=(1700.0, 1740.0), demand_zone=(1150.0, 1200.0)),
        liquidity=LiquidityContext(buy_side_liquidity=1730.0, sell_side_liquidity=1180.0),
        volatility=VolatilityContext(atr=20.0, current_spread_pips=350.0),
        momentum=MomentumContext(trend_score=-30.0, adx=27.0),
        session=SessionContext(is_prime_session=True),
        trade_style="SWING",
    )
    eth_mtf = {"H1": _make_df(1477.0, 18.0), "H4": _make_df(1477.0, 45.0), "D1": _make_df(1477.0, 120.0)}
    eth_lv = engine.calculate_levels(eth_ctx, regime, tentative_bias="SELL", trade_style="SWING", mtf_data=eth_mtf)
    assert eth_lv["risk_dist"] <= 42.0
    assert eth_lv["rr_ratio"] >= 1.8

    # XAGUSD DAY_TRADING must respect Silver <= 0.85 + spread and RR >= 1.8 (not 0.21)
    xag_ctx = MarketContext(
        symbol="XAGUSD",
        timestamp=datetime.now(timezone.utc),
        ask=42.96,
        bid=42.92,
        current_price=42.94,
        structure=StructureContext(bias="BEARISH", supply_zone=(46.2, 46.8), demand_zone=(40.0, 40.5)),
        liquidity=LiquidityContext(buy_side_liquidity=46.6, sell_side_liquidity=40.2),
        volatility=VolatilityContext(atr=0.65, current_spread_pips=4.0),
        momentum=MomentumContext(trend_score=-30.0, adx=28.0),
        session=SessionContext(is_prime_session=True),
        trade_style="DAY_TRADING",
    )
    xag_mtf = {"M15": _make_df(42.94, 0.45), "H1": _make_df(42.94, 1.80)}
    xag_lv = engine.calculate_levels(xag_ctx, regime, tentative_bias="SELL", trade_style="DAY_TRADING", mtf_data=xag_mtf)
    assert xag_lv["risk_dist"] <= 0.90
    assert xag_lv["rr_ratio"] >= 1.8


class _FakeMT5:
    ACCOUNT_TRADE_MODE_DEMO = 0

    def __init__(self, trade_mode):
        self._tm = trade_mode

    def terminal_info(self):
        return SimpleNamespace(connected=True)

    def account_info(self):
        return None if self._tm is None else SimpleNamespace(trade_mode=self._tm)


def test_demo_override_allows_only_verified_demo_and_unstopped(monkeypatch):
    monkeypatch.setattr(SETTINGS.gates, "practice_mode", True)
    monkeypatch.setattr(SETTINGS.gates, "practice_margin", 0.0)
    monkeypatch.setattr(SETTINGS.trading, "default_mode", "demo")
    from jarvis.config import settings as _settings_mod
    monkeypatch.setattr(_settings_mod, "reload_deployment_overrides", lambda: True)
    monkeypatch.setattr(
        SETTINGS.gates,
        "deployment_overrides",
        [{"symbol": "BTCUSD", "style": "SWING", "since": "2026-12-03", "stop_after_trades": 10, "stop_below_r": -0.1}],
    )
    monkeypatch.setattr(exit_geometry, "_live_style_r", lambda sym, st, since: (2, 0.05))

    # Verified demo with active override -> True for SWING, False for non-overridden SCALP
    assert exit_geometry.demo_override_allows("BTCUSD", "SWING", mt5=_FakeMT5(0)) is True
    assert exit_geometry.demo_override_allows("BTCUSD", "SCALP", mt5=_FakeMT5(0)) is False

    # Real / unknown / offline / live mode -> strictly False
    assert exit_geometry.demo_override_allows("BTCUSD", "SWING", mt5=_FakeMT5(2)) is False
    assert exit_geometry.demo_override_allows("BTCUSD", "SWING", mt5=_FakeMT5(None)) is False
    assert exit_geometry.demo_override_allows("BTCUSD", "SWING", mt5=None) is False

    monkeypatch.setattr(SETTINGS.trading, "default_mode", "live")
    assert exit_geometry.demo_override_allows("BTCUSD", "SWING", mt5=_FakeMT5(0)) is False
    monkeypatch.setattr(SETTINGS.trading, "default_mode", "demo")

    # Stopped override (n >= 10 and mean_r < -0.1) -> False
    monkeypatch.setattr(exit_geometry, "_live_style_r", lambda sym, st, since: (10, -0.15))
    assert exit_geometry.demo_override_allows("BTCUSD", "SWING", mt5=_FakeMT5(0)) is False


def test_decision_engine_consistent_gate_respects_demo_override(monkeypatch):
    monkeypatch.setattr(SETTINGS.gates, "consistent_probability_gates", True)
    monkeypatch.setattr(SETTINGS.gates, "practice_mode", True)
    monkeypatch.setattr(SETTINGS.gates, "practice_margin", 0.0)
    monkeypatch.setattr(SETTINGS.trading, "default_mode", "demo")
    monkeypatch.setattr(exit_geometry, "demo_override_allows", lambda sym, st, mt5=None: sym == "BTCUSD" and st == "SWING")

    import sys
    fake_mt5 = _FakeMT5(0)
    monkeypatch.setitem(sys.modules, "MetaTrader5", fake_mt5)

    de = DecisionEngine(self_learning=SelfLearningEngine(db_path=":memory:"))
    ctx = MarketContext(
        symbol="BTCUSD",
        timestamp=datetime.now(timezone.utc),
        ask=48011.25,
        bid=47988.75,
        current_price=48000.0,
        structure=StructureContext(bias="BULLISH", discount_premium_zone="DISCOUNT", bos=True),
        liquidity=LiquidityContext(sweep_detected=True, buy_side_liquidity=52000.0, sell_side_liquidity=46500.0),
        volatility=VolatilityContext(atr=450.0, current_spread_pips=2250.0, state="NORMAL"),
        momentum=MomentumContext(trend_score=35.0, adx=28.0),
        session=SessionContext(is_prime_session=True),
        mtf_alignment={"H1": "BULLISH", "H4": "BULLISH", "D1": "BULLISH"},
        trade_style="SWING",
    )
    regime = RegimeOutput(primary_regime=MarketRegime.TREND_BULL, probabilities={"TREND_BULL": 0.85}, confidence=0.85)
    devil = DevilAdvocateReport(symbol="BTCUSD", counter_bias="SELL", penalty_score=10.0, invalidation_risk_coefficient=0.1)
    qg = de._apply_quality_gate(
        context=ctx,
        regime=regime,
        devil_report=devil,
        ai_score=75.0,
        rr_ratio=2.5,
        ev=0.5,
        final_win_p=0.45,
        spread=2250.0,
        premium_discount_valid=True,
        account_balance=422.0,
        tentative_bias="BUY",
        calibrated_win_p=0.45,
        risk_dist=800.0,
        planned_risk_dollars=8.0,
        strategy="TREND_PULLBACK",
        trade_style="SWING",
    )
    assert qg.consistent is not None
    assert qg.consistent.get("demo_override") is True
    assert qg.checks["Positive Expected Value"] is True
    assert qg.checks["Calibrated Win Prob >= 50%"] is True
    assert qg.checks["Honest Base Rate + 5%"] is True

    qg_scalp = de._apply_quality_gate(
        context=ctx,
        regime=regime,
        devil_report=devil,
        ai_score=75.0,
        rr_ratio=2.5,
        ev=0.5,
        final_win_p=0.45,
        spread=2250.0,
        premium_discount_valid=True,
        account_balance=422.0,
        tentative_bias="BUY",
        calibrated_win_p=0.45,
        risk_dist=800.0,
        planned_risk_dollars=8.0,
        strategy="TREND_PULLBACK",
        trade_style="SCALP",
    )
    assert qg_scalp.consistent is not None
    assert qg_scalp.consistent.get("demo_override") is None
    assert qg_scalp.checks["Positive Expected Value"] is False


def test_arbiter_promotes_demo_override_positive_ev_to_actionable_grade_b(monkeypatch):
    from jarvis.data.schemas import DecisionObject, TradeQualityGateResult
    from jarvis.intelligence.opportunity_arbiter import UniversalOpportunityArbiter

    monkeypatch.setattr(SETTINGS.gates, "consistent_probability_gates", True)
    arbiter = UniversalOpportunityArbiter()

    ctx = MarketContext(
        symbol="SOLUSD",
        timestamp=datetime.now(timezone.utc),
        ask=58.30,
        bid=58.20,
        current_price=58.25,
        structure=StructureContext(bias="BEARISH", discount_premium_zone="PREMIUM", bos=True),
        liquidity=LiquidityContext(buy_side_liquidity=62.0, sell_side_liquidity=52.0),
        volatility=VolatilityContext(atr=3.5, current_spread_pips=10.0, state="NORMAL"),
        momentum=MomentumContext(trend_score=-45.0, adx=25.0),
        session=SessionContext(is_prime_session=True),
        mtf_alignment={"M5": "BULLISH", "M15": "BULLISH", "H1": "NEUTRAL", "H4": "BEARISH", "D1": "BEARISH"},
        trade_style="D1_SWING",
    )
    regime = RegimeOutput(primary_regime=MarketRegime.TREND_BEAR, probabilities={"TREND_BEAR": 0.8}, confidence=0.8)

    def _make_decision(consistent_dict):
        qg = TradeQualityGateResult(
            passed=True,
            effective_passed=True,
            checks={"AI Multi-Score Gate": True, "Calibrated Win Prob >= 50%": True, "Positive Expected Value": True},
            failing_reasons=[],
            softened_gates=[],
            consistent=consistent_dict,
        )
        return DecisionObject(
            symbol="SOLUSD",
            timestamp=datetime.now(timezone.utc),
            regime=regime,
            bias="SELL",
            probabilities={"win": 0.49, "loss": 0.51},
            strategy="TREND_FOLLOWING",
            entry_price=58.25,
            stop_loss=63.20,
            take_profit=46.68,
            risk_reward_ratio=2.34,
            calculated_risk_percent=0.6,
            expected_value=0.42,
            model_confidence=0.49,
            adversarial_penalty=0.0,
            invalidation_levels=[],
            bull_case=[],
            bear_case=[],
            risk_factors=[],
            quality_gate=qg,
            decision="EXECUTE",
            ai_score=75.0,
            raw_win_prob=0.49,
            meta_label_prob=0.50,
            master_confluence_score=24.0,
            trade_style="D1_SWING",
        )

    # With demo_override=True and utility penalized below 0.50 by counter-M5/M15, Arbiter promotes to GRADE B / actionable.
    cand_demo = arbiter.evaluate_opportunity(
        _make_decision({"rr": 2.34, "margin": 0.0, "passes": False, "demo_override": True}),
        ctx,
        trade_style="D1_SWING",
    )
    assert cand_demo.utility_score < 0.50
    assert cand_demo.setup_grade == "GRADE B"
    assert cand_demo.is_actionable is True

    # Without demo_override (e.g. real account or unapproved style), stays GRADE C / non-actionable.
    cand_real = arbiter.evaluate_opportunity(
        _make_decision({"rr": 2.34, "margin": 0.0, "passes": False}),
        ctx,
        trade_style="D1_SWING",
    )
    assert cand_real.setup_grade == "GRADE C"
    assert cand_real.is_actionable is False

