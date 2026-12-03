"""Rule logic of research round 3 (tools/research/round3.py) on hand-built timestamps: which bars a rule
enters and exits on, and that every signal uses only what was known before the entry."""
import numpy as np
import pandas as pd

from tools.research import round3 as T


def _m5(start, end):
    return pd.date_range(start, end, freq="5min")


def test_prefomc_window_is_24h_before_to_15min_before_and_skips_gaps():
    idx = _m5("2024-01-29 00:00", "2024-02-02 00:00")
    st = pd.Timestamp("2024-01-31 21:00")                       # statement on the broker clock
    (e, x, side, stop), = T.fomc_trades(idx, [st])
    assert idx[e] == pd.Timestamp("2024-01-30 21:00") and idx[x] == pd.Timestamp("2024-01-31 20:45")
    assert side == 1 and np.isnan(stop)
    gap = idx[(idx < "2024-01-30 20:00") | (idx >= "2024-01-30 22:00")]   # no bar at the entry time
    (e, _, _, _), = T.fomc_trades(gap, [st])
    assert gap[e] == pd.Timestamp("2024-01-30 22:00")           # first bar at or after
    assert T.fomc_trades(idx, [pd.Timestamp("2024-03-01 21:00")]) == []   # beyond the data: no trade


def test_month_end_days_drops_the_incomplete_final_month():
    idx = pd.DatetimeIndex(["2024-01-30 10:00", "2024-01-31 10:00", "2024-02-28 10:00", "2024-02-29 10:00",
                            "2024-03-01 10:00"])
    assert list(T.month_end_days(idx)) == [pd.Timestamp("2024-01-31"), pd.Timestamp("2024-02-29")]


def test_month_signal_uses_closes_before_the_entry_day_only():
    c = pd.Series([100.0, 104.0, 103.0, 90.0],
                  index=pd.to_datetime(["2024-01-31", "2024-02-27", "2024-02-28", "2024-02-29"]))
    assert T.month_signal(pd.Timestamp("2024-02-29"), c) == 1    # 103 vs 100; the 90 close on the day is unseen
    assert T.month_signal(pd.Timestamp("2024-02-29"), c.replace(103.0, 99.0)) == -1
    assert T.month_signal(pd.Timestamp("2024-01-31"), c) == 0    # no previous month


def test_month_end_trade_runs_noon_to_4pm_london_in_winter_and_summer():
    us = pd.Series([100.0, 101.0, 102.0, 99.0, 110.0, 98.0],   # June: 99 vs 102 = down; the 110 on the day is unseen
                   index=pd.to_datetime(["2023-12-29", "2024-01-30", "2024-01-31", "2024-06-27", "2024-06-28",
                                         "2024-07-31"]))
    idx = _m5("2024-01-30 00:00", "2024-02-02 00:00").append(_m5("2024-06-27 00:00", "2024-07-03 00:00"))
    (e1, x1, s1, _), (e2, x2, s2, _) = T.month_end_trades(idx, us)
    # broker clock = New York + 7 h: London 12:00 is 14:00 broker in January (and in June: both on DST)
    assert (idx[e1], idx[x1], s1) == (pd.Timestamp("2024-01-31 14:00"), pd.Timestamp("2024-01-31 18:00"), 1)
    assert (idx[e2], idx[x2], s2) == (pd.Timestamp("2024-06-28 14:00"), pd.Timestamp("2024-06-28 18:00"), -1)


def test_true_res_from_reads_the_validation_report():
    start = T.true_res_from()
    assert all(s in start for s in T.FRESH)
    assert start["CHINAHCASH"] == pd.Timestamp("2020-04-01") and start["JP225CASH"] == pd.Timestamp("2016-10-01")
