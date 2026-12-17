"""Adviser guards: strategies whose own record is losing are held, and no stock trade is held through results."""
import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from jarvis.markets import inst, ledger
from jarvis.markets.adviser import fno
from jarvis.markets.data import store, tradingview
from jarvis.markets.data.nse import SourceError
from jarvis.markets.equities import service
from jarvis.markets.options.pricing import black76

BUY2 = [{"strike": 105.0, "type": "CE", "side": "BUY", "lots": 1, "price": 1.0},
        {"strike": 95.0, "type": "PE", "side": "BUY", "lots": 1, "price": 1.0}]
SPREAD = [{"strike": 100.0, "type": "PE", "side": "SELL", "lots": 1, "price": 3.0},
          {"strike": 95.0, "type": "PE", "side": "BUY", "lots": 1, "price": 1.0}]
PROV = {"source": "test-fixture", "kind": "eod", "as_of": 1.0}
EXPIRY = datetime.now() + timedelta(days=30)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "_path", lambda: str(tmp_path / "m.db"))
    service._cache.clear()


def _closed(name, legs, pnls, repeats=1, days_ago=1):
    with ledger._lock, ledger._db() as con:
        ledger._init(con)
        con.executemany(
            "INSERT INTO ledger (id, ts, symbol, strategy, expiry, legs, status, closed_ts, pnl_per_lot) VALUES (?,?,?,?,?,?,'CLOSED',?,?)",
            [(f"{name}{i}-{r}-{days_ago}", 1.0, f"S{i}", name, "30-Dec-2099", json.dumps(legs), time.time() - days_ago * 86400, p)
             for i, p in enumerate(pnls) for r in range(repeats)])


LOSING = [-5000.0 + 100 * (i % 5) for i in range(20)]


def test_a_losing_strategy_is_held_with_its_record_in_the_reason():
    _closed("Long strangle", BUY2, LOSING)
    why = ledger.held("Long strangle", BUY2)
    assert "20 ideas" in why and "-4,800" in why


def test_the_hold_covers_the_same_bet_under_another_name_but_not_other_structures():
    _closed("Long strangle", BUY2, LOSING)
    assert ledger.held("Long straddle", BUY2)
    assert ledger.held("Bull put credit spread", SPREAD) is None


def test_repeats_of_one_idea_count_once():
    _closed("Long strangle", BUY2, LOSING[:5], repeats=10)
    assert ledger.held("Long strangle", BUY2) is None


def test_a_loss_within_chance_is_not_held():
    _closed("Bull put credit spread", SPREAD, [1000.0, -1100.0] * 15)
    assert ledger.held("Bull put credit spread", SPREAD) is None


def test_the_hold_ends_when_the_losses_are_older_than_the_window():
    _closed("Long strangle", BUY2, LOSING, days_ago=61)
    assert ledger.held("Long strangle", BUY2) is None


# ---------------------------------------------------------------- the adviser itself

def _analysis(symbol):
    t = 30 / 365
    strikes = []
    for k in range(70, 131, 5):
        row = {"strike": float(k)}
        for side, ce in (("call", True), ("put", False)):
            mid = black76(100.0, float(k), t, 0.20, ce)
            row[side] = {"bid": mid * 0.998, "ask": mid * 1.002, "mid": mid, "iv": 20.0, "oi": 1, "volume": 1, "spread_pct": 0.4}
        strikes.append(row)
    wall = [{"strike": 110.0, "oi": 1}]
    return {"symbol": symbol, "expiry": EXPIRY.strftime("%d-%b-%Y"), "strikes": strikes, "atm_strike": 100.0, "atm_iv": 20.0,
            "forward": 100.0, "spot": 100.0, "lot_size": 100, "years_to_expiry": t, "days_to_expiry": 30.0, "max_pain": 100.0,
            "expected_move": {"one_sd": 5.7, "one_sd_pct": 5.7}, "pcr": {"oi": 1.0}, "positioning": {"bias": "balanced"},
            "walls": {"resistance": wall, "support": wall}}


@pytest.fixture
def adviser(monkeypatch):
    prov = SimpleNamespace(to_dict=lambda: dict(PROV))
    monkeypatch.setattr(fno.feeds, "chain", lambda s, e=None: SimpleNamespace(prov=prov, symbol=s))
    monkeypatch.setattr(fno.chain_analytics, "analyse", lambda c: _analysis(c.symbol))
    monkeypatch.setattr(fno.volatility, "regime", lambda s, iv: {"available": True, "forecast_vol": 0.40, "iv_minus_rv20": -20.0})
    monkeypatch.setattr(fno.expiry, "desk", lambda an: {})
    monkeypatch.setattr(fno, "_institutional", lambda *a: {})
    monkeypatch.setattr("jarvis.markets.signals.direction.validated_view", lambda *a: {"validated": False})
    return fno.advise


def _calendar(monkeypatch, nse_days=None, nse_ok=True, tv_days=None, tv_ok=True, purpose="Financial Results"):
    day = lambda n: (EXPIRY + timedelta(days=n)).date().isoformat()  # noqa: E731
    up = [] if nse_days is None else [{"symbol": "INFY", "purpose": purpose, "date": day(nse_days), "is_results": "Results" in purpose}]
    monkeypatch.setattr(inst, "events", lambda s="": {"upcoming": up, "prov": {**PROV, "kind": "eod" if nse_ok else "unavailable"}})

    def tv(symbol, market):
        if not tv_ok:
            raise SourceError("tradingview down")
        return {"date": None if tv_days is None else day(tv_days), "prov": PROV}
    monkeypatch.setattr(service, "earnings_date", tv, raising=False)


def test_adviser_does_not_swap_a_held_strangle_for_a_straddle(adviser):
    before = adviser("NIFTY")
    assert before["status"] == "RECOMMEND" and {l["side"] for l in before["recommendation"]["legs"]} == {"BUY"}
    _closed("Long strangle", BUY2, LOSING)
    after = adviser("NIFTY")
    buying = [s for s in after["strategies"] if {l["side"] for l in s["legs"]} == {"BUY"}]
    assert buying and all(any("20 ideas" in r for r in s["rejected"]) for s in buying)


@pytest.mark.parametrize("calendar", [{"nse_days": -5}, {"nse_days": 0}, {"tv_days": -5}, {"nse_ok": False, "tv_days": -5}])
def test_stock_trade_is_refused_when_results_fall_on_or_before_expiry(adviser, monkeypatch, calendar):
    _calendar(monkeypatch, **calendar)
    out = adviser("INFY")
    assert out["status"] == "NO_TRADE" and "results" in out["reason"]


def test_stock_trade_is_refused_when_no_source_can_give_the_results_date(adviser, monkeypatch):
    _calendar(monkeypatch, nse_ok=False, tv_ok=False)
    out = adviser("INFY")
    assert out["status"] == "NO_TRADE" and "could not be checked" in out["reason"]


@pytest.mark.parametrize("calendar", [{}, {"nse_days": 1}, {"tv_ok": False}, {"nse_days": -5, "purpose": "Fund Raising"}])
def test_stock_trade_is_allowed_when_no_results_fall_before_expiry(adviser, monkeypatch, calendar):
    _calendar(monkeypatch, **calendar)
    assert adviser("INFY")["status"] == "RECOMMEND"


def test_index_trade_needs_no_results_date(adviser, monkeypatch):
    _calendar(monkeypatch, nse_ok=False, tv_ok=False)
    assert adviser("NIFTY")["status"] == "RECOMMEND"


# ---------------------------------------------------------------- earnings date source

def test_us_earnings_date_is_found_on_any_us_exchange(monkeypatch):
    epoch = datetime(2027, 1, 20, 21, 0, tzinfo=timezone.utc).timestamp()
    monkeypatch.setattr(tradingview, "scan", lambda ids, m: {i: {"earnings_release_next_date": epoch, "prov": PROV} for i in ids if i == "NYSE:NKE"})
    assert service.earnings_date("nke", "US") == {"date": "2027-01-20", "prov": PROV}


def test_an_unknown_symbol_has_no_earnings_answer(monkeypatch):
    monkeypatch.setattr(tradingview, "scan", lambda ids, m: {})
    with pytest.raises(SourceError):
        service.earnings_date("NOPE", "US")


@pytest.mark.parametrize("symbol,tv", [("M&M", "NSE:M&M"), ("BAJAJ-AUTO", "NSE:BAJAJ_AUTO")])
def test_indian_symbols_with_punctuation_use_tradingviews_spelling(monkeypatch, symbol, tv):
    monkeypatch.setattr(tradingview, "scan", lambda ids, m: {i: {"prov": PROV} for i in ids if i == tv})
    assert service.earnings_date(symbol, "IN")["date"] is None
