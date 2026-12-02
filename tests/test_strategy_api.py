"""Phase C: GET /api/strategies and the strategy-mode actions (set mode, kill-switch reset, settings rollback)."""
import io
import json
from types import SimpleNamespace

import pytest

from jarvis.api.server import JarvisRequestHandler
from jarvis.config import settings as cfg
from jarvis.config.settings import SETTINGS
from jarvis.forward_tests import modes as M


class _Harness(JarvisRequestHandler):
    def __init__(self, path, body):
        payload = json.dumps(body).encode("utf-8")
        self.path, self.headers = path, {"Content-Length": str(len(payload))}
        self.rfile, self.client_address, self.sent = io.BytesIO(payload), ("127.0.0.1", 1), []

    def _send_json(self, data, status_code=200, cookies=None):
        self.sent.append((status_code, data))

    def _require_role(self, *roles):
        return True, None

    def _check_auth(self):
        return True

    def _get_auth_user(self):
        return {"username": "tester"}


def _post(path, body):
    h = _Harness(path, body)
    h.do_POST()
    return h.sent[-1]


@pytest.fixture
def fakes(monkeypatch):
    """Never write the live config/settings.json or audit log from a test."""
    calls = {"persist": [], "audit": []}
    monkeypatch.setattr(SETTINGS.forward_tests, "modes", {})
    monkeypatch.setattr(cfg, "_persist", lambda section, updates, author="dashboard":
                        calls["persist"].append((section, dict(updates), author)) or True)
    from jarvis.learning import model_registry
    monkeypatch.setattr(model_registry, "audit", lambda event, **kw: calls["audit"].append((event, kw)))
    return calls


def test_get_strategies_lists_modules_legacy_styles_and_versions():
    sent = {}
    fake = SimpleNamespace(orchestrator=None, _send_json=lambda data, status_code=200: sent.update(data=data))
    JarvisRequestHandler._send_monitoring(fake, "/api/strategies", {})
    out = sent["data"]
    assert {r["module"] for r in out["modules"]} == set(M.MODULES)
    assert {r["module"] for r in out["legacy"]} == {f"legacy:{s}" for s in cfg.LEGACY_STYLES}
    assert out["valid_modes"] == list(M.VALID_MODES) and "settings_versions" in out


def test_set_mode_persists_applies_and_audits_with_the_user(fakes):
    code, res = _post("/api/action/set_strategy_mode", {"name": "gold_asia", "mode": "shadow"})
    assert code == 200 and res["mode"] == "shadow" and M.module_mode("gold_asia") == "shadow"
    assert fakes["persist"][-1] == ("forward_tests", {"modes": {"gold_asia": "shadow"}}, "tester")
    assert fakes["audit"][-1][0] == "strategy_mode_changed" and fakes["audit"][-1][1]["user"] == "tester"


def test_real_on_an_unproven_module_or_legacy_style_needs_confirmation(fakes):
    code, res = _post("/api/action/set_strategy_mode", {"name": "index_dipbuy", "mode": "real"})
    assert code == 409 and res["status"] == "CONFIRM_REQUIRED" and not fakes["persist"]
    code, res = _post("/api/action/set_strategy_mode", {"name": "legacy:SWING", "mode": "real"})
    assert code == 409 and not fakes["persist"]
    code, _ = _post("/api/action/set_strategy_mode", {"name": "index_dipbuy", "mode": "real", "confirm_unproven": True})
    assert code == 200 and M.module_mode("index_dipbuy") == "real"
    code, _ = _post("/api/action/set_strategy_mode", {"name": "gold_asia", "mode": "real"})   # PASSED: no confirm
    assert code == 200


def test_bad_names_and_modes_are_refused(fakes):
    assert _post("/api/action/set_strategy_mode", {"name": "nope", "mode": "real"})[0] == 400
    assert _post("/api/action/set_strategy_mode", {"name": "gold_asia", "mode": "maybe"})[0] == 400
    assert _post("/api/action/set_strategy_mode", {"name": "legacy:SWING", "mode": "auto"})[0] == 400
    assert not fakes["persist"]


def test_legacy_dispatch_switches_one_style_without_enabling_the_rest(fakes, monkeypatch):
    t = SETTINGS.trading
    monkeypatch.setattr(t, "engine_dispatch", False)
    monkeypatch.setattr(t, "engine_dispatch_styles", [])
    assert cfg.persist_legacy_dispatch("SWING", True)
    assert t.engine_dispatch is True and t.engine_dispatch_styles == ["SWING"]
    assert cfg.persist_legacy_dispatch("SWING", False)
    assert t.engine_dispatch is False and t.engine_dispatch_styles == []
    # master on with an empty list means "all": switching one off leaves the other four on
    monkeypatch.setattr(t, "engine_dispatch", True)
    assert cfg.persist_legacy_dispatch("SCALP", False)
    assert t.engine_dispatch is True and sorted(t.engine_dispatch_styles) == sorted(set(cfg.LEGACY_STYLES) - {"SCALP"})


def test_kill_switch_reset_removes_only_that_entry(fakes, monkeypatch, tmp_path):
    monkeypatch.setattr(M, "STATE_DIR", str(tmp_path))
    (tmp_path / M.KILL_FILE).write_text(json.dumps({"gold_asia": {"reason": "x"}, "index_ibs": {"reason": "y"}}))
    code, res = _post("/api/action/reset_kill_switch", {"name": "gold_asia"})
    assert code == 200 and json.loads((tmp_path / M.KILL_FILE).read_text()) == {"index_ibs": {"reason": "y"}}
    assert _post("/api/action/reset_kill_switch", {"name": "gold_asia"})[0] == 404
    assert fakes["audit"][-1][0] == "kill_switch_reset"


def test_rollback_of_an_unknown_version_is_a_404(fakes, monkeypatch):
    def boom(version, author="dashboard"):
        raise KeyError(version)
    monkeypatch.setattr(cfg, "restore_settings_version", boom)
    assert _post("/api/action/rollback_settings", {"version": "v999"})[0] == 404
