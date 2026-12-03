"""Audit 2026-12-04: the numbers the engine decides on, and small-account ($100) trading."""
import sqlite3
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from jarvis.config.settings import SETTINGS
from jarvis.data.schemas import AccountSnapshot, PositionSnapshot
from jarvis.risk.account_tier import min_lot_risk_cap
from jarvis.risk.exposure import ExposureManager
from jarvis.risk.position_sizing import PositionSizer

GOLD = {"name": "GOLD.i#", "volume_min": 0.01, "volume_max": 100.0, "volume_step": 0.01,
        "trade_contract_size": 100.0, "trade_tick_value": 1.0, "trade_tick_size": 0.01}
EURUSD = {"name": "EURUSD#", "volume_min": 0.01, "volume_max": 100.0, "volume_step": 0.01,
          "trade_contract_size": 100000.0, "trade_tick_value": 1.0, "trade_tick_size": 0.00001}


def _acct(eq):
    return AccountSnapshot(login=1, server="demo", balance=eq, equity=eq, margin=1.0,
                           free_margin=eq - 1.0, margin_level=10000.0, leverage=500)


def _pos(t, sym, price, sl):
    return PositionSnapshot(ticket=t, symbol=sym, type="BUY", volume=0.01, open_price=price, current_price=price,
                            sl=sl, tp=price * 1.02, profit=0.0, swap=0.0, commission=0.0,
                            open_time=datetime.now(), magic=888999)


@pytest.fixture
def override(monkeypatch):
    monkeypatch.setattr(SETTINGS.risk, "min_lot_override_symbols", ["XAUUSD", "ETHUSD", "BTCUSD"])
    monkeypatch.setattr(SETTINGS.risk, "min_lot_override_max_risk_pct", 0.0)


# --- the numbers ---------------------------------------------------------------------------------

def test_live_r_reads_the_entry_stop_when_the_journal_has_one():
    from jarvis.analytics.performance import entry_stop_sql, net_r_multiple
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE executed_trades (entry_price REAL, sl REAL)")
    assert entry_stop_sql(con) == "sl"  # ledger older than schema v9
    con.execute("ALTER TABLE executed_trades ADD COLUMN initial_sl REAL")
    con.execute("INSERT INTO executed_trades VALUES (1.1000, 1.1000, 1.0950)")  # stop trailed to entry
    con.execute("INSERT INTO executed_trades VALUES (1.1000, 1.0980, NULL)")    # no verified entry stop
    stops = [r[0] for r in con.execute(f"SELECT {entry_stop_sql(con)} FROM executed_trades")]
    assert stops == [1.0950, 1.0980]
    # 0.01 lot, 50 pip entry stop = $5 risk; +$5 is +1R. From the trailed stop it was unmeasurable.
    assert net_r_multiple("EURUSD", 1.1000, stops[0], 0.01, 5.0) == pytest.approx(1.0)
    assert net_r_multiple("EURUSD", 1.1000, 1.1000, 0.01, 5.0) is None


def test_cost_in_r_does_not_depend_on_account_or_lot_size():
    from jarvis.data.symbol_registry import resolve
    from jarvis.intelligence.decision_engine import _trade_cost_r
    ctx = SimpleNamespace(volatility=SimpleNamespace(current_spread_pips=1.3, atr=0.0010))
    # 1.3 pip spread + 2% of a 10 pip ATR, over a 20 pip stop
    assert _trade_cost_r(ctx, resolve("EURUSD"), 0.0020) == pytest.approx((0.00013 + 0.00002) / 0.0020)


def test_win_and_loss_probability_sum_to_one_when_the_cap_binds():
    from jarvis.intelligence.decision_engine import _probability_layer
    _, win, loss = _probability_layer(0.90, 0.88, 0.35, 300, 500, "bayes")
    assert win == pytest.approx(0.40) and win + loss == pytest.approx(1.0)


def test_last_broker_spec_prices_callers_that_have_no_client():
    from jarvis.data.symbol_registry import LIVE_SPECS, get_dollar_risk_per_price_unit
    registry = get_dollar_risk_per_price_unit("GER40")
    LIVE_SPECS["GER40"] = {"trade_tick_value": 0.0116, "trade_tick_size": 0.01, "volume_min": 0.1}
    assert get_dollar_risk_per_price_unit("GER40") == pytest.approx(1.16) != registry


def test_a_failed_pending_order_lookup_is_an_error_not_an_empty_list():
    from jarvis.execution.mt5_client import MT5Client
    client = MT5Client(mode="live")
    client.is_connected = True
    with patch("jarvis.execution.mt5_client.MT5_AVAILABLE", True), patch("jarvis.execution.mt5_client.mt5") as m:
        m.orders_get.return_value, m.last_error.return_value = None, (-10004, "No IPC connection")
        with pytest.raises(RuntimeError):
            client.get_pending_orders("EURUSD")
        m.orders_get.return_value, m.last_error.return_value = (), (1, "Success")
        assert client.get_pending_orders("EURUSD") == []


def test_unknown_equity_blocks_the_order():
    from jarvis.execution.execution_engine import ExecutionEngine
    mt5 = MagicMock()
    mt5.get_symbol_trading_spec.return_value = dict(EURUSD, point=0.00001, digits=5, spread=13,
                                                    trade_stops_level=0, trade_freeze_level=0)
    state = MagicMock(is_safe_mode=False, is_circuit_broken=False, is_drawdown_limit_reached=False)
    state.account = None
    state.get_market_context.return_value = None
    decision = MagicMock(symbol="EURUSD", bias="BUY", entry_price=1.1000, stop_loss=1.0950, take_profit=1.1100,
                         risk_reward_ratio=2.0, decision="EXECUTE", execution_authorized=True, order_type="MARKET")
    res = ExecutionEngine(mt5_client=mt5, state_manager=state).execute_decision(decision, lots=0.01)
    assert res["status"] == "BLOCKED" and "equity unknown" in res["reason"]
    mt5.send_market_order.assert_not_called()
    mt5.place_pending_order.assert_not_called()


# --- small accounts ------------------------------------------------------------------------------

def test_min_lot_ceiling_is_unchanged_without_the_override():
    assert min_lot_risk_cap(100.0, "XAUUSD", "DAY_TRADING") == pytest.approx((2.5, 2.5))
    assert min_lot_risk_cap(100.0, "BTCUSD", "SWING") == pytest.approx((2.5, 2.5))


def test_override_lets_the_listed_symbols_risk_half_the_drawdown_limit(override, monkeypatch):
    assert min_lot_risk_cap(100.0, "GOLD.i#", "DAY_TRADING") == pytest.approx((10.0, 10.0))
    assert min_lot_risk_cap(100.0, "ETHUSD#", "SWING") == pytest.approx((10.0, 10.0))
    assert min_lot_risk_cap(100.0, "EURUSD", "SWING") == pytest.approx((2.5, 2.5))  # not listed
    monkeypatch.setattr(SETTINGS.risk, "min_lot_override_max_risk_pct", 6.0)
    assert min_lot_risk_cap(100.0, "XAUUSD", "SWING")[1] == 6.0


def test_gold_minimum_lot_on_100_dollars(override):
    size = lambda sl: PositionSizer.calculate_lot_size(100.0, 4000.0, sl, 1.0, GOLD, trade_style="DAY_TRADING")
    assert size(3992.0) == 0.01   # $8 at the stop = 8%: inside the 10% ceiling
    assert size(3972.0) == 0.0    # $28 = 28%: still refused


def test_gold_minimum_lot_on_100_dollars_without_the_override():
    assert PositionSizer.calculate_lot_size(100.0, 4000.0, 3992.0, 1.0, GOLD, trade_style="DAY_TRADING") == 0.0


def test_an_oversized_minimum_lot_must_be_the_only_position_at_risk(override):
    exp = ExposureManager(max_open_positions=3, max_portfolio_risk_pct=2.5)
    alone = exp.check_exposure("XAUUSD", [], _acct(100.0), incoming_risk_usd=8.0)
    assert not any("Portfolio Risk Budget" in b for b in alone["breaches"])
    book = [_pos(1, "EURUSD", 1.1000, 1.0990)]  # $1 at risk
    crowded = exp.check_exposure("XAUUSD", book, _acct(100.0), incoming_risk_usd=8.0)
    assert any("Portfolio Risk Budget" in b for b in crowded["breaches"])
    # and nothing else may open beside it
    gold = [_pos(2, "GOLD.i#", 4000.0, 3992.0)]  # $8 at risk
    assert any("Portfolio Risk Budget" in b
               for b in exp.check_exposure("EURUSD", gold, _acct(100.0), incoming_risk_usd=1.0)["breaches"])


def test_the_operator_portfolio_limit_binds_on_a_small_account():
    exp = ExposureManager(max_open_positions=3, max_portfolio_risk_pct=2.5)
    book = [_pos(1, "EURUSD", 1.1000, 1.0950)]  # $5 = 1.1% of $449
    ok = exp.check_exposure("GBPUSD", book, _acct(449.0), incoming_risk_usd=5.0)       # 2.2%
    over = exp.check_exposure("GBPUSD", book, _acct(449.0), incoming_risk_usd=8.0)     # 2.9%
    assert not any("Portfolio Risk Budget" in b for b in ok["breaches"])
    assert any("Portfolio Risk Budget" in b for b in over["breaches"])


def test_max_symbol_positions_setting_is_enforced():
    exp = ExposureManager(max_open_positions=3, max_symbol_positions=1, max_portfolio_risk_pct=2.5)
    book = [_pos(1, "EURUSD", 1.1000, 1.0995)]
    assert any("Hard Max Exposure" in b for b in exp.check_exposure("EURUSD", book, _acct(5000.0))["breaches"])


def test_no_slot_is_held_for_gold_the_account_cannot_place():
    import time
    from jarvis.intelligence import auto_style
    exp = ExposureManager(max_open_positions=3, max_portfolio_risk_pct=2.5)
    book = [_pos(1, "EURUSD", 1.1000, 1.0999)]
    blocked = exp.check_exposure("GBPUSD", book, _acct(100.0))["breaches"]   # 2 slots under $250, 1 for gold
    assert any("reserved for XAUUSD" in b for b in blocked)
    auto_style._UNAFFORDABLE[("XAUUSD", "DAY_TRADING")] = (100.0, time.time())
    try:
        assert not any("Max Concurrent" in b for b in exp.check_exposure("GBPUSD", book, _acct(100.0))["breaches"])
        # more equity than when it was refused: gold may fit again, so the slot is held
        assert any("reserved for XAUUSD" in b for b in exp.check_exposure("GBPUSD", book, _acct(240.0))["breaches"])
    finally:
        auto_style._UNAFFORDABLE.clear()


def test_auto_prices_the_brokers_minimum_lot_not_a_hundredth(monkeypatch):
    from jarvis.backtesting import exit_geometry
    from jarvis.data.symbol_registry import LIVE_SPECS
    from jarvis.intelligence import auto_style
    monkeypatch.setattr(exit_geometry, "deployment_refusal", lambda s, st=None: None)
    monkeypatch.setattr(exit_geometry, "primary_style", lambda s, skip=(): "DAY_TRADING")
    cand = SimpleNamespace(symbol="US30", trade_style="DAY_TRADING",
                           decision_obj=SimpleNamespace(entry_price=47000.0, stop_loss=46800.0))
    try:
        # 200 points x $1 per point per lot: $2 at 0.01 lot looked affordable on $449 (cap $11.22)
        LIVE_SPECS["US30"] = {"trade_tick_value": 0.01, "trade_tick_size": 0.01, "volume_min": 0.01}
        assert auto_style.live_allowed(cand, equity=449.0) is None
        # the broker's minimum is 0.1 lot: $20 at the stop, which the sizer refuses
        LIVE_SPECS["US30"] = {"trade_tick_value": 0.01, "trade_tick_size": 0.01, "volume_min": 0.1}
        assert auto_style.live_allowed(cand, equity=449.0) == "unaffordable"
    finally:
        auto_style._UNAFFORDABLE.clear()


def test_strategy_weights_do_not_change_below_100_dollars():
    from jarvis.intelligence.strategy_selector import StrategySelector
    from jarvis.data.schemas import MarketRegime, RegimeOutput
    regime = RegimeOutput(primary_regime=MarketRegime.TREND_BULL, probabilities={"TREND_BULL": 0.9}, confidence=0.9)
    sel = StrategySelector()
    small = sel.select_strategy_probabilities(regime, None, account_equity=99.0, style="DAY_TRADING")
    assert small == sel.select_strategy_probabilities(regime, None, account_equity=5000.0, style="DAY_TRADING")
    assert small.get("MICRO_ACCOUNT_ADAPTIVE", 0.0) == 0.0


def test_lots_grow_with_the_account_and_stay_inside_the_risk_target():
    lots = [PositionSizer.calculate_lot_size(eq, 1.1000, 1.0980, 1.0, EURUSD, trade_style="DAY_TRADING")
            for eq in (100.0, 250.0, 500.0, 1000.0, 2500.0, 5000.0)]
    assert lots[0] == 0.01                      # the broker minimum: $2 = 2% of $100, inside 2.5%
    assert lots == sorted(lots) and lots[-1] > lots[0]
    for eq, lot in zip((1000.0, 2500.0, 5000.0), lots[3:]):
        assert lot * 0.0020 * 100000.0 <= eq * 0.01 + 1e-6  # never above 1% once past the minimum lot


def test_dispatch_floor_is_the_per_asset_floor_outside_practice_mode(monkeypatch):
    from jarvis.application.orchestrator import _CONFIDENCE_FLOOR, _promotion_hole
    from jarvis.config.settings import practice_floor
    monkeypatch.setattr(SETTINGS.gates, "practice_mode", False)
    d = SimpleNamespace(model_confidence=0.47, waiting_reasons=[], min_confidence=0.52)
    floor = practice_floor("demo", 2.0, max(_CONFIDENCE_FLOOR, d.min_confidence))
    assert _promotion_hole(d, "WAIT", floor).startswith("CONFIDENCE_GATE")
    assert _promotion_hole(d, "WAIT", _CONFIDENCE_FLOOR) == ""  # the flat floor let it through


def test_realistic_ev_uses_measured_payoff_not_planned_rr():
    """Phase 4 shadow field: p x measured win R - (1 - p) x measured loss R; a thin style pools every style."""
    import time
    from jarvis.analytics import performance as perf
    perf._PAYOFF_CACHE.update(at=time.time(), by={"SCALP": [0.6] * 12 + [-0.5] * 28, "SWING": [1.0, -1.0],
                                                  "ALL": [0.6] * 13 + [-0.5] * 29})
    try:
        scalp = perf.realistic_ev_r(0.30, "scalp")
        assert scalp == {"ev_r": round(0.30 * 0.6 - 0.70 * 0.5, 3), "n": 40, "basis": "SCALP"}
        assert perf.realistic_ev_r(0.30, "SWING")["basis"] == "ALL"
        assert perf.realistic_ev_r(None, "SCALP") is None and perf.realistic_ev_r(1.0, "SCALP") is None
    finally:
        perf._PAYOFF_CACHE.clear()


def test_paper_supertrend_variant_never_reaches_the_order_code(tmp_path, monkeypatch):
    """Phase 6: the SuperTrend(20,4) shadow journals under its own name and sends nothing."""
    import pandas as pd
    from types import SimpleNamespace
    from jarvis.forward_tests import research_leads, usdjpy_carry as ujc
    monkeypatch.setattr(research_leads, "forward_test_enabled", lambda o: True)
    sent = []
    monkeypatch.setattr(research_leads, "gated_forward_entry", lambda *a, **k: sent.append(a) or {"status": "FILLED"})
    close = [150.0 + 0.05 * i for i in range(60)]
    df = pd.DataFrame({"time": pd.date_range("2026-12-01", periods=60, freq="h"), "open": close,
                       "high": [c + 0.03 for c in close], "low": [c - 0.03 for c in close], "close": close})

    def no_broker():
        raise AssertionError("a paper variant read the broker's positions")
    orch = SimpleNamespace(mode="demo", data_feed=SimpleNamespace(fetch_rates=lambda *a, **k: df),
                           mt5_client=SimpleNamespace(get_tick=lambda s: {"ask": 153.02, "bid": 153.0, "age_s": 1.0},
                                                      get_open_positions=no_broker))
    ft = ujc.USDJPYCarryForwardTest(orch, state_dir=str(tmp_path), period=20, mult=4.0, name="lab_usdjpy_st20_4",
                                    real=False)
    ft.step()
    assert ft.state["open"] is not None and sent == []
    assert (tmp_path / "lab_usdjpy_st20_4_state.json").exists() and not (tmp_path / "usdjpy_carry_state.json").exists()


def test_ibs_limit_then_chase_is_noted_on_paper(tmp_path):
    """Phase 6: limit 0.5 x ATR(M5) under the ask for 6 bars, else the ask at the window's end. The bar
    forming at entry is skipped, so a low inside it does not count as a fill."""
    import pandas as pd
    from types import SimpleNamespace
    from jarvis.forward_tests import index_ibs as ibs
    t0 = pd.date_range("2026-12-04 10:00", periods=60, freq="5min")
    frame = {"df": pd.DataFrame({"time": t0, "open": 7400.0, "high": 7400.5, "low": 7399.5, "close": 7400.0})}
    ft = ibs.IndexIBSForwardTest(SimpleNamespace(mode="demo", mt5_client=None,
                                                 data_feed=SimpleNamespace(fetch_rates=lambda *a, **k: frame["df"])),
                                 symbols=("US500Cash#",), state_dir=str(tmp_path))

    def run(lows):
        ft.state["open"]["US500Cash#"] = {"entry_ask": 7401.0}
        frame["df"] = pd.DataFrame({"time": t0, "open": 7400.0, "high": 7400.5, "low": 7399.5, "close": 7400.0})
        ft._alt_arm("US500Cash#", 7401.0, 7400.0)                      # ATR 1.0 -> limit 7400.5, spread 1.0
        later = pd.date_range(t0[-1], periods=len(lows) + 1, freq="5min")
        frame["df"] = pd.DataFrame({"time": later, "open": 7402.0, "high": 7406.0,
                                    "low": [7399.5, *lows], "close": 7405.0})
        ft._alt_fill("US500Cash#")
        return ft.state["open"]["US500Cash#"]

    o = run([7390.0] + [7400.0] * 6)             # the 7390 low is in the bar that was forming at entry
    assert abs(o["alt_limit"] - 7400.5) < 1e-6 and o["alt_filled"] is False and o["alt_entry"] == 7406.0
    o = run([7400.0, 7400.0, 7399.4, 7400.0, 7400.0, 7400.0, 7400.0])
    assert o["alt_filled"] is True and abs(o["alt_entry"] - 7400.5) < 1e-6
    assert "alt_entry" not in run([7400.0] * 4)   # the window is not complete yet
