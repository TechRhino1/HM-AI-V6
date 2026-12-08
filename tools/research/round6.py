"""Research round 6 (reports/ROUND6_PREREG_2026-12-08.md): Gotobi USDJPY pre-fix drift (Bessho, Sugimoto &
Suzuki 2023, rule H1). One fixed rule; nothing is selected.

    python -m tools.research.round6 --freeze   -> research_out/prereg/FREEZE_2026-12-08.json (before the first run)
    python -m tools.research.round6            -> <OUT>/round6.json + a printed verdict
Set HM_MARKET_DATA=D:\\HM_V5.0\\market_traded for both.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Dict

import numpy as np
import pandas as pd

from tools.research import data as D, replay as R
from tools.research.stats import HOLDOUT_START, deflated_sharpe, tstat

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.environ.get("HM_RESEARCH_OUT6", r"D:\HM_V5.0\research_out\round6")
FREEZE = os.path.join(REPO, "research_out", "prereg", "FREEZE_2026-12-08.json")
DATA_ROOT = r"D:\HM_V5.0\market_traded"
SYM = "USDJPY"
START, PAPER = pd.Timestamp("2015-01-01"), (pd.Timestamp("2018-01-01"), pd.Timestamp("2021-01-01"))
POST_PUB = pd.Timestamp("2023-02-01")
MAX_GAP = pd.Timedelta(minutes=10)          # a fill bar further than this from its target time = no trade
LOT_NOTIONAL, RISK_CAP = 1000.0, 0.025 * 458.0
CODE = ["tools/research/round6.py", "tools/research/replay.py", "tools/research/data.py",
        "tools/research/stats.py", "reports/ROUND6_PREREG_2026-12-08.md"]
JST = "Asia/Tokyo"


def is_gotobi(d: date) -> bool:
    """Tue-Fri Tokyo date that is a gotobi day (day % 5 == 0), or the Friday before a weekend gotobi."""
    if d.weekday() not in (1, 2, 3, 4):
        return False
    if d.day % 5 == 0:
        return True
    return d.weekday() == 4 and any((d + timedelta(days=k)).day % 5 == 0 for k in (1, 2))


def _broker(ts_jst: pd.Timestamp) -> pd.Timestamp:
    return (ts_jst.tz_convert("America/New_York") + pd.Timedelta(hours=7)).tz_localize(None)


def trades(B: R.Bars) -> tuple:
    """(e, x, side, stop) tuples for every gotobi day with bars near both fill times; plus the skip count."""
    days = pd.date_range(max(START, B.idx[0]).date(), B.idx[-1].date(), freq="D")
    out, skipped = [], 0
    for d in days:
        if not is_gotobi(d.date()):
            continue
        t_in = _broker(pd.Timestamp(f"{d.date()} 03:00", tz=JST))
        t_out = _broker(pd.Timestamp(f"{d.date()} 09:55", tz=JST))
        e, x = (int(np.searchsorted(B.idx, t)) for t in (t_in, t_out))
        if x >= len(B.idx) or B.idx[e] - t_in > MAX_GAP or B.idx[x] - t_out > MAX_GAP or x <= e:
            skipped += 1
            continue
        out.append((e, x, 1, np.nan))
    return out, skipped


def _oop(r: pd.Series) -> pd.Series:
    """Out-of-paper sample: START .. holdout, without the paper's 2018-2020 window."""
    return r[(r.index >= START) & (r.index < HOLDOUT_START) & ~((r.index >= PAPER[0]) & (r.index < PAPER[1]))]


def run() -> Dict:
    B = R.Bars(SYM, D.bars(SYM, "M1", full=True))
    tr, skipped = trades(B)
    recs = R.run_trades(B, tr)
    r1, r15 = R.book(B, recs, 1.0), R.book(B, recs, 1.5)
    tdf = R.trade_returns(B, recs)
    tdf["gross"] = (tdf["exit_px"] / tdf["entry_px"] - 1.0) * tdf["side"]
    tdf["cost"] = tdf["gross"] - tdf["net"]
    ent = pd.DatetimeIndex(tdf["entry"]).normalize()
    oop_t = tdf[(ent >= START) & (ent < HOLDOUT_START) & ~((ent >= PAPER[0]) & (ent < PAPER[1]))]
    o1, o15 = _oop(r1), _oop(r15)
    yrs = o1.groupby(o1.index.year).sum()
    sh = float(o1.mean() / o1.std() * np.sqrt(252)) if o1.std() > 0 else 0.0
    res = {
        "trades_total": len(recs), "skipped_no_bars": skipped, "trades_oop": len(oop_t),
        "t_oop_1x": round(tstat(o1), 2), "t_oop_15x": round(tstat(o15), 2),
        "ann_oop_pct": round(float(o1.mean() * 252 * 100), 2), "sharpe_oop": round(sh, 2),
        "gross_bp_per_trade": round(float(oop_t["gross"].mean() * 1e4), 2),
        "cost_bp_per_trade": round(float(oop_t["cost"].mean() * 1e4), 2),
        "net_bp_per_trade": round(float(oop_t["net"].mean() * 1e4), 2),
        "years": {int(k): round(float(v * 100), 2) for k, v in yrs.items()},
        "years_pos": f"{int((yrs > 0).sum())}/{len(yrs)}",
        "post_pub_pct": round(float(r1[(r1.index >= POST_PUB) & (r1.index < HOLDOUT_START)].sum() * 100), 2),
        "holdout_pct": round(float(r1[r1.index >= HOLDOUT_START].sum() * 100), 2),
        "paper_window_pct": round(float(r1[(r1.index >= PAPER[0]) & (r1.index < PAPER[1])].sum() * 100), 2),
        "dsr": round(deflated_sharpe(o1, [o1.mean() / o1.std()]), 3),
        "worst_trade_usd_001lot": round(float(tdf["net"].min() * LOT_NOTIONAL), 2),
        "trades_over_risk_cap": int((tdf["net"] * LOT_NOTIONAL < -RISK_CAP).sum()),
    }
    gate = {
        "1_t_1x_and_15x": res["t_oop_1x"] >= 2.0 and res["t_oop_15x"] >= 2.0,
        "2_gross_3x_cost": res["gross_bp_per_trade"] >= 3.0 * res["cost_bp_per_trade"],
        "3_years_60pct": float((yrs > 0).mean()) >= 0.6,
        "4_post_pub_pos": res["post_pub_pct"] > 0,
        "5_holdout_pos": res["holdout_pct"] > 0,
        "6_dsr": res["dsr"] > 0.95,
        "7_trades_30": res["trades_oop"] >= 30,
    }
    res["gate"], res["verdict"] = gate, "PASS" if all(gate.values()) else "FAIL"
    return {"res": res, "r1": r1, "r15": r15, "trades": tdf}


def _sha(p: str) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _code_hashes() -> Dict[str, str]:
    return {p: _sha(os.path.join(REPO, p)) for p in CODE}


def freeze() -> int:
    if os.path.exists(FREEZE):
        print(f"already frozen: {FREEZE}")
        return 1
    doc = {"frozen_utc": datetime.now(timezone.utc).isoformat(), "prereg": "reports/ROUND6_PREREG_2026-12-08.md",
           "data_root": D.DATA_ROOT, "code_sha256": _code_hashes(),
           "data_sha256": {SYM: _sha(D.path_of(SYM, "M1", full=True))},
           "acceptance": "the gate in the prereg; 1 config; nothing selected"}
    os.makedirs(os.path.dirname(FREEZE), exist_ok=True)
    json.dump(doc, open(FREEZE, "w", encoding="utf-8"), indent=1)
    print(f"frozen: {FREEZE}")
    return 0


def main(argv) -> int:
    if os.path.normcase(D.DATA_ROOT) != os.path.normcase(DATA_ROOT):
        print(f"set HM_MARKET_DATA={DATA_ROOT} (the prereg's data root); got {D.DATA_ROOT}")
        return 2
    if "--freeze" in argv:
        return freeze()
    if not os.path.exists(FREEZE) or json.load(open(FREEZE, encoding="utf-8"))["code_sha256"] != _code_hashes():
        print("refusing to run: no freeze, or the code/prereg changed since the freeze")
        return 2
    out = run()
    os.makedirs(OUT, exist_ok=True)
    pd.DataFrame({"r1": out["r1"], "r15": out["r15"]}).to_parquet(os.path.join(OUT, "gotobi_daily.parquet"))
    out["trades"].to_csv(os.path.join(OUT, "gotobi_trades.csv"), index=False)
    json.dump({"run_utc": datetime.now(timezone.utc).isoformat(), "freeze": FREEZE, **out["res"]},
              open(os.path.join(OUT, "round6.json"), "w", encoding="utf-8"), indent=1, default=str)
    print(json.dumps(out["res"], indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
