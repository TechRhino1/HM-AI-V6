"""PAPER-ONLY forward journals for seven published time-of-day / day-of-week rules
(reports/ROUND4_PREREG_2026-12-03.md; btc_us_hours_short: ROUND6_PREREG addendum 1). No backtest exists for them on purpose: the history is spent.

This module has no order code at all. Each rule books what it would have done at the live ask/bid to
data/forward_tests/lab_<rule>_shadow.jsonl. `python -m jarvis.forward_tests.paper_lab` prints the scoreboard.

Entry: the first fresh tick within ENTRY_WINDOW after the rule's entry time (a missed window skips the day).
Exit: the first fresh tick at or after the exit time fixed at entry.
"""
from __future__ import annotations

import json
import logging
import math
import os
import time
import zoneinfo
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, NamedTuple, Optional

from jarvis.analytics.trade_math import swap_frac
from jarvis.forward_tests.index_dipbuy import rollovers

logger = logging.getLogger("JARVIS_ForwardTest")

TAG = "FT_LAB"
ENTRY_WINDOW = timedelta(minutes=30)
CHECK_SEC = 30.0
FRESH_TICK_S = 120.0
_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_DIR = os.path.join(_REPO, "data", "forward_tests")
LON, NY, UTC = (zoneinfo.ZoneInfo(z) for z in ("Europe/London", "America/New_York", "UTC"))
WEEK, ALL = frozenset(range(5)), frozenset(range(7))


class Rule(NamedTuple):
    name: str
    symbol: str
    side: str                 # BUY or SELL
    e_tz: Any
    e_days: frozenset         # weekdays in e_tz, Monday = 0
    e_hm: str
    x_tz: Any
    x_wd: Optional[int]       # exit weekday in x_tz; None = the first x_hm after entry
    x_hm: str
    cond: Optional[str] = None


RULES = (
    Rule("eurusd_ny_long", "EURUSD#", "BUY", LON, WEEK, "16:00", NY, None, "16:55"),
    Rule("eurusd_eu_short", "EURUSD#", "SELL", LON, WEEK, "08:00", LON, None, "16:00"),
    Rule("btc_weekend_high", "BTCUSD#", "BUY", NY, frozenset({4}), "16:00", NY, 0, "10:00", "high10"),
    Rule("btc_late_utc", "BTCUSD#", "BUY", UTC, ALL, "21:00", UTC, None, "23:00"),
    Rule("us500_turnaround_tue", "US500Cash#", "BUY", NY, frozenset({0}), "16:00", NY, 1, "16:00", "down1"),
    Rule("wti_thu_fri", "OILCash#", "BUY", NY, frozenset({3}), "14:30", NY, 4, "14:30"),
    # reports/ROUND6_PREREG_2026-12-08.md addendum 1 (operator decision 2026-12-08, paper only)
    Rule("btc_us_hours_short", "BTCUSD#", "SELL", NY, WEEK, "09:30", NY, None, "16:00"),
)
# price = live bid, closes = completed D1 closes, oldest first
CONDS = {"high10": lambda price, closes: len(closes) >= 10 and price >= max(closes[-10:]),
         "down1": lambda price, closes: len(closes) >= 1 and price <= 0.99 * closes[-1]}


def _at(local: datetime, hm: str) -> datetime:
    h, m = map(int, hm.split(":"))
    return local.replace(hour=h, minute=m, second=0, microsecond=0)


def entry_day(rule: Rule, now: datetime) -> Optional[str]:
    """The local date (ISO) whose entry window `now` is inside, else None."""
    local = now.astimezone(rule.e_tz)
    if local.weekday() in rule.e_days and timedelta(0) <= local - _at(local, rule.e_hm) < ENTRY_WINDOW:
        return local.date().isoformat()
    return None


def exit_time(rule: Rule, now: datetime) -> datetime:
    """The first x_hm (on weekday x_wd if set) strictly after `now`."""
    local = now.astimezone(rule.x_tz)
    for d in range(9):
        t = _at(local + timedelta(days=d), rule.x_hm)
        if t > local and rule.x_wd in (None, t.weekday()):
            return t.astimezone(timezone.utc)
    raise ValueError(f"no exit time for {rule.name}")


def nights(entry: datetime, exit_: datetime, triple: int) -> int:
    """Swap nights. Symbols with no triple weekday (XM crypto: 7) are charged every calendar day."""
    if 0 <= triple <= 6:
        return rollovers(entry, exit_, triple)
    day = lambda t: (t.astimezone(NY) + timedelta(hours=7)).date()
    return (day(exit_) - day(entry)).days


def net_row(rule: Rule, o: Dict[str, Any], exit_px: float, now: datetime, info) -> Dict[str, Any]:
    long_ = rule.side == "BUY"
    gross = exit_px / o["entry_px"] - 1.0 if long_ else o["entry_px"] / exit_px - 1.0   # spread is inside
    n, sw = 0, 0.0
    if info is not None:
        n = nights(datetime.fromisoformat(o["entry_utc"]), now, int(getattr(info, "swap_rollover3days", 5)))
        sw = swap_frac(o["entry_px"], float(info.swap_long if long_ else info.swap_short), int(info.swap_mode),
                       float(info.point), float(info.trade_contract_size))
    return {"rule": rule.name, "symbol": rule.symbol, "side": rule.side, "entry_utc": o["entry_utc"],
            "exit_utc": now.isoformat(), "entry_px": o["entry_px"], "exit_px": exit_px,
            "gross_pct": round(gross * 100, 4), "nights": n, "net_pct": round((gross + n * sw) * 100, 4)}


class PaperLab:
    def __init__(self, orchestrator, state_dir: str = STATE_DIR):
        self.orch = orchestrator
        self.state_dir = state_dir
        self.state_path = os.path.join(state_dir, "paper_lab_state.json")
        self._last_check = 0.0
        try:
            with open(self.state_path, encoding="utf-8") as f:
                self.state = json.load(f)
        except (OSError, ValueError):
            self.state = {}

    def _save(self) -> None:
        os.makedirs(self.state_dir, exist_ok=True)
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=1)
        os.replace(tmp, self.state_path)

    def _symbol_info(self, symbol: str):
        try:
            import MetaTrader5 as mt5
            return mt5.symbol_info(symbol)
        except Exception:  # noqa: BLE001
            return None

    def _closes(self, symbol: str) -> Optional[List[float]]:
        df = self.orch.data_feed.fetch_rates(symbol, timeframe="D1", num_bars=12, include_current_bar=False)
        if df is None or "SYNTHETIC" in str(getattr(df, "attrs", {}).get("data_source", "")).upper():
            return None
        return [float(x) for x in df["close"]]

    def step(self) -> None:
        """Every CHECK_SEC: open or close paper trades on fresh ticks. Sends no orders. Never raises."""
        try:
            from jarvis.forward_tests.research_leads import forward_test_enabled
            if not forward_test_enabled(self.orch) or time.time() - self._last_check < CHECK_SEC:
                return
            self._last_check = time.time()
            now = datetime.now(timezone.utc)
        except Exception as e:  # noqa: BLE001
            logger.warning("Forward test %s step failed: %s", TAG, e)
            return
        for rule in RULES:
            try:                                                         # one rule's failure never stops the others
                self._step_rule(rule, now)
            except Exception as e:  # noqa: BLE001
                logger.warning("Forward test %s %s failed: %s", TAG, rule.name, e)

    def _step_rule(self, rule: Rule, now: datetime) -> None:
        st = self.state.setdefault(rule.name, {"open": None, "last_day": None})
        o = st["open"]
        day = None if o else entry_day(rule, now)
        if o:
            if now < datetime.fromisoformat(o["exit_at"]):
                return
        elif day is None or day == st["last_day"]:
            return
        tick = self.orch.mt5_client.get_tick(rule.symbol)
        if not isinstance(tick, dict) or float(tick.get("age_s", 1e9)) > FRESH_TICK_S:
            return                                                       # market shut: wait for a quote
        long_ = rule.side == "BUY"
        if o:
            row = net_row(rule, o, float(tick["bid" if long_ else "ask"]), now, self._symbol_info(rule.symbol))
            with open(os.path.join(self.state_dir, f"lab_{rule.name}_shadow.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            st["open"] = None
            logger.info("%s paper closed: %s", TAG, row)
        else:
            if rule.cond:
                closes = self._closes(rule.symbol)
                if closes is None:
                    return                                               # no real bars yet: retry inside the window
                if not CONDS[rule.cond](float(tick["bid"]), closes):
                    st["last_day"] = day
                    self._save()
                    return
            st.update(last_day=day, open={"entry_utc": now.isoformat(), "exit_at": exit_time(rule, now).isoformat(),
                                          "entry_px": float(tick["ask" if long_ else "bid"])})
            logger.info("%s paper opened %s %s at %s", TAG, rule.name, rule.side, st["open"]["entry_px"])
        self._save()


# ── NAS100 noise band (ROUND4 prereg addendum 1; rule from reports/ROUND5_PREREG_2026-12-03.md) ──────────
NB_RULE, NB_SYMBOL = "nas100_noise_band", "US100Cash#"
NB_OPEN, NB_CLOSE, NB_LOOKBACK, NB_BARS = 570, 960, 14, 7000    # 09:30-16:00 New York; ~24 days of M5 bars
NB_WINDOW_MIN = 3                                               # act within 3 min of HH:00 / HH:30, else skip


def noise_want(df) -> Optional[int]:
    """+1 / -1 / 0 at the close of df's last bar, or None if the band cannot be built. df: completed M5 bars,
    New York naive index, open/close columns. Same definition as tools.research.round5.noise_trades."""
    m = df.index.hour * 60 + df.index.minute
    s = df[(m >= NB_OPEN) & (m < NB_CLOSE) & (df.index.weekday < 5)]
    if s.empty:
        return None
    sm, day = (s.index.hour * 60 + s.index.minute).to_numpy(), s.index.normalize()
    valid = [d for d in day.unique() if sm[day == d][0] == NB_OPEN]      # sessions whose first bar exists
    today, lm = day[-1], sm[-1]
    if not valid or valid[-1] != today or len(valid) <= NB_LOOKBACK:
        return None
    moves = []
    for d in valid[-NB_LOOKBACK - 1:-1]:
        x = s[(day == d)]
        at = x["close"][(x.index.hour * 60 + x.index.minute) == lm]
        if at.empty:
            return None                                                  # a missing bar: no band (as in research)
        moves.append(abs(float(at.iloc[0]) / float(x["open"].iloc[0]) - 1.0))
    sig = sum(moves) / NB_LOOKBACK
    o, pc, c = float(s["open"][day == today].iloc[0]), float(s["close"][day == valid[-2]].iloc[-1]), float(s["close"].iloc[-1])
    return 1 if c > max(o, pc) * (1.0 + sig) else (-1 if c < min(o, pc) * (1.0 - sig) else 0)


class NoiseBandPaper:
    """Paper journal of the noise-band rule on NAS100. No order code."""

    def __init__(self, orchestrator, state_dir: str = STATE_DIR):
        self.orch = orchestrator
        self.state_dir = state_dir
        self.state_path = os.path.join(state_dir, "noise_band_state.json")
        self._last_check = 0.0
        try:
            with open(self.state_path, encoding="utf-8") as f:
                self.state = json.load(f)
        except (OSError, ValueError):
            self.state = {"open": None, "last_dec": None}

    _save = PaperLab._save

    def _bars(self):
        """Completed M5 bars, New York naive index. MT5 stamps bars on the broker clock (New York + 7 h)."""
        import MetaTrader5 as mt5
        import pandas as pd
        r = mt5.copy_rates_from_pos(NB_SYMBOL, mt5.TIMEFRAME_M5, 1, NB_BARS)
        if r is None or len(r) == 0:
            return None
        df = pd.DataFrame(r)[["time", "open", "close"]]
        df.index = pd.to_datetime(df.pop("time"), unit="s") - timedelta(hours=7)
        return df

    def _close(self, o: Dict[str, Any], tick: Dict[str, Any], now: datetime) -> None:
        rule = Rule(NB_RULE, NB_SYMBOL, "BUY" if o["side"] > 0 else "SELL", NY, WEEK, "09:30", NY, None, "16:00")
        row = net_row(rule, o, float(tick["bid" if o["side"] > 0 else "ask"]), now, None)   # intraday: no swap
        with open(os.path.join(self.state_dir, f"lab_{NB_RULE}_shadow.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        self.state["open"] = None
        logger.info("%s paper closed: %s", TAG, row)

    def step(self) -> None:
        """Every CHECK_SEC: act on the half-hour decisions and flatten at the close. Sends no orders. Never raises."""
        try:
            from jarvis.forward_tests.research_leads import forward_test_enabled
            if not forward_test_enabled(self.orch) or time.time() - self._last_check < CHECK_SEC:
                return
            self._last_check = time.time()
            now = datetime.now(timezone.utc)
            ny = now.astimezone(NY)
            m, today, o = ny.hour * 60 + ny.minute, ny.date().isoformat(), self.state.get("open")
            overdue = bool(o) and (m >= NB_CLOSE or o["day"] != today)
            deciding = ny.weekday() < 5 and NB_OPEN + 30 <= m < NB_CLOSE and m % 30 < NB_WINDOW_MIN
            key = f"{today} {m - m % 30}"
            if not overdue and (not deciding or key == self.state.get("last_dec")):
                return
            tick = self.orch.mt5_client.get_tick(NB_SYMBOL)
            if not isinstance(tick, dict) or float(tick.get("age_s", 1e9)) > FRESH_TICK_S:
                return
            if overdue:
                self._close(o, tick, now)
                self._save()
                return
            df = self._bars()
            dec = ny.replace(tzinfo=None, minute=ny.minute - ny.minute % 30, second=0, microsecond=0)
            if df is None or df.index[-1] != dec - timedelta(minutes=5):
                return                                                   # the decision bar is not in yet: retry
            want = noise_want(df) or 0                                   # no band = flat, as in the research replay
            self.state["last_dec"] = key
            if want != (o["side"] if o else 0):
                if o:
                    self._close(o, tick, now)
                if want:
                    self.state["open"] = {"side": want, "day": today, "entry_utc": now.isoformat(),
                                          "entry_px": float(tick["ask" if want > 0 else "bid"])}
                    logger.info("%s paper opened %s %+d at %s", TAG, NB_RULE, want, self.state["open"]["entry_px"])
            self._save()
        except Exception as e:  # noqa: BLE001
            logger.warning("Forward test %s %s failed: %s", TAG, NB_RULE, e)


# ── BTC/ETH H4 trend (reports/CRYPTO_DIRECTION_PREREG_2026-12-13.md: failed its test, so paper only) ──────────
CT_RULE = "crypto_trend_h4"


class CryptoTrendPaper:
    """The frozen rule of tools/research/crypto_direction.py (`own_4h`), seven days a week: follow each coin's H4 trend from
    the close of a bar, 3 x ATR stop, flat by the 17:00 New York rollover. No order code."""

    def __init__(self, orchestrator, state_dir: str = STATE_DIR):
        self.orch = orchestrator
        self.state_dir = state_dir
        self.state_path = os.path.join(state_dir, "paper_crypto_trend_state.json")
        self._last_check = 0.0
        try:
            with open(self.state_path, encoding="utf-8") as f:
                self.state = json.load(f)
        except (OSError, ValueError):
            self.state = {}

    _save = PaperLab._save

    def step(self) -> None:
        """Every CHECK_SEC. Never raises."""
        from jarvis.market.crypto_direction import PAIR
        try:
            from jarvis.forward_tests.research_leads import forward_test_enabled
            if not forward_test_enabled(self.orch) or time.time() - self._last_check < CHECK_SEC:
                return
            self._last_check = time.time()
            now = datetime.now(timezone.utc)
        except Exception as e:  # noqa: BLE001
            logger.warning("Forward test %s step failed: %s", TAG, e)
            return
        for sym in PAIR:
            try:
                self._step_coin(sym, now)
            except Exception as e:  # noqa: BLE001
                logger.warning("Forward test %s %s %s failed: %s", TAG, CT_RULE, sym, e)

    def _step_coin(self, sym: str, now: datetime) -> None:
        from jarvis.market.crypto_direction import TF, trend
        st = self.state.setdefault(sym, {"bar": None, "open": None, "stopped": None})
        day = (now.astimezone(NY) + timedelta(hours=7)).date().isoformat()   # the broker day starts at the rollover
        tick = self.orch.mt5_client.get_tick(sym)
        if not isinstance(tick, dict) or float(tick.get("age_s", 1e9)) > FRESH_TICK_S:
            return
        o = st["open"]
        if o:
            px = float(tick["bid" if o["side"] > 0 else "ask"])
            if (px - o["stop"]) * o["side"] <= 0:
                st["stopped"] = [o["side"], o["day"]]
                return self._close(sym, st, px, now)
            if o["day"] != day:
                self._close(sym, st, px, now)
        df = self.orch.data_feed.fetch_rates(sym, timeframe=TF, num_bars=400, include_current_bar=False)
        if df is None or "SYNTHETIC" in str(getattr(df, "attrs", {}).get("data_source", "")).upper():
            return
        bar = str(df["time"].iloc[-1])
        if bar == st["bar"]:
            return
        st["bar"] = bar
        want = {"up": 1, "down": -1}.get(trend([float(x) for x in df["close"]]), 0)
        o = st["open"]
        if o and o["side"] != want:
            self._close(sym, st, float(tick["bid" if o["side"] > 0 else "ask"]), now)
            o = None
        if st["stopped"] and st["stopped"] != [want, day]:
            st["stopped"] = None                                         # the call changed or a new day began
        if want and not o and not st["stopped"]:
            prev = df["close"].shift()
            tr = df["high"].combine(prev, max) - df["low"].combine(prev, min)
            atr, px = float(tr.ewm(alpha=1 / 14, adjust=False).mean().iloc[-1]), float(tick["ask" if want > 0 else "bid"])
            st["open"] = {"side": want, "day": day, "entry_utc": now.isoformat(), "entry_px": px, "stop": px - want * 3.0 * atr}
            logger.info("%s paper opened %s %s %+d at %s", TAG, CT_RULE, sym, want, px)
        self._save()

    def _close(self, sym: str, st: Dict[str, Any], px: float, now: datetime) -> None:
        o = st["open"]
        rule = Rule(CT_RULE, sym, "BUY" if o["side"] > 0 else "SELL", NY, ALL, "", NY, None, "")
        row = net_row(rule, o, px, now, None)                            # flat by the rollover: no swap
        with open(os.path.join(self.state_dir, f"lab_{CT_RULE}_shadow.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        st["open"] = None
        self._save()
        logger.info("%s paper closed: %s", TAG, row)


ST204 = "usdjpy_st20_4"   # ROUND4 prereg addendum 2: USDJPY H1 SuperTrend(20, 4), otherwise the live rule


def build(orchestrator) -> list:
    from jarvis.forward_tests.usdjpy_carry import USDJPYCarryForwardTest
    return [PaperLab(orchestrator), NoiseBandPaper(orchestrator), CryptoTrendPaper(orchestrator),
            USDJPYCarryForwardTest(orchestrator, period=20, mult=4.0, name=f"lab_{ST204}", real=False)]


def scoreboard(state_dir: str = STATE_DIR) -> List[Dict[str, Any]]:
    """Per rule: closed paper trades, summed and mean net %, t-stat (None below 2 trades)."""
    out = []
    for rule in [*RULES, Rule(CT_RULE, "BTCUSD+ETHUSD", "", NY, ALL, "", NY, None, ""), Rule(NB_RULE, NB_SYMBOL, "", NY, WEEK, "", NY, None, ""),
                 Rule(ST204, "USDJPY#", "BUY", NY, WEEK, "", NY, None, "")]:
        xs: List[float] = []
        try:
            with open(os.path.join(state_dir, f"lab_{rule.name}_shadow.jsonl"), encoding="utf-8") as f:
                xs = [float(json.loads(line)["net_pct"]) for line in f if line.strip()]
        except OSError:
            pass
        n, mean = len(xs), (sum(xs) / len(xs) if xs else 0.0)
        sd = math.sqrt(sum((x - mean) ** 2 for x in xs) / (n - 1)) if n > 1 else 0.0
        out.append({"rule": rule.name, "trades": n, "sum_pct": round(sum(xs), 3), "mean_pct": round(mean, 4),
                    "t": round(mean / (sd / math.sqrt(n)), 2) if sd > 0 else None})
    return out


if __name__ == "__main__":
    for r in scoreboard():
        print(f"{r['rule']:<22} trades {r['trades']:>4}  sum {r['sum_pct']:>8.3f}%  mean {r['mean_pct']:>8.4f}%  t {r['t']}")
