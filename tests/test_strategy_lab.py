"""tools/strategy_lab.py: timing (no look-ahead), costs, swap and walk-forward isolation."""
import numpy as np
import pandas as pd

from tools import strategy_lab as lab

SPEC = {"spread_points": 10, "point": 0.01, "contract": 1.0, "swap_mode": 1, "swap_long": -2.0,
        "swap_short": 1.0, "rollover3days": 3, "bid": 100.0}


def _bars(opens, start="2024-01-08 00:00", freq="1h"):          # Monday on the broker clock
    idx = pd.date_range(start, periods=len(opens), freq=freq)
    o = np.asarray(opens, float)
    return pd.DataFrame({"open": o, "high": o, "low": o, "close": o, "spread": 10.0}, index=idx)


def test_position_earns_the_next_bars_open_to_open_and_pays_its_spread():
    b = _bars([100, 100, 110, 110])
    pos = np.array([1.0, 0.0, 0.0, 0.0])                         # decided at bar 0's close
    d = lab.net_daily(b, pos, SPEC, pip=0.01)
    cost = 0.5 * (10 * 0.01 + 0.5 * 0.01) / np.array([100, 110])  # entry at bar 1, exit at bar 2: half a spread each
    assert abs(d.sum() - (0.10 - cost.sum())) < 1e-12           # held over bar 1: open 100 -> open 110


def test_a_signal_on_the_last_bar_earns_nothing():
    b = _bars([100, 100, 200])
    assert abs(lab.net_daily(b, np.array([0.0, 0.0, 1.0]), SPEC, pip=0.01).sum()) < 1e-12


def test_swap_only_through_the_rollover_and_triple_on_the_triple_day():
    one_night = lab.swap_frac(100.0, -2.0, 1, 0.01, 1.0)        # -2 points on a 100 price
    spread = 0.5 * (10 * 0.01 + 0.5 * 0.01) / 100            # entry only; still held at the end
    b = _bars([100.0] * 4, start="2024-01-08 22:00")            # Mon 22:00 .. Tue 01:00 (broker clock): one midnight
    d = lab.net_daily(b, np.array([1.0, 1.0, 1.0, 1.0]), SPEC, pip=0.01)
    assert abs(d.sum() - (one_night - spread)) < 1e-12
    w = _bars([100.0] * 4, start="2024-01-10 22:00")            # Wednesday = MT5 triple day 3: x3
    dw = lab.net_daily(w, np.array([1.0, 1.0, 1.0, 1.0]), SPEC, pip=0.01)
    assert abs(dw.sum() - (3 * one_night - spread)) < 1e-12


def test_broker_day_starts_at_17_new_york():
    utc = pd.DatetimeIndex(["2024-01-10 21:55", "2024-01-10 22:00"], tz="UTC")   # 16:55 / 17:00 New York
    days = lab.broker_clock(utc).normalize()
    assert days[0] == pd.Timestamp("2024-01-10") and days[1] == pd.Timestamp("2024-01-11")


def test_walk_forward_never_sees_the_block_it_trades():
    idx = pd.date_range("2019-12-01", "2023-11-30", freq="D")
    noise = np.sin(np.arange(len(idx))) * 1e-4
    a = np.where(idx <= pd.Timestamp("2022-11-30"), 0.001, -0.002) + noise
    daily = pd.DataFrame({"A": a, "B": noise}, index=idx)
    ends = [pd.Timestamp(f"{y}-11-30") for y in range(2019, 2024)]
    blk = lab.walk_forward(daily, ends)[-1]
    assert blk["config"] == "A" and blk["returns"].sum() < 0    # chosen on the past, judged on what followed


def test_signals_use_only_completed_bars():
    b = _bars(100 + np.sin(np.arange(300, dtype=float) / 7) * 5)
    for name, fn in lab.FAMILIES:
        assert np.array_equal(fn(b)[:250], fn(b.iloc[:250])), name   # later bars never change earlier positions


def test_zero_spread_history_is_filled_never_free():
    idx = pd.date_range("2015-01-01", periods=4, freq="h", tz="UTC")
    df = pd.DataFrame({"close": [1000.0, 1000.0, 2000.0, 2000.0], "spread": np.array([0, 0, 20, 20], np.int32)}, index=idx)  # MT5 dtype
    out = lab.fill_missing_spread(df, point=0.01)
    # median recorded spread = 20 points on 2000 = 1 bp -> 10 points on a 1000 price
    assert list(out["spread"]) == [10.0, 10.0, 20.0, 20.0]
