"""Strategy lab: per-symbol walk-forward strategy selection (reports/STRATEGY_LAB_PREREG_2026-12-01.md).

72 configurations per symbol (5 families x params x both/long-only x H1/H4/D1), real XM M5 bars resampled on
the broker clock, net of the real per-bar spread, slippage and today's swap. Each 12-month block (ending
30 Nov) trades the configuration with the best net Sharpe over the previous 3 blocks (or stands aside).

    python tools/strategy_lab.py [--symbols A,B] [--write-sleeve]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from typing import Callable, Dict, List, Tuple

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "data", "market", "real")
SPECS = os.path.join(DATA, "broker_specs.json")
SLEEVE = os.path.join(REPO, "config", "strategy_sleeve.json")
RESULTS = os.path.join(REPO, "reports", "strategy_lab_results.json")
SLIPPAGE_PIPS = 0.5
TRAIN_BLOCKS = 3
HOLDOUT_END = pd.Timestamp("2026-11-30")
TFS = {"H1": "1h", "H4": "4h", "D1": "1D"}
PER_LOT_MODES = {2, 3, 4}


def fill_missing_spread(df: pd.DataFrame, point: float) -> pd.DataFrame:
    """XM history records spread = 0 for years on many symbols (gold before 2019, GER40 before 2021, indices
    before 2016, early crypto): those bars were never free. Treat spread <= 0 as missing and fill it with the
    symbol's median recorded spread as a fraction of price. Only ever raises cost."""
    sp = df["spread"].astype(float)
    known = sp > 0
    if known.all() or not known.any():
        return df
    rel = float((sp[known] * point / df["close"][known]).median())
    out = df.copy()
    out["spread"] = sp
    out.loc[~known, "spread"] = rel * df["close"][~known] / point
    return out


# ── bars ────────────────────────────────────────────────────────────────────────
def broker_clock(idx_utc: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Wall clock shifted so the broker day (17:00 New York) starts at midnight."""
    return (idx_utc.tz_convert("America/New_York") + pd.Timedelta(hours=7)).tz_localize(None)


def resample(m5: pd.DataFrame, rule: str) -> pd.DataFrame:
    """m5: UTC-indexed open/high/low/close/spread (points). Bars on the broker clock; empty buckets dropped."""
    d = m5.copy()
    d.index = broker_clock(d.index)
    return d.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "spread": "first"}).dropna(subset=["open"])


# ── strategies: position decided at each bar's close, in {-1, 0, 1} ───────────────
def _sma(x: pd.Series, n: int) -> pd.Series:
    return x.rolling(n, min_periods=n).mean()


def donchian(b: pd.DataFrame, n: int) -> np.ndarray:
    c = b["close"].to_numpy()
    hi = b["high"].rolling(n, min_periods=n).max().shift(1).to_numpy()
    lo = b["low"].rolling(n, min_periods=n).min().shift(1).to_numpy()
    xh = b["high"].rolling(n // 2, min_periods=n // 2).max().shift(1).to_numpy()
    xl = b["low"].rolling(n // 2, min_periods=n // 2).min().shift(1).to_numpy()
    pos, p = np.zeros(len(c)), 0
    for i in range(len(c)):
        if p == 0:
            p = 1 if c[i] > hi[i] else -1 if c[i] < lo[i] else 0
        elif p == 1 and c[i] < xl[i]:
            p = 0
        elif p == -1 and c[i] > xh[i]:
            p = 0
        pos[i] = p
    return pos


def ma_cross(b: pd.DataFrame, f: int, s: int) -> np.ndarray:
    c = b["close"]
    sig = np.sign(c.ewm(span=f, adjust=False).mean() - c.ewm(span=s, adjust=False).mean()).to_numpy().copy()
    sig[: s] = 0.0
    return sig


def tsmom(b: pd.DataFrame, lookback: int) -> np.ndarray:
    return np.nan_to_num(np.sign(b["close"] / b["close"].shift(lookback) - 1.0).to_numpy())


def rsi(c: pd.Series, n: int = 2) -> pd.Series:
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1.0 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1.0 / n, adjust=False).mean()
    return 100.0 - 100.0 / (1.0 + up / dn.replace(0, np.nan))


def rsi2(b: pd.DataFrame, k: float) -> np.ndarray:
    c = b["close"]
    r, s200, s5, cc = rsi(c).to_numpy(), _sma(c, 200).to_numpy(), _sma(c, 5).to_numpy(), c.to_numpy()
    pos, p = np.zeros(len(cc)), 0
    for i in range(len(cc)):
        if np.isnan(s200[i]) or np.isnan(r[i]):
            pos[i] = p = 0
            continue
        if p == 0:
            p = 1 if (r[i] < k and cc[i] > s200[i]) else -1 if (r[i] > 100 - k and cc[i] < s200[i]) else 0
        elif p == 1 and cc[i] > s5[i]:
            p = 0
        elif p == -1 and cc[i] < s5[i]:
            p = 0
        pos[i] = p
    return pos


def boll(b: pd.DataFrame, n: int, z: float) -> np.ndarray:
    c = b["close"]
    m, sd = _sma(c, n), c.rolling(n, min_periods=n).std()
    zz, mm, cc = ((c - m) / sd).to_numpy(), m.to_numpy(), c.to_numpy()
    pos, p = np.zeros(len(cc)), 0
    for i in range(len(cc)):
        if np.isnan(zz[i]):
            pos[i] = p = 0
            continue
        if p == 0:
            p = -1 if zz[i] > z else 1 if zz[i] < -z else 0
        elif p == 1 and cc[i] >= mm[i]:
            p = 0
        elif p == -1 and cc[i] <= mm[i]:
            p = 0
        pos[i] = p
    return pos


FAMILIES: List[Tuple[str, Callable[[pd.DataFrame], np.ndarray]]] = (
    [(f"DONCHIAN_{n}", (lambda b, n=n: donchian(b, n))) for n in (20, 55, 100)]
    + [(f"MA_{f}_{s}", (lambda b, f=f, s=s: ma_cross(b, f, s))) for f, s in ((20, 100), (50, 200))]
    + [(f"TSMOM_{n}", (lambda b, n=n: tsmom(b, n))) for n in (63, 126, 252)]
    + [(f"RSI2_{k}", (lambda b, k=k: rsi2(b, k))) for k in (10, 5)]
    + [(f"BOLL_{n}_{z}", (lambda b, n=n, z=z: boll(b, n, z))) for n, z in ((20, 2.0), (50, 2.5))]
)


# ── costs and returns ─────────────────────────────────────────────────────────────
def swap_frac(ref_price: float, swap: float, mode: int, point: float, contract: float) -> float:
    """One night's swap as a signed fraction of notional (+ = credit), at the price today's rate is quoted at
    (same conversion as tools/tsmom_study.py)."""
    if mode in (0, 1):
        return swap * point / ref_price
    if mode in PER_LOT_MODES:
        return swap / (ref_price * contract)
    if mode in (5, 6):
        return swap / 100.0 / 360.0
    raise ValueError(f"unsupported swap mode {mode}")


def net_daily(b: pd.DataFrame, pos: np.ndarray, spec: Dict, pip: float) -> pd.Series:
    """Daily (broker date) net return of a unit position. pos[i] is decided at bar i's close and held from
    bar i+1's open to bar i+2's open; each fill pays half that bar's spread."""
    o = b["open"].to_numpy(dtype=float)
    held = np.concatenate([[0.0], pos[:-1]])                       # position over bar i (open i -> open i+1)
    ret = np.append(o[1:] / o[:-1] - 1.0, 0.0)
    spread_px = b["spread"].fillna(spec["spread_points"]).to_numpy(dtype=float) * spec["point"]
    # Half a spread (and half the slippage) per unit of change: a round trip 0 -> 1 -> 0 pays one of each.
    cost = np.abs(np.diff(held, prepend=0.0)) * 0.5 * (spread_px + SLIPPAGE_PIPS * pip) / o
    day = b.index.normalize()
    nxt = np.append(day[1:].to_numpy(), day[-1:].to_numpy())
    crosses = nxt != day.to_numpy()                                 # held through a 17:00 NY rollover
    r3 = int(spec["rollover3days"])
    triple = (day.weekday == (r3 - 1) % 7) if 0 <= r3 <= 6 else np.zeros(len(b), bool)
    nights = np.where(crosses, np.where(triple, 3.0, 1.0), 0.0)
    ref = float(spec["bid"]) or float(o[-1])
    sl = swap_frac(ref, spec["swap_long"], spec["swap_mode"], spec["point"], spec["contract"])
    ss = swap_frac(ref, spec["swap_short"], spec["swap_mode"], spec["point"], spec["contract"])
    swap = np.where(held > 0, sl, np.where(held < 0, ss, 0.0)) * np.abs(held) * nights
    net = held * ret - cost + swap
    return pd.Series(net[:-1], index=day[:-1]).groupby(level=0).sum()


# ── walk-forward ──────────────────────────────────────────────────────────────────
def block_ends(first: pd.Timestamp, last: pd.Timestamp) -> List[pd.Timestamp]:
    y = first.year if first <= pd.Timestamp(first.year, 11, 30) else first.year + 1
    out = []
    while pd.Timestamp(y, 11, 30) <= last:
        out.append(pd.Timestamp(y, 11, 30))
        y += 1
    return out


def sharpe(x: pd.Series) -> float:
    sd = float(x.std())
    return float(x.mean()) / sd if sd > 0 and len(x) > 20 else float("-inf")


def walk_forward(daily: pd.DataFrame, ends: List[pd.Timestamp]) -> List[Dict]:
    """daily: one column per configuration (0 where flat). Per block: the choice made on the previous
    TRAIN_BLOCKS blocks, and that block's daily returns under it (0 when standing aside)."""
    out = []
    for k in range(TRAIN_BLOCKS, len(ends)):
        train = daily[(daily.index > ends[k - TRAIN_BLOCKS]) & (daily.index <= ends[k - 1])]
        scores = {c: sharpe(train[c]) for c in daily.columns}
        best = max(scores, key=scores.get) if scores else None
        block = daily[(daily.index > ends[k - 1]) & (daily.index <= ends[k])]
        if best is None or not scores[best] > 0:
            out.append({"end": str(ends[k].date()), "config": None, "train_sharpe": None,
                        "returns": pd.Series(0.0, index=block.index)})
        else:
            out.append({"end": str(ends[k].date()), "config": best, "train_sharpe": round(scores[best], 4),
                        "returns": block[best]})
    return out


def tstat(x: pd.Series) -> float:
    sd = float(x.std())
    return float(x.mean()) / (sd / math.sqrt(len(x))) if sd > 0 and len(x) > 1 else 0.0


def judge(blocks: List[Dict]) -> Dict:
    oos = [b for b in blocks if pd.Timestamp(b["end"]) < HOLDOUT_END]
    ho = [b for b in blocks if pd.Timestamp(b["end"]) == HOLDOUT_END]
    r = pd.concat([b["returns"] for b in oos]) if oos else pd.Series(dtype=float)
    pos_blocks = sum(1 for b in oos if b["returns"].sum() > 0)
    ho_net = float(ho[0]["returns"].sum()) if ho else float("nan")
    t = tstat(r)
    ok = bool(len(r) and r.mean() > 0 and t >= 2.0 and pos_blocks >= 0.6 * len(oos) and ho_net > 0)
    return {"oos_days": int(len(r)), "oos_ann_pct": round(float(r.mean()) * 252 * 100, 2) if len(r) else 0.0,
            "oos_t": round(t, 2), "oos_blocks_positive": f"{pos_blocks}/{len(oos)}",
            "holdout_pct": round(ho_net * 100, 2), "holdout_config": ho[0]["config"] if ho else None, "ACCEPT": ok}


def load_m5(sym: str, point: float, data_dir: str = DATA) -> pd.DataFrame:
    p = os.path.join(data_dir, sym, f"{sym}_M5_5475d.parquet")
    man = json.load(open(p.replace(".parquet", ".manifest.json"), encoding="utf-8"))
    if man.get("provenance") != "MT5_TERMINAL_REAL" or man.get("synthetic"):
        raise SystemExit(f"{sym}: not real MT5 bars")
    df = pd.read_parquet(p, columns=["time", "open", "high", "low", "close", "spread"])
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return fill_missing_spread(df.set_index("time").sort_index(), point)


def study(sym: str, spec: Dict, pip: float) -> Dict:
    m5 = load_m5(sym, float(spec["point"]))
    cols = {}
    for tf, rule in TFS.items():
        b = resample(m5, rule)
        for name, fn in FAMILIES:
            pos = fn(b)
            cols[f"{tf}|{name}|both"] = net_daily(b, pos, spec, pip)
            cols[f"{tf}|{name}|long"] = net_daily(b, np.maximum(pos, 0.0), spec, pip)
    daily = pd.DataFrame(cols).fillna(0.0).sort_index()
    ends = block_ends(daily.index[0], HOLDOUT_END)
    blocks = walk_forward(daily, ends)
    deploy = walk_forward(daily, ends + [HOLDOUT_END + pd.DateOffset(years=1)])[-1]   # chosen on the latest 3 blocks
    return judge(blocks) | {
        "blocks": [{k: v for k, v in b.items() if k != "returns"} | {"net_pct": round(float(b["returns"].sum()) * 100, 2)}
                   for b in blocks],
        "deploy_config": deploy["config"], "deploy_train_sharpe": deploy["train_sharpe"],
        "span": f"{daily.index[0].date()}..{daily.index[-1].date()}"}


def main(argv=None) -> int:
    sys.path.insert(0, REPO)
    from jarvis.data.symbol_registry import resolve
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--symbols", default="")
    ap.add_argument("--write-sleeve", action="store_true", help="write config/strategy_sleeve.json (accepted only)")
    a = ap.parse_args(argv)
    specs = json.load(open(SPECS, encoding="utf-8"))
    syms = a.symbols.split(",") if a.symbols else sorted(specs["symbols"])
    res = {}
    for sym in syms:
        r = study(sym, specs["symbols"][sym], resolve(sym).pip_size)
        res[sym] = r
        print(f"{sym:7s} {r['span']} OOS {r['oos_days']}d ann {r['oos_ann_pct']:+6.2f}% t={r['oos_t']:+5.2f} "
              f"blocks+ {r['oos_blocks_positive']:>5s} | holdout {r['holdout_pct']:+6.2f}% ({r['holdout_config']}) "
              f"| deploy {r['deploy_config']} | {'ACCEPT' if r['ACCEPT'] else 'reject'}", flush=True)
    json.dump({"specs_taken": specs["taken_utc"], "results": res}, open(RESULTS, "w", encoding="utf-8"), indent=1)
    acc = {s: r for s, r in res.items() if r["ACCEPT"] and r["deploy_config"]}
    print(f"accepted {len(acc)}/{len(res)}: {sorted(acc)}")
    if a.write_sleeve:
        sleeve = {s: dict(zip(("tf", "strategy", "side"), r["deploy_config"].split("|"))) for s, r in acc.items()}
        json.dump({"source": "tools/strategy_lab.py", "prereg": "reports/STRATEGY_LAB_PREREG_2026-12-01.md",
                   "symbols": sleeve}, open(SLEEVE, "w", encoding="utf-8"), indent=1)
        print("wrote", SLEEVE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
