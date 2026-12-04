"""System tabs redesign 2026-12-04: Auto on a demo engine, the governor's throttle cut, and the
read models the new screens chart (health history, resource numbers, shadow curve, activity feed)."""
import json
from types import SimpleNamespace

import pytest

from jarvis.api.server import JarvisRequestHandler
from jarvis.application.orchestrator import JarvisOrchestrator
from jarvis.config.settings import SETTINGS
from jarvis.forward_tests import modes as M
from jarvis.intelligence import allocator as A, llm_controller as L
from jarvis.observability import system_monitor as sm


@pytest.fixture
def auto_gold(tmp_path, monkeypatch):
    monkeypatch.setattr(SETTINGS.forward_tests, "modes", {"gold_asia": "auto"})
    monkeypatch.setattr(A, "VALIDATED", False)
    A.start("gold_asia", was_real=True, state_dir=str(tmp_path))
    return str(tmp_path)


def test_auto_sends_real_orders_on_a_demo_engine_only(auto_gold, monkeypatch):
    monkeypatch.setattr(M, "_ENGINE", SimpleNamespace(mode="demo"))
    assert M.real_allowed("gold_asia", auto_gold) == (True, "")
    assert M.allocator_view("gold_asia", auto_gold)["live"] is True
    for mode in ("live", "paper", ""):
        monkeypatch.setattr(M, "_ENGINE", SimpleNamespace(mode=mode))
        ok, why = M.real_allowed("gold_asia", auto_gold)
        assert ok is False and "validation" in why


def test_auto_on_demo_still_obeys_the_allocator_and_the_kill_switch(auto_gold, monkeypatch):
    monkeypatch.setattr(M, "_ENGINE", SimpleNamespace(mode="demo"))
    A.start("gold_asia", was_real=False, state_dir=auto_gold)          # the allocator holds it in shadow
    assert M.real_allowed("gold_asia", auto_gold)[0] is False
    A.start("gold_asia", was_real=True, state_dir=auto_gold)
    (__import__("pathlib").Path(auto_gold) / M.KILL_FILE).write_text(
        json.dumps({"gold_asia": {"reason": "losing streak 15 >= 15"}}), encoding="utf-8")
    ok, why = M.real_allowed("gold_asia", auto_gold)
    assert ok is False and why.startswith("kill switch")


def _orch(risk_mult=0.85):
    o = object.__new__(JarvisOrchestrator)
    o.llm_controller = SimpleNamespace(get_latest_directives=lambda: SimpleNamespace(
        risk_multiplier=risk_mult,
        symbol_directives={"XAUUSD": SimpleNamespace(status="THROTTLED"), "EURUSD": SimpleNamespace(status="ENABLED")}))
    return o


def test_the_throttle_cut_is_off_by_default_and_reduce_only(monkeypatch):
    monkeypatch.setattr(SETTINGS.trading, "governor_throttle_mult", 1.0)
    assert _orch()._governor_risk_mult("XAUUSD") == pytest.approx(0.85)        # off: the flag is display only
    monkeypatch.setattr(SETTINGS.trading, "governor_throttle_mult", 0.5)
    assert _orch()._governor_risk_mult("XAUUSD") == pytest.approx(0.425)       # throttled symbol is cut
    assert _orch()._governor_risk_mult("EURUSD") == pytest.approx(0.85)        # others are not
    monkeypatch.setattr(SETTINGS.trading, "governor_throttle_mult", 3.0)       # a bad value can never raise risk
    assert _orch(risk_mult=1.4)._governor_risk_mult("XAUUSD") == pytest.approx(1.0)
    o = _orch()
    o.llm_controller = SimpleNamespace(get_latest_directives=lambda: 1 / 0)    # governor down: no cut, no crash
    assert o._governor_risk_mult("XAUUSD") == 1.0


def test_monitor_route_serves_the_status_history_and_resource_numbers():
    hist = [{"t": 1, "status": "OK", "checks": {"loop_heartbeat": "OK"}}]
    sent = {}
    fake = SimpleNamespace(orchestrator=SimpleNamespace(monitor_state={"status": "OK", "checks": {}},
                                                        monitor_history=hist, llm_controller=None),
                           _send_json=lambda data, status_code=200: sent.update(data=data))
    JarvisRequestHandler._send_monitoring(fake, "/api/monitor", {})
    assert sent["data"]["history"] == hist
    res = sm.check_resources(21.0, 90.0, 207.0, 0.7, SETTINGS.monitor)
    assert (res["cpu_pct"], res["mem_pct"], res["disk_free_gb"]) == (21.0, 90.0, 207.0)


def test_module_status_carries_the_shadow_curve(tmp_path):
    (tmp_path / "gold_asia_shadow.jsonl").write_text(
        "\n".join(json.dumps({"entry_utc": f"2026-12-0{i}", "net_pct": v}) for i, v in enumerate([0.5, -0.2, 0.1], 1)),
        encoding="utf-8")
    row = next(r for r in M.status(str(tmp_path)) if r["module"] == "gold_asia")
    assert row["shadow"]["curve"] == pytest.approx([0.5, 0.3, 0.4])


def test_agent_feed_reads_automatic_and_operator_changes_newest_first(tmp_path, monkeypatch):
    rows = [
        {"ts": "t1", "event": "governor_directive", "source": "LLM", "risk_multiplier": 0.85},
        {"ts": "t2", "event": "activate", "model": "bandit", "version": "v9"},                  # not settings: skipped
        {"ts": "t3", "event": "allocator_transition", "module": "gold_asia", "old": "real", "new": "shadow"},
        {"ts": "t4", "event": "activate", "model": "settings", "version": "v30", "reason": "persist trading.auto_tune"},
        {"ts": "t5", "event": "governor_directive", "source": "OFFLINE_HEURISTIC", "risk_multiplier": 1.0},
    ]
    (tmp_path / "audit.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    from jarvis.learning import model_registry
    monkeypatch.setattr(model_registry, "_root", lambda: str(tmp_path))
    out = L.agent_feed()
    assert [r["ts"] for r in out["feed"]] == ["t5", "t4", "t3", "t1"]
    assert [r["risk_multiplier"] for r in out["risk_history"]] == [0.85, 1.0]              # oldest first
    assert L.recent_governor_activity(1)[0]["ts"] == "t5"
