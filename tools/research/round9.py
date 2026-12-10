"""Round 9: BTC US-session intraday momentum (pre-registered: reports/ROUND9_PREREG_2026-12-11.md).

    python tools/research/round9.py --selftest   # rule mechanics on a hand-built bar set (not market data)
    python tools/research/round9.py --freeze     # hash code + prereg + data, once
    python tools/research/round9.py              # run once against the freeze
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
sys.path[:0] = [REPO, os.path.join(REPO, "tools")]
from research.data import bars, path_of, spec  # noqa: E402
from research.stats import deflated_sharpe, tstat  # noqa: E402

SYM = "BTCUSD"
PREREG = os.path.join(REPO, "reports", "ROUND9_PREREG_2026-12-11.md")
FREEZE = os.path.join(REPO, "research_out", "prereg", "FREEZE_2026-12-11_round9.json")
OUT = os.path.join(REPO, "research_out", "round9")
ETF = pd.Timestamp("2024-01-11")


def trades(b: pd.DataFrame, point: float, variant: bool = False) -> pd.DataFrame:
    """One row per New York weekday: side, gross/cost/net bps of the 15:30-16:00 trade."""
    b = b.copy()
    b.index = b.index - pd.Timedelta(hours=7)  # broker clock = New York + 7 h
    b = b[b.index.dayofweek < 5]
    hm = b.index.strftime("%H:%M")

    def at(t: str, col: str) -> pd.Series:
        s = b.loc[hm == t, col]
        return pd.Series(s.to_numpy(float), index=s.index.normalize())

    d = pd.DataFrame({"o930": at("09:30", "open"), "c955": at("09:55", "close"), "o1530": at("15:30", "open"),
                      "s1530": at("15:30", "spread"), "c1555": at("15:55", "close")}).dropna()
    if variant:
        prev = d["c1555"].reindex(d.index - pd.offsets.BDay(1)).to_numpy()
        d["r1"] = d["c955"] / prev - 1.0
        d = d.dropna(subset=["r1"])
    else:
        d["r1"] = d["c955"] / d["o930"] - 1.0
    d["side"] = np.sign(d["r1"])
    d = d[d["side"] != 0]
    d["gross"] = d["side"] * (d["c1555"] / d["o1530"] - 1.0) * 1e4
    d["cost"] = d["s1530"] * point / d["o1530"] * 1e4
    d["net"] = d["gross"] - d["cost"]
    d["net15"] = d["gross"] - 1.5 * d["cost"]
    return d


def summary(d: pd.DataFrame) -> Dict:
    return {"n": int(len(d)), "gross": round(float(d["gross"].mean()), 3), "cost": round(float(d["cost"].mean()), 3),
            "net": round(float(d["net"].mean()), 3), "t_net": round(tstat(d["net"]), 2),
            "net15": round(float(d["net15"].mean()), 3), "t_gross": round(tstat(d["gross"]), 2)}


def judge(p: pd.DataFrame, v: pd.DataFrame) -> Dict:
    conf, pre = p[p.index >= ETF], p[p.index < ETF]
    sharpe = lambda x: float(x.mean() / x.std()) if x.std() > 0 else 0.0
    trials = [sharpe(conf["net"]), sharpe(v[v.index >= ETF]["net"])]
    years = p.groupby(p.index.year)["net"].agg(["size", "mean"])
    counted = years[years["size"] >= 100]
    gates = {
        "1_conf_net": bool(conf["net"].mean() > 0 and conf["net15"].mean() > 0 and tstat(conf["net"]) >= 2.0),
        "2_pre_gross_positive": bool(pre["gross"].mean() > 0),
        "3_gross_2x_cost": bool(conf["gross"].mean() >= 2.0 * conf["cost"].mean()),
        "4_years": bool(len(counted) and (counted["mean"] > 0).mean() >= 0.6),
        "5_dsr": bool(deflated_sharpe(conf["net"], trials) >= 0.95),
    }
    return {"gates": gates, "verdict": "ACCEPT" if all(gates.values()) else "REJECT",
            "dsr": round(float(deflated_sharpe(conf["net"], trials)), 4),
            "years": {int(y): {"n": int(r["size"]), "net": round(float(r["mean"]), 3)} for y, r in years.iterrows()}}


def _hashes() -> Dict[str, str]:
    out = {}
    for p in (os.path.abspath(__file__), PREREG, path_of(SYM, "M5", True)):
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        out[os.path.basename(p)] = h.hexdigest()
    return out


def freeze() -> int:
    if os.path.exists(FREEZE):
        print(f"already frozen: {FREEZE}")
        return 1
    os.makedirs(os.path.dirname(FREEZE), exist_ok=True)
    json.dump({"frozen_utc": datetime.now(timezone.utc).isoformat(), "prereg": PREREG, "sha256": _hashes()},
              open(FREEZE, "w", encoding="utf-8"), indent=1)
    print(f"frozen: {FREEZE}")
    return 0


def selftest() -> int:
    """A hand-built week of M5 bars (broker clock) with a known first and last half-hour."""
    days = pd.bdate_range("2025-03-03", periods=3)  # New York dates
    rows = []
    for i, day in enumerate(days):
        up = i != 1  # day 2 falls in the first half-hour
        for t in pd.date_range(day, periods=288, freq="5min"):
            hm = t.strftime("%H:%M")
            px = 100.0
            if "09:30" <= hm < "10:00":
                px = 100.0 + (1 if up else -1) * (int(hm[3:]) - 25) / 5.0
            elif hm >= "10:00":
                px = 101.0 if up else 99.0
            if "15:30" <= hm < "16:00":
                px += (1 if up else -1) * (int(hm[3:]) - 25) / 10.0  # continues the morning's direction
            rows.append({"time": t + pd.Timedelta(hours=7), "open": px, "close": px + (0.1 if up else -0.1),
                         "spread": 10.0})
    b = pd.DataFrame(rows).set_index("time")
    d = trades(b, point=0.01)
    assert len(d) == 3 and list(d["side"]) == [1.0, -1.0, 1.0], d
    assert (d["gross"] > 0).all() and (d["cost"] > 0).all(), d
    assert abs(d["cost"].iloc[0] - 10 * 0.01 / d["o1530"].iloc[0] * 1e4) < 1e-9
    v = trades(b, point=0.01, variant=True)
    assert len(v) == 2  # the first day has no previous weekday close
    print("selftest ok")
    return 0


def main(argv: List[str]) -> int:
    if "--selftest" in argv:
        return selftest()
    if "--freeze" in argv:
        return freeze()
    if not os.path.exists(FREEZE) or json.load(open(FREEZE, encoding="utf-8"))["sha256"] != _hashes():
        print("refusing to run: no freeze, or the code/prereg/data changed since the freeze")
        return 2
    b = bars(SYM, "M5", full=True)
    point = float(spec(SYM)["point"])
    p, v = trades(b, point), trades(b, point, variant=True)
    res = {"primary": {"all": summary(p), "pre_etf": summary(p[p.index < ETF]), "confirmation": summary(p[p.index >= ETF])},
           "variant": {"all": summary(v), "pre_etf": summary(v[v.index < ETF]), "confirmation": summary(v[v.index >= ETF])},
           "judge": judge(p, v), "first_day": str(p.index.min().date()), "last_day": str(p.index.max().date())}
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, "round9.json"), "w", encoding="utf-8"), indent=1)
    p.to_csv(os.path.join(OUT, "trades_primary.csv"))
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
