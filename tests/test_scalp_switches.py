"""SCALP switches (reports/SCALP_M5_PREREG_2026-11-30.md): defaults are the old behaviour."""
import math

from jarvis.config.settings import SETTINGS, TradingSettings
from jarvis.intelligence.decision_engine import _scalp_cost_cap, spread_to_stop


def test_defaults_are_the_behaviour_before():
    t = TradingSettings()
    assert t.scalp_max_spread_to_stop == 0.0          # H1 gate off
    assert t.scalp_stagnation_minutes == 45           # H2: the old 45-min stall exit (2700 s live)
    assert t.scalp_disabled_strategies == []          # H3: every strategy still a SCALP candidate


def test_spread_to_stop():
    # NAS100: 1.5 pip spread, pip 0.1, 6-point stop -> 0.15 / 6 = 2.5%
    assert abs(spread_to_stop(1.5, 0.1, 6.0) - 0.025) < 1e-12
    assert math.isinf(spread_to_stop(1.0, 0.0001, 0.0))


def test_cost_gate_only_for_scalp(monkeypatch):
    assert _scalp_cost_cap("SCALP") == 0.0            # off by default
    monkeypatch.setattr(SETTINGS.trading, "scalp_max_spread_to_stop", 0.05)
    assert _scalp_cost_cap("SCALP") == 0.05
    assert _scalp_cost_cap("DAY_TRADING") == 0.0
    assert _scalp_cost_cap("") == 0.0
