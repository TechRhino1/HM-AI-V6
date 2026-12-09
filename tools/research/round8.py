"""Research round 8 (reports/ROUND8_PREREG_2026-12-09.md), part A: the two 2026-11-17 SMC near-misses re-run with
tools/smc_research.py UNCHANGED on history that study never saw.

    A1  forex DAY (EURUSD, GBPUSD, USDJPY), M15, E1, filter +session, exit X0        window 2012-01-01 .. 2024-09-30
    A2  crypto SWING (BTCUSD, ETHUSD), H1, E1, no filter, exit X3 (chandelier)       window 2017-07-01 .. 2019-12-31

The adapter feeds smc_research the blob strategy_research.fetch would have written: real XM bars on the broker
clock (M5 resampled to M15..D1), tick volume, raw recorded spreads (smc's prep models the zero-spread eras) and the
broker spec snapshot. Bars end at the window end, so no bar the 17 Nov study saw enters the computation.

    python -m tools.research.round8 --selftest
    python -m tools.research.round8 --freeze
    python -m tools.research.round8
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from typing import Dict, List

import numpy as np
import pandas as pd

from tools.research import data as D
from tools.research.round6 import _sha
from tools.research.stats import tstat

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "tools"))
import smc_research as smc  # noqa: E402  (tools/ is not a package; smc_research imports its siblings by name)
import mtf_entry_research as mtf  # noqa: E402

OUT = os.environ.get("HM_RESEARCH_OUT8", r"D:\HM_V5.0\research_out\round8")
FREEZE = os.path.join(REPO, "research_out", "prereg", "FREEZE_2026-12-09b.json")
DATA_ROOT = r"D:\HM_V5.0\market_traded"
CELLS = {
    "A1": {"symbols": ("EURUSD", "GBPUSD", "USDJPY"), "style": "DAY", "flt": ("session",), "mode": "X0",
           "start": pd.Timestamp("2012-01-01"), "end": pd.Timestamp("2024-10-01")},
    "A2": {"symbols": ("BTCUSD", "ETHUSD"), "style": "SWING", "flt": (), "mode": "X3",
           "start": pd.Timestamp("2017-07-01"), "end": pd.Timestamp("2020-01-01")},
}
FREQ = {"M15": "15min", "H1": "1h", "H4": "4h", "D1": "1D"}
CODE = ["tools/research/round8.py", "tools/smc_research.py", "tools/strategy_research.py", "tools/range_research.py",
        "tools/mtf_entry_research.py", "tools/gold_research.py", "tools/research/data.py",
        "reports/ROUND8_PREREG_2026-12-09.md"]


# ---------- adapter ----------
def m5(sym: str) -> pd.DataFrame:
    """Real M5 bars, broker clock, naive, with tick volume and the raw recorded spread (zeros kept)."""
    p = D.path_of(sym, "M5")
    man = json.load(open(p.replace(".parquet", ".manifest.json"), encoding="utf-8"))
    if man.get("provenance") != "MT5_TERMINAL_REAL" or man.get("synthetic"):
        raise ValueError(f"{sym}: not real MT5 bars")
    df = pd.read_parquet(p, columns=["time", "open", "high", "low", "close", "tick_volume", "spread"])
    df["time"] = pd.to_datetime(df["time"], utc=True)
    df = df.set_index("time").sort_index()
    df = df[~df.index.duplicated(keep="last")]
    df.index = D.broker_clock(df.index)
    return df.rename(columns={"tick_volume": "volume"})


def _frame(b: pd.DataFrame) -> pd.DataFrame:
    return b.rename_axis("time").reset_index()[["time", "open", "high", "low", "close", "volume", "spread"]]


def blob(sym: str, end: pd.Timestamp) -> Dict:
    """strategy_research.fetch's per-symbol blob from real bars before `end` (closed bars only)."""
    b = m5(sym)
    b = b[b.index < end]
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum", "spread": "first"}
    frames = {"M5": _frame(b)}
    for tf, rule in FREQ.items():
        frames[tf] = _frame(b.resample(rule, label="left", closed="left").agg(agg).dropna(subset=["open"]))
    sp = D.spec(sym)
    info = {"point": sp["point"], "digits": sp["digits"], "trade_contract_size": sp["contract"],
            "volume_min": sp["volume_min"], "trade_tick_value": sp["money_per_price_lot"] * sp["point"],
            "trade_tick_size": sp["point"], "swap_long": sp["swap_long"], "swap_short": sp["swap_short"],
            "swap_mode": sp["swap_mode"], "swap_rollover3days": sp["rollover3days"], "currency_profit": "USD",
            "spread": sp["spread_points"]}
    return {"symbol": sp.get("broker", sym), "info": info, "frames": frames}


def _setups(name: str, cell: Dict):
    info, P, slip, weekends, _ = mtf.frames(name, blob(name, cell["end"]))
    _, A, cands = smc.build(P, cell["style"], mtf.GROUP.get(name, "forex"), info, slip, weekends)
    return info, A, cands


# ---------- one cell, smc_research's own code ----------
def run_cell(cell: Dict) -> Dict:
    """Per-trade R at 1x (smc.run_cfg) plus the same trades at 1.5x spread, pooled across the cell's symbols."""
    raws = []
    for name in cell["symbols"]:
        info, A, cands = _setups(name, cell)
        memo: Dict = {}
        raw, _ = smc.run_cfg(A, cands, cell["flt"], "E1", cell["mode"], memo, info)
        # the same entries at 1.5x spread: run_cfg's own loop and busy rule, smc.walk_partial with m=1.5
        r1, r15, busy = [], [], -1
        for cd in cands:
            if cd["i"] < busy or not all(cd["flags"][f] for f in cell["flt"]):
                continue
            w = smc.outcome(A, cd, "E1", cell["mode"], "strategy", memo)
            if w is None:
                continue
            f = smc.fill(A, cd, "E1")
            w15 = smc.walk_partial(A, f[0], cd["side"], f[2], smc.resolve(cell["mode"], cd), 1.5, f[1])
            r1.append(w[0])
            r15.append(w15[0] if w15 else np.nan)
            busy = w[1]
        assert np.allclose(r1, raw["strategy"]), "1.5x loop diverged from smc.run_cfg"
        raw["strategy_15"] = r15
        raws.append(raw)
    pooled = smc.sr.pool(raws)
    t = pd.DatetimeIndex(pooled["time"])
    keep = (t >= cell["start"]) & (t < cell["end"])
    return {k: [v for v, m in zip(vals, keep) if m] for k, vals in pooled.items()}


def verdict_a(raw: Dict) -> Dict:
    r, r15 = pd.Series(raw["strategy"], dtype=float), pd.Series(raw["strategy_15"], dtype=float).dropna()
    t = pd.DatetimeIndex(raw["time"])
    yrs = pd.Series(r.to_numpy(), index=t).groupby(t.year).sum()
    pos, neg = r[r > 0].sum(), -r[r < 0].sum()
    res = {
        "n": len(r), "exp_r": round(float(r.mean()), 3), "t_1x": round(tstat(r), 2),
        "exp_r_15x": round(float(r15.mean()), 3), "t_15x": round(tstat(r15), 2),
        "pf": round(float(pos / neg), 2) if neg > 0 else None,
        "years": {int(k): round(float(v), 2) for k, v in yrs.items()}, "years_pos": f"{int((yrs > 0).sum())}/{len(yrs)}",
        "flipped_exp_r": round(float(np.mean(raw["flipped"])), 3),
        "always_long_exp_r": round(float(np.mean(raw["always_long"])), 3),
        "win_rate": round(float((r > 0).mean()), 3),
    }
    gate = {
        "1_t_1x_and_15x": res["exp_r"] > 0 and res["t_1x"] >= 2.0 and res["t_15x"] >= 2.0,
        "2_pf_1.2": (res["pf"] or 0) > 1.2,
        "3_years_60pct": float((yrs > 0).mean()) >= 0.6,
        "4_trades_30": res["n"] >= 30,
        "5_beats_benchmarks": res["exp_r"] > res["flipped_exp_r"] and res["exp_r"] > res["always_long_exp_r"],
    }
    res["gate"], res["verdict"] = gate, "PASS" if all(gate.values()) else "FAIL"
    return res


# ---------- freeze / run ----------
def _hashes() -> Dict[str, Dict[str, str]]:
    syms = sorted({s for c in CELLS.values() for s in c["symbols"]})
    return {"code": {p: _sha(os.path.join(REPO, p)) for p in CODE},
            "bars": {s: _sha(D.path_of(s, "M5")) for s in syms}}


def freeze() -> int:
    if os.path.exists(FREEZE):
        print(f"already frozen: {FREEZE}")
        return 1
    doc = {"frozen_utc": datetime.now(timezone.utc).isoformat(), "prereg": "reports/ROUND8_PREREG_2026-12-09.md",
           "data_root": D.DATA_ROOT, "sha256": _hashes(), "acceptance": "the prereg gate, per cell; nothing selected"}
    os.makedirs(os.path.dirname(FREEZE), exist_ok=True)
    json.dump(doc, open(FREEZE, "w", encoding="utf-8"), indent=1)
    print(f"frozen: {FREEZE}")
    return 0


def selftest() -> int:
    """Mechanics only, no returns: the adapter's M5->H1 equals an M1-built H1 on the same feed, bars stop at the
    window end, and the setup count per symbol inside each window."""
    agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
    a = m5("EURUSD").loc["2026-06"].resample("1h").agg(agg).dropna()
    b = D.bars("EURUSD", "M1", full=True).loc["2026-06"].resample("1h").agg(agg).dropna()
    j = a.join(b, rsuffix="_m1", how="inner")
    assert len(j) > 400 and all((abs(j[c] - j[c + "_m1"]) < 1e-9).all() for c in agg), "M5->H1 != M1->H1"
    for key, cell in CELLS.items():
        for name in cell["symbols"]:
            assert blob(name, cell["end"])["frames"]["M5"]["time"].max() < cell["end"]
            _, _, cands = _setups(name, cell)
            ts = pd.DatetimeIndex([c["t"] for c in cands])
            inw = ts[(ts >= cell["start"]) & (ts < cell["end"])]
            print(key, name, "setups in window", len(inw), "first", inw.min(), "last", inw.max())
    print("selftest ok")
    return 0


def main(argv: List[str]) -> int:
    if os.path.normcase(D.DATA_ROOT) != os.path.normcase(DATA_ROOT):
        print(f"set HM_MARKET_DATA={DATA_ROOT}; got {D.DATA_ROOT}")
        return 2
    if "--selftest" in argv:
        return selftest()
    if "--freeze" in argv:
        return freeze()
    if not os.path.exists(FREEZE) or json.load(open(FREEZE, encoding="utf-8"))["sha256"] != _hashes():
        print("refusing to run: no freeze, or the code/prereg/data changed since the freeze")
        return 2
    out = {}
    os.makedirs(OUT, exist_ok=True)
    for key, cell in CELLS.items():
        raw = run_cell(cell)
        pd.DataFrame(raw).to_csv(os.path.join(OUT, f"{key}_trades.csv"), index=False)
        out[key] = verdict_a(raw)
    json.dump({"run_utc": datetime.now(timezone.utc).isoformat(), "freeze": FREEZE, **out},
              open(os.path.join(OUT, "round8.json"), "w", encoding="utf-8"), indent=1, default=str)
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
