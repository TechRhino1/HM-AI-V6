"""The ONE consolidated evaluation of the cost audit (frozen spec: research_out/prereg/FREEZE_2026-12-03.json).

Runs, in one go and only once, everything that touches the diagnostic period (>= 2026-11-01, already
inspected: diagnostic validation, not a holdout):
  1. exit study on the diagnostic trades (tools.research.exit_study --period diag)
  2. counterfactual of the journaled setups since 2026-11-16, with unique-setup gate attribution, and the
     consistent probability gate replayed on them: which setups it would newly admit, and what they earned
  3. Phase A research families re-run with the corrected swap (mode 0 = disabled) into a separate folder,
     then the unchanged pre-registered verdict
  4. the TSMOM study with the corrected swap
Writes research_out/cost_audit/consolidated.json. Refuses to run twice (delete nothing; a second run needs a
new preregistration).

    python -m tools.research.consolidated_eval
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(REPO, "research_out", "cost_audit")
FREEZE = os.path.join(REPO, "research_out", "prereg", "FREEZE_2026-12-03.json")
PHASE_A_FIX = r"D:\HM_V5.0\research_out\phase_a_costfix"
PROB_FAMILY = {"Calibrated Win Prob >= 50%", "Positive Expected Value", "Honest Base Rate + 5%"}
FAMILIES = ["S1", "S2", "S3", "S4", "S5", "D1", "D2", "W2", "H1", "H2", "X1", "X2", "SLEEVES"]


def _ci(r: pd.Series) -> dict:
    r = r.dropna()
    n = len(r)
    if n < 2:
        return {"n": int(n), "mean_R": None if n == 0 else round(float(r.mean()), 3)}
    rng = np.random.default_rng(11)
    b = rng.choice(r.to_numpy(), size=(2000, n), replace=True).mean(axis=1)
    return {"n": int(n), "mean_R": round(float(r.mean()), 3),
            "ci95": [round(float(np.percentile(b, 2.5)), 3), round(float(np.percentile(b, 97.5)), 3)]}


def gate_replay(res: pd.DataFrame, margin: float) -> dict:
    """Consistent gate on every evaluated setup the old gates rejected ONLY on probability-family gates."""
    from jarvis.intelligence.decision_engine import _live_rr_for_ev, consistent_gate
    from tools.research import data as D

    from tools.research.cost_reality import SNAP  # noqa: F401  (same frozen snapshot family)
    done = res[(res["status"] == "done") & ~res["open_at_data_end"].fillna(False).astype(bool)].copy()
    from tools.research.counterfactual import is_ready
    rej = done[~is_ready(done)].copy()
    fails = rej["failing"].apply(lambda f: set(f) if isinstance(f, (list, tuple, np.ndarray)) else set())
    only_prob = rej[fails.apply(lambda f: bool(f) and f <= PROB_FAMILY)].copy()
    passes, reasons = [], []
    spread_cache = {}
    for r in only_prob.itertuples():
        if r.symbol not in spread_cache:
            try:
                b = D.bars(r.symbol, "M1", full=True)
                spread_cache[r.symbol] = (b["spread"] * float(D.spec(r.symbol)["point"]), b.index)
            except (FileNotFoundError, KeyError, ValueError):
                spread_cache[r.symbol] = None
        sp = spread_cache[r.symbol]
        t = D.broker_clock(pd.DatetimeIndex([r.ts]))[0]
        spread_px = float(sp[0].iloc[max(0, sp[1].searchsorted(t) - 1)]) if sp is not None else 0.0
        risk = abs(r.entry - r.sl)
        rr = _live_rr_for_ev(r.symbol, abs(r.tp - r.entry) / risk if risk else 0.0)
        g = consistent_gate(r.symbol, r.style, "BUY" if r.side > 0 else "SELL", r.entry, risk, rr, spread_px,
                            0.0, 0.01, margin)
        passes.append(bool(g.get("passes")))
        reasons.append(g.get("reason", ""))
    only_prob["consistent_pass"] = passes
    only_prob["consistent_reason"] = reasons
    adm = only_prob[only_prob["consistent_pass"]]
    return {"rejected_unique_setups": int(len(rej)),
            "rejected_only_by_probability_family": _ci(only_prob["R"]),
            "newly_admitted_by_consistent_gate": _ci(adm["R"]),
            "still_rejected_reasons": pd.Series(reasons)[~pd.Series(passes, dtype=bool)].value_counts().head(8).to_dict()
            if len(reasons) else {}}


def main() -> int:
    target = os.path.join(OUT, "consolidated.json")
    if os.path.exists(target):
        raise SystemExit(f"{target} exists: the diagnostic evaluation runs once (a new one needs a new prereg)")
    freeze = json.load(open(FREEZE, encoding="utf-8"))
    started = time.time()
    out: dict = {"freeze": FREEZE, "frozen_utc": freeze["frozen_utc"], "label": "diagnostic validation (inspected period)"}
    py = sys.executable

    from tools.research import exit_study
    exit_study.main(["--period", "diag"])
    out["exit_study_diag"] = json.load(open(os.path.join(OUT, "exit_study_diag.json")))

    from tools.research import counterfactual as cf
    res = cf.evaluate(cf.setups("2026-11-16"))
    res.to_parquet(os.path.join(OUT, "counterfactual_diag.parquet"))
    done = res[(res["status"] == "done") & ~res["open_at_data_end"].fillna(False).astype(bool)]
    ready = cf.is_ready(done)
    out["counterfactual"] = {"status": res["status"].value_counts().to_dict(),
                             "engine_ready": _ci(done.loc[ready, "R"]), "engine_rejected": _ci(done.loc[~ready, "R"]),
                             "gate_attribution": cf.gate_attribution(done[~ready]),
                             "consistent_gate": gate_replay(res, float(freeze["probability"]["policy_margin"]))}

    env = dict(os.environ, HM_RESEARCH_OUT=PHASE_A_FIX, OPENBLAS_NUM_THREADS="1")
    os.makedirs(PHASE_A_FIX, exist_ok=True)
    log = open(os.path.join(OUT, "consolidated_runs.log"), "w", encoding="utf-8")
    rc = subprocess.run([py, "-m", "tools.research.studies", *FAMILIES], cwd=REPO, env=env, stdout=log,
                        stderr=subprocess.STDOUT).returncode
    rc_v = subprocess.run([py, "-m", "tools.research.verdict"], cwd=REPO, env=env, stdout=log,
                          stderr=subprocess.STDOUT).returncode
    out["phase_a_costfix"] = {"studies_rc": rc, "verdict_rc": rc_v, "folder": PHASE_A_FIX}
    rc_t = subprocess.run([py, "tools/tsmom_study.py", "--out",
                           os.path.join(REPO, "reports", "TSMOM_STUDY_COSTFIX_2026-12-03.md")],
                          cwd=REPO, stdout=log, stderr=subprocess.STDOUT).returncode
    out["tsmom_costfix"] = {"rc": rc_t, "report": "reports/TSMOM_STUDY_COSTFIX_2026-12-03.md"}
    out["minutes"] = round((time.time() - started) / 60, 1)
    json.dump(out, open(target, "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in out.items() if k != "exit_study_diag"}, indent=1, default=str)[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
