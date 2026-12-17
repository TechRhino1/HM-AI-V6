"""Long-only beta book — validates reports/LONG_ONLY_BETA_PREREG_2026-12-16.md.

    python -m tools.research.long_only_beta

Two pre-registered variants (buy-and-hold, SMA200 trend filter), inverse-vol weights,
monthly rebalance, real bar spreads and recorded swap assumptions. Descriptive of the
asset beta only; this tool never changes config, gates or order paths.
"""
from __future__ import annotations

import json
import math
import os
import sys
from typing import Dict, List

import numpy as np
import pandas as pd

from tools.research import data as D
from tools.research.stats import deflated_sharpe, tstat

ROOT = os.environ.get("HM_MARKET_DATA", r"D:\HM_V5.0\HM_scalp_impl\data\market")
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                   "research_out", "long_only_beta")
SYMBOLS = ["XAUUSD", "XAGUSD", "US500", "NAS100", "US30", "UK100", "GER40"]
FOLDER = {"US500": "research", "NAS100": "research", "US30": "research", "UK100": "research",
          "GER40": "research", "XAUUSD": "real", "XAGUSD": "real"}
# From reports/Broker costs for our symbols.md (XM contract specs / measured deal history).
CONTRACT = {"XAUUSD": (0.01, 100.0), "XAGUSD": (0.01, 5000.0),
            "US500": (0.1, 1.0), "NAS100": (0.1, 1.0), "US30": (0.1, 1.0),
            "UK100": (0.1, 1.0), "GER40": (0.1, 1.0)}
# Basis points per night, long. Gold/silver: $0 over 37 measured nights (swap-free).
# Indices: -1.74 to -1.93 bp/day from reports/MULTI_STYLE_EDGE_RESULTS_2026-12-01.md.
SWAP_BP_DAY = {"XAUUSD": 0.0, "XAGUSD": 0.0, "US500": -1.9, "NAS100": -1.9,
               "US30": -1.9, "UK100": -1.9, "GER40": -1.9}
# Representative stop distances from the project's own studies (gold_asia 0.423%;
# index_ibs US500 1.5% / others 2-2.5%). Affordability is risk at the stop, not notional.
STOP_PCT = {"XAUUSD": 0.00423, "XAGUSD": 0.01, "US500": 0.015, "NAS100": 0.025,
            "US30": 0.025, "UK100": 0.02, "GER40": 0.025}
MIN_LOT_RISK_CAP = 0.035
HOLDOUT_FRAC = 0.20


def load(sym: str) -> pd.DataFrame:
    p = os.path.join(ROOT, FOLDER[sym], sym, f"{sym}_D1_5475d.parquet")
    d = pd.read_parquet(p)
    idx = pd.to_datetime(d["time"], utc=True).dt.normalize()
    d = d.set_index(idx).sort_index()
    d = d[~d.index.duplicated(keep="last")]
    d["spread_points"] = d["spread"].astype(float)
    return d


def book(variant: str) -> Dict:
    prices, rets, spreads = {}, {}, {}
    for s in SYMBOLS:
        d = load(s)
        prices[s] = d["close"].astype(float)
        rets[s] = prices[s].pct_change().fillna(0.0)
        spreads[s] = d["spread_points"]
    px = pd.DataFrame(prices).dropna()
    rx = pd.DataFrame(rets).reindex(px.index).fillna(0.0)
    sp = pd.DataFrame(spreads).reindex(px.index)
    spec = {s: D.spec(s) for s in SYMBOLS}
    rel_spread = {s: float(sp[s].median() * float(spec[s]["point"]) / px[s].median()) for s in SYMBOLS}

    # Inverse-vol weights, estimated on trailing 252 days with a 60-day minimum.
    vol = rx.rolling(252, min_periods=60).std()
    w = (1.0 / vol).replace([np.inf, -np.inf], np.nan)
    w = w.div(w.sum(axis=1), axis=0).fillna(0.0)
    if variant == "trend":
        sma = px.rolling(200, min_periods=200).mean()
        w = w.where(px > sma, 0.0)

    # Monthly rebalance: charge spread on the change in weight plus the initial entry.
    month = pd.Series(px.index.to_period("M"), index=px.index)
    changed = month.ne(month.shift(1)) | w.ne(w.shift(1)).any(axis=1)
    turnover_cost = (w - w.shift(1).fillna(0.0)).abs().mul(pd.Series(rel_spread), axis=1).sum(axis=1)
    gross = (w.shift(1).fillna(0.0) * rx).sum(axis=1)
    swap = sum(w[s] * (SWAP_BP_DAY[s] / 10000.0) for s in SYMBOLS)
    net = gross - turnover_cost.where(changed, 0.0) - swap
    net = net.iloc[60:]  # warm-up for the volatility estimate
    n_hold = max(1, int(len(net) * HOLDOUT_FRAC))
    tr, ho = net.iloc[:-n_hold], net.iloc[-n_hold:]
    return {"net": net, "gross": gross.iloc[60:], "turnover": turnover_cost.where(changed, 0.0).iloc[60:],
            "spreads": rel_spread, "tr": tr, "ho": ho, "prices": px}


def affordability(px: pd.DataFrame) -> Dict:
    out = {}
    for s in SYMBOLS:
        min_vol, size = CONTRACT[s]
        notional = min_vol * size * float(px[s].iloc[-1])
        risk = notional * STOP_PCT[s]
        out[s] = {"min_notional_usd": round(notional, 2),
                  "risk_at_stop_usd": round(risk, 2),
                  "affordable_419": bool(risk <= MIN_LOT_RISK_CAP * 419),
                  "affordable_5000": bool(risk <= MIN_LOT_RISK_CAP * 5000),
                  "equity_needed": round(risk / MIN_LOT_RISK_CAP, 2)}
    return out


def main() -> int:
    books = {v: book(v) for v in ("hold", "trend")}
    shared = books["hold"]["prices"]
    aff = affordability(shared)
    sharpes = []
    rows = {}
    for v, b in books.items():
        tr, ho = b["tr"], b["ho"]
        sh = float(tr.mean() / tr.std() * math.sqrt(252)) if tr.std() > 0 else 0.0
        sharpes.append(sh)
        rows[v] = {"oos_t": round(tstat(tr), 3), "oos_ann_pct": round(float(tr.mean() * 252 * 100), 3),
                   "holdout_pct": round(float(ho.sum() * 100), 3),
                   "holdout_days": int(len(ho)), "sharpe": round(sh, 3),
                   "gross_ann_pct": round(float(b["gross"].mean() * 252 * 100), 3),
                   "cost_ann_pct": round(float(b["turnover"].mean() * 252 * 100), 3),
                   "years": f"{tr.index.min().date()}..{tr.index.max().date()}"}
    dsr = round(deflated_sharpe(books["hold"]["tr"], sharpes), 4)
    n_aff419 = sum(a["affordable_419"] for a in aff.values())
    n_aff5000 = sum(a["affordable_5000"] for a in aff.values())
    passed = (rows["hold"]["oos_t"] >= 2.0 and rows["hold"]["holdout_pct"] >= 0
              and dsr >= 0.95 and n_aff5000 >= 4)
    out = {"prereg": "reports/LONG_ONLY_BETA_PREREG_2026-12-16.md",
           "verdict": "PASS" if passed else "FAIL", "dsr": dsr,
           "affordable_at_419": n_aff419, "affordable_at_5000": n_aff5000,
           "variants": rows, "affordability": aff,
           "swaps_bp_day": SWAP_BP_DAY,
           "note": "No config, gate or order path changed. Beta is not an entry edge."}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "long_only_beta.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, default=str)
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
