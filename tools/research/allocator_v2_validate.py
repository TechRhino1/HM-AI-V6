"""Validate allocator v2 against the frozen pre-registration.

    python -m tools.research.allocator_v2_validate

Gate 1 (bug-fix, historical replay, runnable now): every research-PASSED module stays real
for the full replay under the v2 rules. Gate 2 (fresh evidence from the frozen cutover):
paired daily (allocator - baseline) t >= 2.0 and holdout difference >= 0, with a minimum
sample before any verdict. Writes JSON only — never config, never allocator.VALIDATED.

Contract: reports/ALLOCATOR_V2_PREREG_2026-12-16.md
"""
from __future__ import annotations

import json
import math
import os
import sys
from typing import Dict, List

import pandas as pd

from jarvis.forward_tests import modes as M
from jarvis.intelligence import allocator_v2 as V
from tools.research.stats import tstat
from tools.research.studies import OUT

REPLAY = os.path.join(OUT, "SLEEVE")
OUTPUT_DIR = os.path.join(OUT, "allocator_v2")
PARTS = {"gold_asia": ["GOLD"], "usdjpy_carry": ["USDJPY"], "index_ibs": ["IBS_US500", "IBS_NAS100"]}
PASSED = [m for m in PARTS if M.GATE.get(m) == "PASSED"]
MIN_DAYS, MIN_TRADES = 60, 40
HOLDOUT_FRAC = 0.20


def gate1() -> Dict:
    """Historical replay: v2 must not demote a research-PASSED module on old data."""
    checks = {}
    for m, parts in PARTS.items():
        trades = pd.concat([pd.read_parquet(os.path.join(REPLAY, f"{p}_M5_trades.parquet")) for p in parts])
        nets = (trades.sort_values("exit")["net"] * 100).tolist()
        pr = V.prior(m)
        state, demoted_at = V.start_state(m), None
        for i, x in enumerate(nets, start=1):
            new, _ = V.step(state, nets[:i], M.GATE.get(m) == "PASSED", False, pr)
            if state == "real" and new == "shadow" and demoted_at is None:
                demoted_at = i
            state = new
        ok = M.GATE.get(m) != "PASSED" or demoted_at is None
        checks[m] = {"pass": bool(ok), "start": V.start_state(m), "end": state,
                     "demoted_at_trade": demoted_at, "trades": len(nets)}
    return {"pass": all(c["pass"] for c in checks.values()), "modules": checks}


def _daily(rows: List[Dict]) -> pd.Series:
    """Fresh net-% per trade -> one daily sum per exit date, on a gapless index."""
    if not rows:
        return pd.Series(dtype=float)
    raw = pd.Series([float(r["net_pct"]) for r in rows],
                    index=pd.DatetimeIndex([pd.Timestamp(r["exit_utc"]).normalize() for r in rows]))
    daily = raw.groupby(level=0).sum().sort_index()
    return daily.reindex(pd.date_range(daily.index.min(), daily.index.max(), freq="D")).fillna(0.0)


def gate2() -> Dict:
    """Fresh forward evidence. Returns INSUFFICIENT_EVIDENCE until the sample is large enough."""
    counts = {m: len(V.fresh_nets(m)) for m in PARTS}
    streams = {m: _daily(V.fresh_rows(m)) for m in PARTS}
    days = max((len(s) for s in streams.values()), default=0)
    enough = days >= MIN_DAYS and all(counts[m] >= MIN_TRADES for m in PASSED)
    info = {"fresh_trades": counts, "fresh_days": days, "min_days": MIN_DAYS,
            "min_trades": MIN_TRADES, "cutover_utc": str(V.cutover())}
    if not enough:
        return {"pass": False, "verdict": "INSUFFICIENT_EVIDENCE", **info}

    idx = streams[PASSED[0]].index
    states: Dict[str, pd.Series] = {}
    for m in PARTS:
        rows = sorted(V.fresh_rows(m), key=lambda r: r["exit_utc"])
        pr = V.prior(m)
        state, by_day, seen = V.start_state(m), {}, []
        for row in rows:
            seen.append(float(row["net_pct"]))
            new, _ = V.step(state, seen, M.GATE.get(m) == "PASSED", False, pr)
            by_day[pd.Timestamp(row["exit_utc"]).normalize()] = new
            state = new
        st = pd.Series(by_day).sort_index()
        st = st[~st.index.duplicated(keep="last")]
        states[m] = st.shift(1).reindex(idx, method="ffill").fillna(V.start_state(m)) == "real"

    alloc = pd.DataFrame({m: streams[m] * states[m].astype(float) for m in PASSED}).fillna(0.0).mean(axis=1)
    base = pd.DataFrame({m: streams[m] for m in PASSED}).fillna(0.0).mean(axis=1)
    diff = (alloc - base).fillna(0.0)
    n_hold = max(1, int(len(diff) * HOLDOUT_FRAC))
    tr, ho = diff.iloc[:-n_hold], diff.iloc[-n_hold:]
    t = round(tstat(tr), 3)
    holdout_diff = round(float(ho.sum()), 3)   # net_pct already in percent
    ok = t >= 2.0 and holdout_diff >= 0.0
    return {"pass": bool(ok), "verdict": "PASS" if ok else "FAIL", "paired_t": t,
            "holdout_diff_pct": holdout_diff, "holdout_days": n_hold,
            "allocator_sum_pct": round(float(alloc.sum()), 3),
            "baseline_sum_pct": round(float(base.sum()), 3), **info}


def main() -> int:
    g1, g2 = gate1(), gate2()
    # Both gates are required. A failed Gate 1 rejects the hypothesis outright;
    # only a passed Gate 1 with an immature fresh window is "insufficient".
    verdict = ("PASS" if g1["pass"] and g2["pass"]
               else "FAIL" if not g1["pass"]
               else "INSUFFICIENT_EVIDENCE")

    out = {"prereg": "reports/ALLOCATOR_V2_PREREG_2026-12-16.md", "gate1": g1, "gate2": g2,
           "verdict": verdict, "validated": V.VALIDATED,
           "note": "This tool never sets VALIDATED or changes config; promotion is an operator decision."}
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = os.path.join(OUTPUT_DIR, "allocator_v2.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, default=str)
    print(json.dumps({k: out[k] for k in ("verdict", "validated", "gate1", "gate2")}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
