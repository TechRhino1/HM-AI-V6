"""Production audit 2026-11-29, PR 1: fail-closed paths, the sizing ceiling, the weekend clock,
the Friday entry cut-off and the weekend flatten."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from jarvis.market.sessions import SessionEngine, fx_weekend_window


def utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


# ── Fail closed ──────────────────────────────────────────────────────────────

def test_an_unreadable_quarantine_ledger_refuses_the_forward_test(monkeypatch):
    from jarvis.data.schemas import AccountSnapshot
    from jarvis.execution import strategy_quarantine
    from jarvis.risk.risk_engine import RiskEngine

    def boom(*a, **k):
        raise RuntimeError("ledger locked")
    monkeypatch.setattr(strategy_quarantine, "is_quarantined", boom)
    eng = RiskEngine(mode="demo")
    acct = AccountSnapshot(login=1, server="s", balance=1000.0, equity=1000.0, margin=0.0,
                           free_margin=1000.0, margin_level=0.0, leverage=100)
    res = eng.authorize_forward_test("EURUSD", "BUY", 1.1000, 1.0950, 0.01, acct, [],
                                     symbol_info={}, strategy="FT_TEST")
    assert not res["authorized"]
    assert any("STRATEGY_QUARANTINE_UNAVAILABLE" in r for r in res["reasons"])


def test_a_broken_exit_router_falls_back_to_the_lock_not_the_unlocked_policy(monkeypatch):
    from jarvis.config import runtime
    from jarvis.execution import exit_policy

    monkeypatch.setattr(runtime, "is_offline", lambda: False)

    def boom(*a, **k):
        raise RuntimeError("settings unreadable")
    monkeypatch.setattr(exit_policy, "live_exit_mode", boom)
    exit_policy._RESOLVED_POLICY_CACHE.clear()
    pol = exit_policy.ExitPolicy.for_symbol("EURUSD", None, trade_style="DAY_TRADING")
    assert pol.profit_locks is False and pol.trail_mode == "institutional"


def test_an_unreadable_operator_halt_halts(tmp_path, monkeypatch):
    import sqlite3
    from jarvis.config import runtime
    from jarvis.risk.circuit_breaker import CircuitBreaker

    monkeypatch.setattr(runtime, "is_offline", lambda: False)
    db = tmp_path / "cb.db"
    cb = CircuitBreaker(db_path=str(db))
    assert cb.operator_halt is False
    con = sqlite3.connect(db)
    con.execute("ALTER TABLE circuit_state RENAME COLUMN operator_halt TO halt_gone")
    con.commit()
    con.close()
    cb.operator_halt = False
    cb._load_state()
    assert cb.operator_halt is True


# ── Sizing ceiling: behaviour, not line order ────────────────────────────────

# Before the fix these cases sized to 1.25% / 1.20% (vol_scalar 1.25 lifted the ceiling itself).
@pytest.mark.parametrize("symbol,contract,entry,sl,balance", [
    ("EURUSD", 100000.0, 1.1000, 1.0950, 10000.0),
    ("ETHUSD", 1.0, 3000.0, 2900.0, 1000.0),
    ("ETHUSD", 1.0, 3000.0, 2900.0, 50000.0),
])
@pytest.mark.parametrize("atr_ratio", [0.33, 0.5, 1.0, 3.0])
def test_low_volatility_never_lifts_risk_above_the_callers_cap(symbol, contract, entry, sl, balance, atr_ratio):
    from jarvis.data.symbol_registry import get_dollar_risk_per_price_unit
    from jarvis.risk.position_sizing import PositionSizer

    info = {"name": symbol, "volume_min": 0.01, "volume_max": 1000.0, "volume_step": 0.01,
            "trade_contract_size": contract}
    cap = 1.0
    lots = PositionSizer.calculate_lot_size(balance, entry, sl, cap, info, atr_ratio=atr_ratio,
                                            model_confidence=0.95, pattern_sample_size=50)
    risk = lots * abs(entry - sl) * get_dollar_risk_per_price_unit(symbol, info)
    assert lots > 0.01  # the min-lot floor does not bind here
    assert risk <= balance * cap / 100.0 + 1e-6


# ── Weekend clock: Friday 17:00 New York, DST-aware ─────────────────────────

@pytest.mark.parametrize("now,close,reopen", [
    ("2026-11-25T12:00", "2026-11-27T22:00", "2026-11-29T22:00"),   # winter: 22:00 UTC
    ("2026-07-01T12:00", "2026-07-03T21:00", "2026-07-05T21:00"),   # summer: 21:00 UTC
    ("2026-11-28T12:00", "2026-11-27T22:00", "2026-11-29T22:00"),   # Saturday: this weekend
    ("2026-11-29T22:01", "2026-12-04T22:00", "2026-12-06T22:00"),   # Sunday after reopen: next one
])
@pytest.mark.weekend_clock
def test_week_close_follows_new_york(now, close, reopen):
    assert fx_weekend_window(utc(now)) == (utc(close), utc(reopen))


@pytest.mark.weekend_clock
def test_winter_friday_2130_utc_is_still_open():
    st = SessionEngine.get_market_trading_status("EURUSD", utc("2026-11-27T21:30"))
    assert st["is_open"] is True
    assert SessionEngine.get_market_trading_status("EURUSD", utc("2026-11-27T22:00"))["is_open"] is False
    assert SessionEngine.minutes_to_week_close("XAUUSD", utc("2026-11-27T21:30")) == 30.0
    assert SessionEngine.minutes_to_week_close("BTCUSD", utc("2026-11-27T21:30")) is None


# ── Friday entry cut-off at the dispatch choke point ────────────────────────

def _engine():
    from jarvis.execution.execution_engine import ExecutionEngine
    eng = ExecutionEngine.__new__(ExecutionEngine)
    eng.mt5_client = SimpleNamespace(mode="demo")
    eng._pre_send_verify = MagicMock(return_value=None)
    eng._execute_decision_impl = MagicMock(return_value={"status": "FILLED"})
    return eng


@pytest.mark.parametrize("symbol,to_close,blocked", [
    ("EURUSD", 239.0, True), ("XAUUSD", 30.0, True), ("EURUSD", 241.0, False), ("BTCUSD", None, False),
])
def test_entry_cutoff_before_the_weekend(monkeypatch, symbol, to_close, blocked):
    monkeypatch.setattr(SessionEngine, "minutes_to_week_close", staticmethod(lambda s, dt=None: to_close))
    eng = _engine()
    dec = SimpleNamespace(symbol=symbol, execution_authorized=True, bias="BUY")
    res = eng.execute_decision(dec, 0.01, {})
    assert (res["status"] == "BLOCKED") is blocked
    if blocked:
        assert res["reason"].startswith("WEEKEND_ENTRY_CUTOFF")
        eng._execute_decision_impl.assert_not_called()


# ── Weekend flatten ─────────────────────────────────────────────────────────

def _monitor():
    from jarvis.execution.position_monitor import PositionMonitorEngine
    m = PositionMonitorEngine.__new__(PositionMonitorEngine)
    m._is_manual_trade = lambda p: False
    m._get_news_calendar_cached = lambda now: []
    m._apply_margin_ladder = lambda positions, ml: None
    m._initial_risk_dist = {}
    m._peak_favorable_price = {}
    m._execute_exit = MagicMock(return_value=True)
    m._alert_weekend_carry = MagicMock()
    return m


def _pos(symbol, profit=-12.0):
    return SimpleNamespace(ticket=7, symbol=symbol, type="BUY", open_price=1.10, current_price=1.09,
                           sl=0.0, tp=0.0, profit=profit, comment="FT_x")


@pytest.mark.weekend_clock
def test_flatten_closes_losers_and_forward_tests_without_a_stop():
    m = _monitor()
    m._apply_position_protocols([_pos("EURUSD")], SimpleNamespace(margin_level=0.0), 0, 0,
                                now=utc("2026-11-27T21:40"))
    m._execute_exit.assert_called_once()
    assert m._execute_exit.call_args.kwargs["reason"] == "WEEKEND_FLATTEN"


@pytest.mark.weekend_clock
def test_flatten_spares_crypto_and_waits_until_the_window():
    m = _monitor()
    m._apply_position_protocols([_pos("BTCUSD")], SimpleNamespace(margin_level=0.0), 0, 0,
                                now=utc("2026-11-27T21:40"))
    m._apply_position_protocols([_pos("EURUSD")], SimpleNamespace(margin_level=0.0), 0, 0,
                                now=utc("2026-11-27T21:00"))
    assert not [c for c in m._execute_exit.call_args_list if c.kwargs.get("reason") == "WEEKEND_FLATTEN"]


@pytest.mark.weekend_clock
def test_a_failed_close_retries_and_alerts_once_the_market_is_shut():
    m = _monitor()
    m._execute_exit.return_value = False
    acct = SimpleNamespace(margin_level=0.0)
    m._apply_position_protocols([_pos("XAUUSD")], acct, 0, 0, now=utc("2026-11-27T21:45"))
    m._alert_weekend_carry.assert_not_called()
    m._apply_position_protocols([_pos("XAUUSD")], acct, 0, 0, now=utc("2026-11-27T22:05"))
    assert m._execute_exit.call_count == 2
    m._alert_weekend_carry.assert_called_once()


def test_flatten_layer_ships_enforced():
    from jarvis.config.settings import MonitorLayerSettings
    assert MonitorLayerSettings().weekend_flatten == "enforce"
