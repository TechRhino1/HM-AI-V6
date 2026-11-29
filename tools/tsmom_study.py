"""Research-only D1 time-series-momentum (TSMOM) study on real MT5 bars.

Moskowitz, Ooi & Pedersen (2012) "Time series momentum"; Hurst, Ooi & Pedersen (2017)
"A century of evidence on trend-following investing". Off the trading path: it reads bars and
symbol info from the MT5 terminal, never sends an order, never touches settings.

Bars come only from MT5HistoryFetcher (validated real, provenance MT5_TERMINAL_REAL, cached under
data/market/real/<SYM>/<SYM>_D1_<days>d.parquet like every other bar cache). No synthetic bars.

    python tools/tsmom_study.py [--days 7300] [--symbols A,B] [--equity 466] [--no-fetch]

The rules are PRE_REGISTERED below and printed verbatim at the top of the report. They were fixed
before any result was seen; the 21/63-day variants are reported and counted as DSR trials, never
selected.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from tools.loss_audit_eval import dsr  # noqa: E402  (the DSR edge_study.py uses)
from tools.revalidate import SYMBOLS  # noqa: E402

PRIMARY = 252
VARIANTS = (252, 21, 63)
VOL_TARGET = 0.10
VOL_WINDOW = 63
ATR_WINDOW = 14
MIN_YEAR_WEEKS = 26

PRE_REGISTERED = f"""\
Pre-registered rules (fixed before any result was looked at)
- Universe: the 16 symbols of tools/revalidate.py SYMBOLS; real MT5 D1 bars, deepest history the
  broker serves (provenance MT5_TERMINAL_REAL). No symbol is dropped for any reason.
- Signal: sign of the trailing {PRIMARY}-bar close-to-close return, read at the close of the last bar
  of each ISO week (broker date); position held from the next bar. The 21- and 63-bar variants are
  reported only and are never selected; they count as DSR trials (trials = {len(VARIANTS)}).
- Size: |weight| = {VOL_TARGET:.0%} / realised vol, vol = std of the last {VOL_WINDOW} daily returns x
  sqrt(measured bars/year of that symbol). Weight = position notional / equity.
- Cap: one {ATR_WINDOW}-bar ATR adverse move of the position may not exceed risk.max_risk_per_trade_pct
  of equity (config/settings.json): |weight| <= cap_pct / (ATR/close). (A 1-ATR stop is how the bot
  sizes risk; TSMOM has no stop, so this is the cap's translation.)
- Costs: full spread x |change of weight| on every position change, spread = max(today's
  symbol_info.spread, the bar's own spread) as a fraction of price; nightly swap at today's
  symbol_info swap_long / swap_short on every held position, triple on swap_rollover3days (broker
  weekday). Positive swaps are credited. (Conversion corrected after the first run, see below.)
- Book: equal-risk = mean of the per-symbol net daily returns over symbols with a live signal.
  Sharpe on weekly sums (x sqrt 52). DSR on weekly book returns, trials = {len(VARIANTS)}, variance =
  across the variants' weekly Sharpe.
- Years: calendar years (UTC) with >= {MIN_YEAR_WEEKS} weekly book observations count; shorter stubs
  are shown but not counted.
- ACCEPT only if: book DSR >= 0.95 AND book net positive in >= 60% of counted years AND net positive
  after costs on >= half the symbols ({PRIMARY}-bar rule only).
"""

# ENUM_SYMBOL_SWAP_MODE: 0 DISABLED, 1 POINTS, 2 CURRENCY_SYMBOL, 3 CURRENCY_MARGIN,
# 4 CURRENCY_DEPOSIT, 5/6 INTEREST_*.
_POINT_MODES = {0, 1}   # XM reports mode 0 with non-zero swaps on metals; charged as points (conservative)
_PER_LOT_MODES = {2, 3, 4}


# ── pure simulation (unit-tested) ───────────────────────────────────────────
def broker_dates(times: pd.Series) -> pd.Series:
    """D1 bar times are broker midnight in UTC (21:00/22:00 the day before): +4h gives the broker date."""
    return (pd.to_datetime(times, utc=True) + pd.Timedelta(hours=4)).dt.normalize().dt.tz_localize(None)


def tsmom_signal(close: pd.Series, lookback: int) -> pd.Series:
    return np.sign(close / close.shift(lookback) - 1.0)


def vol_weight(close: pd.Series, bars_per_year: float, atr_frac: pd.Series, cap_pct: float) -> pd.Series:
    """Unsigned weight: vol target, capped so one ATR move risks <= cap_pct % of equity."""
    vol = close.pct_change().rolling(VOL_WINDOW).std() * math.sqrt(bars_per_year)
    w = VOL_TARGET / vol.replace(0, np.nan)
    return np.minimum(w, (cap_pct / 100.0) / atr_frac.replace(0, np.nan))


def swap_frac(ref_price: float, swap: float, mode: int, point: float, contract: float) -> float:
    """One night's swap as a signed fraction of notional (+ = credit), at the price the rate is quoted at.

    Today's swap is an absolute amount (points / money per lot) set for today's price, so it is turned
    into a carry rate at today's close and that rate is applied to history; dividing today's points by a
    2007 price would multiply the rate by the price ratio (gold: ~6%/yr becomes ~39%/yr).
    """
    if mode in _POINT_MODES:
        return swap * point / ref_price
    if mode in _PER_LOT_MODES:
        return swap / (ref_price * contract)
    if mode in (5, 6):
        return swap / 100.0 / 360.0
    raise ValueError(f"unsupported swap mode {mode}")


def simulate(df: pd.DataFrame, lookback: int, spec: Dict[str, Any], cap_pct: float) -> pd.DataFrame:
    """Daily net returns (fraction of equity) of one symbol. df: time, open, high, low, close, spread."""
    d = df.reset_index(drop=True)
    date = broker_dates(d["time"])
    c = d["close"].astype(float)
    prev = c.shift(1)
    tr = pd.concat([d["high"] - d["low"], (d["high"] - prev).abs(), (d["low"] - prev).abs()], axis=1).max(axis=1)
    atr_frac = tr.rolling(ATR_WINDOW).mean() / c
    target = tsmom_signal(c, lookback) * vol_weight(c, spec["bars_per_year"], atr_frac, cap_pct)

    iso = date.dt.isocalendar()
    wk = iso["year"].astype(int) * 100 + iso["week"].astype(int)
    last_of_week = wk != wk.shift(-1)
    last_of_week.iloc[-1] = False   # the current week is not over
    w = target.where(last_of_week).ffill().fillna(0.0)   # weight held after this bar's close

    ref = float(c.iloc[-1])   # today's rates are quoted at today's price
    bar_spread = d["spread"].astype(float) if "spread" in d else pd.Series(0.0, index=d.index)
    spread_frac = np.maximum(spec["spread_points"] * spec["point"] / ref, bar_spread * spec["point"] / c)
    spread_cost = (w - w.shift(1).fillna(0.0)).abs() * spread_frac
    sl = swap_frac(ref, spec["swap_long"], spec["swap_mode"], spec["point"], spec["contract"])
    ss = swap_frac(ref, spec["swap_short"], spec["swap_mode"], spec["point"], spec["contract"])
    r3 = spec["rollover3days"]   # MT5 weekday, Sunday = 0; anything else (crypto reports 7) = no triple
    nights = np.where(date.dt.weekday == (r3 - 1) % 7, 3, 1) if 0 <= r3 <= 6 else np.ones(len(d))
    swap = np.where(w > 0, sl, np.where(w < 0, ss, 0.0)) * w.abs() * nights   # held through this close

    gross = w.shift(1).fillna(0.0) * c.pct_change().fillna(0.0)   # held from the previous close
    out = pd.DataFrame({"date": date, "w": w, "gross": gross, "spread_cost": spread_cost, "swap": swap})
    out["net"] = out["gross"] - out["spread_cost"] + out["swap"]
    first = target.first_valid_index()
    return out.iloc[first:] if first is not None else out.iloc[0:0]


# ── metrics ─────────────────────────────────────────────────────────────────
def weekly(daily: pd.Series) -> pd.Series:
    return daily.groupby(daily.index.to_period("W")).sum()


def sharpe_w(wr: pd.Series) -> Optional[float]:
    sd = wr.std(ddof=1)
    return None if len(wr) < 10 or not sd else round(float(wr.mean() / sd * math.sqrt(52)), 2)


def max_dd(r: pd.Series) -> float:
    eq = r.cumsum()
    return round(float((eq - eq.cummax()).min()) * 100, 1)


def summarize(sim: pd.DataFrame) -> Dict[str, Any]:
    s = sim.set_index("date")
    years = max((s.index[-1] - s.index[0]).days / 365.25, 1e-9) if len(s) else 0
    gross, net = float(s["gross"].sum()), float(s["net"].sum())
    cost = float(s["spread_cost"].sum() - s["swap"].sum())
    return {
        "years": round(years, 1),
        "ann_ret_pct": round(net / years * 100, 2) if years else None,
        "sharpe": sharpe_w(weekly(s["net"])),
        "max_dd_pct": max_dd(s["net"]),
        "turnover_per_yr": round(float(s["w"].diff().abs().sum()) / years, 1) if years else None,
        "gross_pct": round(gross * 100, 1), "cost_pct": round(cost * 100, 1), "net_pct": round(net * 100, 1),
        "spread_pct": round(float(s["spread_cost"].sum()) * 100, 1), "swap_pct": round(float(s["swap"].sum()) * 100, 1),
        "cost_share": round(cost / abs(gross), 2) if gross else None,
    }


# ── data ────────────────────────────────────────────────────────────────────
def depth_ladder(days: int):
    """Requested depth, then 25% shorter steps: the deepest window that passes real-data validation wins."""
    while days >= 2 * 365:
        yield days
        days = int(days * 0.75)


def load_symbol(fetcher, sym: str, days: int, no_fetch: bool) -> Dict[str, Any]:
    import MetaTrader5 as mt5
    from jarvis.data.mt5_history import SyntheticDataError
    man, rejected = None, []
    for d in depth_ladder(days):
        path = fetcher.cache_path(sym, d, "D1")
        if no_fetch:
            if os.path.exists(path):
                with open(path.replace(".parquet", ".manifest.json"), encoding="utf-8") as f:
                    man = json.load(f)
                break
            continue
        try:
            man = fetcher.fetch_and_cache(sym, days=d, timeframe="D1", min_bars=PRIMARY + VOL_WINDOW + 10)
            break
        except SyntheticDataError as e:   # the validator stays the gate; a shorter real window may pass it
            rejected.append(f"{d}d: {str(e).split(': ', 1)[-1]}")
    if man is None:
        raise RuntimeError(f"{sym}: no D1 window passed real-data validation ({'; '.join(rejected) or 'no cache'})")
    if man.get("provenance") != "MT5_TERMINAL_REAL" or man.get("synthetic"):
        raise RuntimeError(f"{sym}: cached bars are not real MT5 bars ({man.get('provenance')})")
    df = pd.read_parquet(path)
    info = mt5.symbol_info(man["broker_symbol"])
    if info is None:
        raise RuntimeError(f"{sym}: no MT5 symbol_info for {man['broker_symbol']}")
    span_y = (pd.Timestamp(man["end"]) - pd.Timestamp(man["start"])).total_seconds() / (365.25 * 86400)
    spec = {
        "broker": man["broker_symbol"], "rows": man["rows"], "start": man["start"][:10], "end": man["end"][:10],
        "provenance": man["provenance"], "depth_days": d, "rejected": rejected, "bars_per_year": len(df) / span_y,
        "spread_points": int(info.spread), "point": float(info.point), "contract": float(info.trade_contract_size),
        "swap_mode": int(info.swap_mode), "swap_long": float(info.swap_long), "swap_short": float(info.swap_short),
        "rollover3days": int(info.swap_rollover3days), "volume_min": float(info.volume_min),
        "money_per_price_lot": float(info.trade_tick_value) / float(info.trade_tick_size),
        "last_close": float(df["close"].iloc[-1]),
    }
    return {"df": df, "spec": spec}


def account_equity(default: float) -> Dict[str, Any]:
    try:
        import MetaTrader5 as mt5
        ai = mt5.account_info()
        if ai is not None:
            return {"equity": float(ai.equity),
                    "source": f"MT5 account on {ai.server} ({'DEMO' if ai.trade_mode == 0 else 'NOT DEMO'})"}
    except Exception:
        pass
    return {"equity": default, "source": "--equity (account unreachable)"}


def cap_pct_from_settings() -> float:
    with open(os.path.join(REPO, "config", "settings.json"), encoding="utf-8") as f:
        return float(json.load(f)["risk"]["max_risk_per_trade_pct"])


# ── study ───────────────────────────────────────────────────────────────────
def run(data: Dict[str, Dict[str, Any]], cap_pct: float, equity: float) -> Dict[str, Any]:
    res: Dict[str, Any] = {"variants": {}}
    for lb in VARIANTS:
        sims = {s: simulate(v["df"], lb, v["spec"], cap_pct) for s, v in data.items()}
        net = pd.DataFrame({s: x.set_index("date")["net"] for s, x in sims.items()})
        # a symbol is in the book from its first live signal on; a day without its bar (weekend) is 0 for it
        started = net.notna().cummax()
        book = net.fillna(0.0).where(started).mean(axis=1, skipna=True).dropna()
        gross = pd.DataFrame({s: x.set_index("date")["gross"] for s, x in sims.items()})
        book_gross = gross.fillna(0.0).where(started).mean(axis=1, skipna=True).dropna()
        wk = weekly(book)
        years = {}
        for y, g in wk.groupby(wk.index.year):
            years[int(y)] = {"weeks": len(g), "ret_pct": round(float(g.sum()) * 100, 2), "sharpe": sharpe_w(g),
                             "max_dd_pct": max_dd(g), "counted": len(g) >= MIN_YEAR_WEEKS}
        res["variants"][lb] = {"book_weekly": wk, "years": years, "sims": sims,
                               "per_symbol": {s: summarize(x) for s, x in sims.items()},
                               "book_sharpe": sharpe_w(wk), "book_dd_pct": max_dd(wk),
                               "book_gross_sharpe": sharpe_w(weekly(book_gross)),
                               "book_span": (str(book.index[0].date()), str(book.index[-1].date()))}

    srs = [float(v["book_weekly"].mean() / v["book_weekly"].std(ddof=1)) for v in res["variants"].values()]
    var_sr = float(np.var(srs, ddof=1))
    for v in res["variants"].values():
        v["dsr"] = dsr(list(v["book_weekly"].values), len(VARIANTS), var_sr)

    p = res["variants"][PRIMARY]
    counted = [y for y in p["years"].values() if y["counted"]]
    pos_years = sum(y["ret_pct"] > 0 for y in counted)
    pos_syms = sum(r["net_pct"] > 0 for r in p["per_symbol"].values())
    res["checks"] = {
        "book DSR >= 0.95": (p["dsr"] is not None and p["dsr"] >= 0.95, f"DSR = {p['dsr']}"),
        "positive in >= 60% of years": (bool(counted) and pos_years / len(counted) >= 0.60,
                                        f"{pos_years}/{len(counted)} counted years"),
        "positive after costs on >= half the symbols": (pos_syms >= len(data) / 2, f"{pos_syms}/{len(data)} symbols"),
    }
    res["accept"] = all(ok for ok, _ in res["checks"].values())

    afford = {}
    for s, v in data.items():
        sp = v["spec"]
        w_last = float(p["sims"][s]["w"].iloc[-1]) if len(p["sims"][s]) else 0.0
        min_notional = sp["volume_min"] * sp["last_close"] * sp["money_per_price_lot"]
        target = abs(w_last) * equity
        afford[s] = {"min_lot": sp["volume_min"], "min_lot_notional": min_notional, "target_notional": target,
                     "target_notional_book": target / len(data),
                     "affordable": bool(target) and min_notional <= target,
                     "min_lot_vs_target": round(min_notional / target, 1) if target else None}
    res["afford"] = afford
    return res


def report(data, res, cap_pct, eq, days) -> str:
    p = res["variants"][PRIMARY]
    L = [f"# TSMOM study (D1, real MT5) — {dt.date.today().isoformat()}", "",
         "Research only (`tools/tsmom_study.py`). Nothing here trades, changes settings or selects a strategy.",
         "", "```", PRE_REGISTERED.rstrip(), "```", "",
         f"## Verdict: {'ACCEPT' if res['accept'] else 'REJECT'} ({PRIMARY}-bar rule)", ""]
    L += [f"- {'PASS' if ok else 'FAIL'} — {name}: {why}" for name, (ok, why) in res["checks"].items()]
    L += ["", f"max_risk_per_trade_pct = {cap_pct}. Equity {eq['equity']:.2f} from {eq['source']}. "
          f"Requested depth {days} calendar days.", "", "## Book (equal-risk) by variant", "",
          "| lookback | span | net Sharpe (weekly x√52) | gross Sharpe (info) | net max DD % | DSR | role |",
          "|---|---|---|---|---|---|---|"]
    for lb, v in res["variants"].items():
        L.append(f"| {lb} | {v['book_span'][0]} → {v['book_span'][1]} | {v['book_sharpe']} | "
                 f"{v['book_gross_sharpe']} | {v['book_dd_pct']} | "
                 f"{v['dsr']} | {'pre-registered' if lb == PRIMARY else 'reported only'} |")
    L += ["", f"## Per year ({PRIMARY}-bar book, walk-forward, no fitting)", "",
          "| year | weeks | return % | Sharpe | max DD % | counted |", "|---|---|---|---|---|---|"]
    for y, r in p["years"].items():
        L.append(f"| {y} | {r['weeks']} | {r['ret_pct']} | {r['sharpe']} | {r['max_dd_pct']} | "
                 f"{'yes' if r['counted'] else 'stub'} |")
    for lb, v in res["variants"].items():
        L += ["", f"## Per symbol ({lb}-bar{' — pre-registered' if lb == PRIMARY else ', reported only'})", "",
              "| symbol | years | ann. net % | Sharpe | max DD % | turnover/yr | gross % | spread % | swap % | cost % | net % | cost share |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for s, r in v["per_symbol"].items():
            L.append(f"| {s} | {r['years']} | {r['ann_ret_pct']} | {r['sharpe']} | {r['max_dd_pct']} | "
                     f"{r['turnover_per_yr']} | {r['gross_pct']} | {r['spread_pct']} | {r['swap_pct']} | "
                     f"{r['cost_pct']} | {r['net_pct']} | {r['cost_share']} |")
    L += ["", "Returns are % of equity at the symbol's own 10% vol target; cost = spread − swap (negative = net swap credit).",
          "", "## Data provenance and costs (MT5 symbol_info at run time)", "",
          "| symbol | broker | provenance | rows | start | end | bars/yr | spread pts | swap mode | swap long | swap short | triple day |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s, v in data.items():
        sp = v["spec"]
        L.append(f"| {s} | {sp['broker']} | {sp['provenance']} | {sp['rows']} | {sp['start']} | {sp['end']} | "
                 f"{sp['bars_per_year']:.0f} | {sp['spread_points']} | {sp['swap_mode']} | {sp['swap_long']} | "
                 f"{sp['swap_short']} | {sp['rollover3days']} |")
    notes = [f"- {s}: used {v['spec']['depth_days']}d; deeper windows failed validation — "
             + "; ".join(v["spec"]["rejected"]) for s, v in data.items() if v["spec"]["rejected"]]
    if notes:
        L += ["", "Depth stepped down where the deeper real series failed `validate_real_market_data` "
              "(the gate was not loosened):"] + notes
    L += ["", f"## Minimum-lot affordability at equity {eq['equity']:.2f}", "",
          f"Target notional = |last weight| x equity (one symbol alone at the full vol target); book share = / {len(data)}. "
          "Unaffordable symbols are labelled, not dropped.", "",
          "| symbol | min lot | min-lot notional | target notional | book-share notional | min lot / target | label |",
          "|---|---|---|---|---|---|---|"]
    for s, a in res["afford"].items():
        L.append(f"| {s} | {a['min_lot']} | {a['min_lot_notional']:.0f} | {a['target_notional']:.0f} | "
                 f"{a['target_notional_book']:.0f} | {a['min_lot_vs_target']} | "
                 f"{'affordable' if a['affordable'] else 'UNAFFORDABLE'} |")
    L += ["", "## Correction log", "",
          "- Run 1 (same day) divided today's absolute swap/spread (points, or money per lot) by each "
          "historical close, which multiplies today's carry rate by today/then price (gold 2007: ~6%/yr "
          "became ~39%/yr). That was a units error, not a rule: rates are now converted to a fraction of "
          "notional at today's close and applied as that fraction. Signal, sizing, cap, book, years and "
          "acceptance thresholds were not changed. Run 1 verdict was REJECT (book Sharpe -0.89, 3/19 "
          "years, 2/16 symbols).",
          "", "## Known limits", "",
          "- Swap and spread are today's rates applied to the whole history (MT5 exposes no swap history). "
          "symbol_info.spread read on a weekend is the wide closing quote, so FX spread cost is an upper bound.",
          "- Crypto trades 7 days a week, so its 252-bar lookback is ~8.3 calendar months (the rule is fixed in bars).",
          "- Returns are simple sums of fraction-of-equity P&L (no compounding); fills at the D1 close.",
          "- Symbols with short broker history join the book late; the book averages over live symbols only."]
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7300, help="requested D1 depth; the broker serves what it has")
    ap.add_argument("--symbols", default=SYMBOLS)
    ap.add_argument("--equity", type=float, default=466.0, help="used only if the demo account is unreachable")
    ap.add_argument("--no-fetch", action="store_true", help="reuse cached bars")
    ap.add_argument("--out", default=os.path.join(REPO, "reports", f"TSMOM_STUDY_{dt.date.today().isoformat()}.md"))
    a = ap.parse_args()
    print(PRE_REGISTERED)

    from jarvis.data.mt5_history import MT5HistoryFetcher
    syms = [s.strip() for s in a.symbols.split(",") if s.strip()]
    cap = cap_pct_from_settings()
    with MT5HistoryFetcher() as f:
        data = {}
        for s in syms:
            data[s] = load_symbol(f, s, a.days, a.no_fetch)
            sp = data[s]["spec"]
            print(f"  {s:7s} {sp['broker']:12s} rows={sp['rows']:5d} {sp['start']} -> {sp['end']}", flush=True)
        eq = account_equity(a.equity)
    res = run(data, cap, eq["equity"])
    md = report(data, res, cap, eq, a.days)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write(md)
    print(f"\nVERDICT: {'ACCEPT' if res['accept'] else 'REJECT'}")
    for name, (ok, why) in res["checks"].items():
        print(f"  {'PASS' if ok else 'FAIL'}  {name}: {why}")
    print(f"report -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
