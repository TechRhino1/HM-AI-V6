"""Original-stop integrity, position reconstruction and historical conversion (cost audit 2026-12-03)."""
import sqlite3

import pandas as pd
import pytest

from jarvis.data.database import SQLiteTradeDB, _migration_9
from tools.research import trade_ledger as tl


def _deals(rows):
    cols = ["ticket", "order", "time", "type", "entry", "magic", "position_id", "volume", "price",
            "commission", "swap", "profit", "fee", "symbol"]
    return pd.DataFrame(rows, columns=cols)


def test_initial_sl_is_captured_at_order_creation_and_write_once(tmp_path):
    db = SQLiteTradeDB(str(tmp_path / "j.db"))
    db.log_trade(ticket=7, symbol="XAUUSD", action="BUY", entry=4200.0, sl=4190.0, tp=4225.0, volume=0.01,
                 score=60.0, regime="X", ev=0.1, position_id=7, origin="broker", execution_mode="demo")
    conn = sqlite3.connect(str(tmp_path / "j.db"))
    row = conn.execute("SELECT initial_sl, initial_sl_source, initial_sl_confidence FROM executed_trades").fetchone()
    assert row == (4190.0, "order_send", "high")
    conn.execute("UPDATE executed_trades SET sl = 4205.0")          # trailing the live stop is fine
    with pytest.raises(sqlite3.DatabaseError, match="write-once"):
        conn.execute("UPDATE executed_trades SET initial_sl = 4205.0")
    assert conn.execute("SELECT initial_sl FROM executed_trades").fetchone()[0] == 4190.0


def test_backfill_uses_verified_sources_never_sl_and_refuses_live_db(tmp_path):
    with pytest.raises(SystemExit):
        tl.backfill(tl.os.path.join(tl.REPO, "data", "jarvis_history.db"), _deals([]), pd.DataFrame())
    p = str(tmp_path / "copy.db")
    conn = sqlite3.connect(p)
    conn.execute("CREATE TABLE executed_trades (id INTEGER PRIMARY KEY, ticket INTEGER, position_id INTEGER, "
                 "symbol TEXT, action TEXT, entry_price REAL, sl REAL, timestamp TEXT)")
    conn.execute("CREATE TABLE sl_events (id INTEGER PRIMARY KEY, ticket INTEGER, old_sl REAL)")
    conn.executemany("INSERT INTO executed_trades VALUES (?,?,?,?,?,?,?,?)", [
        (1, 11, 11, "XAUUSD", "BUY", 4200.0, 4205.0, "2026-10-01T10:00:00+00:00"),   # order record exists
        (2, 22, 22, "XAUUSD", "BUY", 4200.0, 4201.0, "2026-10-01T11:00:00+00:00"),   # only an sl_event
        (3, 33, 33, "XAUUSD", "BUY", 4200.0, 4199.0, "2026-10-01T12:00:00+00:00"),   # nothing verified
    ])
    conn.execute("INSERT INTO sl_events VALUES (1, 22, 4188.0)")
    conn.commit()
    conn.close()
    deals = _deals([(1, 101, 0, 0, 0, 1, 11, 0.01, 4200.0, 0, 0, 0, 0, "GOLD.i#")])
    orders = pd.DataFrame({"ticket": [101], "sl": [4190.0], "price_open": [0.0], "type": [0]})
    monkey = tl._journal
    tl._journal = lambda since="": pd.DataFrame()
    try:
        counts = tl.backfill(p, deals, orders)
    finally:
        tl._journal = monkey
    got = sqlite3.connect(p).execute("SELECT id, initial_sl, initial_sl_source, initial_sl_confidence "
                                     "FROM executed_trades ORDER BY id").fetchall()
    assert got == [(1, 4190.0, "mt5_order", "high"), (2, 4188.0, "sl_events", "medium"), (3, None, None, None)]
    assert counts["unknown"] == 1                       # row 3's sl (4199) was NOT used


def test_position_rebuilt_across_partials_weighted_r_and_reconciliation(tmp_path):
    p = str(tmp_path / "copy.db")
    conn = sqlite3.connect(p)
    conn.execute("CREATE TABLE executed_trades (position_id INTEGER, ticket INTEGER, realized_pnl REAL, executor TEXT,"
                 " trade_style TEXT, strategy TEXT, timestamp TEXT, exit_reason TEXT)")
    _migration_9(conn)
    conn.execute("INSERT INTO executed_trades (position_id, ticket, realized_pnl, initial_sl, initial_sl_source) "
                 "VALUES (5, 5, 0.75, 4190.0, 'mt5_order')")
    conn.commit()
    conn.close()
    t0 = int(pd.Timestamp("2026-10-01 10:00").timestamp())
    # BUY 0.02 @4200, stop 4190 (risk $20 over 0.02 lot): half closed @4210 (+1R), half @4195 (-0.5R)
    deals = _deals([(1, 1, t0, 0, 0, 9, 5, 0.02, 4200.0, 0, 0, 0.0, 0, "GOLD.i#"),
                    (2, 2, t0 + 60, 1, 1, 9, 5, 0.01, 4210.0, 0, 0, 10.0, 0, "GOLD.i#"),
                    (3, 3, t0 + 120, 1, 1, 9, 5, 0.01, 4195.0, 0, -0.25, -5.0, 0, "GOLD.i#")])
    specs = {"GOLD.i#": {"currency_profit": "USD", "trade_contract_size": 100.0}}
    led = tl.ledger(p, deals, specs)
    assert len(led) == 1                                   # partials are not separate trades
    r = led.iloc[0]
    assert r["price_r"] == pytest.approx((0.01 * 10 - 0.01 * 5) / (0.02 * 10))   # +0.25R weighted
    assert r["net_ccy"] == pytest.approx(4.75) and r["initial_risk_ccy"] == pytest.approx(20.0)
    assert r["money_r"] == pytest.approx(4.75 / 20.0)
    assert not r["reconciled"]                             # the journal's 0.75 is one partial, not the position


def test_conversion_at_or_before_with_max_gap_never_today():
    c = tl.Converter()
    idx = pd.DatetimeIndex(["2026-10-01 10:00", "2026-10-01 10:01"])
    c._bars["EURUSD"] = pd.Series([1.10, 1.20], index=idx)
    c._bars["USDJPY"] = pd.Series([150.0, 151.0], index=idx)
    assert c.rate("EUR", pd.Timestamp("2026-10-01 10:00:30")) == 1.10          # at-or-before, not after
    assert c.rate("JPY", pd.Timestamp("2026-10-01 10:01:00")) == pytest.approx(1 / 151.0)
    assert c.rate("EUR", pd.Timestamp("2026-10-01 10:07:00")) is None           # 6 min stale -> unresolved
    assert c.rate("EUR", pd.Timestamp("2026-10-01 09:59:00")) is None           # nothing before
    assert c.rate("XYZ", pd.Timestamp("2026-10-01 10:00")) is None and c.rate("USD", pd.Timestamp(0)) == 1.0
