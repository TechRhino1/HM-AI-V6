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


def test_candidates_follow_their_bar_time_after_the_bars_file_rolls_forward(tmp_path, monkeypatch):
    """The daily refresh shifts the 365-day window; a stale bar_idx must not point at another day's bar."""
    (tmp_path / "real" / "EURUSD").mkdir(parents=True)
    (tmp_path / "sig").mkdir()
    t = pd.date_range("2026-01-01", periods=10, freq="h", tz="UTC")
    pd.DataFrame({"time": t[3:], "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "atr": 0.1}).to_parquet(
        tmp_path / "real" / "EURUSD" / "EURUSD_H1_365d.parquet")
    pd.DataFrame({"bar_idx": [1, 5], "time": [t[1], t[5]], "side": ["BUY", "SELL"]}).to_parquet(
        tmp_path / "sig" / "EURUSD_H1_365d_candidates.parquet")
    monkeypatch.setattr(A, "REAL_DIR", str(tmp_path / "real"))
    monkeypatch.setattr(A, "SIGNAL_DIR", str(tmp_path / "sig"))
    df, c = A.load_symbol("EURUSD", "H1", 365)
    assert list(c["side"]) == ["SELL"]                     # t[1] fell out of the window
    assert df["time"].iloc[c["bar_idx"].iloc[0]] == t[5]
