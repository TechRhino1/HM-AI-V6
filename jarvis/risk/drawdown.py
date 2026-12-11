"""
HM Algo 2.0 — Drawdown & Daily Loss Monitoring Engine.
Enforces hard daily loss caps and maximum portfolio drawdown limits to guarantee capital preservation.

A loss is NEVER re-anchored away
--------------------------------
This guard previously treated any single observation more than 33.3% below a
recorded baseline as a withdrawal and re-anchored to it (`baseline > current * 1.5`).
That is indistinguishable from a crash, so the worse the loss the safer the guard
thought things were: a 40% intraday drop reported `daily_loss_pct == 0.0` and
`passed == True`, and the same re-anchor also erased `peak_equity`, cancelling the
portfolio circuit breaker. `risk_engine` gates three separate checks on `passed`,
the last of which returns `authorized: True`, so the account kept opening new
positions through a 40% drawdown.

No single-instant test can separate the two cases: a flat account that REALISED a
40% loss has equity == balance and looks exactly like one that had a withdrawal.
So this guard no longer guesses. A big drop is reported as the breach it is, and a
genuine withdrawal or deposit is re-anchored explicitly via `reset_baselines()`.
Failing closed costs a day of trading; failing open costs the account.
"""
import sqlite3
import threading
from typing import Dict, Any, Optional, Callable
from datetime import datetime, timedelta, timezone

from jarvis.config.paths import ensure_data_dir, resolve_db_path
from jarvis.data.schema_version import migrate

# D3: 1 = `drawdown_state` as it exists today.
SCHEMA_VERSION = 2


def _migration_1(conn: sqlite3.Connection) -> None:
    """Version 1 *is* the shape created by the CREATE TABLE above.

    A pre-versioning file already has that shape, so there is nothing to add —
    but it is recorded as a named step rather than left to `ensure_version`,
    which stamped whatever number the code declared. A hand-bumped
    SCHEMA_VERSION with no matching step now stops the migration and says so,
    instead of labelling a file with a version whose shape nobody made.
    """
    return None


def _migration_2(conn: sqlite3.Connection) -> None:
    """Weekly loss limit (risk policy 2026-11-16): a second, weekly baseline."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(drawdown_state)")}
    if "weekly_start_equity" not in cols:
        conn.execute("ALTER TABLE drawdown_state ADD COLUMN weekly_start_equity REAL DEFAULT 0.0")
    if "week_key" not in cols:
        conn.execute("ALTER TABLE drawdown_state ADD COLUMN week_key TEXT DEFAULT ''")


MIGRATIONS = {1: _migration_1, 2: _migration_2}

# Approved 2026-10-23 risk policy: de-risk from 2.5% daily loss, hard halt at
# 5.0% (the configured limit), and a capped recovery window up to 6.5% that is
# only usable through RiskEngine's "perfect setup" channel.
DAILY_DERISK_START_PCT = 2.5
DAILY_RECOVERY_MAX_PCT = 6.5

def _default_broker_clock() -> datetime:
    try:
        import MetaTrader5 as mt5
        from jarvis.execution.broker_lock import locked
        ts = locked(mt5.time_current)
        if ts and ts > 0:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
    except Exception:
        pass
    return datetime.now(timezone.utc)

def _utc_now() -> datetime:
    return _default_broker_clock()

class DrawdownGuard:
    def __init__(self, max_daily_loss_pct: float = 5.0, max_total_drawdown_pct: float = 20.0, db_path: str = "jarvis_drawdown_state.db", clock: Optional[Callable[[], datetime]] = None, max_weekly_loss_pct: float = 10.0, lookback_days: int = 0):
        # Injectable clock, same convention as circuit_breaker: live trading uses
        # the real wall clock, a backtest advances on bar time. NOTE the day
        # boundary below is UTC, not the broker's trading day — see set_clock().
        self._now = clock if clock is not None else _utc_now
        # Anchored on the repo data dir — see jarvis.config.paths.
        db_path = resolve_db_path(db_path)
        # Hermetic backtesting: in memory, nothing persisted. A backtest that
        # ends mid-drawdown otherwise leaves daily_start_equity/peak_equity
        # behind and the next run starts partially through a drawdown it never
        # actually had, tripping the daily-loss cap early. See the matching note
        # in circuit_breaker.py. "" is the documented in-memory sentinel.
        try:
            from jarvis.config.runtime import is_offline

            if is_offline():
                db_path = ""
        except Exception:
            pass
        self.max_daily_loss_pct = max_daily_loss_pct
        self.max_total_drawdown_pct = max_total_drawdown_pct
        self.max_weekly_loss_pct = max_weekly_loss_pct
        self.daily_start_equity: float = 0.0
        self.weekly_start_equity: float = 0.0
        self.peak_equity: float = 0.0
        # Rolling drawdown (risk.drawdown_lookback_days; 0 = all-time peak and the step tiers, as before):
        # the size multiplier measures from the highest equity of the last N days, so an old peak stops
        # holding size down once it ages out. The hard halt in check_limits stays on the all-time peak.
        self.lookback_days = int(lookback_days or 0)
        self._highs: Dict[str, float] = {}  # day -> highest equity seen that day
        self._lock = threading.RLock()
        self.db_path = db_path
        # Day the in-memory baselines belong to; a change rolls the daily cap over.
        self._last_seen_date = self._today()
        self._last_seen_week = self._week()
        if self.db_path:
            ensure_data_dir()
            self._init_db()
            self._load_state()

    def set_clock(self, clock: Optional[Callable[[], datetime]]) -> None:
        """Inject the source of "today" (backtests pass bar time; live passes None -> UTC).

        The daily-loss cap resets on a UTC date change, which is NOT the broker's
        trading day — a server on GMT+2/+3 rolls over two or three hours into the
        session. Pass a broker-day clock here to align them.
        """
        self._now = clock if clock is not None else _utc_now

    def _today(self) -> str:
        return self._now().date().isoformat()

    def _week(self) -> str:
        y, w, _ = self._now().date().isocalendar()
        return f"{y}-W{w:02d}"

    def _connect(self) -> sqlite3.Connection:
        """Open the state DB with WAL and a busy timeout.

        Connections here are per-call — every method opens and closes its own —
        so the PRAGMAs have to be applied on each open; setting them once in
        `_init_db` would not reach `_save_state`. WAL lets a reader and a writer
        coexist, and `busy_timeout` makes a writer WAIT for the other instead of
        raising `database is locked` at the first moment of contention.
        """
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _init_db(self):
        if not self.db_path:
            return
        conn = self._connect()
        try:
            with conn:
                conn.execute('''
                    CREATE TABLE IF NOT EXISTS drawdown_state (
                        id INTEGER PRIMARY KEY,
                        daily_start_equity REAL,
                        peak_equity REAL,
                        last_saved_date TEXT
                    )
                ''')
                conn.execute("CREATE TABLE IF NOT EXISTS equity_daily_high (day TEXT PRIMARY KEY, high REAL)")
                # D3: record the shape of this file.
                migrate(conn, "drawdown_state", SCHEMA_VERSION, MIGRATIONS)
        finally:
            conn.close()

    def _load_state(self):
        if not self.db_path:
            return
        conn = self._connect()
        try:
            with conn:
                try:
                    cursor = conn.execute('SELECT daily_start_equity, peak_equity, last_saved_date, weekly_start_equity, week_key FROM drawdown_state WHERE id = 1')
                except sqlite3.OperationalError:
                    # A file the migration did not touch (e.g. stamped newer by
                    # another build) may lack the weekly columns: read v1 shape.
                    cursor = conn.execute('SELECT daily_start_equity, peak_equity, last_saved_date, 0.0, NULL FROM drawdown_state WHERE id = 1')
                row = cursor.fetchone()
                self._highs = {str(d): float(h or 0.0) for d, h in conn.execute("SELECT day, high FROM equity_daily_high")}
                if row:
                    self.daily_start_equity, self.peak_equity, last_saved_date_str, weekly, week_key = row
                    self.weekly_start_equity = float(weekly or 0.0)
                    
                    # Check for daily / weekly reset
                    stale = False
                    if last_saved_date_str != self._today():
                        self.daily_start_equity = 0.0
                        stale = True
                    if (week_key or "") != self._week():
                        self.weekly_start_equity = 0.0
                        stale = True
                    if stale:
                        self._save_state()
                else:
                    conn.execute('INSERT INTO drawdown_state (id, daily_start_equity, peak_equity, last_saved_date) VALUES (1, 0.0, 0.0, ?)',
                                (self._today(),))
        finally:
            conn.close()

    def _save_state(self):
        if not self.db_path:
            return
        conn = self._connect()
        try:
            with conn:
                try:
                    conn.execute('''
                        UPDATE drawdown_state
                        SET daily_start_equity = ?, peak_equity = ?, last_saved_date = ?,
                            weekly_start_equity = ?, week_key = ?
                        WHERE id = 1
                    ''', (self.daily_start_equity, self.peak_equity, self._today(),
                          self.weekly_start_equity, self._week()))
                except sqlite3.OperationalError:
                    # v1-shaped file (see _load_state): keep the daily/peak state.
                    conn.execute('''
                        UPDATE drawdown_state
                        SET daily_start_equity = ?, peak_equity = ?, last_saved_date = ?
                        WHERE id = 1
                    ''', (self.daily_start_equity, self.peak_equity, self._today()))
        finally:
            conn.close()

    def resume_baselines(self, current_equity: float) -> None:
        """Restart the daily-loss budget on a resume, WITHOUT erasing the peak.

        An operator "resume trading" clears the circuit breaker and lets the day
        start again from the current equity. It must not touch ``peak_equity``:
        that value is the only memory of how deep the account has fallen, and
        re-anchoring it (as ``reset_baselines`` does) silently forgives a real
        drawdown. If the max-drawdown limit is still breached, ``check_limits``
        must keep refusing trades -- that is the intended behaviour.

        Use ``reset_baselines`` only for a verified deposit/withdrawal/demo
        reset, where the equity level itself legitimately changed.
        """
        with self._lock:
            self.daily_start_equity = float(current_equity)
            self._last_seen_date = self._today()
            self._save_state()

    def reset_baselines(self, current_equity: float) -> None:
        """Re-anchor both baselines to `current_equity` after a real deposit/withdrawal.

        This is the ONLY supported way to move a baseline down. See the module
        docstring: the guard cannot tell a withdrawal from a crash, so it does not
        try, and an operator who just moved money must say so explicitly.
        """
        with self._lock:
            self.daily_start_equity = float(current_equity)
            self.weekly_start_equity = float(current_equity)
            self.peak_equity = float(current_equity)
            self._highs = {}  # highs from before a deposit/withdrawal describe another account size
            if self.db_path:
                conn = self._connect()
                try:
                    with conn:
                        conn.execute("DELETE FROM equity_daily_high")
                finally:
                    conn.close()
            self._save_state()

    def update_equity_benchmarks(self, current_equity: float, current_balance: float):
        with self._lock:
            changed = False

            # True daily reset check in case process stays open across midnight.
            current_date = self._today()
            if current_date != self._last_seen_date:
                self._last_seen_date = current_date
                self.daily_start_equity = 0.0
                changed = True
            current_week = self._week()
            if current_week != self._last_seen_week:
                self._last_seen_week = current_week
                self.weekly_start_equity = 0.0
                changed = True

            # No automatic re-anchoring: a 40% loss and a 40% withdrawal are
            # indistinguishable in a flat account, so guessing erased real losses
            # (and the daily baseline with them). Use reset_baselines() explicitly
            # when an operator has confirmed a deposit/withdrawal or demo reset.

            # Daily-loss baseline must be tracked on EQUITY consistently (not balance),
            # otherwise open positions make the daily-loss figure wrong.
            #
            # Both baselines move UP only (or from an unset/zeroed state).
            if self.daily_start_equity <= 0:
                self.daily_start_equity = current_equity
                changed = True
            if self.weekly_start_equity <= 0:
                self.weekly_start_equity = current_equity
                changed = True
            if self.peak_equity <= 0 or current_equity > self.peak_equity:
                self.peak_equity = current_equity
                changed = True

            if changed and self.db_path:
                self._save_state()
            self._note_high(current_date, current_equity)

    def _note_high(self, day: str, equity: float) -> None:
        """Record the day's highest equity. The first row ever is the all-time peak, so switching the
        lookback on forgives nothing until that row ages out."""
        value = float(max(equity, self.peak_equity) if not self._highs else equity)
        if value <= self._highs.get(day, 0.0) * 1.001:  # a new high within 0.1% is not worth a write
            return
        self._highs[day] = value
        if self.db_path:
            conn = self._connect()
            try:
                with conn:
                    conn.execute("INSERT OR REPLACE INTO equity_daily_high (day, high) VALUES (?, ?)", (day, value))
            finally:
                conn.close()

    def rolling_peak(self) -> float:
        """Highest equity of the last ``lookback_days`` days (the all-time peak when the lookback is off)."""
        if self.lookback_days <= 0 or not self._highs:
            return self.peak_equity
        cutoff = (self._now().date() - timedelta(days=self.lookback_days)).isoformat()
        return max((h for d, h in self._highs.items() if d >= cutoff), default=self.peak_equity)


    def get_risk_multiplier(self, current_equity: float) -> float:
        """Tiered risk multiplier that scales position sizing down as drawdown deepens.

        The bands are proportions of the configured hard drawdown limit. A tight
        10% limit stops adding risk at 80% of it (3 / 5 / 8); a 15% limit keeps
        the legacy 3.75 / 7.5 / 11.25 ladder with a 0.25 floor and lets
        ``check_limits`` perform the hard halt at 15%.
        """
        if self.peak_equity <= 0:
            return 1.0

        if self.lookback_days > 0:
            # Rolling economic drawdown (Yang & Zhong 2013): exposure in proportion to
            # (cap - dd) / (1 - dd), scaled so that no drawdown gives 1.0 and dd = cap gives 0.
            peak = self.rolling_peak()
            dd = max(0.0, (peak - current_equity) / peak) if peak > 0 else 0.0
            cap = max(0.001, float(self.max_total_drawdown_pct or 20.0) / 100.0)
            return max(0.0, min(1.0, ((cap - dd) / max(1e-9, 1.0 - dd)) / cap))

        dd_pct = max(0.0, ((self.peak_equity - current_equity) / self.peak_equity) * 100.0)

        max_dd = max(0.1, float(self.max_total_drawdown_pct or 10.0))
        if max_dd <= 10.0:
            # Tight 10% cap: 3 / 5 / 8, zero before the hard halt.
            t1, t2, t3, floor = max_dd * 0.30, max_dd * 0.50, max_dd * 0.80, 0.0
        else:
            # Legacy 15% cap: 3.75 / 7.5 / 11.25 with a 0.25 minimum; the hard
            # halt itself is enforced by check_limits at max_total_drawdown_pct.
            t1, t2, t3, floor = max_dd * 0.25, max_dd * 0.50, max_dd * 0.75, 0.25

        if dd_pct < t1:
            mult = 1.0
        elif dd_pct < t2:
            mult = 0.75
        elif dd_pct < t3:
            mult = 0.50
        else:
            mult = floor

        return mult

    def get_daily_risk_multiplier(self, current_equity: float) -> float:
        """Cut size once the day is down 2.5%; the hard halt still fires at 5%.

        This is separate from ``get_risk_multiplier`` (peak-to-equity drawdown):
        a bad *day* inside a healthy peak should reduce risk without pretending
        the account is in a deep peak drawdown.
        """
        if self.daily_start_equity <= 0:
            return 1.0
        daily_loss = max(
            0.0,
            ((self.daily_start_equity - current_equity) / self.daily_start_equity) * 100.0,
        )
        # Same limits for every account size (risk policy 2026-11-16); the nano
        # tier used to widen them to 6% daily / 12% total.
        derisk_start = min(DAILY_DERISK_START_PCT, self.max_daily_loss_pct)
        daily_cap = self.max_daily_loss_pct

        if daily_loss < derisk_start:
            return 1.0
        if daily_loss < daily_cap:
            return 0.50
        return 0.0

    def daily_budget_breach(self, current_equity: float, incoming_risk_usd: float,
                            cap_pct: Optional[float] = None) -> Optional[str]:
        """Reason to refuse an order whose stop would take the day past its loss cap, else None.

        check_limits only tests the loss already taken. Audit 2026-12-12: on 10 Dec the day was
        about -4.9% when a minimum-lot gold order risking 4.9% passed it, and the day closed near
        -9.6% against a 5% cap (the min-lot fallback also sidesteps the 0.5x daily de-risk).
        """
        start = float(self.daily_start_equity or 0.0)
        if start <= 0 or incoming_risk_usd <= 0:
            return None
        cap = float(self.max_daily_loss_pct if cap_pct is None else cap_pct)
        worst = (start - (float(current_equity) - float(incoming_risk_usd))) / start * 100.0
        if worst <= cap + 1e-9:
            return None
        return (f"DAILY_LOSS_BUDGET: this stop (${incoming_risk_usd:.2f}) would take the day to "
                f"-{worst:.2f}%, past the {cap:.2f}% daily loss cap.")

    def check_limits(
        self,
        current_equity: float,
        current_balance: float,
        allow_recovery: bool = False,
        recovery_max_pct: float = DAILY_RECOVERY_MAX_PCT,
    ) -> Dict[str, Any]:
        with self._lock:
            self.update_equity_benchmarks(current_equity, current_balance)

        # Daily loss check
        daily_loss_pct = 0.0
        if self.daily_start_equity > 0:
            daily_loss_pct = max(0.0, ((self.daily_start_equity - current_equity) / self.daily_start_equity) * 100.0)

        # Max drawdown check
        total_dd_pct = 0.0
        if self.peak_equity > 0:
            total_dd_pct = max(0.0, ((self.peak_equity - current_equity) / self.peak_equity) * 100.0)

        effective_daily_cap = self.max_daily_loss_pct
        effective_total_cap = self.max_total_drawdown_pct
        effective_recovery_max = recovery_max_pct

        weekly_loss_pct = 0.0
        if self.weekly_start_equity > 0:
            weekly_loss_pct = max(0.0, ((self.weekly_start_equity - current_equity) / self.weekly_start_equity) * 100.0)

        breaches = []
        daily_breached = daily_loss_pct >= effective_daily_cap
        total_breached = total_dd_pct >= effective_total_cap

        # A daily-loss breach may be waived ONLY by the RiskEngine's perfect-setup
        # recovery channel, and never past the absolute day recovery cap. A portfolio
        # drawdown breach is never waived.
        recovery_zone = bool(
            allow_recovery
            and daily_breached
            and not total_breached
            and daily_loss_pct <= float(effective_recovery_max) + 1e-9
        )
        if daily_breached and not recovery_zone:
            breaches.append(f"Max Daily Loss breached ({daily_loss_pct:.2f}% >= {effective_daily_cap:.2f}%). Trading halted for today.")
        if weekly_loss_pct >= self.max_weekly_loss_pct:
            breaches.append(f"Max Weekly Loss breached ({weekly_loss_pct:.2f}% >= {self.max_weekly_loss_pct:.2f}%). Trading halted for the week.")
        if total_breached:
            breaches.append(f"Max Portfolio Drawdown breached ({total_dd_pct:.2f}% >= {effective_total_cap:.2f}%). Circuit breaker triggered.")

        return {
            "passed": len(breaches) == 0,
            "daily_loss_pct": round(daily_loss_pct, 2),
            "total_dd_pct": round(total_dd_pct, 2),
            "weekly_loss_pct": round(weekly_loss_pct, 2),
            "breaches": breaches
        }

