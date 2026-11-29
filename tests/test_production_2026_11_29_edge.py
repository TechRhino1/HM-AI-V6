"""Production audit 2026-11-29, PR 3: one style per symbol, the journal-refit confidence curve,
and the edge-study arithmetic."""
from types import SimpleNamespace

import pytest


# ── One style per symbol: best TRAIN expectancy among gate-allowed styles ───

@pytest.fixture
def evidence(monkeypatch):
    from jarvis.backtesting import exit_geometry as eg
    ev = {"DAY_TRADING": {"trades": 60, "expectancy_r": 0.30, "train_trades": 50, "train_expectancy_r": 0.05},
          "SWING": {"trades": 40, "expectancy_r": 0.10, "train_trades": 40, "train_expectancy_r": 0.20},
          "H4_SWING": {"trades": 30, "expectancy_r": 0.50, "train_trades": 30, "train_expectancy_r": 0.90}}
    monkeypatch.setattr(eg, "_engine_evidence", lambda s: ev if s == "ETHUSD" else None)
    # H4 has the best train figure but the gate refuses it.
    monkeypatch.setattr(eg, "deployment_refusal", lambda s, st=None: "REFUSED" if st == "H4_SWING" else None)
    return eg


@pytest.mark.calibrated_exits  # the real primary_style, not the conftest stub
def test_primary_style_is_the_best_train_cell_the_gate_allows(evidence):
    # SWING wins on train (+0.20) although DAY has the better holdout (+0.30): no holdout selection.
    assert evidence.primary_style("ETHUSD") == "SWING"
    assert evidence.primary_style("EURUSD") is None  # no engine evidence -> no constraint


@pytest.mark.calibrated_exits
def test_auto_refuses_a_second_style_for_the_same_symbol(evidence):
    from jarvis.intelligence.auto_style import live_allowed
    day = SimpleNamespace(symbol="ETHUSD", trade_style="DAY_TRADING", decision_obj=None)
    swing = SimpleNamespace(symbol="ETHUSD", trade_style="SWING", decision_obj=None)
    assert live_allowed(day) == "not_primary_style"
    assert live_allowed(swing) is None



@pytest.mark.calibrated_exits
def test_an_unaffordable_primary_hands_over_to_the_next_train_cell(evidence, monkeypatch):
    from jarvis.data import symbol_registry
    from jarvis.intelligence import auto_style
    from jarvis.risk import account_tier
    monkeypatch.setattr(symbol_registry, "get_dollar_risk_per_price_unit", lambda s, *a: 1.0)
    monkeypatch.setattr(account_tier, "min_lot_risk_cap", lambda bal, sym, st="": (5.0, 1.0))
    monkeypatch.setattr(auto_style, "_UNAFFORDABLE", {})

    def cand(style, stop):
        return SimpleNamespace(symbol="ETHUSD", trade_style=style,
                               decision_obj=SimpleNamespace(entry_price=3000.0, stop_loss=3000.0 - stop))
    day, swing = cand("DAY_TRADING", 100.0), cand("SWING", 1000.0)  # min-lot risk $1 vs $10, cap $5
    assert auto_style.live_allowed(day, equity=500.0) == "not_primary_style"  # SWING still primary
    assert auto_style.live_allowed(swing, equity=500.0) == "unaffordable"
    assert auto_style.live_allowed(day, equity=500.0) is None                 # DAY takes over
    assert auto_style.live_allowed(cand("SWING", 300.0), equity=500.0) is None  # SWING fits again
    assert auto_style.live_allowed(day, equity=500.0) == "not_primary_style"

def test_auto_dispatches_the_picked_candidates_own_style():
    # normalise_style maps unknown names, AUTO included, to SWING: AUTO must never reach it raw.
    import inspect
    from jarvis.application import orchestrator
    from jarvis.market.data_feed import normalise_style
    assert normalise_style("AUTO") == "SWING"  # the hazard
    src = inspect.getsource(orchestrator.JarvisOrchestrator._apply_auto_style)
    assert "normalise_style(self.trade_style" not in src and "_normalize_style(self.trade_style" not in src


# ── Confidence curve refit from the journal: live only ──────────────────────

def _orch(rows):
    from jarvis.application.orchestrator import JarvisOrchestrator
    from jarvis.intelligence.confidence import ConfidenceCalibrationEngine
    o = JarvisOrchestrator.__new__(JarvisOrchestrator)
    o.decision_engine = SimpleNamespace(calibrator=ConfidenceCalibrationEngine())
    o.trade_memory = SimpleNamespace(fetch_all_trades=lambda: rows)
    return o


def _journal():
    # 30 losers forecast at 0.55 -> the 0.5-0.6 bin must come down from the hand-set 0.59.
    return [{"raw_win_prob": 0.55, "is_win": 0} for _ in range(30)]


def test_refit_runs_live(monkeypatch):
    from jarvis.config import runtime
    monkeypatch.setattr(runtime, "is_offline", lambda: False)
    o = _orch(_journal())
    o._refit_confidence_curve()
    assert o.decision_engine.calibrator.calibration_curve[(0.5, 0.6)] < 0.59


def test_refit_never_runs_offline(monkeypatch):
    from jarvis.config import runtime
    monkeypatch.setattr(runtime, "is_offline", lambda: True)
    o = _orch(_journal())
    o._refit_confidence_curve()
    assert o.decision_engine.calibrator.calibration_curve[(0.5, 0.6)] == 0.59


# ── Edge-study arithmetic ───────────────────────────────────────────────────

def _tr(r, mfe_r, gross=None):
    g = r if gross is None else gross
    return {"pnl_r": r, "mfe": mfe_r, "risk_dist": 1.0, "type": "BUY", "entry": 100.0, "exit": 100.0 + g}


def test_tp_replay_books_the_target_net_of_the_trades_own_cost():
    from tools.edge_study import replay_tp
    # Reached 1.6R then stopped (gross -1.0, net -1.05, cost 0.05): TP 1.5 books 1.45.
    # Never reached 1.5R: unchanged.
    assert replay_tp([_tr(-1.05, 1.6, gross=-1.0), _tr(0.4, 0.8)], 1.5) == pytest.approx([1.45, 0.4])


def test_pbo_is_zero_when_one_variant_dominates_and_high_for_noise():
    import random
    from tools.edge_study import pbo_cscv
    ts = [f"2026-01-{d:02d}T{h:02d}" for d in range(1, 29) for h in (1, 13)]
    clear = {"best": [(t, 1.0) for t in ts], "mid": [(t, 0.0) for t in ts], "worst": [(t, -1.0) for t in ts]}
    assert pbo_cscv(clear) == 0.0
    rnd = random.Random(1)
    noise = {f"v{i}": [(t, rnd.gauss(0, 1)) for t in ts] for i in range(6)}
    assert pbo_cscv(noise) > 0.2
