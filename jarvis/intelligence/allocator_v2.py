"""Allocator v2 — full-verdict prior, fixed fresh-data weight, shadow-only research view.

Pre-registered in ``reports/ALLOCATOR_V2_PREREG_2026-12-16.md`` (written before this file).
That document is the contract: formulas, thresholds, the cutover and the pass rules are
frozen here. This module deliberately does NOT persist state or send orders — it reports
what a v2 allocator would decide from *fresh* forward shadow evidence only.

Differences from v1 (``jarvis/intelligence/allocator.py``), all pre-registered:
  * prior centre: full 2011-2026 replay mean (50% haircut), not the first 3 years;
  * prior weight: fixed at PRIOR_N=30 equivalent trades, not sd=|mean| (~460 trades);
  * start: research-PASSED modules start real, not real-only-if-early-mean-positive;
  * evidence: rows with entry_utc >= the frozen cutover, never the consumed history.
"""
from __future__ import annotations

import json
import logging
import math
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from jarvis.intelligence import allocator as _v1

logger = logging.getLogger("JARVIS_AllocatorV2")

# Frozen by the pre-registration. Do not tune: a change needs a new document and window.
PRIOR_HAIRCUT = 0.5
PRIOR_N = 30
DEMOTE_N, DEMOTE_P = 20, 0.20
PROMOTE_N, PROMOTE_P = 40, 0.90
SPRT_A, SPRT_B = math.log(0.80 / 0.05), math.log(0.20 / 0.95)
VALIDATED = False  # only a passing Gate 1 + Gate 2 may change this (operator decision)

# Frozen cutover: source of truth lives here and in the pre-registration, not in the
# gitignored runtime directory. The on-disk file is a tamper check, not a loose knob.
CUTOVER_UTC = "2026-12-16T06:12:16Z"

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CUTOVER_FILE = os.path.join(_REPO, "data", "forward_tests", "allocator_v2_cutover.json")
STATE_DIR = os.path.join(_REPO, "data", "forward_tests")


def cutover(state_dir: str = STATE_DIR) -> datetime:
    """The frozen UTC cutover. The code constant is authoritative; a runtime file, if
    present, must match it exactly or the study refuses to run (tamper / drift guard)."""
    path = os.path.join(state_dir, os.path.basename(CUTOVER_FILE))
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                raw = str(json.load(f)["cutover_utc"])
        except (OSError, ValueError, KeyError) as exc:
            raise ValueError(f"allocator v2 cutover file is unreadable: {exc}") from exc
        if raw.replace("Z", "+00:00") != CUTOVER_UTC.replace("Z", "+00:00"):
            raise ValueError(f"allocator v2 cutover drift: file={raw!r} frozen={CUTOVER_UTC!r}")
    return datetime.fromisoformat(CUTOVER_UTC.replace("Z", "+00:00")).astimezone(timezone.utc)


def _parse_utc(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def prior(module: str) -> Dict[str, float]:
    """The v2 prior from the full research verdict (``modes.REPLAY``/``GATE``)."""
    from jarvis.forward_tests import modes as M
    ref = M.REPLAY[module]
    sigma = float(ref["sd_pct"])
    return {
        "mean": PRIOR_HAIRCUT * float(ref["mean_pct"]),
        "sd": sigma / math.sqrt(PRIOR_N),
        "sigma": sigma,
        "research_gate": M.GATE[module],
    }


def posterior(nets: List[float], pr: Dict[str, float]) -> Dict[str, float]:
    """Normal-normal posterior; identical mathematics to v1, with the v2 prior."""
    return _v1.posterior(nets, pr["mean"], pr["sd"], pr["sigma"])


def start_state(module: str) -> str:
    """Research-PASSED modules start real; FAILED/PROVISIONAL start shadow."""
    from jarvis.forward_tests import modes as M
    return "real" if M.GATE.get(module) == "PASSED" else "shadow"


def fresh_rows(module: str, state_dir: str = STATE_DIR) -> List[Dict[str, Any]]:
    """Shadow rows with entry_utc >= cutover, numeric net_pct, not in modes.EXCLUDED_ROWS."""
    from jarvis.forward_tests import modes as M
    path = os.path.join(state_dir, f"{module}_shadow.jsonl")
    if not os.path.exists(path):
        return []
    boundary = cutover(state_dir)
    out: List[Dict[str, Any]] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            entry = _parse_utc(row.get("entry_utc"))
            if entry is None or entry < boundary:
                continue
            if (module, row.get("entry_utc")) in M.EXCLUDED_ROWS:
                continue
            if row.get("net_pct") is None:
                continue
            out.append(row)
    return out


def fresh_nets(module: str, state_dir: str = STATE_DIR) -> List[float]:
    return [float(r["net_pct"]) for r in fresh_rows(module, state_dir)]


def sprt(module: str, nets: List[float]) -> Dict[str, Any]:
    """Wald SPRT on fresh net %, H0 mean 0 vs H1 mean = the v2 prior centre."""
    pr = prior(module)
    mu, sd = pr["mean"], pr["sigma"]
    llr = sum((x * mu - mu * mu / 2.0) / (sd * sd) for x in nets)
    verdict = "edge" if llr >= SPRT_A else ("no_edge" if llr <= SPRT_B else "undecided")
    return {"llr": round(llr, 3), "verdict": verdict, "trades": len(nets)}


def step(state: str, nets: List[float], gate_passed: bool, sprt_edge: bool,
         pr: Dict[str, float]) -> Tuple[str, str]:
    """The frozen transition. Never promotes a FAILED module."""
    p = posterior(nets, pr)["p_positive"]
    n = len(nets)
    if state == "real" and n >= DEMOTE_N and p < DEMOTE_P:
        return "shadow", f"demoted: P(edge) {p:.2f} < {DEMOTE_P} after {n} fresh trades"
    if state == "shadow" and gate_passed and n >= PROMOTE_N and (p > PROMOTE_P or sprt_edge):
        return "real", f"promoted: P(edge) {p:.2f}{' and SPRT edge' if sprt_edge else ''} after {n} fresh trades"
    return state, f"holds {state}: P(edge) {p:.2f} after {n} fresh trades"


def decide(module: str, state_dir: str = STATE_DIR) -> Dict[str, Any]:
    """What v2 would decide now from fresh evidence. Read-only: no state file, no orders.

    The state is recomputed from the cutover on every call (deterministic, replay-safe).
    The live kill switch is reported as an override but is not written by this view.
    """
    from jarvis.forward_tests import modes as M
    pr = prior(module)
    nets = fresh_nets(module, state_dir)
    state, reason = step(start_state(module), nets, M.GATE.get(module) == "PASSED",
                         sprt(module, nets)["verdict"] == "edge", pr)
    kill = M.tripped(module, state_dir, latch=False)
    return {
        "module": module,
        "state": "shadow" if kill else state,
        "reason": f"kill switch: {kill}" if kill else reason,
        "p_positive": round(posterior(nets, pr)["p_positive"], 3),
        "trades": len(nets),
        "prior": {k: (round(v, 5) if isinstance(v, float) else v) for k, v in pr.items()},
        "cutover_utc": str(cutover(state_dir)),
        "validated": VALIDATED,
        "research_mode": M.module_mode(module),
        "note": ("shadow-only research view; it changes no order path until Gate 1 and Gate 2 pass"
                 if not VALIDATED else "validated"),
    }


def explain(module: str, view: Dict[str, Any]) -> str:
    """Plain-English dashboard text; never claims validation the study has not earned."""
    p, n, reason = view["p_positive"], view["trades"], view["reason"]
    head = f"v2 would {'trade real' if view['state'] == 'real' else 'stay in shadow'}: {p:.0%} chance of a positive edge after {n} fresh trades ({reason})."
    return head if VALIDATED else head + " Research only — no orders from this view."
