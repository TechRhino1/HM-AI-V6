"""Full audit 2026-12-04 (second pass): one check per fix that has reachable logic."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

import tests.test_adaptive_same_symbol_risk as _adaptive
from jarvis.application.orchestrator import JarvisOrchestrator
from jarvis.common.bounded_cache import BoundedTTLCache
from jarvis.config.settings import SETTINGS
from jarvis.market import news
from jarvis.market.intermarket import SyntheticDollarIndexEngine
from tests.test_manage_all_ladder_2026_12_04 import _trend

NOW = datetime(2026, 12, 9, 13, 30, tzinfo=timezone.utc)


def _row(when):
    return {"source": "live_feed", "is_fallback": False, "time_quality": "exact", "impact": "HIGH",
            "affected_pairs": ["GBPUSD"], "timestamp_iso": when.isoformat()}


def test_a_calendar_with_only_past_rows_is_a_stale_feed(monkeypatch):
    monkeypatch.setattr(news, "us_release_slot_active", lambda now: True)
    cal = [_row(NOW - timedelta(days=2))]
    monkeypatch.setattr(news.GLOBAL_NEWS_ENGINE, "get_news_calendar", lambda max_wait=0.2: cal)
    assert news.is_entry_blackout("EURUSD", NOW)          # stale cache: scheduled-release fallback blocks
    cal[:] = [_row(NOW + timedelta(hours=5))]             # a current feed with no EURUSD event near now
    assert not news.is_entry_blackout("EURUSD", NOW)


def test_us_releases_cover_the_traded_european_indices():
    assert {"GER40", "UK100"} <= set(news.USD_AFFECTED)


def test_dollar_index_is_not_built_from_stand_in_prices():
    t = pd.date_range("2026-12-01", periods=30, freq="h")
    frames = {"EURUSD": pd.DataFrame({"time": t, "close": 1.08}), "USDJPY": pd.DataFrame({"time": t, "close": 150.0})}
    assert SyntheticDollarIndexEngine().get_dxy_series_from_frames(frames).empty   # GBP, CAD, CHF missing


def test_a_generated_frame_is_no_ladder_read(monkeypatch):
    monkeypatch.setattr(SETTINGS.trading, "mtf_ladder", "auto")
    fake = _trend(0.5)
    fake.attrs["data_source"] = "SYNTHETIC_FALLBACK"
    me = SimpleNamespace(mode="demo", _ladder_against={}, _ladder_cache=BoundedTTLCache(max_entries=8, ttl_sec=60.0),
                         data_feed=SimpleNamespace(fetch_rates=lambda s, timeframe, num_bars: fake))
    v = JarvisOrchestrator._ladder_verdict(me, "XAUUSD", "SELL")
    assert v["veto"] and v["tier"] == "unavailable"


def test_a_resting_order_counts_against_the_portfolio_budget():
    fx = _adaptive.TestAdaptiveSameSymbolRisk("test_01_first_trade_authorization")
    fx.setUp()
    resting = {"symbol": "EURUSD", "type": "BUY_LIMIT", "volume": 0.10, "price_open": 1.1000, "sl": 1.0760}  # $240
    with patch("jarvis.backtesting.exit_geometry.deployment_refusal", lambda s, style=None: None):
        res = fx.risk_engine.authorize_execution(
            fx.decision, fx.account, [], fx.sym_info, current_spread_pips=1.5, max_allowed_spread_pips=35.0,
            context=fx.context, pending_orders=[resting])
    assert not res["authorized"]
    assert any("Portfolio Risk Budget" in r for r in res["reasons"]), res["reasons"]
