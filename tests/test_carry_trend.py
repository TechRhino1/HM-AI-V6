"""tools/carry_trend_study.py: carry side from today's swaps; weekly, trend-gated, no look-ahead."""
import numpy as np
import pandas as pd

from tools import carry_trend_study as ct


def test_carry_side_follows_the_positive_swap():
    assert ct.carry_side({"swap_long": 4.83, "swap_short": -14.09}) == 1       # USDCHF today
    assert ct.carry_side({"swap_long": -69.5, "swap_short": 15.07}) == -1      # gold today
    assert ct.carry_side({"swap_long": -3.66, "swap_short": -3.84}) == 0       # nothing pays: never traded


def test_positions_change_only_at_week_end_and_never_see_the_future():
    idx = pd.date_range("2020-01-06", periods=400, freq="B")
    close = pd.Series(np.linspace(100, 140, 400), index=idx)                     # steady uptrend
    iso = idx.isocalendar()
    wk = pd.Series(iso["year"].to_numpy() * 100 + iso["week"].to_numpy())
    pos = ct.positions(close.reset_index(drop=True), 1, wk)
    assert pos[:252].sum() == 0                                                  # no 252-bar trend yet
    changes = np.flatnonzero(np.diff(pos)) + 1
    assert len(changes) and all(idx[i].weekday() == 4 for i in changes)          # set on a Friday close (net_daily lags it a bar)
    assert (pos[300:] == 1).all()                                                # long carry with the trend
    assert (ct.positions(close.reset_index(drop=True), -1, wk) == 0).all()      # short carry against it: flat
    cut = ct.positions(close.iloc[:350].reset_index(drop=True), 1, wk.iloc[:350].reset_index(drop=True))
    assert np.array_equal(cut[:-5], pos[:345])                                   # later bars never change earlier ones
