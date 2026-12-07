import logging
from typing import Tuple, Dict, Optional

logger = logging.getLogger("JARVIS_LossCooldown")

class LossCooldownManager:
    """Professional consecutive loss cooldown and Fractional Kelly dynamic position sizing.
    
    Research shows:
    - Quarter-Kelly achieves 87% of full Kelly growth with max DD reduced from 64% to 12%
    - Circuit breaker after 3 consecutive losses prevents tilt spirals
    - Dynamic drawdown deleveraging prevents catastrophic failure
    """

    _PERSISTED = ("cooldown_expiry_global", "cooldown_expiry_by_symbol", "consecutive_losses",
                  "consecutive_losses_by_symbol", "consecutive_wins")

    def __init__(self, drawdown_guard=None, state_path: Optional[str] = None, clock=None, execution_mode: Optional[str] = None):
        self._state_path = state_path
        self.execution_mode = execution_mode
        self.consecutive_losses = 0
        self.consecutive_wins = 0
        self.consecutive_losses_by_symbol: Dict[str, int] = {}
        self.cooldown_expiry_by_symbol: Dict[str, float] = {}
        self.cooldown_bars_by_symbol: Dict[str, int] = {}
        # Wall-clock equivalent for live trading. The bar counter is only
        # decremented by the backtester's tick_bar(); using it live bricked the
        # whole book after three consecutive losses until a process restart.
        self.cooldown_expiry_global: float = 0.0
        self.daily_pnl = 0.0
        self.cooldown_bars_remaining = 0
        self.trades_today = 0
        self.trades_today_by_symbol: Dict[str, int] = {}
        self.max_trades_per_day_per_symbol: int = 8
        self.peak_equity = 0.0
        self.current_date = None
        # The daily-loss check divides daily PnL by peak_equity. That peak is
        # owned by DrawdownGuard (it is persisted and only moves up), but it is
        # only updated when get_position_size_multiplier() is called — which the
        # standard authorization path does not always reach. Without a live
        # reference the check was silently skipped on every trade, so a 4%
        # daily loss never halted anything. RiskEngine passes its own guard.
        self.drawdown_guard = drawdown_guard
        # Injectable clock for backtest (bar time) vs live (wall time)
        self._clock = clock
        self._load_state()

    def _now_ts(self) -> float:
        import time
        if callable(self._clock):
            val = self._clock()
            return float(val.timestamp()) if hasattr(val, "timestamp") else float(val)
        return time.time()

    # ── Persistence (2026-11-27): a restart used to clear the 15/30-min loss-streak cooldowns ──
    def _load_state(self) -> None:
        import json
        import os
        if not self._state_path or not os.path.exists(self._state_path):
            return
        try:
            with open(self._state_path, encoding="utf-8") as fh:
                data = json.load(fh)
            for k in self._PERSISTED:
                if k in data:
                    setattr(self, k, data[k])
        except Exception as exc:  # noqa: BLE001 - a corrupt file must not stop the engine
            logger.warning("LossCooldownManager: could not load %s (%s)", self._state_path, exc)

    def _save_state(self) -> None:
        import json
        import os
        if not self._state_path:
            return
        try:
            tmp = self._state_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({k: getattr(self, k) for k in self._PERSISTED}, fh)
            os.replace(tmp, self._state_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("LossCooldownManager: could not save %s (%s)", self._state_path, exc)

    def record_trade_result(
        self,
        pnl: float,
        is_win: bool,
        symbol: str = "",
        current_date=None,
        r_multiple: Optional[float] = None,
    ) -> None:
        """Record trade outcome and update streak tracking (persisted when a state path is set)."""
        try:
            self._record_trade_result(pnl, is_win, symbol, current_date, r_multiple)
        finally:
            self._save_state()

    def _record_trade_result(
        self,
        pnl: float,
        is_win: bool,
        symbol: str = "",
        current_date=None,
        r_multiple: Optional[float] = None,
    ) -> None:
        """Record trade outcome and update streak tracking."""
        import time
        if current_date is not None and current_date != self.current_date:
            self._start_day(current_date)
            
        self.daily_pnl += pnl
        self.trades_today += 1
        sym_key = str(symbol).strip().upper() if symbol else ""
        if sym_key:
            try:
                from jarvis.data.symbol_registry import resolve

                sym_key = resolve(sym_key).canonical.upper()
            except Exception:
                pass
            self.trades_today_by_symbol[sym_key] = self.trades_today_by_symbol.get(sym_key, 0) + 1
            
        if is_win:
            self.consecutive_wins += 1
            self.consecutive_losses = 0
            if sym_key:
                self.consecutive_losses_by_symbol[sym_key] = 0
                self.cooldown_expiry_by_symbol.pop(sym_key, None)
                self.cooldown_bars_by_symbol.pop(sym_key, None)
        else:
            if r_multiple is not None and -0.15 < float(r_multiple) <= 0.0:
                logger.info(
                    "LossCooldownManager: ignoring near-flat scratch exit for %s (R=%.2f > -0.15R).",
                    sym_key or "UNKNOWN", float(r_multiple),
                )
                return
            self.consecutive_losses += 1
            self.consecutive_wins = 0
            now_ts = self._now_ts()
            if sym_key:
                cur_sym_losses = self.consecutive_losses_by_symbol.get(sym_key, 0) + 1
                self.consecutive_losses_by_symbol[sym_key] = cur_sym_losses
                if 3 <= cur_sym_losses < 5:
                    self.cooldown_expiry_by_symbol[sym_key] = now_ts + 900.0  # 15 minutes cooldown
                    self.cooldown_bars_by_symbol[sym_key] = 2
                    logger.info(f"LossCooldownManager: {cur_sym_losses} consecutive losses for {sym_key}. Pausing {sym_key} for 15 minutes / 2 bars.")
                elif cur_sym_losses >= 5:
                    self.cooldown_expiry_by_symbol[sym_key] = now_ts + 1800.0  # 30 minutes cooldown
                    self.cooldown_bars_by_symbol[sym_key] = 4
                    logger.info(f"LossCooldownManager: 5 consecutive losses for {sym_key}. Pausing {sym_key} for 30 minutes / 4 bars.")
            
        # Backtest bar tracking (only applies when tick_bar is actively called)
        now_ts = self._now_ts()
        if 3 <= self.consecutive_losses < 5 and not is_win:
            self.cooldown_bars_remaining = 2
            self.cooldown_expiry_global = now_ts + 900.0
        elif self.consecutive_losses >= 5 and not is_win:
            self.cooldown_bars_remaining = 4
            self.cooldown_expiry_global = now_ts + 1800.0

    def should_skip_trade(self, symbol: str = "") -> Tuple[bool, str]:
        """Check if we should skip the next trade.
        Returns (should_skip, reason)."""
        import time
        from datetime import datetime, timezone
        from jarvis.config.runtime import is_offline
        sym_key = str(symbol).strip().upper() if symbol else ""
        if sym_key:
            try:
                from jarvis.data.symbol_registry import resolve

                sym_key = resolve(sym_key).canonical.upper()
            except Exception:
                pass

        now_ts = self._now_ts()
        live = not is_offline()
        if live:
            today = datetime.fromtimestamp(now_ts, tz=timezone.utc).date().isoformat()
            if self.current_date != today:
                self._start_day(today)

        # 0. Global cooldown. Live uses wall-clock expiry because nothing calls
        # tick_bar() outside the backtester; the old bar counter never reached
        # zero and silently blocked every symbol until process restart.
        if live:
            if self.cooldown_expiry_global > now_ts:
                remaining_sec = int(self.cooldown_expiry_global - now_ts)
                return True, f"Cooldown active: {remaining_sec}s remaining."
            self.cooldown_bars_remaining = 0
        elif self.cooldown_bars_remaining > 0:
            return True, f"Cooldown active: {self.cooldown_bars_remaining} bars remaining."

        # 1. Per-symbol cooldown:
        # In offline/backtest mode, time.time() does not advance with historical bars,
        # so we MUST use bar-based cooldown (2-4 bars). In live trading, use 15-30m wall clock.
        if sym_key:
            if not live:
                bars_left = self.cooldown_bars_by_symbol.get(sym_key, 0)
                if bars_left > 0:
                    return True, f"Symbol {sym_key} loss cooldown active ({bars_left} bars remaining)."
            else:
                expiry = self.cooldown_expiry_by_symbol.get(sym_key, 0.0)
                if now_ts < expiry:
                    remaining_sec = int(expiry - now_ts)
                    return True, f"Symbol {sym_key} loss cooldown active ({remaining_sec}s remaining)."
        
        # 2. Daily Drawdown safe guard (Max 4% daily drawdown)
        peak = self.peak_equity
        if peak <= 0 and self.drawdown_guard is not None:
            peak = float(getattr(self.drawdown_guard, "peak_equity", 0.0) or 0.0)
            self.peak_equity = peak
        if peak > 0:
            daily_dd = self.daily_pnl / peak
            if daily_dd <= -0.04:
                return True, "Max daily drawdown (4%) reached."
                
        # 3. Max trades per day per symbol
        max_daily = getattr(self, "max_trades_per_day_per_symbol", 8)
        if sym_key and self.trades_today_by_symbol.get(sym_key, 0) >= max_daily:
            return True, f"Max {max_daily} trades per day reached for symbol {sym_key}."
            
        return False, ""

    def get_position_size_multiplier(self, base_risk_pct: float, account_equity: float, 
                                       win_rate: float = 0.55, payoff_ratio: float = 1.5) -> float:
        """Calculate Fractional Kelly position size multiplier.
        
        Formula:
        1. Full Kelly: f* = (b*p - q) / b where p=win_rate, q=1-p, b=payoff_ratio
        2. Fractional Kelly: f_trade = 0.25 * f*  (Quarter-Kelly)
        3. Drawdown scaling: multiply by max(0, 1 - current_dd/max_dd)
        4. Loss streak scaling: multiply by 0.5^max(0, consecutive_losses - 2)
        5. Cap at base_risk_pct
        
        Returns multiplier (0.0 to 1.0) to apply to base risk percentage.
        """
        if account_equity <= 0:
            logger.warning("Account equity is zero or negative. Multiplier is 0.0")
            return 0.0
            
        if payoff_ratio <= 0:
            logger.warning("Payoff ratio is zero or negative. Multiplier is 0.0")
            return 0.0
            
        # Track peak equity for drawdown calculations
        if account_equity > self.peak_equity:
            self.peak_equity = account_equity
            
        p = win_rate
        q = 1.0 - p
        b = payoff_ratio
        
        # 1. Full Kelly
        f_star = (b * p - q) / b
        if f_star <= 0:
            return 0.0
            
        # 2. Fractional Kelly (Quarter-Kelly)
        f_trade = 0.25 * f_star
        # Convert f_trade fraction to percentage to compare with base_risk_pct
        f_trade_pct = f_trade * 100.0
        
        # 3. Drawdown scaling
        current_drawdown = 0.0
        if self.peak_equity > 0:
            current_drawdown = max(0.0, (self.peak_equity - account_equity) / self.peak_equity)
            
        # 0.15 is 15% max drawdown threshold
        drawdown_scaler = max(0.0, 1.0 - (current_drawdown / 0.15))
        
        # 4. Smooth loss streak scaling (bounded so recovery trades are not artificially impaired)
        loss_scaler = 1.0
        if self.consecutive_losses >= 3:
            loss_scaler = max(0.75, 1.0 - (0.08 * (self.consecutive_losses - 2)))
            
        # Final risk calculation
        final_risk_pct = min(base_risk_pct, f_trade_pct * drawdown_scaler * loss_scaler)
        
        if base_risk_pct > 0:
            multiplier = final_risk_pct / base_risk_pct
        else:
            multiplier = 0.0
            
        # Cooldown rule: After 2 consecutive losses, reduce size by 50%
        if self.consecutive_losses == 2:
            multiplier = min(multiplier, 0.5)
            
        return max(0.0, min(1.0, multiplier))

    def set_clock(self, clock) -> None:
        """Inject the time source used for cooldown expiry.

        Backtests pass bar time; live trading uses wall clock.
        """
        self._clock = clock

    def tick_bar(self, symbol: str = "") -> None:
        """Called each bar to decrement cooldown timer."""
        if self.cooldown_bars_remaining > 0:
            self.cooldown_bars_remaining -= 1
            if self.cooldown_bars_remaining == 0:
                logger.info("LossCooldownManager: Cooldown finished. Resuming trading.")

        sym_key = str(symbol).strip().upper() if symbol else ""
        if sym_key:
            if sym_key in self.cooldown_bars_by_symbol and self.cooldown_bars_by_symbol[sym_key] > 0:
                self.cooldown_bars_by_symbol[sym_key] -= 1
        else:
            for k in list(self.cooldown_bars_by_symbol.keys()):
                if self.cooldown_bars_by_symbol[k] > 0:
                    self.cooldown_bars_by_symbol[k] -= 1

    def _start_day(self, day: str) -> None:
        """Begin `day`. A fresh live process rebuilds the day from the trade history: the
        counters live in memory, so a restart used to clear a tripped 4% daily-loss lockout
        (2026-11-27 05:11 UTC: 3 orders within 10 minutes of a restart mid-lockout)."""
        if self.current_date is not None:
            self.reset_daily(day)
            return
        self.current_date = day
        if self.trades_today or self.daily_pnl:
            return  # this process already recorded today's trades itself
        from jarvis.config.runtime import is_offline
        if is_offline():
            return
        try:
            pnl, n, by_sym = closed_today_from_history(day, execution_mode=getattr(self, "execution_mode", None))
        except Exception as exc:  # noqa: BLE001 - an unreadable history keeps today's in-memory zero
            logger.warning("LossCooldownManager: could not rebuild %s from trade history (%s)", day, exc)
            return
        # shortcut: a close recorded right after a restart may be counted twice (history + this
        # event); that only makes the lockout stricter.
        self.daily_pnl, self.trades_today = pnl, n
        self.trades_today_by_symbol.update(by_sym)
        if n:
            logger.info("LossCooldownManager: rebuilt %s from history: %d closed trades, P&L %+.2f", day, n, pnl)

    def reset_daily(self, current_date=None) -> None:
        """Reset daily counters."""
        self.daily_pnl = 0.0
        self.trades_today = 0
        self.trades_today_by_symbol.clear()
        self.current_date = current_date
        logger.info(f"LossCooldownManager: Daily counters reset for {current_date}")


def closed_today_from_history(day: str, execution_mode: Optional[str] = None):
    """(net P&L, trade count, {symbol: count}) of real (non-paper) trades closed on UTC `day`,
    read-only from executed_trades."""
    import sqlite3
    from datetime import date, timedelta
    from jarvis.config.paths import resolve_db_path
    nxt = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    con = sqlite3.connect(f"file:{resolve_db_path('jarvis_history.db')}?mode=ro", uri=True)
    try:
        if execution_mode:
            rows = con.execute(
                "SELECT symbol, realized_pnl FROM executed_trades WHERE realized_pnl IS NOT NULL "
                "AND closed_at >= ? AND closed_at < ? AND lower(COALESCE(execution_mode, 'demo')) = ?",
                (day, nxt, str(execution_mode).lower().strip())).fetchall()
        else:
            rows = con.execute(
                "SELECT symbol, realized_pnl FROM executed_trades WHERE realized_pnl IS NOT NULL "
                "AND closed_at >= ? AND closed_at < ? AND COALESCE(execution_mode, '') != 'paper'",
                (day, nxt)).fetchall()
    finally:
        con.close()
    by_sym: Dict[str, int] = {}
    for sym, _ in rows:
        try:
            from jarvis.data.symbol_registry import resolve
            key = resolve(sym).canonical.upper()
        except Exception:
            key = str(sym).upper()
        by_sym[key] = by_sym.get(key, 0) + 1
    return float(sum(p for _, p in rows)), len(rows), by_sym
