"""jarvis/intelligence/allocator.py: the pre-registered Phase D rules (prereg addendum 2) and the auto gate."""
import json

import pytest

from jarvis.config.settings import SETTINGS
from jarvis.forward_tests import modes as M
from jarvis.intelligence import allocator as A

PRIOR = dict(prior_mean=0.5 * 0.02, prior_sd=0.02, sigma=0.43)   # gold-like replay numbers


def test_mild_losses_do_not_move_the_tight_prior():
    assert A.step("real", [-0.15] * 20, True, False, **PRIOR)[0] == "real"


def test_prior_alone_gives_phi_half():
    assert A.posterior([], **PRIOR)["p_positive"] == pytest.approx(0.6915, abs=1e-3)


def test_demotion_needs_twenty_trades_and_low_probability():
    # the prior (sd = |replay mean|) is tight against gold-like noise: only a clearly bad run moves it
    bad = [-1.0] * 19
    assert A.step("real", bad, True, False, **PRIOR)[0] == "real"           # 19 trades: too few
    state, why = A.step("real", bad + [-1.0], True, False, **PRIOR)
    assert state == "shadow" and why.startswith("demoted")


def test_promotion_needs_forty_trades_a_passed_gate_and_strong_evidence():
    good = [0.2] * 39
    assert A.step("shadow", good, True, False, **PRIOR)[0] == "shadow"      # 39 trades
    assert A.step("shadow", good + [0.2], True, False, **PRIOR)[0] == "real"
    assert A.step("shadow", good + [0.2], False, True, **PRIOR)[0] == "shadow"  # failed research: never real
    assert A.step("shadow", [0.0] * 40, True, True, **PRIOR)[0] == "real"   # an SPRT edge also promotes


def test_decide_persists_and_audits_a_transition(tmp_path, monkeypatch):
    from jarvis.learning import model_registry
    events = []
    monkeypatch.setattr(model_registry, "audit", lambda e, **kw: events.append((e, kw)))
    replay = {"mean_pct": 0.02, "sd_pct": 0.43}
    A.start("gold_asia", was_real=True, state_dir=str(tmp_path))
    out = A.decide("gold_asia", [-1.0] * 20, True, False, replay, str(tmp_path))
    assert out["state"] == "shadow" and events[-1][0] == "allocator_transition"
    assert json.loads((tmp_path / A.STATE_FILE).read_text())["gold_asia"]["state"] == "shadow"
    assert "not validated" in out["explanation"] or A.VALIDATED


def test_auto_never_trades_real_until_the_allocator_is_validated(tmp_path, monkeypatch):
    monkeypatch.setattr(SETTINGS.forward_tests, "modes", {"gold_asia": "auto"})
    A.start("gold_asia", was_real=True, state_dir=str(tmp_path))
    monkeypatch.setattr(A, "VALIDATED", False)
    ok, why = M.real_allowed("gold_asia", str(tmp_path))
    assert ok is False and "validation" in why
    monkeypatch.setattr(A, "VALIDATED", True)                 # what a passing walk-forward would allow
    assert M.real_allowed("gold_asia", str(tmp_path)) == (True, "")
    A.start("gold_asia", was_real=False, state_dir=str(tmp_path))
    assert M.real_allowed("gold_asia", str(tmp_path))[0] is False
