"""2026-12-04: every bot trade is managed (forward tests included), and the M1-to-D1 ladder.

Gold Asia #2016572766 ran to about +1.6R and closed at its stop: the position monitor skipped every
FT_ position, so it had no lock, no target and no excursion record.
"""
import time
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from jarvis.application.orchestrator import JarvisOrchestrator
from jarvis.application.state_manager import StateManager
from jarvis.common.bounded_cache import BoundedTTLCache
from jarvis.config.settings import SETTINGS
from jarvis.data.schemas import PositionSnapshot
from jarvis.execution.exit_policy import ExitPolicy
from jarvis.execution.position_monitor import JARVIS_MAGIC_NUMBER, PositionMonitorEngine
from jarvis.market import mtf_ladder as ml
from tests.test_ai_smart_tp_sl_milestones import _build_test_context
from tests.test_forward_test_gating import _orch


# ── every trade is managed ───────────────────────────────────────────────────
def _monitor():
    mt5 = MagicMock()
    mt5.modify_position.return_value = {"status": "MODIFIED"}
    return PositionMonitorEngine(mt5_client=mt5, data_feed=MagicMock(), context_engine=MagicMock(),
                                 state_manager=StateManager(), event_bus=MagicMock())


def _gold_ft_position(price):
    return PositionSnapshot(ticket=2016572766, symbol="XAUUSD", type="BUY", volume=0.01, open_price=3730.0,
                            current_price=price, sl=3714.6, tp=0.0, profit=0.0, swap=0.0, commission=0.0,
                            open_time=datetime.now(timezone.utc).isoformat(), magic=JARVIS_MAGIC_NUMBER,
                            comment="FT_GAS")


def test_forward_test_position_is_managed_and_its_excursion_recorded():
    pm = _monitor()
    pos = _gold_ft_position(3754.0)
    pm._ctx_cache["XAUUSD"] = (_build_test_context(symbol="XAUUSD", current_price=3754.0), time.monotonic())
    pm._manage_single_position(pos, equity=449.0, balance=449.0)
    assert pos.ticket in pm._position_milestones          # it used to return before any of this
    mfe, _mae = pm.pop_excursions(pos.ticket)
    assert mfe == pytest.approx(24.0)


def test_position_without_context_warns_once(caplog):
    pm = _monitor()
    pm._get_context = lambda *a, **k: None
    pos = _gold_ft_position(3754.0)
    with caplog.at_level("WARNING"):
        pm._manage_single_position(pos, equity=449.0, balance=449.0)
        pm._manage_single_position(pos, equity=449.0, balance=449.0)
    assert sum("is NOT managed" in r.message for r in caplog.records) == 1


def test_forward_test_order_without_target_gets_the_engine_target():
    o = _orch([])
    o.mt5_client.get_symbol_trading_spec.return_value = {
        "volume_min": 0.01, "volume_step": 0.01, "trade_contract_size": 100.0, "point": 0.01,
        "trade_tick_value": 1.0, "trade_tick_size": 0.01}
    from jarvis.observability import decision_journal as dj
    with patch.object(dj, "record_dispatch"), \
            patch("jarvis.backtesting.exit_geometry.live_target_r", return_value=2.5):
        res = __import__("jarvis.forward_tests.base", fromlist=["x"]).gated_forward_entry(
            o, "XAUUSD", "BUY", 0.01, stop=3684.6, tp=0.0, ref=3700.0, comment="FT_GAS", style="INTRADAY_SESSION")
    assert res["status"] == "FILLED"
    assert o.mt5_client.send_market_order.call_args.kwargs["tp_price"] == pytest.approx(3700.0 + 2.5 * 15.4)


def test_gold_asia_stop_and_session_exit_have_their_own_labels(monkeypatch, tmp_path):
    from jarvis.data import database
    from jarvis.forward_tests import gold_asia as ga
    reasons = []
    monkeypatch.setattr(database.TRADE_DB, "set_exit_reason", lambda ticket, reason: reasons.append(reason))
    client = SimpleNamespace(get_open_positions=lambda: [SimpleNamespace(ticket=7, comment=ga.TAG)],
                             close_position=lambda ticket: {"status": "CLOSED"})
    t = ga.GoldAsiaForwardTest(SimpleNamespace(mt5_client=client), state_dir=str(tmp_path))
    t._real_exit(stopped=True)
    t._real_exit()
    assert reasons == ["FT_GAS_STOP", "FT_GAS_SESSION_EXIT"]


def test_breakeven_buffer_covers_the_spread():
    assert ExitPolicy(pip_size=0.1).buffer_distance(1.0) == pytest.approx(0.25)      # unchanged offline
    assert ExitPolicy(pip_size=0.1, spread_dist=0.6).buffer_distance(1.0) == pytest.approx(0.6)


# ── M1-to-D1 ladder ──────────────────────────────────────────────────────────
def _trend(step):
    px = 100.0 + step * np.arange(ml.BARS) + 0.3 * np.sin(np.arange(ml.BARS) / 3.0)
    return pd.DataFrame({"open": px, "high": px + 0.4, "low": px - 0.4, "close": px + 0.1 * np.sign(step),
                         "volume": 100.0})


def test_ladder_reads_a_clear_trend_the_same_way_for_buy_and_sell():
    up = ml.read_ladder(lambda s, tf: _trend(+0.5), "X")
    down = ml.read_ladder(lambda s, tf: _trend(-0.5), "X")
    assert set(up["frames"]) == {tf for tf, _ in ml.FRAMES}
    assert up["score"] > 0 > down["score"]
    buy_up, sell_up = ml.verdict(up, "BUY"), ml.verdict(up, "SELL")
    assert not buy_up["veto"] and sell_up["veto"] and sell_up["tier"] == "against"
    assert ml.verdict(down, "SELL")["tier"] == buy_up["tier"]           # mirror image, same treatment
    assert all(0.0 <= ml.verdict(l, s)["mult"] <= 1.0 for l in (up, down) for s in ("BUY", "SELL"))


def test_ladder_tiers_are_fixed_and_a_missing_frame_gives_no_read():
    tier = lambda score: ml.verdict({"score": score}, "BUY")["tier"]  # noqa: E731
    assert [tier(s) for s in (-20, -19, 29, 30, 59, 60)] == ["against", "small", "small", "medium", "medium", "full"]
    assert ml.verdict({"score": 80}, "HOLD") is None
    assert ml.read_ladder(lambda s, tf: None if tf == "M1" else _trend(0.5), "X") is None


def test_ladder_enforces_on_demo_and_only_records_on_live(monkeypatch):
    monkeypatch.setattr(SETTINGS.trading, "mtf_ladder", "auto")
    assert ml.ladder_mode("demo") == "enforce" and ml.ladder_mode("live") == "shadow"
    monkeypatch.setattr(SETTINGS.trading, "mtf_ladder", "off")
    assert ml.ladder_mode("demo") == "off"


def test_orchestrator_ladder_verdict_vetoes_when_there_is_no_read(monkeypatch):
    monkeypatch.setattr(SETTINGS.trading, "mtf_ladder", "auto")
    me = SimpleNamespace(mode="demo", _ladder_against={}, _ladder_cache=BoundedTTLCache(max_entries=8, ttl_sec=60.0),
                         data_feed=SimpleNamespace(fetch_rates=lambda s, timeframe, num_bars: None))
    v = JarvisOrchestrator._ladder_verdict(me, "XAUUSD", "BUY")
    assert v["mode"] == "enforce" and v["veto"] and v["tier"] == "unavailable"
    assert JarvisOrchestrator._ladder_verdict(me, "XAUUSD", "HOLD") is None
    me.data_feed = SimpleNamespace(fetch_rates=lambda s, timeframe, num_bars: _trend(0.5))
    me._ladder_cache = BoundedTTLCache(max_entries=8, ttl_sec=60.0)
    v = JarvisOrchestrator._ladder_verdict(me, "XAUUSD", "SELL")
    assert v["veto"] and v["tier"] == "against" and set(v["frames"]) == {tf for tf, _ in ml.FRAMES}


def test_an_against_read_keeps_vetoing_until_it_stays_clear_for_15_minutes():
    """ETHUSD 2026-12-17: 11 vetoes in 30 minutes, one read at the edge of the limit, and the order went in."""
    seen = {}
    against = {"side_score": -29.0, "tier": "against", "mult": 0.0, "veto": True}
    clear = {"side_score": -24.0, "tier": "small", "mult": 0.5, "veto": False}
    assert ml.hold_veto(seen, "ETHUSD", "SELL", clear, now=0.0) == clear          # nothing seen: passes
    assert ml.hold_veto(seen, "ETHUSD", "SELL", against, now=100.0)["veto"]
    held = ml.hold_veto(seen, "ETHUSD", "SELL", clear, now=400.0)
    assert held["veto"] and held["tier"] == "against_held" and held["mult"] == 0.0
    assert not ml.hold_veto(seen, "ETHUSD", "BUY", clear, now=400.0)["veto"]      # the other side is free
    assert not ml.hold_veto(seen, "SOLUSD", "SELL", clear, now=400.0)["veto"]
    assert not ml.hold_veto(seen, "ETHUSD", "SELL", clear, now=1000.0)["veto"]    # 15 minutes clear


def test_orchestrator_holds_the_ladder_veto(monkeypatch):
    monkeypatch.setattr(SETTINGS.trading, "mtf_ladder", "auto")
    me = SimpleNamespace(mode="demo", _ladder_cache={"ETHUSD": {"score": 40.0, "frames": {}}}, _ladder_against={})
    assert JarvisOrchestrator._ladder_verdict(me, "ETHUSD", "SELL")["tier"] == "against"
    me._ladder_cache = {"ETHUSD": {"score": 0.0, "frames": {}}}
    v = JarvisOrchestrator._ladder_verdict(me, "ETHUSD", "SELL")
    assert v["veto"] and v["tier"] == "against_held"
