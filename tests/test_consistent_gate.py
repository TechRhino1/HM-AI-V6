"""decision_engine.consistent_gate: one probability, one RR, one cost; margin once; history cap (cost audit)."""
import pytest

from jarvis.analytics import trade_math as tm
from jarvis.intelligence.decision_engine import consistent_gate
from jarvis.intelligence.honest_base_rates import HonestBaseRate


def _rate(wr, n=4000, bars=6200, tp=1.5):
    return lambda sym, style, tp=tp: HonestBaseRate(sym, "SWING(H1)", 365, n, wr, 1.0, 0.0, 0.4, bars=bars, tp_r=tp)


class Gold:  # USD-quoted, contract 100
    def order_calc_profit(self, side, symbol, lots, a, b):
        return ((b - a) if side == tm.BUY else (a - b)) * 100.0 * lots


def _gate(wr, rr=1.5, spread_px=0.26, margin=0.03, **kw):
    return consistent_gate("XAUUSD", "SWING", "BUY", 4200.0, 10.0, rr, spread_px, 0.0, 0.01, margin,
                           base_rate_fn=_rate(wr, **kw), mt5=Gold())


def test_same_p_rr_and_cost_feed_both_gates():
    g = _gate(0.45)
    # risk 10 x 100 x 0.01 = $10, reward $15 -> RR 1.5; spread $0.26 -> c_R 0.026
    assert g["money"] == "mt5" and g["rr"] == pytest.approx(1.5) and g["c_r"] == pytest.approx(0.026)
    assert g["p_be"] == pytest.approx(1.026 / 2.5)
    assert g["required"] == pytest.approx(1.026 / 2.5 + 0.03)                  # margin once
    assert g["ev_r"] == pytest.approx(tm.ev_r(g["p_used"], g["rr"], g["c_r"]))  # same p, RR, c_R
    assert g["passes"] and g["ev_r"] > 0


def test_base_rate_below_break_even_says_why():
    g = _gate(0.377)                       # the live log's honest wr at 1.5R
    assert not g["passes"]
    assert g["reason"] == "history does not support break-even at this RR"


def test_cluster_n_eff_is_trading_days_not_bar_count():
    g = _gate(0.45, n=4000, bars=6200)
    assert g["n_eff"] == pytest.approx(6200 / 24, abs=0.05)   # rounded to 0.1 in the record
    assert g["p_upper"] == pytest.approx(tm.wilson_upper(0.45, 6200 / 24), abs=1e-4)   # rounded to 4 dp
    assert g["p_used"] == pytest.approx(min(g["p_calibrated"], g["p_upper"]))


def test_no_base_rate_at_this_width_never_borrows_another():
    g = consistent_gate("XAUUSD", "SWING", "BUY", 4200.0, 10.0, 5.6, 0.26, 0.0, 0.01, 0.03,
                        base_rate_fn=_rate(0.6), mt5=Gold())
    assert not g["passes"] and "no base rate measured near RR 5.60" in g["reason"]


def test_wide_swing_targets_are_judged_at_their_own_width():
    """RR 4.1 used to be refused unjudged ('no base rate measured near RR'); it now reads the 4.0R rate."""
    seen = []
    def rate(sym, style, tp):
        seen.append(tp)
        return _rate(0.15, tp=tp)(sym, style, tp)
    g = consistent_gate("XAUUSD", "SWING", "BUY", 4200.0, 10.0, 4.1, 0.26, 0.0, 0.01, 0.03,
                        base_rate_fn=rate, mt5=Gold())
    assert seen == [4.0] and g["width"] == 4.0 and not g["passes"]  # 0.15 < P_BE ~0.20 + margin


def test_live_target_rr_resolves_to_its_measured_width():
    """The live targets are 2.4-2.9R: they used to fail 'no base rate measured near RR 2.50'."""
    seen = []
    def rate(sym, style, tp):
        seen.append(tp)
        return _rate(0.36, tp=tp)(sym, style, tp)
    g = consistent_gate("XAUUSD", "SWING", "BUY", 4200.0, 10.0, 2.5, 0.26, 0.0, 0.01, 0.03,
                        base_rate_fn=rate, mt5=Gold())
    assert seen == [2.5] and g["width"] == 2.5
    # 2.5R: P_BE = 1.026/3.5 = 0.293; required 0.323; measured 0.36 clears it
    assert g["passes"] and g["ev_r"] > 0
    below = consistent_gate("XAUUSD", "SWING", "BUY", 4200.0, 10.0, 2.85, 0.26, 0.0, 0.01, 0.03,
                            base_rate_fn=_rate(0.27, tp=3.0), mt5=Gold())
    assert below["width"] == 3.0 and not below["passes"]


def test_proxy_base_rate_never_passes():
    def proxy(sym, style, tp):
        import dataclasses
        return dataclasses.replace(_rate(0.6, tp=tp)(sym, style, tp), proxy=True)
    g = consistent_gate("XAUUSD", "DAY_TRADING", "BUY", 4200.0, 10.0, 1.5, 0.26, 0.0, 0.01, 0.03,
                        base_rate_fn=proxy, mt5=Gold())
    assert not g["passes"] and "proxy only" in g["reason"]


def test_consistent_floor_replaces_fixed_floors_only_when_on_and_passed(monkeypatch):
    from types import SimpleNamespace as NS
    from jarvis.config.settings import SETTINGS, consistent_floor, consistent_passed
    ok = NS(quality_gate=NS(consistent={"passes": True, "required": 0.323}))
    bad = NS(quality_gate=NS(consistent={"passes": False, "required": 0.323}))
    monkeypatch.setattr(SETTINGS.gates, "consistent_probability_gates", False)
    assert consistent_floor(ok, 0.52) == 0.52 and not consistent_passed(ok)
    monkeypatch.setattr(SETTINGS.gates, "consistent_probability_gates", True)
    assert consistent_floor(ok, 0.52) == 0.323 and consistent_passed(ok) and consistent_passed(ok.quality_gate)
    assert consistent_floor(bad, 0.52) == 0.52 and not consistent_passed(bad)
    assert consistent_floor(NS(quality_gate=NS(consistent={"passes": True, "required": 0.9})), 0.52) == 0.52


def test_threshold_above_one_rejects():
    g = _gate(0.99, rr=1.5, spread_px=40.0, margin=0.03)   # c_R 4.0 -> P_BE 2.0 > 1
    assert not g["passes"] and g["required"] > 1


def test_registry_money_when_no_terminal_gives_same_ratios():
    a = _gate(0.45)
    b = consistent_gate("XAUUSD", "SWING", "BUY", 4200.0, 10.0, 1.5, 0.26, 0.0, 0.01, 0.03,
                        base_rate_fn=_rate(0.45), mt5=None)
    assert b["money"] == "registry" and b["c_r"] == pytest.approx(a["c_r"]) and b["rr"] == pytest.approx(a["rr"])


def test_flag_off_keeps_every_live_gate_and_journals_the_consistent_result():
    """gates.consistent_probability_gates defaults off; other gate names are never touched."""
    from jarvis.config.settings import GateSettings
    assert GateSettings().consistent_probability_gates is False and GateSettings().prob_policy_margin == 0.03
    import inspect
    from jarvis.intelligence import decision_engine as de
    src = inspect.getsource(de.DecisionEngine._apply_quality_gate)
    swapped = src.split('for _name in (')[1].split(')')[0]
    assert set(n.strip().strip('"') for n in swapped.split(",") if n.strip()) == {
        "Calibrated Win Prob >= 50%", "Positive Expected Value", "Honest Base Rate + 5%"}
    for kept in ("Drawdown Safety Guard", "Spread Protection", "Risk/Reward >= 1.5", "Margin Capacity Limit",
                 "No Active Macro Shock", "Market Session Open", "Volatility Spike Circuit Breaker"):
        assert f'"{kept}"' in src


def test_base_rate_reads_binary_equivalent_not_closed_positive(tmp_path):
    """The replay trails stops, so 'closed positive' (win_rate) overstates the target-before-stop rate; the gate
    must read win_rate_equiv, which reproduces the measured expectancy (2026-12-10: AUDUSD 2.5R wr 0.365, E -0.07)."""
    import json
    from jarvis.intelligence.honest_base_rates import get_base_rate
    block = {"bars": 6000, "tp2.5_costs": {"n": 5000, "win_rate": 0.365, "win_rate_equiv": 0.27,
                                          "profit_factor": 0.9, "expectancy_r": -0.07, "break_even_wr": 0.2857}}
    p = tmp_path / "audit.json"
    p.write_text(json.dumps({"window_days": 365, "styles": {"SWING(H1)": {"AUDUSD": block}}}))
    hbr = get_base_rate("AUDUSD", "SWING", path=str(p), tp=2.5)
    assert hbr is not None and not hbr.proxy and hbr.win_rate == 0.27
    g = consistent_gate("AUDUSD", "SWING", "BUY", 0.65, 0.002, 2.5, 0.0001, 0.0, 0.1, 0.03,
                        base_rate_fn=lambda s, st, tp: get_base_rate(s, st, path=str(p), tp=tp))
    assert g["width"] == 2.5 and not g["passes"]
