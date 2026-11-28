"""Production audit 2026-11-29, PR 2: the evidence must be measured on the policy that trades."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pandas as pd
import pytest


# ── Score gate: one map, both sides ──────────────────────────────────────────

@pytest.mark.parametrize("col,attr", [("score", "model_confidence"), ("master_score", "master_confluence_score"),
                                      ("dissection_score", "dissection_score"), ("unknown", "model_confidence")])
def test_backtest_and_live_read_the_same_calibrated_score(col, attr):
    from jarvis.application import orchestrator
    from jarvis.intelligence.score_attrs import CALIBRATED_SCORE_ATTR, calibrated_score
    assert orchestrator._CALIBRATED_SCORE_ATTR is CALIBRATED_SCORE_ATTR
    dec = SimpleNamespace(model_confidence=0.40, master_confluence_score=0.50, dissection_score=0.60, ai_score=95.0)
    assert calibrated_score(dec, SimpleNamespace(score_col=col)) == getattr(dec, attr)  # ai_score never lifts it


def test_the_engine_does_not_import_the_application_layer():
    import inspect
    from jarvis.backtesting import engine
    src = inspect.getsource(engine)
    assert "jarvis.application" not in src
    assert "ai_score\", 0.0) or 0.0) / 100.0" not in src


# ── Gap fills in the calibration harness ─────────────────────────────────────

@pytest.mark.parametrize("stop,bar_open,is_buy,fill", [
    (100.0, 95.0, True, 95.0),    # long: market opens below the stop -> the open
    (100.0, 101.0, True, 100.0),  # long: opens above, trades down through it -> the stop
    (100.0, 106.0, False, 106.0),  # short: opens above the stop -> the open
    (100.0, 99.0, False, 100.0),
    (100.0, None, True, 100.0),   # no open column: the stop
])
def test_stop_fill_honours_a_gap(stop, bar_open, is_buy, fill):
    from jarvis.backtesting.trade_simulator import stop_fill
    assert stop_fill(stop, bar_open, is_buy) == fill


def _gap_bars():
    # Entry bar, a quiet bar, then a bar that OPENS far through a long's stop at 99.
    return pd.DataFrame({"time": pd.date_range("2026-01-05", periods=4, freq="h"),
                         "open": [100.0, 100.0, 100.0, 95.0], "high": [100.5, 100.5, 100.5, 95.5],
                         "low": [99.5, 99.5, 99.5, 94.0], "close": [100.0, 100.0, 100.0, 95.0],
                         "atr": [1.0] * 4})


def test_geometry_simulator_fills_a_gapped_stop_at_the_open():
    from jarvis.backtesting.exit_geometry import ExitGeometry, ExitLeg, simulate_exit_geometry
    from jarvis.backtesting.trade_simulator import BarArrays
    bars = BarArrays.from_df(_gap_bars())
    assert bars.open is not None
    geom = ExitGeometry(mode="A_fixed_tp", legs=(ExitLeg(1.0, 2.0),), tp_r=2.0, max_bars=10)
    res = simulate_exit_geometry(bars=bars, entry_idx=0, side="BUY", fill=100.0, sl_initial=99.0, geom=geom)
    assert res is not None
    assert res["exit"] == pytest.approx(95.0) and res["pnl_r"] == pytest.approx(-5.0)  # not 99 / -1R


# ── Geometry policy replays the calibrator, no extra locks ──────────────────

def test_geometry_policy_has_no_profit_locks():
    from jarvis.backtesting.exit_geometry import ExitGeometry, ExitLeg
    pol = ExitGeometry(mode="A_fixed_tp", legs=(ExitLeg(1.0, 1.5),), tp_r=1.5).to_policy("EURUSD", None)
    assert pol.profit_locks is False
    assert pol.trail_activation_r >= 1e9  # trail_atr None -> no runner trail


# ── Probability stack is reduce-only until boosts are validated ─────────────

def test_upward_boosts_are_off_by_default(monkeypatch):
    from jarvis.config.settings import SETTINGS
    from jarvis.intelligence.decision_engine import _bounded_bayesian_probability_update as up
    assert SETTINGS.gates.probability_boosts is False
    assert up(0.50, 0.10, "SWING") == 0.50
    monkeypatch.setattr(SETTINGS.gates, "probability_boosts", True)
    assert up(0.50, 0.10, "SWING") > 0.50


# ── Bandit: deterministic posterior mean ────────────────────────────────────

def test_bandit_weights_are_the_posterior_mean_and_repeatable():
    import threading
    from jarvis.learning.strategy_bandit import StrategyBandit
    b = StrategyBandit.__new__(StrategyBandit)
    b._lock = threading.RLock()
    b._offline_rng = None
    b.priors = {"GLOBAL": {"SWING": {StrategyBandit.STRATEGIES[0]: {"alpha": 9.0, "beta": 1.0}}}}
    b.counts, b.rewards = {}, {}
    w1, w2 = b.get_strategy_weights("GLOBAL", "SWING"), b.get_strategy_weights("GLOBAL", "SWING")
    assert w1 == w2
    assert b.sample_strategy_weight(StrategyBandit.STRATEGIES[0], "GLOBAL", "SWING") == pytest.approx(0.9)


# ── Regime hysteresis ───────────────────────────────────────────────────────

def _neutral_ctx():
    from jarvis.data.schemas import (LiquidityContext, MarketContext, MomentumContext, SessionContext,
                                     StructureContext, VolatilityContext)
    return MarketContext(symbol="EURUSD", timestamp=datetime(2026, 1, 5, 10, tzinfo=timezone.utc),
                         current_price=1.1, bid=1.0999, ask=1.1001,
                         structure=StructureContext(bias="NEUTRAL", bos=False, choch=False),
                         liquidity=LiquidityContext(sweep_detected=False),
                         volatility=VolatilityContext(atr=0.001, state="NORMAL"),
                         momentum=MomentumContext(trend_score=50.0, adx=15.0),
                         session=SessionContext(is_prime_session=True))


def test_a_near_tie_keeps_the_previous_regime_and_a_clear_lead_switches():
    from jarvis.data.schemas import MarketRegime
    from jarvis.intelligence.regime_engine import (IMMEDIATE_REGIMES, REGIME_SWITCH_MARGIN,
                                                   MarketRegimeClassifier)
    ctx = _neutral_ctx()
    fresh = MarketRegimeClassifier().classify_regime(ctx, previous_regime=None)
    top, probs = fresh.primary_regime.value, fresh.probabilities
    switched = 0
    for name, p in probs.items():
        if name == top:
            continue
        res = MarketRegimeClassifier().classify_regime(ctx, previous_regime=MarketRegime(name))
        if top not in IMMEDIATE_REGIMES and probs[top] - p < REGIME_SWITCH_MARGIN:
            assert res.primary_regime.value == name and not res.regime_transition
        else:
            assert res.primary_regime.value == top and res.regime_transition
            switched += 1
    assert switched > 0


def test_event_risk_takes_over_at_once():
    from jarvis.data.schemas import MarketRegime
    from jarvis.intelligence.regime_engine import MarketRegimeClassifier
    res = MarketRegimeClassifier().classify_regime(_neutral_ctx(), macro_news_risk=True,
                                                   previous_regime=MarketRegime.RANGE)
    assert res.primary_regime == MarketRegime.EVENT_RISK


# ── Governor holds its last good read ───────────────────────────────────────

def test_governor_keeps_the_last_ai_read_longer_than_one_refresh():
    from jarvis.intelligence import llm_controller as lc
    assert lc.GOVERNOR_AI_MAX_AGE_S > lc.GOVERNOR_AI_INTERVAL_S
