"""SCALP switches (reports/SCALP_M5_PREREG_2026-11-30.md): defaults are the old behaviour."""
import math

from jarvis.config.settings import SETTINGS, TradingSettings
from jarvis.intelligence.decision_engine import _scalp_cost_cap, spread_to_stop


def test_defaults_are_the_behaviour_before():
    t = TradingSettings()
    assert t.scalp_max_spread_to_stop == 0.0          # H1 gate off
    assert t.scalp_stagnation_minutes == 45           # H2: the old 45-min stall exit (2700 s live)
    assert t.scalp_disabled_strategies == []          # H3: every strategy still a SCALP candidate


def test_disabled_styles_are_never_scanned(monkeypatch):
    from types import SimpleNamespace
    from jarvis.application.orchestrator import JarvisOrchestrator
    seen = []
    fake = SimpleNamespace(symbols=["EURUSD"],
                           run_cycle_for_symbol=lambda s, st, d: seen.append(st) or {"decision": None},
                           opportunity_arbiter=SimpleNamespace(rank_and_select_best=lambda c: (None, [])))
    assert TradingSettings().disabled_styles == []                     # default: all five styles
    monkeypatch.setattr(SETTINGS.trading, "disabled_styles", ["SCALP"])
    JarvisOrchestrator.scan_all_modes(fake, dry_run=True, symbols=["EURUSD"])
    assert sorted(seen) == sorted(["SWING", "H4_SWING", "D1_SWING", "DAY_TRADING"])


def test_spread_to_stop():
    # NAS100: 1.5 pip spread, pip 0.1, 6-point stop -> 0.15 / 6 = 2.5%
    assert abs(spread_to_stop(1.5, 0.1, 6.0) - 0.025) < 1e-12
    assert math.isinf(spread_to_stop(1.0, 0.0001, 0.0))


def test_cost_gate_only_for_scalp(monkeypatch):
    assert TradingSettings().scalp_max_spread_to_stop == 0.0   # off by default (settings.json may set it)
    monkeypatch.setattr(SETTINGS.trading, "scalp_max_spread_to_stop", 0.05)
    assert _scalp_cost_cap("SCALP") == 0.05
    assert _scalp_cost_cap("DAY_TRADING") == 0.0
    assert _scalp_cost_cap("") == 0.0


def test_backtest_per_bar_spread_converts_points_to_pips():
    from jarvis.backtesting.engine import bar_spread_pips
    from jarvis.data.symbol_registry import resolve
    assert TradingSettings().backtest_per_bar_spread is False           # default: one median spread per run
    eth = resolve("ETHUSD")                                              # digits 2, pip 0.01: points == pips
    assert abs(bar_spread_pips({"spread": 345}, eth, 9.9) - 345.0) < 1e-9
    eur = resolve("EURUSD")                                              # digits 5, pip 0.0001: 10 points = 1 pip
    assert abs(bar_spread_pips({"spread": 12}, eur, 9.9) - 1.2) < 1e-9
    assert bar_spread_pips({}, eur, 9.9) == 9.9                          # no column: the run's median
    assert bar_spread_pips({"spread": float("nan")}, eur, 9.9) == 9.9
    assert bar_spread_pips({"spread": 0}, eur, 9.9) == 9.9                # XM history: 0 = not recorded


def test_the_scalp_spread_guard_is_a_hard_gate():
    from jarvis.intelligence.gate_policy import AdaptiveGatePolicy
    from jarvis.intelligence.gate_registry import HARD_GATES
    assert "SCALP Spread/Stop Cost" in HARD_GATES
    assert AdaptiveGatePolicy(allow_soften=True).decide(["SCALP Spread/Stop Cost"], 0.9)[0] == "BLOCK"
