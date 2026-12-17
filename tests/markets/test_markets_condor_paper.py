"""Index iron condor paper test: the rules and costs fixed in reports/CONDOR_PREREG_2026-12-17.md."""
from datetime import datetime, timedelta

import pytest

from jarvis.markets import condor_paper as ct
from jarvis.markets import ledger
from jarvis.markets.data import store
from jarvis.markets.data.models import ChainRow, OptionChain, OptionSide, Provenance
from jarvis.markets.data.nse import IST
from jarvis.markets.options.pricing import black76

SPOT = 25000.0
TODAY = datetime.now(IST).replace(hour=10, minute=30, second=0, microsecond=0)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "_path", lambda: str(tmp_path / "m.db"))
    monkeypatch.setattr(ct, "_adviser_ok", lambda sym, exp: True)


def side(mid, half=0.05):
    return OptionSide(ltp=mid, bid=round(mid - half, 2) if mid > half else None, ask=round(mid + half, 2), bid_qty=1, ask_qty=1,
                      oi=1, oi_change=0, oi_change_pct=0, volume=1, iv=12.0, change=0, change_pct=0)


def chain(sym="NIFTY", days=5, at=TODAY, kind="live", vol=0.12, spot=SPOT, t=5 / 365, half=0.05, lot=65):
    exp = (TODAY + timedelta(days=days)).strftime("%d-%b-%Y")
    rows = [ChainRow(float(k), side(black76(spot, k, t, vol, True), half), side(black76(spot, k, t, vol, False), half))
            for k in range(23000, 27001, 50)]
    return OptionChain(sym, exp, [exp], spot, rows, lot, Provenance("test-fixture", kind, at.timestamp()))


def rows():
    return ct.trades()


def later(**kw):
    return chain(at=TODAY + timedelta(hours=1), **kw)


# ---------------------------------------------------------------- entry

def test_it_sells_at_the_bid_and_buys_at_the_ask():
    ct.on_chain(chain())
    (r,) = rows()
    mids = {(q.strike, k): s.ltp for q in chain().rows for k, s in (("CE", q.call), ("PE", q.put))}
    mid_credit = sum((1 if l["side"] == "SELL" else -1) * mids[(l["strike"], l["type"])] for l in r["legs"])
    assert r["status"] == "OPEN" and len(r["legs"]) == 4
    assert r["credit"] == pytest.approx(mid_credit - 4 * 0.05, abs=0.03)
    assert r["entry_slip"] == pytest.approx(0.2, abs=0.03)
    put, call = [sorted(l["strike"] for l in r["legs"] if l["type"] == t) for t in ("PE", "CE")]
    assert r["max_loss"] == pytest.approx((max(put[1] - put[0], call[1] - call[0]) - r["credit"]) * 65, abs=0.01)


@pytest.mark.parametrize("bad", [
    dict(sym="MIDCPNIFTY"), dict(sym="FINNIFTY"), dict(days=2), dict(days=8), dict(kind="close"), dict(kind="stale"),
    dict(at=TODAY.replace(hour=9, minute=59)), dict(at=TODAY.replace(hour=15, minute=1)), dict(lot=None)])
def test_no_entry_outside_the_rules(bad):
    ct.on_chain(chain(**bad))
    assert rows() == []


def test_no_entry_when_a_leg_has_no_bid():
    ct.on_chain(chain(half=1e6))
    assert rows() == []


def test_no_entry_while_a_leg_is_quoted_wider_than_the_advisers_limit():
    ct.on_chain(chain(half=1.0))
    assert rows() == []
    ct.on_chain(later())
    assert len(rows()) == 1, "a tighter quote later in the window is taken"


def test_one_trade_per_expiry_even_after_it_closes():
    ct.on_chain(chain())
    ct.on_chain(later(vol=0.03))
    assert [r["reason"] for r in rows()] == ["target"]
    ct.on_chain(later())
    assert len(rows()) == 1


# ---------------------------------------------------------------- exit

def test_it_holds_between_target_and_stop():
    ct.on_chain(chain())
    ct.on_chain(later())
    assert rows()[0]["status"] == "OPEN"


def test_the_target_is_judged_on_the_executable_cost_not_the_mid():
    ct.on_chain(chain())
    credit = rows()[0]["credit"]
    # the mid cost is far below target, but crossing a wide spread would cost more than half the credit
    ct.on_chain(later(vol=0.03, half=credit / 4 + 1))
    assert rows()[0]["status"] == "OPEN"


def test_a_stop_fills_at_the_quoted_cost_and_pays_every_charge():
    ct.on_chain(chain())
    ct.on_chain(later(spot=25600.0))
    (r,) = rows()
    assert r["reason"] == "stop" and r["exit_cost"] >= 2 * r["credit"]
    gross = (r["credit"] - r["exit_cost"]) * 65
    assert r["net"] == pytest.approx(gross - r["entry_fees"] - r["exit_fees"], abs=0.01)
    assert r["r"] == pytest.approx(r["net"] / r["max_loss"], abs=1e-4)
    assert r["net_stress"] == pytest.approx(r["net"] - (r["entry_slip"] + r["exit_slip"]) * 65, abs=0.01)
    assert min(r["entry_fees"], r["exit_fees"]) > 4 * 20 * 1.18


def _strip(c, trade, want, attr):
    for l in trade["legs"]:
        if l["side"] == want:
            q = next(x for x in c.rows if x.strike == l["strike"])
            setattr(q.call if l["type"] == "CE" else q.put, attr, None)
    return c


def test_a_short_leg_without_an_ask_keeps_the_trade_open():
    ct.on_chain(chain())
    ct.on_chain(_strip(later(vol=0.03), rows()[0], "SELL", "ask"))
    assert rows()[0]["status"] == "OPEN"


def test_a_wing_without_a_bid_is_worth_zero():
    ct.on_chain(chain())
    c = _strip(later(vol=0.03), rows()[0], "BUY", "bid")
    ct.on_chain(c)
    (r,) = rows()
    asks = {(q.strike, k): s.ask for q in c.rows for k, s in (("CE", q.call), ("PE", q.put))}
    assert r["exit_cost"] == pytest.approx(sum(asks[(l["strike"], l["type"])] for l in r["legs"] if l["side"] == "SELL"))


def test_another_expirys_chain_never_prices_the_trade():
    ct.on_chain(chain())
    ct.on_chain(later(days=12, vol=0.03))
    assert [r["status"] for r in rows()] == ["OPEN"]


# ---------------------------------------------------------------- expiry

def _settle(monkeypatch, close):
    ct.on_chain(chain())
    monkeypatch.setattr(ledger, "expiry_close", lambda sym, exp: close)
    ct.settle_due(TODAY.date() + timedelta(days=5))
    assert rows()[0]["status"] == "OPEN", "the expiry day itself is not over"
    ct.settle_due(TODAY.date() + timedelta(days=6))
    return rows()[0]


def test_expiry_inside_the_short_strikes_keeps_the_credit_with_no_exit_charges(monkeypatch):
    r = _settle(monkeypatch, SPOT)
    assert (r["reason"], r["exit_cost"], r["exit_fees"], r["exit_slip"]) == ("expiry", 0, 0, 0)
    assert r["net"] == pytest.approx(r["credit"] * 65 - r["entry_fees"], abs=0.01)


def test_a_full_loss_also_pays_tax_on_the_exercised_wing(monkeypatch):
    r = _settle(monkeypatch, 24000.0)
    wing = next(l["strike"] for l in r["legs"] if l["type"] == "PE" and l["side"] == "BUY")
    assert r["exit_fees"] == pytest.approx((wing - 24000.0) * 65 * 0.0015, abs=0.01)
    assert r["r"] < -1


def test_it_waits_for_the_expiry_close(monkeypatch):
    assert _settle(monkeypatch, None)["status"] == "OPEN"


# ---------------------------------------------------------------- charges

def test_charges_match_the_published_rates():
    got = ct.charges([("SELL", 100.0), ("BUY", 40.0)], 65, "NIFTY")
    sell, buy = 6500.0, 2600.0
    txn, sebi = (sell + buy) * 0.0003553, (sell + buy) * 1e-6
    assert got == pytest.approx(40 + sell * 0.0015 + txn + sebi + buy * 0.00003 + 0.18 * (40 + txn + sebi))
    assert ct.charges([("BUY", 40.0)], 20, "SENSEX") < ct.charges([("BUY", 40.0)], 20, "NIFTY")


# ---------------------------------------------------------------- verdict

def book(weekly, stress=None, open_last=False):
    out, t0 = [], datetime(2027, 1, 4, 10, 30, tzinfo=IST)
    for i, r in enumerate(weekly):
        for s in ("NIFTY", "SENSEX"):
            out.append({"symbol": s, "entry_ts": (t0 + timedelta(weeks=i)).timestamp(), "status": "CLOSED",
                        "exit_ts": (t0 + timedelta(weeks=i, days=3)).timestamp(), "r": r, "net": r * 1000, "max_loss": 1000.0,
                        "net_stress": (stress if stress is not None else r) * 1000})
    if open_last:
        out[-1].update(status="OPEN", r=None, net=None, net_stress=None, exit_ts=None)
    return out


GOOD = [0.1, 0.2] * 26


def test_no_verdict_before_26_complete_weeks():
    assert ct.verdict(book(GOOD[:25]))["verdict"] == "COLLECTING"
    assert ct.verdict(book(GOOD[:26], open_last=True))["weeks"] == 25


def test_weeks_are_judged_in_order_so_a_slow_one_is_waited_for():
    b = book(GOOD)
    b[10].update(status="OPEN", r=None, net=None, net_stress=None, exit_ts=None)
    assert ct.verdict(b)["weeks"] == 5


def test_a_steady_edge_passes_at_week_26():
    assert ct.verdict(book(GOOD[:26]))["verdict"] == "PASS"


def test_a_quiet_spell_that_one_bad_week_would_erase_does_not_pass():
    assert ct.verdict(book([0.01, 0.02] * 13))["verdict"] == "COLLECTING"
    assert ct.verdict(book([0.01, 0.015] * 26))["verdict"] == "FAIL"


def test_an_edge_that_dies_when_the_spread_is_paid_twice_does_not_pass():
    assert ct.verdict(book(GOOD, stress=-0.01))["verdict"] == "FAIL"


def test_a_losing_first_half_fails_at_week_26():
    assert ct.verdict(book([0.05, -0.06] * 13))["verdict"] == "FAIL"


def test_the_loss_limit_stops_the_test_for_good():
    assert ct.verdict(book([-0.8, -0.8] + [0.5] * 50))["verdict"] == "STOPPED"


def test_later_weeks_cannot_rescue_or_undo_a_look():
    assert ct.verdict(book([0.05, -0.06] * 13 + [0.3, 0.4] * 13))["verdict"] == "FAIL"
    assert ct.verdict(book(GOOD[:26] + [-0.05] * 10))["verdict"] == "PASS"


# ---------------------------------------------------------------- separation and wiring

def test_the_advisers_ledger_is_untouched():
    ct.on_chain(chain())
    ct.on_chain(later(vol=0.03))
    assert ledger.summary()["recorded"] == 0


def test_the_label_failing_does_not_block_the_trade(monkeypatch):
    def boom(sym, exp):
        raise RuntimeError("adviser down")
    monkeypatch.setattr(ct, "_adviser_ok", boom)
    ct.on_chain(chain())
    assert rows()[0]["adviser_ok"] is None


def test_the_recorder_feeds_it_every_index_chain(monkeypatch):
    from jarvis.markets.adviser import fno
    from jarvis.markets.data import feeds
    rec = store.Recorder()
    monkeypatch.setattr(rec, "_jobs", lambda: None)
    monkeypatch.setattr(feeds, "session", lambda m: {"open": True})
    monkeypatch.setattr(feeds, "chain", lambda s, e=None: chain(sym=s))
    monkeypatch.setattr(ledger, "score_open", lambda: 0)
    monkeypatch.setattr(fno, "scan", lambda: None)
    monkeypatch.setattr(feeds, "fii_dii", lambda: rec.stop.set() or {})
    rec.run()
    assert sorted(r["symbol"] for r in rows()) == ["BANKNIFTY", "NIFTY", "SENSEX"]


# ---------------------------------------------------------------- dashboard

def test_the_dashboard_route_serves_the_scoreboard():
    from jarvis.markets.api import _HANDLERS, require_provenance
    get = _HANDLERS["/api/markets/condor-paper"]
    empty = get({})
    assert (empty["verdict"], empty["trades"], empty["total_r"], empty["open"]) == ("COLLECTING", [], 0, 0)
    ct.on_chain(chain())
    out = get({})
    require_provenance(out)
    (t,) = out["trades"]
    assert (out["open"], out["closed"], t["symbol"], t["net"]) == (1, 0, "NIFTY", None)
    ct._close(t["symbol"], t["expiry"], t["entry_ts"] + 3600, "stop", 2 * t["credit"], 100.0, 0.2)
    out = get({})
    (t,) = out["trades"]
    assert (out["open"], out["closed"], out["weeks"]) == (0, 1, 1)
    assert out["total_net"] == t["net"] < 0 and out["total_r"] == t["r"] < 0
    assert (out["looks"], out["t_pass"], out["loss_limit_r"]) == (ct.LOOKS, ct.T_PASS, ct.LOSS_LIMIT_R)
