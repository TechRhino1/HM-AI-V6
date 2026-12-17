"""GateTrace: every order attempt records which gate decided it (plan Phase 1)."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from jarvis.application import orchestrator as orch_mod
from jarvis.application.orchestrator import JarvisOrchestrator
from jarvis.config.settings import SETTINGS
from jarvis.observability import decision_journal as dj
from jarvis.risk.risk_engine import gate_for_reason


@pytest.fixture(autouse=True)
def _engine_dispatch_on(monkeypatch):
    """These tests pin the dispatch path; the live deployment switch is off by design."""
    monkeypatch.setattr(SETTINGS.trading, "engine_dispatch", True)


def test_trace_reports_the_first_rejecting_gate():
    t = dj.GateTrace("EURUSD", "SWING", "BUY")
    t.add("EXEC_READY", "PASS").add("SIZE_HEAT", "SCALE", value=0.5)
    assert t.blocked_by() is None and t.final() == "SENT"
    t.reject("HARD_SYMBOL_LIMIT", "2 pos", value=2, threshold=2).reject("NEWS_BLACKOUT", "x")
    assert t.blocked_by() == "HARD_SYMBOL_LIMIT"


def test_trace_of_ignores_decisions_without_a_trace():
    assert dj.trace_of(SimpleNamespace()) is None
    assert dj.trace_of(SimpleNamespace(gate_trace="junk")) is None


def test_repeated_identical_rejection_is_journaled_once_but_sends_always():
    dj._LAST.clear()
    with patch.object(dj, "record_dispatch") as rec:
        for _ in range(3):
            dj.record_attempt(dj.GateTrace("XAUUSD", "SCALP", "SELL").reject("COOLDOWN_GUARD", "cd"))
        assert rec.call_count == 1
        for _ in range(2):
            dj.record_attempt(dj.GateTrace("XAUUSD", "SCALP", "SELL"), status="FILLED", ticket=1)
        assert rec.call_count == 3
    row = rec.call_args_list[0][0][0]
    assert row["blocked_by"] == "COOLDOWN_GUARD" and row["gates"][0]["reason"] == "cd"


def test_gate_verdicts_metric_counts_every_attempt():
    from jarvis.observability.instruments import GATE_VERDICTS
    want = {"gate": "UNSPLIT_RR_GATE", "verdict": "REJECT", "origin": "arbiter"}

    def count():
        return sum(s["value"] for s in GATE_VERDICTS.samples() if s["labels"] == want)

    dj._LAST.clear()
    before = count()
    with patch.object(dj, "record_dispatch"):
        for _ in range(3):
            dj.record_attempt(dj.GateTrace("GBPUSD", "SWING").reject("UNSPLIT_RR_GATE", "rr"))
    assert count() == before + 3


def test_risk_reasons_map_to_stable_gate_names():
    assert gate_for_reason("Max Weekly Loss breached (10.49% >= 10.00%).") == "DRAWDOWN_GUARD"
    assert gate_for_reason("HOLDOUT_GATE: XAUUSD walk-forward holdout -0.1R") == "HOLDOUT_GATE"
    assert gate_for_reason("Portfolio Risk Budget exceeded (3%)") == "PORTFOLIO_RISK_BUDGET"
    assert gate_for_reason("something new") == "RISK_OTHER"


def _loop_orch():
    o = object.__new__(JarvisOrchestrator)
    o.mode = "demo"
    o.trade_style = "SWING"
    o.order_manager = MagicMock()
    o.order_manager.cleanup_stale_pending_orders.return_value = []
    o.state_manager = MagicMock()
    o.mt5_client = MagicMock()
    return o


def test_arbiter_records_a_not_exec_ready_candidate_with_its_gate():
    dj._LAST.clear()
    o = _loop_orch()
    decision = SimpleNamespace(decision="WAIT", dispatch_vetoes=[])
    cand = SimpleNamespace(symbol="USDCHF", trade_style="SWING", bias="BUY", decision_obj=decision,
                           setup_grade="GRADE C", is_actionable=False, expected_value=0.1,
                           risk_reward_ratio=1.0, to_radar_item=lambda: {})
    with patch.object(JarvisOrchestrator, "scan_all_modes", return_value=(None, [cand], [])), \
         patch.object(JarvisOrchestrator, "_calibrated_route_allows", return_value=False), \
         patch.object(orch_mod, "_is_exec_ready", return_value=False), \
         patch("jarvis.observability.decision_journal.record_dispatch") as rec:
        o._orchestration_loop_single_pass()
    rec.assert_called_once()
    row = rec.call_args[0][0]
    assert row["blocked_by"] == "EXEC_READY" and row["origin"] == "arbiter"
    assert isinstance(decision.gate_trace, dj.GateTrace)


def test_arbiter_vetoed_candidate_keeps_the_legacy_row_fields():
    dj._LAST.clear()
    o = _loop_orch()
    decision = SimpleNamespace(decision="EXECUTE", order_type="MARKET", dispatch_vetoes=["SESSION_BLACKOUT"])
    cand = SimpleNamespace(symbol="EURUSD", trade_style="SWING", bias="SELL", decision_obj=decision,
                           setup_grade="GRADE A", is_actionable=True, expected_value=1.0,
                           risk_reward_ratio=2.0, to_radar_item=lambda: {})
    with patch.object(JarvisOrchestrator, "scan_all_modes", return_value=(None, [cand], [])), \
         patch.object(orch_mod, "_is_exec_ready", return_value=True), \
         patch("jarvis.observability.decision_journal.record_dispatch") as rec:
        o._orchestration_loop_single_pass()
    row = rec.call_args[0][0]
    assert row["status"] == "VETOED" and row["vetoes"] == ["SESSION_BLACKOUT"]
    assert row["blocked_by"] == "DISPATCH_VETOES"
    assert [g["gate"] for g in row["gates"]] == ["EXEC_READY", "DISPATCH_VETOES"]


@pytest.mark.parametrize("refusal,symbols_tried", [("LATE_ENTRY: price is past the plan", ["ETHUSD", "SOLUSD"]),
                                                   ("other refusal", ["ETHUSD"])])
def test_a_late_entry_does_not_use_up_the_pass(refusal, symbols_tried):
    """A late setup can stay top-ranked for hours; the next candidate must still get its turn."""
    dj._LAST.clear()
    with patch("jarvis.application.orchestrator.MT5Client"), patch("jarvis.application.orchestrator.ExecutionEngine"), \
         patch.object(SETTINGS.trading, "paper_only_strategies", []):
        o = JarvisOrchestrator(symbols=["ETHUSD", "SOLUSD"], mode="paper", trade_style="SWING")
    o.mt5_client.get_pending_orders.return_value = []
    o.mt5_client.get_tick.return_value = None
    o.mt5_client.get_symbol_trading_spec.return_value = {
        "trade_contract_size": 1.0, "trade_tick_value": 0.01, "trade_tick_size": 0.01,
        "volume_min": 0.01, "volume_max": 100.0, "volume_step": 0.01}
    o.state_manager = MagicMock(positions=[], account=MagicMock(equity=10000.0, balance=10000.0, margin=0.0))
    o.risk_engine = MagicMock()
    o.risk_engine.authorize_execution.return_value = {"authorized": True, "lots": 0.1}
    o._calibrated_entry_decision = MagicMock(return_value=None)
    o._is_news_blackout = MagicMock(return_value=False)
    o.execution_engine.execute_decision.return_value = {"status": "BLOCKED", "reason": refusal}

    def cand(symbol):
        d = SimpleNamespace(symbol=symbol, decision="EXECUTE", order_type="LIMIT", dispatch_vetoes=[], bias="SELL",
                            entry_price=100.0, stop_loss=102.0, take_profit=94.0, risk_reward_ratio=3.0,
                            strategy="TREND_FOLLOWING", trade_style="SWING", expected_value=1.0)
        ctx = MagicMock(current_price=100.0)
        ctx.volatility.atr, ctx.volatility.current_spread_pips = 1.0, 0.0
        return SimpleNamespace(symbol=symbol, trade_style="SWING", bias="SELL", decision_obj=d, context=ctx,
                               setup_grade="GRADE A", is_actionable=True, expected_value=1.0, utility_score=1.0,
                               risk_reward_ratio=3.0, win_prob=60.0, confluence_score=80.0, to_radar_item=lambda: {})

    with patch.object(JarvisOrchestrator, "scan_all_modes", return_value=(None, [cand("ETHUSD"), cand("SOLUSD")], [])), \
         patch.object(orch_mod, "_is_exec_ready", return_value=True), patch.object(dj, "record_dispatch") as rec:
        o._orchestration_loop_single_pass()
    assert [c.args[0].symbol for c in o.execution_engine.execute_decision.call_args_list] == symbols_tried, \
        [r.args[0].get("gates", [{}])[-1] for r in rec.call_args_list]
