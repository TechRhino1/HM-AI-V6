"""Gold audit 2026-12-04: refusals made after the gate matrix reach the journal, and the
win-probability refusal text shows the threshold the setup was actually held to."""
from datetime import datetime, timezone
from unittest.mock import MagicMock

from jarvis.data.schemas import (
    AnalystReport, AnalystRole, DevilAdvocateReport, LiquidityContext, MarketContext, MarketRegime,
    MomentumContext, RegimeOutput, SessionContext, StructureContext, TradeQualityGateResult,
    VolatilityContext,
)
from jarvis.intelligence.decision_engine import DecisionEngine


def test_a_late_refusal_carries_its_reason_on_the_gate_the_journal_reads():
    ctx = MarketContext(
        symbol="XAUUSD", timestamp=datetime(2026, 11, 11, 14, 0, tzinfo=timezone.utc),
        current_price=4006.0, bid=4006.0, ask=4006.25,
        structure=StructureContext(bias="BEARISH", discount_premium_zone="DISCOUNT", equilibrium_price=4020.0),
        liquidity=LiquidityContext(buy_side_liquidity=4012.0, sell_side_liquidity=3985.0),
        volatility=VolatilityContext(atr=6.0, current_spread_pips=2.5),
        momentum=MomentumContext(trend_score=-45.0, rsi=34.0, adx=28.0),
        session=SessionContext(is_prime_session=True),
    )
    # An obstacle just under the sell-limit entry (4010.80): the trade has almost no room before it.
    devil = DevilAdvocateReport(symbol="XAUUSD", counter_bias="BUY", penalty_score=5.0,
                                invalidation_risk_coefficient=1.0, threat_price_level=4010.0)
    dec = DecisionEngine().evaluate(
        context=ctx,
        regime=RegimeOutput(primary_regime=MarketRegime.TREND_BEAR, probabilities={}, confidence=0.85),
        analyst_reports={"STRUCTURE": AnalystReport(role=AnalystRole.STRUCTURE, symbol="XAUUSD", bias="SELL",
                                                    score=82.0, confidence=0.85)},
        devil_report=devil, account_balance=850.0, trade_style="DAY_TRADING",
    )
    assert dec.decision == "NO_TRADE"
    assert not dec.quality_gate.passed
    # decision_journal.record() writes quality_gate.failing_reasons as the row's "failing" list.
    assert any("Adversarial Barrier" in r for r in dec.quality_gate.failing_reasons)


def test_the_win_probability_refusal_text_shows_the_real_threshold():
    gate = TradeQualityGateResult(passed=False, checks={"Regime Viability": True}, required_win_p=0.48)
    action, waiting, *_ = DecisionEngine()._phase_decision_and_reasons(
        True, False, "SELL", None, ["Calibrated Win Prob >= 50%"], gate, "BLOCK", [], {}, 0.30,
        MagicMock(), 2.0, 70.0, 0.1, 1.0, MagicMock(), MagicMock(threats_detected=[]), {}, 0.70,
        MagicMock(no_trade_probability=0.2),
    )
    assert action == "WAIT"
    assert "(>= 48%)" in waiting[0] and "55%" not in waiting[0]
