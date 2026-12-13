"""
HM Algo 2.0 — Unified Account Tier & Micro Definition System.

Provides a single source of truth for account sizing tiers, micro-mode gating,
lot caps, and economic expected-value (EV) scaling across all HM Algo 2.0 engines.
"""
from enum import Enum

class AccountTier(str, Enum):
    ULTRA_SURVIVAL = "ULTRA_SURVIVAL"  # < $40
    MICRO_GROWTH   = "MICRO_GROWTH"    # $40 - $100
    SMALL_ACCOUNT  = "SMALL_ACCOUNT"   # $100 - $250
    STANDARD       = "STANDARD"        # $250 - $1,000
    INSTITUTIONAL  = "INSTITUTIONAL"   # >= $1,000

def get_account_tier(equity: float) -> AccountTier:
    """Returns canonical AccountTier based on current account equity."""
    eq = float(equity)
    if eq < 40.0:
        return AccountTier.ULTRA_SURVIVAL
    elif eq < 100.0:
        return AccountTier.MICRO_GROWTH
    elif eq < 250.0:
        return AccountTier.SMALL_ACCOUNT
    elif eq < 1000.0:
        return AccountTier.STANDARD
    else:
        return AccountTier.INSTITUTIONAL

def is_micro_account(equity: float) -> bool:
    """True if account is in micro or small capital mode (< $500 equity)."""
    return float(equity) < 500.0

def is_nano_account(equity: float) -> bool:
    """True if account is in nano tier (< $250 equity)."""
    return float(equity) < 250.0

def _risk_policy():
    from jarvis.config.settings import SETTINGS
    return SETTINGS.risk


def get_nano_risk_cap(equity: float, symbol: str = "") -> tuple[float, float]:
    """(max_risk_usd, max_risk_pct) a broker-minimum-lot trade may risk.

    One rule for every account size and symbol (risk policy 2026-11-16):
    ``min_lot_max_risk_pct`` of equity. A setup whose minimum lot would risk
    more is skipped, so wide-stop symbols (gold, BTC) wait until the account
    can afford them instead of taking an outsized loss. ``symbol`` is kept for
    call-site compatibility; the cap no longer varies by symbol.
    """
    pct = float(_risk_policy().min_lot_max_risk_pct)
    return float(equity) * pct / 100.0, pct


# Gold's 100 oz contract: on $250+ accounts its minimum lot may risk up to this much (c3ac298).
GOLD_MIN_LOT_RISK_PCT = 3.5


# Below $250, gold may still trade, but only SCALP setups, whose stops are tight enough (median 12
# points = $12 at 0.01 lot) to fit; a minimum lot may then risk up to this much (user decision
# 2026-11-24). Wider gold styles keep the policy cap, so they wait until the account can afford them.
GOLD_MICRO_SCALP_RISK_PCT = 5.0


def min_lot_risk_cap(equity: float, symbol: str = "", trade_style: str = "") -> tuple[float, float]:
    """(max_risk_usd, max_risk_pct) for a broker-minimum lot as the executor enforces it:
    the policy cap, with gold's headroom (3.5% on $250+ accounts; scalp-only 5% below $250).
    One place for both sizer and executor."""
    usd, pct = get_nano_risk_cap(equity, symbol)
    sym = (symbol or "").upper()
    if "XAU" in sym or "GOLD" in sym:
        if float(equity) >= 250.0:
            gold_pct = GOLD_MIN_LOT_RISK_PCT
        elif "SCALP" in str(trade_style or "").upper():
            gold_pct = GOLD_MICRO_SCALP_RISK_PCT
        else:
            gold_pct = pct
        if pct < gold_pct:
            pct = gold_pct
            usd = float(equity) * pct / 100.0
    ov_pct = min_lot_override_pct(symbol)
    if ov_pct > pct:
        pct, usd = ov_pct, float(equity) * ov_pct / 100.0
    return usd, pct


def min_lot_fit(equity: float, symbol: str, trade_style: str, stop_distance: float, min_lot: float,
                usd_per_price: float) -> dict:
    """What one broker-minimum lot risks at this stop, whether it fits the executor's ceiling, and the
    smallest balance (to $5) that would fit it. The ceiling's % can step with the balance, so it is searched."""
    risk = float(min_lot) * abs(float(stop_distance)) * float(usd_per_price)
    fits = risk <= min_lot_risk_cap(equity, symbol, trade_style)[0] + 1e-9
    needs = next((float(b) for b in range(10, 100000, 5) if min_lot_risk_cap(b, symbol, trade_style)[0] >= risk), None)
    return {"risk_usd": round(risk, 2), "fits": fits, "needs_usd": needs}


def min_lot_override_pct(symbol: str) -> float:
    """The operator's wider min-lot ceiling for `symbol` (risk.min_lot_override_symbols), else 0.
    Default ceiling: half the drawdown limit, so two stop-outs fit before the drawdown halt."""
    risk = _risk_policy()
    names = [str(s).upper() for s in (getattr(risk, "min_lot_override_symbols", None) or [])]
    if not names or not symbol:
        return 0.0
    from jarvis.data.symbol_registry import resolve
    if str(resolve(symbol).canonical).upper() not in names and str(symbol).upper() not in names:
        return 0.0
    return float(getattr(risk, "min_lot_override_max_risk_pct", 0.0) or 0.0) or float(risk.max_drawdown_pct) / 2.0


def get_milestone_risk_budget(equity: float, symbol: str = "") -> tuple[float, float]:
    """(target_risk_usd, target_risk_pct) for a normally sized trade: ``max_risk_per_trade_pct``."""
    pct = float(_risk_policy().max_risk_per_trade_pct)
    return float(equity) * pct / 100.0, pct

def get_max_lot_cap(equity: float, symbol: str = "") -> float:
    """
    Returns hard lot cap for risk protection on smaller accounts.
    Allows 0.02 lots on tight Forex stops on $100 accounts while keeping
    Gold strictly capped at 0.01 lots until $150+ to protect against liquidation spikes.
    """
    eq = float(equity)
    sym = (symbol or "").upper()
    is_gold = "XAU" in sym or "GOLD" in sym

    if eq < 100.0:
        return 0.01
    elif eq <= 150.0:
        # Gold and unspecified symbol default to 0.01 floor; explicit Forex allowed 0.02 lots
        return 0.01 if (is_gold or not sym) else 0.02
    elif eq < 250.0:
        # Gold unlocked for 0.02 lot multi-target split; Forex allowed up to 0.03 lots
        return 0.02 if (is_gold or not sym) else 0.03
    elif eq <= 500.0:
        return 0.05  # Enforce max 0.05 lots on $250-$500 micro accounts
    elif eq < 1000.0:
        return 0.10
    elif eq < 2500.0:
        return 0.15
    else:
        return 2.0  # Safe upper ceiling for standard retail accounts

def get_effective_min_ev(equity: float, planned_risk_dollars: float) -> float:
    """
    Returns mathematically sound expected-value hurdle (in dollars)
    scaled smoothly to account equity and 0.01 lot-floor constraints (§3).
    """
    eq = float(equity)
    prd = float(planned_risk_dollars)
    
    if eq < 100.0:
        return max(0.01, prd * 0.05)
    elif eq < 500.0:
        return max(0.05, prd * 0.10)
    elif eq < 1000.0:
        return max(0.10, prd * 0.20)
    else:
        return max(0.25, prd * 0.25)
