"""Risk upgrade 2026-12-05: one check per change that has reachable logic."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import tests.test_adaptive_same_symbol_risk as _adaptive
from jarvis.risk.drawdown import DrawdownGuard
from jarvis.risk.position_sizing import PositionSizer

DAY0 = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)


# C1: rolling drawdown ---------------------------------------------------------------------------

def test_an_old_peak_stops_counting_after_the_lookback_and_the_hard_stop_does_not_move():
    now = [DAY0]
    g = DrawdownGuard(db_path="", clock=lambda: now[0], lookback_days=90, max_total_drawdown_pct=20.0)
    g.update_equity_benchmarks(1000.0, 1000.0)
    now[0] = DAY0 + timedelta(days=30)
    g.update_equity_benchmarks(900.0, 900.0)
    assert g.rolling_peak() == 1000.0
    assert g.get_risk_multiplier(900.0) == pytest.approx(((0.20 - 0.10) / 0.90) / 0.20)
    now[0] = DAY0 + timedelta(days=95)                      # the 1000 high is older than 90 days
    g.update_equity_benchmarks(900.0, 900.0)
    assert g.rolling_peak() == 900.0
    assert g.get_risk_multiplier(900.0) == 1.0
    assert g.peak_equity == 1000.0                          # the all-time peak is untouched
    assert g.check_limits(790.0, 790.0)["passed"] is False  # 21% below it still stops trading


@pytest.mark.parametrize("equity, expected", [(1000.0, 1.0), (900.0, 0.5556), (800.0, 0.0), (700.0, 0.0)])
def test_the_rolling_multiplier_falls_to_zero_at_the_limit(equity, expected):
    g = DrawdownGuard(db_path="", clock=lambda: DAY0, lookback_days=90, max_total_drawdown_pct=20.0)
    g.update_equity_benchmarks(1000.0, 1000.0)
    assert g.get_risk_multiplier(equity) == pytest.approx(expected, abs=1e-4)


@pytest.mark.drawdown_persistence
def test_the_daily_highs_survive_a_restart(tmp_path):
    db = str(tmp_path / "dd.db")
    DrawdownGuard(db_path=db, clock=lambda: DAY0, lookback_days=90).update_equity_benchmarks(1000.0, 1000.0)
    later = DAY0 + timedelta(days=95)
    g = DrawdownGuard(db_path=db, clock=lambda: later, lookback_days=90)
    g.update_equity_benchmarks(900.0, 900.0)
    assert g.rolling_peak() == 900.0 and g.peak_equity == 1000.0


# C2: reductions bind at the minimum lot ----------------------------------------------------------

def test_a_reduction_shrinks_the_minimum_lot_allowance():
    info = {"trade_contract_size": 100000.0, "volume_min": 0.01, "volume_max": 100.0, "volume_step": 0.01,
            "canonical": "EURUSD"}
    # 0.01 lot with an 80-pip stop risks $8 = 2.0% of $400: inside the 2.5% allowance, outside half of it
    kw = dict(account_balance=400.0, entry_price=1.1000, sl_price=1.0920, risk_pct=1.0, symbol_info=info)
    assert PositionSizer.calculate_lot_size(**kw) == pytest.approx(0.01)
    assert PositionSizer.calculate_lot_size(**kw, portfolio_heat_multiplier=0.5) == 0.0
    tight = dict(kw, sl_price=1.0970)                       # 30 pips: $3 = 0.75%, fits the halved allowance
    assert PositionSizer.calculate_lot_size(**tight, portfolio_heat_multiplier=0.5) == pytest.approx(0.01)


# C3: the group limit applies to a first order ----------------------------------------------------

def _silver(sl):
    return _adaptive.PositionSnapshot(ticket=7, symbol="XAGUSD", type="BUY", volume=0.01, open_price=30.0,
                                      current_price=30.2, sl=sl, tp=31.0, profit=1.0, swap=0.0, commission=0.0,
                                      open_time=datetime.now(), magic=888999)


def test_a_first_gold_order_is_refused_while_silver_is_at_risk_the_same_way():
    fx = _adaptive.TestAdaptiveSameSymbolRisk("test_01_first_trade_authorization")
    fx.setUp()
    with patch("jarvis.backtesting.exit_geometry.deployment_refusal", lambda s, style=None: None):
        def auth(book):
            return fx.risk_engine.authorize_execution(fx.decision, fx.account, book, fx.sym_info,
                                                      current_spread_pips=1.5, max_allowed_spread_pips=35.0,
                                                      context=fx.context)
        res = auth([_silver(29.5)])
        assert not res["authorized"]
        assert any(r.startswith("CONCENTRATION") and "METALS" in r for r in res["reasons"]), res["reasons"]
        free = auth([_silver(30.0)])                        # stop at breakeven: silver no longer uses the bet
        assert not any(r.startswith("CONCENTRATION") for r in free["reasons"]), free["reasons"]
