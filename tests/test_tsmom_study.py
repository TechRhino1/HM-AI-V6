"""tools/tsmom_study.py: signal, vol sizing and cost accounting.

The OHLC table below is a hand-written UNIT-TEST FIXTURE, not market data: three Mon-Fri weeks
of a close that rises 100 -> 114, stamped like MT5 D1 bars (broker midnight = 22:00 UTC the day
before). It exercises arithmetic only; no result in any report comes from it.
"""
import math

import numpy as np
import pandas as pd
import pytest

import tools.tsmom_study as ts

# UNIT-TEST FIXTURE (hand-written; not market data)
_CLOSES = [100, 101, 103, 102, 104, 105, 107, 106, 108, 109, 111, 110, 112, 113, 114]
_DATES = pd.bdate_range("2026-01-05", periods=15)   # Mon 5 Jan .. Fri 23 Jan 2026
FIXTURE = pd.DataFrame({
    "time": (_DATES - pd.Timedelta(hours=2)).tz_localize("UTC"),   # 22:00 UTC the previous evening
    "open": [c - 0.5 for c in _CLOSES], "high": [c + 1.0 for c in _CLOSES],
    "low": [c - 1.0 for c in _CLOSES], "close": [float(c) for c in _CLOSES],
})
SPEC = {"bars_per_year": 252, "spread_points": 10, "point": 0.01, "contract": 1.0,
        "swap_mode": 1, "swap_long": -5.0, "swap_short": 2.0, "rollover3days": 3}   # triple on Wednesday


def test_broker_dates_map_utc_evening_to_next_day():
    assert list(ts.broker_dates(FIXTURE["time"])) == list(_DATES)


def test_signal_is_sign_of_trailing_return():
    c = pd.Series([10.0, 11, 12, 11, 9, 10])
    s = ts.tsmom_signal(c, 2)
    assert s.iloc[:2].isna().all()
    assert list(s.iloc[2:]) == [1.0, 0.0, -1.0, -1.0]   # 12/10, 11/11, 9/12, 10/11


def test_vol_weight_targets_vol_and_atr_cap_binds(monkeypatch):
    monkeypatch.setattr(ts, "VOL_WINDOW", 3)
    c = pd.Series(_CLOSES, dtype=float)
    vol = c.pct_change().rolling(3).std() * math.sqrt(252)
    uncapped = ts.vol_weight(c, 252, pd.Series(1e-9, index=c.index), cap_pct=1.0)
    assert np.allclose(uncapped.iloc[3:], 0.10 / vol.iloc[3:])
    capped = ts.vol_weight(c, 252, pd.Series(0.05, index=c.index), cap_pct=1.0)   # 1 ATR = 5% of price
    assert np.allclose(capped.iloc[3:], np.minimum(0.10 / vol.iloc[3:], 0.01 / 0.05))
    assert (capped.iloc[3:] <= 0.2 + 1e-12).all()


def test_swap_frac_units():
    assert ts.swap_frac(100.0, -5.0, 1, 0.01, 1.0) == pytest.approx(-0.0005)       # points
    assert ts.swap_frac(200.0, -4.0, 3, 0.01, 10.0) == pytest.approx(-0.002)       # money per lot
    with pytest.raises(ValueError):
        ts.swap_frac(1.0, 1.0, 9, 0.01, 1.0)


def test_simulate_cost_accounting(monkeypatch):
    monkeypatch.setattr(ts, "VOL_WINDOW", 3)
    monkeypatch.setattr(ts, "ATR_WINDOW", 3)
    sim = ts.simulate(FIXTURE, 2, SPEC, cap_pct=100.0)
    full = FIXTURE.assign(date=_DATES).set_index("date")
    s = sim.set_index("date")
    w = s["w"]

    # weight is set only at the last bar of a week (Fridays) and never on the unfinished last week
    changes = w[w.diff().fillna(w.iloc[0]) != 0]
    assert all(d.weekday() == 4 for d in changes.index)
    assert w.iloc[-1] == w.iloc[-6]              # Fri 23 Jan (last bar) did not rebalance
    assert (w > 0).any() and (w >= 0).all()      # rising fixture -> long only

    ref = 114.0
    spread_frac = 10 * 0.01 / ref
    dw = w.diff().fillna(w.iloc[0]).abs()
    assert np.allclose(s["spread_cost"], dw * spread_frac)

    nights = np.where(s.index.weekday == 2, 3, 1)
    assert np.allclose(s["swap"], -5 * 0.01 / ref * w * nights)   # long -> swap_long, triple Wednesday
    assert (s["swap"][(s.index.weekday == 2) & (w > 0)] < 0).any()

    r = full["close"].pct_change().reindex(s.index)
    assert np.allclose(s["gross"].iloc[1:], (w.shift(1) * r).iloc[1:])   # held from the previous close
    assert np.allclose(s["net"], s["gross"] - s["spread_cost"] + s["swap"])


def test_short_position_uses_swap_short(monkeypatch):
    monkeypatch.setattr(ts, "VOL_WINDOW", 3)
    monkeypatch.setattr(ts, "ATR_WINDOW", 3)
    falling = FIXTURE.copy()
    for col in ("open", "high", "low", "close"):
        falling[col] = 300.0 - FIXTURE[col]
    s = ts.simulate(falling, 2, SPEC, cap_pct=100.0).set_index("date")
    assert (s["w"] < 0).any() and (s["w"] <= 0).all()
    held = s["w"] < 0
    assert (s.loc[held, "swap"] > 0).all()   # swap_short = +2 points is a credit
