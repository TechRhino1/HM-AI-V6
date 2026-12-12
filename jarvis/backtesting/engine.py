"""
HM Algo 2.0 - Chronological Event-Driven Backtesting Engine.
Executes historical simulation without lookahead bias, incorporating realistic spreads, commissions, and slippage.
"""
import pandas as pd
import numpy as np
from typing import Dict, List, Any, Optional, ClassVar

from jarvis.market.market_context import MarketContextEngine
from jarvis.intelligence.regime_engine import MarketRegimeClassifier
from jarvis.analysts.parallel_runner import ParallelAnalystCluster
from jarvis.intelligence.decision_engine import DecisionEngine
from jarvis.risk.risk_engine import RiskEngine
from jarvis.data.schemas import AccountSnapshot
from jarvis.data.symbol_registry import resolve as resolve_symbol
from jarvis.backtesting.metrics import PerformanceMetricsCalculator
from jarvis.risk.loss_cooldown import LossCooldownManager
from jarvis.historical.historical_engine import HISTORICAL_DATA_ENGINE
from jarvis.intelligence.symbol_profile_config import get_symbol_profile_config
from jarvis.execution.exit_policy import ExitPolicy, evaluate_exit
from jarvis.backtesting.exit_geometry import geometry_from_profile
from jarvis.backtesting.fills import entry_fill
from jarvis.execution.entry_policy import evaluate_entry
from jarvis.intelligence.score_attrs import calibrated_score
from jarvis.market.data_feed import style_timeframes, normalise_style


# Most bars any role needs from the past (indicators look back <= ~300).
MTF_TAIL_BARS = 500


# Minutes per bar for the frame being stepped (see _run_backtest_impl).
_TF_MINUTES = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}
def bar_spread_pips(bar, spec, fallback: float) -> float:
    """A bar's real spread (MT5 integer points) in the registry's pip unit; `fallback` when missing."""
    try:
        v = float(bar["spread"])
    except (KeyError, TypeError, ValueError):
        return fallback
    if v != v or v <= 0 or not spec.pip_size:   # XM history records 0 where it kept no spread
        return fallback
    return v * 10.0 ** (-int(spec.digits)) / spec.pip_size


# position_monitor's live SCALP_STAGNATION rule: a scalp not in profit after 45 min is closed.
SCALP_STAGNATION_MINUTES = 45
# Live weekend rules (position_monitor.WEEKEND_FLATTEN_MIN, execution_engine.WEEKEND_ENTRY_CUTOFF_MIN;
# a test keeps them equal): no non-crypto entry within 240 min of the symbol's week close, and every
# open trade is flattened within 30 min of it. Without them the evidence measured weekend carries
# live trading no longer takes.
WEEKEND_FLATTEN_MIN = 30.0
WEEKEND_ENTRY_CUTOFF_MIN = 240.0


def weekend_rules(symbol: str, bar_time, next_time, tf_minutes: int):
    """(flatten_now, block_entry) for the bar starting at `bar_time`. Trades exit and enter at the
    bar's end; a gap to `next_time` that reaches the close (missing Friday bars) also flattens."""
    if bar_time is None:
        return False, False
    from jarvis.market.sessions import SessionEngine

    def utc(x):  # bar times are UTC; frames come naive or aware
        t = pd.Timestamp(x)
        return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    end = utc(bar_time) + pd.Timedelta(minutes=tf_minutes)
    to_close = SessionEngine.minutes_to_week_close(symbol, end.to_pydatetime())
    if to_close is None:
        return False, False
    gap = (utc(next_time) - end).total_seconds() / 60.0 if next_time is not None else 0.0
    return (to_close <= WEEKEND_FLATTEN_MIN or gap >= to_close), to_close <= WEEKEND_ENTRY_CUTOFF_MIN


def _utc(x) -> pd.Timestamp:
    t = pd.Timestamp(x)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def rollover_rules(bar_time, next_time, tf_minutes: int):
    """(flatten_now, block_entry) for the bar starting at `bar_time`, mirroring live's rollover rule
    (position_monitor ROLLOVER_FLATTEN: every engine position, crypto included, closes 15 min before
    17:00 New York; orchestrator ROLLOVER_FLAT: no entry within 30 min of it). A bar exits at its close,
    so the trade is flattened at the last close before the flatten instant falls inside the next bar."""
    from jarvis.config.settings import SETTINGS
    from jarvis.market.sessions import next_rollover, ROLLOVER_FLATTEN_MIN, ROLLOVER_ENTRY_CUTOFF_MIN
    if bar_time is None or str(getattr(SETTINGS.monitor_layers, "rollover_flatten", "off")).lower() != "enforce":
        return False, False
    start = _utc(bar_time)
    end = start + pd.Timedelta(minutes=tf_minutes)
    flat_at = _utc(next_rollover(start.to_pydatetime())) - pd.Timedelta(minutes=ROLLOVER_FLATTEN_MIN)
    next_end = (_utc(next_time) if next_time is not None else end) + pd.Timedelta(minutes=tf_minutes)
    to_roll = (_utc(next_rollover(end.to_pydatetime())) - end).total_seconds() / 60.0
    return flat_at < next_end, to_roll <= ROLLOVER_ENTRY_CUTOFF_MIN


def entry_hour_vetoes(symbol: str, bar_time, tf_minutes: int) -> List[str]:
    """Live's hour blackouts (Asian / 21-23 UTC / profile session window) at the fill time, the bar's close."""
    from jarvis.backtesting.signal_scan import live_hour_vetoes
    if bar_time is None:
        return []
    return live_hour_vetoes(symbol, (_utc(bar_time) + pd.Timedelta(minutes=tf_minutes)).hour)

class BacktestEngine:
    def __init__(
        self,
        initial_balance: float = 10000.0,
        risk_per_trade_pct: float = 0.5,
        commission_per_lot: Optional[float] = None,
        slippage_pips: float = 0.5
    ):
        self.initial_balance = initial_balance
        self.risk_per_trade_pct = risk_per_trade_pct
        self.commission_per_lot = commission_per_lot
        self.slippage_pips = slippage_pips

        self._build_components()

    def _build_components(self) -> None:
        """(Re)build every stateful collaborator. Called at construction AND at the start of every
        run: a reused engine carried regime hysteresis, analyst/decision caches, circuit-breaker
        pauses and drawdown days from the previous run, so the same data traded 0, 1, 2 times on
        successive runs of one engine."""
        self.context_engine = MarketContextEngine()
        self.regime_classifier = MarketRegimeClassifier()
        self.analyst_cluster = ParallelAnalystCluster(parallel=False)
        # No point-in-time economic calendar exists for historical bars. Without
        # this the macro analyst fell back to TODAY's live calendar, scoring every
        # historical bar against this week's events (-5 per upcoming USD HIGH
        # event) — a bias that also made identical backtests differ day to day.
        self.analyst_cluster.macro_analyst.news_calendar = []
        # AI8: a simulation must not be decided by weights learned from live trading.
        #
        # `DecisionEngine` owns every component on the decision path that is stateful
        # against disk - `OnlineMLPredictor` (learned weights), `MetaLabeler` and
        # `ConfidenceCalibrationEngine` (fitted models), `SelfLearningEngine` (reads
        # the live trade journal) and `RealtimeOptimizer` (shifts the gate thresholds
        # from realised P&L) - and every one of them loads EAGERLY, in its own
        # constructor. So entering offline_mode() only around run_backtest() is too
        # late: the live state is already in memory by then.
        #
        # Measured on this machine: the predictor woke up with 199 live training
        # steps and weights [0.363, 0.312, 0.162, 0.227] where the neutral prior is
        # [0.35, 0.25, 0.15, 0.20] / 10 steps; and SelfLearningEngine reported a
        # 0.9 regime multiplier and a 25-sample 0.39 win rate from today's journal
        # instead of the neutral 1.0 / 0 / 0.50. A backtest of June was therefore
        # being decided by trades that happened in September.
        #
        # The other four collaborators are deliberately NOT wrapped: they were
        # checked and read no disk at all.
        from jarvis.config.runtime import offline_mode

        with offline_mode():
            # Phase 1: Pass neutral components to DecisionEngine for backtest isolation
            from jarvis.learning.online_ml_predictor import OnlineMLPredictor
            from jarvis.intelligence.self_learning import SelfLearningEngine
            from jarvis.intelligence.meta_labeler import MetaLabeler
            from jarvis.intelligence.realtime_optimizer import RealtimeOptimizer
            from jarvis.intelligence.meta_labeler import MetaLabeler

            # Create neutral components for backtest
            neutral_ml = OnlineMLPredictor()
            # Provide full 28-dimensional neutral weights (matching FEATURE_NAMES length)
            neutral_ml.weights = np.array([
                0.35,   # 1. momentum_trend_score
                0.25,   # 2. adx_strength
                0.15,   # 3. rsi_distance
                0.20,   # 4. rsi_divergence
                -0.15,  # 5. volatility_atr_ratio
                0.10,   # 6. bollinger_bandwidth
                -0.40,  # 7. spread_friction_ratio
                0.35,   # 8. structure_alignment
                0.25,   # 9. bos_choch_signal
                0.20,   # 10. discount_premium_alignment
                0.30,   # 11. liquidity_sweep_alignment
                0.30,   # 12. order_block_fvg_confluence
                0.30,   # 13. mtf_confluence_score
                0.20,   # 14. session_prime_flag
                0.25,   # 15. killzone_active_flag
                0.30,   # 16. regime_trend_alignment
                0.15,   # 17. regime_volatility_state
                -0.35,  # 18. adversarial_penalty
                0.15,   # 19. risk_reward_ratio
                0.10,   # 20. trade_style_encoding
                0.15,   # 21. strategy_type_score
                0.25,   # 22. order_flow_imbalance
                0.10,   # 23. vwap_distance_normalized
                0.25,   # 24. confluence_master_score
                0.25,   # 25. order_book_imbalance
                0.10,   # 26. vpin_toxicity
                -0.15,  # 27. parkinson_vol_ratio
                0.10,   # 28. cvd_divergence_signal
            ], dtype=float)
            neutral_ml.step = 10
            neutral_ml.training_steps = 10
            neutral_ml.is_fitted = False

            neutral_self_learning = SelfLearningEngine()
            neutral_self_learning.regime_multipliers = {}
            neutral_self_learning.pattern_memory = {}

            neutral_meta_labeler = MetaLabeler()
            neutral_meta_labeler.model = None

            neutral_realtime = RealtimeOptimizer()
            neutral_realtime.adjustments = {}

            self.decision_engine = DecisionEngine(
                ml_predictor=neutral_ml,
                self_learning=neutral_self_learning,
                meta_labeler=neutral_meta_labeler,
                realtime_optimizer=neutral_realtime,
                recent_win_rate_fn=lambda: None,  # No recent win rate in backtest
            )
        self.risk_engine = RiskEngine(max_risk_per_trade_pct=self.risk_per_trade_pct, is_backtest=True)

    def _calc_commission(self, symbol: str, lots: float, price: float = 0.0) -> float:
        cfg = get_symbol_profile_config(symbol)
        comm_per_lot = getattr(cfg, "commission_per_lot", None)
        # A non-zero profile commission wins. A 0.0 profile falls back only to an EXPLICIT constructor value
        # (callers modelling another account); by default it is the account's real figure: XM Ultra Low
        # charges none (0 commission on all 7,041 deals of the audited account, cost audit 2026-12-03).
        if comm_per_lot is None or float(comm_per_lot) == 0.0:
            comm_per_lot = float(self.commission_per_lot) if self.commission_per_lot is not None else 0.0
        return round(lots * float(comm_per_lot), 4)

    # How many bars of each role the context builder gets. Matches the legacy
    # resample path (primary 300, context 100, macro 50) so the two paths feed
    # the engines comparable amounts of history.
    _ROLE_LOOKBACK: ClassVar[Dict[str, int]] = {"primary": 300, "context": 100, "macro": 50, "setup": 100, "timing": 100}

    @staticmethod
    def _prepare_mtf(
        mtf_source: Optional[Dict[str, pd.DataFrame]],
        role_tf: Dict[str, str],
    ) -> Dict[str, Any]:
        """Pre-index real per-timeframe frames for O(log n) slicing inside the loop.

        A boolean-mask slice per bar would be O(bars x rows) - quadratic, and
        fatal at M5 scale (35000 bars). Each frame is instead reduced to its
        close-time array once, so the loop only ever does a binary search.

        "Close time" is bar_start + timeframe_duration; a bar is only visible
        to a decision once that moment has passed. Using the bar start would
        let a partially-formed H4/D1 bar contribute its future close.
        """
        if not mtf_source:
            return {}
        try:
            from jarvis.data.mt5_history import TIMEFRAME_MINUTES
        except Exception:  # pragma: no cover - MetaTrader5 optional
            TIMEFRAME_MINUTES = {"M1": 1, "M5": 5, "M15": 15, "M30": 30,
                                 "H1": 60, "H4": 240, "D1": 1440}
        prepared: Dict[str, Any] = {}
        for tf in set(role_tf.values()):
            df = mtf_source.get(tf)
            if df is None or len(df) == 0 or "time" not in df.columns:
                continue
            d = df.copy()
            starts = pd.to_datetime(d["time"])
            done = (starts + pd.Timedelta(minutes=TIMEFRAME_MINUTES.get(tf, 60)))
            d["_done_ns"] = done.values.astype("datetime64[ns]")
            d = d.sort_values("_done_ns").reset_index(drop=True)
            prepared[tf] = (d, d["_done_ns"].values)
        return prepared

    def _slice_mtf(
        self,
        prepared: Dict[str, Any],
        role_tf: Dict[str, str],
        bar_time: Any,
    ) -> Dict[str, pd.DataFrame]:
        """Role->frame dict of completed bars at ``bar_time``, from real data."""
        try:
            cutoff = pd.Timestamp(bar_time).tz_localize(None) if pd.Timestamp(bar_time).tzinfo else pd.Timestamp(bar_time)
        except Exception:
            return {}
        cutoff = cutoff.to_datetime64().astype("datetime64[ns]")

        slices: Dict[str, pd.DataFrame] = {}
        for role, tf in role_tf.items():
            if tf not in prepared:
                continue
            frame, done_ns = prepared[tf]
            # Binary search + bounded tail: the boolean mask + full copy was
            # O(history) per bar, i.e. quadratic over a run.
            idx = int(np.searchsorted(done_ns, cutoff, side="right"))
            if idx == 0:
                continue
            slices[role] = frame.iloc[max(0, idx - MTF_TAIL_BARS):idx].copy()
        return slices

    def run_backtest(
        self,
        df_h1: Optional[pd.DataFrame] = None,
        symbol: str = "XAUUSD",
        trade_style: Optional[str] = None,
        spread_pips: float = 2.0,
        wr_profile: Optional[Any] = None,
        start_bar_idx: int = 60,
        timeframe: str = "H1",
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Run a full backtest on the given H1 DataFrame under hermetic offline mode."""
        if df_h1 is None or (isinstance(df_h1, pd.DataFrame) and df_h1.empty):
            from jarvis.historical.historical_engine import HISTORICAL_DATA_ENGINE
            df_h1 = HISTORICAL_DATA_ENGINE.get_market_data(
                symbol=symbol,
                timeframe=timeframe,
                start=kwargs.get("start_date"),
                end=kwargs.get("end_date"),
                auto_download=True,
            )
        from jarvis.config.runtime import offline_mode
        with offline_mode():
            return self._run_backtest_impl(
                df_h1=df_h1,
                symbol=symbol,
                trade_style=trade_style,
                spread_pips=spread_pips,
                wr_profile=wr_profile,
                start_bar_idx=start_bar_idx,
                timeframe=timeframe,
                **kwargs,
            )

    def _run_backtest_impl(
        self,
        df_h1: Optional[pd.DataFrame] = None,
        symbol: str = "XAUUSD",
        trade_style: Optional[str] = None,
        spread_pips: float = 2.0,
        wr_profile: Optional[Any] = None,
        start_bar_idx: int = 60,
        timeframe: str = "H1",
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Implementation of full backtest on the given H1 DataFrame."""
        from jarvis.backtesting.metrics import PerformanceMetricsCalculator
        from jarvis.historical.historical_engine import HISTORICAL_DATA_ENGINE
        self._build_components()   # every run starts from the same state as a fresh engine
        ver = HISTORICAL_DATA_ENGINE.get_dataset_version(symbol, timeframe=timeframe) or 1
        if df_h1 is None or len(df_h1) < 20:
            return {
                "symbol": symbol,
                "metrics": PerformanceMetricsCalculator.calculate_metrics([], self.initial_balance),
                "trades": [],
                "final_balance": self.initial_balance,
                "rejection_stats": {},
                "skipped_min_lot": 0,
                "dataset_version": ver,
            }
        # Resample higher timeframes once, outside the hot loop.
        time_col = df_h1["time"] if "time" in df_h1.columns else df_h1.index
        full_df_indexed = df_h1.set_index(pd.to_datetime(time_col)).sort_index()
        agg_dict = {
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "tick_volume": "sum",
            "spread": "last",
            "atr": "last",
        }
        if "spread" not in full_df_indexed.columns:
            agg_dict.pop("spread", None)
        if "atr" not in full_df_indexed.columns:
            agg_dict.pop("atr", None)
        if "tick_volume" not in full_df_indexed.columns:
            agg_dict.pop("tick_volume", None)
        if "volume" in full_df_indexed.columns:
            agg_dict["volume"] = "sum"

        # label="right" stamps each bucket with its CLOSE time, so the
        # `time <= bar_time` filter can only admit a bucket that has already
        # finished. With pandas' default label="left" the bucket is stamped
        # with its open, and an in-progress H4/D1 bar - which in a
        # full-series resample already contains its future bars - was
        # visible to the decision. _prepare_mtf/_slice_mtf do the equivalent
        # on the real-MTF path with an explicit close time.
        full_df_h4 = full_df_indexed.resample("4h", closed="left", label="right").agg(agg_dict).dropna().reset_index()
        full_df_d1 = full_df_indexed.resample("1D", closed="left", label="right").agg(agg_dict).dropna().reset_index()
        if "index" in full_df_h4.columns and "time" not in full_df_h4.columns:
            full_df_h4.rename(columns={"index": "time"}, inplace=True)
        if "index" in full_df_d1.columns and "time" not in full_df_d1.columns:
            full_df_d1.rename(columns={"index": "time"}, inplace=True)
        # (A stray `else: full_df_h4 = full_df_d1 = None` here bound to the rename
        # `if`, so whenever the column was already "time" - always - the legacy
        # path silently ran with NO H4/D1 context.)

        # ── Style-aware real MTF context ────────────────────────────────────
        # When a trade style is supplied the engine reproduces the live path:
        # the style picks the role->timeframe map and each role is sliced from
        # real per-timeframe bars. Slices use COMPLETED bars only (a bar is
        # visible once its own close time has passed), so no partially-formed
        # higher-timeframe bar leaks future prices into the decision.
        active_style = normalise_style(trade_style) if trade_style else None
        role_tf = style_timeframes(active_style) if active_style else None
        # Real per-timeframe bars when the caller supplies them (mtf_frames=
        # {"M5": df, "M15": df, ...}); otherwise every role falls back to the H1
        # frame, which is what all runs did before (M5/M15 roles saw H1 bars).
        real_frames = kwargs.get("mtf_frames") or {}
        mtf_source = (
            {tf: real_frames.get(tf, full_df_indexed) for tf in set(role_tf.values())} if role_tf else {}
        )
        mtf_prepared = self._prepare_mtf(mtf_source, role_tf) if role_tf else {}

        spec = resolve_symbol(symbol)
        actual_slippage_delta = self.slippage_pips * spec.pip_size
        # Bar length of the frame being stepped. It was hard-coded to 60, so an M5
        # run aged trades 12x too fast (the 90-min scalp time stop fired after
        # 2 bars). Bar-counted limits below were calibrated on H1 and are scaled
        # to the real bar length with _bar_scale.
        _tf_minutes = int(_TF_MINUTES.get(str(timeframe or "H1").upper(), 60))
        from jarvis.config.settings import SETTINGS as _S
        _scalp_stag_min = int(getattr(_S.trading, "scalp_stagnation_minutes", SCALP_STAGNATION_MINUTES))  # 0 = off
        _pb = kwargs.get("per_bar_spread")   # an evidence run can ask for the bars' real spread outright
        _per_bar = bool(getattr(_S.trading, "backtest_per_bar_spread", False) if _pb is None else _pb)             and "spread" in df_h1.columns
        _bar_scale = 60.0 / _tf_minutes

        cooldown_mgr = LossCooldownManager()
        cooldown_mgr.set_clock(lambda: 0)  # No wall-clock in backtest

        trades = []
        rejection_stats = {}
        open_trade = None
        balance = self.initial_balance
        total_bars = len(df_h1)
        effective_start = max(10, int(start_bar_idx if start_bar_idx is not None else 60))  # warmup bars

        skipped_min_lot = 0
        verifier_would_block: Dict[str, int] = {}
        rejection_stats = {}

        for i in range(effective_start, total_bars - 1):
            window_start = max(0, i - 300)
            history_slice = df_h1.iloc[window_start:i]
            current_bar = df_h1.iloc[i]
            next_bar = df_h1.iloc[i + 1]
            bar_spread = bar_spread_pips(current_bar, spec, spread_pips) if _per_bar else spread_pips
            fill_spread = bar_spread_pips(next_bar, spec, spread_pips) if _per_bar else spread_pips

            bar_time = current_bar.get("time") if "time" in current_bar else None
            if bar_time is None and isinstance(df_h1.index, pd.DatetimeIndex):
                # A frame indexed by time (no 'time' column) left the risk clock on wall time,
                # so circuit-breaker pauses depended on machine speed (the hermetic-test flake).
                bar_time = df_h1.index[i]
            next_time = (next_bar.get("time") if "time" in next_bar else
                         (df_h1.index[i + 1] if isinstance(df_h1.index, pd.DatetimeIndex) else None))
            _wk_flatten, _wk_no_entry = weekend_rules(symbol, bar_time, next_time, _tf_minutes)
            _ro_flatten, _ro_no_entry = rollover_rules(bar_time, next_time, _tf_minutes)
            b_date = None
            if bar_time is not None:
                b_date = bar_time.date() if hasattr(bar_time, "date") else None
                if b_date is not None and b_date != cooldown_mgr.current_date:
                    cooldown_mgr.reset_daily(b_date)
                # Advance the risk clock to BAR time. Circuit-breaker pauses
                # (45/60 min) and risk-reservation TTLs were otherwise measured
                # against real CPU seconds, so whether a pause had expired
                # depended on machine speed and backtest trade counts varied run
                # to run (USDJPY 53 vs 63, XAUUSD 97 vs 84 on identical inputs).
                try:
                    _bar_ts = float(pd.Timestamp(bar_time).timestamp())
                except Exception:
                    _bar_ts = None
                if _bar_ts is not None:
                    self.risk_engine.set_clock(lambda t=_bar_ts: t)
                cooldown_mgr.tick_bar()

            # 1. Manage existing open trade with institutional partial TP & dynamic trailing
            if open_trade:
                high = float(current_bar["high"])
                low = float(current_bar["low"])
                atr = float(current_bar.get("atr", current_bar.get("ATR", (high - low) if (high - low) > 0 else 1.0)))

                mfe = max(open_trade.get("mfe", 0.0),
                          high - open_trade["entry"] if open_trade["type"] == "BUY" else open_trade["entry"] - low)
                mae = max(open_trade.get("mae", 0.0),
                          open_trade["entry"] - low if open_trade["type"] == "BUY" else high - open_trade["entry"])
                open_trade["mfe"] = mfe
                open_trade["mae"] = mae
                open_trade["bars_held"] = open_trade.get("bars_held", 0) + 1

                # 1.1 Time stop: flatten dead trades (regime-aware).
                if open_trade.get("max_bars"):
                    stag_limit = int(open_trade["max_bars"])
                else:
                    regime_str = str(open_trade.get("regime", "")).upper()
                    # Determine if symbol is crypto
                    is_crypto_sym = "BTC" in symbol.upper() or "ETH" in symbol.upper() or "SOL" in symbol.upper()
                    base_stag = 24 if is_crypto_sym else 16
                    if any(r in regime_str for r in ["RANGE", "CONSOLIDATION", "COMPRESSION"]):
                        stag_limit = max(8, base_stag // 2)
                    elif any(r in regime_str for r in ["TREND", "BREAKOUT"]):
                        stag_limit = int(base_stag * 1.25)
                    else:
                        stag_limit = base_stag
                    stag_limit = max(1, int(round(stag_limit * _bar_scale)))  # H1 hours -> bars

                risk_dist = open_trade.get("risk_dist", 0.0)
                # Live parity: position_monitor closes a SCALP that is not in profit
                # after 45 minutes (SCALP_STAGNATION); the backtest never did.
                _cur_r = ((float(current_bar["close"]) - open_trade["entry"]) if open_trade["type"] == "BUY"
                          else (open_trade["entry"] - float(current_bar["close"]))) / max(risk_dist, 1e-9)
                _scalp_stall = (str(open_trade.get("trade_style", "")).upper() == "SCALP"
                                and _scalp_stag_min > 0
                                and open_trade["bars_held"] * _tf_minutes >= _scalp_stag_min
                                and _cur_r <= 0.0)
                if (open_trade["bars_held"] >= stag_limit and open_trade["mfe"] < (risk_dist * 0.25)) or _scalp_stall:
                    # A stagnation exit is a market order, so it takes adverse
                    # slippage. Only stop exits used to be charged, which made
                    # the time stop look free.
                    exit_price = float(current_bar["close"])
                    exit_price -= actual_slippage_delta if open_trade["type"] == "BUY" else -actual_slippage_delta
                    pips = ((exit_price - open_trade["entry"]) if open_trade["type"] == "BUY" else (open_trade["entry"] - exit_price)) / spec.pip_size
                    pnl_raw = pips * spec.pip_value_per_lot * open_trade["lots"]
                    comm = self._calc_commission(symbol, open_trade["lots"], exit_price)
                    pnl_remaining = pnl_raw - comm
                    pnl_net = pnl_remaining + open_trade.get("realized_pnl", 0.0)
                    balance += pnl_remaining
                    is_win = pnl_net > 0
                    cooldown_mgr.record_trade_result(pnl=pnl_net, is_win=is_win, symbol=symbol, current_date=b_date)
                    trades.append({
                        "symbol": symbol, "type": open_trade["type"],
                        "open_time": open_trade.get("open_time"),
                        "exit_time": bar_time,
                        "bars_held": open_trade.get("bars_held", stag_limit),
                        "entry": open_trade["entry"], "exit": exit_price,
                        "sl": open_trade["sl"], "tp": open_trade["tp"],
                        # Immutable initial stop and risk distance. The
                        # "sl" above is the TRAILED stop, so computing an
                        # R-multiple from it divides by a shrinking
                        # denominator and reports absurd R values.
                        "initial_sl": open_trade.get("initial_sl", open_trade["sl"]),
                        "risk_dist": open_trade.get("risk_dist", 0.0),
                        "lots": open_trade.get("initial_lots", open_trade["lots"]),
                        "pnl": round(pnl_net, 2), "result": f"STAGNATION_TIME_STOP_{stag_limit}BAR",
                        "exit_reason": f"STAGNATION_TIME_STOP_{stag_limit}BAR",
                        "strategy": open_trade["strategy"], "regime": open_trade["regime"],
                        "score": open_trade["score"],
                        "planned_rr": open_trade.get("planned_rr", 0.0),
                        "master_score": open_trade.get("master_score", 0.0),
                        "mfe": round(open_trade["mfe"], 4), "mae": round(open_trade["mae"], 4),
                        "is_win": is_win
                    })
                    open_trade = None
                    continue

                # ── Exit management (canonical policy) ──────────────────────
                # All stop/partial/trail arithmetic now lives in
                # jarvis.execution.exit_policy so the backtest and the live
                # position monitor can never drift apart again.
                #
                # Previously this block hardcoded `be_trigger_r = 1.00` for gold,
                # locked breakeven after only +1R, and then used a 2.2-2.6x ATR
                # trail that sat *behind* the initial stop and could never ratchet.
                # Net effect: trades that ran +20R were closed near +0.9R.
                if "exit_policy" not in open_trade:
                    trade_style = open_trade.get("trade_style", "SWING")
                    reg_val = open_trade.get("regime", None)
                    open_trade["exit_policy"] = ExitPolicy.for_symbol(symbol, spec, trade_style=trade_style, regime=reg_val)

                bar_start_sl = float(open_trade["sl"])
                price_for_exit = float(current_bar["close"])
                # Favourable excursion measured on the excursion high/low, but the
                # stop arithmetic must reference a *tradable* price. Using the bar
                # close avoids the lookahead of assuming we exit at the extreme.
                # Phase 2: Pass structural levels for trailing (match live position monitor)
                # Same filter as live (higher lows / lower highs, beyond entry): it used the raw swing.
                from jarvis.execution.exit_policy import struct_level_for
                _live_struct = getattr(context, "structure", None)
                if hasattr(self.context_engine, "structure_analyzer"):
                    try:
                        _live_struct = self.context_engine.structure_analyzer.analyze(history_slice)
                    except Exception:
                        pass
                struct_level = struct_level_for(open_trade["type"], float(open_trade["entry"]), _live_struct)

                exit_dec = evaluate_exit(
                    side=open_trade["type"],
                    entry=float(open_trade["entry"]),
                    initial_sl=float(open_trade["initial_sl"]),
                    current_sl=float(open_trade["sl"]),
                    # Trail-only geometries carry tp=None; evaluate_exit needs a
                    # real number, and 0.0 is safe because it is unused there.
                    tp=float(open_trade["tp"]) if open_trade["tp"] is not None else 0.0,
                    price=price_for_exit,
                    favorable_dist=float(open_trade["mfe"]),
                    atr=float(atr or 0.0),
                    policy=open_trade["exit_policy"],
                    partial_already_taken=bool(open_trade.get("partial_closed", False) or open_trade.get("partial_unsupported", False)),
                    be_already_locked=bool(open_trade.get("be_locked", False)),
                    # Phase 2: Pass structural levels for trailing (match live position monitor)
                    struct_level=struct_level,
                    # Live parity: micro lots cannot split (the harness marks
                    # partial_unsupported below), so the fallback stop-lock
                    # path in the exit policy applies to the same trades that
                    # take it live. bars_held × timeframe = position age for
                    # the time stop.
                    partial_executable=(float(open_trade.get("lots", 0) or 0.0) >= 0.02),
                    hold_minutes=float(open_trade.get("bars_held", 0)) * _tf_minutes,
                )

                # Intra-bar order is unknown: if this bar also spans the stop resting
                # at its open, the stop fills first and no partial is banked (the
                # simulator's conservative rule). Banking both was optimistic.
                _stop_spanned = (low <= bar_start_sl) if open_trade["type"] == "BUY" else (high >= bar_start_sl)

                # Apply the partial scale-out (only if the lots can actually split)
                if exit_dec.partial_close_pct > 0.0 and not _stop_spanned and not (open_trade.get("partial_closed", False) or open_trade.get("partial_unsupported", False)):
                    partial_ratio = exit_dec.partial_close_pct
                    partial_lots = round(open_trade["lots"] * partial_ratio, 2)
                    if partial_lots >= 0.01 and (open_trade["lots"] - partial_lots) >= 0.01:
                        partial_exit_p = exit_dec.partial_price
                        pips_p = ((partial_exit_p - open_trade["entry"]) if open_trade["type"] == "BUY"
                                  else (open_trade["entry"] - partial_exit_p)) / spec.pip_size
                        comm_p = self._calc_commission(symbol, partial_lots, partial_exit_p)
                        pnl_p = (pips_p * spec.pip_value_per_lot * partial_lots) - comm_p
                        balance += pnl_p
                        open_trade["realized_pnl"] = open_trade.get("realized_pnl", 0.0) + pnl_p
                        open_trade["lots"] = round(open_trade["lots"] - partial_lots, 2)
                        open_trade["partial_closed"] = True
                        open_trade["partial_close_bar"] = open_trade.get("bars_held", 0)
                    else:
                        # Cannot split lots (micro size): do not fake a partial close.
                        # Mark partial_unsupported so evaluate_exit doesn't re-trigger partials,
                        # and allow the trade to breathe to its full be_trigger_r or TP.
                        open_trade["partial_unsupported"] = True
                        open_trade["partial_close_bar"] = open_trade.get("bars_held", 0)

                # Ratchet the stop (one-way only; evaluate_exit enforces this)
                if exit_dec.new_sl and exit_dec.new_sl != open_trade["sl"]:
                    if open_trade["type"] == "BUY":
                        open_trade["sl"] = max(open_trade["sl"], exit_dec.new_sl)
                    else:
                        open_trade["sl"] = min(open_trade["sl"], exit_dec.new_sl)

                if exit_dec.be_locked:
                    open_trade["be_locked"] = True

                # NOTE: the previous "Stage 2" block (ATR trail + 1.25R/2R/3R
                # milestone locks) was removed. It duplicated the policy logic with
                # different constants and, critically, its trail width (2.2-2.6 ATR)
                # was wider than the initial stop so it could never ratchet.
                # evaluate_exit() above now owns trailing and milestones.

                # 5.1 scale-out rungs: close every ladder rung whose R level is
                # reached, with the harness's conservative rule - if the bar
                # also spans the stop, the stop fills first and no rung fills.
                closed = False
                exit_price = 0.0
                result = ""

                # 5.1a Stop hit (conservative: low <= SL for BUY, high >= SL for SELL)
                # Tested against the stop resting when the bar OPENED. The ratchet
                # above used this bar's high/close; stopping out at that new level
                # on this same bar's low assumes the high printed first and booked
                # profitable "trail" exits the live trade may never have had.
                if _stop_spanned:
                    exit_price = bar_start_sl
                    # A bar that OPENS through the stop (weekend/news gap) fills at
                    # the open, not at a stop price that never traded.
                    _bar_open = float(current_bar.get("open", bar_start_sl))
                    if open_trade["type"] == "BUY" and _bar_open < bar_start_sl:
                        exit_price = _bar_open
                    elif open_trade["type"] == "SELL" and _bar_open > bar_start_sl:
                        exit_price = _bar_open
                    if open_trade.get("be_locked", False) or open_trade.get("partial_closed", False):
                        result = "BE/TRAIL_SL"
                    else:
                        result = "SL"
                    closed = True

                # 5.1b Target hit (conservative: high >= TP for BUY, low <= TP for SELL)
                elif open_trade.get("tp") is not None and ((high >= open_trade["tp"]) if open_trade["type"] == "BUY" else (low <= open_trade["tp"])):
                    exit_price = open_trade["tp"]
                    result = "TP"
                    closed = True

                # 5.1c Time stop: bar close if max_bars reached
                elif open_trade.get("max_bars") and open_trade["bars_held"] >= open_trade["max_bars"]:
                    exit_price = float(current_bar["close"])
                    result = f"TIME_STOP_{open_trade['max_bars']}B"
                    closed = True

                # 5.1d Weekend flatten (live parity): the market order at the bar close
                elif _wk_flatten:
                    exit_price = float(current_bar["close"])
                    result = "WEEKEND_FLATTEN"
                    closed = True

                # 5.1e Rollover flatten (live parity): no engine position is held through 17:00 New York
                elif _ro_flatten:
                    exit_price = float(current_bar["close"])
                    result = "ROLLOVER_FLATTEN"
                    closed = True

                if closed:
                    # Stop and time exits are market fills and take adverse slippage; a TP is a
                    # resting limit and fills at its price (2026-11-26 gold audit: stops were free).
                    if result != "TP":
                        exit_price -= actual_slippage_delta if open_trade["type"] == "BUY" else -actual_slippage_delta
                    pips = ((exit_price - open_trade["entry"]) if open_trade["type"] == "BUY"
                            else (open_trade["entry"] - exit_price)) / spec.pip_size
                    pnl_raw = pips * spec.pip_value_per_lot * open_trade["lots"]
                    comm = self._calc_commission(symbol, open_trade["lots"], exit_price)
                    pnl_remaining = pnl_raw - comm
                    pnl_net = pnl_remaining + open_trade.get("realized_pnl", 0.0)
                    balance += pnl_remaining

                    is_win = pnl_net > 0
                    cooldown_mgr.record_trade_result(pnl=pnl_net, is_win=is_win, symbol=symbol, current_date=b_date)

                    trades.append({
                        "symbol": symbol, "type": open_trade["type"],
                        "open_time": open_trade.get("open_time"),
                        "exit_time": bar_time,
                        "bars_held": open_trade.get("bars_held", 1),
                        "entry": open_trade["entry"],
                        "exit": exit_price,
                        "sl": open_trade["sl"],
                        "initial_sl": open_trade.get("initial_sl", open_trade["sl"]),
                        "risk_dist": open_trade.get("risk_dist", 0.0),
                        "tp": open_trade["tp"],
                        "lots": open_trade.get("initial_lots", open_trade["lots"]),
                        "pnl": round(pnl_net, 2),
                        "result": result,
                        "exit_reason": result,
                        "strategy": open_trade["strategy"],
                        "regime": open_trade["regime"],
                        "score": open_trade["score"],
                        "planned_rr": open_trade.get("planned_rr", 0.0),
                        "master_score": open_trade.get("master_score", 0.0),
                        "mfe": round(open_trade["mfe"], 4),
                        "mae": round(open_trade["mae"], 4),
                        "is_win": is_win
                    })
                    open_trade = None

            # 2. Check new trade entry if flat
            if open_trade is None:
                skip_trade, skip_reason = cooldown_mgr.should_skip_trade(symbol)
                if skip_trade:
                    rejection_stats[skip_reason] = rejection_stats.get(skip_reason, 0) + 1
                    continue
                if _wk_no_entry:
                    rejection_stats["WEEKEND_ENTRY_CUTOFF"] = rejection_stats.get("WEEKEND_ENTRY_CUTOFF", 0) + 1
                    continue
                if _ro_no_entry or _ro_flatten:  # stricter than live: a fill here is next checked after 17:00 NY
                    rejection_stats["ROLLOVER_ENTRY_CUTOFF"] = rejection_stats.get("ROLLOVER_ENTRY_CUTOFF", 0) + 1
                    continue
                _hour_veto = entry_hour_vetoes(symbol, bar_time, _tf_minutes)
                if _hour_veto:
                    rejection_stats[_hour_veto[0]] = rejection_stats.get(_hour_veto[0], 0) + 1
                    continue

                if mtf_prepared and bar_time is not None:
                    mtf_dict = self._slice_mtf(mtf_prepared, role_tf, bar_time)
                    if mtf_dict.get("primary") is None or mtf_dict["primary"].empty:
                        mtf_dict["primary"] = history_slice
                elif full_df_h4 is not None and bar_time is not None:
                    h4_slice = full_df_h4[full_df_h4["time"] <= bar_time].iloc[-100:]
                    d1_slice = full_df_d1[full_df_d1["time"] <= bar_time].iloc[-50:]
                    mtf_dict = {"primary": history_slice, "context": h4_slice, "macro": d1_slice}
                else:
                    mtf_dict = {"primary": history_slice}

                context = self.context_engine.build_context(
                    symbol, mtf_dict,
                    current_spread_pips=bar_spread,
                    max_allowed_spread_pips=spec.max_spread_pips,
                    trade_style=active_style or "SWING",
                )
                regime = self.regime_classifier.classify_regime(context)

                # Parallel analysts with dynamic directional hypothesis
                tentative_bias = "BUY" if context.structure.bias == "BULLISH" else ("SELL" if context.structure.bias == "BEARISH" else ("SELL" if getattr(context.momentum, "trend_score", 0.0) < 0 else "BUY"))
                analyst_reports, devil_report = self.analyst_cluster.run_all_parallel(context, regime, tentative_bias)

                # Live sizes at the configured risk (quarter-Kelly is computed for reporting only,
                # position_sizing.py); a backtest-only Kelly multiplier measured a different book.
                effective_risk_pct = self.risk_per_trade_pct

                decision = self.decision_engine.evaluate(
                    context, regime, analyst_reports, devil_report, account_balance=balance, risk_per_trade_pct=effective_risk_pct, mtf_data=mtf_dict, trade_style=active_style or "SWING"
                )

                regime_name = (
                    regime.primary_regime.value
                    if hasattr(regime.primary_regime, "value")
                    else str(regime.primary_regime)
                )

                # ── Entry selection ─────────────────────────────────────────
                # With a calibrated profile, selection is the capital-protection
                # gates plus the out-of-sample-calibrated score threshold and the
                # learned regime policy. Without one, the legacy 29-check stack
                # decides, exactly as before.
                if wr_profile is not None:
                    # Same score as live (orchestrator): max(confidence, ai_score/100) admitted
                    # trades the calibrated threshold never saw.
                    score_val = calibrated_score(decision, wr_profile)
                    entry_dec = evaluate_entry(
                        quality_gate=decision.quality_gate,
                        score=score_val,
                        regime=regime_name,
                        profile=wr_profile,
                    )
                    entry_ok = bool(entry_dec.allowed and decision.bias in ("BUY", "SELL"))
                    if not entry_ok:
                        # The entry policy does not see the bias, so a bar whose
                        # gates and score all pass but which carries no direction
                        # would otherwise be recorded under the policy's SUCCESS
                        # reason ("calibrated edge filter passed") - a label that
                        # says the opposite of what happened.
                        if entry_dec.allowed and decision.bias not in ("BUY", "SELL"):
                            reason = f"no directional bias ({decision.bias or 'HOLD'})"
                        else:
                            reason = entry_dec.reason
                        rejection_stats[reason] = rejection_stats.get(reason, 0) + 1
                else:
                    entry_dec = None
                    entry_ok = decision.decision == "EXECUTE" and decision.bias in ("BUY", "SELL")

                if entry_ok:
                    account_snap = AccountSnapshot(
                        login=1, server="Backtest", balance=balance, equity=balance, margin=0, free_margin=balance, margin_level=0, leverage=100
                    )
                    spec = resolve_symbol(symbol)
                    sym_info = {
                        "name": symbol,
                        "trade_contract_size": spec.contract_size,
                        "volume_min": 0.01,
                        "volume_max": 100.0,
                        "volume_step": 0.01
                    }
                    auth_res = self.risk_engine.authorize_execution(
                        decision, account_snap, [], sym_info, bar_spread,
                        # In calibrated mode entry selection is owned by
                        # entry_policy, which deliberately trades setups the
                        # legacy gate stack rejected. Without this the risk
                        # guard would reimpose the legacy veto and block every
                        # calibrated trade.
                        entry_authorized_override=(True if wr_profile is not None else None),
                    )

                    if auth_res["authorized"]:
                        # One spread, charged in the correct direction: a long
                        # pays the ask, a short is filled at the bid. This used
                        # to be inline here and duplicated (differently) in
                        # `tools/scan_signals.py`, where the short leg was free.
                        # Both now share `entry_fill`.
                        entry_price = entry_fill(
                            float(next_bar["open"]), decision.bias, fill_spread, spec.pip_size
                        )
                        price_shift = entry_price - decision.entry_price
                        sl_price = decision.stop_loss + price_shift

                        actual_risk_dist = abs(entry_price - sl_price)
                        if actual_risk_dist <= 0:
                            actual_risk_dist = max(spec.pip_size * 10, decision.sl_distance)

                        # Calibrated target: a multiple of the REALISED risk
                        # distance (not the engine's planned target), so the
                        # geometry means the same thing on every symbol.
                        exit_geom = None
                        if wr_profile is not None:
                            # Execute the VALIDATED base geometry. The
                            # calibrator's out-of-sample expectancy is measured
                            # on this geometry; per-regime overrides in
                            # ``geometry_for`` were never validated as an
                            # ensemble and silently destroyed expectancy (e.g.
                            # TREND_BULL tp_r=1.5 vs base tp_r=0.25). Using the
                            # validated geometry is what makes the engine's
                            # realized expectancy match the calibrated OOS.
                            geom = wr_profile.geometry
                            direction_sign = 1.0 if decision.bias == "BUY" else -1.0
                            # Shared with the live exit path (exit_geometry.geometry_from_profile)
                            # so both run the schedule the calibrator measured; it passes
                            # ``trail_atr = None`` through ("no runner trail") rather than
                            # defaulting it -- the old ``or 1.5`` made the engine trade a
                            # different schedule (NAS100: predicted +0.125R, realised -0.246R).
                            geom_max_bars = int(geom.max_bars) if geom else 48
                            exit_geom = geometry_from_profile(wr_profile)
                            if exit_geom.tp_r is None:
                                tp_price = None      # trail-only / ladder runner
                            else:
                                tp_price = entry_price + direction_sign * float(exit_geom.tp_r) * actual_risk_dist
                            exit_policy_for_trade = exit_geom.to_policy(symbol, spec)
                            trade_max_bars = max(1, int(round(geom_max_bars * _bar_scale)))  # H1-calibrated
                        else:
                            tp_price = decision.take_profit + price_shift
                            trade_style_cand = getattr(decision, "trade_style", "SWING")
                            exit_policy_for_trade = ExitPolicy.for_symbol(symbol, spec, trade_style=trade_style_cand)
                            trade_max_bars = None

                        # Enforce hard dollar risk cap based on filled entry & SL
                        planned_risk_dollars = balance * (effective_risk_pct / 100.0)
                        from jarvis.data.symbol_registry import get_dollar_risk_per_price_unit
                        unit_risk = get_dollar_risk_per_price_unit(symbol, sym_info)
                        dollar_risk_per_lot = actual_risk_dist * unit_risk

                        if dollar_risk_per_lot > 0:
                            raw_lots = planned_risk_dollars / dollar_risk_per_lot
                            calced_lots = round(raw_lots, 2)
                            if calced_lots < sym_info["volume_min"] and auth_res.get("lots", 0.0) >= sym_info["volume_min"]:
                                # RiskEngine authorized the trade at minimum lot based on its adaptive tier/dollar-floor logic
                                lots = sym_info["volume_min"]
                            else:
                                lots = min(auth_res["lots"], calced_lots)
                            if lots < sym_info["volume_min"]:
                                skipped_min_lot += 1
                                continue
                        else:
                            lots = auth_res["lots"]

                        # Pre-send verifier in SHADOW (backtest parity): tally the rules that would
                        # block this entry live. Never changes the simulation. Live-only rules have no
                        # input here (no tick, news off, signal age measured at the decision itself).
                        try:
                            from jarvis.risk import trade_guard as _tg
                            _vres = _tg.verify_pre_send(_tg.PreSendContext(
                                decision=decision, lots=float(lots), spec=dict(sym_info or {}),
                                tick=None, positions=[], equity=float(balance), origin="backtest",
                                now=getattr(decision, "timestamp", None), check_news=False))
                            for _r in _vres["reasons"]:
                                if not _r["ok"]:
                                    verifier_would_block[_r["rule"]] = verifier_would_block.get(_r["rule"], 0) + 1
                            verifier_would_block["_checked"] = verifier_would_block.get("_checked", 0) + 1
                            if _vres["outcome"] != _tg.APPROVED:
                                verifier_would_block["_would_block"] = verifier_would_block.get("_would_block", 0) + 1
                        except Exception:
                            verifier_would_block["_error"] = verifier_would_block.get("_error", 0) + 1

                        open_time_val = next_bar.get("time") if "time" in next_bar else bar_time

                        open_trade = {
                            "type": decision.bias,
                            "open_time": open_time_val,
                            "bars_held": 0,
                            "entry": entry_price,
                            "sl": sl_price,
                            "tp": tp_price,
                            "lots": lots,
                            "initial_sl": sl_price,
                            "risk_dist": actual_risk_dist,
                            "strategy": decision.strategy,
                            "regime": regime_name,
                            "score": decision.ai_score,
                            "planned_rr": decision.risk_reward_ratio,
                            "master_score": decision.master_confluence_tier,
                            "mfe": 0.0,
                            "mae": 0.0,
                            "trade_style": active_style or "SWING",
                            "initial_lots": lots,
                            "max_bars": trade_max_bars,
                            "exit_policy": exit_policy_for_trade,
                        }

        # Final mark-to-market on any remaining open trade
        if open_trade:
            exit_price = float(df_h1.iloc[-1]["close"])
            pips = ((exit_price - open_trade["entry"]) if open_trade["type"] == "BUY"
                    else (open_trade["entry"] - exit_price)) / spec.pip_size
            pnl_raw = pips * spec.pip_value_per_lot * open_trade["lots"]
            comm = self._calc_commission(symbol, open_trade["lots"], exit_price)
            pnl_remaining = pnl_raw - comm
            pnl_net = pnl_remaining + open_trade.get("realized_pnl", 0.0)
            balance += pnl_remaining

            is_win = pnl_net > 0
            cooldown_mgr.record_trade_result(pnl=pnl_net, is_win=is_win, symbol=symbol, current_date=b_date)

            trades.append({
                "symbol": symbol,
                "type": open_trade["type"],
                "open_time": open_trade.get("open_time"),
                "exit_time": df_h1.iloc[-1].get("time"),
                "bars_held": open_trade.get("bars_held", 1),
                "entry": open_trade["entry"],
                "exit": exit_price,
                "sl": open_trade["sl"],
                "initial_sl": open_trade.get("initial_sl", open_trade["sl"]),
                "risk_dist": open_trade.get("risk_dist", 0.0),
                "tp": open_trade["tp"],
                "lots": open_trade.get("initial_lots", open_trade["lots"]),
                "pnl": round(pnl_net, 2),
                "result": "CLOSE_AT_END",
                "exit_reason": "CLOSE_AT_END",
                "strategy": open_trade["strategy"],
                "regime": open_trade["regime"],
                "score": open_trade["score"],
                "planned_rr": open_trade.get("planned_rr", 0.0),
                "master_score": open_trade.get("master_score", 0.0),
                "mfe": round(open_trade["mfe"], 4),
                "mae": round(open_trade["mae"], 4),
                "is_win": is_win
            })

        from jarvis.backtesting.metrics import PerformanceMetricsCalculator
        metrics = PerformanceMetricsCalculator.calculate_metrics(trades, self.initial_balance)

        return {
            "symbol": symbol,
            "metrics": metrics,
            "trades": trades,
            "final_balance": balance,
            "rejection_stats": rejection_stats,
            "verifier_would_block": verifier_would_block,
            "skipped_min_lot": skipped_min_lot,
            "dataset_version": ver,
        }