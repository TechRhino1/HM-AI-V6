"""GET /api/features and POST /api/action/set_feature: the dashboard's on/off switches."""
import json

import pytest

from jarvis.config import features as F, settings as cfg
from jarvis.config.settings import GATE_MODES, SETTINGS
from tests.test_strategy_api import _post, fakes  # noqa: F401 - fixture

ROUTE = "trading.calibrated_policy_trader"


@pytest.fixture(autouse=True)
def _restore(monkeypatch):
    for key in F.FEATURES:
        obj, _, attr = F._target(key)
        monkeypatch.setattr(obj, attr, getattr(obj, attr))


def test_every_switch_names_a_real_setting_the_loader_accepts():
    for key, f in F.FEATURES.items():
        obj, _, attr = F._target(key)
        assert type(getattr(obj, attr)) is type(f.on) is type(f.off), key
        assert isinstance(f.on, bool) or {f.on, f.off} <= set(GATE_MODES), key


def test_turning_on_an_unproven_feature_needs_a_yes_then_applies_live(fakes):  # noqa: F811
    SETTINGS.trading.calibrated_policy_trader = False
    code, _ = _post("/api/action/set_feature", {"key": ROUTE, "on": True})
    assert code == 409 and not fakes["persist"] and not F.is_on(ROUTE)
    code, _ = _post("/api/action/set_feature", {"key": ROUTE, "on": True, "confirm": True})
    assert code == 200 and F.is_on(ROUTE)
    assert fakes["persist"][-1] == ("trading", {"calibrated_policy_trader": True}, "tester")
    assert fakes["audit"][-1][0] == "feature_changed"


def test_safety_checks_turn_on_freely_and_off_only_with_a_yes(fakes):  # noqa: F811
    SETTINGS.verifier.mode = "shadow"
    assert _post("/api/action/set_feature", {"key": "verifier.mode", "on": True})[0] == 200
    assert SETTINGS.verifier.mode == "enforce"
    assert _post("/api/action/set_feature", {"key": "verifier.mode", "on": False})[0] == 409
    assert SETTINGS.verifier.mode == "enforce"


@pytest.mark.parametrize("body", [{"key": "risk.max_daily_loss_pct", "on": True}, {"key": ROUTE, "on": "yes"},
                                  {"key": ["x"], "on": True}, {}])
def test_anything_off_the_list_is_refused(fakes, body):  # noqa: F811
    assert _post("/api/action/set_feature", body)[0] == 400 and not fakes["persist"]


def test_a_failed_save_changes_nothing(fakes, monkeypatch):  # noqa: F811
    SETTINGS.verifier.mode = "shadow"
    monkeypatch.setattr(cfg, "_persist", lambda *a, **k: False)
    assert _post("/api/action/set_feature", {"key": "verifier.mode", "on": True})[0] == 500
    assert SETTINGS.verifier.mode == "shadow"


def test_a_start_only_switch_reports_that_it_needs_a_restart(fakes):  # noqa: F811
    key = "forward_tests.legacy_leads"
    row = lambda: next(r for r in F.status() if r["key"] == key)  # noqa: E731
    F.set_feature(key, F._AT_START[key])
    assert row()["restart_needed"] is False
    F.set_feature(key, not F._AT_START[key])
    assert row()["restart_needed"] is True


def test_a_settings_rollback_switches_the_running_engine_too(monkeypatch, tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"trading": {"calibrated_policy_trader": False}, "verifier": {"mode": "bogus"}}))
    from jarvis.learning import model_registry
    monkeypatch.setattr(model_registry, "deploy_version", lambda *a, **k: None)
    monkeypatch.setattr(cfg, "_LIVE_SETTINGS_PATH", str(p))
    for obj, attr in ((SETTINGS.forward_tests, "modes"), (SETTINGS.trading, "engine_dispatch"), (SETTINGS.trading, "engine_dispatch_styles")):
        monkeypatch.setattr(obj, attr, getattr(obj, attr))
    SETTINGS.trading.calibrated_policy_trader, SETTINGS.verifier.mode = True, "enforce"
    cfg.restore_settings_version("v1")
    assert SETTINGS.trading.calibrated_policy_trader is False and SETTINGS.verifier.mode == "enforce"
