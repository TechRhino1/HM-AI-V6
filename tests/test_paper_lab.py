"""forward_tests/paper_lab.py: paper-only journals of the Round 4 published rules (no order code)."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from jarvis.forward_tests import paper_lab as pl

R = {r.name: r for r in pl.RULES}
utc = lambda *a: datetime(*a, tzinfo=timezone.utc)


def test_entry_windows_follow_local_time_and_weekday():
    r = R["eurusd_ny_long"]                                   # 16:00 London, Mon-Fri
    assert pl.entry_day(r, utc(2026, 12, 3, 16, 0)) == "2026-12-03"       # winter: London = UTC
    assert pl.entry_day(r, utc(2026, 12, 3, 16, 30)) is None              # window missed
    assert pl.entry_day(r, utc(2026, 7, 2, 15, 0)) == "2026-07-02"        # summer: London = UTC+1
    assert pl.entry_day(r, utc(2026, 12, 5, 16, 0)) is None               # Saturday
    assert pl.entry_day(R["btc_weekend_high"], utc(2026, 12, 4, 21, 0)) == "2026-12-04"   # Fri 16:00 New York


def test_exit_times():
    assert pl.exit_time(R["eurusd_ny_long"], utc(2026, 12, 3, 16, 0)) == utc(2026, 12, 3, 21, 55)   # 16:55 NY
    assert pl.exit_time(R["btc_weekend_high"], utc(2026, 12, 4, 21, 0)) == utc(2026, 12, 7, 15, 0)  # Mon 10:00 NY
    assert pl.exit_time(R["us500_turnaround_tue"], utc(2026, 12, 7, 21, 5)) == utc(2026, 12, 8, 21, 0)
    assert pl.exit_time(R["btc_late_utc"], utc(2026, 12, 3, 21, 1)) == utc(2026, 12, 3, 23, 0)


def test_btc_us_hours_short_is_same_day_and_weekdays_only():
    r = R["btc_us_hours_short"]
    assert r.side == "SELL"
    assert pl.entry_day(r, utc(2026, 12, 8, 14, 30)) == "2026-12-08"        # Tue 09:30 New York (EST)
    assert pl.entry_day(r, utc(2026, 12, 5, 14, 30)) is None                # Saturday
    assert pl.exit_time(r, utc(2026, 12, 8, 14, 31)) == utc(2026, 12, 8, 21, 0)   # 16:00 NY, before rollover
    assert pl.nights(utc(2026, 12, 8, 14, 31), utc(2026, 12, 8, 21, 0), 7) == 0   # no swap night


def test_conditions_and_crypto_swap_nights():
    assert pl.CONDS["high10"](101.0, [100.0] * 10) and not pl.CONDS["high10"](99.0, [100.0] * 10)
    assert not pl.CONDS["high10"](101.0, [100.0] * 9)                     # too few bars: no trade
    assert pl.CONDS["down1"](99.0, [100.0]) and not pl.CONDS["down1"](99.5, [100.0])
    fri, mon = utc(2026, 12, 4, 21, 0), utc(2026, 12, 7, 15, 0)
    assert pl.nights(fri, mon, 7) == 3                                    # crypto pays Fri, Sat, Sun
    assert pl.nights(fri, mon, 3) == 1                                    # FX: Friday only


def test_short_books_bid_to_ask_with_swap():
    info = SimpleNamespace(swap_long=-7.0, swap_short=1.0, swap_mode=0, point=1e-5, trade_contract_size=1e5,
                           swap_rollover3days=3)
    o = {"entry_utc": utc(2026, 12, 3, 8, 0).isoformat(), "entry_px": 1.1000}
    row = pl.net_row(R["eurusd_eu_short"], o, 1.0989, utc(2026, 12, 3, 16, 0), info)
    assert row["gross_pct"] == pytest.approx((1.1 / 1.0989 - 1) * 100, abs=1e-4) and row["net_pct"] == row["gross_pct"]


def test_noise_want_matches_the_research_rule_on_constructed_bars():
    import numpy as np
    import pandas as pd
    from tools.research import round5 as r5
    days = pd.bdate_range("2026-01-05", periods=18).strftime("%Y-%m-%d")
    idx = pd.DatetimeIndex([t for d in days for t in pd.date_range(f"{d} 09:00", f"{d} 16:30", freq="5min")])
    px = 100.0 * np.exp(np.cumsum(np.random.default_rng(7).normal(0, 0.002, len(idx))))
    df = pd.DataFrame({"open": np.r_[100.0, px[:-1]], "close": px}, index=idx)
    last = idx.normalize() == pd.Timestamp(days[-1])
    held, e, live = 0, None, []                              # replay the live decisions over the last session
    for t in idx[last]:
        tc = t + pd.Timedelta(minutes=5)
        if tc.minute % 30 == 0 and pd.Timestamp(f"{days[-1]} 10:00") <= tc < pd.Timestamp(f"{days[-1]} 16:00"):
            w = pl.noise_want(df[df.index <= t])
            if w != held:
                if held:
                    live.append((e, tc, held))
                held, e = w, tc
    if held:
        live.append((e, pd.Timestamp(f"{days[-1]} 16:00"), held))
    bro = df.assign(high=df[["open", "close"]].max(axis=1), low=df[["open", "close"]].min(axis=1), spread=1.0)
    bro.index = idx + pd.Timedelta(hours=7)
    research = [(idx[a], idx[b], s) for a, b, s, _ in r5.noise_trades(bro, r5.NY, 570, 960) if last[a]]
    assert live and live == research
    assert pl.noise_want(df[df.index < pd.Timestamp(days[13])]) is None   # under 14 prior sessions: no band


def test_round_trip_journals_and_sends_no_orders(tmp_path, monkeypatch):
    from jarvis.forward_tests import research_leads
    monkeypatch.setattr(research_leads, "forward_test_enabled", lambda o: True)
    tick = {"ask": 1.1001, "bid": 1.1000, "age_s": 1}
    orch = SimpleNamespace(mt5_client=SimpleNamespace(get_tick=lambda s: tick))   # no order method, no data feed
    lab = pl.PaperLab(orch, state_dir=str(tmp_path))
    monkeypatch.setattr(lab, "_symbol_info", lambda s: None)
    clock = {"t": utc(2026, 12, 3, 16, 5)}                                # Thu: only eurusd_ny_long is in window
    monkeypatch.setattr(pl, "datetime", SimpleNamespace(now=lambda tz: clock["t"], fromisoformat=datetime.fromisoformat))
    lab.step()
    assert [k for k, v in lab.state.items() if v["open"]] == ["eurusd_ny_long"]
    assert lab.state["eurusd_ny_long"]["open"]["entry_px"] == 1.1001
    tick.update(ask=1.1012, bid=1.1011)
    clock["t"], lab._last_check = utc(2026, 12, 3, 21, 56), 0.0           # after 16:55 NY
    lab.step()
    row = json.loads((tmp_path / "lab_eurusd_ny_long_shadow.jsonl").read_text().strip())
    assert row["gross_pct"] == round((1.1011 / 1.1001 - 1) * 100, 4)
    assert not any(v["open"] for v in lab.state.values())
    lab._last_check = 0.0
    lab.step()                                                            # same day: no second trade
    assert not any(v["open"] for v in lab.state.values())
    sb = {r["rule"]: r for r in pl.scoreboard(str(tmp_path))}
    assert sb["eurusd_ny_long"]["trades"] == 1 and sb["wti_thu_fri"]["trades"] == 0
