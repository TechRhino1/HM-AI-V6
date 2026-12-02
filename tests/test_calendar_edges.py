"""tools/calendar_edge_study.py: the windows cover exactly the pre-registered bars, decided one bar ahead."""
import numpy as np
import pandas as pd

from tools import calendar_edge_study as ce


def test_window_is_held_over_exactly_the_pre_registered_bars():
    idx = pd.date_range("2026-11-30 00:00", "2026-12-01 23:45", freq="15min")         # Mon, Tue (broker clock)
    pos = ce.window_pos(pd.DataFrame(index=idx), "09:00", "15:15", -1)
    held = pd.Series(np.concatenate([[0.0], pos[:-1]]), index=idx)                        # what net_daily holds
    on = held[held != 0].index
    assert (held[held != 0] == -1).all()
    assert on.min().strftime("%H:%M") == "09:00" and on.max().strftime("%H:%M") == "15:00"  # 15:00-15:15 is the last
    assert len(on) == 2 * 25                                                              # 6h15 per day, both days


def test_turn_of_month_holds_last_four_and_first_three_days():
    idx = pd.bdate_range("2026-01-01", "2026-03-31")
    held = np.concatenate([[0.0], ce.tom_pos(pd.DataFrame(index=idx))[:-1]])
    days = idx[held == 1]
    assert list(days[days.month == 2].day) == [2, 3, 4, 24, 25, 26, 27]
