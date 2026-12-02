"""Walk-forward validation of the Phase D allocator (prereg addendum 2) -> <OUT>/allocator_wf.json

Modules: gold Asia, USDJPY carry, IBS (US500 + NAS100), on their M5 replay daily mark-to-market streams
(tools.research.studies SLEEVES output). Each module's prior comes from its first 3 years of trades only; the
pre-registered rules (jarvis.intelligence.allocator.step) then run trade by trade; a state change applies from
the next day. Allocator book = equal-weight mean of the modules' daily streams while real; baseline = all three
always real (what runs live). Pass: paired daily difference OOS t >= 2.0 and holdout difference >= 0.

    python -m tools.research.allocator_wf
"""
from __future__ import annotations

import json
import math
import os
import sys

import pandas as pd

from jarvis.intelligence import allocator as A
from tools.research.stats import diff_t, stats
from tools.research.studies import OUT

SLEEVE = os.path.join(OUT, "SLEEVE")
MODULES = {"gold_asia": ["GOLD"], "usdjpy_carry": ["USDJPY"], "index_ibs": ["IBS_US500", "IBS_NAS100"]}
SPRT_A = math.log(0.80 / 0.05)


def module_streams(parts):
    daily = pd.concat([pd.read_parquet(os.path.join(SLEEVE, f"{p}_M5.parquet"))["r1"] for p in parts], axis=1)
    trades = pd.concat([pd.read_parquet(os.path.join(SLEEVE, f"{p}_M5_trades.parquet")) for p in parts])
    return daily.fillna(0.0).mean(axis=1), trades.sort_values("exit")


def simulate(daily, trades):
    nets = (trades["net"] * 100).to_numpy()
    exits = pd.DatetimeIndex(trades["exit"]).normalize()
    prior_end = exits[0] + pd.DateOffset(years=3)
    first = nets[exits < prior_end]
    m3, sd3 = float(first.mean()), float(first.std(ddof=1))
    start_state = "real" if m3 > 0 else "shadow"
    state, states, evidence, log, llr = start_state, {}, [], [], 0.0
    for x, d in zip(nets[exits >= prior_end], exits[exits >= prior_end]):
        evidence.append(float(x))
        llr += (x * m3 - m3 * m3 / 2) / sd3 ** 2       # the same SPRT as jarvis.forward_tests.modes.sprt
        new, why = A.step(state, evidence, m3 > 0, llr >= SPRT_A, A.PRIOR_HAIRCUT * m3, abs(m3), sd3)
        if new != state:
            log.append({"date": str(d.date()), "from": state, "to": new, "why": why})
        state = new
        states[d] = state
    st = pd.Series(states).sort_index()
    st = st[~st.index.duplicated(keep="last")]
    # the state decided on day d applies from d + 1; neither book counts the prior window
    on = st.shift(1).reindex(daily.index, method="ffill").fillna(start_state) == "real"
    on &= daily.index >= prior_end
    base_on = pd.Series(daily.index >= prior_end, index=daily.index)
    return daily * on, daily * base_on, {"prior_end": str(prior_end.date()), "prior_mean_pct": round(m3, 4),
                                         "prior_sd_pct": round(sd3, 4), "start": start_state, "transitions": log,
                                         "days_real": int(on.sum()), "days_total": int(base_on.sum())}


def main() -> int:
    alloc, base, info = {}, {}, {}
    for name, parts in MODULES.items():
        alloc[name], base[name], info[name] = simulate(*module_streams(parts))
    a = pd.DataFrame(alloc).fillna(0.0).mean(axis=1)
    b = pd.DataFrame(base).fillna(0.0).mean(axis=1)
    start = max(pd.Timestamp(v["prior_end"]) for v in info.values())
    a, b = a[a.index >= start], b[b.index >= start]
    dt, dho = diff_t(a, b)
    verdict = {"paired_t": dt, "holdout_diff_pct": dho, "allocator": stats(a), "baseline": stats(b),
               "PASS": bool(dt >= 2.0 and dho >= 0), "from": str(start.date()), "modules": info}
    json.dump(verdict, open(os.path.join(OUT, "allocator_wf.json"), "w", encoding="utf-8"), indent=1, default=str)
    print(json.dumps({k: v for k, v in verdict.items() if k != "modules"}, indent=1, default=str))
    for k, v in info.items():
        print(k, {kk: vv for kk, vv in v.items() if kk != "transitions"}, "transitions:", v["transitions"][:6])
    return 0


if __name__ == "__main__":
    sys.exit(main())
