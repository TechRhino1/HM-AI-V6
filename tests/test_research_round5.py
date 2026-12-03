"""tools/research/round5.py rule logic on constructed bars (not market data): noise band, PM-fix timing."""
import numpy as np
import pandas as pd

from tools.research import round5 as r5


def _bars(days, start="09:00", end="16:30"):
    """M5 bars on the broker clock (New York + 7 h) for the given New York dates, flat at 100."""
    idx = pd.DatetimeIndex([t for d in days for t in pd.date_range(f"{d} {start}", f"{d} {end}", freq="5min")])
    df = pd.DataFrame({"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0, "spread": 1.0},
                      index=idx + pd.Timedelta(hours=7))
    return df, idx


def test_noise_band_enters_on_a_half_hour_breach_and_is_flat_at_the_close():
    days = pd.bdate_range("2026-01-05", periods=16).strftime("%Y-%m-%d")
    df, ny = _bars(days)
    assert r5.noise_trades(df, r5.NY, 570, 960) == []                       # flat prices: never outside the band
    up = (ny.normalize() == pd.Timestamp(days[-1])) & (ny >= pd.Timestamp(f"{days[-1]} 10:25"))
    df.loc[up, ["close", "high"]] = 101.0                                   # the 10:25 bar closes above the band
    (e, x, side, stop), = r5.noise_trades(df, r5.NY, 570, 960)
    assert side == 1 and np.isnan(stop)
    assert ny[e] == pd.Timestamp(f"{days[-1]} 10:30") and ny[x] == pd.Timestamp(f"{days[-1]} 16:00")
    df.loc[up, ["close", "low"]] = 99.0
    assert [t[2] for t in r5.noise_trades(df, r5.NY, 570, 960)] == [-1]     # mirrored: short below the band


def test_noise_band_needs_14_prior_sessions():
    days = pd.bdate_range("2026-01-05", periods=14).strftime("%Y-%m-%d")
    df, ny = _bars(days)
    df.loc[ny >= pd.Timestamp(f"{days[-1]} 10:25"), "close"] = 101.0
    assert r5.noise_trades(df, r5.NY, 570, 960) == []                       # only 13 sessions before this one


def test_pm_fix_follows_london_time_when_the_dst_weeks_differ():
    df, ny = _bars(["2026-01-14", "2026-03-16"], "00:00", "23:55")         # 16 March: US on DST, UK not yet
    trades = r5.pm_fix_trades(df.index)
    assert [(str(ny[e].time()), str(ny[x].time()), s) for e, x, s, _ in trades] == \
        [("09:55:00", "10:10:00", -1), ("10:55:00", "11:10:00", -1)]
