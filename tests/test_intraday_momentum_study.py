import pandas as pd

from tools import intraday_momentum_study as ims


def _bar(et: str, o: float, c: float, spread: int = 100):
    return {"time": pd.Timestamp(et, tz="America/New_York").tz_convert("UTC"), "open": o, "high": max(o, c),
            "low": min(o, c), "close": c, "tick_volume": 1, "spread": spread, "real_volume": 0}


def test_daily_table_signal_trade_and_cost_are_dst_exact():
    # Mon 2026-03-09 is the first EDT day: 09:30 ET = 13:30 UTC (it was 14:30 UTC the Friday before).
    df = pd.DataFrame([
        _bar("2026-03-06 15:30", 100.0, 100.0),                      # Fri 16:00 close = 100
        _bar("2026-03-09 09:30", 100.5, 101.0),                      # 10:00 price 101 -> r1 +1%
        _bar("2026-03-09 15:00", 101.0, 101.0),
        _bar("2026-03-09 15:30", 102.0, 101.0, spread=150),          # last half hour -0.98%
    ])
    tab = ims.daily_table(df, spread_now_points=120, point=0.01)
    assert len(tab) == 1
    row = tab.iloc[0]
    assert abs(row["primary"] - 0.01) < 1e-12 and abs(row["r_last"] - (101 / 102 - 1)) < 1e-12
    assert abs(row["cost"] - 1.5 / 102) < 1e-12                       # max(bar 150, now 120) points
    r = ims.trade_returns(tab, "primary")
    assert abs(r.iloc[0] - ((101 / 102 - 1) - 1.5 / 102)) < 1e-12     # long on +r1, loses move and spread


def test_tsmom_side_uses_only_closed_d1_bars():
    t0 = pd.Timestamp("2025-01-01 22:00", tz="UTC")
    d1 = pd.DataFrame({"time": [t0 + pd.Timedelta(days=i) for i in range(ims.TSMOM_LOOKBACK + 2)],
                       "close": [100.0] * (ims.TSMOM_LOOKBACK + 1) + [50.0]})
    last_open = d1["time"].iloc[-1]
    assert ims.tsmom_side(d1, last_open + pd.Timedelta(hours=1)) == 0.0   # 50 bar not closed: flat history
    assert ims.tsmom_side(d1, last_open + pd.Timedelta(days=1, hours=1)) == -1.0
