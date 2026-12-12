"""Backtest 2026-12-12: the engine backtest (the weekly revalidation's evidence) must take only trades live can take.

Live closes every engine position 15 min before the 17:00 New York rollover and takes no entry within
30 min of it (position_monitor ROLLOVER_FLATTEN, orchestrator ROLLOVER_FLAT), and refuses entries in the
hour blackouts (signal_scan.live_hour_vetoes). The backtest did neither: in the holdout replay of
reports/staging/cells/d457be9e3ed5, 62-77% of DAY_TRADING/SWING/H4_SWING trades held through a rollover,
and those carried trades were the profitable ones (+0.13R vs -0.11R).
"""
import pandas as pd
import pytest


@pytest.mark.parametrize("bar,nxt,tf,expect", [
    # US summer time (rollover 21:00 UTC)
    ("2026-10-28 20:30", "2026-10-28 20:45", 15, (True, True)),    # ends 16:45 NY: flatten, no entry
    ("2026-10-28 20:15", "2026-10-28 20:30", 15, (False, True)),   # ends 16:30 NY: 30 min left, no entry
    ("2026-10-28 20:00", "2026-10-28 20:15", 15, (False, False)),  # ends 16:15 NY: room left
    ("2026-10-28 19:00", "2026-10-28 20:00", 60, (True, False)),   # H1: the next bar spans 16:45 NY
    # after the US clock change on 2026-11-01 (rollover 22:00 UTC): a fixed UTC hour would be wrong here
    ("2026-11-04 20:00", "2026-11-04 21:00", 60, (True, False)),
    ("2026-11-04 19:00", "2026-11-04 20:00", 60, (False, False)),
    ("2026-11-04 16:00", "2026-11-04 20:00", 240, (True, False)),  # H4: the 20-24 UTC bar holds 17:00 NY
    ("2026-11-04 21:30", "2026-11-04 21:45", 15, (True, True)),    # every symbol, crypto included
    ("2026-11-04 12:00", "2026-11-04 22:00", 60, (True, False)),   # a data gap past the rollover flattens
])
def test_rollover_rules(bar, nxt, tf, expect):
    from jarvis.backtesting.engine import rollover_rules
    assert rollover_rules(pd.Timestamp(bar), pd.Timestamp(nxt), tf) == expect


def test_rollover_rules_follow_the_live_setting(monkeypatch):
    from jarvis.backtesting.engine import rollover_rules
    from jarvis.config.settings import SETTINGS
    monkeypatch.setattr(SETTINGS.monitor_layers, "rollover_flatten", "shadow")
    assert rollover_rules(pd.Timestamp("2026-10-28 20:30"), pd.Timestamp("2026-10-28 20:45"), 15) == (False, False)


@pytest.mark.parametrize("symbol,bar,tf,blocked", [
    ("EURUSD", "2026-11-04 20:45", 15, True),    # fills at 21:00 UTC: rollover blackout
    ("EURUSD", "2026-11-04 09:45", 15, False),
    ("BTCUSD", "2026-11-04 20:45", 15, False),   # crypto trades round the clock
    ("EURUSD", "2026-11-04 04:00", 60, True),    # fills at 05:00 UTC: Asian blackout
    ("USDJPY", "2026-11-04 04:00", 60, False),   # Asian pair
])
def test_entry_hour_veto_uses_the_fill_time(symbol, bar, tf, blocked):
    from jarvis.backtesting.engine import entry_hour_vetoes
    assert bool(entry_hour_vetoes(symbol, pd.Timestamp(bar), tf)) is blocked


def _btc_run(monkeypatch, mode):
    import os
    from jarvis.backtesting.engine import BacktestEngine
    from jarvis.config.paths import DATA_DIR
    from jarvis.config.settings import SETTINGS
    p = os.path.join(DATA_DIR, "market", "real", "BTCUSD", "BTCUSD_H1_365d.parquet")
    if not os.path.exists(p):
        pytest.skip("no cached BTCUSD H1 bars")
    df = pd.read_parquet(p)
    df["time"] = pd.to_datetime(df["time"], utc=True).dt.tz_localize(None)
    df = df[(df["time"] >= "2026-10-01") & (df["time"] < "2026-11-15")].reset_index(drop=True)
    if len(df) < 900:  # the rolling 365-day cache has moved past this slice
        pytest.skip("Oct-Nov 2026 BTCUSD H1 bars no longer cached")
    monkeypatch.setattr(SETTINGS.monitor_layers, "rollover_flatten", mode)
    return BacktestEngine().run_backtest(df_h1=df, symbol="BTCUSD", start_bar_idx=100, timeframe="H1")


def _carried(trades):
    from jarvis.backtesting.engine import _utc
    from jarvis.market.sessions import next_rollover
    return [t for t in trades if _utc(t["exit_time"]) >= _utc(next_rollover(_utc(t["open_time"]).to_pydatetime()))]


def test_engine_run_holds_no_trade_through_a_rollover(monkeypatch):
    """A real run on cached MT5 bars (crypto, so the hour blackouts do not empty it)."""
    res = _btc_run(monkeypatch, "enforce")
    assert res["trades"], "no trades: the check below would pass vacuously"
    assert _carried(res["trades"]) == []
    assert res["rejection_stats"].get("ROLLOVER_ENTRY_CUTOFF", 0) > 0


def test_the_same_run_carries_trades_without_the_rule(monkeypatch):
    """The check above can fail: with the rule off, the same bars hold trades through a rollover."""
    assert _carried(_btc_run(monkeypatch, "shadow")["trades"])
