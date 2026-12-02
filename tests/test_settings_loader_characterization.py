"""Characterization of `JarvisConfig.load()` over valid, invalid and edge-case JSON.

The golden file was generated from the hand-written loader before it became
table-driven (reports/ARCHITECTURE_PLAN_2026-12-01.md, step 1), so any change in
what a settings.json value does -- applied, ignored, warned about, or aborting the
rest of the load -- fails here. Regenerate only for an intended behaviour change:

    python tests/test_settings_loader_characterization.py --regen
"""
import copy
import dataclasses
import json
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jarvis.config import settings as settings_mod  # noqa: E402

GOLDEN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "settings_loader_golden.json")
ENV_KEYS = ("JARVIS_MODE", "JARVIS_PORT", "JARVIS_SYMBOLS", "JARVIS_CALIBRATED_ENTRY", "JARVIS_MAX_RISK_PCT")

ALL_TRADING_VALID = {
    "default_mode": "PAPER", "allowed_symbols": ["XAUUSD", "eurusd"], "magic_number": "123",
    "primary_timeframe": "M15", "use_calibrated_entry_policy": "yes", "exit_mode": "Institutional_Lock",
    "auto_tune": "DYNAMIC", "trade_style": "scalp", "stand_down_when_no_candidate": True,
    "probability_layer": "LogOdds", "disabled_strategies": ["choch_structural_reversal"],
    "scalp_max_spread_to_stop": 0.25, "scalp_stagnation_minutes": 30, "backtest_per_bar_spread": True,
    "scalp_disabled_strategies": ["trend_pullback"], "exit_hold_symbols": ["btcusd"],
    "exit_cells": {"xauusd|scalp": "LEGACY", "bad": "legacy", "EURUSD|SWING": "nonsense"},
    "calibrated_policy_trader": "on", "forward_test_modes": [" Paper ", "DEMO"],
    "gate_policy_max_soft_fail": "5", "gate_policy_min_recent_win_rate": "0.5",
    "max_daily_entries_per_symbol": 2.9, "quarantine_expectancy_r": "-0.3", "quarantine_window": "40",
}
ALL_RISK_VALID = {
    "max_risk_per_trade_pct": "0.5", "max_portfolio_risk_pct": 3, "max_daily_loss_pct": 4.0,
    "max_weekly_loss_pct": 8, "min_lot_max_risk_pct": 2.0, "max_drawdown_pct": 15,
    "max_open_positions": "4", "max_symbol_positions": 3.7, "recovery_channel_enabled": "true",
    "recovery_risk_pct": 0.4, "recovery_max_daily_loss_pct": 6, "recovery_max_attempts_per_day": 2,
    "max_sector_exposure_count": 1, "correlation_scaling_enabled": False, "correlation_scaling_floor": 0.5,
    "breakeven_clears_correlation": 0,
}

CASES = {
    "empty": {},
    "repo_shape": {"trading": {"magic_number": 888999, "default_mode": "demo", "allowed_symbols": ["BTCUSD"],
                               "exit_mode": "institutional_lock", "trade_style": "AUTO",
                               "calibrated_policy_trader": True, "forward_test_modes": ["paper", "demo"]},
                   "risk": {"max_open_positions": 2}, "gates": {}},
    "trading_all_valid": {"trading": ALL_TRADING_VALID},
    "risk_all_valid": {"risk": ALL_RISK_VALID},
    "ml_all_valid": {"ml": {"sgd_learning_rate": "0.1", "sgd_l2_regularization": 0.002, "brier_score_drift_threshold": 1}},
    "risk_invalid_values": {"risk": {"max_risk_per_trade_pct": "abc", "max_open_positions": "2.5",
                                     "max_drawdown_pct": None, "max_daily_loss_pct": [1], "recovery_risk_pct": True}},
    "risk_breakeven_stale_key": {"risk": {"breakeven_atr_trigger": 1.0, "max_open_positions": 5}},
    "ml_invalid_values": {"ml": {"sgd_learning_rate": "fast", "sgd_l2_regularization": None}},
    "default_mode_invalid": {"trading": {"default_mode": "turbo", "primary_timeframe": "H4"}},
    "default_mode_none": {"trading": {"default_mode": None}},
    "default_mode_live_upper": {"trading": {"default_mode": "LIVE"}},
    "allowed_symbols_string": {"trading": {"allowed_symbols": "XAU", "magic_number": 7}},
    "allowed_symbols_none_aborts": {"trading": {"allowed_symbols": None, "magic_number": 7},
                                    "gates": {"meta_label_mode": "enforce"}, "ml": {"sgd_learning_rate": 0.2}},
    "magic_number_bad_aborts": {"trading": {"magic_number": "abc", "primary_timeframe": "M5", "trade_style": "SCALP"},
                                "monitor": {"enabled": False}, "ml": {"sgd_learning_rate": 0.2}},
    "magic_number_bool": {"trading": {"magic_number": True}},
    "magic_number_float": {"trading": {"magic_number": 12.9}},
    "primary_timeframe_number": {"trading": {"primary_timeframe": 15}},
    "calibrated_entry_bool": {"trading": {"use_calibrated_entry_policy": True}},
    "calibrated_entry_off_string": {"trading": {"use_calibrated_entry_policy": "off"}},
    "calibrated_entry_number": {"trading": {"use_calibrated_entry_policy": 1}},
    "exit_mode_invalid": {"trading": {"exit_mode": "trailing"}},
    "exit_mode_legacy": {"trading": {"exit_mode": "LEGACY"}},
    "auto_tune_invalid": {"trading": {"auto_tune": "weekly"}},
    "trade_style_each": {"trading": {"trade_style": "h4_swing"}},
    "trade_style_invalid": {"trading": {"trade_style": "position"}},
    "stand_down_non_bool": {"trading": {"stand_down_when_no_candidate": "true"}},
    "probability_layer_invalid": {"trading": {"probability_layer": "freq"}},
    "disabled_strategies_not_list": {"trading": {"disabled_strategies": "A,B"}},
    "disabled_strategies_mixed": {"trading": {"disabled_strategies": ["a", 1, None]}},
    "scalp_spread_negative": {"trading": {"scalp_max_spread_to_stop": -0.1}},
    "scalp_spread_int": {"trading": {"scalp_max_spread_to_stop": 1}},
    "scalp_spread_bool": {"trading": {"scalp_max_spread_to_stop": True}},
    "scalp_spread_string": {"trading": {"scalp_max_spread_to_stop": "0.3"}},
    "scalp_stagnation_float": {"trading": {"scalp_stagnation_minutes": 30.0}},
    "scalp_stagnation_negative": {"trading": {"scalp_stagnation_minutes": -5}},
    "scalp_stagnation_bool": {"trading": {"scalp_stagnation_minutes": False}},
    "scalp_stagnation_zero": {"trading": {"scalp_stagnation_minutes": 0}},
    "backtest_spread_string": {"trading": {"backtest_per_bar_spread": "true"}},
    "scalp_disabled_not_list": {"trading": {"scalp_disabled_strategies": "TREND"}},
    "exit_hold_not_list": {"trading": {"exit_hold_symbols": "BTCUSD"}},
    "exit_cells_not_dict": {"trading": {"exit_cells": ["XAUUSD|SCALP"]}},
    "exit_cells_empty": {"trading": {"exit_cells": {}}},
    "calibrated_trader_bool_false": {"trading": {"calibrated_policy_trader": False}},
    "calibrated_trader_none": {"trading": {"calibrated_policy_trader": None}},
    "forward_modes_not_list": {"trading": {"forward_test_modes": "demo"}},
    "gate_policy_invalid": {"trading": {"gate_policy_max_soft_fail": "x", "gate_policy_min_recent_win_rate": None,
                                        "max_daily_entries_per_symbol": "two", "trade_style": "SWING"}},
    "gate_policy_bool": {"trading": {"gate_policy_max_soft_fail": True, "max_daily_entries_per_symbol": False}},
    "quarantine_invalid": {"trading": {"quarantine_expectancy_r": "bad", "quarantine_window": None}},
    "quarantine_valid": {"trading": {"quarantine_expectancy_r": -1, "quarantine_window": 10.5}},
    "trading_not_dict": {"trading": ["default_mode"], "risk": {"max_open_positions": 9}},
    "trading_string_aborts": {"trading": "default_mode", "ml": {"sgd_learning_rate": 0.2}},
    "trading_list_aborts_rest": {"trading": ["x"], "gates": {"meta_label_mode": "enforce"},
                                 "ml": {"sgd_learning_rate": 0.2}},
    "risk_not_dict_list": {"risk": ["max_open_positions"]},
    "sections_mixed": {"gates": {"meta_label_mode": "shadow", "unknown_key": 1},
                       "monitor": "not-a-dict", "verifier": {"enabled": "no"}},
    "full_combo": {"trading": ALL_TRADING_VALID, "risk": ALL_RISK_VALID,
                   "ml": {"sgd_learning_rate": 0.3}, "gates": {"meta_label_mode": "enforce"}},
}


def _flat(cfg) -> dict:
    out = {}
    for f in dataclasses.fields(cfg):
        for k, v in dataclasses.asdict(getattr(cfg, f.name)).items():
            out[f"{f.name}.{k}"] = v
    return out


def _run(case: dict, monkeypatch) -> dict:
    logs = []

    def _rec(level):
        return lambda msg, *a, **_k: logs.append(f"{level} {msg % a if a else msg}")

    for k in ENV_KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(settings_mod, "json", SimpleNamespace(load=lambda _f: copy.deepcopy(case)))
    monkeypatch.setattr(settings_mod, "logger", SimpleNamespace(
        warning=_rec("WARNING"), error=_rec("ERROR"), info=_rec("INFO"), critical=_rec("CRITICAL"), debug=_rec("DEBUG")))
    base = _flat(settings_mod.JarvisConfig())
    got = _flat(settings_mod.JarvisConfig.load())
    changed = {k: v for k, v in got.items() if base[k] != v}
    return json.loads(json.dumps({"changed": changed, "logs": logs}, sort_keys=True))


@pytest.mark.parametrize("name", sorted(CASES))
def test_loader_matches_golden(name, monkeypatch):
    with open(GOLDEN, encoding="utf-8") as fh:
        golden = json.load(fh)
    assert _run(CASES[name], monkeypatch) == golden[name]


def test_golden_covers_every_case():
    with open(GOLDEN, encoding="utf-8") as fh:
        assert sorted(json.load(fh)) == sorted(CASES)


if __name__ == "__main__" and "--regen" in sys.argv:
    mp = pytest.MonkeyPatch()
    result = {}
    for _name in sorted(CASES):
        with mp.context() as m:
            result[_name] = _run(CASES[_name], m)
    os.makedirs(os.path.dirname(GOLDEN), exist_ok=True)
    with open(GOLDEN, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(f"wrote {len(result)} cases to {GOLDEN}")
