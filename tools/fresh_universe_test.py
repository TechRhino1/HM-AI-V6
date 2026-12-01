"""Fresh-universe test of two fixed rules (reports/FRESH_UNIVERSE_PREREG_2026-12-01.md).

R-IDX (D1 Bollinger 50/2.5 long only) on 21 untouched index CFDs; R-TREND (H1 Donchian 20 both sides) on 16
untouched commodities and coins. Same bars, costs and swap model as tools/strategy_lab.py.

    python tools/fresh_universe_test.py [--rules R-IDX,R-TREND] [--origin]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from typing import Dict, List

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from tools import strategy_lab as lab  # noqa: E402

RESEARCH = os.path.join(REPO, "data", "market", "research")   # research-only symbols, kept out of the traded registry
SPECS = os.path.join(RESEARCH, "broker_specs_fresh.json")
RESULTS = os.path.join(REPO, "reports", "fresh_universe_results.json")
LAST_12M = pd.Timestamp("2025-12-01")
MIN_YEARS = 3.0
RULES = {
    "R-IDX": {"tf": "D1", "pos": lambda b: np.maximum(lab.boll(b, 50, 2.5), 0.0),
              "fresh": "US500Cash#,US2000Cash#,US400Cash#,USFANGCash#,JP225Cash#,FRA40Cash#,EU50Cash#,AUS200Cash#,"
                       "HK50Cash#,IT40Cash#,NETH25Cash#,SWI20Cash#,SpainCash#,CA60Cash#,ChinaHCash#,CHN50Cash#,"
                       "SA40Cash#,Sing30Cash#,TaiwanCash#,GerMid50Cash#,GerTech30Cash#",
              "origin": "GER40,UK100,NAS100,US30"},
    "R-TREND": {"tf": "H1", "pos": lambda b: lab.donchian(b, 20),
                "fresh": "OILCash#,BRENTCash#,NGASCash#,XPTUSD.i#,XPDUSD.i#,LTCUSD#,XRPUSD#,BCHUSD#,ETCUSD#,ADAUSD#,"
                         "DOTUSD#,LINKUSD#,DOGEUSD#,XLMUSD#,EOSUSD#,DASHUSD#",
                "origin": "XAUUSD,XAGUSD,BTCUSD,ETHUSD,SOLUSD"},
}


def snapshot_specs(names: List[str]) -> Dict[str, Dict]:
    """Today's spread/swap/contract for each exact broker name, from the live terminal (cached to SPECS)."""
    cached = json.load(open(SPECS, encoding="utf-8")) if os.path.exists(SPECS) else {"symbols": {}}
    missing = [n for n in names if n not in cached["symbols"]]
    if missing:
        import MetaTrader5 as mt5
        from jarvis.data.broker_symbols import ensure_mt5_terminal
        if not (ensure_mt5_terminal(mt5) or mt5.initialize()):
            raise SystemExit("MT5 terminal unavailable: specs must come from the broker")
        for n in missing:
            i = mt5.symbol_info(n)
            if i is None:
                continue
            cached["symbols"][n] = {"broker": n, "point": i.point, "digits": i.digits, "contract": i.trade_contract_size,
                                    "spread_points": i.spread, "swap_mode": i.swap_mode, "swap_long": i.swap_long,
                                    "swap_short": i.swap_short, "rollover3days": i.swap_rollover3days,
                                    "volume_min": i.volume_min, "money_per_price_lot": i.trade_tick_value / i.trade_tick_size,
                                    "bid": i.bid}
        cached["taken_utc"] = pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")
        json.dump(cached, open(SPECS, "w", encoding="utf-8"), indent=1)
    return cached["symbols"]


def folder(broker_name: str) -> str:
    """The fetcher caches under the canonical name: suffix dropped, upper case (two map to registry names)."""
    return {"US500Cash#": "US500", "OILCash#": "WTI"}.get(broker_name, broker_name.replace("#", "").upper())


def pip_of(spec: Dict) -> float:
    return spec["point"] * 10 if int(spec["digits"]) in (3, 5) else spec["point"]


def symbol_daily(sym: str, spec: Dict, rule: Dict) -> pd.Series:
    m5 = lab.load_m5(folder(sym), float(spec["point"]), RESEARCH)
    b = lab.resample(m5, lab.TFS[rule["tf"]])
    return lab.net_daily(b, rule["pos"](b), spec, pip_of(spec))


def book(dailies: Dict[str, pd.Series]) -> pd.Series:
    """Equal weight; each symbol scaled ex ante to 10% vol on its own trailing 126 days (no look-ahead)."""
    scaled = {}
    for s, r in dailies.items():
        vol = r.rolling(126, min_periods=60).std().shift(1) * math.sqrt(252)
        scaled[s] = (r * (0.10 / vol).clip(upper=5)).fillna(0.0)
    return pd.DataFrame(scaled).fillna(0.0).mean(axis=1)


def verdict(dailies: Dict[str, pd.Series]) -> Dict:
    bk = book(dailies)
    t = lab.tstat(bk)
    yrs = bk.groupby(bk.index.year).sum()
    pos_syms = sum(1 for r in dailies.values() if r.sum() > 0)
    last = float(bk[bk.index >= LAST_12M].sum())
    checks = {"t>=2": bool(bk.mean() > 0 and t >= 2.0), "symbols+>=60%": pos_syms >= 0.6 * len(dailies),
              "years+>=60%": bool((yrs > 0).sum() >= 0.6 * len(yrs)), "last12m>0": last > 0}
    return {"n_symbols": len(dailies), "book_ann_pct": round(float(bk.mean()) * 252 * 100, 2),
            "book_sharpe": round(float(bk.mean() / bk.std() * math.sqrt(252)), 2) if bk.std() > 0 else 0.0,
            "book_t": round(t, 2), "symbols_positive": f"{pos_syms}/{len(dailies)}",
            "years_positive": f"{int((yrs > 0).sum())}/{len(yrs)}", "last12m_pct": round(last * 100, 2),
            "by_year_pct": {int(k): round(float(v) * 100, 2) for k, v in yrs.items()},
            "checks": checks, "ACCEPT": all(checks.values())}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rules", default="R-IDX,R-TREND")
    ap.add_argument("--origin", action="store_true", help="also report the in-sample origin symbols (context only)")
    a = ap.parse_args(argv)
    out = {}
    for name in a.rules.split(","):
        rule = RULES[name]
        fresh = rule["fresh"].split(",")
        specs = snapshot_specs(fresh)
        dailies, per = {}, {}
        for s in fresh:
            if s not in specs or not os.path.exists(os.path.join(RESEARCH, folder(s), f"{folder(s)}_M5_5475d.parquet")):
                per[s] = "no data"
                continue
            r = symbol_daily(s, specs[s], rule)
            yrs = (r.index[-1] - r.index[0]).days / 365.25
            if yrs < MIN_YEARS:
                per[s] = f"dropped: {yrs:.1f} years"
                continue
            dailies[s] = r
            per[s] = {"years": round(yrs, 1), "net_pct": round(float(r.sum()) * 100, 2), "t": round(lab.tstat(r), 2),
                      "last12m_pct": round(float(r[r.index >= LAST_12M].sum()) * 100, 2)}
        v = verdict(dailies) if dailies else {"ACCEPT": False, "n_symbols": 0}
        out[name] = v | {"per_symbol": per}
        print(f"\n== {name} ({rule['tf']}) fresh symbols")
        for s, p in per.items():
            print(f"  {s:15s} {p}")
        print(f"  BOOK: {json.dumps({k: v[k] for k in v if k not in ('by_year_pct',)})}")
        print(f"  by year: {v.get('by_year_pct')}")
        if a.origin:
            ospecs = json.load(open(lab.SPECS, encoding="utf-8"))["symbols"]
            from jarvis.data.symbol_registry import resolve
            od = {}
            for s in rule["origin"].split(","):
                m5 = lab.load_m5(s, float(ospecs[s]["point"]))
                b = lab.resample(m5, lab.TFS[rule["tf"]])
                od[s] = lab.net_daily(b, rule["pos"](b), ospecs[s], resolve(s).pip_size)
            ov = verdict(od)
            out[name]["origin_in_sample"] = ov
            print(f"  origin (in-sample, context only): {json.dumps({k: ov[k] for k in ov if k != 'by_year_pct'})}")
    json.dump(out, open(RESULTS, "w", encoding="utf-8"), indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
