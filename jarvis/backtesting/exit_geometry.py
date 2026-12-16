"""
HM Algo 2.0 — Exit Geometry Engine.

WHY THIS MODULE EXISTS
----------------------
5.0 searched only ``tp_r`` (a single fixed target) plus an optional single partial.
That search space is too small to express the exits that actually produce
asymmetric payoff, and it is the reason the portfolio's realised payoff collapsed
to 0.279R: with one fixed target the only way to raise the win rate is to shrink
the target, which shrinks the payoff and pushes the breakeven win rate up to ~80%.

This module replaces "a target" with a **scale-out schedule**: an ordered list of
legs, each closing a fraction of the position at an R level, with the remainder
left to run under an ATR trail (or a fixed final target). It implements the five
geometries requested for 5.1 and evaluates them on identical entries so the
choice is made on out-of-sample expectancy, profit factor and drawdown — never on
win rate.

THE FIVE GEOMETRIES
-------------------
  A fixed_tp        100% at tp_r.
  B single_scale    33% at 1.5R, 67% runner.
  C ladder_1_2      25% at 1R, 25% at 2R, 50% runner.
  D ladder_1p5_2p5  33% at 1.5R, 33% at 2.5R, 34% runner.
  E atr_trail       No partials; 100% runner under an ATR trail.

CONVENTIONS (identical to trade_simulator.simulate_trade)
---------------------------------------------------------
  * Entry fills at the NEXT bar's open, so the position is live from
    ``entry_idx + 1``. Testing the signal bar is a one-bar look-ahead.
  * Conservative intrabar ordering: when a bar spans both the stop and a target,
    the stop (resting at the start of the bar) is assumed to fill FIRST.
  * Protective-stop fills pay ``slippage_price_equiv``; target fills do not.
  * 1R is frozen at |fill - initial_sl| for the whole trade.

The result is a plain dict so it can be aggregated by symbol, by regime, or by
loss category without another dataclass layer.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

__all__ = [
    "ExitLeg",
    "ExitGeometry",
    "EXIT_GEOMETRIES",
    "geometry_modes",
    "simulate_exit_geometry",
]


@dataclass(frozen=True)
class ExitLeg:
    """One rung of a scale-out schedule.

    ``pct``     fraction of the original position closed at this rung.
    ``r``       R level that triggers it. ``None`` marks the RUNNER leg, which
                is closed by the trail / final target / time stop.
    """

    pct: float
    r: Optional[float]

    @property
    def is_runner(self) -> bool:
        return self.r is None


@dataclass(frozen=True)
class ExitGeometry:
    """A complete exit plan: scale-out ladder + stop management."""

    mode: str
    legs: Sequence[ExitLeg]
    # Final hard target for the runner. None = no target, run until trail/stop/time.
    tp_r: Optional[float]
    # Breakeven policy: None disables. "immediate" locks at entry as soon as the
    # trigger is reached; "atr_offset" locks entry + 0.25*ATR so noise cannot
    # take out a locked position; "delayed" waits for the first leg to bank.
    be_trigger_r: Optional[float] = None
    be_style: str = "immediate"
    # ATR trail for the runner.
    trail_atr: Optional[float] = None
    trail_activation_r: float = 2.0
    max_bars: int = 48

    def key(self) -> str:
        be = "beoff" if self.be_trigger_r is None else f"be{self.be_trigger_r:g}{self.be_style[0]}"
        tr = "troff" if self.trail_atr is None else f"tr{self.trail_atr:g}@{self.trail_activation_r:g}"
        tp = "tpN" if self.tp_r is None else f"tp{self.tp_r:g}"
        return f"{self.mode}_{tp}_{be}_{tr}_mb{self.max_bars}"

    def describe(self) -> str:
        parts = []
        for leg in self.legs:
            if leg.is_runner:
                parts.append(f"{leg.pct:.0%} runner")
            else:
                parts.append(f"{leg.pct:.0%}@{leg.r:g}R")
        return " + ".join(parts)

    def to_policy(self, symbol: str, spec: Any) -> Any:
        from jarvis.execution.exit_policy import ExitPolicy
        unreachable = 1e9
        return ExitPolicy(
            symbol=str(symbol),
            be_trigger_r=self.be_trigger_r if self.be_trigger_r is not None else unreachable,
            fast_cash_r=unreachable,
            fast_cash_volume_pct=0.5,
            runner_trail_atr=self.trail_atr if self.trail_atr is not None else 1.0,
            trail_activation_r=(
                self.trail_activation_r if self.trail_atr is not None else unreachable
            ),
            milestones=[],
            digits=int(getattr(spec, "digits", 5) or 5),
            pip_size=float(getattr(spec, "pip_size", 0.0001) or 0.0001),
            # The calibrator (simulate_exit_geometry) has no 50%-TP breakeven or progress
            # ratchets; the policy that replays its geometry must not add them.
            profit_locks=False,
        )


def _mode_a(tp_r: float = 1.0, **kw) -> ExitGeometry:
    return ExitGeometry(mode="A_fixed_tp", legs=(ExitLeg(1.0, tp_r),), tp_r=tp_r, **kw)


def _mode_b(tp_r: Optional[float] = None, **kw) -> ExitGeometry:
    """33% at 1.5R + 67% runner."""
    return ExitGeometry(
        mode="B_single_scale",
        legs=(ExitLeg(0.33, 1.5), ExitLeg(0.67, None)),
        tp_r=tp_r, **kw,
    )


def _mode_c(tp_r: Optional[float] = None, **kw) -> ExitGeometry:
    """25% at 1R + 25% at 2R + 50% runner."""
    return ExitGeometry(
        mode="C_ladder_1_2",
        legs=(ExitLeg(0.25, 1.0), ExitLeg(0.25, 2.0), ExitLeg(0.50, None)),
        tp_r=tp_r, **kw,
    )


def _mode_d(tp_r: Optional[float] = None, **kw) -> ExitGeometry:
    """33% at 1.5R + 33% at 2.5R + 34% runner."""
    return ExitGeometry(
        mode="D_ladder_1p5_2p5",
        legs=(ExitLeg(0.33, 1.5), ExitLeg(0.33, 2.5), ExitLeg(0.34, None)),
        tp_r=tp_r, **kw,
    )


def _mode_e(trail_atr: float = 1.2, **kw) -> ExitGeometry:
    """ATR trailing only — no partials, no fixed target."""
    return ExitGeometry(
        mode="E_atr_trail",
        legs=(ExitLeg(1.0, None),),
        tp_r=None,
        trail_atr=trail_atr, **kw,
    )


def EXIT_GEOMETRIES(
    tp_r: float = 1.0,
    trail_atr: float = 1.2,
    be_trigger_r: Optional[float] = None,
    be_style: str = "immediate",
    max_bars: int = 48,
) -> Dict[str, ExitGeometry]:
    """The five candidate geometries, built with a shared stop-management policy.

    ``tp_r`` only applies to mode A (and as an optional hard cap for runners);
    the ladders get their levels from the schedule itself.
    """
    common = dict(
        be_trigger_r=be_trigger_r,
        be_style=be_style,
        trail_atr=trail_atr,
        max_bars=max_bars,
    )
    return {
        "A_fixed_tp": _mode_a(tp_r=tp_r, **common),
        "B_single_scale": _mode_b(**common),
        "C_ladder_1_2": _mode_c(**common),
        "D_ladder_1p5_2p5": _mode_d(**common),
        # ``common`` already carries trail_atr, so it must not be passed again.
        "E_atr_trail": _mode_e(**common),
    }


def geometry_modes() -> List[str]:
    return ["A_fixed_tp", "B_single_scale", "C_ladder_1_2",
            "D_ladder_1p5_2p5", "E_atr_trail"]


def build_exit_geometry(
    mode: str,
    *,
    tp_r: Optional[float] = 1.0,
    trail_atr: Optional[float] = 1.5,
    be_trigger_r: Optional[float] = None,
    be_style: str = "immediate",
    max_bars: int = 48,
    trail_activation_r: float = 2.0,
) -> ExitGeometry:
    """Resolve a mode name into a concrete geometry.

    Used by BacktestEngine so live/backtest execution and the calibration
    harness run the SAME schedule — that shared schedule is what makes the
    out-of-sample number predictive of the engine.

    ``trail_atr = None`` disables the runner trail. ``ExitGeometry.to_policy``
    implements that by pushing ``trail_activation_r`` to 1e9, which is the same
    convention ``jarvis.backtesting.trade_simulator.Geometry.to_policy`` uses.
    Callers must pass ``None`` through rather than substituting a default, or the
    engine and the calibrator will trade different exit schedules.
    """
    geoms = EXIT_GEOMETRIES(
        tp_r=tp_r if tp_r is not None else 1.0,
        trail_atr=trail_atr,
        be_trigger_r=be_trigger_r,
        be_style=be_style,
        max_bars=max_bars,
    )
    g = geoms.get(mode)
    if g is None:
        return geoms["A_fixed_tp"]
    # Honour a per-profile trail activation override.
    if trail_activation_r is not None and g.trail_activation_r != trail_activation_r:
        g = ExitGeometry(
            mode=g.mode, legs=g.legs, tp_r=g.tp_r,
            be_trigger_r=g.be_trigger_r, be_style=g.be_style,
            trail_atr=g.trail_atr, trail_activation_r=trail_activation_r,
            max_bars=g.max_bars,
        )
    return g


def simulate_exit_geometry(
    *,
    bars: Any,
    entry_idx: int,
    side: str,
    fill: float,
    sl_initial: float,
    geom: ExitGeometry,
    cost_price_equiv: float = 0.0,
    slippage_price_equiv: float = 0.0,
    regime: str = "UNKNOWN",
    strategy: str = "UNKNOWN",
) -> Optional[Dict[str, Any]]:
    """Replay one entry under a full scale-out geometry.

    Returns a dict with the realised R (net of cost), the legs that filled,
    MFE/MAE in R, breakeven/trail flags, and the exit reason — or ``None`` if the
    trade is degenerate (no forward bars, zero risk).
    """
    high = bars.high
    low = bars.low
    close = bars.close
    atr = bars.atr
    n = bars.n

    risk_dist = abs(fill - sl_initial)
    if risk_dist <= 0 or entry_idx >= n - 1:
        return None

    is_buy = str(side).upper().startswith("BUY")
    direction = 1.0 if is_buy else -1.0
    inv_risk = 1.0 / risk_dist

    # Working state
    current_sl = float(sl_initial)
    remaining_pct = 1.0
    booked_r = 0.0          # R already banked, weighted by closed fraction
    be_locked = False
    trail_active = False
    legs_taken: List[Dict[str, Any]] = []
    pending_leg = 0         # index into legs
    mfe = 0.0
    mae = 0.0
    max_range_atr = 0.0   # widest single bar as a multiple of ATR — spike detector
    exit_reason = "TIME_STOP"

    tp_price = None
    if geom.tp_r is not None:
        tp_price = fill + direction * geom.tp_r * risk_dist

    for j in range(entry_idx + 1, n):
        h = high[j]
        lo = low[j]
        a = float(atr[j]) if atr is not None else 0.0
        # The stop resting when this bar OPENED. BE/trail below ratchet off this
        # bar's high/close; testing that new level against this bar's low assumed
        # the high printed first (same-bar look-ahead). Matches engine.py.
        bar_start_sl = current_sl

        # Track excursions on the whole move from entry.
        fav = (h - fill) * direction
        adv = (fill - lo) * direction
        if fav > mfe:
            mfe = fav
        if adv > mae:
            mae = adv
        if a > 0:
            rng = (h - lo) / a
            if rng > max_range_atr:
                max_range_atr = rng

        r_now = mfe * inv_risk  #保守: use best favourable excursion so far

        # ── 1. Scale-out rungs (targets fill at their level) ────────────────
        while pending_leg < len(geom.legs):
            leg = geom.legs[pending_leg]
            if leg.is_runner or leg.r is None:
                break
            if r_now < leg.r:
                break
            # Conservative: if this bar ALSO spans the stop, the stop fills first.
            stop_hit = (lo <= current_sl) if is_buy else (h >= current_sl)
            if stop_hit:
                break
            close_pct = min(leg.pct, remaining_pct)
            if close_pct <= 0:
                pending_leg += 1
                continue
            booked_r += float(leg.r) * close_pct
            remaining_pct -= close_pct
            legs_taken.append({
                "leg": pending_leg, "pct": close_pct, "r": float(leg.r),
                "bar": j, "reason": "SCALEOUT",
            })
            pending_leg += 1
            # Banking a leg is the proof the trade works -> unlock breakeven.
            if geom.be_trigger_r is not None and geom.be_style == "delayed":
                be_locked = True

        # ── 2. Breakeven lock ──────────────────────────────────────────────
        if (not be_locked) and geom.be_trigger_r is not None and r_now >= geom.be_trigger_r:
            be_locked = True
        if be_locked:
            if geom.be_style == "atr_offset" and a > 0:
                be_level = fill + direction * 0.25 * a
            else:
                be_level = fill
            if is_buy:
                if be_level > current_sl:
                    current_sl = be_level
            else:
                if be_level < current_sl:
                    current_sl = be_level

        # ── 3. ATR trail on the runner ─────────────────────────────────────
        if geom.trail_atr is not None and a > 0 and r_now >= geom.trail_activation_r:
            trail_active = True
            trail_sl = (close[j] - a * geom.trail_atr) if is_buy else (close[j] + a * geom.trail_atr)
            if is_buy:
                if trail_sl > current_sl and trail_sl < close[j]:
                    current_sl = trail_sl
            else:
                if trail_sl < current_sl and trail_sl > close[j]:
                    current_sl = trail_sl

        # ── 4. Stop test FIRST (conservative intrabar ordering) ─────────────
        stop_hit = (lo <= bar_start_sl) if is_buy else (h >= bar_start_sl)
        if stop_hit:
            from jarvis.backtesting.trade_simulator import stop_fill
            _o = bars.open[j] if getattr(bars, "open", None) is not None else None
            exit_price = stop_fill(bar_start_sl, _o, is_buy) - direction * slippage_price_equiv
            remaining_r = (exit_price - fill) * direction * inv_risk
            booked_r += remaining_r * remaining_pct
            exit_reason = "BE_SL" if be_locked else ("TRAIL_SL" if trail_active else "SL")
            return _pack(fill, exit_price, sl_initial, current_sl, risk_dist, booked_r,
                         cost_price_equiv, legs_taken, be_locked, trail_active,
                         mfe, mae, max_range_atr, inv_risk, exit_reason, j, entry_idx, regime, strategy, geom)

        # ── 5. Final hard target on the runner ─────────────────────────────
        if tp_price is not None and remaining_pct > 0:
            tpHit = (h >= tp_price) if is_buy else (lo <= tp_price)
            if tpHit:
                remaining_r = (tp_price - fill) * direction * inv_risk
                booked_r += remaining_r * remaining_pct
                legs_taken.append({
                    "leg": pending_leg, "pct": remaining_pct, "r": remaining_r,
                    "bar": j, "reason": "TP",
                })
                remaining_pct = 0.0
                return _pack(fill, tp_price, sl_initial, current_sl, risk_dist, booked_r,
                             cost_price_equiv, legs_taken, be_locked, trail_active,
                             mfe, mae, max_range_atr, inv_risk, "TP", j, entry_idx, regime, strategy, geom)

        # ── 6. Time stop ───────────────────────────────────────────────────
        if (j - entry_idx) >= geom.max_bars:
            exit_price = close[j]
            remaining_r = (exit_price - fill) * direction * inv_risk
            booked_r += remaining_r * remaining_pct
            return _pack(fill, exit_price, sl_initial, current_sl, risk_dist, booked_r,
                         cost_price_equiv, legs_taken, be_locked, trail_active,
                         mfe, mae, max_range_atr, inv_risk, "TIME_STOP", j, entry_idx, regime, strategy, geom)

    # Ran out of data
    exit_price = close[n - 1]
    remaining_r = (exit_price - fill) * direction * inv_risk
    booked_r += remaining_r * remaining_pct
    return _pack(fill, exit_price, sl_initial, current_sl, risk_dist, booked_r,
                 cost_price_equiv, legs_taken, be_locked, trail_active,
                 mfe, mae, max_range_atr, inv_risk, "CLOSE_AT_END", n - 1, entry_idx, regime, strategy, geom)


def _pack(fill, exit_price, sl_initial, sl_final, risk_dist, booked_r,
          cost_price_equiv, legs_taken, be_locked, trail_active,
          mfe, mae, max_range_atr, inv_risk, reason, exit_idx, entry_idx,
          regime, strategy, geom):
    pnl_r = booked_r - (cost_price_equiv / risk_dist)
    return {
        "entry": float(fill),
        "exit": float(exit_price),
        "sl_initial": float(sl_initial),
        "sl_final": float(sl_final),
        "risk_dist": float(risk_dist),
        "pnl_r": float(pnl_r),
        "gross_r": float(booked_r),
        "is_win": bool(pnl_r > 0),
        "exit_reason": reason,
        "legs": legs_taken,
        "n_legs": len(legs_taken),
        "be_locked": bool(be_locked),
        "trail_active": bool(trail_active),
        "mfe_r": float(mfe * inv_risk),
        "mae_r": float(mae * inv_risk),
        "max_range_atr": float(max_range_atr),
        "bars_held": int(exit_idx - entry_idx),
        "regime": regime,
        "strategy": strategy,
        "mode": geom.mode,
        "geometry_key": geom.key(),
    }


def geometry_from_profile(wr_profile: Any) -> "ExitGeometry":
    """The validated base geometry a calibrated profile was scored on.

    Shared by BacktestEngine and the live exit path so both execute the SAME
    schedule the out-of-sample expectancy was measured on. ``trail_atr=None``
    is passed through (no runner trail), never defaulted.
    """
    geom = wr_profile.geometry
    trail = getattr(geom, "trail_atr", None)
    return build_exit_geometry(
        getattr(wr_profile, "geometry_mode", "A_fixed_tp"),
        tp_r=float(geom.tp_r) if (geom and geom.tp_r is not None) else 1.0,
        trail_atr=None if trail is None else float(trail),
        be_trigger_r=getattr(geom, "be_trigger_r", None),
        trail_activation_r=float(getattr(geom, "trail_activation_r", 2.0) or 2.0),
        max_bars=int(geom.max_bars) if geom else 48,
    )


_LIVE_PROFILES: Optional[Dict[str, Any]] = None

# Deployment bar: asset-class aware out-of-sample evidence hurdles
OOS_HURDLES: Dict[str, Dict[str, float]] = {
    "CRYPTO": {"min_trades": 10.0, "min_expectancy_r": 0.020},
    "COMMODITY": {"min_trades": 50.0, "min_expectancy_r": 0.020},
    "FOREX": {"min_trades": 25.0, "min_expectancy_r": 0.015},
    "INDEX": {"min_trades": 30.0, "min_expectancy_r": 0.020},
    "DEFAULT": {"min_trades": 25.0, "min_expectancy_r": 0.015},
}

MIN_OOS_EXPECTANCY_R = 0.015
MIN_OOS_TRADES = 25
HOLDOUT_MIN_TRADES = 10


def live_profile(symbol: str) -> Optional[Any]:
    """The calibrated profile the LIVE engine trades `symbol` on, or None when the
    calibrated policy is off, we are in a backtest, or no profile exists."""
    try:
        from jarvis.config.runtime import is_offline
        from jarvis.config.settings import SETTINGS
        if is_offline() or not bool(getattr(SETTINGS.trading, "use_calibrated_entry_policy", False)):
            return None
    except Exception:  # noqa: BLE001
        return None
    return _stamped_profile(symbol)


def _stamped_profile(symbol: str) -> Optional[Any]:
    """The symbol's profile (with its out-of-sample and holdout stamps) whether or not the
    calibrated entry policy is on: the deployment gate judges the evidence either way."""
    global _LIVE_PROFILES
    try:
        from jarvis.intelligence.winrate_targeting import load_profiles
        _LIVE_PROFILES = load_profiles()  # mtime-cached inside load_profiles
        from jarvis.data.symbol_registry import resolve
        return _LIVE_PROFILES.get(str(resolve(symbol).canonical).upper()) or _LIVE_PROFILES.get(str(symbol).upper())
    except Exception:  # noqa: BLE001
        return None


def live_exit_geometry(symbol: str) -> Optional["ExitGeometry"]:
    """Calibrated geometry for live trading, or None (then the legacy style-profile exits apply)."""
    prof = live_profile(symbol)
    try:
        return geometry_from_profile(prof) if prof is not None else None
    except Exception:  # noqa: BLE001 - exits must keep working on the legacy policy
        return None


_ENGINE_EVIDENCE: Dict[str, Any] = {"key": None, "rows": None, "payload": None}
_STYLE_ALIASES = {"DAY": "DAY_TRADING", "INTRADAY": "DAY_TRADING"}


def _engine_evidence(symbol: str) -> Optional[Dict[str, Dict[str, Any]]]:
    """{style: holdout row} for `symbol` from the engine-in-the-loop holdout report, or None.

    The report is the ACTIVE version of the governed evidence (jarvis.learning.evidence: frozen
    from reports/mode_backtest_report.json on first use, changed only through promotion), and
    counts as gate evidence only when it says it is a holdout run (`holdout_window`); the legacy
    in-sample report and a missing file return None. Evidence measured on another exit policy,
    or older than gates.evidence_max_age_days, refuses every cell (EVIDENCE_MISMATCH / _STALE)."""
    import os
    try:
        from jarvis.data.symbol_registry import resolve
        from jarvis.learning import evidence as _ev
        path = _ev.active_file()
        key = (path, os.path.getmtime(path)) if path and os.path.exists(path) else None
        if key != _ENGINE_EVIDENCE["key"]:
            payload = _ev.load(path) if key else None
            rows = None
            if payload and payload.get("holdout_window"):
                rows = {}
                for (sym, st), r in _ev.cells(payload).items():
                    rows.setdefault(sym, {})[st] = r
            _ENGINE_EVIDENCE.update(key=key, rows=rows, payload=payload)
        rows = _ENGINE_EVIDENCE["rows"]
        if rows is None:
            return None
        out = rows.get(str(resolve(symbol).canonical).upper()) or rows.get(str(symbol).upper()) or {}
        bad = _ev.integrity_refusal(_ENGINE_EVIDENCE["payload"])
        return {st: {**r, "refused": bad} for st, r in out.items()} if bad else out
    except Exception:  # noqa: BLE001 - unreadable evidence falls back to the stamped profile
        return None


def cell_refusal(symbol: str, style: str, row: Optional[Dict[str, Any]], min_trades: int,
                 min_exp: float) -> Optional[str]:
    """Why one engine-evidence cell may not trade, or None. A row marked `refused` (live drift,
    the promotion rule, stale or mismatched evidence) is refused with that reason verbatim."""
    if row is None:
        return f"STYLE_HOLDOUT_GATE: {symbol} {style} has no engine holdout evidence"
    if row.get("refused"):
        return str(row["refused"])
    n, e = int(row.get("trades") or 0), float(row.get("expectancy_r") or 0.0)
    if n < min_trades or e < min_exp:
        return (f"STYLE_HOLDOUT_GATE: {symbol} {style} engine holdout {e:+.3f}R over {n} trades "
                f"(needs >= {min_exp:+.3f}R over >= {min_trades})")
    # A holdout win after a train loss is a sign flip between regimes, not a stable edge.
    tn, te = int(row.get("train_trades") or 0), row.get("train_expectancy_r")
    # Fail closed: no train window (SCALP) or too few train trades is not evidence of a stable edge.
    if te is None or tn < HOLDOUT_MIN_TRADES:
        return (f"STYLE_TRAIN_GATE: {symbol} {style} has insufficient train evidence ({tn} trades, needs "
                f">= {HOLDOUT_MIN_TRADES}) behind its holdout {e:+.3f}R")
    if float(te) < 0.0:
        return (f"STYLE_TRAIN_GATE: {symbol} {style} lost on the train window ({float(te):+.3f}R over {tn} trades) "
                f"before its holdout {e:+.3f}R")
    return None


def _hurdle(symbol: str) -> tuple:
    asset_cls = "DEFAULT"
    try:
        from jarvis.data.symbol_registry import resolve
        spec = resolve(symbol)
        if spec and getattr(spec, "asset_class", None):
            asset_cls = str(spec.asset_class).upper()
    except Exception:
        pass
    hurdle = OOS_HURDLES.get(asset_cls, OOS_HURDLES.get("DEFAULT", {"min_trades": MIN_OOS_TRADES, "min_expectancy_r": MIN_OOS_EXPECTANCY_R}))
    return int(hurdle.get("min_trades", MIN_OOS_TRADES)), float(hurdle.get("min_expectancy_r", MIN_OOS_EXPECTANCY_R))


def _evidence_refusal(symbol: str, style: Optional[str] = None) -> Optional[str]:
    """Why `symbol` (optionally in trade `style`) may not trade live, or None if it may.

    The gate judges the evidence of the policy that actually trades:
      * calibrated entry policy ON  -> the calibrated profile's out-of-sample and holdout stamps;
      * calibrated entry policy OFF -> the engine-in-the-loop holdout per symbol x style
        (reports/mode_backtest_report.json, run on the live exit policy), when that report exists;
        a style cell must clear the asset-class hurdle, and with no style given at least one cell must.
    With no engine evidence it falls back to the stamped profile, so it is never looser than before.
    A symbol with no evidence at all is refused. Turning the calibrated policy off (4fd416a) used
    to switch this gate off for every symbol."""
    try:
        from jarvis.config.runtime import is_offline
        from jarvis.config.settings import SETTINGS
        if is_offline():
            return None
        calibrated_on = bool(getattr(SETTINGS.trading, "use_calibrated_entry_policy", False))
    except Exception as exc:  # noqa: BLE001 - fail closed: unreadable settings never authorise a trade
        return f"DEPLOYMENT_GATE_UNVERIFIED: settings unavailable ({type(exc).__name__})"
    min_trades, min_exp = _hurdle(symbol)

    ev = None if calibrated_on else _engine_evidence(symbol)
    if ev is not None:
        def _fails(st: str, row: Optional[Dict[str, Any]]) -> Optional[str]:
            return cell_refusal(symbol, st, row, min_trades, min_exp)
        if style:
            st = _STYLE_ALIASES.get(str(style).upper(), str(style).upper())
            return _fails(st, ev.get(st))
        if not ev:
            return f"STYLE_HOLDOUT_GATE: {symbol} has no engine holdout evidence"
        reasons = [_fails(st, row) for st, row in ev.items()]
        return None if any(r is None for r in reasons) else "; ".join(r for r in reasons if r)

    prof = _stamped_profile(symbol)
    if prof is None:
        return f"NO_VALIDATED_PROFILE: {symbol} has no calibrated out-of-sample profile"

    n, e = int(getattr(prof, "oos_trades", 0) or 0), float(getattr(prof, "oos_expectancy_r", 0.0) or 0.0)
    if n < min_trades or e < min_exp:
        return (f"EXPECTANCY_GATE: {symbol} out-of-sample {e:+.3f}R over {n} trades "
                f"(needs >= {min_exp:+.3f}R over >= {min_trades})")
    # Walk-forward holdout (6 months unseen by the calibration): a loss there over enough
    # trades means the calibration does not generalise for this symbol.
    hn, he = int(getattr(prof, "holdout_trades", 0) or 0), getattr(prof, "holdout_expectancy_r", None)
    if he is not None and hn >= HOLDOUT_MIN_TRADES and float(he) <= 0.0:
        return (f"HOLDOUT_GATE: {symbol} walk-forward holdout {float(he):+.3f}R over {hn} trades "
                f"({getattr(prof, 'holdout_window', '')}; needs > 0R over >= {HOLDOUT_MIN_TRADES})")
    return None


_OVERRIDE_CACHE: Dict[tuple, tuple] = {}
_OVERRIDE_LOGGED: Dict[tuple, float] = {}
OVERRIDE_STATS_TTL_SEC = 60.0


def _norm_style(style: Any) -> str:
    st = str(style or "").upper()
    return _STYLE_ALIASES.get(st, st)


def _overrides_for(symbol: str) -> List[Dict[str, Any]]:
    """The operator overrides (settings gates.deployment_overrides) that name `symbol`."""
    from jarvis.config.settings import SETTINGS, reload_deployment_overrides
    from jarvis.data.symbol_registry import resolve
    reload_deployment_overrides()  # an edit to settings.json applies without a restart
    names = {str(symbol).upper(), str(resolve(symbol).canonical).upper()}
    from jarvis.intelligence import calibration
    return [o for o in (getattr(SETTINGS.gates, "deployment_overrides", None) or [])
            if str(o.get("symbol", "")).upper() in names and o.get("style")] + calibration.earned_overrides(names)


def _live_style_r(symbol: str, style: str, since: str) -> tuple:
    """(n, mean R) of live trades in `symbol` x `style` closed since `since`, from executed_trades.
    R = net realised P&L / risk at the entry stop, so costs count. Raises if the DB is unreadable."""
    import sqlite3
    import time as _t
    key = (str(symbol).upper(), style, str(since))
    hit = _OVERRIDE_CACHE.get(key)
    if hit and _t.time() - hit[0] < OVERRIDE_STATS_TTL_SEC:
        return hit[1], hit[2]
    from jarvis.config.paths import resolve_db_path
    from jarvis.data.symbol_registry import resolve
    canon = str(resolve(symbol).canonical).upper()
    from jarvis.analytics.performance import entry_stop_sql
    con = sqlite3.connect(f"file:{resolve_db_path('jarvis_history.db')}?mode=ro", uri=True)
    try:
        rows = con.execute(
            f"SELECT symbol, entry_price, {entry_stop_sql(con)}, volume, realized_pnl, trade_style FROM executed_trades "
            "WHERE closed_at IS NOT NULL AND realized_pnl IS NOT NULL AND closed_at >= ? "
            "AND COALESCE(execution_mode, '') != 'paper'", (str(since),)).fetchall()
    finally:
        con.close()
    from jarvis.analytics.performance import net_r_multiple
    rs = []
    for sym, entry, sl, vol, pnl, st in rows:
        if _norm_style(st) != style or str(resolve(sym).canonical).upper() != canon:
            continue
        r = net_r_multiple(sym, entry, sl, vol, pnl)
        if r is not None:
            rs.append(r)
    n, mean = len(rs), (sum(rs) / len(rs) if rs else 0.0)
    _OVERRIDE_CACHE[key] = (_t.time(), n, mean)
    return n, mean


def _override_verdict(symbol: str, style: str, o: Dict[str, Any], evidence: str) -> Optional[str]:
    """None while the override is on probation and has not failed it; else why it no longer applies."""
    import time as _t
    since = str(o.get("since") or "1970-01-01")
    try:
        n, r = _live_style_r(symbol, style, since)
    except Exception as exc:  # noqa: BLE001 - fail closed: an override is only as good as its stop
        return f"OVERRIDE_UNVERIFIED: {symbol} {style} live record unreadable ({type(exc).__name__}); {evidence}"
    stop_n, stop_r = int(o.get("stop_after_trades", 30) or 30), float(o.get("stop_below_r", -0.10))
    if n >= stop_n and r < stop_r:
        return (f"OVERRIDE_STOPPED: {symbol} {style} live {r:+.3f}R over {n} trades since {since} "
                f"(stop below {stop_r:+.2f}R after {stop_n}); remove or renew gates.deployment_overrides to re-enable")
    k = (str(symbol).upper(), style)
    if _t.time() - _OVERRIDE_LOGGED.get(k, 0.0) > 3600.0:
        _OVERRIDE_LOGGED[k] = _t.time()
        logger.warning("DEPLOYMENT OVERRIDE %s %s (%s): trading despite %s; live %+.3fR over %d since %s",
                       symbol, style, o.get("reason", "operator"), evidence, r, n, since)
    return None


def deployment_refusal(symbol: str, style: Optional[str] = None) -> Optional[str]:
    """Why `symbol` (optionally in trade `style`) may not trade live, or None if it may: the evidence
    gate with its overrides (`_gate_refusal`), then the daily calibration, which can only refuse a
    cell the gate lets through (jarvis.intelligence.calibration; demo engine, once switched on)."""
    why = _gate_refusal(symbol, style)
    if why is None and style:
        try:
            from jarvis.intelligence import calibration
            return calibration.refusal(symbol, style)
        except Exception as exc:  # noqa: BLE001 - a broken calibration file must not stop the gate's own verdict
            logger.warning("calibration verdict unavailable for %s %s: %s", symbol, style, exc)
    return why


def _gate_refusal(symbol: str, style: Optional[str] = None) -> Optional[str]:
    """Why `symbol` (optionally in trade `style`) may not trade live, or None if it may.

    The evidence decides (see `_evidence_refusal`). An operator override in
    settings gates.deployment_overrides can allow one refused symbol x style, on probation:
    once its live trades since `since` reach `stop_after_trades` with mean R below
    `stop_below_r`, the override stops and the evidence refusal stands. Without a style, an
    override that is not stopped counts as a passing cell."""
    evidence = _evidence_refusal(symbol, style)
    # Unverifiable, stale or mismatched evidence is an integrity failure, not a verdict an
    # operator override was written against.
    if evidence is None or evidence.startswith(("DEPLOYMENT_GATE_UNVERIFIED", "EVIDENCE_STALE", "EVIDENCE_MISMATCH")):
        return evidence
    try:
        overrides = _overrides_for(symbol)
    except Exception:  # noqa: BLE001 - no readable override = evidence alone
        return evidence
    want = _norm_style(style) if style else None
    stopped = None
    for o in overrides:
        st = _norm_style(o.get("style"))
        if want is not None and st != want:
            continue
        stopped = _override_verdict(symbol, st, o, evidence)
        if stopped is None:
            return None
    return stopped if (want is not None and stopped) else evidence


def demo_override_allows(symbol: str, style: Optional[str], mt5: Any = None) -> bool:
    """True when a verified demo account has an active, unstopped deployment override for symbol x style."""
    if not style:
        return False
    from jarvis.config.settings import practice_margin_for
    if practice_margin_for(mt5) is None:
        return False
    want = _norm_style(style)
    try:
        overrides = _overrides_for(symbol)
    except Exception:  # noqa: BLE001 - unreadable override fails closed
        return False
    for o in overrides:
        if _norm_style(o.get("style")) != want:
            continue
        if _override_verdict(symbol, want, o, "consistent_gate") is None:
            return True
    return False


def live_target_r(symbol: str) -> Optional[float]:
    """Take-profit distance in R for a live order: the calibrated geometry's target
    (a trail-only runner gets a 10R safety cap), else the profile's fixed_target_r, else None."""
    geom = live_exit_geometry(symbol)
    if geom is not None:
        return float(geom.tp_r) if geom.tp_r is not None else 10.0
    try:
        from jarvis.intelligence.symbol_profile_config import get_symbol_profile_config
        return getattr(get_symbol_profile_config(symbol), "fixed_target_r", None)
    except Exception:  # noqa: BLE001
        return None


def primary_style(symbol: str, skip=()) -> Optional[str]:
    """The one style AUTO may trade for `symbol`: among the styles the gate allows, less `skip` (the
    styles the account cannot carry), the one with the best TRAIN expectancy (never chosen on the
    holdout). None when no engine evidence exists.
    Five styles are five bar sizes of one signal, not five strategies (2026-11-29 audit)."""
    ev = _engine_evidence(symbol)
    if not ev:
        return None
    best, best_te = None, -float("inf")
    for st, row in ev.items():
        if str(st).upper() in skip or deployment_refusal(symbol, st) is not None:
            continue
        te = row.get("train_expectancy_r")
        te = float(te) if te is not None else -float("inf")
        if best is None or te > best_te:
            best, best_te = st, te
    return best
