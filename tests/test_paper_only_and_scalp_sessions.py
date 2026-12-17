"""Audit 2026-12-05, parts A and B: untested strategies stay on paper; Scalp is judged per symbol and session."""
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from jarvis.application.orchestrator import JarvisOrchestrator
from jarvis.backtesting import exit_geometry as EG
from jarvis.config.settings import SETTINGS
from jarvis.forward_tests import modes as M
from jarvis.intelligence import calibration as C
from jarvis.market import news
from tests.test_daily_calibration import TODAY, _alt, cal_file  # noqa: F401 - cal_file is a fixture
from tests.test_dispatch_vetoes import _orch
from tests.test_hybrid_order_routing import TestHybridSmartOrderRouting

NOW = datetime(2026, 12, 9, 13, 30, tzinfo=timezone.utc)


# A: paper-only strategies ---------------------------------------------------------------------

def _pass_with(strategy):
    o = _orch()
    o.trade_style = "SWING"
    o.order_manager = MagicMock()
    o.order_manager.cleanup_stale_pending_orders.return_value = []
    o.state_manager = MagicMock()
    o.mt5_client = MagicMock()
    decision = SimpleNamespace(decision="BUY", order_type="MARKET", dispatch_vetoes=[])
    cand = SimpleNamespace(symbol="XAUUSD", trade_style="SWING", bias="BUY", strategy=strategy, decision_obj=decision,
                           setup_grade="GRADE A", is_actionable=True, expected_value=1.0,
                           risk_reward_ratio=2.0, to_radar_item=lambda: {})
    with patch.object(JarvisOrchestrator, "scan_all_modes", return_value=(None, [cand], [])), \
         patch.object(JarvisOrchestrator, "_journal_paper") as paper, \
         patch("jarvis.observability.decision_journal.record_dispatch") as rec:
        o._orchestration_loop_single_pass()
    return o, paper, rec


def test_a_paper_only_strategy_is_recorded_on_paper_and_sends_nothing(monkeypatch):
    # This test is about the paper-only gate, not about whether the engine is enabled.
    # Set the dispatch switch explicitly so the result does not depend on the
    # operator's config/settings.json (engine_dispatch is false by default after
    # the 2026-12-16 profit restoration).
    monkeypatch.setattr(SETTINGS.trading, "engine_dispatch", True)
    monkeypatch.setattr(SETTINGS.trading, "engine_dispatch_styles", [])
    monkeypatch.setattr(SETTINGS.trading, "paper_only_strategies", ["CHOCH_STRUCTURAL_REVERSAL"])
    o, paper, rec = _pass_with(SimpleNamespace(value="CHOCH_STRUCTURAL_REVERSAL"))
    paper.assert_called_once()                                          # still on the paper record
    assert rec.call_args[0][0]["blocked_by"] == "STRATEGY_PAPER_ONLY"
    o.mt5_client.get_account_snapshot.assert_not_called()               # no order path was touched
    _, _, rec = _pass_with("TREND_PULLBACK")
    assert all(c[0][0].get("blocked_by") != "STRATEGY_PAPER_ONLY" for c in rec.call_args_list)


def test_the_setting_is_read_as_upper_case_names():
    from jarvis.config.settings import _TRADING_KEYS
    assert any(k[0] == "paper_only_strategies" for k in _TRADING_KEYS)
    assert SETTINGS.trading.paper_only_strategies == [s.upper() for s in SETTINGS.trading.paper_only_strategies]


# B: Scalp by market condition -----------------------------------------------------------------

def test_sessions_follow_the_utc_clock():
    assert [C.session(h) for h in (21, 0, 6, 7, 11, 12, 20)] == ["ASIA", "ASIA", "ASIA", "LONDON", "LONDON",
                                                                "NEW_YORK", "NEW_YORK"]
    assert C.key("XAUUSD", "SCALP", NOW) == "XAUUSD|SCALP@NEW_YORK" and C.key("XAUUSD", "SWING", NOW) == "XAUUSD|SWING"


def _scalps(hour, values, **extra):
    return [{"symbol": "XAUUSD", "style": "SCALP", "R": v, "ts": f"2026-12-{10 + i // 4:02d}T{hour:02d}:{i % 4 * 15:02d}:00+00:00",
             "exit_ts": f"2026-12-{10 + i // 4:02d}T{hour:02d}:{i % 4 * 15 + 10:02d}:00+00:00", "ready": True, "paper": True,
             "win_prob": 0.6, "cal_refuse": None, **extra} for i, v in enumerate(values)]


def test_a_scalp_cell_earns_in_its_own_session_only():
    rows = (_scalps(2, _alt(40, 1.0, -0.3), regime="TREND_BULL", strategy="BREAKOUT_EXPANSION", news_min=30.0)
            + _scalps(14, _alt(40, -1.0, 0.3), regime="RANGE", strategy="TREND_PULLBACK"))
    payload, events = C.build(rows, {"start": "2026-12-05"}, "2026-12-31")
    assert list(payload["earned"]) == ["XAUUSD|SCALP@ASIA"]
    assert payload["cells"]["XAUUSD|SCALP@NEW_YORK"]["state"] == "paper"
    assert [(e["event"], e["style"]) for e in events] == [("cell_earned", "SCALP@ASIA")]
    cond = payload["scalp_conditions"]
    assert {g["label"]: g["n"] for g in cond["session"]} == {"ASIA": 40, "NEW_YORK": 40}
    assert {g["label"] for g in cond["regime"]} == {"TREND_BULL", "RANGE"}
    assert {g["label"]: g["n"] for g in cond["news"]} == {"within 1 hour after a release": 40, "no release on record": 40}
    assert {(s["style"], s["strategy"]): s["mean_r"] > 0 for s in payload["strategies"]} == {
        ("SCALP", "BREAKOUT_EXPANSION"): True, ("SCALP", "TREND_PULLBACK"): False}


def test_an_earned_scalp_session_does_not_send_in_another_session(cal_file, monkeypatch):  # noqa: F811
    cal_file(cells={}, switch={"enforce": False}, earned={"XAUUSD|SCALP@ASIA": {"since": "2026-12-12"}})
    monkeypatch.setattr(C, "session", lambda hour: "ASIA")
    assert C.earned("XAUUSD", "SCALP") is True
    assert [o["style"] for o in C.earned_overrides({"XAUUSD"})] == ["SCALP"]
    assert any(o["reason"] == "earned on paper" for o in EG._overrides_for("XAUUSD"))
    monkeypatch.setattr(C, "session", lambda hour: "LONDON")
    assert C.earned("XAUUSD", "SCALP") is False and C.earned_overrides({"XAUUSD"}) == []


def test_the_style_list_shows_a_scalp_cell_with_its_session(cal_file, tmp_path):  # noqa: F811
    cal_file(cells={"XAUUSD|SCALP@NEW_YORK": {"n": 12, "mean_r": 0.1, "state": "paper"}})
    scalp = next(r for r in M.legacy_status(str(tmp_path / "none.json")) if r["module"] == "legacy:SCALP")
    assert [c["symbol"] for c in scalp["cells"]] == ["XAUUSD New York"]


def _release(minutes_ago, **over):
    return {"source": "live_feed", "is_fallback": False, "time_quality": "exact", "impact": "HIGH",
            "affected_pairs": ["XAUUSD"], "timestamp_iso": (NOW.timestamp() - minutes_ago * 60), **over}


def test_minutes_since_the_last_high_impact_release(monkeypatch):
    from datetime import timedelta
    rows = [dict(_release(0), timestamp_iso=(NOW - timedelta(minutes=m)).isoformat()) for m in (300, 45)]
    rows.append(dict(_release(0), timestamp_iso=(NOW + timedelta(minutes=20)).isoformat()))       # not out yet
    rows.append(dict(_release(0), timestamp_iso=(NOW - timedelta(minutes=5)).isoformat(), is_fallback=True))
    monkeypatch.setattr(news.GLOBAL_NEWS_ENGINE, "get_news_calendar", lambda max_wait=0.2: rows)
    assert news.minutes_since_high_impact("XAUUSD", NOW) == 45.0
    assert news.minutes_since_high_impact("EURUSD", NOW) is None


class TestScalpSpreadAtSend(TestHybridSmartOrderRouting):
    """The live quote, not the scan's bar, decides whether a Scalp's spread fits its stop."""

    def _send(self, style, spread):
        from jarvis.data.schemas import DecisionObject
        ctx = MagicMock(current_price=2400.0, bid=2400.0 - spread / 2, ask=2400.0 + spread / 2)
        dec = DecisionObject(
            symbol="XAUUSD", timestamp=datetime.now(timezone.utc), regime="TREND_PULLBACK", bias="BUY",
            probabilities={"BUY": 0.75, "SELL": 0.25}, strategy="TREND_PULLBACK", order_type="MARKET",
            entry_price=2400.0, stop_loss=2395.0, take_profit=2412.5, risk_reward_ratio=2.5,
            calculated_risk_percent=0.5, expected_value=1.5, model_confidence=0.85, adversarial_penalty=0.0,
            invalidation_levels=[], bull_case=[], bear_case=[], risk_factors=[],
            quality_gate=MagicMock(failing_reasons=[]), decision="EXECUTE", execution_authorized=True,
            context=ctx, trade_style=style)
        self.mock_mt5.get_tick.return_value = {"bid": ctx.bid, "ask": ctx.ask, "age_s": 0.1}
        self.mock_mt5.send_market_order.return_value = {"status": "FILLED", "ticket": 1, "price": ctx.ask}
        with patch.object(SETTINGS.trading, "scalp_max_spread_to_stop", 0.08):
            return self.engine.execute_decision(dec, lots=0.01)

    def test_a_scalp_is_refused_when_the_live_spread_is_too_wide_for_its_stop(self):
        res = self._send("SCALP", spread=0.60)                           # 12% of a 5.00 stop, limit 8%
        self.assertEqual(res["status"], "BLOCKED")
        self.assertIn("SCALP_SPREAD_AT_SEND", res["reason"])
        self.mock_mt5.send_market_order.assert_not_called()

    def test_other_styles_and_a_tight_scalp_are_not_refused_for_spread(self):
        for style, spread in (("SWING", 0.60), ("SCALP", 0.20)):
            self.assertNotIn("SCALP_SPREAD_AT_SEND", str(self._send(style, spread).get("reason")))


for _name in [n for n in dir(TestHybridSmartOrderRouting) if n.startswith("test_")]:
    setattr(TestScalpSpreadAtSend, _name, None)                          # the parent's own tests run in their file
del TestHybridSmartOrderRouting
