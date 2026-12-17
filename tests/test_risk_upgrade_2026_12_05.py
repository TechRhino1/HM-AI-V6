"""Risk upgrade 2026-12-05: one check per change that has reachable logic."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import tests.test_adaptive_same_symbol_risk as _adaptive
import tests.test_forward_test_gating as _gating
from jarvis.api.server import JarvisRequestHandler
from jarvis.observability import system_monitor
from jarvis.risk import tail_risk
from tests.test_action_response_contract import _post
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


# C5: forward tests under the executor's ceilings -------------------------------------------------

def _ft(o, lots=0.01):
    from jarvis.forward_tests.base import gated_forward_entry
    from jarvis.observability import decision_journal as dj
    with patch.object(dj, "record_dispatch"):
        return gated_forward_entry(o, "EURUSD", "SELL", lots, stop=1.1015, tp=0.0, ref=1.0947,
                                   comment="FT_ESW_EURUSD", style="SWING", strategy="ESW")


def test_a_forward_test_order_over_the_dollar_ceiling_is_refused():
    o = _gating._orch([])
    res = _ft(o, lots=0.50)                                 # 68 pips x $5 = $340 on $10,000, ceiling 1%
    assert res["status"] == "BLOCKED" and "RISK_CEILING" in res["reason"]
    o.mt5_client.send_market_order.assert_not_called()


def test_a_forward_test_order_that_would_use_too_much_margin_is_refused():
    o = _gating._orch([])
    o.mt5_client.calc_margin.return_value = 5000.0          # 50% of equity after this order, limit 40%
    assert "MARGIN_AFTER_ORDER" in _ft(o)["reason"]
    o.mt5_client.send_market_order.assert_not_called()


def test_a_forward_test_order_is_refused_close_to_the_weekend():
    o = _gating._orch([])
    with patch("jarvis.market.sessions.SessionEngine.minutes_to_week_close", return_value=100.0):
        assert "WEEKEND_ENTRY_CUTOFF" in _ft(o)["reason"]
    o.mt5_client.send_market_order.assert_not_called()


# C4: manual desk warns, then allows --------------------------------------------------------------

GOLD_BUY = {"symbol": "XAUUSD", "side": "BUY", "volume": 0.01, "price": 2000.0, "sl": 1996.0, "tp": 2010.0}


def _desk(monkeypatch, positions):
    o = _gating._orch(positions)
    o.mt5_client.get_symbol_trading_spec.return_value = {"volume_min": 0.01, "volume_step": 0.01, "point": 0.01,
                                                         "trade_contract_size": 100.0, "trade_tick_value": 1.0,
                                                         "trade_tick_size": 0.01}   # gold: $1 per 0.01 per lot
    monkeypatch.setattr(JarvisRequestHandler, "orchestrator", o)
    return o


def test_a_manual_order_over_a_limit_sends_nothing_until_confirmed(monkeypatch):
    o = _desk(monkeypatch, [_silver(29.5)])
    status, payload = _post("/api/action/manual_trade", dict(GOLD_BUY, comment="FT_POSE"), o.mt5_client)
    assert payload["status"] == "NEEDS_CONFIRM" and any("METALS" in w for w in payload["warnings"])
    o.mt5_client.send_market_order.assert_not_called()
    status, payload = _post("/api/action/manual_trade", dict(GOLD_BUY, comment="FT_POSE", confirm_risk=True),
                            o.mt5_client)
    assert payload["status"] == "FILLED"
    assert o.mt5_client.send_market_order.call_args.kwargs["comment"] == "HMAlgo2_ManualDesk"


def test_a_manual_order_inside_the_limits_needs_no_confirmation(monkeypatch):
    o = _desk(monkeypatch, [])
    assert _post("/api/action/manual_trade", dict(GOLD_BUY), o.mt5_client)[1]["status"] == "FILLED"


def test_a_manual_order_with_no_price_still_gets_the_dollar_check(monkeypatch):
    o = _desk(monkeypatch, [])
    o.mt5_client.get_tick.return_value = {"bid": 1999.8, "ask": 2000.0, "age_s": 0.1}
    body = {k: v for k, v in GOLD_BUY.items() if k != "price"}
    status, payload = _post("/api/action/manual_trade", dict(body, sl=1700.0), o.mt5_client)  # $300 on a $100 ceiling
    assert payload["status"] == "FAILED" and "Trade risk" in payload["reason"]
    o.mt5_client.send_market_order.assert_not_called()


# C9: the stop button writes the connected account's file -----------------------------------------

def test_the_stop_button_without_an_engine_uses_the_connected_accounts_breaker_file(monkeypatch):
    monkeypatch.setattr(JarvisRequestHandler, "orchestrator", None)
    client = MagicMock()
    client.mode = "demo"
    with patch("jarvis.risk.circuit_breaker.CircuitBreaker") as breaker:
        status, payload = _post("/api/action/emergency_stop", {}, client)
    assert payload["circuit_breaker"] == "TRIPPED"
    assert "demo" in breaker.call_args.kwargs["db_path"]
    breaker.return_value.trip.assert_called_once()


# C6: tail risk of the open book ------------------------------------------------------------------

def _eur(side="BUY", sl=1.0680):
    return SimpleNamespace(ticket=1, symbol="EURUSD", type=side, volume=0.01, open_price=1.0780, sl=sl)


def _bars(symbol):
    import pandas as pd
    close = [1.10] * 61 + [1.078] * 21                     # one -2% day in 81 daily returns
    return pd.DataFrame({"time": pd.date_range("2026-08-03", periods=len(close), freq="D"), "close": close})


def test_expected_shortfall_is_the_mean_of_the_worst_days():
    assert tail_risk.expected_shortfall(list(range(-100, 100))) == pytest.approx(98.0)   # worst 5 of 200
    assert tail_risk.expected_shortfall([5.0, 6.0, 7.0]) == 0.0                           # a tail that gains


def test_the_book_shortfall_replays_real_daily_returns_and_the_stress_gaps_the_stops():
    tail_risk._memo.clear()
    out = tail_risk.book_tail_risk([_eur()], _bars, equity=400.0)
    # worst 3 of 81 days: -2%, 0, 0 on 0.01 lot at 1.078; the -2% day ($21.56) stops out at -$10
    assert out["es_usd"] == pytest.approx(10.0 / 3, abs=0.01) and out["days"] == 81
    assert out["stress_loss_usd"] == pytest.approx(3 * 10.0)            # $10 to the stop, gapped three times
    assert out["stress_loss_pct"] == pytest.approx(7.5)
    tail_risk._memo.clear()
    assert tail_risk.book_tail_risk([_eur("SELL", sl=1.0880)], _bars, equity=400.0)["es_usd"] == 0.0


def test_the_shortfall_is_uncapped_without_a_stop_and_counts_a_moved_stop():
    tail_risk._memo.clear()
    assert tail_risk.book_tail_risk([_eur(sl=0.0)], _bars, equity=400.0)["es_usd"] == pytest.approx(0.02 * 1078 / 3, abs=0.01)
    trailed = _eur(sl=1.0760)
    trailed.current_price = 1.0800                                     # $4 left to a trailed stop
    assert tail_risk.book_tail_risk([trailed], _bars, equity=400.0)["es_usd"] == pytest.approx(4.0 / 3, abs=0.01)


def test_no_real_bars_means_no_shortfall_number_and_the_stress_still_shows():
    tail_risk._memo.clear()
    out = tail_risk.book_tail_risk([_eur()], lambda s: None, equity=400.0)
    assert out["es_usd"] is None and out["es_pct"] is None and "EURUSD" in out["detail"]
    assert out["stress_loss_usd"] == pytest.approx(30.0)
    assert system_monitor.check_tail_risk(out, 5.0, 20.0)["status"] == system_monitor.OK


def test_a_tail_over_the_daily_limit_raises_an_alert():
    c = system_monitor.check_tail_risk({"es_pct": 6.1, "stress_loss_pct": 9.0, "days": 250}, 5.0, 20.0)
    assert c["status"] == system_monitor.WARN and "daily loss limit" in c["detail"]


# C7: every limit against its use -----------------------------------------------------------------

def test_the_risk_status_lists_every_limit_with_its_state():
    engine = _gating.RiskEngine(is_backtest=True, max_daily_loss_pct=5.0, max_drawdown_pct=20.0)
    engine.drawdown_guard.update_equity_benchmarks(1000.0, 1000.0)
    st = engine.get_risk_status(960.0, 960.0, positions=[], tail={"es_pct": 1.2, "stress_loss_pct": 3.0, "days": 250})
    rows = {r["name"]: r for r in st["limits"]}
    assert rows["Daily loss"]["value"] == 4.0 and rows["Daily loss"]["state"] == "near"
    assert rows["Weekly loss"]["limit"] == st["max_weekly_loss_pct"]
    assert rows["Expected shortfall, one day at 97.5%"]["state"] == "ok"
    assert {"drawdown", "daily", "streak", "heat", "combined", "min_lot_allowance_pct"} <= set(st["sizing"])


# C8: saved safe mode and the watchdog switch ----------------------------------------------------

def test_safe_mode_survives_a_restart(monkeypatch, tmp_path):
    from jarvis.application import state_manager as sm
    monkeypatch.setattr(sm, "SAFE_MODE_FLAG", str(tmp_path / "safe_mode.on"))
    state = sm.StateManager.__new__(sm.StateManager)
    state._init_state()
    assert state.is_safe_mode is False and state.toggle_safe_mode() is True
    again = sm.StateManager.__new__(sm.StateManager)
    again._init_state()                                     # a new process reads the saved switch
    assert again.is_safe_mode is True and again.toggle_safe_mode() is False
    assert not (tmp_path / "safe_mode.on").exists()


def test_the_watchdog_switch_writes_and_clears_its_flag_file(monkeypatch, tmp_path):
    from jarvis.api import server
    flag = tmp_path / "engine_keepalive.off"
    monkeypatch.setattr(server, "ENGINE_KEEPALIVE_OFF", str(flag))
    assert _post("/api/action/engine_keepalive", {"enabled": False}, MagicMock())[1] == {"enabled": False}
    assert flag.exists()
    assert _post("/api/action/engine_keepalive", {"enabled": True}, MagicMock())[1] == {"enabled": True}
    assert not flag.exists()


# Operator choice 2026-12-18: gold keeps its full minimum-lot allowance through a drawdown (demo) --------

@pytest.mark.parametrize("mode, override, drawdown, daily, opens", [
    ("demo", ["XAUUSD"], 0.47, 1.0, True),     # the case that blocked gold: $12.70 risk, allowance cut to $6.86
    ("live", ["XAUUSD"], 0.47, 1.0, False),    # real money keeps the cut
    ("demo", [], 0.47, 1.0, False),            # a symbol the operator did not list keeps the cut
    ("demo", ["XAUUSD"], 0.47, 0.5, False),    # a bad day still shrinks it
    ("demo", ["XAUUSD"], 0.0, 1.0, False),     # drawdown at the limit still halts
])
def test_gold_minimum_lot_ignores_only_the_drawdown_cut(monkeypatch, mode, override, drawdown, daily, opens):
    from jarvis.config.settings import SETTINGS
    fx = _adaptive.TestAdaptiveSameSymbolRisk("test_01_first_trade_authorization")
    fx.setUp()
    eng, d, acct = fx.risk_engine, fx.decision, fx.account
    monkeypatch.setattr(SETTINGS.risk, "min_lot_override_symbols", override)
    monkeypatch.setattr(SETTINGS.risk, "min_lot_override_max_risk_pct", 3.5)
    monkeypatch.setattr(SETTINGS.risk, "min_lot_max_risk_pct", 2.5)
    monkeypatch.setattr(eng, "mode", mode)
    monkeypatch.setattr(eng.drawdown_guard, "get_risk_multiplier", lambda e: drawdown)
    monkeypatch.setattr(eng.drawdown_guard, "get_daily_risk_multiplier", lambda e: daily)
    acct.balance = acct.equity = acct.free_margin = 417.3
    acct.margin = 0.0
    eng.drawdown_guard.daily_start_equity = eng.drawdown_guard.weekly_start_equity = eng.drawdown_guard.peak_equity = 417.3
    d.stop_loss = d.entry_price - 12.70
    d.take_profit = d.entry_price + 2.8 * 12.70
    with patch("jarvis.backtesting.exit_geometry.deployment_refusal", lambda s, style=None: None):
        res = eng.authorize_execution(d, acct, [], fx.sym_info, current_spread_pips=1.5, max_allowed_spread_pips=35.0,
                                      context=fx.context)
    assert res["authorized"] is opens, res
    assert res["lots"] == (0.01 if opens else 0.0)
    if not opens:
        assert any("Risk Ceiling" in r for r in res["reasons"]), res["reasons"]
