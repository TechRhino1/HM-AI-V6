"""Unit checks of the research replay's accounting (tools/research/replay.py) on a tiny fixed frame."""
import numpy as np
import pandas as pd
import pytest

from tools.research import replay as R

SPEC = {"point": 0.01, "digits": 2, "contract": 1.0, "spread_points": 0, "swap_mode": 3, "swap_long": -1.0,
        "swap_short": 0.0, "rollover3days": 5, "bid": 100.0, "volume_min": 0.1, "money_per_price_lot": 1.0}


def _bars():
    # 3 broker days x 2 bars (Mon-Wed); costs are zeroed per test so only prices and swap count
    idx = pd.to_datetime(["2026-01-05 01:00", "2026-01-05 12:00", "2026-01-06 01:00", "2026-01-06 12:00",
                          "2026-01-07 01:00", "2026-01-07 12:00"])
    o = [100, 100, 110, 110, 99, 99]
    c = [100, 110, 110, 90, 99, 105]
    df = pd.DataFrame({"open": o, "high": np.maximum(o, c), "low": np.minimum(o, c), "close": c,
                       "spread": [0.0] * 6}, index=idx)
    return R.Bars("TEST", df, SPEC)


def test_mtm_books_open_trade_swings_on_their_days():
    B = _bars()
    B.costu[:] = 0.0
    rec = R.TradeRec(e=0, x=4, side=1, ep=100.0, xp=99.0)   # enter day 1, exit at day 3's open
    mtm = R.book(B, [rec])
    swap = R.swap_frac(100.0, -1.0, 3, 0.01, 1.0)              # -1% per night, two nights (Mon, Tue)
    # fixed lots: each day's P&L is the price change over the entry price
    assert mtm.iloc[0] == pytest.approx(0.10 + swap)            # 100 -> 110 on day 1
    assert mtm.iloc[1] == pytest.approx(-0.20 + swap)           # 110 -> 90 on day 2: the swing is visible
    assert mtm.iloc[2] == pytest.approx(0.09)                   # 90 -> 99 at the exit
    ex = R.book(B, [rec], mode="exit")
    assert ex.iloc[:2].tolist() == [0.0, 0.0]                   # exit booking hides it all until day 3
    assert ex.iloc[2] == pytest.approx(99 / 100 - 1 + 2 * swap)
    assert mtm.sum() == pytest.approx(ex.sum())                 # same trade: only the timing differs


def test_costs_scale_with_cost_mult_and_land_on_fill_days():
    B = _bars()
    B.costu[:] = 0.001
    rec = R.TradeRec(e=0, x=4, side=1, ep=100.0, xp=99.0)
    d = R.book(B, [rec], cost_mult=1.5) - R.book(B, [rec], cost_mult=1.0)
    assert d.iloc[0] == pytest.approx(-0.0005) and d.iloc[2] == pytest.approx(-0.0005)
    assert d.iloc[1] == 0.0


def test_stop_inside_a_bar_fills_at_the_stop():
    B = _bars()
    xb, xp = R.walk(B, 2, 5, 1, 110.0, 100.0, 10.0, {})       # day 2: low 90 breaks the 100 stop intrabar
    assert xb == 3 and xp == 100.0


def test_take_profit_fills_at_the_level_and_the_stop_wins_a_tie():
    B = _bars()
    xb, xp = R.walk(B, 0, 5, 1, 100.0, np.nan, 0.0, {}, tp=105.0)   # bar 1 trades up to 110
    assert xb == 1 and xp == 105.0
    xb, xp = R.walk(B, 2, 5, -1, 110.0, 120.0, 10.0, {}, tp=95.0)    # short: bar 3 low 90 hits the tp
    assert xb == 3 and xp == 95.0
    xb, xp = R.walk(B, 2, 5, 1, 110.0, 100.0, 10.0, {}, tp=111.0)    # bar 3 spans 90-110: the stop wins
    assert xb == 3 and xp == 100.0
