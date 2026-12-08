from datetime import date

import pandas as pd

from tools.research.round6 import _broker, is_gotobi


def test_gotobi_days():
    assert is_gotobi(date(2020, 11, 10))        # Tue, day 10
    assert is_gotobi(date(2020, 11, 25))        # Wed, day 25
    assert not is_gotobi(date(2020, 11, 12))    # Thu, not a gotobi date
    assert not is_gotobi(date(2020, 11, 30))    # Mon: the paper excludes Mondays
    assert is_gotobi(date(2020, 11, 13))        # Fri before Sun 15th
    assert not is_gotobi(date(2020, 11, 14))    # Sat


def test_jst_to_broker_clock():
    # 03:00 JST = 18:00 UTC the day before; broker = New York + 7 h
    assert _broker(pd.Timestamp("2020-11-10 03:00", tz="Asia/Tokyo")) == pd.Timestamp("2020-11-09 20:00")  # EST
    assert _broker(pd.Timestamp("2020-07-10 03:00", tz="Asia/Tokyo")) == pd.Timestamp("2020-07-09 21:00")  # EDT
