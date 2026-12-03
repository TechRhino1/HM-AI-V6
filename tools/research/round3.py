"""Research round 3 (reports/ROUND3_PREREG_2026-12-03.md): T1 pre-FOMC drift, T2 IBS on the fresh indices,
T3 month-end FX rebalancing. One fixed rule each; nothing is selected.

    python -m tools.research.round3 --freeze   -> research_out/prereg/FREEZE_2026-12-03c.json (before the first run)
    python -m tools.research.round3            -> <OUT>/round3.json + a printed table (refuses if the freeze is
                                                  missing or the code/prereg changed since)
Set HM_MARKET_DATA=D:\\HM_V5.0\\market_traded (the prereg's data root) for both.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from typing import Dict, List

import numpy as np
import pandas as pd

from tools.research import account as AC, baselines as BL, data as D, replay as R
from tools.research.stats import HOLDOUT_START, deflated_sharpe, stats

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.environ.get("HM_RESEARCH_OUT3", r"D:\HM_V5.0\research_out\round3")
FREEZE = os.path.join(REPO, "research_out", "prereg", "FREEZE_2026-12-03c.json")
PREREG = os.path.join(REPO, "reports", "ROUND3_PREREG_2026-12-03.md")
DATA_ROOT = r"D:\HM_V5.0\market_traded"
FRESH = ["AUS200CASH", "CHN50CASH", "EU50CASH", "FRA40CASH", "HK50CASH", "IT40CASH", "JP225CASH", "NETH25CASH",
         "SPAINCASH", "SWI20CASH", "US2000CASH", "CHINAHCASH", "SING30CASH"]
UNSCHEDULED_FOMC = {"2020-03-03", "2020-03-15"}
IBS_STOP = 0.02
EQUITY, RISK_CAP_PCT = 449.0, 3.5
CODE = ["tools/research/round3.py", "tools/research/replay.py", "tools/research/baselines.py",
        "tools/research/data.py", "tools/research/stats.py", "tools/research/account.py",
        "reports/ROUND3_PREREG_2026-12-03.md", "data/news_history_usd.json",
        "reports/DATA_VALIDATION_2026-12-02.md"]


# ── rule logic (pure: tested in tests/test_research_round3.py) ─────────────────────────────
def fomc_trades(idx: pd.DatetimeIndex, statements: List[pd.Timestamp]) -> list:
    """Long from the first bar at/after (statement - 24 h) to the first bar at/after (statement - 15 min)."""
    out = []
    for t in statements:
        e = int(idx.searchsorted(t - pd.Timedelta(hours=24)))
        x = int(idx.searchsorted(t - pd.Timedelta(minutes=15)))
        if e < x < len(idx):
            out.append((e, x, 1, np.nan))
    return out


def month_end_days(idx: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """The last broker day with bars of every COMPLETE calendar month (the file's final month is dropped)."""
    days = pd.DatetimeIndex(np.unique(idx.normalize()))
    days = days[days.weekday < 5]                          # a trading day is a weekday
    last = pd.Series(days, index=days).groupby(days.to_period("M")).max()
    return pd.DatetimeIndex(last.iloc[:-1])


def month_signal(day: pd.Timestamp, us_close: pd.Series) -> int:
    """Sign of US500 from the previous month's last close to the last close BEFORE `day` (known at entry)."""
    before = us_close[us_close.index < day]
    prev_month = before[before.index.to_period("M") < day.to_period("M")]
    this_month = before[before.index.to_period("M") == day.to_period("M")]
    if prev_month.empty or this_month.empty:
        return 0
    return int(np.sign(this_month.iloc[-1] / prev_month.iloc[-1] - 1.0))


def london_on_broker_clock(day: pd.Timestamp, hour: int) -> pd.Timestamp:
    t = pd.Timestamp(day.date()).tz_localize("Europe/London") + pd.Timedelta(hours=hour)
    return D.broker_clock(pd.DatetimeIndex([t.tz_convert("UTC")]))[0]


def month_end_trades(idx: pd.DatetimeIndex, us_close: pd.Series) -> list:
    out = []
    for day in month_end_days(idx):
        side = month_signal(day, us_close)
        e = int(idx.searchsorted(london_on_broker_clock(day, 12)))
        x = int(idx.searchsorted(london_on_broker_clock(day, 16)))
        if side and e < x < len(idx) and idx[e].normalize() == day:
            out.append((e, x, side, np.nan))
    return out


def true_res_from() -> Dict[str, pd.Timestamp]:
    """symbol -> first month of real M5 bars, from the M5 rows of reports/DATA_VALIDATION_2026-12-02.md."""
    out = {}
    with open(os.path.join(REPO, "reports", "DATA_VALIDATION_2026-12-02.md"), encoding="utf-8") as f:
        for line in f:
            c = [x.strip() for x in line.split("|")]
            if len(c) > 7 and c[2] == "M5" and re.fullmatch(r"\d{4}-\d{2}", c[6]):
                out[c[1]] = pd.Timestamp(c[6] + "-01")
    return out


# ── studies ───────────────────────────────────────────────────────────────────────────
def _series(B: R.Bars, recs: list) -> dict:
    return {"r1": R.book(B, recs, 1.0), "r15": R.book(B, recs, 1.5), "rs2": R.book(B, recs, 1.0, swap_mult=2.0),
            "trades": R.trade_returns(B, recs)}


def _mean(per: Dict[str, dict]) -> dict:
    return {k: pd.DataFrame({s: v[k] for s, v in per.items()}).fillna(0.0).mean(axis=1) for k in ("r1", "r15", "rs2")}


def _worst_trade_risk(sym: str, trades: pd.DataFrame) -> dict:
    sp = D.spec(sym)
    oos = trades[trades["exit"] < HOLDOUT_START]["net"]
    worst = float(-oos.min()) if len(oos) else 0.0
    return {"symbol": sym, "trades_oos": int(len(oos)), "worst_trade_pct": round(worst * 100, 3),
            "min_lot_loss_usd": round(AC.min_lot_risk(sp, sp["bid"], worst), 2),
            "equity_needed": round(AC.required_equity(sp, sp["bid"], worst, RISK_CAP_PCT), 0),
            "fits_449": AC.feasible(sp, sp["bid"], worst, EQUITY, RISK_CAP_PCT)}


def t1_prefomc() -> dict:
    ev = json.load(open(os.path.join(REPO, "data", "news_history_usd.json"), encoding="utf-8"))["events"]
    utc = [pd.Timestamp(e["utc_iso"]) for e in ev if e["event"] == "FOMC" and e["utc_iso"][:10] not in UNSCHEDULED_FOMC]
    m = D.bars("US500")
    B = R.Bars("US500", m)
    recs = R.run_trades(B, fomc_trades(m.index, list(D.broker_clock(pd.DatetimeIndex(utc)))))
    s = _series(B, recs)
    return {**{k: s[k] for k in ("r1", "r15", "rs2")}, "account": [_worst_trade_risk("US500", s["trades"])],
            "n_trades": len(recs)}


def t2_ibs_fresh() -> dict:
    start = true_res_from()
    per, account, sums = {}, [], {}
    for sym in FRESH:
        m = D.bars(sym)
        m = m[m.index >= start[sym]]
        B = R.Bars(sym, m)
        recs = BL.run_ibs(B, D.resample(m, "1D"), IBS_STOP)
        per[sym] = _series(B, recs)
        r1 = per[sym]["r1"]
        sums[sym] = round(float(r1[r1.index < HOLDOUT_START].sum() * 100), 2)
        sp = D.spec(sym)
        account.append({"symbol": sym, "trades": len(recs), "oos_sum_pct": sums[sym],
                        "min_lot_loss_usd": round(AC.min_lot_risk(sp, sp["bid"], IBS_STOP), 2),
                        "equity_needed": round(AC.required_equity(sp, sp["bid"], IBS_STOP, RISK_CAP_PCT), 0),
                        "fits_449": AC.feasible(sp, sp["bid"], IBS_STOP, EQUITY, RISK_CAP_PCT)})
        print(f"T2 {sym} done ({len(recs)} trades)", flush=True)
        del m, B
    return {**_mean(per), "account": account, "symbols_positive": int(sum(v > 0 for v in sums.values())),
            "n_trades": int(sum(a["trades"] for a in account))}


def t3_month_end_fx() -> dict:
    us_close = D.bars("US500", "D1")["close"]
    per, account = {}, []
    for sym in ("EURUSD", "GBPUSD"):
        m = D.bars(sym)
        B = R.Bars(sym, m)
        recs = R.run_trades(B, month_end_trades(m.index, us_close))
        per[sym] = _series(B, recs)
        account.append(_worst_trade_risk(sym, per[sym]["trades"]))
        del m, B
    return {**_mean(per), "account": account, "n_trades": int(sum(a["trades_oos"] for a in account))}


def judge(books: Dict[str, dict]) -> list:
    oos = lambda s: s[s.index < HOLDOUT_START]
    live = {n: b["r1"].loc[b["r1"].ne(0).idxmax():] if b["r1"].ne(0).any() else b["r1"] for n, b in books.items()}
    trial_sh = [float(oos(r).mean() / oos(r).std()) if oos(r).std() > 0 else 0.0 for r in live.values()]
    rows = []
    for n, b in books.items():
        st = live[n].index[0]
        s1, s15 = stats(b["r1"].loc[st:]), stats(b["r15"].loc[st:])
        dsr = deflated_sharpe(oos(live[n]).to_numpy(), trial_sh) if s1["ok"] else 0.0
        holds = n != "T3_month_end_fx"
        swap2 = (float(oos(b["rs2"].loc[st:]).mean()) > 0) if holds else None
        breadth = (b["symbols_positive"] >= 8) if n == "T2_ibs_fresh" else None
        ok = (s1["t"] >= 2 and s15["t"] >= 2 and dsr > 0.95 and s1["ypct"] >= 0.6 and s1["ho"] > 0
              and swap2 is not False and breadth is not False)
        rows.append({"name": n, "from": str(st.date()), "trades": b["n_trades"], "ann": s1["ann"], "sh": s1["sh"],
                     "t": s1["t"], "t15": s15["t"], "yrs": s1["yrs"], "ho": s1["ho"], "mdd": s1["mdd"],
                     "dsr": round(dsr, 3), "swap2_ok": swap2, "symbols_positive": b.get("symbols_positive"),
                     "PASS": bool(ok)})
    return rows


# ── freeze ────────────────────────────────────────────────────────────────────────────
def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _code_hashes() -> Dict[str, str]:
    return {p: _sha(os.path.join(REPO, p)) for p in CODE}


def freeze() -> int:
    if os.path.exists(FREEZE):
        print(f"already frozen: {FREEZE}")
        return 1
    syms = ["US500", "EURUSD", "GBPUSD"] + FRESH
    doc = {"frozen_utc": datetime.now(timezone.utc).isoformat(), "prereg": "reports/ROUND3_PREREG_2026-12-03.md",
           "data_root": D.DATA_ROOT, "code_sha256": _code_hashes(),
           "data_sha256": {s: _sha(D.path_of(s, "M5")) for s in syms},
           "acceptance": "the gate in the prereg; 3 configs; nothing selected"}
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
    books = {"T1_prefomc": t1_prefomc(), "T3_month_end_fx": t3_month_end_fx(), "T2_ibs_fresh": t2_ibs_fresh()}
    rows = judge(books)
    os.makedirs(OUT, exist_ok=True)
    for n, b in books.items():
        pd.DataFrame({k: b[k] for k in ("r1", "r15", "rs2")}).to_parquet(os.path.join(OUT, f"{n}.parquet"))
    json.dump({"run_utc": datetime.now(timezone.utc).isoformat(), "freeze": FREEZE, "verdict": rows,
               "account": {n: b["account"] for n, b in books.items()}},
              open(os.path.join(OUT, "round3.json"), "w", encoding="utf-8"), indent=1, default=str)
    print(pd.DataFrame(rows).to_string(index=False))
    for n, b in books.items():
        print(f"\n{n} account at ${EQUITY:.0f}, {RISK_CAP_PCT}% cap")
        print(pd.DataFrame(b["account"]).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
