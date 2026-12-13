"""BTC/ETH: one shared H4 trend, opposite calls block both, and the failed rule only on paper."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace as NS

import pandas as pd

from jarvis.forward_tests import paper_lab as pl
from jarvis.market import crypto_direction as CD

UP = [100.0 + i for i in range(300)]
DOWN = UP[::-1]


def test_trend_needs_history_and_names_one_direction():
    assert CD.trend(UP) == "up" and CD.trend(DOWN) == "down"
    assert CD.trend(UP[:150]) is None
    assert CD.trend(UP + [360.0]) == "mixed"  # price under a rising average


def test_trend_matches_the_tested_rule():
    from tools.research.crypto_direction import state
    closes = [100 + 10 * ((i * 37) % 23) / 23 + i * 0.05 for i in range(400)]
    tested = state(pd.Series(closes)).iloc[-1]
    assert {"up": 1, "down": -1, "mixed": 0}[CD.trend(closes)] == tested


def test_view_shows_both_coins_and_missing_data_gives_no_call():
    v = CD.view("ETHUSD", {"BTCUSD": UP, "ETHUSD": DOWN}.__getitem__)
    assert v["call"] == "down" and v["pair"] == {"BTCUSD": "up", "ETHUSD": "down"} and v["disagree"]
    v = CD.view("BTCUSD", {"BTCUSD": UP}.__getitem__)  # ETH raises
    assert v["pair"]["ETHUSD"] is None and not v["disagree"]
    assert CD.view("EURUSD", lambda s: UP) is None


def _cand(symbol, bias, style="SCALP"):
    return NS(symbol=symbol, bias=bias, trade_style=style, is_actionable=True,
              decision_obj=NS(dispatch_vetoes=[], quality_gate=NS(failing_reasons=[])))


def test_opposite_calls_block_both_coins_on_that_style_only():
    b, e = _cand("BTCUSD", "BUY"), _cand("ETHUSD", "SELL")
    same = [_cand("BTCUSD", "BUY", "SWING"), _cand("ETHUSD", "BUY", "SWING")]
    waiting = [_cand("BTCUSD", "BUY", "H4_SWING"), _cand("ETHUSD", "HOLD", "H4_SWING")]
    other = _cand("SOLUSD", "SELL")
    assert CD.block_disagreement([b, e, *same, *waiting, other]) == [b, e]
    for c in (b, e):
        assert not c.is_actionable and c.decision_obj.dispatch_vetoes == [CD.VETO]
        assert c.decision_obj.quality_gate.failing_reasons == [CD.CHECK]
    assert all(c.is_actionable and c.decision_obj.dispatch_vetoes == [] for c in [*same, *waiting, other])


def test_paper_trend_opens_stops_and_flattens_without_order_code(tmp_path, monkeypatch):
    from jarvis.forward_tests import research_leads
    monkeypatch.setattr(research_leads, "forward_test_enabled", lambda o: True)
    bars = {"t": 0}

    def fetch(sym, timeframe, num_bars, include_current_bar):
        assert timeframe == "H4" and include_current_bar is False
        c = pd.Series(UP)
        return pd.DataFrame({"time": range(bars["t"], bars["t"] + 300), "high": c + 1, "low": c - 1, "close": c})
    tick = {"ask": 400.0, "bid": 399.0, "age_s": 1}
    orch = NS(mt5_client=NS(get_tick=lambda s: tick), data_feed=NS(fetch_rates=fetch))  # no order method
    lab = pl.CryptoTrendPaper(orch, state_dir=str(tmp_path))
    clock = {"t": datetime(2026, 12, 12, 13, 0, tzinfo=timezone.utc)}  # a Saturday
    monkeypatch.setattr(pl, "datetime", NS(now=lambda tz: clock["t"], fromisoformat=datetime.fromisoformat))

    def step():
        lab._last_check = 0.0
        lab.step()
        return lab.state["BTCUSD"]
    assert step()["open"]["side"] == 1 and lab.state["BTCUSD"]["open"]["stop"] < 399
    tick.update(ask=391.0, bid=390.0)                                  # through the 3 x ATR stop
    assert step()["open"] is None
    bars["t"] = 1
    assert step()["open"] is None                                      # stopped: flat for the rest of this call today
    clock["t"], bars["t"] = datetime(2026, 12, 12, 22, 5, tzinfo=timezone.utc), 2  # past the 17:00 New York rollover
    assert step()["open"]["side"] == 1                                 # a new broker day may open again
    clock["t"] = datetime(2026, 12, 13, 22, 1, tzinfo=timezone.utc)
    step()                                                             # flat at the next rollover
    rows = [json.loads(x) for x in (tmp_path / "lab_crypto_trend_h4_shadow.jsonl").read_text().splitlines()]
    assert len(rows) == 4 and {r["symbol"] for r in rows} == set(CD.PAIR) and all(r["nights"] == 0 or r["net_pct"] == r["gross_pct"] for r in rows)
    assert {r["rule"]: r["trades"] for r in pl.scoreboard(str(tmp_path))}["crypto_trend_h4"] == 4
