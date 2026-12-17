"""Ledger P&L sign conventions for debit and credit trades, on a temp database."""
import json

import pytest

from jarvis.markets import ledger
from jarvis.markets.data import store


@pytest.fixture
def tmp_db(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "_path", lambda: str(tmp_path / "m.db"))


def _advice(name, legs, net, kind, target, stop):
    key = "close_at_net_debit" if kind == "credit" else "close_at_net_credit"
    return {"status": "RECOMMEND", "symbol": "NIFTY",
            "recommendation": {"name": name, "legs": legs, "edge_per_lot": 100},
            "plan": {"entry": {"net": net, "type": kind}, "target": {key: target}, "stop": {key: stop}},
            "analytics": {"expiry": "30-Dec-2099", "lot_size": 65}}


def _chain(mids):
    return {"strikes": [{"strike": k, "call": {"mid": c}, "put": {"mid": p}} for k, (c, p) in mids.items()]}


def test_debit_trade_hits_target(tmp_db, monkeypatch):
    legs = [{"strike": 100.0, "type": "CE", "side": "BUY", "lots": 1, "price": 10.0}]
    rid = ledger.record(_advice("Long call", legs, 10.0, "debit", 16.0, 5.0))
    assert rid and ledger.record(_advice("Long call", legs, 10.0, "debit", 16.0, 5.0)) == rid  # recorded once
    monkeypatch.setattr("jarvis.markets.data.feeds.chain", lambda s, e=None: object())
    monkeypatch.setattr("jarvis.markets.options.chain_analytics.analyse", lambda c: _chain({100.0: (17.0, 1.0)}))
    assert ledger.score_open() == 1
    s = ledger.summary()
    assert s["closed"] == 1 and s["items"][0]["pnl_per_lot"] == pytest.approx((17 - 10) * 65)


def test_credit_trade_hits_stop(tmp_db, monkeypatch):
    legs = [{"strike": 100.0, "type": "PE", "side": "SELL", "lots": 1, "price": 8.0},
            {"strike": 90.0, "type": "PE", "side": "BUY", "lots": 1, "price": 3.0}]
    ledger.record(_advice("Bull put credit spread", legs, 5.0, "credit", 2.5, 10.0))
    monkeypatch.setattr("jarvis.markets.data.feeds.chain", lambda s, e=None: object())
    # Spread now costs 14 - 3 = 11 to buy back (>= stop 10): loss = 5 - 11 = -6 per unit.
    monkeypatch.setattr("jarvis.markets.options.chain_analytics.analyse", lambda c: _chain({100.0: (0, 14.0), 90.0: (0, 3.0)}))
    assert ledger.score_open() == 1
    item = ledger.summary()["items"][0]
    assert item["exit_reason"] == "stop" and item["pnl_per_lot"] == pytest.approx(-6 * 65)


def test_summary_counts_every_trade_not_the_newest_200(tmp_db):
    with ledger._lock, ledger._db() as con:
        ledger._init(con)
        con.executemany("INSERT INTO ledger (id, ts, symbol, strategy, status, pnl_per_lot) VALUES (?,?,'NIFTY','X','CLOSED',1.0)",
                        [(str(i), float(i)) for i in range(250)])
    s = ledger.summary()
    assert s["closed"] == s["by_strategy"][0]["n"] == 250 and len(s["items"]) == 50


def test_an_expired_trade_settles_on_the_expiry_close_not_on_the_next_expirys_chain(tmp_db, monkeypatch):
    """NSE drops a past expiry and answers with the nearest live one: 133 trades were closed on its quotes."""
    from datetime import datetime

    from jarvis.markets.data.nse import IST

    legs = [{"strike": 100.0, "type": "PE", "side": "BUY", "lots": 1, "price": 2.0}]
    adv = _advice("Long put", legs, 2.0, "debit", 4.0, 1.0)
    adv["analytics"]["expiry"] = "23-Nov-2026"
    ledger.record(adv)
    monkeypatch.setattr("jarvis.markets.data.feeds.chain", lambda s, e=None: object())
    monkeypatch.setattr("jarvis.markets.options.chain_analytics.analyse",
                        lambda c: {**_chain({100.0: (0, 14.5)}), "expiry": "29-Dec-2026"})
    bar = lambda d, close: {"time": datetime(2026, 11, d, 9, 15, tzinfo=IST).timestamp(), "close": close}  # noqa: E731
    bars = [bar(20, 99.0)]
    monkeypatch.setattr("jarvis.markets.data.yahoo.bars", lambda *a, **k: {"bars": bars})
    assert ledger.score_open() == 0                       # the expiry day's close is not published yet
    bars += [bar(23, 97.0), bar(24, 60.0)]
    assert ledger.score_open() == 1
    item = ledger.summary()["items"][0]
    assert item["exit_reason"] == "expiry" and item["pnl_per_lot"] == pytest.approx((3.0 - 2.0) * 65)


def test_a_chain_of_another_expiry_never_marks_a_live_trade(tmp_db, monkeypatch):
    legs = [{"strike": 100.0, "type": "CE", "side": "BUY", "lots": 1, "price": 10.0}]
    ledger.record(_advice("Long call", legs, 10.0, "debit", 16.0, 5.0))
    monkeypatch.setattr("jarvis.markets.data.feeds.chain", lambda s, e=None: object())
    monkeypatch.setattr("jarvis.markets.options.chain_analytics.analyse",
                        lambda c: {**_chain({100.0: (17.0, 1.0)}), "expiry": "29-Dec-2026"})
    assert ledger.score_open() == 0
