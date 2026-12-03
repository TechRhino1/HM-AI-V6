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
    g = consistent_gate("XAUUSD", "SWING", "BUY", 4200.0, 10.0, 3.0, 0.26, 0.0, 0.01, 0.03,
                        base_rate_fn=_rate(0.6), mt5=Gold())
    assert not g["passes"] and "no base rate measured near RR 3.00" in g["reason"]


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
