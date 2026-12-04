"""Phase D allocator: decides whether a module in `auto` mode may trade real.

Pre-registered in reports/STYLE_REDESIGN_PREREG_2026-12-02.md (addendum 2). At $449 every module trades the
minimum lot and at most one real position is open, so a module is either real or not; there are no weights.

Posterior per module on the mean net % per trade: prior N(0.5 x replay mean, |replay mean|^2), likelihood
N(mu, replay sd^2) over the module's shadow trades. Rules: real -> shadow after >= 20 trades with
P(mu > 0) < 0.20; shadow -> real only for a research-PASSED module after >= 40 trades with P > 0.90 or an SPRT
"edge". The kill switch always wins. Real orders from `auto` need VALIDATED (the walk-forward result).
"""
from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

PRIOR_HAIRCUT = 0.5
DEMOTE_N, DEMOTE_P = 20, 0.20
PROMOTE_N, PROMOTE_P = 40, 0.90
# Set from the pre-registered walk-forward (reports/STYLE_REDESIGN_RESULTS_2026-12-02.md, Phase D).
VALIDATED = False
STATE_FILE = "allocator_state.json"


def _phi(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def posterior(nets: List[float], prior_mean: float, prior_sd: float, sigma: float) -> Dict[str, float]:
    """Normal-normal posterior of the mean net per trade; returns its mean, sd and P(mean > 0)."""
    prec = 1.0 / prior_sd ** 2 + len(nets) / sigma ** 2
    mean = (prior_mean / prior_sd ** 2 + sum(nets) / sigma ** 2) / prec
    sd = math.sqrt(1.0 / prec)
    return {"mean": mean, "sd": sd, "p_positive": _phi(mean / sd)}


def step(state: str, nets: List[float], gate_passed: bool, sprt_edge: bool,
         prior_mean: float, prior_sd: float, sigma: float) -> Tuple[str, str]:
    """The pre-registered transition. Returns (new_state, reason)."""
    p = posterior(nets, prior_mean, prior_sd, sigma)["p_positive"]
    n = len(nets)
    if state == "real" and n >= DEMOTE_N and p < DEMOTE_P:
        return "shadow", f"demoted: P(edge) {p:.2f} < {DEMOTE_P} after {n} trades"
    if state == "shadow" and gate_passed and n >= PROMOTE_N and (p > PROMOTE_P or sprt_edge):
        return "real", f"promoted: P(edge) {p:.2f}{' and SPRT edge' if sprt_edge else ''} after {n} trades"
    return state, f"holds {state}: P(edge) {p:.2f} after {n} trades"


# ── live state (data/forward_tests/allocator_state.json) ─────────────────────────────
def _path(state_dir: str) -> str:
    return os.path.join(state_dir, STATE_FILE)


def load(state_dir: str) -> Dict[str, Any]:
    try:
        with open(_path(state_dir), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(state_dir: str, st: Dict[str, Any]) -> None:
    os.makedirs(state_dir, exist_ok=True)
    tmp = _path(state_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, _path(state_dir))


def start(module: str, was_real: bool, state_dir: str) -> None:
    """A module just switched to auto keeps its previous real/shadow state as the allocator's start."""
    st = load(state_dir)
    st[module] = {"state": "real" if was_real else "shadow", "reason": "start: previous mode",
                  "since": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _save(state_dir, st)


def decide(module: str, nets: List[float], gate_passed: bool, sprt_edge: bool, replay: Dict[str, float],
           state_dir: str, live: bool = False) -> Dict[str, Any]:
    """Advance one auto module's state on its current shadow journal; persists and audits a change."""
    st = load(state_dir)
    cur = st.get(module, {"state": "shadow", "reason": "start: no recorded previous mode"})
    m = replay["mean_pct"]
    prior_mean, prior_sd = PRIOR_HAIRCUT * m, abs(m) or 1e-6
    new, reason = step(cur["state"], nets, gate_passed, sprt_edge, prior_mean, prior_sd, replay["sd_pct"])
    post = posterior(nets, prior_mean, prior_sd, replay["sd_pct"])
    row = {"state": new, "reason": reason, "p_positive": round(post["p_positive"], 3), "trades": len(nets),
           "since": cur.get("since") if new == cur["state"] else datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if new != cur["state"]:
        try:
            from jarvis.learning.model_registry import audit
            audit("allocator_transition", module=module, old=cur["state"], new=new, reason=reason)
        except Exception:  # noqa: BLE001 - auditing must not stop trading
            pass
    if st.get(module) != row:
        st[module] = row
        _save(state_dir, st)
    return {**row, "validated": VALIDATED, "live": VALIDATED or live, "explanation": explain(row, gate_passed, live)}


def explain(row: Dict[str, Any], gate_passed: bool, live: bool = False) -> str:
    """Plain-English reason shown on the dashboard. `live`: auto acts although unvalidated (demo engine)."""
    p, n = row.get("p_positive", 0.0), row.get("trades", 0)
    if row["state"] == "real":
        head = (f"{'Trades' if VALIDATED or live else 'Would trade'} real: {p:.0%} chance the edge is positive "
                f"after {n} shadow trades.")
    else:
        head = (f"Shadow only: {p:.0%} chance the edge is positive after {n} shadow trades"
                + ("" if gate_passed else "; the rule failed research, so the allocator never makes it real") + ".")
    if VALIDATED:
        return head
    return head + (" The allocator is not validated: it acts on the demo account only." if live
                   else " The allocator is not validated, so auto never sends real orders.")
