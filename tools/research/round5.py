"""Research round 5 (reports/ROUND5_PREREG_2026-12-03.md): T1 noise-band intraday momentum on the index book,
T2 the same rule on gold, T3 gold PM-fix short. One fixed rule each; nothing is selected.

    python -m tools.research.round5 --freeze   -> research_out/prereg/FREEZE_2026-12-03d.json (before the first run)
    python -m tools.research.round5            -> <OUT>/round5.json + a printed table (refuses if the freeze is
                                                  missing or the code/prereg changed since)
Set HM_MARKET_DATA=D:\\HM_V5.0\\market_traded (the prereg's data root) for both.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from typing import Callable, Dict

import numpy as np
import pandas as pd

from tools.research import data as D, replay as R
from tools.research.round3 import _sha, true_res_from
from tools.research.stats import HOLDOUT_START, deflated_sharpe, stats

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.environ.get("HM_RESEARCH_OUT5", r"D:\HM_V5.0\research_out\round5")
FREEZE = os.path.join(REPO, "research_out", "prereg", "FREEZE_2026-12-03d.json")
DATA_ROOT = r"D:\HM_V5.0\market_traded"
NY, LON = "America/New_York", "Europe/London"
# symbol -> (session timezone, open minute, close minute)
INDEX_SESSIONS = {"US500": (NY, 570, 960), "NAS100": (NY, 570, 960), "US30": (NY, 570, 960),
                  "GER40": (LON, 480, 990), "UK100": (LON, 480, 990)}
GOLD_SESSION = (NY, 500, 810)                              # 08:20-13:30 New York
LOOKBACK, BAR_MIN, MIN_BREADTH = 14, 5, 4
FIX_ENTRY, FIX_EXIT = 895, 910                             # 14:55 / 15:10 London
CODE = ["tools/research/round5.py", "tools/research/round3.py", "tools/research/replay.py", "tools/research/data.py",
        "tools/research/stats.py", "reports/ROUND5_PREREG_2026-12-03.md", "reports/DATA_VALIDATION_2026-12-02.md"]


# ── rule logic (pure: tested in tests/test_research_round5.py) ─────────────────────────────
def local_clock(idx: pd.DatetimeIndex, tz: str) -> pd.DatetimeIndex:
    """Broker-clock bar times (New York + 7 h, naive) as naive local times in `tz`."""
    ny = idx - pd.Timedelta(hours=7)
    if tz == NY:
        return ny
    return ny.tz_localize(NY, ambiguous="NaT", nonexistent="NaT").tz_convert(tz).tz_localize(None)


def noise_trades(df: pd.DataFrame, tz: str, open_m: int, close_m: int) -> list:
    """(entry_bar, exit_bar, side, nan) for the noise-band rule; see the prereg for the definition."""
    loc = local_clock(df.index, tz)
    lm = (loc.hour * 60 + loc.minute).to_numpy(float)
    pos = np.nonzero((lm >= open_m) & (lm < close_m) & (loc.weekday.to_numpy(float) < 5))[0]
    s = pd.DataFrame({"pos": pos, "day": loc[pos].normalize(), "m": lm[pos].astype(int),
                      "o": df["open"].to_numpy(float)[pos], "c": df["close"].to_numpy(float)[pos]})
    first = s.groupby("day")["m"].first()
    s = s[s["day"].isin(first.index[first == open_m])]     # a session whose first bar is missing is skipped
    g = s.groupby("day")
    s = s.join(g["o"].first().rename("O"), on="day").join(g["c"].last().shift(1).rename("PC"), on="day")
    s["move"] = (s["c"] / s["O"] - 1.0).abs()
    sig = s.pivot(index="day", columns="m", values="move").rolling(LOOKBACK, min_periods=LOOKBACK).mean().shift(1)
    s = s.join(sig.stack().rename("sig"), on=["day", "m"])
    ub = np.maximum(s["O"], s["PC"]) * (1.0 + s["sig"])
    lb = np.minimum(s["O"], s["PC"]) * (1.0 - s["sig"])
    s["want"] = np.where(s["c"] > ub, 1, np.where(s["c"] < lb, -1, 0))   # NaN bands compare False -> flat
    s["tc"] = s["m"] + BAR_MIN                                            # the bar's close time
    out, n = [], len(df)
    for _, d in s.groupby("day"):
        last, held, e = int(d["pos"].iloc[-1]), 0, -1
        dec = d[(d["tc"] % 30 == 0) & (d["tc"] >= open_m + 30) & (d["tc"] < close_m)]
        for pk, w in zip(dec["pos"].to_numpy(), dec["want"].to_numpy()):
            if w != held:
                if held:
                    out.append((e, int(pk) + 1, held, np.nan))
                held, e = int(w), int(pk) + 1
        if held and e < last + 1 < n:
            out.append((e, last + 1, held, np.nan))                        # flat at the session close
    return out


def pm_fix_trades(idx: pd.DatetimeIndex) -> list:
    """Short from the open of the 14:55 London bar to the open of the 15:10 London bar, weekdays."""
    loc = local_clock(idx, LON)
    lm = (loc.hour * 60 + loc.minute).to_numpy(float)
    step = (FIX_EXIT - FIX_ENTRY) // BAR_MIN
    es = np.nonzero((lm == FIX_ENTRY) & (loc.weekday.to_numpy(float) < 5))[0]
    return [(int(e), int(e) + step, -1, np.nan) for e in es if e + step < len(idx) and lm[e + step] == FIX_EXIT]


# ── studies ───────────────────────────────────────────────────────────────────────────
def _book(sym: str, trades_of: Callable[[pd.DataFrame], list], start: pd.Timestamp) -> dict:
    m = D.bars(sym)
    m = m[m.index >= start]
    B = R.Bars(sym, m)
    recs = R.run_trades(B, trades_of(m))
    print(f"{sym}: {len(recs)} trades", flush=True)
    return {"r1": R.book(B, recs, 1.0), "r15": R.book(B, recs, 1.5), "n_trades": len(recs)}


def t1_noise_indices(start: Dict[str, pd.Timestamp]) -> dict:
    per = {s: _book(s, lambda m, a=a: noise_trades(m, *a), start[s]) for s, a in INDEX_SESSIONS.items()}
    sums = {s: float(v["r1"][v["r1"].index < HOLDOUT_START].sum() * 100) for s, v in per.items()}
    out = {k: pd.DataFrame({s: v[k] for s, v in per.items()}).fillna(0.0).mean(axis=1) for k in ("r1", "r15")}
    return {**out, "n_trades": sum(v["n_trades"] for v in per.values()),
            "symbols_positive": int(sum(v > 0 for v in sums.values())), "oos_sum_pct": {s: round(v, 2) for s, v in sums.items()}}


def judge(books: Dict[str, dict]) -> list:
    oos = lambda s: s[s.index < HOLDOUT_START]
    trial_sh = [float(oos(b["r1"]).mean() / oos(b["r1"]).std()) if oos(b["r1"]).std() > 0 else 0.0
                for b in books.values()]
    rows = []
    for n, b in books.items():
        s1, s15 = stats(b["r1"]), stats(b["r15"])
        dsr = deflated_sharpe(oos(b["r1"]).to_numpy(), trial_sh) if s1["ok"] else 0.0
        breadth = b.get("symbols_positive")
        ok = (s1["t"] >= 2 and s15["t"] >= 2 and dsr > 0.95 and s1["ypct"] >= 0.6 and s1["ho"] > 0
              and (breadth is None or breadth >= MIN_BREADTH))
        rows.append({"name": n, "trades": b["n_trades"], "ann": s1["ann"], "sh": s1["sh"], "t": s1["t"],
                     "t15": s15["t"], "yrs": s1["yrs"], "ho": s1["ho"], "mdd": s1["mdd"], "dsr": round(dsr, 3),
                     "symbols_positive": breadth, "PASS": bool(ok)})
    return rows


def _code_hashes() -> Dict[str, str]:
    return {p: _sha(os.path.join(REPO, p)) for p in CODE}


def main(argv) -> int:
    if os.path.normcase(D.DATA_ROOT) != os.path.normcase(DATA_ROOT):
        print(f"set HM_MARKET_DATA={DATA_ROOT} (the prereg's data root); got {D.DATA_ROOT}")
        return 2
    if "--freeze" in argv:
        if os.path.exists(FREEZE):
            print(f"already frozen: {FREEZE}")
            return 1
        doc = {"frozen_utc": datetime.now(timezone.utc).isoformat(), "prereg": "reports/ROUND5_PREREG_2026-12-03.md",
               "data_root": D.DATA_ROOT, "code_sha256": _code_hashes(),
               "data_sha256": {s: _sha(D.path_of(s, "M5")) for s in [*INDEX_SESSIONS, "XAUUSD"]},
               "acceptance": "the gate in the prereg; 3 configs; nothing selected"}
        os.makedirs(os.path.dirname(FREEZE), exist_ok=True)
        json.dump(doc, open(FREEZE, "w", encoding="utf-8"), indent=1)
        print(f"frozen: {FREEZE}")
        return 0
    if not os.path.exists(FREEZE) or json.load(open(FREEZE, encoding="utf-8"))["code_sha256"] != _code_hashes():
        print("refusing to run: no freeze, or the code/prereg changed since the freeze")
        return 2
    start = true_res_from()
    books = {"T1_noise_indices": t1_noise_indices(start),
             "T2_noise_gold": _book("XAUUSD", lambda m: noise_trades(m, *GOLD_SESSION), start["XAUUSD"]),
             "T3_gold_pm_fix": _book("XAUUSD", lambda m: pm_fix_trades(m.index), start["XAUUSD"])}
    rows = judge(books)
    os.makedirs(OUT, exist_ok=True)
    for n, b in books.items():
        pd.DataFrame({k: b[k] for k in ("r1", "r15")}).to_parquet(os.path.join(OUT, f"{n}.parquet"))
    json.dump({"run_utc": datetime.now(timezone.utc).isoformat(), "freeze": FREEZE, "verdict": rows,
               "t1_oos_sum_pct": books["T1_noise_indices"]["oos_sum_pct"]},
              open(os.path.join(OUT, "round5.json"), "w", encoding="utf-8"), indent=1, default=str)
    print(pd.DataFrame(rows).to_string(index=False))
    print("T1 per symbol, % before the holdout:", books["T1_noise_indices"]["oos_sum_pct"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
