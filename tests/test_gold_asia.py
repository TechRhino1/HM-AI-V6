"""forward_tests/gold_asia.py: long gold 01:00-10:00 broker clock on weekdays, one trade a day, honest shadow."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

from jarvis.forward_tests import gold_asia as ga


def test_window_one_entry_a_day_and_exit_at_the_london_open():
    bt = lambda s: datetime.fromisoformat(s)
    assert ga.action(bt("2026-12-01 00:59"), None, None) is None
    assert ga.action(bt("2026-12-01 01:00"), None, None) == "BUY"
    assert ga.action(bt("2026-12-01 01:30"), None, None) is None                    # too late: skip the day
    assert ga.action(bt("2026-12-01 01:10"), None, "2026-12-01") is None            # already traded today
    assert ga.action(bt("2026-12-05 01:05"), None, None) is None                    # Saturday on the broker clock
    assert ga.action(bt("2026-12-01 09:59"), "2026-12-01", "2026-12-01") is None
    assert ga.action(bt("2026-12-01 10:00"), "2026-12-01", "2026-12-01") == "EXIT"
    assert ga.action(bt("2026-12-02 00:30"), "2026-12-01", "2026-12-01") == "EXIT"  # a missed exit closes next


def test_broker_time_is_new_york_plus_seven():
    assert ga.broker_time(datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)) == datetime(2026, 12, 1, 8, 0)   # EST
    assert ga.broker_time(datetime(2026, 7, 1, 5, 0, tzinfo=timezone.utc)) == datetime(2026, 7, 1, 8, 0)    # EDT


def test_shadow_round_trip_pays_the_spread(tmp_path, monkeypatch):
    from jarvis.forward_tests import research_leads
    monkeypatch.setattr(research_leads, "forward_test_enabled", lambda o: True)
    tick = {"ask": 3600.30, "bid": 3600.00, "age_s": 1}
    t = ga.GoldAsiaForwardTest(SimpleNamespace(mt5_client=SimpleNamespace(get_tick=lambda s: tick)), state_dir=str(tmp_path))
    monkeypatch.setattr(t, "_real_entry", lambda ask, stop_pct: None)
    monkeypatch.setattr(t, "_real_exit", lambda: None)
    monkeypatch.setattr(t, "_symbol_info", lambda: None)
    clock = {"t": datetime(2026, 12, 1, 1, 5)}
    monkeypatch.setattr(ga, "broker_time", lambda now: clock["t"])
    t.step()
    assert t.state["open"]["entry_ask"] == 3600.30
    tick.update(ask=3636.30, bid=3636.00)
    clock["t"], t._last_check = datetime(2026, 12, 1, 10, 0), 0.0
    t.step()
    row = json.loads(open(tmp_path / "gold_asia_shadow.jsonl").read())
    assert t.state["open"] is None and row["nights"] == 0
    assert abs(row["net_pct"] - (3636.00 / 3600.30 - 1) * 100) < 1e-3


def test_stop_is_sized_by_the_gold_min_lot_cap():
    spec = {"trade_contract_size": 100.0, "volume_min": 0.01}
    small = ga.stop_pct_for_equity(449.0, 3600.0, spec)
    assert 0.004 < small < 0.005                       # ~0.43%: 3.5% of $449 on a 1 oz position
    assert ga.stop_pct_for_equity(2000.0, 3600.0, spec) == 0.010
    assert ga.stop_pct_for_equity(300.0, 3600.0, spec) == 0.0   # even 0.3% breaches the cap


def test_shadow_closes_at_the_stop(tmp_path, monkeypatch):
    from jarvis.forward_tests import research_leads
    monkeypatch.setattr(research_leads, "forward_test_enabled", lambda o: True)

    class Client:
        def __init__(self):
            self.tick = {"ask": 3600.30, "bid": 3600.00, "age_s": 1}

        def get_tick(self, symbol):
            return self.tick

        def get_account_snapshot(self):
            return SimpleNamespace(equity=449.0, balance=449.0)

        def get_symbol_trading_spec(self, symbol):
            return {"trade_contract_size": 100.0, "volume_min": 0.01}

    t = ga.GoldAsiaForwardTest(SimpleNamespace(mt5_client=Client()), state_dir=str(tmp_path))
    monkeypatch.setattr(t, "_real_entry", lambda ask, stop_pct: None)
    monkeypatch.setattr(t, "_real_exit", lambda: None)
    monkeypatch.setattr(t, "_symbol_info", lambda: None)
    clock = {"t": datetime(2026, 12, 1, 1, 5)}
    monkeypatch.setattr(ga, "broker_time", lambda now: clock["t"])
    t.step()
    stop = t.state["open"]["stop_px"]
    assert stop and stop < 3600.30
    t.orch.mt5_client.tick.update(bid=stop - 1.0)
    clock["t"], t._last_check = datetime(2026, 12, 1, 2, 0), 0.0
    t.step()
    row = json.loads(open(tmp_path / "gold_asia_shadow.jsonl").read())
    assert t.state["open"] is None and row["stopped"] is True and row["exit_bid"] == stop - 1.0


def test_real_entry_sends_the_min_lot_with_the_account_sized_stop(monkeypatch, tmp_path):
    """The real layer must send exactly what the stop study priced: 0.01 lot, stop = ask*(1-stop_pct)."""
    from jarvis.forward_tests import research_leads
    from jarvis.risk.position_sizing import PositionSizer

    spec = {"name": ga.SYMBOL, "trade_contract_size": 100.0, "volume_min": 0.01, "volume_max": 50.0,
            "volume_step": 0.001, "point": 0.01, "digits": 2, "trade_tick_value": 1.0, "trade_tick_size": 0.01}

    class Client:
        def get_open_positions(self):
            return []

        def get_account_snapshot(self):
            return SimpleNamespace(equity=449.0, balance=449.0)

        def get_symbol_trading_spec(self, symbol):
            return dict(spec)

    orch = SimpleNamespace(
        mt5_client=Client(),
        circuit_breaker=SimpleNamespace(check_status=lambda: {"active": False}),
        drawdown_guard=SimpleNamespace(check_limits=lambda equity, balance: {"passed": True}),
    )
    sent, logged = {}, {}
    fq = {"requested_price": 3600.30, "fill_price": 3600.35, "spread_at_fill": 2.1, "fill_latency_ms": 41.0}
    monkeypatch.setattr(research_leads, "gated_forward_entry",
                        lambda o, sym, side, lots, stop, tp, ref, **kw:
                        sent.update(sym=sym, side=side, lots=lots, stop=stop, tp=tp, ref=ref, **kw)
                        or {"status": "FILLED", "ticket": 7, "price": 3600.35, "fill_quality": fq})
    from jarvis.data import database
    monkeypatch.setattr(database.TRADE_DB, "log_trade", lambda **kw: logged.update(kw))
    t = ga.GoldAsiaForwardTest(orch, state_dir=str(tmp_path))
    ask, stop_pct = 3600.30, ga.stop_pct_for_equity(449.0, 3600.30, spec)
    t._real_entry(ask, stop_pct)
    assert sent["sym"] == ga.SYMBOL and sent["side"] == "BUY" and sent["comment"] == ga.TAG
    # the fill is journaled with its strategy and the measured execution quality
    assert logged["strategy"] == ga.STRATEGY and logged["ticket"] == 7 and logged["spread_at_fill"] == 2.1
    assert logged["fill_price"] == 3600.35 and logged["fill_latency_ms"] == 41.0
    assert sent["lots"] == 0.01 and sent["tp"] == 0.0
    assert sent["stop"] == ask * (1 - stop_pct)
    risk_usd = (ask - sent["stop"]) * sent["lots"] * spec["trade_contract_size"]
    assert 0.0 < risk_usd <= 0.035 * 449.0                       # inside the gold min-lot cap


def test_real_entry_is_skipped_when_no_stop_fits(monkeypatch, tmp_path):
    """stop_pct == 0 (even the tightest stop breaches the cap) must not send an order."""
    from jarvis.forward_tests import research_leads
    calls = []
    monkeypatch.setattr(research_leads, "gated_forward_entry", lambda *a, **k: calls.append(a))
    orch = SimpleNamespace(mt5_client=SimpleNamespace(
        get_open_positions=lambda: [],
        get_account_snapshot=lambda: SimpleNamespace(equity=100.0, balance=100.0),
        get_symbol_trading_spec=lambda s: {"trade_contract_size": 100.0, "volume_min": 0.01}),
        circuit_breaker=SimpleNamespace(check_status=lambda: {"active": False}),
        drawdown_guard=SimpleNamespace(check_limits=lambda e, b: {"passed": True}))
    ga.GoldAsiaForwardTest(orch, state_dir=str(tmp_path))._real_entry(3600.30, 0.0)
    assert calls == []


def test_off_unless_switched_on(monkeypatch):
    from jarvis.config.settings import SETTINGS
    monkeypatch.setattr(SETTINGS.forward_tests, "gold_asia", False, raising=False)
    assert ga.build(object()) == []
    monkeypatch.setattr(SETTINGS.forward_tests, "gold_asia", True, raising=False)
    assert len(ga.build(SimpleNamespace(mode="demo"))) == 1


def _stepper(tmp_path, monkeypatch, real_results=None):
    from jarvis.forward_tests import research_leads
    monkeypatch.setattr(research_leads, "forward_test_enabled", lambda o: True)
    tick = {"ask": 3600.30, "bid": 3600.00, "age_s": 1}
    client = SimpleNamespace(get_tick=lambda s: tick, get_account_snapshot=lambda: SimpleNamespace(equity=449.0, balance=449.0),
                             get_symbol_trading_spec=lambda s: {"trade_contract_size": 100.0, "volume_min": 0.01})
    t = ga.GoldAsiaForwardTest(SimpleNamespace(mt5_client=client), state_dir=str(tmp_path))
    calls = []
    results = list(real_results or [])
    monkeypatch.setattr(t, "_real_entry", lambda ask, stop_pct: calls.append(ask) or (results.pop(0) if results else None))
    monkeypatch.setattr(t, "_real_exit", lambda: None)
    monkeypatch.setattr(t, "_symbol_info", lambda: None)
    clock = {"t": None}
    monkeypatch.setattr(ga, "broker_time", lambda now: clock["t"])

    def at(hhmm):
        clock["t"], t._last_check = datetime.fromisoformat(f"2026-12-01 {hhmm}"), 0.0
        t.step()
    return t, at, calls


def test_a_trade_with_a_stop_is_held_between_entry_and_exit(tmp_path, monkeypatch):
    """2026-12-01 live bug: the first check with no action closed the trade 46 s after entry."""
    t, at, _ = _stepper(tmp_path, monkeypatch)
    at("01:00")
    assert t.state["open"] is not None and t.state["open"]["stop_px"]
    at("01:01")
    at("05:30")
    assert t.state["open"] is not None and not (tmp_path / "gold_asia_shadow.jsonl").exists()
    at("10:00")
    assert t.state["open"] is None and (tmp_path / "gold_asia_shadow.jsonl").exists()


def test_market_closed_real_entry_is_retried_inside_the_window_only(tmp_path, monkeypatch):
    closed = {"status": "FAILED", "reason": "Market closed"}
    t, at, calls = _stepper(tmp_path, monkeypatch, [closed, closed, {"status": "FILLED"}])
    at("01:00")
    assert len(calls) == 1 and t.state["open"]["real_retry"] is True
    at("01:01")
    at("01:02")
    assert len(calls) == 3 and t.state["open"]["real_retry"] is False   # filled on the third try
    at("01:03")
    assert len(calls) == 3                                                # no further orders once filled
    t2, at2, calls2 = _stepper(tmp_path / "b", monkeypatch, [closed])
    at2("01:00")
    at2("01:31")                                                          # window over: shadow only
    assert len(calls2) == 1 and t2.state["open"] is not None
