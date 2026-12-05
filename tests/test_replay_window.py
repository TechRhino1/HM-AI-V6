"""The replay window keeps the last trading day."""
import pandas as pd

from jarvis.market.data_feed import style_timeframe_set
from tools.backtests.run_mode_backtest import style_window


def test_replay_window_keeps_the_last_day():
    # The last D1 bar is stamped at its open; the bars inside that day are still in the window.
    last = {"D1": "2026-12-03 22:00", "H4": "2026-12-04 18:00", "H1": "2026-12-04 21:00",
            "M15": "2026-12-04 21:45", "M5": "2026-12-04 21:55", "M1": "2026-12-04 21:59"}
    frames = {tf: pd.DataFrame({"time": pd.to_datetime(["2026-11-01 00:00", last[tf]], utc=True)})
              for tf in style_timeframe_set("DAY_TRADING")}
    _, end, missing = style_window(frames, "DAY_TRADING")
    assert not missing and end >= pd.Timestamp("2026-12-04 21:45", tz="UTC")
