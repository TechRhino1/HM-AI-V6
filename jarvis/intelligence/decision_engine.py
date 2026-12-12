"""
HM Algo 2.0 — Autonomous Decision Engine & Trade Quality Gate.
Synthesizes multi-agent confluences, applies Devil's Advocate risk penalties, calculates expected value, and gates execution.
"""
from typing import Callable, Dict, List, Any, Optional, Tuple
from datetime import datetime, timezone
import logging
import math
import time

logger = logging.getLogger("JARVIS_DecisionEngine")

from jarvis.intelligence.order_flow import InstitutionalVolumeOrderFlowEngine
from jarvis.intelligence.self_learning import SelfLearningEngine
from jarvis.data.schemas import (
    MarketContext,
    RegimeOutput,
    AnalystReport,
    DevilAdvocateReport,
    DecisionObject,
    TradeQualityGateResult,
    MarketRegime,
    is_observed_price,
    answered_reports,
)
from jarvis.intelligence.strategy_selector import StrategySelector
from jarvis.intelligence.hypothesis_engine import HypothesisEngine
from jarvis.intelligence.confidence import ConfidenceCalibrationEngine
from jarvis.intelligence.honest_base_rates import (
    get_base_rate as get_honest_base_rate,
    describe_gap as describe_honest_gap,
    HonestBaseRate,
)
from jarvis.learning.online_ml_predictor import OnlineMLPredictor
from jarvis.market.news import GLOBAL_NEWS_ENGINE
from jarvis.data.symbol_registry import resolve as resolve_symbol, is_crypto as check_is_crypto
from jarvis.risk.account_tier import is_micro_account, get_effective_min_ev
from jarvis.intelligence.symbol_profile_config import get_symbol_profile_config
from jarvis.analysts.devil_calibration import gate_passes as devil_gate_passes

from jarvis.intelligence.meta_labeler import MetaLabeler
from jarvis.intelligence.gate_policy import AdaptiveGatePolicy, HARD_GATES
from jarvis.intelligence.gate_registry import canonical_gate
from jarvis.intelligence.ai_dissector import AIDissector
from jarvis.intelligence.realtime_optimizer import RealtimeOptimizer
from jarvis.intelligence.master_confluence import MasterConfluenceEngine
from jarvis.market.fair_value_gap import FairValueGapEngine
from jarvis.intelligence.dynamic_levels import DynamicRiskAndLevelsEngine
from jarvis.intelligence.regime_engine import validate_strategy_for_regime


def _is_forex(symbol: str) -> bool:
    try:
        spec = resolve_symbol(symbol)
        return getattr(spec, "asset_class", "").upper() == "FOREX"
    except Exception:
        return False



def _live_rr_for_ev(symbol: str, levels_rr: float) -> float:
    """The R:R a trade on `symbol` will carry after dispatch: the live fixed/calibrated target
    when one rewrites the TP, else the levels' geometric R:R."""
    try:
        from jarvis.backtesting.exit_geometry import live_target_r
        fixed = live_target_r(symbol)
        if fixed:
            return float(fixed)
    except Exception:  # noqa: BLE001 - fall back to the geometry
        pass
    return float(levels_rr or 0.0)

# Base-rate target widths measured by tools/audit_trade_quality.py (honest_base_rates); a setup whose RR is
# further than this from every measured width has no base rate with the same outcome definition.
_BASE_RATE_WIDTHS = (1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0)
_WIDTH_TOL = 0.25


def consistent_gate(symbol: str, style: str, side: str, price: float, risk_dist: float, rr: float,
                    spread_px: float, slip_px: float, lots: float, margin: float,
                    base_rate_fn=None, mt5=None) -> Dict[str, Any]:
    """Cost audit 2026-12-03: ONE probability, ONE RR and ONE cost for the win-prob, EV and honest gates.

    p_calibrated: the gate score is hand-authored and measured skill-less (honest_base_rates docstring), so
    no fitted calibration exists; the pooled fallback is the measured base rate at this target width.
    p_used = min(p_calibrated, cluster-aware upper 95% bound); n_eff = trading days in the window (one
    cluster per symbol-day: outcomes on one day are treated as fully correlated - conservative).
    Money comes from MT5 order_calc_profit when a terminal is attached, else the registry; both cost and
    risk use the same lot and the same conversion. Spread is a cost here because the levels are quoted off
    the bid, not the executable ask. XM charges no commission (7,041 deals). Swap is not in c_R: the gate
    does not know the hold, and the audited account was charged none on FX/metals.
    """
    from jarvis.analytics import trade_math as tm
    out: Dict[str, Any] = {"rr": round(float(rr), 4), "margin": float(margin)}
    try:
        if side not in ("BUY", "SELL") or not (price > 0 and risk_dist > 0 and rr > 0 and lots > 0):
            return dict(out, passes=False, reason="no priced bracket")
        width = min(_BASE_RATE_WIDTHS, key=lambda w: abs(w - rr))
        if abs(width - rr) > _WIDTH_TOL:
            return dict(out, passes=False, reason=f"no base rate measured near RR {rr:.2f} (widths {_BASE_RATE_WIDTHS})")
        if base_rate_fn is None:
            from jarvis.intelligence.honest_base_rates import get_base_rate as base_rate_fn
        hbr = base_rate_fn(symbol, style, tp=width)
        if hbr is None or not hbr.n:
            return dict(out, passes=False, reason=f"no measured base rate at {width}R")
        if hbr.proxy:  # the universe median is another market's history, not this one's
            return dict(out, passes=False, reason=f"no measured base rate for {symbol} {style} (proxy only)")
        n_eff = float(min(hbr.n, max(1.0, (hbr.bars or 0) / 24.0) if hbr.bars else hbr.n))
        upper = tm.wilson_upper(hbr.win_rate, n_eff)
        p_cal = float(hbr.win_rate)
        p = tm.p_used(p_cal, upper)
        sgn = 1.0 if side == "BUY" else -1.0
        sl, tp = price - sgn * risk_dist, price + sgn * rr * risk_dist
        money = "registry"
        if mt5 is not None:
            try:
                o = tm.BUY if side == "BUY" else tm.SELL
                risk_ccy, reward_ccy = tm.bracket_ccy(mt5, o, symbol, lots, price, sl, tp)
                cost_ccy = tm.spread_cost_ccy(mt5, symbol, lots, price, price + spread_px) \
                    + tm.spread_cost_ccy(mt5, symbol, lots, price, price + slip_px)
                money = "mt5"
            except Exception:  # noqa: BLE001 - fall back to the registry below
                money = "registry"
        if money == "registry":
            from jarvis.data.symbol_registry import get_dollar_risk_per_price_unit
            k = float(get_dollar_risk_per_price_unit(symbol, None) or 0.0) * lots
            risk_ccy, reward_ccy, cost_ccy = risk_dist * k, rr * risk_dist * k, (spread_px + slip_px) * k
        rr_money = reward_ccy / risk_ccy
        c_r = tm.cost_r(cost_ccy, risk_ccy)
        ok, req, why = tm.probability_gate(p, rr_money, c_r, margin)
        ev = tm.ev_r(p, rr_money, c_r)
        out.update(p_calibrated=round(p_cal, 4), p_upper=round(upper, 4), p_used=round(p, 4),
                   n=int(hbr.n), n_eff=round(n_eff, 1), width=width, proxy=bool(hbr.proxy),
                   rr=round(rr_money, 4), c_r=round(c_r, 4), p_be=round(tm.break_even_p(rr_money, c_r), 4),
                   required=round(req, 4), ev_r=round(ev, 4), money=money,
                   risk_ccy=round(risk_ccy, 4), cost_ccy=round(cost_ccy, 4))
        if ok and ev <= 0:
            logger.error(f"[{symbol}] consistent gate INCONSISTENT: p_used {p:.4f} >= {req:.4f} but EV_R {ev:.4f} <= 0")
            return dict(out, passes=False, reason="calculation inconsistency: probability passed, EV_R <= 0")
        if not ok and upper < req:
            why = "history does not support break-even at this RR"
        return dict(out, passes=bool(ok), reason=why)
    except Exception as exc:  # noqa: BLE001 - never take the decision loop down; record why
        return dict(out, passes=False, reason=f"error: {exc}")


class LevelsResult(tuple):
    """An 8-tuple result containing (bias, entry, sl, tp, risk_dist, rr, first_target, volume_pct)
    preserving 100% backward compatibility with tuple unpacking, while exposing 3-tier milestone
    attributes tp1_price, tp2_price, tp3_price, and as_limit_price."""
    def __new__(cls, tentative_bias, entry_price, sl_price, tp_price, risk_dist, rr_ratio, first_target_price, first_target_volume_pct, tp1_price=None, tp2_price=None, tp3_price=None, as_limit_price=None):
        return super().__new__(cls, (tentative_bias, entry_price, sl_price, tp_price, risk_dist, rr_ratio, first_target_price, first_target_volume_pct))

    def __init__(self, tentative_bias, entry_price, sl_price, tp_price, risk_dist, rr_ratio, first_target_price, first_target_volume_pct, tp1_price=None, tp2_price=None, tp3_price=None, as_limit_price=None):
        self.tentative_bias = tentative_bias
        self.entry_price = entry_price
        self.sl_price = sl_price
        self.tp_price = tp_price
        self.risk_dist = risk_dist
        self.rr_ratio = rr_ratio
        self.first_target_price = first_target_price
        self.first_target_volume_pct = first_target_volume_pct
        self.tp1_price = tp1_price if tp1_price is not None else first_target_price
        self.tp2_price = tp2_price if tp2_price is not None else tp_price
        self.tp3_price = tp3_price
        self.as_limit_price = as_limit_price


def _rescale_scalp_targets(scalp_res, entry_price: float, risk_dist: float, bias: str):
    """Keep the scalp's TP R-multiples when the stop is widened to the dynamic-levels floor.
    TPs used to stay at the scalp's tighter-risk prices (from its own entry), so a doubled
    stop halved the real reward:risk while the decision still reported 1.8."""
    s_entry = float(getattr(scalp_res, "entry_price", 0.0) or entry_price)
    s_risk = abs(s_entry - float(scalp_res.stop_loss))
    if s_risk <= 0 or risk_dist <= 0:
        return scalp_res.tp1, scalp_res.tp2, scalp_res.tp3
    sign = 1.0 if str(bias).upper() == "BUY" else -1.0
    return tuple(entry_price + sign * (abs(float(tp) - s_entry) / s_risk) * risk_dist
                 for tp in (scalp_res.tp1, scalp_res.tp2, scalp_res.tp3))


def _sweep_age_minutes(context, style) -> Optional[float]:
    """Minutes since the detected sweep bar, on the style's primary timeframe (None if unknown)."""
    try:
        bars = int(getattr(context.liquidity, "bars_since_sweep", -1))
        if bars < 0:
            return None
        from jarvis.market.data_feed import style_timeframes
        tf = style_timeframes(style)["primary"]
        mins = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}[tf]
        return float(bars * mins)
    except Exception:
        return None


def _boosts_enabled() -> bool:
    try:
        from jarvis.config.settings import SETTINGS
        return bool(getattr(SETTINGS.gates, "probability_boosts", False))
    except Exception:
        return False  # unknown: reduce-only


def _filter_candidates(candidates: List[str], regime_range: bool, regime_trend: bool,
                       disabled: List[str], stand_down: bool) -> List[str]:
    """Regime filter on the candidate strategies. Pure.

    Blocks TREND_FOLLOWING/BREAKOUT in RANGE/COMPRESSION, RANGE_MEAN_REVERSION in trends, and every
    strategy in trading.disabled_strategies (the code stays; the operator switched it off). When
    everything is filtered, the legacy path forces TREND_PULLBACK; trading.stand_down_when_no_candidate
    returns the empty list instead, which evaluate() reports as NO_STRATEGY (item 18).
    """
    off = {str(s).upper() for s in disabled}
    out = [s for s in candidates
           if s not in off
           and not (regime_range and s in ("TREND_FOLLOWING", "BREAKOUT_EXPANSION"))
           and not (regime_trend and s == "RANGE_MEAN_REVERSION")]
    if not out and not stand_down and "TREND_PULLBACK" not in off:
        out = ["TREND_PULLBACK"]
    return out


def spread_to_stop(spread_pips: float, pip_size: float, risk_dist: float) -> float:
    """Round-trip spread as a fraction of the stop distance (both in price). Pure."""
    return float(spread_pips) * float(pip_size) / risk_dist if risk_dist > 0 else float("inf")


def _scalp_cost_cap(trade_style: str) -> float:
    """trading.scalp_max_spread_to_stop for a SCALP decision, else 0 (gate off)."""
    if "SCALP" not in str(trade_style or "").upper():
        return 0.0
    from jarvis.config.settings import SETTINGS
    return float(getattr(SETTINGS.trading, "scalp_max_spread_to_stop", 0.0) or 0.0)


def _trade_cost_r(context, spec, risk_dist: float) -> float:
    """Spread + expected slippage of one trade, in R: (spread + 2% of ATR, both in price) / stop distance.

    Lot-free on purpose. The dollar form priced the cost at max(0.01, lots) from the registry contract
    size and divided by the planned risk, so it used a different lot for cost and risk (index minimum
    is 0.1), assumed a USD quote, and grew as the account shrank."""
    spread_price = float(context.volatility.current_spread_pips) * float(spec.pip_size)
    return (spread_price + float(context.volatility.atr) * 0.02) / max(float(risk_dist), 1e-9)


def _probability_layer(calibrated_win_p: float, ml_win_p: float, honest_wr: Optional[float],
                       honest_n: int, ml_steps: int, method: str = "bayes"):
    """Base win probability -> (calibrated_win_p, final_win_p, loss_p). Pure; both methods journalled.

    "bayes" (the behaviour before 2026-11-30): Bayes with the calibrated curve as the likelihood,
    then a fixed 45/55 blend with the online model. "logodds" (item 16): a probability is not a
    likelihood, so shrink toward the honest base rate in log-odds space, the curve's weight falling
    as the base-rate sample grows; blend the online model 50/50 only after 100 trained trades.
    loss_p is 1 - the capped win probability (it was taken before the cap, so the two did not sum to 1
    and EV was overstated whenever the cap bound).
    """
    if method == "logodds":
        if honest_wr is not None and 0 < honest_wr < 1:
            eps = 1e-6
            p = min(1 - eps, max(eps, float(calibrated_win_p)))
            b = min(1 - eps, max(eps, float(honest_wr)))
            lo_b, lo_p = math.log(b / (1 - b)), math.log(p / (1 - p))
            w = max(0.25, min(0.75, 50.0 / (float(honest_n or 0) + 50.0)))
            calibrated_win_p = round(1.0 / (1.0 + math.exp(-(lo_b + w * (lo_p - lo_b)))), 4)
        # training_steps starts at 10 (OnlineMLPredictor.__init__), so 110 = 100 trained trades.
        final = round(0.5 * calibrated_win_p + 0.5 * ml_win_p, 4) if ml_steps >= 110 else round(calibrated_win_p, 4)
    else:
        if honest_wr is not None and 0 < honest_wr < 1:
            prior, likelihood = honest_wr, calibrated_win_p
            posterior = (prior * likelihood) / (prior * likelihood + (1 - prior) * (1 - likelihood))
            calibrated_win_p = round(max(0.01, min(0.99, posterior)), 2)
        final = round((0.45 * calibrated_win_p) + (0.55 * ml_win_p), 2)
    final = max(0.01, min(0.99, final))
    if honest_wr is not None and honest_n >= 20:
        final = min(final, honest_wr + 0.05)  # cap at the honest base rate + 5%
    return calibrated_win_p, final, round(1.0 - final, 2)


def _bounded_bayesian_probability_update(
    current_p: float,
    boost: float,
    trade_style: str = "SWING",
    is_micro: bool = False
) -> float:
    """
    Applies evidence boosts in bounded logit space to prevent unrealistic probability inflation.
    Ceilings based on empirical base rates:
      - Scalp / Day / Micro: strictly <= 0.65 (empirical sustainable max ~58-62%)
      - Swing: strictly <= 0.72 (empirical sustainable max ~65%)
      - Floor: 0.35
    Preserves exact relative confluence ranking while maintaining honest expected values.
    """
    if boost <= 0.0 or not _boosts_enabled():
        return current_p
    style_u = str(trade_style or "SWING").upper()
    if "SCALP" in style_u or is_micro:
        p_max = 0.65
        p_min = 0.35
    elif any(x in style_u for x in ("DAY", "INTRADAY")):
        p_max = 0.68
        p_min = 0.35
    else:
        p_max = 0.72
        p_min = 0.35

    clamped_base = max(p_min + 0.001, min(p_max - 0.001, current_p))
    u0 = (clamped_base - p_min) / (p_max - p_min)
    u0_clamped = max(1e-6, min(1.0 - 1e-6, u0))
    l0 = math.log(u0_clamped / (1.0 - u0_clamped))

    b_clamped = max(-0.40, min(0.40, boost))
    delta_l = math.log((0.50 + b_clamped) / (0.50 - b_clamped))

    l_post = l0 + delta_l
    u_post = 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, l_post))))
    return round(p_min + u_post * (p_max - p_min), 4)


class DecisionEngine:
    def __init__(
        self,
        strategy_selector: Optional[StrategySelector] = None,
        hypothesis_engine: Optional[HypothesisEngine] = None,
        calibrator: Optional[ConfidenceCalibrationEngine] = None,
        ml_predictor: Optional[OnlineMLPredictor] = None,
        self_learning: Optional[SelfLearningEngine] = None,
        meta_labeler: Optional[MetaLabeler] = None,
        ai_dissector: Optional[AIDissector] = None,
        realtime_optimizer: Optional[RealtimeOptimizer] = None,
        master_confluence: Optional[MasterConfluenceEngine] = None,
        dynamic_levels_engine: Optional[DynamicRiskAndLevelsEngine] = None,
        min_ev_hurdle: float = 0.50,
        max_devil_penalty: float = 50.0,
        strategy_bandit: Optional[Any] = None,
        recent_win_rate_fn: Optional[Callable[[], Optional[float]]] = None,
    ):
        self.strategy_selector = strategy_selector or StrategySelector(bandit=strategy_bandit)
        self.hypothesis_engine = hypothesis_engine or HypothesisEngine()
        self.calibrator = calibrator or ConfidenceCalibrationEngine()
        self.ml_predictor = ml_predictor or OnlineMLPredictor()
        self.min_ev_hurdle = min_ev_hurdle
        self.max_devil_penalty = max_devil_penalty

        # Live-expectancy quarantine (2026-10-20 ledger audit). The
        # snapshot is taken ONCE here and refreshed on a TTL thereafter,
        # never per decision: the dividend-rate of the demo ledger is
        # minutes, not milliseconds, and a per-decision read of live disk
        # state makes two back-to-back identical simulations diverge the
        # moment the live engine writes a trade between them (the exact
        # flake tests/test_backtest_is_hermetic.py guards). A simulation
        # constructs its engine inside offline_mode(), so its snapshot is
        # frozen empty forever - the guard takes itself out of the sim.
        try:
            from jarvis.config.runtime import is_offline as _is_offline

            self._quarantine_offline = bool(_is_offline())
        except Exception:
            self._quarantine_offline = False
        # Set by the orchestrator to its mode; quarantine reads that ledger (plus demo).
        self.execution_mode = "demo"
        self._quarantine_stats: dict = {}
        self._quarantine_loaded_at: float = 0.0
        if not self._quarantine_offline:
            try:
                from jarvis.execution.strategy_quarantine import (
                    load_live_expectancy as _load_expectancy,
                )

                self._quarantine_stats = dict(_load_expectancy())
                self._quarantine_loaded_at = time.monotonic()
            except Exception:
                self._quarantine_stats = {}
        self.order_flow = InstitutionalVolumeOrderFlowEngine()
        self.self_learning = self_learning or SelfLearningEngine()
        self.meta_labeler = meta_labeler or MetaLabeler()
        self.gate_policy = AdaptiveGatePolicy()
        self.ai_dissector = ai_dissector or AIDissector()
        self.realtime_optimizer = realtime_optimizer or RealtimeOptimizer()
        # SOFTEN evidence supplier. Defaults to the realtime optimizer's live
        # query, which is inert (returns None) in offline/backtest mode — a
        # simulation must rebind this to its own running window instead.
        self.recent_win_rate_fn = recent_win_rate_fn or self.realtime_optimizer.get_recent_win_rate
        self.master_confluence = master_confluence or MasterConfluenceEngine()
        self.fvg_engine = FairValueGapEngine()
        self.dynamic_levels_engine = dynamic_levels_engine or DynamicRiskAndLevelsEngine()
        from jarvis.scalping.scalp_execution_engine import ScalpExecutionEngine
        self.scalp_engine = ScalpExecutionEngine()
        # Symbols already warned about an unobserved price — this runs per symbol per
        # cycle, so an undeduplicated warning would flood the log during an outage.
        self._no_price_warned: set = set()

    _QUARANTINE_REFRESH_SEC: float = 300.0
    _QUARANTINE_MIN_TRADES: int = 20
    _QUARANTINE_MIN_EXPECTANCY_R = None  # None -> trading.quarantine_expectancy_r

    def _strategy_quarantined(self, symbol: str, strategy: str) -> bool:
        """Consult the strategy quarantine governor with graduation support.

        Offline/backtest: never reads live disk at all.
        Live: evaluates whether this (symbol, strategy) pair has demonstrated
        a persistently negative expectancy on recent closed trades without graduation.
        """
        if not strategy or strategy == "?":
            return False
        if self._quarantine_offline:
            return False
        try:
            from jarvis.execution.strategy_quarantine import is_quarantined, ledger_modes
            return any(
                is_quarantined(
                    str(symbol or "").upper().strip(),
                    str(strategy).upper().strip(),
                    min_trades=self._QUARANTINE_MIN_TRADES,
                    min_expectancy_r=self._QUARANTINE_MIN_EXPECTANCY_R,
                    execution_mode=m,
                )
                for m in ledger_modes(getattr(self, "execution_mode", "demo"))
            )
        except Exception:
            return False

    def resolve_direction(
        self,
        context: MarketContext,
        regime: RegimeOutput,
        analyst_reports: Optional[Dict[str, AnalystReport]] = None,
        trade_style: str = "SWING"
    ) -> str:
        """
        Public canonical direction resolver.
        Synthesizes Macro MTF, Market Regime, Momentum Dynamics, and Micro Structure
        into a definitive directional consensus (BUY, SELL, or HOLD).
        """
        return self._resolve_market_trend_and_bias(
            context=context,
            regime=regime,
            analyst_reports=analyst_reports or {},
            trade_style=trade_style
        )

    def _resolve_market_trend_and_bias(
        self,
        context: MarketContext,
        regime: RegimeOutput,
        analyst_reports: Optional[Dict[str, AnalystReport]] = None,
        trade_style: str = "SWING"
    ) -> str:
        """
        Hierarchical Market Direction Engine.
        Synthesizes Macro MTF, Market Regime, Momentum Dynamics, and Micro Structure
        into a definitive directional consensus (BUY, SELL, or HOLD).
        Guarantees that minor intraday pullbacks in a bull trend are NOT mistaken for SELL signals,
        and minor bounces in a bear trend are NOT mistaken for BUY signals.
        """
        reports = analyst_reports or {}
        st = context.structure
        mom = getattr(context, "momentum", None)
        trend_score = float(getattr(mom, "trend_score", 0.0) or 0.0) if mom else 0.0
        adx_val = float(getattr(mom, "adx", 20.0) or 20.0) if mom else 20.0
        
        # 1. Resolve Higher-Timeframe (HTF) Direction based on trade style
        mtf_align = getattr(context, "mtf_alignment", {}) or {}
        style_upper = (trade_style or getattr(context, "trade_style", "SWING") or "SWING").upper()
        d1_anchor_bias = mtf_align.get("D1", "NEUTRAL")
        sym_name = str(getattr(context, "symbol", "")).upper()
        is_gold = ("XAU" in sym_name) or ("GOLD" in sym_name)
        is_index_asset = any(k in sym_name for k in ["US500", "NAS100", "US30", "SPX", "NDX", "DJ30", "DJI", "DOW", "GER40", "UK100"])
        is_crypto = any(c in sym_name for c in ("BTC", "ETH", "SOL")) or (check_is_crypto(sym_name) if sym_name else False)

        if "SCALP" in style_upper:
            htf_bias = mtf_align.get("H1", mtf_align.get("M15", "NEUTRAL"))
            context_bias = mtf_align.get("M15", mtf_align.get("M5", "NEUTRAL"))
            primary_tf_bias = mtf_align.get("M5", getattr(st, "bias", "NEUTRAL"))
        elif any(x in style_upper for x in ("DAY", "INTRADAY")):
            htf_bias = mtf_align.get("H4", mtf_align.get("H1", "NEUTRAL"))
            context_bias = mtf_align.get("H1", mtf_align.get("M15", "NEUTRAL"))
            primary_tf_bias = mtf_align.get("M15", getattr(st, "bias", "NEUTRAL"))
        elif "D1_SWING" in style_upper:  # macro W1, context D1 (data_feed.STYLE_TIMEFRAMES)
            htf_bias = mtf_align.get("W1", mtf_align.get("D1", "NEUTRAL"))
            context_bias = mtf_align.get("D1", mtf_align.get("H4", "NEUTRAL"))
            primary_tf_bias = mtf_align.get("D1", getattr(st, "bias", "NEUTRAL"))
        else:  # SWING / H4_SWING: macro D1, context H4
            htf_bias = mtf_align.get("D1", mtf_align.get("H4", "NEUTRAL"))
            context_bias = mtf_align.get("H4", mtf_align.get("H1", "NEUTRAL"))
            primary_tf_bias = mtf_align.get("H1", getattr(st, "bias", "NEUTRAL"))

        mtf_score = float(getattr(context, "mtf_confluence_score", 0.0) or 0.0)

        # 2. Market Regime Direction
        reg_obj = regime.primary_regime if hasattr(regime, "primary_regime") else None
        is_bull_regime = reg_obj in (MarketRegime.TREND_BULL, MarketRegime.STRONG_TREND_BULL)
        is_bear_regime = reg_obj in (MarketRegime.TREND_BEAR, MarketRegime.STRONG_TREND_BEAR)
        is_breakout_regime = reg_obj in (MarketRegime.BREAKOUT, MarketRegime.POST_BREAKOUT, MarketRegime.HIGH_VOLATILITY)
        is_range_regime = reg_obj in (MarketRegime.RANGE, MarketRegime.CONSOLIDATION, MarketRegime.COMPRESSION)

        # 3. Decoupled Analyst Votes (excluding NEUTRAL)
        bull_votes = sum(1 for r in reports.values() if getattr(r, "bias", "") == "BULLISH")
        bear_votes = sum(1 for r in reports.values() if getattr(r, "bias", "") == "BEARISH")

        # 4. Authenticated Reversal & Order Flow Conditions
        has_bull_sweep = bool(getattr(context.liquidity, "sweep_detected", False) and "BULLISH" in getattr(context.liquidity, "sweep_type", ""))
        has_bear_sweep = bool(getattr(context.liquidity, "sweep_detected", False) and "BEARISH" in getattr(context.liquidity, "sweep_type", ""))

        # Check ICT Sweep & Order-Flow Absorption Reversal via InstitutionalEntryEngine
        sweep_rev_buy = False
        sweep_rev_sell = False
        try:
            df_m5_sample = getattr(context, "df_m5", None)
            from jarvis.intelligence.institutional_entry_engine import INSTITUTIONAL_ENTRY_ENGINE
            rev_res = INSTITUTIONAL_ENTRY_ENGINE.detect_institutional_sweep_reversal(df_m5_sample, context)
            if rev_res.get("is_valid"):
                if rev_res.get("reversal_direction") == "BUY":
                    sweep_rev_buy = True
                elif rev_res.get("reversal_direction") == "SELL":
                    sweep_rev_sell = True
        except Exception:
            pass

        has_bull_sweep = has_bull_sweep or sweep_rev_buy
        has_bear_sweep = has_bear_sweep or sweep_rev_sell
        has_bull_div = bool(getattr(mom, "bullish_divergence", False)) if mom else False
        has_bear_div = bool(getattr(mom, "bearish_divergence", False)) if mom else False
        dp_zone = getattr(st, "discount_premium_zone", "EQUILIBRIUM")

        of_data = getattr(context, "order_flow", {}) or {}
        delta_score = float(of_data.get("delta_score", 0.0)) if isinstance(of_data, dict) else getattr(of_data, "delta_score", 0.0)

        metals_smt = getattr(context, "cross_market_smt", {}) or getattr(context, "metals_smt", {}) or {}
        has_bull_smt = metals_smt.get("smt_active", False) and metals_smt.get("smt_type") == "BULLISH_SMT"
        has_bear_smt = metals_smt.get("smt_active", False) and metals_smt.get("smt_type") == "BEARISH_SMT"

        bull_structure_confirmed = bool(
            getattr(st, "choch_type", "") == "BULLISH"
            or getattr(st, "bos_type", "") == "BULLISH"
            or has_bull_div
            or has_bull_smt
        )
        bear_structure_confirmed = bool(
            getattr(st, "choch_type", "") == "BEARISH"
            or getattr(st, "bos_type", "") == "BEARISH"
            or has_bear_div
            or has_bear_smt
        )
        bull_reversal_trigger = bool(
            (has_bull_sweep and bull_structure_confirmed)
            or getattr(st, "choch_type", "") == "BULLISH"
            or getattr(st, "bos_type", "") == "BULLISH"
            or has_bull_smt
        )
        bear_reversal_trigger = bool(
            (has_bear_sweep and bear_structure_confirmed)
            or getattr(st, "choch_type", "") == "BEARISH"
            or getattr(st, "bos_type", "") == "BEARISH"
            or has_bear_smt
        )
        authenticated_bull_reversal = (
            bull_reversal_trigger
            and (has_bull_div or has_bull_smt or dp_zone in ("DISCOUNT", "EQUILIBRIUM"))
            and trend_score >= -85.0
        )
        authenticated_bear_reversal = (
            bear_reversal_trigger
            and (has_bear_div or has_bear_smt or dp_zone in ("PREMIUM", "EQUILIBRIUM"))
            and trend_score <= 85.0
        )

        # 5. Hierarchical Resolution
        is_intraday = trade_style in ("SCALP", "DAY_TRADING")

        # CASE 0: Volatility Breakout & Expansion (Momentum takes precedence over HTF lag)
        if is_breakout_regime:
            if ((d1_anchor_bias == "BEARISH" and not is_intraday) or htf_bias == "BEARISH") and trend_score <= 0.0:
                return "SELL"
            if ((d1_anchor_bias == "BULLISH" and not is_intraday) or htf_bias == "BULLISH") and trend_score >= 0.0:
                return "BUY"
            if trend_score >= 20.0 and (st.bias == "BULLISH" or primary_tf_bias == "BULLISH" or bull_votes > bear_votes):
                return "BUY"
            elif trend_score <= -20.0 and (st.bias == "BEARISH" or primary_tf_bias == "BEARISH" or bear_votes > bull_votes):
                return "SELL"
            elif st.bos and abs(trend_score) >= 15.0:
                return "BUY" if trend_score >= 0.0 else "SELL"
            return "HOLD"

        # CASE A: Strong Bullish Macro / Structure / Regime / D1 Anchor
        if (
            (htf_bias == "BULLISH" and (d1_anchor_bias != "BEARISH" or is_intraday))
            # Intraday: the HTF bias outranks the D1 anchor in BOTH directions. The old
            # "or is_intraday" sent every D1-bull/H1-bear conflict into CASE A (BUY), while the
            # mirror conflict also landed in CASE A via the clause above -> a structural long lean.
            or (d1_anchor_bias == "BULLISH" and htf_bias != "BEARISH")
            or (is_bull_regime and not (htf_bias == "BEARISH" and (d1_anchor_bias == "BEARISH" and not is_intraday) and trend_score < 30.0))
            or mtf_score >= 25.0
        ):
            # 0. Intermarket Crypto Lead-Lag Guard: Never buy ETH when ETH/BTC ratio is breaking down
            eth_btc_trend = getattr(context, "crypto_lead_lag", {}).get("eth_btc_trend", "NEUTRAL") if hasattr(context, "crypto_lead_lag") else "NEUTRAL"
            if is_crypto and "ETH" in sym_name and eth_btc_trend == "BEARISH":
                return "HOLD"

            if bear_votes >= 3 and bear_votes > bull_votes and trend_score <= 0.0:
                return "SELL"

            # 1. Authenticated Structural Reversal (ICT MSS / Bearish SMT / Liquidity Sweep at Lower High):
            if authenticated_bear_reversal and (st.bias == "BEARISH" or trend_score <= 0.0):
                return "SELL"

            # 2. Structural / Momentum Guard: If primary timeframe is breaking down without confirmed reversal, do NOT short blindly!
            if is_intraday and (st.bias == "BEARISH" or st.bos_type == "BEARISH" or primary_tf_bias == "BEARISH") and (trend_score <= -10.0 or delta_score <= -20.0):
                return "HOLD"

            # 3. Macro Bull Trend Continuation / Pullback Dip Buying:
            # Look for BUY when price re-aligns with the macro trend
            if st.bos and trend_score >= 5.0:
                return "BUY"
            if st.bias == "BULLISH" or trend_score >= 10.0 or bull_votes > bear_votes:
                return "BUY"
            if dp_zone in ("DISCOUNT", "EQUILIBRIUM") and (has_bull_sweep or bull_votes >= 1 or is_bull_regime):
                return "BUY"
            if ((htf_bias == "BULLISH" or d1_anchor_bias == "BULLISH") and (bull_votes >= 1 or not is_intraday)):
                if is_bear_regime or trend_score <= -20.0:
                    return "HOLD"
                return "BUY"
            return "HOLD"

        # CASE B: Strong Bearish Macro / Structure / Regime
        elif (
            (htf_bias == "BEARISH" and (d1_anchor_bias != "BULLISH" or is_intraday) and not (is_bull_regime and trend_score >= 30.0))
            or (d1_anchor_bias == "BEARISH" and htf_bias != "BULLISH" and not (is_bull_regime and trend_score >= 30.0))
            or (is_bear_regime and not (htf_bias == "BULLISH" and (d1_anchor_bias == "BULLISH" and not is_intraday) and trend_score > -30.0))
            or mtf_score <= -25.0
        ):
            if bull_votes >= 3 and bull_votes > bear_votes and trend_score >= 0.0:
                return "BUY"

            # 1. Authenticated Structural Reversal (ICT MSS / Bullish SMT / Liquidity Sweep at Higher Low):
            # For intraday Scalp / Day Trading, allow reversal BUY when confluence is validated
            if authenticated_bull_reversal and (st.bias == "BULLISH" or trend_score >= 0.0):
                return "BUY"

            # 2. Structural / Momentum Guard:
            # If the primary timeframe has active upward displacement without confirmed reversal, wait for pullback to complete -- DO NOT BUY!
            if is_intraday and (primary_tf_bias == "BULLISH" or trend_score >= 15.0):
                return "HOLD"

            # 3. Macro Bear Trend Continuation / Retracement Selling:
            # Look for SELL when price re-aligns with the macro downtrend
            if st.bos and trend_score <= -5.0:
                return "SELL"
            if st.bias == "BEARISH" or trend_score <= -10.0 or bear_votes > bull_votes:
                return "SELL"
            if dp_zone in ("PREMIUM", "EQUILIBRIUM") and (has_bear_sweep or bear_votes >= 1 or is_bear_regime):
                return "SELL"
            if ((htf_bias == "BEARISH" or d1_anchor_bias == "BEARISH") and (bear_votes >= 1 or not is_intraday)):
                if is_bull_regime or trend_score >= 20.0:
                    return "HOLD"
                return "SELL"
            return "HOLD"

        # CASE C: Ranging / Compression / Consolidation
        elif is_range_regime or abs(trend_score) < 20.0:
            anchor_bear = (d1_anchor_bias == "BEARISH" and not is_intraday) or htf_bias == "BEARISH"
            anchor_bull = (d1_anchor_bias == "BULLISH" and not is_intraday) or htf_bias == "BULLISH"
            # In a range or low momentum, respect macro anchor if one exists
            if anchor_bear and not anchor_bull:
                # Macro trend is down: ONLY SELL at Premium/Equilibrium resistance. Zero BUYs.
                if dp_zone in ("PREMIUM", "EQUILIBRIUM") and (has_bear_sweep or st.bias == "BEARISH" or bear_votes > bull_votes or trend_score <= 0.0):
                    return "SELL"
                return "HOLD"
            if anchor_bull and not anchor_bear:
                # Macro trend is up: ONLY BUY at Discount/Equilibrium support. Zero SELLs.
                if dp_zone in ("DISCOUNT", "EQUILIBRIUM") and (has_bull_sweep or st.bias == "BULLISH" or bull_votes > bear_votes or trend_score >= 0.0):
                    return "BUY"
                return "HOLD"
            # Truly neutral market: trade boundary extremes only
            if dp_zone == "DISCOUNT" and (has_bull_sweep or (st.bias == "BULLISH" and bull_votes > bear_votes)):
                return "BUY"
            elif dp_zone == "PREMIUM" and (has_bear_sweep or (st.bias == "BEARISH" and bear_votes > bull_votes)):
                return "SELL"
            elif st.bos and abs(trend_score) >= 25.0:
                return "BUY" if trend_score > 0 else "SELL"
            return "HOLD"

        # CASE D: Transitional / Neutral Market
        else:
            if d1_anchor_bias == "BEARISH" or htf_bias == "BEARISH":
                if bear_votes >= 2 and trend_score <= 0.0:
                    return "SELL"
                return "HOLD"
            if d1_anchor_bias == "BULLISH" or htf_bias == "BULLISH":
                if bull_votes >= 2 and trend_score >= 0.0:
                    return "BUY"
                return "HOLD"
            if bull_votes >= 2 and bull_votes > bear_votes and trend_score >= 15.0:
                return "BUY"
            elif bear_votes >= 2 and bear_votes > bull_votes and trend_score <= -15.0:
                return "SELL"
            elif st.bos and abs(trend_score) >= 25.0:
                return "BUY" if trend_score > 0 else "SELL"
            return "HOLD"

    def _compute_bias_and_levels(
        self,
        context: MarketContext,
        regime: RegimeOutput,
        analyst_reports: Dict[str, AnalystReport],
        trade_style: str = "SWING",
        account_balance: float = 10000.0,
        risk_per_trade_pct: float = 0.5,
        mtf_data: Optional[Dict[str, Any]] = None,
    ):
        st = context.structure
        c_price = context.current_price

        # ── No observed price ⇒ no direction, no levels ────────────────────────
        if not (
            is_observed_price(c_price)
            and is_observed_price(context.bid)
            and is_observed_price(context.ask)
        ):
            if context.symbol not in self._no_price_warned:
                self._no_price_warned.add(context.symbol)
                logger.warning(
                    "No observed price for %s (current_price=%r, bid=%r, ask=%r); forcing HOLD "
                    "and refusing to emit entry/SL/TP. Logged once per symbol per outage.",
                    context.symbol, c_price, context.bid, context.ask,
                )
            return LevelsResult("HOLD", 0.0, 0.0, 0.0, 0.0, 0.0, None, 0.0, None, 0.0, 0.0)

        if self._no_price_warned:
            self._no_price_warned.clear()

        style = trade_style or getattr(context, "trade_style", "SWING") or "SWING"
        tentative_bias = self._resolve_market_trend_and_bias(
            context=context,
            regime=regime,
            analyst_reports=analyst_reports,
            trade_style=style
        )

        # Log the resolved direction so it's visible in daemon output.
        _reg_label = getattr(regime, "primary_regime", "UNKNOWN")
        _mtf_align = getattr(context, "mtf_alignment", {}) or {}
        _ts = float(getattr(getattr(context, "momentum", None), "trend_score", 0.0) or 0.0) if getattr(context, "momentum", None) else 0.0
        logger.debug(
            "[%s] Direction resolved: %s (%s) | regime=%s | trend_score=%.1f | mtf=%s",
            context.symbol, tentative_bias, style, _reg_label, _ts,
            {k: v for k, v in _mtf_align.items() if k in ("M5", "M15", "H1", "H4", "D1")},
        )

        style = trade_style or getattr(context, "trade_style", "SWING") or "SWING"
        levels = self.dynamic_levels_engine.calculate_levels(
            context=context,
            regime=regime,
            tentative_bias=tentative_bias,
            # The caller's real balance must flow through. Hardcoding 10000.0 here
            # meant a $200 account was sized as if it held $10 000, and the SL
            # distance was computed off the wrong equity — a direct cause of
            # position sizing and risk being wrong on small accounts.
            account_balance=float(account_balance or 10000.0),
            risk_per_trade_pct=float(risk_per_trade_pct or 0.5),
            trade_style=style,
            mtf_data=mtf_data
        )

        return LevelsResult(
            tentative_bias,
            levels["entry_price"],
            levels["sl_price"],
            levels["tp_price"],
            levels["risk_dist"],
            levels["rr_ratio"],
            levels["first_target_price"],
            levels["first_target_volume_pct"],
            tp1_price=levels.get("tp1_price", levels["first_target_price"]),
            tp2_price=levels.get("tp2_price", levels["tp_price"]),
            tp3_price=levels.get("tp3_price"),
            as_limit_price=levels.get("as_limit_price")
        )

    def _compute_blended_probability(
        self,
        context: MarketContext,
        regime: RegimeOutput,
        analyst_reports: Dict[str, AnalystReport],
        devil_report: DevilAdvocateReport,
        tentative_bias: str,
        rr_ratio: float,
        risk_dist: float = 0.0,
        account_balance: float = 10000.0,
        risk_per_trade_pct: float = 0.5
    ):
        hypotheses = self.hypothesis_engine.construct_hypotheses(
            context, regime, analyst_reports, devil_report, tentative_bias
        )
        raw_prob = hypotheses.primary_probability if tentative_bias in ["BUY", "SELL"] else 0.33
        calibrated_win_p = self.calibrator.calibrate_probability(raw_prob)

        # Order flow volume delta continuous calibration (E1)
        of_data = getattr(context, "order_flow", {})
        delta_score = float(of_data.get("delta_score", 0.0)) if isinstance(of_data, dict) else 0.0
        _up = _boosts_enabled()
        if tentative_bias == "BUY":
            if delta_score > 20.0 and _up:
                calibrated_win_p = min(0.95, calibrated_win_p + (delta_score / 100.0) * 0.06)
            elif delta_score < -20.0:
                calibrated_win_p = max(0.05, calibrated_win_p - (abs(delta_score) / 100.0) * 0.08)
        elif tentative_bias == "SELL":
            if delta_score < -20.0 and _up:
                calibrated_win_p = min(0.95, calibrated_win_p + (abs(delta_score) / 100.0) * 0.06)
            elif delta_score > 20.0:
                calibrated_win_p = max(0.05, calibrated_win_p - (delta_score / 100.0) * 0.08)

        ml_features = self.ml_predictor.extract_feature_vector(
            context=context,
            regime=regime,
            tentative_bias=tentative_bias,
            devil_penalty=devil_report.penalty_score,
            target_rr=rr_ratio
        )
        ml_win_p = self.ml_predictor.predict_win_probability(ml_features)

        # --- Honest Base Rate as Prior (Phase 1 Fix) ---
        # Use honest base rate as Bayesian prior instead of capped Bayesian blend
        honest_base_rate = None
        honest_wr = None
        try:
            _honest_style = getattr(context, "trade_style", None) or "SWING"
            hbr = get_honest_base_rate(context.symbol, _honest_style)
            if hbr is not None and hbr.n >= 10:
                honest_wr = hbr.win_rate
                honest_base_rate = hbr
                logger.debug(f"[{context.symbol}] Honest base rate loaded: wr={hbr.win_rate:.1%} n={hbr.n}")
        except Exception as _honest_exc:
            logger.debug(f"[{context.symbol}] honest base rate unavailable: {_honest_exc}")

        # Bayesian update: honest base rate as prior, calibrated_win_p as likelihood
        # Posterior = (prior * likelihood) / (prior * likelihood + (1-prior) * (1-likelihood)),
        # i.e. logit(post) = logit(prior) + logit(cal) - logit(0.5): correct when the curve is
        # neutral at 0.5, which the hand-set curve is (it is not anchored to the live base rate;
        # refitting it from the journal is the fix, not changing this update).
        # Both methods run on every decision; trading.probability_layer picks the one used, and the
        # pair is journalled so tools/probability_layer_brier.py can compare them on closed trades.
        from jarvis.config.settings import SETTINGS
        _n = int(getattr(honest_base_rate, "n", 0) or 0)
        _steps = int(getattr(self.ml_predictor, "training_steps", 0) or 0)
        _layers = {m: _probability_layer(calibrated_win_p, ml_win_p, honest_wr, _n, _steps, m)
                   for m in ("bayes", "logodds")}
        prob_layer = {f"win_p_{m}": round(float(v[1]), 4) for m, v in _layers.items()}
        calibrated_win_p, final_win_p, loss_p = _layers[
            "logodds" if getattr(SETTINGS.trading, "probability_layer", "bayes") == "logodds" else "bayes"]

        # --- Measured counterpart logging ---
        honest_base_rate = None
        try:
            _honest_style = getattr(context, "trade_style", None) or "SWING"
            honest_base_rate = get_honest_base_rate(context.symbol, _honest_style)
            if honest_base_rate is not None:
                _gap = describe_honest_gap(final_win_p, honest_base_rate, tp=rr_ratio)
                if tentative_bias in ("BUY", "SELL"):
                    logger.debug(f"[{context.symbol}] HONEST BASE RATE | {_gap}")
                else:
                    logger.debug(f"[{context.symbol}] HONEST BASE RATE | {_gap}")
        except Exception as _honest_exc:
            logger.debug(f"[{context.symbol}] honest base rate unavailable: {_honest_exc}")

        spec = resolve_symbol(context.symbol)

        if tentative_bias not in ["BUY", "SELL"]:
            return final_win_p, loss_p, 0.0, hypotheses, calibrated_win_p, honest_base_rate, raw_prob, prob_layer

        ev_r = round(float(final_win_p * rr_ratio - loss_p - _trade_cost_r(context, spec, risk_dist)), 2)
        return final_win_p, loss_p, ev_r, hypotheses, calibrated_win_p, honest_base_rate, raw_prob, prob_layer

    def _apply_quality_gate(
        self,
        context: MarketContext,
        regime: RegimeOutput,
        devil_report: DevilAdvocateReport,
        ai_score: float,
        rr_ratio: float,
        ev: float,
        final_win_p: float,
        spread: float,
        premium_discount_valid: bool,
        account_balance: float,
        current_drawdown_pct: float = 0.0,
        tentative_bias: str = "HOLD",
        calibrated_win_p: float = 0.0,
        risk_dist: float = 0.0,
        planned_risk_dollars: float = 0.0,
        strategy: str = "",
        honest_base_rate: Optional[HonestBaseRate] = None,
        of_res: Optional[Dict[str, Any]] = None,
        strategy_triggered: bool = True,
        trade_style: str = "SWING",
        ev_dollars: Optional[float] = None,
    ) -> TradeQualityGateResult:
        is_micro_mode = is_micro_account(account_balance)
        effective_min_ev = get_effective_min_ev(account_balance, planned_risk_dollars)

        from jarvis.data.symbol_registry import resolve as resolve_symbol
        spec = resolve_symbol(context.symbol)

        sym_name = str(context.symbol).upper()
        is_jpy = "JPY" in sym_name
        is_crypto = ("BTC" in sym_name) or spec.is_crypto
        is_gold = ("XAU" in sym_name) or ("GOLD" in sym_name)
        is_silver = ("XAG" in sym_name) or ("SILVER" in sym_name)
        is_metal = is_gold or is_silver
        is_fx = _is_forex(context.symbol) and not is_jpy
        is_index_asset = getattr(spec, "asset_class", "") == "INDEX" or any(k in sym_name for k in ["US500", "NAS100", "US30", "SPX", "NDX", "DJ30", "DJI", "DOW", "GER40", "UK100"])
        is_oil_asset = any(k in sym_name for k in ["WTI", "OIL", "CRUDE"])

        (confluence_count, required_win_p, t_style_check, min_score, min_rr,
         min_sl_atr_mult, max_spread) = self._gate_thresholds(
            context, spec, spread, rr_ratio, is_fx, is_gold, is_crypto, is_jpy, is_micro_mode,
            current_drawdown_pct, regime, trade_style, ev, sym_name, is_index_asset
        )

        (mtf_align, macro_bias, is_validated_reversal, d1_anchor_bias,
         mtf_counter_trend, regime_trend_consistent, is_exhausted) = self._gate_direction_guards(
            context, tentative_bias, strategy, ai_score, rr_ratio, t_style_check, regime
        )

        is_mkt_open, is_of_trap, is_prime_session_valid = self._gate_session_and_index(
            context, tentative_bias, is_index_asset, sym_name, is_crypto, spread, spec, t_style_check,
            ai_score, is_metal, is_oil_asset, is_jpy, is_micro_mode
        )

        (gold_trend_following_valid, crypto_macro_trend_valid,
         forex_breakout_valid, index_counter_trend_valid,
         low_beta_fx_macro_valid, jpy_momentum_valid, sol_confluence_valid,
         us30_confluence_valid, order_flow_aligned, strategy_viable,
         commodity_macro_valid) = self._gate_symbol_vetoes(
            strategy, context, is_gold, tentative_bias, macro_bias, d1_anchor_bias, is_validated_reversal,
            is_crypto, confluence_count, ai_score, t_style_check, sym_name, regime, calibrated_win_p,
            is_index_asset, mtf_align, is_jpy, required_win_p, of_res, is_oil_asset
        )

        # Institutional Quality Gate Matrix
        regime_viable = regime.primary_regime != MarketRegime.EVENT_RISK
        if regime.primary_regime == MarketRegime.WEAK_TREND:
            if not (ai_score >= 80.0 and calibrated_win_p >= 0.60):
                regime_viable = False

        # Honest base rate gate (Phase 1): final_win_p must align with honest base rate (>= 50% and within tolerance)
        honest_base_rate_ok = True
        honest_base_rate_info = ""
        if honest_base_rate is not None and isinstance(honest_base_rate, HonestBaseRate):
            hbr = honest_base_rate
            if hbr.n >= 10:
                # Dynamic floor based on breakeven hurdle for the target risk:reward
                be_hurdle = 1.0 / (1.0 + max(1.0, rr_ratio))
                min_wr = max(be_hurdle, hbr.win_rate - 0.05)
                honest_base_rate_ok = final_win_p >= min_wr
                if not honest_base_rate_ok:
                    # DEBUG: fired on every sweep (27% of all log lines); the journal row carries the failed gate.
                    logger.debug(f"[{context.symbol}] Honest base rate gate FAILED: final_win_p={final_win_p:.2f} < min_honest_wr={min_wr:.2f} (honest wr={hbr.win_rate:.1%}, n={hbr.n}, be_hurdle={be_hurdle:.2f})")
            else:
                logger.debug(f"[{context.symbol}] Honest base rate n={hbr.n} < 10, gate skipped")
        else:
            logger.debug(f"[{context.symbol}] No honest base rate available, gate skipped")

        gate_checks = {
            "Market Session Open": is_mkt_open,
            "Drawdown Safety Guard": current_drawdown_pct <= 10.0,
            "Regime Viability": regime_viable,
            "Regime Trend Consistency": regime_trend_consistent,
            "Directional Bias": tentative_bias in ["BUY", "SELL"],
            "Strategy Viable": strategy_viable,
            "Strategy Triggered": strategy_triggered,
            "Risk/Reward >= 1.5": rr_ratio >= min_rr,
            "Positive Expected Value": (
                (ev_dollars if ev_dollars is not None else (ev * planned_risk_dollars if planned_risk_dollars > 0 and ev < 10.0 else ev)) >= effective_min_ev
                and ev > 0.02
            ) if strategy_triggered else True,
            "Spread Protection": spread <= max_spread and not context.volatility.is_excessive_spread,
            "Volatility Spike Circuit Breaker": not getattr(context.volatility, "volatility_spike_breaker", False),
            "AI Multi-Score Gate": ai_score >= min_score,
            "Devil Adversarial Guard": devil_gate_passes(devil_report, context.symbol, ai_score, self.max_devil_penalty),
            "Calibrated Win Prob >= 50%": calibrated_win_p >= (required_win_p - 0.005),
            "Valid Stop Loss Distance": risk_dist >= (context.volatility.atr * min_sl_atr_mult),
            "Premium/Discount Alignment": premium_discount_valid,
            "No Active Macro Shock": regime.primary_regime != MarketRegime.EVENT_RISK,
            "Order Flow Momentum": abs(context.momentum.trend_score) >= 10 or context.structure.bos or context.liquidity.sweep_detected,
            "Order Flow Alignment": order_flow_aligned,
            "Macro MTF Alignment": not mtf_counter_trend,
            "Trend Not Exhausted": not is_exhausted,
            "No Order Flow Absorption Trap": not is_of_trap,
            "Forex Prime Session": is_prime_session_valid,
            "Gold Session Window": (is_prime_session_valid if is_gold else True),
            "Gold Trend Following Alignment": gold_trend_following_valid,
            "Commodity Macro Alignment": commodity_macro_valid,
            "Crypto Macro Trend Filter": crypto_macro_trend_valid,
            "Forex Breakout Guard": forex_breakout_valid,
            "Index Trend Alignment": index_counter_trend_valid,
            "Low-Beta FX Macro Alignment": low_beta_fx_macro_valid,
            "JPY Momentum Guard": jpy_momentum_valid,
            "SOL Confluence Guard": sol_confluence_valid,
            "US30 Confluence Guard": us30_confluence_valid,
            "Margin Capacity Limit": account_balance >= 10.0 and planned_risk_dollars > 0,
            "Honest Base Rate + 5%": honest_base_rate_ok,
        }
        _cost_cap = _scalp_cost_cap(trade_style)
        if _cost_cap > 0:
            gate_checks["SCALP Spread/Stop Cost"] = spread_to_stop(spread, spec.pip_size, risk_dist) <= _cost_cap

        # Cost audit 2026-12-03: the consistent evaluation runs on every directional setup and is journalled;
        # only with gates.consistent_probability_gates does it replace the three probability-family checks.
        # Every other gate (session, drawdown, spread, R:R floor, MTF, ...) is untouched.
        consistent = None
        if tentative_bias in ("BUY", "SELL"):
            from jarvis.config.settings import SETTINGS as _S
            _mt5 = None
            try:
                import MetaTrader5 as _mt5mod
                from jarvis.execution.broker_lock import locked as _locked
                _mt5 = _mt5mod if _locked(_mt5mod.terminal_info) is not None else None
            except Exception:  # noqa: BLE001 - offline / backtest: registry money
                _mt5 = None
            _lots = max(0.01, planned_risk_dollars / (max(risk_dist, 1e-9) * spec.contract_size)) if risk_dist > 0 else 0.0
            from jarvis.config.settings import practice_margin_for
            _pm = practice_margin_for(_mt5)
            _margin = float(getattr(_S.gates, "prob_policy_margin", 0.03)) if _pm is None else _pm
            consistent = consistent_gate(
                context.symbol, trade_style, tentative_bias, float(getattr(context, "current_price", 0.0) or 0.0),
                float(risk_dist), _live_rr_for_ev(context.symbol, rr_ratio), float(spread) * spec.pip_size,
                0.02 * float(getattr(context.volatility, "atr", 0.0) or 0.0), _lots,
                _margin, mt5=_mt5)
            if bool(getattr(_S.gates, "consistent_probability_gates", False)):
                for _name in ("Calibrated Win Prob >= 50%", "Positive Expected Value", "Honest Base Rate + 5%"):
                    gate_checks[_name] = bool(consistent.get("passes"))

        failing_reasons = [name for name, passed in gate_checks.items() if not passed]
        gate_passed = len(failing_reasons) == 0

        return TradeQualityGateResult(passed=gate_passed, checks=gate_checks, failing_reasons=failing_reasons,
                                      consistent=consistent, required_win_p=required_win_p)

    def _gate_thresholds(
        self, context, spec, spread, rr_ratio, is_fx, is_gold, is_crypto, is_jpy, is_micro_mode,
        current_drawdown_pct, regime, trade_style, ev, sym_name, is_index_asset
    ):
        """Gates 1-3: confluence count, Kelly win-probability hurdle, AI minimum score, R:R / SL minimums."""
        # 1. Dynamic Confluence Count
        confluence_count = 0
        if bool(getattr(context.structure, "bos", False)):
            confluence_count += 1
        if bool(getattr(context.liquidity, "sweep_detected", False)):
            confluence_count += 1
        if abs(getattr(context.momentum, "trend_score", 0.0)) >= 20.0:
            confluence_count += 1
        if abs(getattr(context, "mtf_confluence_score", 0.0)) >= 30.0:
            confluence_count += 1

        # 2. Dynamic Kelly Win Probability Hurdle: Required_Win_P = 1.0 / (1.0 + Target_RR) + SlippageSafetyMargin (bounded [0.50, 0.68])
        typ_spread_pips = spec.typical_spread_pips if getattr(spec, "typical_spread_pips", 0) > 0 else 1.5
        spread_ratio = spread / max(typ_spread_pips, 0.1)
        kelly_base = 1.0 / (1.0 + max(0.5, rr_ratio))

        spread_penalty = 0.02 * min(2.0, max(0.0, spread_ratio - 1.0))
        if is_fx:
            base_safety_margin = 0.180  # Lower from 0.200 (was 0.240)
        elif is_gold:
            base_safety_margin = 0.200  # Lower from 0.230
        elif is_crypto:
            base_safety_margin = 0.220  # Keep higher for crypto
        elif is_jpy:
            base_safety_margin = 0.190  # Lower for JPY pairs
        else:
            base_safety_margin = 0.200

        dynamic_kelly_p = kelly_base + base_safety_margin + spread_penalty
        floor_win_p = 0.45 if is_micro_mode else 0.48
        if is_fx:
            floor_win_p = 0.46
        required_win_p = max(floor_win_p, min(0.65, round(dynamic_kelly_p, 2)))
        if is_micro_mode and current_drawdown_pct > 5.0:
            required_win_p = max(required_win_p, 0.52)

        # 3. Dynamic AI Minimum Score (Calibrated per Execution Horizon)
        is_transition_reg = (regime.primary_regime in (MarketRegime.TRANSITION, MarketRegime.REVERSAL)) or getattr(regime, "regime_transition", False)
        spread_excess = max(0.0, spread_ratio - 1.0)
        confluence_adj = 4.0 if confluence_count >= 4 else 0.0
        t_style_check = (trade_style or getattr(context, "trade_style", None) or getattr(context, "style", "SWING") or "SWING").upper()

        if "SCALP" in t_style_check or is_micro_mode:
            base_score = 58.0
            floor_score_opt = 56.0
        elif any(x in t_style_check for x in ("DAY", "INTRADAY")):
            base_score = 60.0
            floor_score_opt = 58.0
        else:
            if is_fx:
                base_score = 65.0
                floor_score_opt = 60.0
            elif is_gold:
                base_score = 68.0
                floor_score_opt = 62.0
            elif is_crypto:
                base_score = 70.0
                floor_score_opt = 65.0
            else:
                base_score = 66.0
                floor_score_opt = 62.0

        if not is_fx and ev >= 1.5 and rr_ratio >= 2.0:
            base_score = max(58.0, base_score - 4.0)
            floor_score_opt = max(58.0, floor_score_opt - 4.0)

        dynamic_score = base_score + (5.0 if is_transition_reg else 0.0) + (6.0 * spread_excess) - confluence_adj
        min_score = max(floor_score_opt, min(80.0, dynamic_score))

        # Risk-Reward minimum & SL multiplier (adapted to trade horizon)
        t_style_check = (getattr(context, "trade_style", None) or getattr(context, "style", "SWING") or "SWING").upper()
        if is_crypto:
            min_rr = 1.6 if "SCALP" in t_style_check else (1.8 if is_micro_mode else 2.0)
            min_sl_atr_mult = 0.25 if "SCALP" in t_style_check else (0.40 if is_micro_mode else 0.50)
            max_spread = spec.max_spread_pips * 0.95
        elif is_gold:
            min_rr = 1.4 if "SCALP" in t_style_check else (1.6 if is_micro_mode else 1.8)
            min_sl_atr_mult = 0.25 if "SCALP" in t_style_check else (0.40 if is_micro_mode else 0.45)
            max_spread = spec.max_spread_pips
        elif any(k in sym_name for k in ["US500", "NAS100", "US30", "SPX", "NDX"]):
            min_rr = 1.4 if "SCALP" in t_style_check else 1.8
            min_sl_atr_mult = 0.25 if "SCALP" in t_style_check else 0.35
            max_spread = spec.max_spread_pips * 0.90
        elif is_jpy:
            min_rr = 1.4 if "SCALP" in t_style_check else 1.8
            min_sl_atr_mult = 0.25 if "SCALP" in t_style_check else 0.45
            max_spread = spec.max_spread_pips
        elif "SCALP" in t_style_check:
            min_rr = 1.3
            min_sl_atr_mult = 0.20
            max_spread = spec.max_spread_pips
        elif any(x in t_style_check for x in ("DAY", "INTRADAY")):
            min_rr = 1.5
            min_sl_atr_mult = 0.35
            max_spread = spec.max_spread_pips
        elif is_micro_mode:
            min_rr = 1.5
            min_sl_atr_mult = 0.35
            max_spread = min(3.5, spec.max_spread_pips * 0.8) if _is_forex(context.symbol) else spec.max_spread_pips * 0.85
            if current_drawdown_pct > 5.0:
                min_score = max(min_score, 74.0)
        else:  # Forex Majors
            min_rr = 1.7  # Calibrated for XM Ultra Low tight spreads
            min_sl_atr_mult = 0.40
            max_spread = spec.max_spread_pips

        # Real-time per-symbol optimizer adjustments
        if is_micro_mode:
            floor_win_p_opt = 0.45
        elif rr_ratio >= 3.0 and ev > 0:
            floor_win_p_opt = 0.45
        elif rr_ratio >= 2.0 and ev > 0:
            floor_win_p_opt = 0.48
        elif rr_ratio >= 1.5:
            floor_win_p_opt = 0.55
        else:
            floor_win_p_opt = 0.58

        try:
            regime_str = regime.primary_regime.value if regime and hasattr(regime, "primary_regime") else "GLOBAL"
            adj = self.realtime_optimizer.get_adjustments(context.symbol, regime_str)
            # Shadow only (audit 2026-11-18): backtests run these deltas at zero, so applying
            # them live trades thresholds the calibration never measured. Logged, not applied.
            if any(float(v or 0) for v in adj.values()):
                logger.debug(f"[RealtimeOptimizer shadow] {context.symbol}/{regime_str} would adjust {adj}")
            required_win_p = max(floor_win_p_opt, min(0.65, required_win_p))
            min_score = max(floor_score_opt, min(80.0, min_score))
        except Exception:
            required_win_p = max(floor_win_p_opt, min(0.65, required_win_p))
            min_score = max(floor_score_opt, min(80.0, min_score))

        if is_index_asset:
            min_score = max(min_score, 68.0)
        elif "BTC" in sym_name:
            min_score = max(min_score, 72.0)
        return confluence_count, required_win_p, t_style_check, min_score, min_rr, min_sl_atr_mult, max_spread

    def _gate_direction_guards(
        self, context, tentative_bias, strategy, ai_score, rr_ratio, t_style_check, regime
    ):
        """Gates 4-5: MTF / regime counter-trend guards, validated reversal, RSI exhaustion."""
        # 4. Adaptive Macro MTF Confluence Guard (Zero Unvalidated Counter-Trend Trades)
        mtf_align = getattr(context, "mtf_alignment", {}) if isinstance(getattr(context, "mtf_alignment", {}), dict) else {}
        mom_ts = float(getattr(context.momentum, "trend_score", 0.0)) if hasattr(context, "momentum") else 0.0
        t_style_upper = (getattr(context, "trade_style", None) or getattr(context, "style", "SWING") or "SWING").upper()
        
        # Resolve governing macro timeframe per style:
        if "SCALP" in t_style_upper:
            macro_bias = mtf_align.get("H1", mtf_align.get("M15", "NEUTRAL"))
            context_bias = mtf_align.get("M15", "NEUTRAL")
        elif any(x in t_style_upper for x in ("DAY", "INTRADAY")):
            macro_bias = mtf_align.get("H4", mtf_align.get("H1", "NEUTRAL"))
            context_bias = mtf_align.get("H1", "NEUTRAL")
        elif "D1_SWING" in t_style_upper:  # macro W1, context D1 (data_feed.STYLE_TIMEFRAMES)
            macro_bias = mtf_align.get("W1", mtf_align.get("D1", "NEUTRAL"))
            context_bias = mtf_align.get("D1", "NEUTRAL")
        else: # SWING / H4_SWING: macro D1, context H4
            macro_bias = mtf_align.get("D1", mtf_align.get("H4", "NEUTRAL"))
            context_bias = mtf_align.get("H4", "NEUTRAL")

        # Authenticated Institutional Reversal Setup
        metals_smt_rev = getattr(context, "metals_smt", {}) or {}
        has_smt_rev = bool(metals_smt_rev.get("smt_active", False) and metals_smt_rev.get("smt_type") in ("BULLISH_SMT", "BEARISH_SMT"))
        # The reversal evidence must point the trade's way. It used to accept a
        # CHoCH/sweep in EITHER direction, or any non-neutral bias (true on most
        # bars), so a BEARISH CHoCH could validate a BUY and lift the
        # counter-trend vetoes below.
        rev_dir = "BULLISH" if tentative_bias == "BUY" else "BEARISH"
        is_validated_reversal = (
            strategy in ("LIQUIDITY_SWEEP_REVERSAL", "CHOCH_STRUCTURAL_REVERSAL")
            and (
                (bool(getattr(context.liquidity, "sweep_detected", False))
                 and getattr(context.liquidity, "sweep_type", "") == f"{rev_dir}_SWEEP")
                or (bool(getattr(context.structure, "choch", False))
                    and getattr(context.structure, "choch_type", "") == rev_dir)
                or has_smt_rev
            )
            and (
                (tentative_bias == "BUY" and (getattr(context.momentum, "bullish_divergence", False) or has_smt_rev or getattr(context.structure, "discount_premium_zone", "") in ("DISCOUNT", "EQUILIBRIUM"))) or
                (tentative_bias == "SELL" and (getattr(context.momentum, "bearish_divergence", False) or has_smt_rev or getattr(context.structure, "discount_premium_zone", "") in ("PREMIUM", "EQUILIBRIUM")))
            )
            and ai_score >= 68.0
            and rr_ratio >= 1.5
        )

        d1_anchor_bias = mtf_align.get("D1", "NEUTRAL")
        mtf_counter_trend = False
        if tentative_bias == "BUY":
            d1_veto = (d1_anchor_bias == "BEARISH" and ("SWING" in t_style_check or mom_ts <= 0.0))
            # On strong intraday momentum breakout (Bullish BOS on execution timeframe, or trend_score >= 30),
            # allow DAY_TRADING / SCALP buy even if lagging H4/D1 hasn't flipped yet
            has_intraday_breakout = (
                ("DAY" in t_style_check or "SCALP" in t_style_check)
                and (getattr(context.structure, "bos_type", "") == "BULLISH" or getattr(context.structure, "choch_type", "") == "BULLISH" or mom_ts >= 30.0)
                and context_bias in ("BULLISH", "NEUTRAL")
            )
            if (macro_bias == "BEARISH" and not has_intraday_breakout) or (context_bias == "BEARISH" and mom_ts <= -15.0) or (d1_veto and not has_intraday_breakout) or mom_ts <= -15.0:
                if not is_validated_reversal:
                    mtf_counter_trend = True
        elif tentative_bias == "SELL":
            d1_veto = (d1_anchor_bias == "BULLISH" and ("SWING" in t_style_check or mom_ts >= 0.0))
            # On strong intraday momentum breakdown (Bearish BOS on execution timeframe, or trend_score <= -30),
            # allow DAY_TRADING / SCALP sell even if lagging H4 hasn't flipped yet
            has_intraday_breakdown = (
                ("DAY" in t_style_check or "SCALP" in t_style_check)
                and (getattr(context.structure, "bos_type", "") == "BEARISH" or getattr(context.structure, "choch_type", "") == "BEARISH" or mom_ts <= -30.0)
                and context_bias in ("BEARISH", "NEUTRAL")
            )
            if (macro_bias == "BULLISH" and not has_intraday_breakdown) or (context_bias == "BULLISH" and mom_ts >= 15.0) or d1_veto or mom_ts >= 15.0:
                if not is_validated_reversal:
                    mtf_counter_trend = True

        # Regime Trend Consistency Guard: Never open counter-trend trades unless validated reversal
        # or intraday structural momentum/breakout alignment for SCALP/DAY_TRADING
        is_intraday_style = any(x in t_style_check for x in ("SCALP", "DAY", "INTRADAY"))
        has_intraday_struct_bull = (
            getattr(context.structure, "bos_type", "") == "BULLISH"
            or getattr(context.structure, "choch_type", "") == "BULLISH"
            or mom_ts >= 18.0
        )
        has_intraday_struct_bear = (
            getattr(context.structure, "bos_type", "") == "BEARISH"
            or getattr(context.structure, "choch_type", "") == "BEARISH"
            or mom_ts <= -18.0
        )
        regime_trend_consistent = True
        if regime.primary_regime in (MarketRegime.TREND_BULL, MarketRegime.STRONG_TREND_BULL):
            if tentative_bias == "SELL":
                if not (is_validated_reversal or (is_intraday_style and has_intraday_struct_bear)):
                    regime_trend_consistent = False
        elif regime.primary_regime in (MarketRegime.TREND_BEAR, MarketRegime.STRONG_TREND_BEAR):
            if tentative_bias == "BUY":
                if not (is_validated_reversal or (is_intraday_style and has_intraday_struct_bull)):
                    regime_trend_consistent = False

        # 5. Dynamic RSI Exhaustion Bounds based on ADX and regime: 70 +- 15 * TrendPower
        adx_val = getattr(context.momentum, "adx", 20.0) if hasattr(context, "momentum") else 20.0
        trend_power = min(1.0, max(0.0, (adx_val - 20.0) / 25.0))
        rsi_upper = 70.0 + (15.0 * trend_power)
        rsi_lower = 30.0 - (15.0 * trend_power)
        rsi_val = getattr(context.momentum, "rsi", 50.0) if hasattr(context, "momentum") else 50.0

        is_expansion_reg = (
            regime.primary_regime in (
                MarketRegime.BREAKOUT, MarketRegime.POST_BREAKOUT, MarketRegime.HIGH_VOLATILITY,
                MarketRegime.TREND_BULL, MarketRegime.TREND_BEAR,
                MarketRegime.STRONG_TREND_BULL, MarketRegime.STRONG_TREND_BEAR
            )
            or getattr(context.structure, "bos", False)
            or (adx_val >= 22.0 and abs(getattr(context.momentum, "trend_score", 0.0)) >= 20.0)
        )
        has_bull_div = bool(getattr(context.momentum, "bullish_divergence", False)) if hasattr(context, "momentum") else False
        has_bear_div = bool(getattr(context.momentum, "bearish_divergence", False)) if hasattr(context, "momentum") else False
        has_counter_choch = (
            (tentative_bias == "SELL" and getattr(context.structure, "choch_type", "") == "BULLISH") or
            (tentative_bias == "BUY" and getattr(context.structure, "choch_type", "") == "BEARISH")
        )

        # Terminal Climax Anti-Exhaustion Gate: Never sell into oversold panic or buy into parabolic blowoff
        is_exhausted = False
        if tentative_bias == "SELL" and rsi_val < min(20.0, rsi_lower):
            is_exhausted = True
        elif tentative_bias == "BUY" and rsi_val > max(80.0, rsi_upper):
            is_exhausted = True
        elif tentative_bias == "BUY" and rsi_val > rsi_upper:
            if has_bear_div or has_counter_choch or not is_expansion_reg:
                is_exhausted = True
        elif tentative_bias == "SELL" and rsi_val < rsi_lower:
            if has_bull_div or has_counter_choch or not is_expansion_reg:
                is_exhausted = True
        return (
            mtf_align, macro_bias, is_validated_reversal, d1_anchor_bias, mtf_counter_trend,
            regime_trend_consistent, is_exhausted
        )

    def _gate_session_and_index(
        self, context, tentative_bias, is_index_asset, sym_name, is_crypto, spread, spec, t_style_check,
        ai_score, is_metal, is_oil_asset, is_jpy, is_micro_mode
    ):
        """Market status, order-flow trap, killzone and the index session rules."""
        from jarvis.market.sessions import SessionEngine
        mkt_status = SessionEngine.get_market_trading_status(context.symbol, dt=getattr(context, "timestamp", None))
        is_mkt_open = mkt_status.get("is_open", True)

        of_trap = context.order_flow.get("absorption_trap") if hasattr(context, "order_flow") and isinstance(context.order_flow, dict) else None
        is_of_trap = (tentative_bias == "BUY" and of_trap == "SELLER_ABSORPTION_TRAP") or (tentative_bias == "SELL" and of_trap == "BUYER_ABSORPTION_TRAP")
        kz_active = SessionEngine.is_forex_killzone_active(getattr(context, "timestamp", None))
        


        if is_index_asset:
            cfg = get_symbol_profile_config(sym_name)
            c_ts = getattr(context, "timestamp", None)
            now_dt = c_ts if isinstance(c_ts, datetime) else datetime.now(timezone.utc)
            if cfg and cfg.session_restriction and cfg.allowed_utc_hours:
                start_h, end_h = cfg.allowed_utc_hours
                is_prime_session_valid = now_dt.weekday() < 5 and (start_h <= now_dt.hour <= end_h)
            else:
                is_prime_session_valid = SessionEngine.is_index_prime_session(c_ts)
        elif is_crypto:
            # Enforce institutional advanced-trading skill §7/§11:
            # Broker spread must never consume >= 20% of stop distance or ATR.
            # On weekend / off-hours compression, block scalps where spread >= 0.25 * atr.
            c_ts = getattr(context, "timestamp", None)
            now_dt = c_ts if isinstance(c_ts, datetime) else datetime.now(timezone.utc)
            is_weekend = now_dt.weekday() >= 5
            atr_val = getattr(context.volatility, "atr", 0.0)
            spread_dist = spread * spec.pip_size if spec.pip_size > 0 else 0.0
            
            if is_weekend and "SCALP" in t_style_check and atr_val > 0 and spread_dist > (0.65 * atr_val):
                is_prime_session_valid = False
            else:
                is_prime_session_valid = (spread <= spec.max_spread_pips) or (ai_score >= 70.0)
        elif is_metal:
            cfg = get_symbol_profile_config(sym_name)
            c_ts = getattr(context, "timestamp", None)
            now_dt = c_ts if isinstance(c_ts, datetime) else datetime.now(timezone.utc)
            has_choch_rev = bool(getattr(context.structure, "choch", False)) if hasattr(context, "structure") else False
            if cfg and cfg.session_restriction and cfg.allowed_utc_hours:
                start_h, end_h = cfg.allowed_utc_hours
                _in_window = (start_h <= now_dt.hour < end_h)
                _premium_off_window = bool(
                    getattr(cfg, "premium_window_exception", False)
                    and ai_score >= float(getattr(cfg, "premium_out_of_window_min_ai_score", 101.0) or 101.0)
                )
                is_prime_session_valid = (now_dt.weekday() < 5) and (_in_window or _premium_off_window)
            else:
                # 24/5 trading for metals without session restrictions per user mandate
                is_prime_session_valid = (now_dt.weekday() < 5)
        elif is_oil_asset:
            cfg = get_symbol_profile_config(sym_name)
            c_ts = getattr(context, "timestamp", None)
            now_dt = c_ts if isinstance(c_ts, datetime) else datetime.now(timezone.utc)
            if cfg and cfg.session_restriction and cfg.allowed_utc_hours:
                start_h, end_h = cfg.allowed_utc_hours
                is_prime_session_valid = (now_dt.weekday() < 5) and (start_h <= now_dt.hour < end_h)
            else:
                is_prime_session_valid = (now_dt.weekday() < 5) and (8 <= now_dt.hour < 19)
        elif is_jpy:
            _sess_prime = bool(context.session.is_prime_session) if hasattr(context, "session") and context.session else False
            _scalp_ok = ("SCALP" in t_style_check) and (ai_score >= 78.0) and (spread <= spec.typical_spread_pips * 1.25)
            is_prime_session_valid = kz_active or _sess_prime or (spread <= spec.typical_spread_pips * 1.5 and ai_score >= 65.0) or is_micro_mode or _scalp_ok
        else:
            cfg = get_symbol_profile_config(sym_name)
            c_ts = getattr(context, "timestamp", None)
            now_dt = c_ts if isinstance(c_ts, datetime) else datetime.now(timezone.utc)
            if cfg and cfg.session_restriction and cfg.allowed_utc_hours:
                start_h, end_h = cfg.allowed_utc_hours
                is_prime_session_valid = (now_dt.weekday() < 5) and (start_h <= now_dt.hour < end_h)
            else:
                _sess_prime = bool(context.session.is_prime_session) if hasattr(context, "session") and context.session else False
                _scalp_ok = ("SCALP" in t_style_check) and (ai_score >= 78.0) and (spread <= spec.typical_spread_pips * 1.25)
                is_prime_session_valid = (
                    kz_active
                    or _sess_prime
                    or is_micro_mode
                    or _scalp_ok
                    or (spread <= spec.typical_spread_pips * 1.5 and ai_score >= 65.0)
                )
        return is_mkt_open, is_of_trap, is_prime_session_valid

    def _gate_symbol_vetoes(
        self, strategy, context, is_gold, tentative_bias, macro_bias, d1_anchor_bias, is_validated_reversal,
        is_crypto, confluence_count, ai_score, t_style_check, sym_name, regime, calibrated_win_p,
        is_index_asset, mtf_align, is_jpy, required_win_p, of_res, is_oil_asset
    ):
        """Gates 6-16: per-asset vetoes (gold, crypto, FX, index, JPY, ...), order flow, strategy viability."""
        # 6. Gold (XAUUSD) Directional Trend & Momentum Immunity Guard
        gold_trend_following_valid = True
        effective_strat = strategy or getattr(context, "strategy", "")
        if is_gold:
            st_zone = getattr(context.structure, "discount_premium_zone", "EQUILIBRIUM") if hasattr(context, "structure") else "EQUILIBRIUM"
            sweep_confirmed = bool(getattr(context.liquidity, "sweep_detected", False)) if hasattr(context, "liquidity") else False
            bos_active = bool(getattr(context.structure, "bos", False)) if hasattr(context, "structure") else False
            ts = getattr(context.momentum, "trend_score", 0.0) if hasattr(context, "momentum") else 0.0
            adx_val = getattr(context.momentum, "adx", 0.0) if hasattr(context, "momentum") else 0.0
            strong_expansion = (adx_val >= 20.0 and abs(ts) >= 20.0)

            # Never allow counter-trend entries on Gold when opposing momentum or HTF trend is active,
            # but allow pullbacks and liquidity sweep rebounds when structural confluence (sweep/BOS) is present
            if tentative_bias == "SELL":
                if (macro_bias == "BULLISH" or d1_anchor_bias == "BULLISH") and not is_validated_reversal:
                    gold_trend_following_valid = False
                elif ts >= 10.0:
                    gold_trend_following_valid = False
            elif tentative_bias == "BUY":
                if (macro_bias == "BEARISH" or d1_anchor_bias == "BEARISH") and not is_validated_reversal and ts <= -15.0:
                    gold_trend_following_valid = False

            if effective_strat in ("TREND_FOLLOWING", "TREND_PULLBACK"):  # the only trend names StrategySelector emits
                if tentative_bias == "BUY":
                    if not (sweep_confirmed or st_zone in ("DISCOUNT", "EQUILIBRIUM") or bos_active or ts >= 35.0):
                        gold_trend_following_valid = False
                elif tentative_bias == "SELL":
                    has_gold_sell_confluence = (sweep_confirmed or st_zone in ("PREMIUM", "EQUILIBRIUM") or bos_active or ts <= -35.0)
                    if (macro_bias == "BULLISH" or d1_anchor_bias == "BULLISH") and not (sweep_confirmed or (bos_active and ts <= -10.0) or is_validated_reversal):
                        gold_trend_following_valid = False
                    elif not has_gold_sell_confluence:
                        gold_trend_following_valid = False

        # 7. Crypto Macro Trend Filter & Liquidity Sweep Entry Guard
        crypto_macro_trend_valid = True
        if is_crypto:
            ts_val = float(getattr(context.momentum, "trend_score", 0.0)) if hasattr(context, "momentum") else 0.0
            adx_val = float(getattr(context.momentum, "adx", 20.0)) if hasattr(context, "momentum") else 20.0
            min_crypto_adx = 24.0
            st_zone = getattr(context.structure, "discount_premium_zone", "EQUILIBRIUM")
            has_sweep = bool(getattr(context.liquidity, "sweep_detected", False))
            has_choch = bool(getattr(context.structure, "choch", False))
            has_bos = bool(getattr(context.structure, "bos", False))

            if adx_val < min_crypto_adx and not has_choch and not has_sweep:
                crypto_macro_trend_valid = False
            elif confluence_count < 1 or ai_score < 60.0:
                crypto_macro_trend_valid = False
            # Premature Entry Guard (SMC/ICT §4.1): In ranges or scalps, allow entry on sweep, discount/equilibrium, choch, breakout expansion, or candlestick pattern
            elif "SCALP" in t_style_check or "DAY" in t_style_check:
                vol_state = getattr(context.volatility, "state", "NORMAL") if hasattr(context, "volatility") else "NORMAL"
                is_breakout_expansion = (has_bos and (adx_val >= 20.0 or vol_state in ("EXPANSION", "EXTREME") or abs(ts_val) >= 25.0))
                pa_info = getattr(context, "candlestick_pattern", {}) or {}
                has_pa = bool(pa_info.get("pattern_detected", False) and pa_info.get("bias") == tentative_bias)

                # Intermarket Crypto Lead-Lag Guard (ETH/BTC relative strength):
                eth_btc_trend = getattr(context, "crypto_lead_lag", {}).get("eth_btc_trend", "NEUTRAL") if hasattr(context, "crypto_lead_lag") else "NEUTRAL"
                if "ETH" in sym_name and tentative_bias == "BUY" and eth_btc_trend == "BEARISH":
                    # Strictly prohibit buying ETH when ETH/BTC is falling unless extreme reversal at deep discount
                    if not (has_choch and has_sweep and st_zone == "DISCOUNT" and ai_score >= 85.0):
                        crypto_macro_trend_valid = False

                if tentative_bias == "BUY" and not (has_sweep or st_zone in ("DISCOUNT", "EQUILIBRIUM") or has_choch or is_breakout_expansion or has_pa or ts_val >= 30.0):
                    crypto_macro_trend_valid = False
                elif tentative_bias == "SELL" and not (has_sweep or st_zone in ("PREMIUM", "EQUILIBRIUM") or has_choch or is_breakout_expansion or has_pa or ts_val <= -30.0):
                    crypto_macro_trend_valid = False
            elif tentative_bias == "BUY":
                eth_btc_trend = getattr(context, "crypto_lead_lag", {}).get("eth_btc_trend", "NEUTRAL") if hasattr(context, "crypto_lead_lag") else "NEUTRAL"
                if "ETH" in sym_name and eth_btc_trend == "BEARISH":
                    if not (has_choch and has_sweep and st_zone == "DISCOUNT" and ai_score >= 85.0):
                        crypto_macro_trend_valid = False
                elif regime.primary_regime in (MarketRegime.STRONG_TREND_BEAR, MarketRegime.TREND_BEAR) or ts_val <= -15.0:
                    has_reversal = bool(has_choch and has_sweep)
                    if not (has_reversal and ai_score >= 82.0 and calibrated_win_p >= 0.65):
                        crypto_macro_trend_valid = False
            elif tentative_bias == "SELL":
                if regime.primary_regime in (MarketRegime.STRONG_TREND_BULL, MarketRegime.TREND_BULL) or ts_val >= 15.0:
                    has_reversal = bool(has_choch and has_sweep)
                    if not (has_reversal and ai_score >= 82.0 and calibrated_win_p >= 0.65):
                        crypto_macro_trend_valid = False

        # 8. Forex False Breakout Guard: Prevent trading false breakout expansions on choppy Forex pairs
        forex_breakout_valid = True
        if _is_forex(context.symbol) and not is_gold:
            if regime.primary_regime in (MarketRegime.BREAKOUT, MarketRegime.POST_BREAKOUT, MarketRegime.HIGH_VOLATILITY):
                adx_v = getattr(context.momentum, "adx", 0.0) if hasattr(context, "momentum") else 0.0
                bos_v = getattr(context.structure, "bos", False) if hasattr(context, "structure") else False
                if not (adx_v >= 30.0 and bos_v):
                    forex_breakout_valid = False

        # 9. Index Counter-Trend Guard (Phase 3): Allow shorting in TREND_BEAR, block longs in DISCOUNT during bear
        index_counter_trend_valid = True
        if is_index_asset:
            ts_v = getattr(context.momentum, "trend_score", 0.0) if hasattr(context, "momentum") else 0.0
            rsi_v = getattr(context.momentum, "rsi", 50.0) if hasattr(context, "momentum") else 50.0
            regime_bear = regime.primary_regime in (MarketRegime.TREND_BEAR, MarketRegime.STRONG_TREND_BEAR)
            regime_bull = regime.primary_regime in (MarketRegime.TREND_BULL, MarketRegime.STRONG_TREND_BULL)

            if tentative_bias == "SELL":
                # Phase 3: Allow SELL in TREND_BEAR with H4 BEARISH + momentum < 0 (removed D1+CHoCH requirement)
                d1_b = mtf_align.get("D1", "NEUTRAL") if isinstance(mtf_align, dict) else "NEUTRAL"
                h4_b = mtf_align.get("H4", "NEUTRAL") if isinstance(mtf_align, dict) else "NEUTRAL"
                has_rev = bool(getattr(context.structure, "choch", False) and getattr(context.structure, "choch_type", "") == "BEARISH")

                if regime_bear:
                    # Bear market: allow SELL on H4 BEARISH + momentum < 0 (no D1+CHoCH required)
                    if not (h4_b == "BEARISH" and ts_v <= 0.0):
                        index_counter_trend_valid = False
                else:
                    # Non-bear: original strict requirement (D1/H4 BEARISH + CHoCH)
                    has_rev = bool(getattr(context.structure, "choch", False) and getattr(context.structure, "choch_type", "") == "BEARISH")
                    if not ((d1_b == "BEARISH" or h4_b == "BEARISH") and has_rev and ts_v <= -25.0 and ai_score >= 80.0):
                        index_counter_trend_valid = False
            elif tentative_bias == "BUY":
                # Phase 3: Block BUY in TREND_BEAR DISCOUNT (catching falling knives)
                if regime_bear:
                    d1_b = mtf_align.get("D1", "NEUTRAL") if isinstance(mtf_align, dict) else "NEUTRAL"
                    if (ts_v <= -25.0 and not bool(getattr(context.structure, "choch", False))) or rsi_v >= 78.0:
                        index_counter_trend_valid = False
                else:
                    if (ts_v <= -25.0 and not bool(getattr(context.structure, "choch", False))) or rsi_v >= 78.0:
                        index_counter_trend_valid = False

        # 10. Low-Beta FX (AUDUSD, USDCHF, NZDUSD, USDCAD) Macro Alignment Guard
        low_beta_fx_macro_valid = True
        if any(k in sym_name for k in ["AUD", "CHF", "NZD", "CAD"]) and not is_gold:
            d1_b = mtf_align.get("D1", "NEUTRAL") if isinstance(mtf_align, dict) else "NEUTRAL"
            ts_val = float(getattr(context.momentum, "trend_score", 0.0)) if hasattr(context, "momentum") else 0.0
            has_structure = bool(getattr(context.structure, "bos", False) or getattr(context.liquidity, "sweep_detected", False))
            if tentative_bias == "BUY" and d1_b == "BEARISH" and ts_val <= -25.0 and not has_structure:
                low_beta_fx_macro_valid = False
            elif tentative_bias == "SELL" and d1_b == "BULLISH" and ts_val >= 20.0 and not has_structure:
                low_beta_fx_macro_valid = False

        # 11. JPY Secular Bull/Carry Alignment: USDJPY is driven by US/JP rate differential; block counter-trend shorts unless macro frame is decisively bearish
        jpy_momentum_valid = True
        if is_jpy:
            d1_b = mtf_align.get("D1", "NEUTRAL") if isinstance(mtf_align, dict) else "NEUTRAL"
            governing_macro = macro_bias if ("SCALP" in t_style_check or "DAY" in t_style_check) else d1_b
            ts_v = getattr(context.momentum, "trend_score", 0.0) if hasattr(context, "momentum") else 0.0
            adx_v = getattr(context.momentum, "adx", 0.0) if hasattr(context, "momentum") else 0.0
            has_intraday_breakdown = (
                ("DAY" in t_style_check or "SCALP" in t_style_check)
                and (getattr(context.structure, "bos_type", "") == "BEARISH" or getattr(context.structure, "choch_type", "") == "BEARISH" or ts_v <= -25.0)
            )
            if tentative_bias == "SELL" and not ((governing_macro == "BEARISH" and ts_v <= -20.0) or has_intraday_breakdown):
                jpy_momentum_valid = False
            elif adx_v < 18.0 and abs(ts_v) < 15.0:
                jpy_momentum_valid = False
            elif ai_score < 68.0 or calibrated_win_p < required_win_p:
                jpy_momentum_valid = False

        # 12. High-Beta Crypto (SOLUSD) Confluence Guard
        sol_confluence_valid = True
        if "SOL" in sym_name:
            if confluence_count < 1 or ai_score < 60.0:
                sol_confluence_valid = False

        # 13. US30 Industrial Index Confluence Guard
        us30_confluence_valid = True
        if "US30" in sym_name:
            if confluence_count < 2 or ai_score < 78.0:
                us30_confluence_valid = False

        # 14. Institutional Order Flow Alignment Guard
        order_flow_aligned = True
        if of_res:
            if of_res.get("institutional_activity", False) and of_res.get("signal") not in ("NEUTRAL", tentative_bias):
                order_flow_aligned = False
            trap = of_res.get("absorption_trap")
            if trap == "SELLER_ABSORPTION_TRAP" and tentative_bias == "BUY":
                order_flow_aligned = False
            elif trap == "BUYER_ABSORPTION_TRAP" and tentative_bias == "SELL":
                order_flow_aligned = False

        # 15. Strategy Viability Guard
        strategy_viable = True
        if strategy:
            cfg = get_symbol_profile_config(sym_name)
            if strategy in cfg.banned_strategies:
                strategy_viable = False
            else:
                # Regime-Strategy Compatibility validation
                try:
                    reg_str = regime.primary_regime.value if (regime and hasattr(regime, "primary_regime") and hasattr(regime.primary_regime, "value")) else str(getattr(regime, "primary_regime", ""))
                    adx_val = float(getattr(context.momentum, "adx", 0.0) or 0.0) if hasattr(context, "momentum") else 0.0
                    compat_ok, compat_reason = validate_strategy_for_regime(strategy, reg_str, adx=adx_val)
                    if not compat_ok:
                        strategy_viable = False
                        logger.debug("Strategy Viability: %s x %s incompatible with regime %s: %s", sym_name, strategy, reg_str, compat_reason)
                except Exception:
                    pass

                # Live-expectancy quarantine (2026-10-20 ledger audit): static
                # ban lists cannot see an edge dying. A (symbol, strategy)
                # pair whose last 30 closes (>= 20) average <= -0.15R (config)
                # per trade is disabled regardless of what the setup looks
                # like today. Consults the constructor's snapshot (refreshed
                # on a TTL in live, frozen empty in offline/backtest). Fails
                # closed like the orchestrator's check: a quarantine that cannot
                # be read must not let a quarantined pair through (audit 2026-12-08).
                try:
                    if self._strategy_quarantined(sym_name, strategy):
                        strategy_viable = False
                        logger.debug(
                            "Strategy Viability: %s x %s quarantined by live ledger expectancy",
                            sym_name, strategy,
                        )
                except Exception as _q_exc:
                    strategy_viable = False
                    logger.warning("Strategy quarantine check failed for %s x %s (%s); treating as quarantined.",
                                   sym_name, strategy, _q_exc)

        # 16. Commodity (WTI & XAGUSD) Macro Trend Alignment Guard
        commodity_macro_valid = True
        if is_oil_asset or ("XAG" in sym_name):
            d1_b = mtf_align.get("D1", "NEUTRAL") if isinstance(mtf_align, dict) else "NEUTRAL"
            ts_v = getattr(context.momentum, "trend_score", 0.0) if hasattr(context, "momentum") else 0.0
            sweep_c = bool(getattr(context.liquidity, "sweep_detected", False)) if hasattr(context, "liquidity") else False
            choch_c = bool(getattr(context.structure, "choch", False)) if hasattr(context, "structure") else False
            is_valid_reversal = sweep_c or choch_c

            if tentative_bias == "SELL":
                if (d1_b == "BULLISH" or macro_bias == "BULLISH" or ts_v >= 20.0) and not is_valid_reversal:
                    commodity_macro_valid = False
            elif tentative_bias == "BUY":
                if (d1_b == "BEARISH" or macro_bias == "BEARISH" or ts_v <= -20.0) and not is_valid_reversal:
                    commodity_macro_valid = False
        return (
            gold_trend_following_valid, crypto_macro_trend_valid, forex_breakout_valid,
            index_counter_trend_valid, low_beta_fx_macro_valid, jpy_momentum_valid, sol_confluence_valid,
            us30_confluence_valid, order_flow_aligned, strategy_viable, commodity_macro_valid
        )

    def _blended_ai_score(self, analyst_reports: Dict[str, AnalystReport],
                          symbol: str = "") -> float:
        """The plain mean of the analyst scores -- over analysts that RAN.

        A timed-out analyst is substituted by `parallel_runner` with a hardcoded
        NEUTRAL 50.0 report. Counting that as a reading is the same defect as
        scoring a fabricated news calendar: an invented value entering a hard
        gate (70/72/75/78/80/82/85, all in this module). Measured context: the
        cluster's 2.0s budget is smaller than the socket timeout of the news
        fetch MACRO calls synchronously, so on a merely slow network the
        fallback is the EXPECTED outcome, not an edge case.

        Fail-open is preserved -- a partial panel still trades, on a SMALLER
        panel rather than a padded one. The degenerate case (nothing answered)
        yields 0.0, which fails every gate: that is the correct reading of "no
        analyst answered", and the alternative -- substituting a neutral 50 --
        would be inventing the very reading we are missing.
        """
        answered = answered_reports(analyst_reports)
        if not answered:
            if analyst_reports:
                logger.warning("[%s] All %d analyst reports are fallbacks -- "
                               "ai_score forced to 0.0 (no analyst answered).",
                               symbol, len(analyst_reports))
            return 0.0
        return sum(r.score for r in answered) / len(answered)

    @staticmethod
    def _select_nearest_unmitigated_zone(
        zones: List[Dict[str, Any]],
        zone_keyword: str,
        cur_price: float,
        bias: str,
        is_fvg: bool,
    ) -> Optional[float]:
        """Select the nearest unmitigated FVG or OB on the actionable side of market price."""
        candidates: List[Tuple[float, float]] = []
        for z in zones or []:
            if not isinstance(z, dict) or z.get("mitigated", False):
                continue
            z_type = str(z.get("type", "")).upper()
            if zone_keyword not in z_type:
                continue
            if is_fvg:
                top = float(z.get("top", 0.0) or 0.0)
                bot = float(z.get("bottom", 0.0) or 0.0)
                if not (top > bot > 0.0):
                    continue
                if bias == "SELL" and top <= cur_price:
                    continue
                if bias == "BUY" and bot >= cur_price:
                    continue
                # Weight 65% toward the proximal edge so bounces at front of gap still fill
                target = (bot * 0.65 + top * 0.35) if bias == "SELL" else (top * 0.65 + bot * 0.35)
            else:
                low_px = float(z.get("low", 0.0) or 0.0)
                high_px = float(z.get("high", 0.0) or 0.0)
                if bias == "SELL":
                    if low_px <= cur_price:
                        continue
                    target = low_px
                else:
                    if high_px <= 0.0 or high_px >= cur_price:
                        continue
                    target = high_px
            candidates.append((abs(target - cur_price), target))

        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0])
        return candidates[0][1]

    def _apply_limit_entry_geometry(
        self,
        context: MarketContext,
        bias: str,
        style_str: str,
        cur_mkt_price: float,
        entry_price: float,
        sl_price: float,
        tp_price: float,
        risk_dist: float,
        tp_dist: float,
        atr_val: float,
        spread_dist: float,
        pip_size: float,
        digits: int,
        tp1_price: Optional[float],
        tp2_price: Optional[float],
        tp3_price: Optional[float],
        first_target_price: Optional[float],
        use_structure_target: bool = True,
    ):
        """Compute spread-compensated, front-run-buffered LIMIT entry and clamp SL/TP uniformly."""
        sym_name = str(getattr(context, "symbol", "") or "").upper()
        is_sell = bias == "SELL"
        ob_list = getattr(context.structure, "order_blocks", []) or []
        fvg_list = getattr(context.structure, "fair_value_gaps", []) or []

        if use_structure_target:
            zone_kw = "BEAR" if is_sell else "BULL"
            fvg_target = self._select_nearest_unmitigated_zone(fvg_list, zone_kw, cur_mkt_price, bias, is_fvg=True)
            ob_target = self._select_nearest_unmitigated_zone(ob_list, zone_kw, cur_mkt_price, bias, is_fvg=False)
            eq_px = float(getattr(context.structure, "equilibrium_price", 0.0) or 0.0)
            eq_valid = (eq_px > cur_mkt_price) if is_sell else (0.0 < eq_px < cur_mkt_price)

            if fvg_target is not None:
                raw_entry = fvg_target
            elif ob_target is not None:
                raw_entry = ob_target
            elif eq_valid:
                raw_entry = eq_px
            else:
                offset = 0.30 * atr_val
                raw_entry = (cur_mkt_price + offset) if is_sell else (cur_mkt_price - offset)
        else:
            raw_entry = entry_price

        # Front-run buffer eliminates 1-2 pip misses; BUY_LIMIT adds full Ask spread on top of Bid chart level
        front_run = min(max(spread_dist * 0.75, pip_size * 2.0), atr_val * 0.12)
        rest_min_gap = max(pip_size * 0.5, spread_dist * 0.25)
        if is_sell:
            adj_entry = raw_entry - front_run
            adj_entry = max(adj_entry, cur_mkt_price + spread_dist + rest_min_gap)
        else:
            adj_entry = raw_entry + spread_dist + front_run
            adj_entry = min(adj_entry, cur_mkt_price - rest_min_gap)

        is_crypto_sym = any(c in sym_name for c in ("BTC", "ETH", "SOL", "CRYPTO"))
        is_gold_sym = any(g in sym_name for g in ("GOLD", "XAU"))
        is_index_sym = any(idx in sym_name for idx in ("US30", "NAS", "SPX", "GER", "JP225"))
        is_prime_sess = bool(getattr(getattr(context, "session", None), "is_prime_session", True))
        is_off_hours_fx = (not is_prime_sess) and (not is_crypto_sym) and (not is_gold_sym) and (not is_index_sym)

        # Style- and session-calibrated pullback distance clamp
        if "SCALP" in style_str:
            _atr_mult = 0.25 if is_off_hours_fx else 0.40
            _min_pip_floor = 2.5 if is_off_hours_fx else 8.0
            max_pullback_dist = min(_atr_mult * atr_val, cur_mkt_price * 0.004)
        elif "DAY" in style_str:
            _atr_mult = 0.40 if is_off_hours_fx else 0.80
            _min_pip_floor = 3.5 if is_off_hours_fx else 8.0
            max_pullback_dist = min(_atr_mult * atr_val, cur_mkt_price * 0.015)
        else:
            _min_pip_floor = 8.0
            max_pullback_dist = min(1.25 * atr_val, cur_mkt_price * 0.030)
        max_pullback_dist = max(max_pullback_dist, spread_dist * 2.5, float(pip_size) * _min_pip_floor)

        if is_sell:
            entry_price = round(min(adj_entry, cur_mkt_price + max_pullback_dist), digits)
        else:
            entry_price = round(max(adj_entry, cur_mkt_price - max_pullback_dist), digits)
        if is_crypto_sym:
            max_tp_pct = 0.20 if "SWING" in style_str else (0.10 if "DAY" in style_str else 0.05)
        elif is_gold_sym:
            max_tp_pct = 0.05 if "SWING" in style_str else (0.025 if "DAY" in style_str else 0.01)
        elif is_index_sym:
            max_tp_pct = 0.06 if "SWING" in style_str else (0.03 if "DAY" in style_str else 0.01)
        else:
            max_tp_pct = 0.035 if "SWING" in style_str else (0.018 if "DAY" in style_str else 0.008)

        max_tp_dist = round(entry_price * max_tp_pct, digits)
        tp_dist = min(tp_dist, max_tp_dist)
        entry_delta = entry_price - getattr(context, "current_price", entry_price)

        if is_sell:
            min_tp_floor = max(pip_size * 10, round(entry_price * (1.0 - max_tp_pct), digits))
            sl_price = round(entry_price + risk_dist, digits)
            tp_price = round(entry_price - tp_dist, digits)
            if tp_price <= min_tp_floor or tp_price >= entry_price:
                tp_price = round(max(min_tp_floor, entry_price * 0.80), digits)
            if tp1_price is not None:
                tp1_price = round(tp1_price + entry_delta, digits)
                if tp1_price <= min_tp_floor or tp1_price >= entry_price:
                    tp1_price = round(max(min_tp_floor, entry_price * 0.90), digits)
            if tp2_price is not None:
                tp2_price = round(tp2_price + entry_delta, digits)
                if tp2_price <= min_tp_floor or tp2_price >= entry_price:
                    tp2_price = round(max(min_tp_floor, entry_price * 0.80), digits)
            if tp3_price is not None:
                tp3_price = round(tp3_price + entry_delta, digits)
                if tp3_price <= min_tp_floor or tp3_price >= entry_price:
                    tp3_price = round(max(min_tp_floor, entry_price * 0.70), digits)
            if first_target_price is not None:
                first_target_price = round(first_target_price + entry_delta, digits)
                if first_target_price <= min_tp_floor or first_target_price >= entry_price:
                    first_target_price = round(max(min_tp_floor, entry_price * 0.90), digits)
        else:
            max_tp_ceiling = round(entry_price * (1.0 + max_tp_pct), digits)
            sl_price = round(entry_price - risk_dist, digits)
            tp_price = round(entry_price + tp_dist, digits)
            if tp_price >= max_tp_ceiling or tp_price <= entry_price:
                tp_price = round(min(max_tp_ceiling, entry_price * 1.20), digits)
            if tp1_price is not None:
                tp1_price = round(tp1_price + entry_delta, digits)
                if tp1_price >= max_tp_ceiling or tp1_price <= entry_price:
                    tp1_price = round(min(max_tp_ceiling, entry_price * 1.10), digits)
            if tp2_price is not None:
                tp2_price = round(tp2_price + entry_delta, digits)
                if tp2_price >= max_tp_ceiling or tp2_price <= entry_price:
                    tp2_price = round(min(max_tp_ceiling, entry_price * 1.20), digits)
            if tp3_price is not None:
                tp3_price = round(tp3_price + entry_delta, digits)
                if tp3_price >= max_tp_ceiling or tp3_price <= entry_price:
                    tp3_price = round(min(max_tp_ceiling, entry_price * 1.30), digits)
            if first_target_price is not None:
                first_target_price = round(first_target_price + entry_delta, digits)
                if first_target_price >= max_tp_ceiling or first_target_price <= entry_price:
                    first_target_price = round(min(max_tp_ceiling, entry_price * 1.10), digits)

        return (
            entry_price,
            sl_price,
            tp_price,
            abs(tp_price - entry_price),
            tp1_price,
            tp2_price,
            tp3_price,
            first_target_price,
        )

    def evaluate(
        self,
        context: MarketContext,
        regime: RegimeOutput,
        analyst_reports: Dict[str, AnalystReport],
        devil_report: DevilAdvocateReport,
        account_balance: float = 10000.0,
        risk_per_trade_pct: float = 0.5,
        current_drawdown_pct: float = 0.0,
        mtf_data=None,
        recent_candles: Optional[List[Dict[str, Any]]] = None,
        trade_style: str = "SWING"
    ) -> DecisionObject:
        style = trade_style or getattr(context, "trade_style", "SWING") or "SWING"
        levels_res = self._compute_bias_and_levels(
            context, regime, analyst_reports, trade_style=style,
            account_balance=account_balance,
            risk_per_trade_pct=risk_per_trade_pct,
            mtf_data=mtf_data,
        )
        (
            tentative_bias, entry_price, sl_price, tp_price,
            risk_dist, rr_ratio, first_target_price, first_target_volume_pct
        ) = levels_res
        tp1_price = getattr(levels_res, "tp1_price", first_target_price)
        tp2_price = getattr(levels_res, "tp2_price", tp_price)
        tp3_price = getattr(levels_res, "tp3_price", None)
        as_limit_price = getattr(levels_res, "as_limit_price", None)

        # §B-5: Devil's Advocate Threat Feedback Adjustment
        threat_lvl = getattr(devil_report, "threat_price_level", None) if devil_report else None
        if threat_lvl is not None and isinstance(threat_lvl, (int, float)) and threat_lvl > 0:
            spec = resolve_symbol(context.symbol)
            atr_val = context.volatility.atr if context.volatility.atr > 0 else (entry_price * 0.005)
            min_target_rr_tuck = 1.40
            if tentative_bias == "BUY" and entry_price < threat_lvl < tp_price:
                adjusted_tp = round(threat_lvl - (atr_val * 0.1), spec.digits)
                tuck_r = (adjusted_tp - entry_price) / (risk_dist + 1e-9)
                if tuck_r >= min_target_rr_tuck:
                    logger.info(f"[{context.symbol}] Devil's Advocate threat level {threat_lvl} detected ahead of TP! Tucking TP: {tp_price} -> {adjusted_tp} ({tuck_r:.2f}R)")
                    tp_price = adjusted_tp
                    tp2_price = adjusted_tp
                    tp_dist = tp_price - entry_price
                    rr_ratio = round(tp_dist / (risk_dist + 1e-9), 2)
                else:
                    logger.debug(f"[{context.symbol}] Devil's threat level {threat_lvl} gives {tuck_r:.2f}R < {min_target_rr_tuck}:1. Maintaining structural TP {tp_price}.")
            elif tentative_bias == "SELL" and tp_price < threat_lvl < entry_price:
                adjusted_tp = round(threat_lvl + (atr_val * 0.1), spec.digits)
                tuck_r = (entry_price - adjusted_tp) / (risk_dist + 1e-9)
                if tuck_r >= min_target_rr_tuck:
                    logger.info(f"[{context.symbol}] Devil's Advocate threat level {threat_lvl} detected ahead of TP! Tucking TP: {tp_price} -> {adjusted_tp} ({tuck_r:.2f}R)")
                    tp_price = adjusted_tp
                    tp2_price = adjusted_tp
                    tp_dist = entry_price - tp_price
                    rr_ratio = round(tp_dist / (risk_dist + 1e-9), 2)
                else:
                    logger.debug(f"[{context.symbol}] Devil's threat level {threat_lvl} gives {tuck_r:.2f}R < {min_target_rr_tuck}:1. Maintaining structural TP {tp_price}.")



        strategy_probs = self.strategy_selector.select_strategy_probabilities(
            regime, context=context, account_equity=account_balance, style=style
        )
        best_strategy = max(strategy_probs.items(), key=lambda x: x[1])[0]

        ai_score = self._blended_ai_score(analyst_reports, context.symbol)

        of_res = {"signal": "NEUTRAL", "strength": 0.0, "institutional_activity": False}
        if mtf_data and "primary" in mtf_data and not mtf_data["primary"].empty:
            m_depth = mtf_data.get("market_depth") if isinstance(mtf_data, dict) else None
            of_res = self.order_flow.analyze_order_flow(mtf_data["primary"], market_depth=m_depth)
            try:
                context.order_flow = of_res
            except Exception:
                pass
            
            if of_res["institutional_activity"] and of_res["signal"] == tentative_bias:
                ai_score = min(100.0, ai_score + (of_res["strength"] * 10.0))
                logger.debug(f"[{context.symbol}] Institutional Order Flow aligns with {tentative_bias}! Boosting AI score to {ai_score:.1f}")
            elif of_res["institutional_activity"] and of_res["signal"] != "NEUTRAL":
                ai_score = max(0.0, ai_score - (of_res["strength"] * 10.0))
                logger.debug(f"[{context.symbol}] Institutional Order Flow opposes {tentative_bias}! Penalizing AI score to {ai_score:.1f}")

        # Metals Smart Money Technique (SMT) Divergence Confluence
        metals_smt = getattr(context, "metals_smt", {}) if hasattr(context, "metals_smt") else {}
        is_metal_sym_check = any(k in str(context.symbol).upper() for k in ["XAU", "GOLD", "XAG", "SILVER"])
        if is_metal_sym_check and isinstance(metals_smt, dict) and metals_smt.get("smt_active"):
            smt_type = metals_smt.get("smt_type", "NONE")
            if (tentative_bias == "BUY" and smt_type == "BULLISH_SMT") or (tentative_bias == "SELL" and smt_type == "BEARISH_SMT"):
                ai_score = min(100.0, ai_score + float(metals_smt.get("score_bonus", 15.0)))
                logger.debug(f"[{context.symbol}] Institutional Metals SMT Divergence ALIGNS with {tentative_bias}! (+{metals_smt.get('score_bonus', 15.0)} AI boost)")
            elif (tentative_bias == "BUY" and smt_type == "BEARISH_SMT") or (tentative_bias == "SELL" and smt_type == "BULLISH_SMT"):
                ai_score = max(0.0, ai_score - 20.0)
                logger.debug(f"[{context.symbol}] Institutional Metals SMT Divergence OPPOSES {tentative_bias}! (-20.0 AI penalty)")  # ~5k/day at WARNING hid real warnings

        # AI10: `raw_prob` is the pre-calibration hypothesis probability — the value
        # `calibrator.calibrate_probability()` was actually applied to. It is carried out
        # here so it can be persisted and later used to REFIT the curve. The refit must
        # never bin on `model_confidence`: that number is this pipeline's own downstream
        # output (blended with the ML predictor, then boosted and penalised through
        # lines below), so fitting on it is fitting on the calibrator's own output.
        (final_win_p, loss_p, ev, hypotheses, calibrated_win_p,
         honest_base_rate, raw_prob, prob_layer) = self._compute_blended_probability(
            context, regime, analyst_reports, devil_report, tentative_bias, rr_ratio, risk_dist, account_balance, risk_per_trade_pct
        )
        
        (pattern_memory, calibrated_win_p, final_win_p, ai_score,
         is_micro_mode, _dissection_score, _dissection_tier,
         _master_score, _master_tier, t_style, _min_confluence,
         master_confluence_valid) = self._phase_probability_adjustments(
            regime, context, calibrated_win_p, final_win_p, ai_score, style, account_balance, tentative_bias,
            of_res, rr_ratio, ev, mtf_data
        )


        (_risk_dollars, _spread_cost, _slippage, is_gold_asset, _ev_rr,
         strategy_triggered, best_strategy, final_win_p, loss_p, ev,
         ev_dollars) = self._phase_select_strategy_by_ev(
            strategy_probs, regime, context, t_style, account_balance, risk_per_trade_pct, risk_dist,
            rr_ratio, final_win_p, style, is_micro_mode
        )

        (trend_score_val, quality_gate, mkt_status, is_mkt_open,
         gate_passed, failing_reasons, meta_label_prob, softened_gates,
         gate_policy_decision, calibrated_win_p, scalp_res, sl_price,
         risk_dist, tp1_price, tp2_price, tp3_price, tp_price, rr_ratio) = self._phase_post_selection_gates(
            context, tentative_bias, best_strategy, account_balance, risk_per_trade_pct, regime,
            devil_report, ai_score, rr_ratio, ev, final_win_p, current_drawdown_pct, calibrated_win_p,
            risk_dist, of_res, strategy_triggered, style, ev_dollars, honest_base_rate,
            master_confluence_valid, _master_score, _min_confluence, recent_candles, entry_price, mtf_data,
            sl_price, tp1_price, tp3_price, tp_price, tp2_price
        )
        # With the consistent gates on, a setup that passed carries the gate's own probability and EV
        # downstream (arbiter, confidence floors, risk engine): one number, not the skill-less model's.
        from jarvis.config.settings import consistent_passed
        _cg = getattr(quality_gate, "consistent", None) or {}
        if consistent_passed(quality_gate):
            calibrated_win_p = final_win_p = float(_cg["p_used"])
            loss_p = round(1.0 - final_win_p, 2)
            ev = round(float(_cg["ev_r"]), 2)
            ev_dollars = round(ev * _risk_dollars, 2)

        (decision_action, waiting_reasons, rejection_reasons, bull_case,
         bear_case, probabilities) = self._phase_decision_and_reasons(
            is_mkt_open, gate_passed, tentative_bias, scalp_res, failing_reasons, quality_gate,
            gate_policy_decision, softened_gates, mkt_status, calibrated_win_p, context, rr_ratio, ai_score,
            ev, ev_dollars, regime, devil_report, analyst_reports, loss_p, hypotheses
        )

        (tp_dist, runner_trail_distance_atr, order_type_decision,
         entry_price, sl_price, tp_price, tp1_price, tp2_price,
         tp3_price, first_target_price, gate_passed,
         gate_policy_decision, decision_action, risk_dist, rr_ratio,
         ev, ev_dollars) = self._phase_order_type_and_geometry(
            tp_price, entry_price, context, best_strategy, tentative_bias, trend_score_val, is_gold_asset,
            style, sl_price, tp1_price, tp2_price, tp3_price, first_target_price, risk_dist, is_micro_mode,
            regime, gate_passed, gate_policy_decision, decision_action, rejection_reasons, failing_reasons,
            threat_lvl, _ev_rr, strategy_triggered, _spread_cost, _slippage, _risk_dollars, ev, final_win_p,
            ev_dollars
        )
        # The order-type step can still refuse (too late for the limit, a level in the way, final
        # R:R). Publish those reasons too, or the journal shows a refusal with no cause.
        quality_gate.failing_reasons = list(dict.fromkeys(failing_reasons))
        quality_gate.passed = quality_gate.effective_passed = bool(gate_passed)

        return DecisionObject(
            symbol=context.symbol,
            timestamp=datetime.now(timezone.utc),
            regime=regime,
            bias=tentative_bias,
            probabilities=probabilities,
            strategy=best_strategy,
            trade_style=style,
            order_type=order_type_decision,
            entry_price=entry_price,
            stop_loss=sl_price,
            take_profit=tp_price,
            tp1_price=tp1_price,
            tp2_price=tp2_price,
            tp3_price=tp3_price,
            as_limit_price=as_limit_price,
            fallback_rung=getattr(self, "current_fallback_rung", "RUN"),
            first_target_price=first_target_price,
            first_target_volume_pct=first_target_volume_pct,
            runner_trail_distance_atr=runner_trail_distance_atr,
            sl_distance=risk_dist,
            tp_distance=tp_dist,
            risk_reward_ratio=rr_ratio,
            calculated_risk_percent=round(risk_per_trade_pct * devil_report.invalidation_risk_coefficient, 2),
            expected_value=ev,
            expected_value_dollars=ev_dollars,
            model_confidence=calibrated_win_p,
            raw_win_prob=round(float(raw_prob), 4),
            probability_layer=prob_layer,
            ai_score=round(float(ai_score), 1),
            adversarial_penalty=devil_report.penalty_score,
            invalidation_levels=hypotheses.invalidation_criteria,
            bull_case=bull_case[:4],
            bear_case=bear_case[:4],
            risk_factors=devil_report.threats_detected[:4],
            quality_gate=quality_gate,
            waiting_reasons=waiting_reasons,
            rejection_reasons=rejection_reasons,
            decision=decision_action,
            honest_base_rate=(honest_base_rate.as_dict() if honest_base_rate is not None else None),
            execution_authorized=gate_passed,
            context=context,
            pattern_sample_size=pattern_memory.get("sample_size", 0) if "pattern_memory" in locals() and pattern_memory else 0,
            meta_label_prob=meta_label_prob,
            gate_policy_decision=gate_policy_decision,
            dissection_score=locals().get("_dissection_score", 0.0),
            dissection_tier=locals().get("_dissection_tier", "UNKNOWN"),
            master_confluence_score=locals().get("_master_score", 0.0),
            master_confluence_tier=locals().get("_master_tier", "UNKNOWN")
        )

    def _phase_probability_adjustments(
        self, regime, context, calibrated_win_p, final_win_p, ai_score, style, account_balance,
        tentative_bias, of_res, rr_ratio, ev, mtf_data
    ):
        """Steps 1-4.8: win-probability adjustments (memory, news, MTF, flow, confluence, FVG/OB)."""
        # 1. Apply Empirical Trade Pattern Memory Feedback (B1-WIRING)
        regime_str = regime.primary_regime.value if regime and hasattr(regime, "primary_regime") else "GLOBAL"
        session_str = context.session.current_session if context.session else "UNKNOWN"
        is_prime = context.session.is_prime_session if context.session else True
        pattern_memory = self.self_learning.get_pattern_win_rate_and_ev(
            symbol=context.symbol,
            regime=regime_str,
            session_name=session_str,
            is_prime=is_prime
        )
        if pattern_memory.get("sample_size", 0) >= 3:
            p_mult = pattern_memory.get("conviction_multiplier", 1.0)
            win_p_floor = 0.50 if ai_score >= 68.0 else 0.35
            # Reduce-only: the floor bounds how far a penalty can cut, it never lifts a low win-p.
            calibrated_win_p = min(calibrated_win_p, max(win_p_floor, calibrated_win_p * p_mult))
            final_win_p = min(final_win_p, max(win_p_floor, final_win_p * p_mult))
            if pattern_memory.get("empirical_edge"):
                ai_score = min(100.0, ai_score + 5.0)
                logger.info(f"[{context.symbol}] Empirical pattern edge: WinRate={pattern_memory['win_rate']*100:.0f}%, EV={pattern_memory['avg_ev']:.2f}")

        # 2. Apply Post-News Stop-Hunt Liquidity Sweep Reaction (B5-WIRING)
        # Backtests have no point-in-time calendar: this compared TODAY's releases
        # with the wall clock, so a historical bar got a boost if a real event had
        # just happened when the backtest ran (non-deterministic + look-ahead).
        from jarvis.config.runtime import is_offline
        news_reaction = {} if is_offline() else GLOBAL_NEWS_ENGINE.evaluate_post_news_sweep_reaction(
            symbol=context.symbol,
            sweep_detected=context.liquidity.sweep_detected,
            sweep_type=context.liquidity.sweep_type,
            sweep_magnitude_pips=context.liquidity.sweep_magnitude,
            sweep_age_minutes=_sweep_age_minutes(context, style),
        )
        is_micro_mode = is_micro_account(account_balance)
        if news_reaction.get("news_reversal_setup"):
            rev_bias = news_reaction.get("reversal_bias")
            if rev_bias == tentative_bias:
                c_boost = news_reaction.get("conviction_boost", 0.0)
                calibrated_win_p = _bounded_bayesian_probability_update(calibrated_win_p, c_boost, style, is_micro_mode)
                final_win_p = _bounded_bayesian_probability_update(final_win_p, c_boost, style, is_micro_mode)
                ai_score = min(100.0, ai_score + 8.0)
                logger.info(f"[{context.symbol}] Post-news sweep reversal aligns with {tentative_bias}: {news_reaction.get('reason')}")
            else:
                ai_score = max(0.0, ai_score - 10.0)
                logger.warning(f"[{context.symbol}] Post-news sweep reversal opposing {tentative_bias} (favors {rev_bias})! Penalizing AI score to {ai_score:.1f}")

        # 3. Apply Multi-Timeframe Top-Down Confluence Score (B7-WIRING)
        mtf_score = getattr(context, "mtf_confluence_score", 0.0)
        if tentative_bias == "BUY":
            if mtf_score >= 30.0:
                ai_score = min(100.0, ai_score + (mtf_score / 20.0))
            elif mtf_score <= -30.0:
                ai_score = max(0.0, ai_score - (abs(mtf_score) / 10.0))
        elif tentative_bias == "SELL":
            if mtf_score <= -30.0:
                ai_score = min(100.0, ai_score + (abs(mtf_score) / 20.0))
            elif mtf_score >= 30.0:
                ai_score = max(0.0, ai_score - (mtf_score / 10.0))

        # 3.5. Apply Order Flow Volume Delta Score (E1-WIRING)
        of_data = getattr(context, "order_flow", {})
        delta_score = float(of_data.get("delta_score", 0.0)) if isinstance(of_data, dict) else 0.0
        if tentative_bias == "BUY":
            if delta_score >= 35.0:
                ai_score = min(100.0, ai_score + 5.0)
            elif delta_score <= -35.0:
                ai_score = max(0.0, ai_score - 8.0)
        elif tentative_bias == "SELL":
            if delta_score <= -35.0:
                ai_score = min(100.0, ai_score + 5.0)
            elif delta_score >= 35.0:
                ai_score = max(0.0, ai_score - 8.0)

        # 4. Standard Regime Multiplier
        if regime:
            sl_multiplier = self.self_learning.get_regime_multiplier(regime_str)
            if sl_multiplier != 1.0:
                win_p_floor = 0.50 if ai_score >= 68.0 else 0.35
                p_ceil = 0.65 if ("SCALP" in str(style).upper() or is_micro_mode) else 0.72
                calibrated_win_p = min(calibrated_win_p, p_ceil, max(win_p_floor, calibrated_win_p * sl_multiplier))
                final_win_p = min(final_win_p, p_ceil, max(win_p_floor, final_win_p * sl_multiplier))

        is_fx = _is_forex(context.symbol)

        # 4.5 High-Confluence Bonus — boost win prob when multiple independent signals align
        confluence_count = 0
        if context.structure.bos:
            confluence_count += 1
        if context.liquidity.sweep_detected:
            confluence_count += 1
        if abs(getattr(context.momentum, "trend_score", 0)) >= 20:
            confluence_count += 1
        if abs(mtf_score) >= 30:
            confluence_count += 1
        if of_res.get("institutional_activity"):
            confluence_count += 1
        if confluence_count >= 3:
            bonus = 0.035 + (0.015 * min(2, confluence_count - 3))  # 0.035 for 3, 0.050 for 4-5
            calibrated_win_p = _bounded_bayesian_probability_update(calibrated_win_p, bonus, style, is_micro_mode)
            final_win_p = _bounded_bayesian_probability_update(final_win_p, bonus, style, is_micro_mode)
            ai_score = min(100.0, ai_score + (confluence_count * 2.0))
            logger.debug(f"[{context.symbol}] High confluence ({confluence_count}/5) bonus +{bonus:.3f} win prob")

        # Targeted extra boost for all symbols when 4+ confluence
        if confluence_count >= 4:
            extra_boost = 0.020 if is_fx else 0.015
            calibrated_win_p = _bounded_bayesian_probability_update(calibrated_win_p, extra_boost, style, is_micro_mode)
            final_win_p = _bounded_bayesian_probability_update(final_win_p, extra_boost, style, is_micro_mode)

        # Symbol-specific optimizations for 75% win rate target
        sym_upper = context.symbol.upper()

        if "EUR" in sym_upper or "GBP" in sym_upper:
            if is_prime:
                calibrated_win_p = _bounded_bayesian_probability_update(calibrated_win_p, 0.03, style, is_micro_mode)
                final_win_p = _bounded_bayesian_probability_update(final_win_p, 0.03, style, is_micro_mode)
        elif "USDJPY" in sym_upper:
            adx_val = getattr(context.momentum, "adx", 20.0) if hasattr(context, "momentum") else 20.0
            if adx_val >= 25:
                calibrated_win_p = _bounded_bayesian_probability_update(calibrated_win_p, 0.04, style, is_micro_mode)
                final_win_p = _bounded_bayesian_probability_update(final_win_p, 0.04, style, is_micro_mode)
        elif "BTC" in sym_upper or "ETH" in sym_upper:
            if regime.primary_regime in (MarketRegime.RANGE, MarketRegime.COMPRESSION):
                calibrated_win_p = _bounded_bayesian_probability_update(calibrated_win_p, 0.05, style, is_micro_mode)
                final_win_p = _bounded_bayesian_probability_update(final_win_p, 0.05, style, is_micro_mode)

        # 4.6 AI Dissection — 7-pillar real-time confluence scoring
        _dissection = self.ai_dissector.dissect(context, regime, rr_ratio, ev, ai_score, calibrated_win_p)
        _dissection_score = _dissection["dissection_score"]
        _dissection_tier = _dissection["tier"]
        _dissection_boost = float(_dissection.get("prob_boost", 0.0))
        if _dissection_boost > 0:
            calibrated_win_p = _bounded_bayesian_probability_update(calibrated_win_p, _dissection_boost, style, is_micro_mode)
            final_win_p = _bounded_bayesian_probability_update(final_win_p, _dissection_boost, style, is_micro_mode)
        if _dissection_score >= 70:
            logger.debug(f"[{context.symbol}] AI Dissection HIGH {_dissection_score:.1f} tier={_dissection_tier} boost +{_dissection_boost:.3f}")

        # 4.7 Master Confluence — proven stacks from trading masters (Wyckoff+ICT+VCP+Triple)
        _master = self.master_confluence.score(context, regime, rr_ratio, ai_score, mtf_data)
        _master_score = _master["total"]
        _master_tier = _master["tier"]
        _master_boost = float(_master.get("prob_boost", 0.0))
        if _master_boost > 0:
            calibrated_win_p = _bounded_bayesian_probability_update(calibrated_win_p, _master_boost, style, is_micro_mode)
            final_win_p = _bounded_bayesian_probability_update(final_win_p, _master_boost, style, is_micro_mode)
        
        # HARD GATE: Horizon-Adaptive Master Confluence Threshold
        is_crypto = "BTC" in context.symbol.upper() or "ETH" in context.symbol.upper() or "SOL" in context.symbol.upper()
        t_style = (getattr(context, "trade_style", None) or getattr(context, "style", "SWING") or "SWING").upper()
        if "SCALP" in t_style:
            _min_confluence = 18
        elif any(x in t_style for x in ("DAY", "INTRADAY")):
            _min_confluence = 20
        elif _is_forex(context.symbol):
            _min_confluence = 20
        elif is_crypto:
            _min_confluence = 24
        else:
            _min_confluence = 22

        if (rr_ratio >= 2.0 and ev > 0) or is_micro_mode:
            _min_confluence = max(18, _min_confluence - 4)

        master_confluence_valid = _master_score >= _min_confluence
        
        if _master_tier in ("ELITE", "HIGH"):
            logger.debug(f"[{context.symbol}] Master Confluence {_master_tier} {_master_score}/100 boost +{_master_boost:.3f} {_master['breakdown']}")

        # 4.8 ICT FVG & Order Block Imbalance Analysis
        if mtf_data and "primary" in mtf_data and not mtf_data["primary"].empty:
            try:
                _fvg_res = self.fvg_engine.analyze(mtf_data["primary"])
                if _fvg_res:
                    _in_bull_fvg = _fvg_res.get("price_in_bullish_fvg", False)
                    _in_bear_fvg = _fvg_res.get("price_in_bearish_fvg", False)
                    _in_bull_ob = _fvg_res.get("price_in_bullish_ob", False)
                    _in_bear_ob = _fvg_res.get("price_in_bearish_ob", False)
                    _fvg_ob_conf = _fvg_res.get("fvg_ob_confluence", False)
                    _ote = _fvg_res.get("ote_zone", {})
                    _in_ote = _ote.get("is_price_in_ote", False)
                    _ote_dir = _ote.get("direction", "")
                    
                    _fvg_boost = 0.0
                    if tentative_bias == "BUY":
                        if _in_bull_fvg or _in_bull_ob:
                            _fvg_boost += 0.04
                            ai_score = min(100.0, ai_score + 6.0)
                        elif _in_bear_fvg or _in_bear_ob:
                            # Sitting inside opposing bearish supply gap is an obstacle!
                            ai_score = max(0.0, ai_score - 8.0)

                        if _fvg_ob_conf and _in_bull_fvg:
                            _fvg_boost += 0.06
                            ai_score = min(100.0, ai_score + 8.0)

                        if _in_ote and _ote_dir == "BULLISH":
                            _fvg_boost += 0.04
                            ai_score = min(100.0, ai_score + 5.0)

                    elif tentative_bias == "SELL":
                        if _in_bear_fvg or _in_bear_ob:
                            _fvg_boost += 0.04
                            ai_score = min(100.0, ai_score + 6.0)
                        elif _in_bull_fvg or _in_bull_ob:
                            # Sitting inside opposing bullish demand gap is an obstacle!
                            ai_score = max(0.0, ai_score - 8.0)

                        if _fvg_ob_conf and _in_bear_fvg:
                            _fvg_boost += 0.06
                            ai_score = min(100.0, ai_score + 8.0)

                        if _in_ote and _ote_dir == "BEARISH":
                            _fvg_boost += 0.04
                            ai_score = min(100.0, ai_score + 5.0)

                    if _fvg_boost > 0:
                        calibrated_win_p = _bounded_bayesian_probability_update(calibrated_win_p, _fvg_boost, style, is_micro_mode)
                        final_win_p = _bounded_bayesian_probability_update(final_win_p, _fvg_boost, style, is_micro_mode)
                        logger.info(f"[{context.symbol}] ICT FVG/OB Confluence boost +{_fvg_boost:.3f} (bias={tentative_bias}, ote={_in_ote}, fvg_ob_conf={_fvg_ob_conf})")
            except Exception as e:
                logger.warning(f"[{context.symbol}] FVG analysis error: {e}")
        return (
            pattern_memory, calibrated_win_p, final_win_p, ai_score, is_micro_mode, _dissection_score,
            _dissection_tier, _master_score, _master_tier, t_style, _min_confluence, master_confluence_valid
        )

    def _phase_select_strategy_by_ev(
        self, strategy_probs, regime, context, t_style, account_balance, risk_per_trade_pct, risk_dist,
        rr_ratio, final_win_p, style, is_micro_mode
    ):
        """Step 5: pick the candidate strategy with the best fitness / EV."""
        # =========================================================================
        # 5. DYNAMIC STRATEGY SELECTION BY EXPECTED VALUE (EV) & SETUP QUALITY
        # Regime -> Asset Class -> Strategy Candidates -> Setup Quality -> Expected Value -> Risk
        # =========================================================================
        candidate_strategies = [s for s, w in strategy_probs.items() if w > 0]
        if not candidate_strategies:
            candidate_strategies = ["TREND_FOLLOWING"]

        # Phase 3: Add BEAR_MARKET_SHORT strategy for indices in TREND_BEAR regime
        regime_bear = regime.primary_regime in (MarketRegime.TREND_BEAR, MarketRegime.STRONG_TREND_BEAR)
        regime_range = regime.primary_regime in (MarketRegime.RANGE, MarketRegime.CONSOLIDATION, MarketRegime.COMPRESSION)
        regime_trend = regime.primary_regime in (MarketRegime.TREND_BULL, MarketRegime.TREND_BEAR, MarketRegime.STRONG_TREND_BULL, MarketRegime.STRONG_TREND_BEAR)

        # Define is_index_asset locally for this section
        is_index_asset = any(k in context.symbol.upper() for k in ["US500", "NAS100", "US30", "SPX", "NDX", "DJ30", "DJI", "DOW", "GER40", "UK100"])

        if regime_bear:
            # Add BEAR_MARKET_SHORT for indices in bear markets
            if "BEAR_MARKET_SHORT" not in candidate_strategies:
                candidate_strategies.append("BEAR_MARKET_SHORT")
        elif is_index_asset and regime_range:
            # In range, prefer RANGE_MEAN_REVERSION for indices
            if "RANGE_MEAN_REVERSION" not in candidate_strategies:
                candidate_strategies.append("RANGE_MEAN_REVERSION")

        # Regime-based strategy filtering (Phase 3), plus the operator switches.
        from jarvis.config.settings import SETTINGS
        candidate_strategies = _filter_candidates(
            candidate_strategies, regime_range, regime_trend,
            list(getattr(SETTINGS.trading, "disabled_strategies", None) or [])
            + (list(getattr(SETTINGS.trading, "scalp_disabled_strategies", None) or []) if "SCALP" in t_style else []),
            bool(getattr(SETTINGS.trading, "stand_down_when_no_candidate", False)),
        )

        strategy_evaluations: Dict[str, Dict[str, Any]] = {}
        _risk_dollars = max(0.50, account_balance * (risk_per_trade_pct / 100.0))
        _spec = resolve_symbol(context.symbol)
        # Costs in R (lot-free), then in dollars at the planned risk for the journal.
        _spread_cost = (context.volatility.current_spread_pips * _spec.pip_size / max(risk_dist, 1e-9)) * _risk_dollars
        _slippage = (context.volatility.atr * 0.02 / max(risk_dist, 1e-9)) * _risk_dollars

        is_gold_asset = any(k in context.symbol.upper() for k in ["XAU", "GOLD"])
        is_oil_asset = any(k in context.symbol.upper() for k in ["WTI", "OIL", "CRUDE"])
        # EV is judged on the R:R the order will actually carry: dispatch rewrites the TP to the
        # symbol's live target when one is set (execution_engine), else the levels' own R:R.
        # Per-strategy RR floors (2.0-2.5R) used to inflate EV past the arbiter's 0.40 bar.
        _ev_rr = _live_rr_for_ev(context.symbol, rr_ratio)

        for strat in candidate_strategies:
            strat_weight = strategy_probs.get(strat, 0.0)
            strat_p = final_win_p
            strat_rr = _ev_rr

            # Prerequisite trigger validation across ALL assets:
            # A reversal strategy requires actual structural or liquidity trigger evidence
            if strat == "CHOCH_STRUCTURAL_REVERSAL" and not bool(getattr(context.structure, "choch", False)):
                continue
            if strat == "LIQUIDITY_SWEEP_REVERSAL" and not bool(getattr(context.liquidity, "sweep_detected", False)):
                continue

            # Strategy-specific edge & RR adjustments
            if strat == "RANGE_MEAN_REVERSION":
                if context.momentum.adx < 20:
                    strat_p = _bounded_bayesian_probability_update(strat_p, 0.03, style, is_micro_mode)
            elif strat == "TREND_FOLLOWING":
                if context.momentum.adx >= 25 and context.structure.bos:
                    strat_p = _bounded_bayesian_probability_update(strat_p, 0.03, style, is_micro_mode)
            elif strat == "BREAKOUT_EXPANSION":
                if context.volatility.state in ("EXPANSION", "EXTREME"):
                    strat_p = _bounded_bayesian_probability_update(strat_p, 0.03, style, is_micro_mode)
            elif strat == "LIQUIDITY_SWEEP_REVERSAL":
                if context.liquidity.sweep_detected:
                    strat_p = _bounded_bayesian_probability_update(strat_p, 0.05, style, is_micro_mode)
            elif strat == "CHOCH_STRUCTURAL_REVERSAL":
                if context.structure.choch:
                    strat_p = _bounded_bayesian_probability_update(strat_p, 0.05, style, is_micro_mode)
            elif strat == "BEAR_MARKET_SHORT":
                # Phase 3: SELL on H4 BEARISH + H1 pullback to EMA20 + momentum < -10
                # Only valid for indices in TREND_BEAR regime
                mtf_align = getattr(context, "mtf_alignment", {}) or {}
                h4_b = mtf_align.get("H4", "NEUTRAL") if isinstance(mtf_align, dict) else "NEUTRAL"
                ema20_dist = getattr(context.momentum, "ema20_distance", 0.0) if hasattr(context, "momentum") else 0.0
                ts_v = float(getattr(context.momentum, "trend_score", 0.0) or 0.0) if hasattr(context, "momentum") else 0.0
                if regime_bear and h4_b == "BEARISH" and ts_v <= -10.0 and ema20_dist <= 0.5:
                    strat_p = _bounded_bayesian_probability_update(strat_p, 0.05, style, is_micro_mode)

            strat_loss_p = round(1.0 - strat_p, 2)
            strat_win_dollars = _risk_dollars * strat_rr
            strat_ev_dlrs = (strat_p * strat_win_dollars) - (strat_loss_p * _risk_dollars) - _spread_cost - _slippage
            strat_ev_r = round(float(strat_ev_dlrs / max(_risk_dollars, 0.50)), 2)
            
            # Multi-objective fitness score: EV_R * (1 + (WinP - 0.50)/0.50) * StrategySuitabilityWeight
            prob_factor = max(0.5, 1.0 + (strat_p - 0.50) / 0.50)
            if strat_weight <= 0.001:
                fitness = -1e9
            else:
                fitness = strat_ev_r * prob_factor * strat_weight

            strategy_evaluations[strat] = {
                "win_p": strat_p,
                "rr": strat_rr,
                "ev": strat_ev_r,
                "ev_dollars": round(strat_ev_dlrs, 2),
                "fitness": fitness,
                "weight": strat_weight
            }

        strategy_triggered = bool(strategy_evaluations)
        if not strategy_triggered:
            fallback_strat = "TREND_PULLBACK" if "TREND_PULLBACK" in candidate_strategies else (candidate_strategies[0] if candidate_strategies else "NO_STRATEGY")
            strategy_evaluations[fallback_strat] = {
                "win_p": final_win_p,
                "rr": rr_ratio,
                "ev": 0.0,
                "ev_dollars": 0.0,
                "fitness": -1e6,
                "weight": 0.1
            }
            logger.info(
                "[%s] No strategy trigger evaluated (regime=%s style=%s candidates=%s) - "
                "reporting NO_STRATEGY_TRIGGERED instead of a fabricated EV=0.00 edge.",
                context.symbol, regime.primary_regime.value if hasattr(regime.primary_regime, "value") else regime.primary_regime,
                style, ",".join(candidate_strategies) or "none",
            )

        # Select strategy with highest validated fitness / EV
        best_strategy = max(strategy_evaluations.items(), key=lambda x: x[1]["fitness"])[0]
        selected_eval = strategy_evaluations[best_strategy]
        
        final_win_p = selected_eval["win_p"]
        loss_p = round(1.0 - final_win_p, 2)
        ev = selected_eval["ev"]
        ev_dollars = selected_eval.get("ev_dollars", round(ev * _risk_dollars, 2))
        return (
            _risk_dollars, _spread_cost, _slippage, is_gold_asset, _ev_rr, strategy_triggered, best_strategy,
            final_win_p, loss_p, ev, ev_dollars
        )

    def _phase_post_selection_gates(
        self, context, tentative_bias, best_strategy, account_balance, risk_per_trade_pct, regime,
        devil_report, ai_score, rr_ratio, ev, final_win_p, current_drawdown_pct, calibrated_win_p, risk_dist,
        of_res, strategy_triggered, style, ev_dollars, honest_base_rate, master_confluence_valid,
        _master_score, _min_confluence, recent_candles, entry_price, mtf_data, sl_price, tp1_price,
        tp3_price, tp_price, tp2_price
    ):
        """Gates after strategy selection, then scalp geometry; publishes the final gate state."""
        st = context.structure
        premium_discount_valid = True
        trend_score_val = getattr(context.momentum, "trend_score", 0.0) if hasattr(context, "momentum") else 0.0
        # Institutional ICT Smart Money Rule: Never BUY in Premium, Never SELL in Discount without exception unless extreme momentum (|trend_score| >= 65)
        spec_eval = resolve_symbol(context.symbol)
        sym_name_eval = str(context.symbol).upper()
        is_crypto_sym = getattr(spec_eval, "is_crypto", False) or (getattr(spec_eval, "asset_class", "") == "CRYPTO") or any(k in sym_name_eval for k in ["BTC", "ETH", "SOL"])
        is_index_sym = getattr(spec_eval, "asset_class", "") == "INDEX" or any(k in sym_name_eval for k in ["US500", "NAS100", "US30", "SPX", "NDX", "DJ30", "DJI", "DOW", "GER40", "UK100"])
        if _is_forex(context.symbol):
            if tentative_bias == "BUY" and st.discount_premium_zone == "PREMIUM" and trend_score_val < 65:
                premium_discount_valid = False
            elif tentative_bias == "SELL" and st.discount_premium_zone == "DISCOUNT" and trend_score_val > -65:
                premium_discount_valid = False
        elif is_crypto_sym:
            has_crypto_breakout = bool(st.bos or getattr(context.liquidity, "sweep_detected", False) or getattr(context, "candlestick_pattern", {}).get("pattern_detected", False))
            if tentative_bias == "BUY" and st.discount_premium_zone == "PREMIUM" and trend_score_val < 45 and not has_crypto_breakout:
                premium_discount_valid = False
            elif tentative_bias == "SELL" and st.discount_premium_zone == "DISCOUNT" and trend_score_val > -45 and not has_crypto_breakout:
                premium_discount_valid = False
        elif is_index_sym:
            if tentative_bias == "BUY" and st.discount_premium_zone == "PREMIUM" and trend_score_val < 40:
                premium_discount_valid = False
            elif tentative_bias == "SELL" and st.discount_premium_zone == "DISCOUNT" and trend_score_val > -40:
                premium_discount_valid = False
        elif any(k in sym_name_eval for k in ["XAU", "GOLD", "XAG", "SILVER"]):
            # Institutional Precious Metals Discipline (ICT / SMC):
            # Strict Discount for BUY, Strict Premium for SELL.
            # Trend continuation pullbacks (TREND_PULLBACK / TREND_FOLLOWING / BREAKOUT / strong trend)
            # are fully valid in Equilibrium (45%-55% retracement) or with confirmed FVG/OB.
            has_bull_choch = getattr(st, "choch_type", "") == "BULLISH"
            has_bear_choch = getattr(st, "choch_type", "") == "BEARISH"
            rsi_val_eval = getattr(context.momentum, "rsi", 50.0) if hasattr(context, "momentum") else 50.0
            is_trend_pullback = best_strategy in ("TREND_PULLBACK", "TREND_FOLLOWING")
            has_fvg_ob = bool(getattr(st, "fair_value_gaps", None) or getattr(st, "order_blocks", None))
            strong_metals_trend = abs(trend_score_val) >= 45.0
            has_breakout = bool(getattr(st, "bos", False))  # BREAKOUT/MOMENTUM_CONTINUATION are never selected

            if tentative_bias == "BUY":
                if is_trend_pullback or strong_metals_trend or has_fvg_ob:
                    if (st.discount_premium_zone == "PREMIUM" and trend_score_val < 45.0 and not has_breakout) or rsi_val_eval > 78.0:
                        premium_discount_valid = False
                else:
                    if st.discount_premium_zone != "DISCOUNT" and not has_bull_choch:
                        if not (st.discount_premium_zone == "EQUILIBRIUM" or (trend_score_val >= 50.0 and rsi_val_eval <= 75.0)):
                            premium_discount_valid = False
                    elif (st.discount_premium_zone == "PREMIUM" and trend_score_val < 50.0) or rsi_val_eval > 78.0:
                        premium_discount_valid = False
            elif tentative_bias == "SELL":
                if is_trend_pullback or strong_metals_trend or has_fvg_ob:
                    if (st.discount_premium_zone == "DISCOUNT" and trend_score_val > -45.0 and not has_breakout) or rsi_val_eval < 22.0:
                        premium_discount_valid = False
                else:
                    if st.discount_premium_zone != "PREMIUM" and not has_bear_choch:
                        if not (st.discount_premium_zone == "EQUILIBRIUM" or (trend_score_val <= -50.0 and rsi_val_eval >= 25.0)):
                            premium_discount_valid = False
                    elif (st.discount_premium_zone == "DISCOUNT" and trend_score_val > -50.0) or rsi_val_eval < 22.0:
                        premium_discount_valid = False
        else:
            if tentative_bias == "BUY" and st.discount_premium_zone == "PREMIUM" and trend_score_val < 50:
                if not bool(getattr(context.liquidity, "sweep_detected", False)):
                    premium_discount_valid = False
            elif tentative_bias == "SELL" and st.discount_premium_zone == "DISCOUNT" and trend_score_val > -50:
                if not bool(getattr(context.liquidity, "sweep_detected", False)):
                    premium_discount_valid = False

        planned_risk_dollars = max(0.50, account_balance * (risk_per_trade_pct / 100.0))

        quality_gate = self._apply_quality_gate(
            context=context, regime=regime, devil_report=devil_report, ai_score=ai_score,
            rr_ratio=rr_ratio, ev=ev, final_win_p=final_win_p, spread=context.volatility.current_spread_pips,
            premium_discount_valid=premium_discount_valid, account_balance=account_balance,
            current_drawdown_pct=current_drawdown_pct, tentative_bias=tentative_bias,
            calibrated_win_p=calibrated_win_p, risk_dist=risk_dist, planned_risk_dollars=planned_risk_dollars,
            strategy=best_strategy, of_res=of_res,
            strategy_triggered=strategy_triggered,
            trade_style=style,
            ev_dollars=ev_dollars,
            honest_base_rate=honest_base_rate if isinstance(honest_base_rate, HonestBaseRate) else None,
        )
        
        from jarvis.market.sessions import SessionEngine
        mkt_status = SessionEngine.get_market_trading_status(context.symbol, dt=getattr(context, "timestamp", None))
        is_mkt_open = mkt_status.get("is_open", True)

        gate_passed = quality_gate.passed
        failing_reasons = list(quality_gate.failing_reasons)



        # ---- ML Meta-Label confirmation gate ----
        META_CHECK = "ML Meta-Label Confirmation"
        meta_label_prob: Optional[float] = None
        if not (recent_candles and len(recent_candles) >= self.meta_labeler.MIN_WINDOW):
            quality_gate.not_evaluated.append(META_CHECK)
        else:
            _bias = 1.0 if tentative_bias == "BUY" else (-1.0 if tentative_bias == "SELL" else 0.0)
            meta_label_prob = self.meta_labeler.predict_proba(recent_candles, bias=_bias)
            if meta_label_prob is None:
                quality_gate.not_evaluated.append(META_CHECK)
            else:
                quality_gate.checks[META_CHECK] = meta_label_prob >= self.meta_labeler.MIN_PROB
                quality_gate.failing_reasons = [
                    r for r in quality_gate.failing_reasons if r != META_CHECK
                ]
                if meta_label_prob < self.meta_labeler.MIN_PROB:
                    quality_gate.failing_reasons.append(META_CHECK)
                quality_gate.passed = len(quality_gate.failing_reasons) == 0
                failing_reasons = quality_gate.failing_reasons
                gate_passed = quality_gate.passed

        # After the meta-label block: that block rebinds failing_reasons and would drop this failure.
        # Hard Master Confluence Gate — reject low-confluence setups
        if not master_confluence_valid:
            gate_passed = False
            failing_reasons.append("Master Confluence Minimum")
            logger.info(
                "Master Confluence gate: %s/100 < %s", _master_score, _min_confluence
            )

        # ---- Adaptive Quality-Gate Policy: Allow soft-gate bypass when no hard gates fail ----
        softened_gates: List[str] = []
        if gate_passed:
            gate_policy_decision = "PASS"
        else:
            _recent_wr: Optional[float] = None
            try:
                _recent_wr = self.recent_win_rate_fn()
            except Exception as _wr_exc:
                logger.debug(f"Recent win-rate supplier failed: {_wr_exc}")
                _recent_wr = None
            _gp_decision, _gp_gates = self.gate_policy.decide(failing_reasons, recent_win_rate=_recent_wr)
            if _gp_decision == "SOFTEN":
                gate_policy_decision = "SOFTEN"
                softened_gates = _gp_gates
                _penalty = self.gate_policy.confidence_penalty(softened_gates)
                calibrated_win_p = max(0.05, calibrated_win_p - _penalty)
                gate_passed = True
                logger.info(f"[QualityGate] SOFTENED {len(softened_gates)} gates (confidence penalty: -{_penalty:.3f})")
            elif _gp_decision == "PASS":
                gate_policy_decision = "PASS"
                gate_passed = True
            else:
                gate_policy_decision = "BLOCK"

        # HARD VETO for Precious Metals (Strict capital protection, zero softening):
        is_metal_sym_gate = any(k in sym_name_eval for k in ["XAU", "GOLD", "XAG", "SILVER"])
        if is_metal_sym_gate and gate_passed:
            cfg_gate = get_symbol_profile_config(sym_name_eval)
            has_choch_rev = bool(getattr(st, "choch", False)) if hasattr(context, "structure") else False
            # 1. Killzone filter for metals (only enforced if session_restriction is active in profile):
            if cfg_gate and getattr(cfg_gate, "session_restriction", False):
                now_dt_gate = getattr(context, "timestamp", None)
                if now_dt_gate and hasattr(now_dt_gate, "hour"):
                    h_gate = now_dt_gate.hour
                    is_kz_metal_gate = (6 <= h_gate <= 8) or (11 <= h_gate <= 14)
                    premium_off_window = bool(
                        getattr(cfg_gate, "premium_window_exception", False)
                        and ai_score >= float(getattr(cfg_gate, "premium_out_of_window_min_ai_score", 101.0) or 101.0)
                    )
                    if not is_kz_metal_gate and not has_choch_rev and not premium_off_window:
                        gate_passed = False
                        gate_policy_decision = "BLOCK"
                        failing_reasons.append("Gold Session Window")
                        logger.info(
                            "Metals veto: out-of-killzone %02d:00 UTC", h_gate
                        )
            # 2. Pure Discount/Premium for Metals (with trend expansion exception):
            is_bull_expansion = (
                regime.primary_regime in (MarketRegime.BREAKOUT, MarketRegime.STRONG_TREND_BULL)
                or (best_strategy == "TREND_FOLLOWING" and ai_score >= 65.0)
            )
            is_bear_expansion = (
                regime.primary_regime in (MarketRegime.BREAKOUT, MarketRegime.STRONG_TREND_BEAR)
                or (best_strategy == "TREND_FOLLOWING" and ai_score >= 65.0)
            )
            if tentative_bias == "BUY" and st.discount_premium_zone not in ("DISCOUNT", "EQUILIBRIUM") and not has_choch_rev and not is_bull_expansion:
                gate_passed = False
                gate_policy_decision = "BLOCK"
                failing_reasons.append("Metals Premium/Discount Discipline")
                logger.info("Metals veto: BUY requires deep DISCOUNT or strong expansion")
            elif tentative_bias == "SELL" and st.discount_premium_zone not in ("PREMIUM", "EQUILIBRIUM") and not has_choch_rev and not is_bear_expansion:
                gate_passed = False
                gate_policy_decision = "BLOCK"
                failing_reasons.append("Metals Premium/Discount Discipline")
                logger.info("Metals veto: SELL requires deep PREMIUM or strong expansion")
            # 3. Pullback OTE Proximity:
            if best_strategy == "TREND_PULLBACK":
                atr_v = getattr(context.volatility, "atr", 1.0) or 1.0
                price_diff = abs(context.current_price - entry_price)
                if price_diff > (0.65 * atr_v):
                    gate_passed = False
                    gate_policy_decision = "BLOCK"
                    failing_reasons.append("Metals Pullback OTE Proximity")
                    logger.info(
                        "Metals veto: pullback entry too far from OTE (%.2f > 0.65 ATR)",
                        price_diff,
                    )

        # Dedicated Scalp Execution Engine integration
        scalp_res = None
        if "SCALP" in style.upper() and is_mkt_open:
            df_m1 = None
            df_m5 = None
            if isinstance(mtf_data, dict):
                df_m1 = mtf_data.get("M1") if mtf_data.get("M1") is not None else mtf_data.get("timing")
                _m5_cand = mtf_data.get("M5")
                if _m5_cand is None:
                    _m5_cand = mtf_data.get("primary")
                if _m5_cand is None:
                    _m5_cand = mtf_data.get("setup")
                df_m5 = _m5_cand
            if df_m5 is None and isinstance(recent_candles, list) and len(recent_candles) >= 5:
                import pandas as pd
                df_m5 = pd.DataFrame(recent_candles)
            
            scalp_res = self.scalp_engine.evaluate_scalp(
                context=context,
                regime=regime,
                tentative_bias=tentative_bias,
                df_m1=df_m1,
                df_m5=df_m5,
                account_balance=account_balance,
                risk_per_trade_pct=risk_per_trade_pct
            )
            if scalp_res.action == "NO_TRADE":
                gate_passed = False
                failing_reasons.extend(scalp_res.failing_reasons)
            elif scalp_res.action == "WAIT":
                gate_passed = False
            elif scalp_res.action == "EXECUTE" and gate_passed:
                scalp_sl_dist = abs(entry_price - scalp_res.stop_loss)
                # Safeguard: Scalp SL distance cannot be narrower than dynamic_levels noise floor
                if scalp_sl_dist >= risk_dist:
                    sl_price = scalp_res.stop_loss
                    risk_dist = scalp_sl_dist
                else:
                    if tentative_bias == "BUY":
                        sl_price = entry_price - risk_dist
                    else:
                        sl_price = entry_price + risk_dist
                tp1_price, tp2_price, tp3_price = _rescale_scalp_targets(
                    scalp_res, entry_price, risk_dist, tentative_bias)
                tp_price = tp2_price
                # Real ratio: the stop may have been widened to the noise floor above, and the
                # old max(1.8, ...) floor reported 1.8 for trades whose true R:R was ~0.9.
                rr_ratio = round(abs(tp_price - entry_price) / max(risk_dist, 1e-6), 2)

        # Publish the FINAL gate state (including post-policy vetoes) so
        # downstream consumers never read a stale pre-policy snapshot.
        quality_gate.failing_reasons = list(dict.fromkeys(failing_reasons))
        quality_gate.passed = bool(gate_passed)
        quality_gate.effective_passed = bool(gate_passed)
        quality_gate.softened_gates = list(softened_gates)
        return (
            trend_score_val, quality_gate, mkt_status, is_mkt_open, gate_passed, failing_reasons,
            meta_label_prob, softened_gates, gate_policy_decision, calibrated_win_p, scalp_res, sl_price,
            risk_dist, tp1_price, tp2_price, tp3_price, tp_price, rr_ratio
        )

    def _phase_decision_and_reasons(
        self, is_mkt_open, gate_passed, tentative_bias, scalp_res, failing_reasons, quality_gate,
        gate_policy_decision, softened_gates, mkt_status, calibrated_win_p, context, rr_ratio, ai_score, ev,
        ev_dollars, regime, devil_report, analyst_reports, loss_p, hypotheses
    ):
        """Decision action, waiting / rejection reasons, bull / bear case, probability summary."""
        if not is_mkt_open:
            decision_action = "NO_TRADE"
        elif gate_passed:
            if tentative_bias in ["BUY", "SELL"]:
                decision_action = "EXECUTE"
            else:
                decision_action = "NO_TRADE"
        elif scalp_res is not None and scalp_res.action == "WAIT":
            decision_action = "WAIT"
        elif not any(canonical_gate(r) in HARD_GATES for r in failing_reasons) and tentative_bias in ["BUY", "SELL"] and len(failing_reasons) <= 2 and quality_gate.checks.get("Regime Viability", False):
            decision_action = "WAIT"
        else:
            decision_action = "NO_TRADE"

        waiting_reasons = []
        if scalp_res is not None and scalp_res.action == "WAIT":
            waiting_reasons.extend(scalp_res.waiting_reasons)
        rejection_reasons = []

        if gate_policy_decision == "SOFTEN" and softened_gates:
            waiting_reasons.extend([f"Softened gate (AI adaptive, win-rate evidence): {g}" for g in softened_gates])

        if not is_mkt_open:
            rejection_reasons.append(
                f"Market session is closed for the weekend ({mkt_status.get('reason', 'Weekend Close')}). Live order execution halted until session opens on {mkt_status.get('next_open_ist', 'Monday')}."
            )
        elif decision_action == "WAIT":
            for reason in failing_reasons:
                if "Calibrated Win Prob" in reason:
                    _req = getattr(quality_gate, "required_win_p", None)
                    waiting_reasons.append(
                        f"Calibrated probability ({calibrated_win_p*100:.1f}%) below required threshold"
                        + (f" (>= {_req*100:.0f}%)." if _req else "."))
                elif "Order Flow" in reason:
                    waiting_reasons.append("Awaiting institutional volume / order flow momentum confirmation.")
                elif "Premium/Discount" in reason:
                    zone = context.structure.discount_premium_zone
                    waiting_reasons.append(f"Price currently in {zone} zone -- awaiting retracement into favorable discount/equilibrium.")
                elif "Risk/Reward" in reason:
                    waiting_reasons.append(f"Current setup R:R (1:{rr_ratio:.2f}) awaiting optimal price fill.")
                elif "Positive Expected Value" in reason:
                    waiting_reasons.append(f"Expected value ({ev:.2f}R / ${ev_dollars:.2f}) awaiting higher statistical edge.")
                elif "AI Multi-Score" in reason:
                    waiting_reasons.append(f"Blended AI score ({ai_score:.1f}) pending multi-agent consensus.")
                elif "Spread Protection" in reason:
                    waiting_reasons.append(f"Spread ({context.volatility.current_spread_pips:.1f} pips) elevated — awaiting spread normalization.")
                else:
                    waiting_reasons.append(f"Awaiting validation check: {reason}.")
            if not waiting_reasons:
                waiting_reasons.append("Awaiting confirmation of institutional entry trigger and candle close.")

        elif decision_action == "NO_TRADE" or not gate_passed:
            for reason in failing_reasons:
                if "Strategy Triggered" in reason:
                    rejection_reasons.append("No entry strategy produced a valid trigger for the current regime; no trade rather than inventing an edge.")
                elif "Positive Expected Value" in reason:
                    rejection_reasons.append(f"Negative / insufficient mathematical edge (EV: {ev:.2f}R / ${ev_dollars:.2f}).")
                elif "Devil Adversarial" in reason:
                    rejection_reasons.append(f"Adversarial counter-thesis penalty too high ({devil_report.penalty_score:.1f} / {self.max_devil_penalty:.1f}).")
                elif "Premium/Discount" in reason:
                    zone = context.structure.discount_premium_zone
                    rejection_reasons.append(f"Unfavorable pricing zone ({zone}) for {tentative_bias} execution.")
                elif "Regime Viability" in reason:
                    rejection_reasons.append(f"Regime {regime.primary_regime.value} classified as hazardous / non-tradable.")
                elif "Spread Protection" in reason:
                    rejection_reasons.append(f"Spread {context.volatility.current_spread_pips:.1f} pips exceeds maximum tolerable risk limit.")
                elif "Drawdown Safety" in reason:
                    rejection_reasons.append("Account drawdown exceeds safety threshold (10.0%).")
                elif "Calibrated Win Prob" in reason:
                    rejection_reasons.append(f"Model win probability ({calibrated_win_p*100:.0f}%) fails minimum hurdle.")
                else:
                    rejection_reasons.append(f"Failed quality check: {reason}.")
            for threat in devil_report.threats_detected[:2]:
                if threat not in rejection_reasons:
                    rejection_reasons.append(f"Adversarial risk: {threat}")
            if not rejection_reasons and tentative_bias == "HOLD":
                rejection_reasons.append("No actionable institutional market structure or clear directional bias detected.")

        bull_case = []
        bear_case = []
        for rep in analyst_reports.values():
            if rep.bias == "BULLISH":
                bull_case.extend(rep.evidence)
            elif rep.bias == "BEARISH":
                bear_case.extend(rep.evidence)

        probabilities = {
            "buy": round(calibrated_win_p if tentative_bias == "BUY" else loss_p * 0.4, 2),
            "sell": round(calibrated_win_p if tentative_bias == "SELL" else loss_p * 0.4, 2),
            "no_trade": round(hypotheses.no_trade_probability, 2)
        }
        return decision_action, waiting_reasons, rejection_reasons, bull_case, bear_case, probabilities

    def _phase_order_type_and_geometry(
        self, tp_price, entry_price, context, best_strategy, tentative_bias, trend_score_val, is_gold_asset,
        style, sl_price, tp1_price, tp2_price, tp3_price, first_target_price, risk_dist, is_micro_mode,
        regime, gate_passed, gate_policy_decision, decision_action, rejection_reasons, failing_reasons,
        threat_lvl, _ev_rr, strategy_triggered, _spread_cost, _slippage, _risk_dollars, ev, final_win_p,
        ev_dollars
    ):
        """Order type, missed-the-boat and adversarial-barrier checks, and the final R:R."""
        tp_dist = abs(tp_price - entry_price)

        vol_state = getattr(context.volatility, "state", "NORMAL").upper()
        is_expansion_val = 1.0 if vol_state == "EXPANSION" else 0.0
        is_extreme_val = 1.0 if vol_state == "EXTREME" else 0.0
        runner_trail_distance_atr = round(1.0 + (0.4 * is_expansion_val) + (0.8 * is_extreme_val), 2)

        # Task 2a: Adaptive Institutional MARKET vs LIMIT order type routing
        cur_mkt_price = getattr(context, "current_price", entry_price)
        price_diff = abs(entry_price - cur_mkt_price)
        spec_info = resolve_symbol(context.symbol)
        digits = getattr(spec_info, "digits", 5) or 5
        pip_size = getattr(spec_info, "pip_size", 0.0001) or 0.0001
        tolerance_pip = (pip_size * 0.5) if pip_size > 0 else 0.00005
        atr_val = getattr(context.volatility, "atr", 0.0) or (cur_mkt_price * 0.005)
        spread_dist = max(0.0, context.ask - context.bid) if (context.ask > 0 and context.bid > 0) else (getattr(context.volatility, "current_spread_pips", 1.0) * pip_size)

        # Institutional Execution Rule: In active expansion, high momentum, or confirmed breakouts,
        # waiting for a deep limit order either causes missed trades or toxic fills on reversal.
        # Use MARKET order if price is within execution proximity (<= 0.40 ATR or <= 5x spread),
        # or if regime/momentum is actively trending.
        # Institutional Rule (§4.1 SMC/ICT & algo_methods_and_tricks.md):
        # "Sell from the Top" & "Buy from the Bottom" Execution:
        # A market order should NOT sell into an oversold discount floor (RSI < 32 or Discount zone)
        # or buy into an overbought premium roof (RSI > 68 or Premium zone), unless it is a verified momentum breakout expansion.
        st_zone = getattr(context.structure, "discount_premium_zone", "EQUILIBRIUM") if hasattr(context, "structure") else "EQUILIBRIUM"
        rsi_val = float(getattr(context.momentum, "rsi", 50.0) or 50.0) if hasattr(context, "momentum") else 50.0
        is_breakout_mode = best_strategy == "BREAKOUT_EXPANSION" or is_expansion_val > 0 or is_extreme_val > 0

        has_bull_swp = bool(getattr(context.liquidity, "sweep_detected", False) and "BULLISH" in getattr(context.liquidity, "sweep_type", ""))
        has_bear_swp = bool(getattr(context.liquidity, "sweep_detected", False) and "BEARISH" in getattr(context.liquidity, "sweep_type", ""))
        # Chasing warning flags:
        is_chasing_discount_floor = (tentative_bias == "SELL" and (((st_zone == "DISCOUNT" or rsi_val < 32.0 or trend_score_val <= -75.0 or has_bull_swp) and not is_breakout_mode) or (is_gold_asset and (st_zone == "DISCOUNT" or rsi_val < 38.0))))
        is_chasing_premium_roof = (tentative_bias == "BUY" and (((st_zone == "PREMIUM" or rsi_val > 68.0 or trend_score_val >= 75.0 or has_bear_swp) and not is_breakout_mode) or (is_gold_asset and (st_zone == "PREMIUM" or rsi_val > 62.0))))

        is_reversal_or_pullback = best_strategy in ("TREND_PULLBACK", "LIQUIDITY_SWEEP_REVERSAL", "CHOCH", "CHOCH_STRUCTURAL_REVERSAL", "RANGE_MEAN_REVERSION")
        is_trending_momentum = (abs(trend_score_val) >= 70.0 or is_breakout_mode) and not is_reversal_or_pullback
        is_close_proximity = price_diff <= max(0.25 * atr_val, spread_dist * 3.0)

        order_type_decision = "MARKET"
        style_str = str(style or getattr(context, "trade_style", "DAY_TRADING") or "DAY_TRADING").upper()
        if (
            is_chasing_discount_floor
            or is_chasing_premium_roof
            or (tentative_bias in ("BUY", "SELL") and is_reversal_or_pullback and not is_close_proximity)
        ):
            order_type_decision = "LIMIT"
            (
                entry_price, sl_price, tp_price, tp_dist,
                tp1_price, tp2_price, tp3_price, first_target_price,
            ) = self._apply_limit_entry_geometry(
                context=context,
                bias=tentative_bias,
                style_str=style_str,
                cur_mkt_price=cur_mkt_price,
                entry_price=entry_price,
                sl_price=sl_price,
                tp_price=tp_price,
                risk_dist=risk_dist,
                tp_dist=tp_dist,
                atr_val=atr_val,
                spread_dist=spread_dist,
                pip_size=pip_size,
                digits=digits,
                tp1_price=tp1_price,
                tp2_price=tp2_price,
                tp3_price=tp3_price,
                first_target_price=first_target_price,
                use_structure_target=True,
            )
        elif is_close_proximity:
            # Price is within close proximity (<= 0.25 ATR) of the structural level: execute at market
            order_type_decision = "MARKET"
            if price_diff > 1e-5:
                # Re-anchor entry to observed market price and preserve structural risk distance
                live_market_entry = round(context.ask if tentative_bias == "BUY" and context.ask > 0 else (context.bid if tentative_bias == "SELL" and context.bid > 0 else cur_mkt_price), digits)
                entry_delta = live_market_entry - entry_price
                entry_price = live_market_entry
                sl_price = round(sl_price + entry_delta, digits)
                tp_price = round(tp_price + entry_delta, digits)
                if tp_price <= 0:
                    tp_price = round(max(pip_size * 10, entry_price * 0.50), digits)
                if tp1_price is not None:
                    tp1_price = round(tp1_price + entry_delta, digits)
                    if tp1_price <= 0:
                        tp1_price = round(max(pip_size * 10, entry_price * 0.75), digits)
                if tp2_price is not None:
                    tp2_price = round(tp2_price + entry_delta, digits)
                    if tp2_price <= 0:
                        tp2_price = round(max(pip_size * 10, entry_price * 0.50), digits)
                if tp3_price is not None:
                    tp3_price = round(tp3_price + entry_delta, digits)
                    if tp3_price <= 0:
                        tp3_price = round(max(pip_size * 10, entry_price * 0.25), digits)
                tp_dist = abs(tp_price - entry_price)
        elif is_trending_momentum or price_diff > max(0.40 * atr_val, tolerance_pip * 8):
            # Anti-chase discipline / passive limit: clamp runaway entry distance & apply Ask/Bid cushion
            order_type_decision = "LIMIT"
            if tentative_bias in ("BUY", "SELL"):
                has_passive_side = (tentative_bias == "BUY" and entry_price < cur_mkt_price) or (
                    tentative_bias == "SELL" and entry_price > cur_mkt_price
                )
                (
                    entry_price, sl_price, tp_price, tp_dist,
                    tp1_price, tp2_price, tp3_price, first_target_price,
                ) = self._apply_limit_entry_geometry(
                    context=context,
                    bias=tentative_bias,
                    style_str=style_str,
                    cur_mkt_price=cur_mkt_price,
                    entry_price=entry_price,
                    sl_price=sl_price,
                    tp_price=tp_price,
                    risk_dist=risk_dist,
                    tp_dist=tp_dist,
                    atr_val=atr_val,
                    spread_dist=spread_dist,
                    pip_size=pip_size,
                    digits=digits,
                    tp1_price=tp1_price,
                    tp2_price=tp2_price,
                    tp3_price=tp3_price,
                    first_target_price=first_target_price,
                    use_structure_target=not has_passive_side,
                )

        # Institutional Rule: When an adversarial threat barrier sits between entry and target:
        # If the barrier allows viable runway (>= min_allowed_rr), tuck TP in front of it to capture profit before reversal.
        # If the barrier is too close (< min_allowed_rr), BLOCK the setup to prevent entering into an immediate obstacle.
        min_allowed_rr = 1.40 if is_micro_mode else (1.50 if _is_forex(context.symbol) else 1.60)
        is_strong_trend_or_breakout = (
            regime.primary_regime in (
                MarketRegime.TREND_BEAR, MarketRegime.TREND_BULL,
                MarketRegime.STRONG_TREND_BEAR, MarketRegime.STRONG_TREND_BULL,
                MarketRegime.BREAKOUT
            )
            and (abs(getattr(context.momentum, "trend_score", 0.0)) >= 35.0 or getattr(context.momentum, "adx", 0.0) >= 24.0)
        )

        # Missed-the-Boat Check: If market has already completed >= 40% of the journey towards TP
        if order_type_decision == "LIMIT" and tp_dist > 0:
            if tentative_bias == "SELL" and tp_price < cur_mkt_price < entry_price:
                traversed_ratio = (entry_price - cur_mkt_price) / max(tp_dist, 1e-9)
                if traversed_ratio >= 0.40:
                    remaining_runway = cur_mkt_price - tp_price
                    if remaining_runway >= (min_allowed_rr * risk_dist) and is_strong_trend_or_breakout:
                        live_market_entry = round(context.bid if context.bid > 0 else cur_mkt_price, digits)
                        entry_delta = live_market_entry - entry_price
                        entry_price = live_market_entry
                        sl_price = round(entry_price + risk_dist, digits)
                        order_type_decision = "MARKET"
                        logger.info(
                            f"[{context.symbol}] SELL_LIMIT traversed {traversed_ratio*100:.1f}% towards TP. "
                            f"Viable runway remaining ({remaining_runway / risk_dist:.2f}R). Converted to MARKET."
                        )
                    else:
                        gate_passed = False
                        gate_policy_decision = "BLOCK"
                        decision_action = "NO_TRADE"
                        rejection_reasons.append(
                            f"Missed the boat: market has already completed {traversed_ratio*100:.1f}% of the expected drop towards TP. "
                            f"Resting limit at origin rejected."
                        )
                        failing_reasons.append("MISSED_BOAT_NEAR_TP")
                        logger.info(f"[{context.symbol}] SELL_LIMIT traversed {traversed_ratio*100:.1f}% towards TP. Resting limit blocked.")
            elif tentative_bias == "BUY" and entry_price < cur_mkt_price < tp_price:
                traversed_ratio = (cur_mkt_price - entry_price) / max(tp_dist, 1e-9)
                if traversed_ratio >= 0.40:
                    remaining_runway = tp_price - cur_mkt_price
                    if remaining_runway >= (min_allowed_rr * risk_dist) and is_strong_trend_or_breakout:
                        live_market_entry = round(context.ask if context.ask > 0 else cur_mkt_price, digits)
                        entry_delta = live_market_entry - entry_price
                        entry_price = live_market_entry
                        sl_price = round(entry_price - risk_dist, digits)
                        order_type_decision = "MARKET"
                        logger.info(
                            f"[{context.symbol}] BUY_LIMIT traversed {traversed_ratio*100:.1f}% towards TP. "
                            f"Viable runway remaining ({remaining_runway / risk_dist:.2f}R). Converted to MARKET."
                        )
                    else:
                        gate_passed = False
                        gate_policy_decision = "BLOCK"
                        decision_action = "NO_TRADE"
                        rejection_reasons.append(
                            f"Missed the boat: market has already completed {traversed_ratio*100:.1f}% of the expected rally towards TP. "
                            f"Resting limit at origin rejected."
                        )
                        failing_reasons.append("MISSED_BOAT_NEAR_TP")
                        logger.info(f"[{context.symbol}] BUY_LIMIT traversed {traversed_ratio*100:.1f}% towards TP. Resting limit blocked.")
        if threat_lvl is not None and isinstance(threat_lvl, (int, float)) and threat_lvl > 0:
            is_trend_or_breakout = (
                best_strategy in ("TREND_PULLBACK", "TREND_FOLLOWING", "CHOCH_STRUCTURAL_REVERSAL")
                or abs(trend_score_val) >= 40.0
            )
            if tentative_bias == "BUY" and entry_price < threat_lvl <= tp_price:
                potential_tp = round(threat_lvl - (atr_val * 0.1), digits)
                tuck_r = (potential_tp - entry_price) / max(risk_dist, 1e-9)
                if tuck_r >= min_allowed_rr:
                    tp_price = potential_tp
                    tp_dist = abs(tp_price - entry_price)
                elif tuck_r >= 0.50:
                    # Treat barrier as TP1 milestone; maintain structural target for full runner
                    tp1_price = potential_tp
                    tp2_price = tp_price
                    logger.info(
                        f"[{context.symbol}] Adversarial barrier at {threat_lvl} designated as TP1 milestone ({tuck_r:.2f}R); retaining structural TP2 at {tp_price}."
                    )
                elif is_trend_or_breakout and tuck_r >= 0.20:
                    # In strong trend/pullback/breakout, minor obstacles do not block the structural runway; designate barrier as TP1 milestone
                    tp1_price = max(round(entry_price + (atr_val * 0.2), digits), potential_tp)
                    tp2_price = tp_price
                    logger.info(
                        f"[{context.symbol}] Trend/Breakout momentum ({best_strategy}) overriding immediate obstacle at {threat_lvl} ({tuck_r:.2f}R). "
                        f"Maintaining structural TP2 {tp_price} with dynamic milestone."
                    )
                else:
                    gate_passed = False
                    gate_policy_decision = "BLOCK"
                    decision_action = "NO_TRADE"
                    failing_reasons.append(f"Adversarial Barrier Restricts Runway: {threat_lvl:.{digits}f} allows only {tuck_r:.2f}R (< 0.50R immediate obstacle)")
                    rejection_reasons.append(f"Adversarial barrier at {threat_lvl:.{digits}f} leaves only {tuck_r:.2f}R runway (< 0.50R needed). Trade blocked to avoid collision.")
                    logger.info(
                        f"[{context.symbol}] Adversarial threat level {threat_lvl} gives {tuck_r:.2f}R < 0.50R. "
                        f"Blocking setup to prevent collision into dynamic obstacle."
                    )
            elif tentative_bias == "SELL" and tp_price <= threat_lvl < entry_price:
                potential_tp = round(threat_lvl + (atr_val * 0.1), digits)
                tuck_r = (entry_price - potential_tp) / max(risk_dist, 1e-9)
                if tuck_r >= min_allowed_rr:
                    tp_price = potential_tp
                    tp_dist = abs(tp_price - entry_price)
                elif tuck_r >= 0.50:
                    # Treat barrier as TP1 milestone; maintain structural target for full runner
                    tp1_price = potential_tp
                    tp2_price = tp_price
                    logger.info(
                        f"[{context.symbol}] Adversarial barrier at {threat_lvl} designated as TP1 milestone ({tuck_r:.2f}R); retaining structural TP2 at {tp_price}."
                    )
                elif is_trend_or_breakout and tuck_r >= 0.20:
                    # In strong trend/pullback/breakout, minor obstacles do not block the structural runway; designate barrier as TP1 milestone
                    tp1_price = min(round(entry_price - (atr_val * 0.2), digits), potential_tp)
                    tp2_price = tp_price
                    logger.info(
                        f"[{context.symbol}] Trend/Breakout momentum ({best_strategy}) overriding immediate obstacle at {threat_lvl} ({tuck_r:.2f}R). "
                        f"Maintaining structural TP2 {tp_price} with dynamic milestone."
                    )
                else:
                    gate_passed = False
                    gate_policy_decision = "BLOCK"
                    decision_action = "NO_TRADE"
                    failing_reasons.append(f"Adversarial Barrier Restricts Runway: {threat_lvl:.{digits}f} allows only {tuck_r:.2f}R (< 0.50R immediate obstacle)")
                    rejection_reasons.append(f"Adversarial barrier at {threat_lvl:.{digits}f} leaves only {tuck_r:.2f}R runway (< 0.50R needed). Trade blocked to avoid collision.")
                    logger.info(
                        f"[{context.symbol}] Adversarial threat level {threat_lvl} gives {tuck_r:.2f}R < 0.50R. "
                        f"Blocking setup to prevent collision into dynamic obstacle."
                    )

        # Recalculate true physical distances and R:R ratio
        tp_dist = abs(tp_price - entry_price)
        risk_dist = abs(entry_price - sl_price)
        rr_ratio = round(tp_dist / max(risk_dist, 1e-9), 2)
        # The arbiter promotes on decision.expected_value: keep it on the final levels' R:R.
        _final_rr = _live_rr_for_ev(context.symbol, rr_ratio)
        if abs(_final_rr - _ev_rr) > 1e-6 and strategy_triggered:
            # Cost on the FINAL stop distance: _spread_cost/_slippage were priced on the stop before the
            # levels were adjusted, so a tightened stop understated the cost in R (audit 2026-12-08, M3).
            _cost_r = _trade_cost_r(context, resolve_symbol(context.symbol), risk_dist)
            ev = round(final_win_p * _final_rr - (1.0 - final_win_p) - _cost_r, 2)
            ev_dollars = round(ev * _risk_dollars, 2)

        # Final Absolute Geometric Quality Gate Re-Check
        if gate_passed and rr_ratio < (min_allowed_rr - 0.05):
            decision_action = "NO_TRADE"
            gate_passed = False
            rejection_reasons.append(f"Geometric R:R ratio {rr_ratio:.2f}:1 fails minimum required {min_allowed_rr:.2f}:1")
            failing_reasons.append("FINAL_RR_BELOW_MIN")
        # The EV gate ran before the target was cut (barrier tuck, limit geometry): apply its floor to the final levels.
        if gate_passed and strategy_triggered and ev <= 0.02:
            decision_action = "NO_TRADE"
            gate_passed = False
            rejection_reasons.append(f"Expected value {ev:.2f}R on the final levels fails the minimum (> 0.02R)")
            failing_reasons.append("FINAL_EV_BELOW_MIN")
        return (
            tp_dist, runner_trail_distance_atr, order_type_decision, entry_price, sl_price, tp_price,
            tp1_price, tp2_price, tp3_price, first_target_price, gate_passed, gate_policy_decision,
            decision_action, risk_dist, rr_ratio, ev, ev_dollars
        )

    def _check_pullback_reclaim(
        self,
        context: MarketContext,
        mtf_data: Optional[Dict[str, Any]] = None,
        bias: str = "BUY"
    ) -> bool:
        """
        Patch 3.2: Allow Bull-Flag Pullback Hook Re-Entries.
        Bypass momentum deceleration rejection when price reclaims the EMA and
        the latest closed M15/M5 bar closes in the direction of the trade (is_pullback_reclaim=True).
        """
        try:
            df = None
            if mtf_data and isinstance(mtf_data, dict):
                df = mtf_data.get("timing")
                if df is None or getattr(df, "empty", True):
                    df = mtf_data.get("primary")
            if df is None or getattr(df, "empty", True) or len(df) < 5:
                df = getattr(context, "df_m5", None)
            if df is None or getattr(df, "empty", True) or len(df) < 5:
                return False

            close = float(df["close"].iloc[-1])
            open_p = float(df["open"].iloc[-1])
            c_price = float(getattr(context, "current_price", close) or close)

            # Fast EMA (span=9)
            ema9 = float(df["close"].ewm(span=9, adjust=False).mean().iloc[-1])

            if bias == "BUY":
                # Price reclaimed EMA and latest closed candle is bullish
                if (c_price >= ema9 or close >= ema9) and close > open_p:
                    return True
            elif bias == "SELL":
                # Price broke below EMA and latest closed candle is bearish
                if (c_price <= ema9 or close <= ema9) and close < open_p:
                    return True
        except Exception:
            pass
        return False

    def _is_momentum_valid_for_regime(
        self,
        bias: str,
        mom_score: float,
        mom_delta: float,
        regime: str,
        order_flow_confirmed: bool = False,
        is_pullback_reclaim: bool = False,
        context: Optional[MarketContext] = None,
        mtf_data: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        """
        Regime-Adaptive Momentum Validator.
        Allows uncapped momentum (up to ±98) in expansion/breakout regimes and index trends,
        while strictly capping momentum (<= 75) in ranging/consolidation regimes.
        Accommodates healthy trend pullbacks where momentum temporarily decelerates before re-acceleration.
        Bypasses deceleration rejection when price reclaims the EMA and latest closed bar closes
        in the direction of the trade (Patch 3.2).
        """
        if not is_pullback_reclaim and context is not None:
            is_pullback_reclaim = self._check_pullback_reclaim(context, mtf_data, bias)

        expansion_regimes = {
            "TREND_BULL", "TREND_BEAR", "STRONG_TREND_BULL", "STRONG_TREND_BEAR",
            "BREAKOUT", "POST_BREAKOUT"
        }
        is_expansion = (str(regime).upper() in expansion_regimes) or order_flow_confirmed or is_pullback_reclaim

        max_abs_score = 98.0 if is_expansion else 75.0
        min_abs_score = 8.0 if is_pullback_reclaim else (10.0 if is_expansion else 15.0)
        decel_limit = -30.0 if is_pullback_reclaim else -15.0

        if bias == "BUY":
            if mom_score < min_abs_score:
                return False, f"BUY momentum too weak ({mom_score:.2f} < {min_abs_score})"
            if mom_score > max_abs_score:
                return False, f"BUY momentum exhausted for regime {regime} ({mom_score:.2f} > {max_abs_score})"
            if not is_expansion and mom_delta < decel_limit:
                return False, f"BUY momentum decelerating ({mom_delta:.2f})"
            return True, "OK"

        if bias == "SELL":
            if mom_score > -min_abs_score:
                return False, f"SELL momentum too weak ({mom_score:.2f} > -{min_abs_score})"
            if mom_score < -max_abs_score:
                return False, f"SELL momentum exhausted for regime {regime} ({mom_score:.2f} < -{max_abs_score})"
            if not is_expansion and mom_delta > -decel_limit:
                return False, f"SELL momentum decelerating ({mom_delta:.2f})"
            return True, "OK"

        return False, "NEUTRAL bias"
