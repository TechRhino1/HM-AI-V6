"""forward_tests/prefomc.py: shadow-only journal of long US500 for the 24 h before a scheduled FOMC statement."""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from jarvis.forward_tests import prefomc as pf

ST = datetime(2026, 12, 16, 19, 0, tzinfo=timezone.utc)


def test_entry_window_exit_time_and_one_trade_per_meeting():
    at = lambda **kw: ST - timedelta(**kw)
    assert pf.action(at(hours=24, minutes=1), [ST], None, None) is None
    assert pf.action(at(hours=24), [ST], None, None) == ("BUY", ST)
    assert pf.action(at(hours=23, minutes=30), [ST], None, None) is None            # window missed: skip it
    assert pf.action(at(hours=23, minutes=50), [ST], None, ST.isoformat()) is None  # already traded this meeting
    assert pf.action(at(minutes=16), [ST], ST.isoformat(), ST.isoformat()) is None
    assert pf.action(at(minutes=15), [ST], ST.isoformat(), ST.isoformat()) == ("EXIT", ST)


def test_calendar_has_scheduled_meetings_only():
    sts = pf.statements()
    assert sts and sts == sorted(sts)
    assert not any(s.date().isoformat() in pf.UNSCHEDULED for s in sts)
    assert pf.statements("no/such/file.json") == []


def test_shadow_round_trip_books_ask_to_bid_and_sends_no_orders(tmp_path, monkeypatch):
    from jarvis.forward_tests import research_leads
    monkeypatch.setattr(research_leads, "forward_test_enabled", lambda o: True)
    tick = {"ask": 7000.7, "bid": 7000.0, "age_s": 1}
    client = SimpleNamespace(get_tick=lambda s: tick)               # no order method exists to call
    t = pf.PreFomcShadow(SimpleNamespace(mt5_client=client), state_dir=str(tmp_path))
    t.statements = [ST]
    monkeypatch.setattr(t, "_symbol_info", lambda: None)
    clock = {"t": ST - timedelta(hours=23, minutes=55)}
    monkeypatch.setattr(pf, "datetime", SimpleNamespace(now=lambda tz: clock["t"], fromisoformat=datetime.fromisoformat))
    t.step()
    assert t.state["open"]["entry_ask"] == 7000.7
    tick.update(ask=7070.7, bid=7070.0)
    clock["t"], t._last_check = ST - timedelta(minutes=10), 0.0
    t.step()
    row = json.loads((tmp_path / "prefomc_shadow.jsonl").read_text().strip())
    assert t.state["open"] is None and row["gross_pct"] == round((7070.0 / 7000.7 - 1) * 100, 4)
    t._last_check = 0.0
    t.step()                                                         # same meeting: no second trade
    assert t.state["open"] is None
