"""tools/audit_trade_quality: swap is charged over the broker-day nights a trade is held; unknown symbols fail loud."""
import json
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import audit_trade_quality as A  # noqa: E402


def test_nights_follow_the_new_york_5pm_rollover():
    t = pd.to_datetime(["2026-12-07 21:00", "2026-12-07 22:00",   # Mon 16:00 / 17:00 New York
                        "2026-12-11 21:00", "2026-12-14 22:00"], utc=True)   # Fri 16:00 NY, Mon 17:00 NY
    d = A.nights_index(pd.DataFrame({"time": t}))
    assert d[1] - d[0] == 1          # crossing 17:00 New York is one night
    assert d[3] - d[2] == 4          # Fri before the roll -> Mon after it: Fri, Sat, Sun, Mon rolls


def test_unknown_symbol_has_no_silent_zero_swap(tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / "real" / "broker_specs.json").write_text(json.dumps({"symbols": {"EURUSD#": {"swap_mode": 0}}}))
    assert A.broker_swap(str(tmp_path), "EURUSD")["swap_mode"] == 0
    with pytest.raises(KeyError):
        A.broker_swap(str(tmp_path), "SOLUSD")
