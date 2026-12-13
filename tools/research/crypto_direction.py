"""One BTC/ETH direction rule (pre-registered: reports/CRYPTO_DIRECTION_PREREG_2026-12-13.md).

    python tools/research/crypto_direction.py --selftest
    python tools/research/crypto_direction.py --select    # pre-2025 only: the six rules, patterns, ETH/BTC ratio
    python tools/research/crypto_direction.py --freeze    # hash code + prereg + data + the chosen rule, once
    python tools/research/crypto_direction.py             # the 2025-26 test, against the freeze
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
from research.data import bars, path_of, resample, spec  # noqa: E402
from research.stats import tstat  # noqa: E402

COINS = ("BTCUSD", "ETHUSD")
TEST_FROM = pd.Timestamp("2025-01-01")
STOP_ATR = 3.0
RULES = [(r, tf) for tf in ("1h", "4h") for r in ("own", "btc", "own3")]
PREREG = os.path.join(REPO, "reports", "CRYPTO_DIRECTION_PREREG_2026-12-13.md")
OUT = os.path.join(REPO, "research_out", "crypto_direction")
FREEZE = os.path.join(REPO, "research_out", "prereg", "FREEZE_2026-12-13_crypto_direction.json")


def state(close: pd.Series) -> pd.Series:
    """+1 up, -1 down, 0 no call, on each closed bar: jarvis.markets.levels._trend_state."""
    ema = close.ewm(span=50, adjust=False).mean()
    before = ema.shift(5)
    s = pd.Series(0, index=close.index)
    s[(close > ema) & (ema > before)] = 1
    s[(close < ema) & (ema < before)] = -1
    s.iloc[:200] = 0  # warm-up
    return s


def signals(rule: str, b: Dict[str, pd.DataFrame]) -> Dict[str, pd.Series]:
    if rule == "btc":
        lead = state(b["BTCUSD"]["close"])
        return {c: lead.reindex(b[c].index).fillna(0).astype(int) for c in COINS}
    out = {c: state(b[c]["close"]) for c in COINS}
    if rule == "own3":
        for c in COINS:
            body = np.sign(b[c]["close"] - b[c]["open"])
            out[c] = out[c].where(body.rolling(3).sum() == 3 * out[c], 0)
    return out


def trades(b: pd.DataFrame, sig: pd.Series, cost_bp: float, swap_bp: Dict[int, float], overnight: bool = False) -> pd.DataFrame:
    """Non-overlapping trades in bps. A signal on bar i is held from the open of bar i+1 to the last bar it still calls,
    or to a stop 3 x ATR(14) of bar i away (filled at the bar's open when it gaps through); then flat until a new trade."""
    prev = b["close"].shift()
    atr = (np.maximum(b["high"], prev) - np.minimum(b["low"], prev)).ewm(alpha=1 / 14, adjust=False).mean().shift()
    d = pd.DataFrame({"o": b["open"], "h": b["high"], "l": b["low"], "c": b["close"], "pos": sig.shift(1).fillna(0).astype(int), "atr": atr})
    day = d.index.normalize()
    cut = d["pos"].ne(d["pos"].shift())
    if not overnight:
        cut = cut | pd.Series(day, index=d.index).ne(pd.Series(day, index=d.index).shift())
    run = cut.cumsum()
    d = d.assign(t=d.index, day=day, run=run.to_numpy())
    d["stop"] = d.groupby("run")["o"].transform("first") - d["pos"] * STOP_ATR * d.groupby("run")["atr"].transform("first")
    d["hit"] = ((d["pos"] == 1) & (d["l"] <= d["stop"])) | ((d["pos"] == -1) & (d["h"] >= d["stop"]))
    d["c"] = np.where(d["hit"], np.where(d["pos"] == 1, np.minimum(d["o"], d["stop"]), np.maximum(d["o"], d["stop"])), d["c"])
    d = d[d.groupby("run")["hit"].transform(lambda h: h.shift(fill_value=False).cummax()).to_numpy() == 0]  # nothing after a stop
    g = d.groupby("run")
    t = pd.DataFrame({"side": g["pos"].first(), "entry_t": g["t"].first(), "day": g["day"].first(),
                      "nights": (g["day"].last() - g["day"].first()).dt.days, "entry": g["o"].first(), "exit": g["c"].last()})
    t = t[t["side"] != 0].copy()
    t["gross"] = t["side"] * (t["exit"] / t["entry"] - 1.0) * 1e4
    t["net"] = t["gross"] - cost_bp - t["nights"] * t["side"].map(swap_bp).astype(float)
    return t


def costs(m5: pd.DataFrame, sym: str) -> tuple:
    sp, y = spec(sym), m5[m5.index.year == 2026]
    spread_bp = float((y["spread"] * sp["point"] / y["close"]).median() * 1e4)
    last = float(m5["close"].iloc[-1])
    swap = {s: -float(sp[k]) * sp["point"] / last * 1e4 for s, k in ((1, "swap_long"), (-1, "swap_short"))}
    return 1.25 * spread_bp, swap


def daily(t: Dict[str, pd.DataFrame]) -> pd.Series:
    """Mean of the coins' summed net per day; a coin with no trade that day counts 0."""
    return pd.concat([x.groupby("day")["net"].sum().rename(c) for c, x in t.items()], axis=1, sort=True).fillna(0.0).mean(axis=1)


def describe(t: Dict[str, pd.DataFrame]) -> Dict:
    d, a = daily(t), pd.concat(t.values())
    row = lambda x: {"n": int(len(x)), "gross": round(float(x["gross"].mean()), 2), "net": round(float(x["net"].mean()), 2),
                     "win": round(float((x["net"] > 0).mean()), 3)} if len(x) else {"n": 0}
    return {"days": int(len(d)), "net_day": round(float(d.mean()), 2), "t": round(tstat(d), 2), "all": row(a),
            **{c: row(x) for c, x in t.items()}, "long": row(a[a["side"] == 1]), "short": row(a[a["side"] == -1]),
            "weekend": row(a[a["entry_t"].dt.dayofweek >= 5])}


def load(tf: str) -> tuple:
    m5 = {c: bars(c, "M5", full=True) for c in COINS}
    return {c: resample(x, tf) for c, x in m5.items()}, {c: costs(x, c) for c, x in m5.items()}


def run(rule: str, tf: str, lo, hi, overnight: bool = False) -> Dict[str, pd.DataFrame]:
    """Signals warm up on all earlier bars; trades are kept by entry time in [lo, hi)."""
    b, k = load(tf)
    b = {c: x[x.index < hi] for c, x in b.items()}
    sig = signals(rule, b)
    out = {c: trades(b[c], sig[c], *k[c], overnight=overnight) for c in COINS}
    return {c: x[(x["entry_t"] >= lo) & (x["entry_t"] < hi)] for c, x in out.items()}


def engine_signals(hi) -> Dict:
    """The engine's candle patterns and ETH/BTC ratio rule on H1 selection data: gross bps over the next 12 bars."""
    from jarvis.market.candlestick_patterns import CandlestickPriceActionEngine
    eng, (b, _), out = CandlestickPriceActionEngine(), load("1h"), {}
    for c in COINS:
        x = b[c][b[c].index < hi]
        x = x.assign(tick_volume=0.0)  # no volume in the research bars: the volume bonus never fires
        o, cl, rows, i = x["open"].to_numpy(), x["close"].to_numpy(), [], 200
        while i < len(x) - 13:
            r = eng.analyze(x.iloc[i - 99:i + 1], c)
            side = {"BUY": 1, "SELL": -1}.get(r["bias"], 0) if r["pattern_detected"] else 0
            if side:
                rows.append((x.index[i].normalize(), side * (cl[i + 12] / o[i + 1] - 1) * 1e4))
                i += 12
            i += 1
        s = pd.DataFrame(rows, columns=["day", "bp"]).groupby("day")["bp"].mean()
        out[f"patterns_{c}"] = {"n": len(rows), "gross": round(float(s.mean()), 2), "t": round(tstat(s), 2)}
    m = pd.concat([b[c]["close"].rename(c) for c in COINS], axis=1, sort=True).dropna()
    m = m[m.index < hi]
    q = m["ETHUSD"] / m["BTCUSD"]
    e8, e21 = q.ewm(span=8).mean(), q.ewm(span=21).mean()
    bear = (e8 < e21) & (q < e8)
    fwd = ((m["ETHUSD"].shift(-12) / m["ETHUSD"] - 1) * 1e4).iloc[200:-12:12]
    f, bf = fwd, bear.reindex(fwd.index)
    a, z = f[bf], f[~bf]
    out["eth_after_bearish_ratio"] = {"n": int(len(a)), "gross": round(float(a.mean()), 2), "other": round(float(z.mean()), 2),
                                      "t_diff": round(float((a.mean() - z.mean()) / np.sqrt(a.var() / len(a) + z.var() / len(z))), 2)}
    return out


def judge(t: Dict[str, pd.DataFrame]) -> Dict:
    b, k = load("1h")
    hold = {}
    for c in COINS:
        x = b[c][b[c].index >= TEST_FROM]
        hold[c] = trades(x, pd.Series(1, index=x.index), *k[c])
    d, h = daily(t), daily(hold)
    diff = d.reindex(h.index).fillna(0.0) - h
    a = pd.concat(t.values())
    gates = {"1_net_t2": bool(d.mean() > 0 and tstat(d) >= 2.0),
             "2_both_halves": bool(all(d[d.index.year == y].mean() > 0 for y in (2025, 2026))),
             "3_beats_long": bool(diff.mean() > 0),
             "4_shorts": bool(a[a["side"] == -1]["net"].mean() >= 0),
             "5_each_coin": bool(all(x["net"].mean() > 0 for x in t.values()))}
    return {"gates": gates, "verdict": "PASS" if all(gates.values()) else "FAIL", "hold_net_day": round(float(h.mean()), 2),
            "halves": {y: round(float(d[d.index.year == y].mean()), 2) for y in (2025, 2026)}}


def select() -> Dict:
    lo = pd.Timestamp("2013-01-01")
    res = {f"{r}_{tf}": describe(run(r, tf, lo, TEST_FROM)) for r, tf in RULES}
    best = max(res, key=lambda n: res[n]["t"])
    return {"rules": res, "chosen": best}


def _hashes() -> Dict[str, str]:
    files = [os.path.abspath(__file__), PREREG] + [path_of(c, "M5", True) for c in COINS]
    out = {}
    for p in files:
        # text files by content: git may change line endings
        data = open(p, "rb").read()
        out[os.path.basename(p)] = hashlib.sha256(data if p.endswith(".parquet") else data.replace(b"\r\n", b"\n")).hexdigest()
    return out


def selftest() -> int:
    """Rule mechanics on a hand-built series (not market data)."""
    idx = pd.date_range("2025-03-03", periods=48, freq="1h")
    b = pd.DataFrame({"open": np.arange(100.0, 148.0), "close": np.arange(101.0, 149.0)}, index=idx)
    b["high"], b["low"] = b["close"], b["open"]
    sig = pd.Series(0, index=idx)
    sig.iloc[20:30] = 1  # decided on bars 20-29, so held on bars 21-30: across one rollover
    t = trades(b, sig, 2.0, {1: 5.0, -1: 5.0})
    assert list(t["entry"]) == [121.0, 124.0] and list(t["exit"]) == [124.0, 131.0], t  # split at the rollover
    assert (t["nights"] == 0).all() and np.allclose(t["gross"] - t["net"], 2.0)
    o = trades(b, sig, 2.0, {1: 5.0, -1: 5.0}, overnight=True)
    assert len(o) == 1 and o["nights"].iloc[0] == 1 and abs(o["gross"].iloc[0] - o["net"].iloc[0] - 7.0) < 1e-9
    crash = b.copy()
    crash.loc[idx[22], "low"] = 50.0  # one bar after the first entry at 121, whose ATR is 2 at most
    s = trades(crash, sig, 2.0, {1: 5.0, -1: 5.0})
    assert len(s) == 2 and 115.0 <= s["exit"].iloc[0] < 121.0, s
    up = pd.Series(np.linspace(100, 200, 400), index=pd.date_range("2025-01-01", periods=400, freq="1h"))
    assert state(up).iloc[-1] == 1 and state(up[::-1].set_axis(up.index)).iloc[-1] == -1
    k = up.index[300]
    assert state(up[:k]).iloc[-1] == state(up)[k]  # later bars change nothing
    print("selftest ok")
    return 0


def main(argv: List[str]) -> int:
    if "--selftest" in argv:
        return selftest()
    os.makedirs(OUT, exist_ok=True)
    sel = os.path.join(OUT, "select.json")
    if "--select" in argv:
        res = {**select(), "engine": engine_signals(TEST_FROM)}
        json.dump(res, open(sel, "w", encoding="utf-8"), indent=1)
        print(json.dumps(res, indent=1))
        return 0
    if "--freeze" in argv:
        if os.path.exists(FREEZE):
            print(f"already frozen: {FREEZE}")
            return 1
        os.makedirs(os.path.dirname(FREEZE), exist_ok=True)
        json.dump({"frozen_utc": datetime.now(timezone.utc).isoformat(), "chosen": json.load(open(sel, encoding="utf-8"))["chosen"],
                   "sha256": _hashes()}, open(FREEZE, "w", encoding="utf-8"), indent=1)
        print(f"frozen: {FREEZE}")
        return 0
    fr = json.load(open(FREEZE, encoding="utf-8")) if os.path.exists(FREEZE) else None
    if not fr or fr["sha256"] != _hashes():
        print("refusing to run: no freeze, or the code/prereg/data changed since the freeze")
        return 2
    rule, tf = fr["chosen"].split("_")
    end = pd.Timestamp("2027-01-01")
    t, n = run(rule, tf, TEST_FROM, end), run(rule, tf, TEST_FROM, end, overnight=True)
    res = {"chosen": fr["chosen"], "main": describe(t), "judge": judge(t), "overnight": describe(n)}
    json.dump(res, open(os.path.join(OUT, "test.json"), "w", encoding="utf-8"), indent=1)
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
