"""Trade money maths in account currency: the one place for swap, cost-in-R, break-even, EV and the
cluster-aware win-rate bound. Research harnesses and the live gates import it; nothing re-derives it.

Units (the suffix says which, never both):
  *_ccy   money in the ACCOUNT currency (read it from MT5 account_info().currency; USD on the audited
          XM account). Money is priced with mt5.order_calc_profit, never by dividing by a price distance.
  *_r     multiples of the initial monetary risk (entry -> ORIGINAL stop, actual lot).
  *_frac  fraction of notional (research harnesses that work per unit of notional).

    RR    = gross_reward_ccy / initial_risk_ccy            gross, before costs
    c_R   = round_trip_cost_ccy / initial_risk_ccy         every cost counted once: spread and slippage
                                                           only when NOT already inside the bid/ask prices
                                                           RR was priced from; commission, fees, swap always
    P_BE  = (1 + c_R) / (1 + RR)
    EV_R  = p*RR - (1 - p) - c_R                           EV_R > 0  <=>  p > P_BE

Swap modes follow MT5 ENUM_SYMBOL_SWAP_MODE: 0 = DISABLED (no swap, whatever swap_long/short say).
"""
from __future__ import annotations

import math
from typing import Hashable, Optional, Sequence, Tuple

BUY, SELL = 0, 1  # mt5.ORDER_TYPE_BUY / ORDER_TYPE_SELL


def swap_frac(ref_price: float, swap: float, mode: int, point: float, contract: float) -> float:
    """One night's swap as a signed fraction of notional (+ = credit). Mode 0 is DISABLED -> 0.

    Modes 1-6 keep the conversion the harnesses always used (1 points; 2-4 currency per lot; 5/6 annual %);
    the old copies charged mode 0 as points, which the audited account's deal history contradicts ($0 swap).
    """
    if ref_price <= 0 or contract <= 0 or mode == 0:
        return 0.0
    if mode == 1:
        return swap * point / ref_price
    if mode in (2, 3, 4):
        return swap / (ref_price * contract)
    if mode in (5, 6):
        return swap / 100.0 / 360.0
    raise ValueError(f"unsupported swap mode {mode}")


def break_even_p(rr: float, c_r: float) -> float:
    """Win probability at which EV_R = 0, for a gross RR and costs c_R (both in R)."""
    if not (rr > 0):
        raise ValueError(f"RR must be > 0, got {rr}")
    if c_r < 0:
        raise ValueError(f"c_R must be >= 0, got {c_r}")
    return (1.0 + c_r) / (1.0 + rr)


def ev_r(p: float, rr: float, c_r: float) -> float:
    """Expected value in R of a bracket that wins RR or loses 1, minus costs c_R."""
    return p * rr - (1.0 - p) - c_r


def order_profit_ccy(mt5, side: int, symbol: str, lots: float, open_px: float, close_px: float) -> float:
    """Signed account-currency P&L of opening at open_px and closing at close_px (MT5 does the conversion)."""
    from jarvis.execution.broker_lock import locked
    v = locked(mt5.order_calc_profit, side, symbol, float(lots), float(open_px), float(close_px))
    if v is None:
        raise RuntimeError(f"order_calc_profit failed for {symbol}: {getattr(mt5, 'last_error', lambda: '')()}")
    return float(v)


def bracket_ccy(mt5, side: int, symbol: str, lots: float, entry: float, sl: float, tp: float) -> Tuple[float, float]:
    """(initial_risk_ccy, gross_reward_ccy) of a bracket at the ORIGINAL stop; refuses a wrong-sided bracket."""
    loss = order_profit_ccy(mt5, side, symbol, lots, entry, sl)
    gain = order_profit_ccy(mt5, side, symbol, lots, entry, tp)
    if not (loss < 0 < gain):
        raise ValueError(f"{symbol} side={side}: stop must lose and target must win (loss={loss}, gain={gain})")
    return -loss, gain


def spread_cost_ccy(mt5, symbol: str, lots: float, bid: float, ask: float) -> float:
    """Account-currency cost of one spread crossing for `lots` (open at ask, close at bid)."""
    return max(0.0, -order_profit_ccy(mt5, BUY, symbol, lots, ask, bid))


def commission_round_trip_ccy(lots: float, per_lot_per_side: float, min_per_side: float = 0.0) -> float:
    """Round-trip commission for the ACTUAL volume, with an optional per-side minimum charge."""
    side = max(float(min_per_side), abs(float(per_lot_per_side)) * float(lots))
    return 2.0 * side if (per_lot_per_side or min_per_side) else 0.0


def cost_r(round_trip_cost_ccy: float, initial_risk_ccy: float) -> float:
    if not (initial_risk_ccy > 0):
        raise ValueError(f"initial risk must be > 0, got {initial_risk_ccy}")
    return max(0.0, float(round_trip_cost_ccy)) / float(initial_risk_ccy)


# ---- cluster-aware win-rate bound (the honest base-rate plausibility cap) ---------------------------------

def cluster_n_eff(outcomes: Sequence[float], clusters: Sequence[Hashable]) -> Tuple[float, float]:
    """(p_hat, n_eff) with a cluster-robust variance: trades in one cluster (same symbol-day / event) are
    correlated, so n_eff = p(1-p) / Var_cluster(p_hat) <= n. Var = sum_c (sum_{i in c}(y_i - p))^2 / n^2."""
    n = len(outcomes)
    if n == 0 or n != len(clusters):
        raise ValueError("outcomes and clusters must be non-empty and the same length")
    p = sum(outcomes) / n
    if p <= 0.0 or p >= 1.0:
        return p, float(n)
    resid = {}
    for y, c in zip(outcomes, clusters):
        resid[c] = resid.get(c, 0.0) + (y - p)
    var = sum(r * r for r in resid.values()) / (n * n)
    if var <= 0:
        return p, float(n)
    return p, min(float(n), p * (1.0 - p) / var)


def wilson_upper(p_hat: float, n_eff: float, z: float = 1.96) -> float:
    """Upper Wilson bound of a proportion at an effective sample size."""
    if n_eff <= 0:
        return 1.0
    z2 = z * z
    centre = p_hat + z2 / (2 * n_eff)
    half = z * math.sqrt(p_hat * (1 - p_hat) / n_eff + z2 / (4 * n_eff * n_eff))
    return min(1.0, (centre + half) / (1 + z2 / n_eff))


def p_used(p_calibrated: float, base_rate_upper: Optional[float]) -> float:
    """The single probability every gate uses: the calibrated estimate, capped by what history supports."""
    return float(p_calibrated) if base_rate_upper is None else min(float(p_calibrated), float(base_rate_upper))


def probability_gate(p: float, rr: float, c_r: float, margin: float) -> Tuple[bool, float, str]:
    """(passes, required_p, reason). Margin is a fixed policy buffer for estimation error, applied once;
    it is not a proof of profitability. A threshold above 1 can never pass."""
    req = break_even_p(rr, c_r) + float(margin)
    if req > 1.0:
        return False, req, f"break-even {req - margin:.3f} + margin exceeds 1 at RR {rr:.2f}"
    return p >= req, req, ("" if p >= req else f"p_used {p:.3f} < P_BE {req - margin:.3f} + margin {margin:.3f}")
