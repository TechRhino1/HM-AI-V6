"""gates.practice_mode: demo-only break-even floor in place of the 0.45 / 0.50 confidence floors."""
from types import SimpleNamespace

import pytest

from jarvis.application.orchestrator import _CONFIDENCE_FLOOR, _promotion_hole
from jarvis.config import settings


@pytest.fixture
def practice(monkeypatch):
    monkeypatch.setattr(settings.SETTINGS.gates, "practice_mode", True)
    monkeypatch.setattr(settings.SETTINGS.gates, "prob_policy_margin", 0.03)


def test_off_by_default_keeps_the_floor(monkeypatch):
    monkeypatch.setattr(settings.SETTINGS.gates, "practice_mode", False)
    assert settings.GateSettings().practice_mode is False
    assert settings.practice_floor("demo", 2.85, 0.45) == 0.45


def test_demo_floor_is_break_even_plus_margin(practice):
    assert settings.practice_floor("demo", 3.0, 0.45) == pytest.approx(0.28)
    assert settings.practice_floor("demo", 1.0, 0.45) == 0.45  # never above the normal floor
    assert settings.practice_floor("demo", None, 0.45) == 0.45


@pytest.mark.parametrize("mode", ["live", "paper", "", None])
def test_only_a_demo_engine_is_relaxed(practice, mode):
    assert settings.practice_floor(mode, 3.0, 0.45) == 0.45


def test_promotion_hole_uses_the_floor(practice):
    d = SimpleNamespace(waiting_reasons=[], model_confidence=0.30)
    assert _promotion_hole(d, "WAIT").startswith("CONFIDENCE_GATE")
    assert _promotion_hole(d, "WAIT", settings.practice_floor("demo", 3.0, _CONFIDENCE_FLOOR)) == ""
    assert _promotion_hole(d, "WAIT", settings.practice_floor("demo", 2.0, _CONFIDENCE_FLOOR)).startswith("CONFIDENCE_GATE")
    hard = SimpleNamespace(waiting_reasons=["Cost exceeds current friction budget"], model_confidence=0.9)
    assert "friction" in _promotion_hole(hard, "WAIT", 0.0)  # hard refusals are not relaxed
