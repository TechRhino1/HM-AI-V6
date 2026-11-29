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



def test_a_broken_exit_router_keeps_hold_live_and_raises_offline(monkeypatch):
    from jarvis.config import runtime
    from jarvis.config.settings import SETTINGS
    from jarvis.execution import exit_policy

    def boom(*a, **k):
        raise RuntimeError("settings unreadable")
    monkeypatch.setattr(exit_policy, "live_exit_mode", boom)
    monkeypatch.setattr(SETTINGS.trading, "exit_hold_symbols", ["BTCUSD"], raising=False)
    exit_policy._RESOLVED_POLICY_CACHE.clear()
    monkeypatch.setattr(runtime, "is_offline", lambda: False)
    base = exit_policy.ExitPolicy._resolve("BTCUSD", None, "SWING", None)
    assert exit_policy.ExitPolicy.for_symbol("BTCUSD", None, trade_style="SWING") ==         exit_policy.institutional_lock(base, hold=True)
    monkeypatch.setattr(runtime, "is_offline", lambda: True)
    monkeypatch.setattr(runtime, "backtest_exit_mode", lambda: "live")
    with pytest.raises(RuntimeError):  # a backtest must not measure a substituted exit
        exit_policy.ExitPolicy.for_symbol("EURUSD", None, trade_style="SWING")


def test_an_unread_halt_is_not_written_back(tmp_path, monkeypatch):
    import sqlite3
    from jarvis.config import runtime
    from jarvis.risk.circuit_breaker import CircuitBreaker

    monkeypatch.setattr(runtime, "is_offline", lambda: False)
    db = tmp_path / "cb.db"
    cb = CircuitBreaker(db_path=str(db))
    real_connect = cb._connect

    class Flaky:  # the operator_halt SELECT fails once (a locked database), everything else works
        def __init__(self):
            self.c = real_connect()
        def execute(self, sql, *a):
            if "SELECT operator_halt" in sql:
                raise sqlite3.OperationalError("database is locked")
            return self.c.execute(sql, *a)
        def __getattr__(self, k):
            return getattr(self.c, k)
        def __enter__(self):
            return self.c.__enter__()
        def __exit__(self, *a):
            return self.c.__exit__(*a)
    monkeypatch.setattr(cb, "_connect", lambda: Flaky())
    cb._load_state()
    assert cb.operator_halt is True       # fail closed in memory
    monkeypatch.setattr(cb, "_connect", real_connect)
    cb._save_state()                      # e.g. a loss recorded meanwhile
    assert CircuitBreaker(db_path=str(db)).operator_halt is False  # the restart reads the real flag
    cb.trip("OPERATOR stop")
    assert CircuitBreaker(db_path=str(db)).operator_halt is True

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
def test_a_failed_close_retries_while_open_and_only_alerts_once_shut():
    m = _monitor()
    m._execute_exit.return_value = False
    acct = SimpleNamespace(margin_level=0.0)
    m._apply_position_protocols([_pos("XAUUSD")], acct, 0, 0, now=utc("2026-11-27T21:45"))
    m._alert_weekend_carry.assert_not_called()
    for t in ("2026-11-27T22:05", "2026-11-28T12:00"):  # shut: no order can fill, so none is sent
        m._apply_position_protocols([_pos("XAUUSD")], acct, 0, 0, now=utc(t))
    assert m._execute_exit.call_count == 1
    assert m._alert_weekend_carry.call_count == 2  # the alert itself is debounced


@pytest.mark.weekend_clock
def test_shadow_flatten_does_not_skip_the_other_protocols():
    m = _monitor()
    m._execute_exit.return_value = False  # layer in shadow/off: nothing closed
    m._initial_risk_dist = MagicMock()
    m._initial_risk_dist.get.return_value = 0.0
    m._apply_position_protocols([_pos("EURUSD")], SimpleNamespace(margin_level=0.0), 0, 0,
                                now=utc("2026-11-27T21:40"))
    m._initial_risk_dist.get.assert_called()  # reached the protocols past the flatten


@pytest.mark.weekend_clock
@pytest.mark.parametrize("now,flattened", [
    ("2026-11-29T22:30", False),   # reopened 22:00 UTC, spread still settling
    ("2026-11-29T23:05", True),    # an hour after the reopen
])
def test_a_position_that_carried_the_weekend_closes_after_the_reopen(now, flattened):
    m = _monitor()
    carried = _pos("EURUSD")
    carried.open_time = "2026-11-27T15:00:00"
    fresh = _pos("EURUSD")
    fresh.ticket, fresh.open_time = 8, "2026-11-29T22:10:00"
    m._apply_position_protocols([carried, fresh], SimpleNamespace(margin_level=0.0), 0, 0, now=utc(now))
    closed = [c.args[0].ticket for c in m._execute_exit.call_args_list if c.kwargs.get("reason") == "WEEKEND_FLATTEN"]
    assert closed == ([7] if flattened else [])


# ── Per-symbol broker hours and US holidays ─────────────────────────────────

@pytest.mark.weekend_clock
def test_european_indices_close_an_hour_before_fx():
    # Real MT5 M1: GER40/UK100 last Friday bar 15:59 New York, FX 16:57.
    t = utc("2026-11-27T20:35")  # 15:35 New York
    assert SessionEngine.minutes_to_week_close("GER40", t) == 25.0
    assert SessionEngine.minutes_to_week_close("UK100", utc("2026-11-27T21:05")) == 0.0
    assert SessionEngine.minutes_to_week_close("EURUSD", t) == 85.0


@pytest.mark.weekend_clock
def test_metals_and_indices_reopen_an_hour_after_fx():
    t = utc("2026-11-29T22:30")  # Sunday 17:30 New York
    assert SessionEngine.minutes_to_week_close("XAUUSD", t) == 0.0
    assert SessionEngine.minutes_to_week_close("US30", t) == 0.0
    assert SessionEngine.minutes_to_week_close("EURUSD", t) > 0.0


@pytest.mark.weekend_clock
@pytest.mark.parametrize("now,cal,close", [
    # Black Friday early close 1:00 p.m. New York
    ("2026-11-25T12:00", {"early": {"2026-11-27": "1:00 p.m."}}, "2026-11-27T18:00"),
    # Christmas Friday closed: the week ends on the Thursday half day
    ("2026-12-22T12:00", {"closed": {"2026-12-25": "Christmas"}, "early": {"2026-12-24": "1:00 p.m."}},
     "2026-12-24T18:00"),
    # New Year's Day Friday closed, a full Thursday
    ("2026-12-29T12:00", {"closed": {"2027-01-01": "New Year"}}, "2026-12-31T22:00"),
])
def test_us_holidays_bring_the_week_close_forward(now, cal, close):
    assert fx_weekend_window(utc(now), calendar=cal)[0] == utc(close)


def test_flatten_layer_ships_enforced():
    from jarvis.config.settings import MonitorLayerSettings
    assert MonitorLayerSettings().weekend_flatten == "enforce"




# ── Broker holiday calendar (measured on real MT5 bars, Dec 2025 - Nov 2026) ─────

@pytest.mark.parametrize("cls,closed,early,absent", [
    ("FX", {"2026-12-25", "2027-01-01"}, {"2026-12-24", "2026-12-31"}, {"2026-04-03", "2026-11-27", "2026-06-19"}),
    ("US_HOURS", {"2026-12-25", "2027-01-01", "2026-04-03"},
     {"2026-12-24", "2026-12-31", "2026-06-19", "2026-07-03", "2026-11-26", "2026-11-27"}, set()),
    ("EU_INDEX", {"2026-12-24", "2026-12-25", "2026-12-31", "2027-01-01", "2026-04-03"}, set(), {"2026-11-27"}),
])
def test_broker_holidays_match_the_real_bars(cls, closed, early, absent):
    from jarvis.market.sessions import broker_holidays
    cal = {k: {**broker_holidays(cls, 2026)[k], **broker_holidays(cls, 2027)[k]} for k in ("closed", "early")}
    assert closed <= set(cal["closed"]) and early <= set(cal["early"])
    assert not absent & (set(cal["closed"]) | set(cal["early"]))
    assert broker_holidays("US_HOURS", 2027)["closed"]["2027-03-26"] == "Good Friday"


@pytest.mark.weekend_clock
@pytest.mark.parametrize("symbol,now,close", [
    ("EURUSD", "2026-12-22T12:00", "2026-12-24T18:00"),   # Christmas Friday shut: Thursday 13:00 NY
    ("GER40", "2026-12-22T12:00", "2026-12-23T21:00"),    # GER40 shut Dec 24: Wednesday 16:00 NY
    ("EURUSD", "2026-03-30T12:00", "2026-04-03T21:00"),   # Good Friday: FX trades its full Friday
    ("XAUUSD", "2026-03-30T12:00", "2026-04-02T21:00"),   # gold shut Good Friday: Thursday 17:00 NY
    ("US30", "2026-11-23T12:00", "2026-11-27T18:00"),     # Black Friday 13:00 NY
    ("UK100", "2026-11-23T12:00", "2026-11-27T21:00"),    # UK100 normal on Black Friday
])
def test_holiday_week_close_per_symbol(monkeypatch, symbol, now, close):
    from jarvis.config import runtime
    from jarvis.market import sessions
    monkeypatch.setattr(runtime, "is_offline", lambda: False)
    monkeypatch.setattr(sessions, "_holiday_calendar", _REAL_HOLIDAY_CALENDAR)
    assert SessionEngine.week_window(symbol, utc(now))[0] == utc(close)


from jarvis.market.sessions import _holiday_calendar as _REAL_HOLIDAY_CALENDAR  # noqa: E402  (before conftest stubs it)
