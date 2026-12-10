"""Rollover flatten (operator rule 2026-12-10): no main-engine position holds through the
17:00 New York rollover; forward tests and manual trades are exempt; crypto on the hold list is not."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from jarvis.data.schemas import PositionSnapshot
from jarvis.execution.position_monitor import PositionMonitorEngine, JARVIS_MAGIC_NUMBER
from jarvis.market.sessions import next_rollover, last_rollover, minutes_to_rollover

UTC = timezone.utc
WINTER_ROLL = datetime(2026, 12, 10, 22, 0, tzinfo=UTC)  # 17:00 New York, EST


def test_rollover_times_follow_new_york_dst():
    assert next_rollover(datetime(2026, 12, 10, 21, 30, tzinfo=UTC)) == WINTER_ROLL
    assert next_rollover(datetime(2026, 7, 10, 20, 0, tzinfo=UTC)) == datetime(2026, 7, 10, 21, 0, tzinfo=UTC)
    assert next_rollover(WINTER_ROLL) == WINTER_ROLL + timedelta(days=1)  # strictly after
    assert last_rollover(WINTER_ROLL) == WINTER_ROLL
    assert last_rollover(WINTER_ROLL - timedelta(minutes=1)) == WINTER_ROLL - timedelta(days=1)
    assert minutes_to_rollover(WINTER_ROLL - timedelta(minutes=10)) == pytest.approx(10.0)


def _monitor():
    m = PositionMonitorEngine(mt5_client=MagicMock(magic_number=JARVIS_MAGIC_NUMBER), data_feed=MagicMock(),
                              context_engine=MagicMock(), state_manager=MagicMock(positions=[], account=None),
                              event_bus=MagicMock())
    m._execute_exit = MagicMock(return_value=True)
    return m


def _pos(opened, comment="HMA2_SWING_DEMO", magic=JARVIS_MAGIC_NUMBER, symbol="BTCUSD", ticket=7):
    return PositionSnapshot(ticket=ticket, symbol=symbol, type="BUY", volume=0.01, open_price=90000.0,
                            current_price=90100.0, sl=89000.0, tp=93000.0, profit=1.0, swap=0.0, commission=0.0,
                            open_time=opened.strftime("%Y-%m-%d %H:%M:%S"), magic=magic, comment=comment)


def _closed_reasons(m):
    return [c.kwargs.get("reason") for c in m._execute_exit.call_args_list]


def _run(m, pos, now):
    m._apply_position_protocols([pos], SimpleNamespace(margin_level=5000.0), 500.0, 500.0, now=now)


def test_engine_position_closes_before_rollover():
    m, now = _monitor(), WINTER_ROLL - timedelta(minutes=10)
    _run(m, _pos(now - timedelta(hours=3)), now)
    assert _closed_reasons(m) == ["ROLLOVER_FLATTEN"]


def test_no_close_well_before_rollover():
    m, now = _monitor(), WINTER_ROLL - timedelta(hours=3)
    _run(m, _pos(now - timedelta(hours=1)), now)
    assert "ROLLOVER_FLATTEN" not in _closed_reasons(m)


def test_position_carried_through_rollover_closes_after_settle():
    m = _monitor()
    _run(m, _pos(WINTER_ROLL - timedelta(hours=1)), WINTER_ROLL + timedelta(minutes=30))
    assert "ROLLOVER_FLATTEN" not in _closed_reasons(m)  # rollover spread still settling
    _run(m, _pos(WINTER_ROLL - timedelta(hours=1)), WINTER_ROLL + timedelta(minutes=61))
    assert "ROLLOVER_FLATTEN" in _closed_reasons(m)


def test_forward_tests_and_manual_trades_are_exempt():
    now = WINTER_ROLL - timedelta(minutes=5)
    m = _monitor()
    _run(m, _pos(now - timedelta(hours=3), comment="FT_UJST", symbol="USDJPY"), now)
    _run(m, _pos(now - timedelta(hours=3), magic=0, comment=""), now)
    assert "ROLLOVER_FLATTEN" not in _closed_reasons(m)


def test_layer_gate_ignores_crypto_hold_list_for_rollover_only(monkeypatch):
    from jarvis.config.settings import SETTINGS
    monkeypatch.setattr(SETTINGS.trading, "exit_hold_symbols", ["BTCUSD"])
    monkeypatch.setattr(SETTINGS.monitor_layers, "rollover_flatten", "enforce")
    monkeypatch.setattr(SETTINGS.monitor_layers, "weekend_flatten", "enforce")
    m = _monitor()
    pos = _pos(WINTER_ROLL - timedelta(hours=3))
    assert m._layer_gate(pos, "rollover_flatten", "CLOSE", "ROLLOVER_FLATTEN") is True
    assert m._layer_gate(pos, "weekend_flatten", "CLOSE", "WEEKEND_FLATTEN") is False
    monkeypatch.setattr(SETTINGS.monitor_layers, "rollover_flatten", "shadow")
    assert m._layer_gate(pos, "rollover_flatten", "CLOSE", "x") is False


def test_entry_cutoff(monkeypatch):
    from jarvis.application.orchestrator import _rollover_cutoff_active
    from jarvis.config.settings import SETTINGS
    monkeypatch.setattr(SETTINGS.monitor_layers, "rollover_flatten", "enforce")
    assert _rollover_cutoff_active(WINTER_ROLL - timedelta(minutes=20)) is True
    assert _rollover_cutoff_active(WINTER_ROLL - timedelta(minutes=40)) is False
    monkeypatch.setattr(SETTINGS.monitor_layers, "rollover_flatten", "off")
    assert _rollover_cutoff_active(WINTER_ROLL - timedelta(minutes=20)) is False
