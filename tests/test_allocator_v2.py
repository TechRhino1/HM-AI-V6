"""Allocator v2: rules frozen by reports/ALLOCATOR_V2_PREREG_2026-12-16.md.

These tests pin the implementation to the pre-registration, not to a desired result:
no test here asserts that the allocator makes money.
"""
import json
import math
import os
from datetime import datetime, timezone

import pytest

from jarvis.forward_tests import modes as M
from jarvis.intelligence import allocator_v2 as V


def test_cutover_is_the_frozen_preregistered_instant():
    assert V.CUTOVER_UTC == "2026-12-16T06:12:16Z"
    assert str(V.cutover()) == "2026-12-16 06:12:16+00:00"


def test_a_drifted_cutover_file_refuses_to_run(tmp_path):
    with open(os.path.join(str(tmp_path), "allocator_v2_cutover.json"), "w", encoding="utf-8") as f:
        json.dump({"cutover_utc": "2020-01-01T00:00:00Z"}, f)
    with pytest.raises(ValueError, match="cutover drift"):
        V.cutover(str(tmp_path))


def test_prior_uses_the_full_replay_mean_with_a_fixed_thirty_trade_weight():
    pr = V.prior("gold_asia")
    assert pr["mean"] == pytest.approx(0.5 * M.REPLAY["gold_asia"]["mean_pct"])
    assert pr["sd"] == pytest.approx(M.REPLAY["gold_asia"]["sd_pct"] / math.sqrt(30))
    assert pr["sigma"] == M.REPLAY["gold_asia"]["sd_pct"]
    assert pr["research_gate"] == "PASSED"


def test_posterior_matches_v1_mathematics():
    pr = V.prior("usdjpy_carry")
    p = V.posterior([], pr)["p_positive"]
    assert p == pytest.approx(0.5 * (1 + math.erf(pr["mean"] / pr["sd"] / math.sqrt(2))), abs=1e-6)


def test_start_state_trusts_the_research_verdict_not_an_early_window():
    assert V.start_state("gold_asia") == "real"     # v1 held it in shadow for a decade
    assert V.start_state("index_ibs") == "real"
    assert V.start_state("index_dipbuy") == "shadow"  # GATE FAILED: never auto-real


def test_demotion_needs_twenty_fresh_trades_and_low_probability():
    pr = V.prior("gold_asia")
    assert V.step("real", [-1.0] * 19, True, False, pr)[0] == "real"
    assert V.step("real", [-1.0] * 20, True, False, pr)[0] == "shadow"


def test_promotion_needs_forty_trades_a_passed_gate_and_strong_evidence():
    pr = V.prior("gold_asia")
    good = [1.0] * 40
    assert V.step("shadow", good[:39], True, False, pr)[0] == "shadow"
    assert V.step("shadow", good, True, False, pr)[0] == "real"
    assert V.step("shadow", good, False, True, pr)[0] == "shadow"   # failed research: never real
    assert V.step("shadow", [0.0] * 40, True, True, pr)[0] == "real"  # an SPRT edge also promotes


def test_fresh_rows_exclude_everything_before_the_cutover(tmp_path):
    with open(os.path.join(str(tmp_path), "allocator_v2_cutover.json"), "w", encoding="utf-8") as f:
        json.dump({"cutover_utc": "2026-12-16T06:12:16Z"}, f)
    boundary = V.cutover(str(tmp_path))
    before = (boundary.timestamp() - 3600)
    after = (boundary.timestamp() + 3600)
    rows = [
        {"entry_utc": datetime.fromtimestamp(before, timezone.utc).isoformat(), "net_pct": 5.0},
        {"entry_utc": datetime.fromtimestamp(after, timezone.utc).isoformat(), "net_pct": -0.5},
        {"entry_utc": datetime.fromtimestamp(after, timezone.utc).isoformat(), "net_pct": None},
    ]
    with open(os.path.join(str(tmp_path), "gold_asia_shadow.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    with open(os.path.join(str(tmp_path), "allocator_v2_cutover.json"), "w", encoding="utf-8") as f:
        json.dump({"cutover_utc": "2026-12-16T06:12:16Z"}, f)
    nets = V.fresh_nets("gold_asia", str(tmp_path))
    assert nets == [-0.5]


def test_decide_is_a_read_only_view(tmp_path):
    """The study must not write allocator state or change real order paths."""
    with open(os.path.join(str(tmp_path), "allocator_v2_cutover.json"), "w", encoding="utf-8") as f:
        json.dump({"cutover_utc": "2026-12-16T06:12:16Z"}, f)
    before = set(os.listdir(tmp_path))
    out = V.decide("gold_asia", str(tmp_path))
    assert set(os.listdir(tmp_path)) == before
    assert out["state"] in ("real", "shadow")
    assert out["trades"] == 0
    assert out["validated"] is False
    assert "no orders" in V.explain("gold_asia", out)


def test_gate1_applies_the_frozen_no_demotion_rule_to_the_historical_replay():
    """Pin the pre-registered rule, not a desired verdict: Gate 1 fails iff a PASSED
    module was demoted. The observed gold demotion is recorded in the results report;
    thresholds must not be tuned to make this test green after seeing the data."""
    from tools.research.allocator_v2_validate import gate1
    g = gate1()
    for m in ("gold_asia", "usdjpy_carry", "index_ibs"):
        c = g["modules"][m]
        assert c["pass"] is (c["demoted_at_trade"] is None)
        if c["demoted_at_trade"] is not None:
            assert c["demoted_at_trade"] >= V.DEMOTE_N
    assert g["pass"] is all(c["pass"] for c in g["modules"].values())


def test_gate2_refuses_to_judge_an_insufficient_fresh_sample():
    from tools.research.allocator_v2_validate import gate2
    g = gate2()
    assert g["verdict"] in ("INSUFFICIENT_EVIDENCE", "PASS", "FAIL")
    if g["verdict"] == "INSUFFICIENT_EVIDENCE":
        assert g["fresh_days"] < 60 or min(g["fresh_trades"].values()) < 40
