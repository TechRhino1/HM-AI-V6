"""Hand-worked examples for jarvis.analytics.trade_math (arithmetic written out in each comment)."""
import math

import pytest

from jarvis.analytics import trade_math as tm


class FakeMT5:
    """order_calc_profit for USD-quoted symbols (contract x move x lots) and USDJPY (JPY P&L / close)."""
    CONTRACT = {"GOLD.i#": 100.0, "EURUSD#": 100000.0, "USDJPY#": 100000.0}

    def order_calc_profit(self, side, symbol, lots, open_px, close_px):
        move = (close_px - open_px) if side == tm.BUY else (open_px - close_px)
        quote = move * self.CONTRACT[symbol] * lots
        return quote / close_px if symbol == "USDJPY#" else quote


mt5 = FakeMT5()


def test_gold_bracket_cost_break_even_and_ev():
    # BUY 0.01 gold @4200.00, SL 4190.00, TP 4225.00: risk 10.00 x 100 x 0.01 = $10, reward 25 x 1 = $25
    risk, reward = tm.bracket_ccy(mt5, tm.BUY, "GOLD.i#", 0.01, 4200.0, 4190.0, 4225.0)
    assert risk == pytest.approx(10.0) and reward == pytest.approx(25.0)
    rr = reward / risk                                   # 2.5
    spread = tm.spread_cost_ccy(mt5, "GOLD.i#", 0.01, 4200.00, 4200.26)  # 0.26 x 100 x 0.01 = $0.26
    assert spread == pytest.approx(0.26)
    c = tm.cost_r(spread, risk)                          # 0.26 / 10 = 0.026
    assert c == pytest.approx(0.026)
    assert tm.break_even_p(rr, c) == pytest.approx(1.026 / 3.5)          # 0.293143
    assert tm.ev_r(0.35, rr, c) == pytest.approx(0.875 - 0.65 - 0.026)   # 0.199


def test_short_bracket_sign_aware():
    # SELL 0.02 EURUSD @1.16000, SL 1.16150, TP 1.15700: risk 0.0015 x 100000 x 0.02 = $3, reward $6
    risk, reward = tm.bracket_ccy(mt5, tm.SELL, "EURUSD#", 0.02, 1.16000, 1.16150, 1.15700)
    assert risk == pytest.approx(3.0) and reward == pytest.approx(6.0)
    with pytest.raises(ValueError):          # a SELL with its stop below entry is a wrong-sided bracket
        tm.bracket_ccy(mt5, tm.SELL, "EURUSD#", 0.02, 1.16000, 1.15700, 1.16150)


def test_conversion_comes_from_mt5_not_price_distance():
    # BUY 0.01 USDJPY @150.000, SL 149.500: JPY loss 0.5 x 100000 x 0.01 = 500 JPY -> / 149.5 = $3.3445
    risk, _ = tm.bracket_ccy(mt5, tm.BUY, "USDJPY#", 0.01, 150.0, 149.5, 151.0)
    assert risk == pytest.approx(500 / 149.5)
    assert risk != pytest.approx(0.5 * 0.01)   # what "money / price distance" style maths would get


def test_costs_scale_with_actual_volume_and_minimum_charge():
    # $3.5/lot/side with a $0.10 minimum per side: 0.02 lot -> max(0.10, 0.07) x 2 = 0.20; 1 lot -> 7.00
    assert tm.commission_round_trip_ccy(0.02, 3.5, 0.10) == pytest.approx(0.20)
    assert tm.commission_round_trip_ccy(1.0, 3.5, 0.10) == pytest.approx(7.0)
    assert tm.commission_round_trip_ccy(0.5, 0.0) == 0.0          # XM Ultra Low: none
    # spread money doubles with the lot, so its R cost is constant only while risk doubles too
    s1 = tm.spread_cost_ccy(mt5, "GOLD.i#", 0.01, 4200.0, 4200.26)
    s2 = tm.spread_cost_ccy(mt5, "GOLD.i#", 0.02, 4200.0, 4200.26)
    assert s2 == pytest.approx(2 * s1)
    # a minimum-lot trade whose stop is tighter than the 1% target: same $ cost, more R cost
    assert tm.cost_r(s1, 5.0) == pytest.approx(2 * tm.cost_r(s1, 10.0))


def test_swap_mode_zero_is_disabled():
    assert tm.swap_frac(4200.0, -69.5, 0, 0.01, 100.0) == 0.0     # GOLD.i# on the audited account
    assert tm.swap_frac(4200.0, -69.5, 1, 0.01, 100.0) == pytest.approx(-0.695 / 4200.0)


def test_cluster_n_eff_shrinks_correlated_trades():
    # 4 clusters of 2 identical outcomes: p=0.5, cluster residuals +-1 -> Var = 4/64, n_eff = 0.25/0.0625 = 4
    p, n_eff = tm.cluster_n_eff([1, 1, 0, 0, 1, 1, 0, 0], ["a", "a", "b", "b", "c", "c", "d", "d"])
    assert p == 0.5 and n_eff == pytest.approx(4.0)
    _, n_ind = tm.cluster_n_eff([1, 1, 0, 0, 1, 1, 0, 0], list("abcdefgh"))
    assert n_ind == pytest.approx(8.0)


def test_wilson_upper_hand_value():
    # p=0.5, n=4: centre 0.5+3.8416/8=0.9802; half 1.96*sqrt(0.0625+0.060025)=0.68607; /1.9604 -> 0.84997
    assert tm.wilson_upper(0.5, 4) == pytest.approx(0.84997, abs=1e-4)
    assert tm.wilson_upper(0.5, 4) > tm.wilson_upper(0.5, 400) > 0.5


def test_single_probability_gate_margin_once_and_ev_implied():
    rr, c, m = 2.5, 0.026, 0.03
    ok, req, _ = tm.probability_gate(0.33, rr, c, m)
    assert ok and req == pytest.approx(1.026 / 3.5 + 0.03)
    assert tm.ev_r(req, rr, c) > 0                     # positive margin -> EV gate implied
    assert not tm.probability_gate(0.32, rr, c, m)[0]
    ok, req, why = tm.probability_gate(0.99, 0.01, 0.0, m)   # P_BE 0.990 + 0.03 > 1 -> reject
    assert not ok and req > 1 and "exceeds 1" in why
    assert tm.p_used(0.62, 0.45) == 0.45 and tm.p_used(0.40, 0.45) == 0.40 and tm.p_used(0.4, None) == 0.4


def test_bad_inputs_refused():
    with pytest.raises(ValueError):
        tm.break_even_p(0.0, 0.0)
    with pytest.raises(ValueError):
        tm.cost_r(1.0, 0.0)
    assert math.isclose(tm.break_even_p(1.0, 0.0), 0.5)
