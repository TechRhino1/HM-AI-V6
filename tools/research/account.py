"""Minimum-lot feasibility: can this account trade the rule at the broker's minimum lot within its risk cap?"""
from __future__ import annotations

from typing import Dict


def min_lot_risk(spec: Dict, price: float, stop_frac: float) -> float:
    """Account-currency loss of one minimum lot stopped out `stop_frac` below `price`."""
    return float(spec["volume_min"]) * float(spec["money_per_price_lot"]) * price * stop_frac


def required_equity(spec: Dict, price: float, stop_frac: float, risk_cap_pct: float) -> float:
    """Smallest equity at which a minimum-lot trade risks no more than `risk_cap_pct` % of equity."""
    return min_lot_risk(spec, price, stop_frac) / (risk_cap_pct / 100.0)


def feasible(spec: Dict, price: float, stop_frac: float, equity: float, risk_cap_pct: float) -> bool:
    return min_lot_risk(spec, price, stop_frac) <= equity * risk_cap_pct / 100.0
