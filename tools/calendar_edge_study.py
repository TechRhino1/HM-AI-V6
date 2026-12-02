"""Calendar / flow edges (reports/CALENDAR_EDGES_PREREG_2026-12-01.md): R-ECB, R-TOM, R-GOLDASIA.

Real XM bars only; cost and swap model of tools/strategy_lab.

    python tools/calendar_edge_study.py
"""
from __future__ import annotations

import json
import math
import os
import sys
from typing import Dict

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from tools import strategy_lab as lab  # noqa: E402
from tools.carry_trend_study import d1_files, load_d1  # noqa: E402
from tools.fresh_universe_test import pip_of, snapshot_specs  # noqa: E402

RESULTS = os.path.join(REPO, "reports", "calendar_edges_results.json")
LAST_12M, SINCE = pd.Timestamp("2025-12-01"), pd.Timestamp("2019-01-01")
US = ("US30", "US100", "US500", "US2000", "US400", "USFANG")


def window_pos(b: pd.DataFrame, start: str, end: str, side: int) -> np.ndarray:
    """Held over weekday bars starting in [start, end) on the broker clock; net_daily holds pos[i] over bar i+1."""
    t = b.index.strftime("%H:%M")
    held = (t >= start) & (t < end) & (b.index.weekday < 5)
    return np.append(held[1:], False) * float(side)


def tom_pos(b: pd.DataFrame) -> np.ndarray:
    """Held over the last 4 and first 3 trading days of each month (decided at the previous bar's close)."""
    m = pd.Series(b.index.to_period("M"), index=b.index)
    first = m.groupby(m).cumcount() + 1
    last = m.groupby(m).cumcount(ascending=False) + 1
    held = ((first <= 3) | (last <= 4)).to_numpy()
    return np.append(held[1:], False).astype(float)


def doubled(b: pd.DataFrame, spec: Dict):
    """Spread and swap charges doubled (credits unchanged)."""
    sw = lambda s: min(s, 0.0) * 2 + max(s, 0.0)
    return b.assign(spread=b["spread"] * 2), dict(spec, swap_long=sw(spec["swap_long"]), swap_short=sw(spec["swap_short"]))


def verdict(x: pd.Series, x2: pd.Series, extra: Dict = None) -> Dict:
    yrs = x.groupby(x.index.year).sum()
    c = {"t>=2": bool(x.mean() > 0 and lab.tstat(x) >= 2.0), "years+>=60%": bool((yrs > 0).sum() >= 0.6 * len(yrs)),
         "last12m>0": bool(x[x.index >= LAST_12M].sum() > 0), "since2019>0": bool(x[x.index >= SINCE].sum() > 0),
         "2x_cost_t>=1": bool(lab.tstat(x2) >= 1.0), **(extra or {})}
    return {"ann_pct": round(float(x.mean()) * 252 * 100, 2), "t": round(lab.tstat(x), 2),
            "sharpe": round(float(x.mean() / x.std() * math.sqrt(252)), 2) if x.std() > 0 else 0.0,
            "t_2x_cost": round(lab.tstat(x2), 2), "years_positive": f"{int((yrs > 0).sum())}/{len(yrs)}",
            "last12m_pct": round(float(x[x.index >= LAST_12M].sum()) * 100, 2),
            "since2019_pct": round(float(x[x.index >= SINCE].sum()) * 100, 2),
            "by_year_pct": {int(k): round(float(v) * 100, 2) for k, v in yrs.items()}, "checks": c, "ACCEPT": all(c.values())}


def intraday(sym: str, start: str, end: str, side: int) -> Dict:
    from jarvis.data.symbol_registry import resolve
    spec = json.load(open(lab.SPECS, encoding="utf-8"))["symbols"][sym]
    b = lab.resample(lab.load_m5(sym, float(spec["point"])), "15min")
    pos, pip = window_pos(b, start, end, side), resolve(sym).pip_size
    b2, s2 = doubled(b, spec)
    return verdict(lab.net_daily(b, pos, spec, pip), lab.net_daily(b2, pos, s2, pip))


def tom() -> Dict:
    files = {n: p for n, (_, p) in d1_files().items() if "Cash" in n and not n.startswith(US)}
    specs = snapshot_specs(sorted(files))
    one, two, per = {}, {}, {}
    for n, path in sorted(files.items()):
        spec = specs[n]
        b = load_d1(path, float(spec["point"]))
        if (b.index[-1] - b.index[0]).days < 3 * 365.25:
            per[n] = "dropped: under 3 years"
            continue
        pos, pip = tom_pos(b), pip_of(spec)
        vol = b["close"].pct_change().rolling(126, min_periods=60).std().shift(1) * math.sqrt(252)
        net = lab.net_daily(b, pos, spec, pip)
        scale = (0.10 / vol).clip(upper=5.0).reindex(net.index).fillna(0.0)
        b2, s2 = doubled(b, spec)
        one[n], two[n] = net * scale, lab.net_daily(b2, pos, s2, pip) * scale
        per[n] = {"net_pct_unit": round(float(net.sum()) * 100, 2), "t": round(lab.tstat(net), 2),
                  "last12m_pct_unit": round(float(net[net.index >= LAST_12M].sum()) * 100, 2)}
    book = lambda d: pd.DataFrame(d).sort_index().mean(axis=1, skipna=True).fillna(0.0)
    traded = [n for n, p in per.items() if isinstance(p, dict)]
    pos_n = sum(per[n]["net_pct_unit"] > 0 for n in traded)
    out = verdict(book(one), book(two), {"symbols+>=55%": pos_n >= 0.55 * len(traded)})
    return out | {"symbols_positive": f"{pos_n}/{len(traded)}", "per_symbol": per}


def main() -> int:
    res = {"R-ECB": intraday("EURUSD", "09:00", "15:15", -1),
           "R-GOLDASIA": intraday("XAUUSD", "01:00", "10:00", 1),
           "R-TOM": tom()}
    for k, r in res.items():
        print(k, json.dumps({x: v for x, v in r.items() if x != "per_symbol"}, indent=1))
    for n, p in res["R-TOM"]["per_symbol"].items():
        print(f"  {n:15s} {p}")
    json.dump(res, open(RESULTS, "w", encoding="utf-8"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
