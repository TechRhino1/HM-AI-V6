"""Trade chart upgrade: timeframe allow-list and bar count on /api/candles, the broker quote, M1 overlays,
and the forecast layer (a description of past behaviour, never a signal)."""
import io
import json
import time
import types

import pandas as pd
import pytest

from jarvis.api import server
from jarvis.markets import api as markets_api
from jarvis.markets import levels


def _get(path):
    class H(server.JarvisRequestHandler):
        def __init__(self):
            self.headers, self.wfile, self.client_address, self.codes = {}, io.BytesIO(), ("127.0.0.1", 1), []

        def send_response(self, code, message=None):
            self.codes.append(code)

        def send_header(self, *a):
            pass

        def end_headers(self):
            pass

        def _get_auth_user(self):
            return {"username": "test", "role": "ADMIN"}

        def send_error(self, code, message=None, explain=None):
            self.codes.append(code)
    h = H()
    h.path = path
    h.do_GET()
    return h.codes, json.loads(h.wfile.getvalue().decode())


def _live_frame(n=3):
    df = pd.DataFrame({"time": pd.to_datetime([1_700_000_000 + 60 * i for i in range(n)], unit="s"),
                       "open": [1.0] * n, "high": [1.2] * n, "low": [0.9] * n, "close": [1.1] * n, "volume": [5] * n})
    df.attrs["data_source"] = "LIVE_MT5"
    return df


@pytest.fixture
def feed(monkeypatch):
    calls = []

    def fetch_rates(symbol, **kw):
        calls.append(kw)
        return _live_frame()
    monkeypatch.setattr(server.JarvisRequestHandler, "data_feed", types.SimpleNamespace(fetch_rates=fetch_rates))
    server.JarvisRequestHandler._CANDLES_CACHE.clear()
    yield calls
    server.JarvisRequestHandler._CANDLES_CACHE.clear()


def test_candles_refuses_an_unknown_timeframe(feed):
    codes, body = _get("/api/candles?symbol=ZZZUSD&tf=W1")
    assert codes == [400] and "M1" in body["error"]
    assert feed == []  # nothing was fetched, so no H1 bars are served under another name


def test_candles_serves_m1_with_a_fresh_forming_bar(feed):
    codes, body = _get("/api/candles?symbol=ZZZUSD&tf=m1")
    assert codes == [200] and body["timeframe"] == "M1" and len(body["candles"]) == 3
    assert feed[0]["timeframe"] == "M1" and feed[0]["num_bars"] == 500 and feed[0]["include_current_bar"] is True
    assert feed[0]["max_age_sec"] <= 2.0


@pytest.mark.parametrize("arg,want", [("bars=99999", 1500), ("bars=10", 50), ("bars=abc", 500), ("bars=800", 800)])
def test_candles_bar_count_is_bounded(feed, arg, want):
    _get(f"/api/candles?symbol=ZZZUSD&tf=M5&{arg}")
    assert feed[0]["num_bars"] == want


def test_quote_is_the_brokers_tick_or_unavailable(monkeypatch):
    H = server.JarvisRequestHandler
    H._CANDLES_CACHE.clear()
    monkeypatch.setattr(H, "mt5_client", types.SimpleNamespace(get_tick=lambda s: {"bid": 1.1, "ask": 1.2, "age_s": 3.0}))
    _, body = _get("/api/quote?symbol=ZZZUSD")
    assert (body["bid"], body["ask"]) == (1.1, 1.2) and body["prov"]["kind"] == "live"
    assert 2.0 < time.time() - body["time"] < 5.0  # the tick's own time, not the request's
    H._CANDLES_CACHE.clear()
    # A closed market: the last tick is two days old on the broker's clock (UTC+2), whatever age_s says.
    from jarvis.data import broker_time
    monkeypatch.setattr(broker_time, "broker_utc_offset", lambda **k: 7200)
    stamp = time.time() - 2 * 86400 + 7200
    monkeypatch.setattr(H, "mt5_client", types.SimpleNamespace(get_tick=lambda s: {"bid": 1.1, "ask": 1.2, "age_s": 0.0, "time": stamp}))
    _, body = _get("/api/quote?symbol=ZZZUSD")
    assert body["time"] == pytest.approx(stamp - 7200)
    H._CANDLES_CACHE.clear()
    monkeypatch.setattr(H, "mt5_client", types.SimpleNamespace(get_tick=lambda s: None))
    _, body = _get("/api/quote?symbol=ZZZUSD")
    assert body["bid"] is None and body["ask"] is None and body["time"] is None
    assert body["prov"]["kind"] == "unavailable" and "nothing is substituted" in body["prov"]["note"]
    H._CANDLES_CACHE.clear()


def test_overlays_accept_m1_and_refuse_unknown_intervals(feed):
    out = levels._fx_bars("ZZZUSD", "M1")
    assert feed[0]["timeframe"] == "M1" and len(out["bars"]) == 3
    assert levels.FX_INTERVALS["M1"] == 60
    with pytest.raises(ValueError):
        levels._fx_bars("ZZZUSD", "S5")


def _ramp(n):
    """Close rises 1 a bar with a 1-wide range: the true range is 1.5 on every bar after the first."""
    return [{"time": 60 * i, "open": 100.0 + i - 1, "high": 100.5 + i, "low": 99.5 + i, "close": 100.0 + i, "volume": 1.0} for i in range(n)]


def test_forecast_on_a_known_series():
    b = _ramp(600)
    c = b[-1]["close"]
    zones = [{"price": c + 3, "hold_rate": 0.6, "n": 40, "label": "held 60%", "sources": ["swing"]},
             {"price": c + 30, "hold_rate": None, "n": 0}, {"price": c - 3, "hold_rate": None, "n": 2, "label": "insufficient history"}]
    f = levels.forecast_from(b, zones, 60)
    assert f["status"] == "ok" and f["bars_used"] == 600 and f["horizon_bars"] == 12
    # every past k-bar move was exactly k: the whole band sits on last close + k, one bar apart
    assert [p["time"] for p in f["band"]] == [b[-1]["time"] + 60 * (k + 1) for k in range(12)]
    for k, p in enumerate(f["band"]):
        assert p["p10"] == p["p50"] == p["p90"] == pytest.approx(c + k + 1)
    up, dn = f["zones"]
    assert (up["price"], up["role"], up["reach_chance"]) == (c + 3, "resistance", 1.0)  # 12.5 above within 12 bars, always
    assert (dn["price"], dn["role"], dn["reach_chance"]) == (c - 3, "support", 0.0)      # never traded below a close
    assert up["hold_rate"] == 0.6 and up["n"] == 40
    d = f["direction"]
    assert d["state"] == "up" and d["up_share"] == 1.0 and d["n"] >= levels.MIN_N and d["lean"] == "up"
    assert d["n"] <= 600 // 12  # windows that do not overlap


def test_forecast_needs_history():
    f = levels.forecast_from(_ramp(100), [], 60)
    assert f["status"] == "insufficient history" and f["band"] == [] and f["direction"] is None


def test_a_lean_needs_a_clear_interval_in_both_halves():
    assert levels._lean([1.0] * 40)["lean"] == "up"
    assert levels._lean([-1.0] * 40)["lean"] == "down"
    assert levels._lean([1.0] * 29)["lean"] == "none"            # too few cases
    assert levels._lean([1.0, -1.0] * 30)["lean"] == "none"      # a coin toss
    lopsided = levels._lean([1.0] * 30 + [1.0] * 14 + [-1.0] * 16)
    assert lopsided["ci"][0] > 0.5 and lopsided["lean"] == "none"  # clear overall, but the second half disagrees
    flat = levels._lean([0.0] * 40)
    assert flat["n"] == 0 and flat["up_share"] is None and flat["lean"] == "none"  # no move is not a down-move


def test_forecast_route_carries_the_note_and_provenance(feed, monkeypatch):
    levels._cache.clear()
    payload = markets_api._HANDLERS["/api/markets/chart/forecast"]({"symbol": ["zzzusd#"], "market": ["FX"], "interval": ["M1"]})
    levels._cache.clear()
    assert payload["symbol"] == "ZZZUSD" and payload["interval"] == "M1"
    assert payload["status"] == "insufficient history"  # three bars from the fake broker
    assert "not a tested trading rule" in payload["note"] and payload["prov"]["kind"] == "live"
