"""Selection study 2026-12-10: which of the engine's own setups clear costs (reports/SELECTION_PREREG_2026-12-10.md).

Input: the per-trade rows tools/audit_trade_quality.py --rows-out writes (365d real MT5 bars, the production scanner's
candidates, replayed at 1.5/2.0/2.5/3.0R with spread + slippage). One trade per cell per UTC day (the scanner repeats a
setup every bar). Cells: symbol x style x width x {ALL, session, strategy}. Gate per cell in the prereg.

    python tools/research/selection.py --selftest   # gate mechanics on synthetic numbers (no market data)
    python tools/research/selection.py --freeze     # hash code + prereg + rows, once
    python tools/research/selection.py              # run once against the freeze
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from typing import Dict, List

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from tools.research.stats import deflated_sharpe, tstat  # noqa: E402

ROWS = os.path.join(REPO, "research_out", "selection", "trades_365d.parquet")
OUT = os.path.join(REPO, "research_out", "selection")
FREEZE = os.path.join(REPO, "research_out", "prereg", "FREEZE_2026-12-10_selection.json")
PREREG = "reports/SELECTION_PREREG_2026-12-10.md"
CODE = ("tools/research/selection.py", "tools/audit_trade_quality.py", PREREG)

SPLIT = pd.Timestamp("2026-08-10", tz="UTC")   # selection before, confirmation from
MIN_SEL, MIN_CONF, MIN_STRAT = 40, 10, 40
T_MIN, MONTHS_POS, DSR_MIN, RAND_Q, N_RAND, SEED = 2.0, 0.60, 0.95, 0.95, 2000, 20261210
SESSIONS = (("ASIA", 0, 7), ("LONDON", 7, 12), ("NY", 12, 17), ("LATE", 17, 24))


def session_of(hour: int) -> str:
    return next(name for name, lo, hi in SESSIONS if lo <= hour < hi)


def prepare(rows: pd.DataFrame) -> pd.DataFrame:
    r = rows.copy()
    t = pd.to_datetime(r["time"])
    r["time"] = t.dt.tz_localize("UTC") if t.dt.tz is None else t.dt.tz_convert("UTC")
    r["day"] = r["time"].dt.floor("D")
    r["session"] = r["time"].dt.hour.map(session_of)
    r["pnl_r"] = r["pnl_r"] + r.get("swap_r", 0.0)  # the replay R excludes the broker's overnight swap (signed)
    r["pnl_15x"] = r["pnl_r"] - 0.5 * r["cost_r"]
    return r.sort_values("time")


def one_per_day(g: pd.DataFrame) -> pd.DataFrame:
    return g.drop_duplicates("day", keep="first")


def cells(r: pd.DataFrame) -> List[Dict]:
    """Every (symbol, style, width, conditioner) with its one-per-day trades. Strategies need MIN_STRAT selection days."""
    out = []
    for (sym, style, width), g in r.groupby(["symbol", "style", "width"]):
        base = one_per_day(g)
        out.append(dict(symbol=sym, style=style, width=float(width), cond="ALL", trades=base, base=base))
        for name, _, _ in SESSIONS:
            out.append(dict(symbol=sym, style=style, width=float(width), cond=f"SESSION={name}",
                            trades=one_per_day(g[g["session"] == name]), base=base))
        for strat, gs in g.groupby("strategy"):
            t = one_per_day(gs)
            if (t["time"] < SPLIT).sum() >= MIN_STRAT:
                out.append(dict(symbol=sym, style=style, width=float(width), cond=f"STRATEGY={strat}",
                                trades=t, base=base))
    return out


def random_q(base_sel: np.ndarray, n: int, rng: np.random.Generator) -> float:
    """RAND_Q quantile of the mean of n random selection-window trades from the cell's ALL set."""
    if n <= 0 or len(base_sel) < n:
        return float("inf")
    means = [rng.choice(base_sel, size=n, replace=False).mean() for _ in range(N_RAND)]
    return float(np.quantile(means, RAND_Q))


def evaluate(cs: List[Dict]) -> List[Dict]:
    rng = np.random.default_rng(SEED)
    elig = [c for c in cs if (c["trades"]["time"] < SPLIT).sum() >= MIN_SEL]
    sel_sharpes = []
    for c in elig:
        s = c["trades"][c["trades"]["time"] < SPLIT]["pnl_r"]
        sel_sharpes.append(float(s.mean() / s.std()) if s.std() > 0 else 0.0)
    res = []
    for c in elig:
        t = c["trades"]
        sel, conf = t[t["time"] < SPLIT], t[t["time"] >= SPLIT]
        months = sel.groupby(sel["time"].dt.strftime("%Y-%m"))["pnl_r"].sum()
        bsel = c["base"][c["base"]["time"] < SPLIT]["pnl_r"].to_numpy(float)
        rq = 0.0 if c["cond"] == "ALL" else random_q(bsel, len(sel), rng)
        dsr = deflated_sharpe(sel["pnl_r"], sel_sharpes)
        gate = {
            "1_n_sel": len(sel) >= MIN_SEL,
            "2_t_1x": float(sel["pnl_r"].mean()) > 0 and tstat(sel["pnl_r"]) >= T_MIN,
            "3_t_15x": float(sel["pnl_15x"].mean()) > 0 and tstat(sel["pnl_15x"]) >= T_MIN,
            "4_months": len(months) >= 5 and float((months > 0).mean()) >= MONTHS_POS,
            "5_beats_random": float(sel["pnl_r"].mean()) > rq,
            "6_dsr": dsr >= DSR_MIN,
            "7_confirm": len(conf) >= MIN_CONF and float(conf["pnl_r"].mean()) > 0 and float(conf["pnl_15x"].mean()) > 0,
        }
        res.append({
            "symbol": c["symbol"], "style": c["style"], "width": c["width"], "cond": c["cond"],
            "n_sel": len(sel), "exp_sel": round(float(sel["pnl_r"].mean()), 4), "t_sel": round(tstat(sel["pnl_r"]), 2),
            "exp_sel_15x": round(float(sel["pnl_15x"].mean()), 4), "t_sel_15x": round(tstat(sel["pnl_15x"]), 2),
            "months_pos": f"{int((months > 0).sum())}/{len(months)}",
            "rand_q95": None if rq == float("inf") else round(rq, 4),
            "dsr": round(dsr, 4), "n_conf": len(conf),
            "exp_conf": round(float(conf["pnl_r"].mean()), 4) if len(conf) else None,
            "exp_conf_15x": round(float(conf["pnl_15x"].mean()), 4) if len(conf) else None,
            "gate": gate, "verdict": "PASS" if all(gate.values()) else "FAIL",
        })
    return res


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _hashes() -> Dict[str, str]:
    return {**{p: _sha(os.path.join(REPO, p)) for p in CODE}, "rows": _sha(ROWS)}


def freeze() -> int:
    if os.path.exists(FREEZE):
        print(f"already frozen: {FREEZE}")
        return 1
    doc = {"frozen_utc": datetime.now(timezone.utc).isoformat(), "prereg": PREREG, "sha256": _hashes(),
           "acceptance": "the prereg gate, per cell; every cell reported"}
    os.makedirs(os.path.dirname(FREEZE), exist_ok=True)
    json.dump(doc, open(FREEZE, "w", encoding="utf-8"), indent=1)
    print(f"frozen: {FREEZE}")
    return 0


def selftest() -> int:
    """Gate mechanics on synthetic R numbers (not market data): a planted edge passes, a break-even cell fails."""
    rng = np.random.default_rng(1)
    days = pd.date_range("2025-12-10", "2026-12-04", freq="D", tz="UTC")
    frames = []
    for strat, p_win in (("EDGE", 0.5), ("NOISE", 1.0 / 3.5)):
        pnl = np.where(rng.random(len(days)) < p_win, 2.5, -1.0)
        frames.append(pd.DataFrame({"time": days + pd.Timedelta(hours=9), "pnl_r": pnl, "cost_r": 0.02,
                                    "strategy": strat, "symbol": "TEST", "style": "SWING", "width": 2.5}))
    # one row per day per strategy: the ALL cell keeps the first of the day, so give NOISE the earlier hour
    frames[1]["time"] -= pd.Timedelta(hours=1)
    res = {r["cond"]: r for r in evaluate(cells(prepare(pd.concat(frames))))}
    assert res["STRATEGY=EDGE"]["verdict"] == "PASS", res["STRATEGY=EDGE"]
    assert res["STRATEGY=NOISE"]["verdict"] == "FAIL", res["STRATEGY=NOISE"]
    assert session_of(0) == "ASIA" and session_of(7) == "LONDON" and session_of(16) == "NY" and session_of(23) == "LATE"
    dup = pd.concat([frames[0], frames[0].assign(time=frames[0]["time"] + pd.Timedelta(hours=1))])
    assert len(one_per_day(prepare(dup))) == len(days)
    print("selftest ok")
    return 0


def main(argv: List[str]) -> int:
    if "--selftest" in argv:
        return selftest()
    if "--freeze" in argv:
        return freeze()
    if not os.path.exists(FREEZE) or json.load(open(FREEZE, encoding="utf-8"))["sha256"] != _hashes():
        print("refusing to run: no freeze, or the code/prereg/rows changed since the freeze")
        return 2
    res = evaluate(cells(prepare(pd.read_parquet(ROWS))))
    os.makedirs(OUT, exist_ok=True)
    pd.DataFrame([{**{k: v for k, v in r.items() if k != "gate"}, **r["gate"]} for r in res]) \
        .to_csv(os.path.join(OUT, "selection_cells.csv"), index=False)
    passed = [r for r in res if r["verdict"] == "PASS"]
    json.dump({"run_utc": datetime.now(timezone.utc).isoformat(), "freeze": FREEZE, "n_cells": len(res),
               "passed": passed}, open(os.path.join(OUT, "selection.json"), "w", encoding="utf-8"), indent=1, default=str)
    print(f"cells {len(res)}, passed {len(passed)}")
    for r in passed:
        print(json.dumps(r, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
