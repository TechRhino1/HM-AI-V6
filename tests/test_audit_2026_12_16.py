"""Audit 2026-12-16: exits that survive a failed broker call, and read-only dashboard views."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from jarvis.forward_tests import gold_asia as ga, index_dipbuy as dip, index_ibs as ibs


class _Client:
    """A broker whose position read or close can fail, as MT5 did on 2026-12-15 22:13 UTC (IPC recv failed)."""

    def __init__(self, tag, symbol):
        self.open = [SimpleNamespace(ticket=7, comment=tag, symbol=symbol)]
        self.read_ok = self.close_ok = True
        self.last_positions_ok = True
        self.tick = {"ask": 3600.3, "bid": 3600.0, "age_s": 1}

    def get_open_positions(self):
        self.last_positions_ok = self.read_ok
        return list(self.open) if self.read_ok else []

    def close_position(self, ticket):
        if not self.close_ok:
            return {"status": "FAILED", "reason": "Timeout cancelled before close"}
        self.open = []
        return {"status": "CLOSED"}

    def get_tick(self, symbol):
        return self.tick


@pytest.mark.parametrize("fault", ["read_ok", "close_ok"])
def test_gold_session_exit_retries_until_the_broker_confirms(fault, monkeypatch, tmp_path):
    from jarvis.forward_tests import research_leads
    monkeypatch.setattr(research_leads, "forward_test_enabled", lambda o: True)
    c = _Client(ga.TAG, ga.SYMBOL)
    t = ga.GoldAsiaForwardTest(SimpleNamespace(mt5_client=c), state_dir=str(tmp_path))
    monkeypatch.setattr(t, "_symbol_info", lambda: None)
    t.state = {"open": {"entry_ask": 3590.0, "entry_utc": "2026-12-01T06:00:00+00:00", "day": "2026-12-01"},
               "last_day": "2026-12-01"}
    clock = {"t": datetime(2026, 12, 1, 10, 0)}
    monkeypatch.setattr(ga, "broker_time", lambda now: clock["t"])
    setattr(c, fault, False)
    t.step()
    assert c.open and t.state["open"] is None                     # the shadow booked its exit, the real one failed
    t = ga.GoldAsiaForwardTest(t.orch, state_dir=str(tmp_path))   # an engine restart must not forget it
    setattr(c, fault, True)
    t.step()
    assert c.open == []
    t._last_check = 0.0
    t.step()
    assert len(open(tmp_path / "gold_asia_shadow.jsonl").read().splitlines()) == 1   # booked once


@pytest.mark.parametrize("mod,cls", [(ibs, "IndexIBSForwardTest"), (dip, "IndexDipBuyForwardTest")])
@pytest.mark.parametrize("fault", ["read_ok", "close_ok"])
def test_index_exit_stays_pending_until_the_broker_confirms(mod, cls, fault, tmp_path):
    sym = mod.SYMBOLS[0]
    c = _Client(mod.TAG, sym)
    t = getattr(mod, cls)(SimpleNamespace(mt5_client=c), state_dir=str(tmp_path))
    t.state["pending"][sym] = {"action": "EXIT", "bar": "b", "at": datetime.now(timezone.utc).isoformat()}
    setattr(c, fault, False)
    t._act(sym)
    assert c.open and t.state["pending"][sym]["action"] == "EXIT"
    setattr(c, fault, True)
    t._act(sym)
    assert c.open == [] and sym not in t.state["pending"]


def test_a_dashboard_poll_never_latches_the_kill_switch(tmp_path, monkeypatch):
    from jarvis.forward_tests import modes as M
    limit = -(-M.REPLAY["gold_asia"]["streak"] * 3 // 2)
    (tmp_path / "gold_asia_shadow.jsonl").write_text("".join(
        json.dumps({"entry_utc": f"2026-12-{d + 1:02d}T06:00:00+00:00", "net_pct": -0.01}) + "\n" for d in range(limit)))
    rows = {r["module"]: r for r in M.status(str(tmp_path))}
    assert rows["gold_asia"]["allocator_v2"]["state"] == "shadow"       # the streak is reported ...
    assert not (tmp_path / M.KILL_FILE).exists()                        # ... but only an order check latches it
    assert M.tripped("gold_asia", str(tmp_path)) and (tmp_path / M.KILL_FILE).exists()


def test_overview_summary_falls_back_when_the_ai_is_slow(monkeypatch):
    import threading
    import time
    from jarvis.ai import client
    from jarvis.markets import overview
    release, asked = threading.Event(), []

    class Slow:
        name = "slow"

        def user(self, text):
            return text

        def chat(self, *a, **k):
            release.wait(10)

    monkeypatch.setattr(client, "CHAT_WAIT_S", 0.2, raising=False)
    monkeypatch.setattr(client, "get_provider", lambda purpose="interactive": asked.append(purpose) or Slow())
    monkeypatch.setattr(overview, "changes", lambda since, eq=None: {"facts": {
        "alerts": {"fired_count": 0}, "engine": {"error": "x"}, "trades": {"error": "x"}}, "prov": {}})
    t0 = time.monotonic()
    try:
        out = overview.summary(0.0)
    finally:
        release.set()
    assert time.monotonic() - t0 < 5 and out["source"] == "template" and "Timeout" in out["note"]
    assert asked == ["background"]                                      # widgets never spend the Copilot's quota


def test_auto_selection_does_not_deadlock_on_a_stale_cache():
    """Signals polls every 60 s and the cache is fresh for 45 s, so the second poll always takes this path."""
    import threading
    import time
    from jarvis.api.intelligence_api import AutoSelectionService
    svc = AutoSelectionService(lambda: None)
    svc._compute = lambda **kw: {"status": "OK"}
    svc._cached, svc._cached_at = {"status": "OK"}, time.time() - 100
    got = []
    threading.Thread(target=lambda: got.append((svc.get(), svc.reliability_model())), daemon=True).start()
    deadline = time.time() + 5
    while not got and time.time() < deadline:
        time.sleep(0.01)
    assert got and got[0][0]["stale"] is True


def _orch(client):
    from unittest.mock import MagicMock
    from jarvis.application.orchestrator import JarvisOrchestrator
    o = JarvisOrchestrator.__new__(JarvisOrchestrator)
    o.circuit_breaker, o.risk_engine, o.mt5_client = MagicMock(), MagicMock(), client
    return o


def test_emergency_stop_still_closes_when_pending_orders_cannot_be_read(monkeypatch):
    from unittest.mock import MagicMock
    c = MagicMock()
    c.cancel_all_pending_orders.side_effect = RuntimeError("MT5 orders_get failed")
    c.close_all_positions.return_value = [{"status": "CLOSED", "ticket": 1}]
    o = _orch(c)
    monkeypatch.setattr(o, "_label_close", lambda *a: None)
    res = o.emergency_stop("TEST", close_positions=True)
    o.circuit_breaker.trip.assert_called_once()
    assert res["positions_closed"] == 1 and res["circuit_breaker"] == "TRIPPED"
    assert res["status"] == "FAILED" and "pending orders" in res["error"]


@pytest.mark.parametrize("results,read_ok,status,closed", [
    ([{"status": "CLOSED", "ticket": 1}, {"status": "FAILED", "reason": "no tick"}], True, "FAILED", 1),
    ([], False, "FAILED", 0),
    ([], True, "SUCCESS", 0),
    ([{"status": "CLOSED", "ticket": 1}], True, "SUCCESS", 1),
])
def test_close_all_reports_what_the_broker_did(results, read_ok, status, closed):
    from unittest.mock import MagicMock
    from jarvis.api.server import JarvisRequestHandler
    h = JarvisRequestHandler.__new__(JarvisRequestHandler)
    h.mt5_client = MagicMock(last_positions_ok=read_ok)
    h.mt5_client.close_all_positions.return_value = results
    sent = []
    h._resync_broker_state, h._send_json = (lambda: None), (lambda p, **k: sent.append(p))
    h._post_action_close_all_positions()
    assert (sent[0]["status"], sent[0]["closed_count"]) == (status, closed)


def test_management_mode_is_refused_for_a_trade_the_engine_owns():
    from unittest.mock import MagicMock
    from jarvis.api.server import JarvisRequestHandler
    h = JarvisRequestHandler.__new__(JarvisRequestHandler)
    h.state_manager = MagicMock(positions=[SimpleNamespace(ticket=7), SimpleNamespace(ticket=8)])
    h.orchestrator = MagicMock()
    h.orchestrator.position_monitor._is_manual_trade = lambda p: p.ticket == 8
    h.orchestrator.position_monitor.set_manual_mode = lambda ticket, mode: mode
    sent = []
    h._send_json = lambda p, **k: sent.append(p)
    for t in (7, 8):
        h._post_action_set_manual_mode({"ticket": t, "mode": "OFF"})
    assert [s["status"] for s in sent] == ["FAILED", "SUCCESS"]


def test_refused_setups_lists_only_refusals_with_their_real_reason(monkeypatch):
    import jarvis.api.intelligence_api as api
    from jarvis.application.state_manager import GLOBAL_STATE
    row = {"bias": "BUY", "trade_style": "SWING", "win_prob": 61.0, "entry_price": 1.0, "current_price": 1.1}
    radar = [{**row, "symbol": "A", "decision": "EXECUTE", "gate_passed": True},
             {**row, "symbol": "B", "decision": "WAIT", "gate_passed": False, "waiting_reasons": ["Spread too wide"]},
             {**row, "symbol": "C", "decision": "NO_TRADE", "gate_passed": False, "failing_reasons": ["REGIME off"]},
             {**row, "symbol": "D", "decision": "WAIT", "gate_passed": True},
             {**row, "symbol": "E", "bias": "HOLD", "decision": "WAIT", "gate_passed": False}]
    monkeypatch.setattr(GLOBAL_STATE, "get_state_snapshot", lambda: {"radar_opportunities": radar})
    sent = []
    monkeypatch.setattr(api, "_json", lambda h, p, c=200: sent.append(p))
    api.INTELLIGENCE.handle_get("/api/intelligence/missed-trades", {}, object())
    assert [(m["symbol"], m["reason"], m["win_prob"]) for m in sent[0]["missed_trades"]] == [
        ("B", "Spread too wide", 61.0), ("C", "REGIME off", 61.0),
        ("D", "Passed the quality gate; the engine is waiting", 61.0)]


def _get(method, *args, **attrs):
    from jarvis.api.server import JarvisRequestHandler
    h = JarvisRequestHandler.__new__(JarvisRequestHandler)
    for k, v in attrs.items():
        setattr(h, k, v)
    sent = []
    h._send_json = lambda p, **k: sent.append(p)
    getattr(h, method)(*args)
    return sent[0]


def test_gate_window_is_not_cut_at_1000_rows(tmp_path):
    from jarvis.observability.system_monitor import read_decisions
    row = json.dumps({"kind": "dispatch", "ts": "2026-12-16T00:00:00+00:00", "symbol": "X"})
    (tmp_path / "decisions_20261216.jsonl").write_text("\n".join([row] * 1500), encoding="utf-8")
    assert len(read_decisions(str(tmp_path), limit=10_000)) == 1500


def test_an_override_is_not_shown_as_a_passed_gate(monkeypatch):
    from jarvis.backtesting import exit_geometry as eg
    monkeypatch.setattr(eg, "deployment_refusal", lambda s, st=None: None)
    monkeypatch.setattr(eg, "_evidence_refusal", lambda s, st=None: "NO_EVIDENCE: failed" if s == "BTCUSD" else None)
    rows = {r["symbol"]: r["override"] for r in _get("_get_calibration_deployment")["symbols"]}
    assert rows.pop("BTCUSD") == "NO_EVIDENCE: failed" and not any(rows.values())


def test_fno_turnover_is_converted_from_rupees(monkeypatch):
    from jarvis.markets import inst
    raw = {"volume": {"data": [{"totalTurnover": 62067458606.4}]}, "value": {"data": []}}  # NSE, 16 Dec 2026, NIFTY future
    monkeypatch.setattr(inst.CLIENT, "get_json", lambda *a, **k: (raw, "https://www.nseindia.com"))
    assert inst.most_active()["by_volume"][0]["turnover_lakh"] == pytest.approx(620674.586)


def test_performance_groups_broker_names_under_one_symbol(tmp_path):
    from jarvis.analytics.performance import performance_report
    from jarvis.data.database import SQLiteTradeDB
    db = SQLiteTradeDB(str(tmp_path / "t.db"))
    con = db._get_conn()
    for i, s in enumerate(("USDJPY", "USDJPY#")):
        con.execute("INSERT INTO executed_trades (ticket, symbol, action, volume, entry_price, realized_pnl, origin, timestamp, closed_at) "
                    "VALUES (?,?,'BUY',0.01,150,1.0,'broker','2026-12-01T00:00:00+00:00','2026-12-01T01:00:00+00:00')", (i + 1, s))
    con.commit()
    assert list(performance_report(db)["groups"]) == ["USDJPY"]


def test_auto_style_is_quiet_while_engine_orders_are_off():
    from jarvis.observability.system_monitor import check_auto_style
    assert check_auto_style({"XAGUSD": 1206}, 120)["status"] == "WARN"
    assert check_auto_style({"XAGUSD": 1206}, 120, False)["status"] == "OK"


def test_history_shows_the_opening_price_of_a_broker_only_trade(monkeypatch):
    import time
    from unittest.mock import MagicMock
    from jarvis.data import database
    pytest.importorskip("MetaTrader5")

    def deal(pid, entry, price):
        return SimpleNamespace(ticket=pid * 10 + entry, position_id=pid, entry=entry, type=entry, price=price, volume=0.01,
                               profit=1.0, commission=0.0, swap=0.0, symbol="XAUUSD", comment="", time=1796774400)
    db = MagicMock()
    db.fetch_recent_trades.return_value = []
    db._get_conn.return_value.execute.return_value = []
    monkeypatch.setattr(database, "TRADE_DB", db)
    deals = [deal(1, 0, 3600.0), deal(1, 1, 3610.0), deal(2, 1, 3620.0)]  # trade 2 was opened before the window
    client = SimpleNamespace(is_connected=True, _history_deals_cache=(time.time(), deals, 30), _history_utc_offset=0)
    rows = {r["position_id"]: (r["entry_price"], r["exit_price"]) for r in _get("_get_history", {"days": ["30"]}, mt5_client=client)}
    assert rows == {1: (3600.0, 3610.0), 2: (None, 3620.0)}
