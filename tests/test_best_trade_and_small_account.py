"""Best-trade alerts (once per setup, plain status) and balance-based sizing from a $90 account."""
from types import SimpleNamespace as NS

import pytest

from jarvis.application.orchestrator import JarvisOrchestrator
from jarvis.config.runtime import offline_mode
from jarvis.intelligence import best_trade as BT
from jarvis.markets import alerts
from jarvis.markets.data import store
from jarvis.observability.decision_journal import GateTrace
from jarvis.risk.account_tier import min_lot_fit, min_lot_risk_cap
from jarvis.risk.position_sizing import PositionSizer

# Broker specs read from the XM terminal on 2026-12-13 (contract, $ per 1.0 price per lot, min lot, step), and the
# median scalp stop of the engine's own candidates.
SPECS = {
    "EURUSD": (1.17, 0.00084, 100000.0, 100000.0, 0.01, 0.001),
    "ETHUSD": (1474.0, 13.34, 1.0, 1.0, 0.02, 0.01),
    "SOLUSD": (57.4, 2.5, 10.0, 10.0, 0.05, 0.01),
    "BTCUSD": (47692.0, 450.0, 1.0, 1.0, 0.01, 0.01),
    "XAUUSD": (3731.0, 11.97, 100.0, 100.0, 0.01, 0.001),
}


def _lots(symbol, balance):
    price, stop, contract, per_price, vmin, step = SPECS[symbol]
    info = {"canonical": symbol, "trade_contract_size": contract, "trade_tick_value": per_price * 1e-5,
            "trade_tick_size": 1e-5, "volume_min": vmin, "volume_max": 100.0, "volume_step": step}
    return PositionSizer.calculate_lot_size(balance, price, price - stop, 1.0, info, trade_style="SCALP"), stop * per_price


@pytest.mark.parametrize("symbol", SPECS)
def test_lots_grow_with_the_balance_and_never_break_the_risk_ceiling(symbol):
    last = 0.0
    for balance in (90, 150, 422, 1000):
        lots, risk_per_lot = _lots(symbol, balance)
        assert lots >= last
        assert lots * risk_per_lot <= min_lot_risk_cap(balance, symbol, "SCALP")[0] + 1e-6
        last = lots
    assert last > 0  # every symbol is tradable by $1,000


def test_a_90_dollar_account_trades_forex_and_eth_but_not_btc_or_gold():
    assert {s for s in SPECS if _lots(s, 90)[0] > 0} == {"EURUSD", "ETHUSD", "SOLUSD"}


def test_needed_balance_is_the_first_one_that_fits():
    fit = min_lot_fit(90, "BTCUSD", "SCALP", 450.0, 0.01, 1.0)
    assert not fit["fits"] and fit["needs_usd"] == 180.0
    assert min_lot_fit(fit["needs_usd"], "BTCUSD", "SCALP", 450.0, 0.01, 1.0)["fits"]


_announce = BT.announce  # before conftest silences it for the suite

ETH = {"trade_contract_size": 1.0, "trade_tick_value": 0.01, "trade_tick_size": 0.01, "volume_min": 0.02}


def _cand(**kw):
    base = dict(symbol="ETHUSD", trade_style="DAY_TRADING", timeframe="H1/M15/M5", bias="BUY", entry_price=1470.0,
                stop_loss=1440.0, take_profit=1530.0, risk_reward_ratio=2.0)
    return NS(**{**base, **kw})


def _row(equity=90.0, trace=None, execution=None, lots=None, **kw):
    return BT.setup_row(_cand(**kw), equity, ETH, trace, execution, lots)


def test_row_says_opened_too_small_or_why_it_waits():
    assert _row(execution={"status": "FILLED"}, lots=0.03)["status"] == "opened"
    small = _row(stop_loss=1200.0)
    assert small["status"] == "too_small" and small["needs_usd"] == 220.0 and "$220" in small["note"]
    waiting = _row(trace=GateTrace("ETHUSD").reject("STYLE_DISPATCH_OFF", "x"))
    assert waiting["status"] == "waiting" and "settings" in waiting["note"]
    assert _row(trade_style="SWING")["timeframe"] == "H1"
    assert "not confirmed" in _row(execution={"status": "UNKNOWN"}, lots=0.02)["note"]


def test_a_setup_is_announced_once_then_when_it_opens_or_expires():
    book = BT.BestTrades()
    live, ev = book.update([_row()], now=0)
    assert [e for e, _ in ev] == ["found"] and live[0]["found_at"] == 0 and live[0]["timeframe"] == "M15"
    assert book.update([_row()], now=60)[1] == []                      # repeat
    assert book.update([], now=120)[0]                                 # a flicker keeps the lines
    assert [e for e, _ in book.update([_row(execution={"status": "FILLED"}, lots=0.02)], now=180)[1]] == ["opened"]
    assert book.update([], now=180 + 901) == ([], [])                  # opened setups leave quietly
    book.update([_row()], now=5000)
    assert [e for e, _ in book.update([], now=5000 + 901)[1]] == ["expired"]


def test_message_names_side_timeframe_levels_lots_and_risk():
    text = BT.message(_row())
    assert "BUY ETHUSD on M15" in text and "entry 1470" in text and "0.03 lots, risk $0.90" in text  # 1% of $90
    assert _row(equity=1000.0)["lots"] == 0.33                         # the lot follows the balance


def test_alert_reaches_the_dashboard_store(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "_path", lambda: str(tmp_path / "m.db"))
    alerts._RECENT.clear()
    with offline_mode():
        _announce("found", _row())
    assert alerts.fired() == []                                        # replays write nothing
    _announce("found", {**_row(), "found_at": 1.0})
    fired = alerts.fired()
    assert fired[0]["type"] == "best_trade_found" and fired[0]["value"]["timeframe"] == "M15"
    assert alerts.recent_since(0)[-1]["id"] == fired[0]["id"]          # and the live stream


def test_only_setups_the_engine_would_send_are_best_trades(monkeypatch):
    from dataclasses import dataclass

    @dataclass
    class C:
        name: str
        is_actionable: bool
        decision_obj: NS
    orch = JarvisOrchestrator.__new__(JarvisOrchestrator)
    monkeypatch.setattr(JarvisOrchestrator, "_would_send", lambda self, c: c.is_actionable)
    ranked = [C("good", True, NS()), C("near miss", False, NS()), C("too big", False, NS(size_blocked=True))]
    assert [c.name for c in orch._find_best_trades(ranked)] == ["good", "too big"]


def test_a_setup_only_the_balance_rules_out_is_announced_with_the_balance_it_needs(monkeypatch):
    """Through the real arbiter: the same gold setup is tradable at $1,000 and "needs about $X" at $90."""
    from test_arbiter_intermarket import _create_mock_context, _create_mock_decision

    from jarvis.data.symbol_registry import LIVE_SPECS
    from jarvis.intelligence.opportunity_arbiter import UniversalOpportunityArbiter
    gold = {"trade_contract_size": 100.0, "trade_tick_value": 1.0, "trade_tick_size": 0.01, "volume_min": 0.01}
    monkeypatch.setitem(LIVE_SPECS, "XAUUSD", gold)
    orch = JarvisOrchestrator.__new__(JarvisOrchestrator)
    orch.mode = "demo"

    def found(balance):
        d = _create_mock_decision("XAUUSD", "BUY")
        d.account_balance, d.dispatch_vetoes = balance, []
        c = UniversalOpportunityArbiter().evaluate_opportunity(d, _create_mock_context("XAUUSD"), trade_style="SWING")
        return orch._find_best_trades([c]), c
    ok, cand = found(1000.0)
    assert ok == [cand] and cand.is_actionable
    small, cand = found(90.0)
    assert small == [cand] and not cand.is_actionable  # announced, never sent
    row = BT.setup_row(cand, 90.0, gold, None, None, None)
    assert row["status"] == "too_small" and min_lot_fit(row["needs_usd"], "XAUUSD", "SWING", 10.0, 0.01, 100.0)["fits"]


def test_an_opened_trade_shows_the_broker_fill_not_the_planned_price():
    fill = {"status": "FILLED", "price": 1476.5, "sl": 1446.5, "tp": 1536.5}
    row = _row(execution=fill, lots=0.02)
    assert (row["entry"], row["stop"], row["target"]) == (1476.5, 1446.5, 1536.5)


def test_a_practice_setup_is_labelled():
    gate = NS(consistent={"passes": False, "demo_override": True})
    assert "practice" in _row(decision_obj=NS(quality_gate=gate))["note"]
    assert "practice" not in _row()["note"]
