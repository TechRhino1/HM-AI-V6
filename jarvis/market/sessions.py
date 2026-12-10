from datetime import datetime, timezone, timedelta
import functools
from typing import Dict, Any, Optional, Tuple, ClassVar
import zoneinfo

try:
    IST_TZ = zoneinfo.ZoneInfo("Asia/Kolkata")
except Exception:
    IST_TZ = timezone(timedelta(hours=5, minutes=30))

# FX/metals week: Friday 17:00 New York close to Sunday 17:00 New York open (the market
# convention, DST-aware). Fixed 21:00 UTC was an hour early every northern winter.
NY_TZ = zoneinfo.ZoneInfo("America/New_York")  # tzdata on Windows (requirements.txt)


# Daily rollover: 17:00 New York (broker midnight, NY + 7 h), when every overnight swap is charged.
ROLLOVER_FLATTEN_MIN = 15.0       # engine positions are closed this close to the rollover
ROLLOVER_ENTRY_CUTOFF_MIN = 30.0  # and no new engine entry is taken this close to it
ROLLOVER_CARRY_SETTLE_MIN = 60.0  # one that carried anyway closes once the rollover spread has settled


def _ny_17(d) -> datetime:
    return datetime(d.year, d.month, d.day, 17, 0, tzinfo=NY_TZ).astimezone(timezone.utc)


def next_rollover(dt: datetime) -> datetime:
    """UTC instant of the next 17:00 New York rollover strictly after ``dt`` (DST-aware)."""
    ny = dt.astimezone(NY_TZ)
    r = _ny_17(ny.date())
    return r if dt < r else _ny_17(ny.date() + timedelta(days=1))


def last_rollover(dt: datetime) -> datetime:
    """UTC instant of the most recent 17:00 New York rollover at or before ``dt``."""
    return _ny_17(next_rollover(dt).astimezone(NY_TZ).date() - timedelta(days=1))


def minutes_to_rollover(dt: datetime) -> float:
    return (next_rollover(dt) - dt).total_seconds() / 60.0


def fx_weekend_window(dt: datetime, close_hm: Tuple[int, int] = (17, 0), reopen_hm: Tuple[int, int] = (17, 0),
                      calendar: Optional[Dict[str, Dict[str, str]]] = None) -> Tuple[datetime, datetime]:
    """(close, reopen) in UTC of the weekend that ends the trading week containing ``dt``;
    once the market has reopened on Sunday this is the coming weekend. ``calendar`` (us_holidays
    shape) moves the close: a closed Friday ends the week on Thursday, an early close comes forward."""
    ny = dt.astimezone(NY_TZ)
    wd = ny.weekday()
    friday = ny.date() + timedelta(days=(4 - wd) if wd <= 4 else -(wd - 4))
    sunday = friday + timedelta(days=2)

    def at(d, hm):
        return datetime(d.year, d.month, d.day, hm[0], hm[1], tzinfo=NY_TZ)

    if ny >= at(sunday, reopen_hm):  # Sunday evening, already open: the next weekend
        friday, sunday = friday + timedelta(days=7), sunday + timedelta(days=7)
    last, close = friday, close_hm
    cal = calendar or {}
    while last.isoformat() in (cal.get("closed") or {}) and last.weekday() > 0:
        last -= timedelta(days=1)
    early = _early_close_hm((cal.get("early") or {}).get(last.isoformat(), ""))
    if early and early < close:
        close = early
    return at(last, close).astimezone(timezone.utc), at(sunday, reopen_hm).astimezone(timezone.utc)


def _early_close_hm(text: str) -> Optional[Tuple[int, int]]:
    """'1:00 p.m.' -> (13, 0); None when there is no time in the text."""
    import re
    m = re.search(r"(\d{1,2}):(\d{2})\s*([ap])", str(text or "").lower())
    return (int(m.group(1)) % 12 + (12 if m.group(3) == "p" else 0), int(m.group(2))) if m else None


# Broker week per symbol in New York time; the broker clock follows New York (GER40 still closed
# at 15:59 NY on 2026-10-30, after Europe had left DST). Last Friday bar / first Sunday bar on real
# MT5 M1, Oct-Nov 2026: FX 16:57/17:00, metals 16:57/18:00, US30 NAS100 16:59/18:00, GER40 UK100 15:59/18:05.
_EU_INDEX_TAGS = ("GER", "DE40", "DAX", "UK100", "FTSE", "FRA40", "CAC", "EU50", "STOXX", "SPA35", "ESP35")
_REOPEN_18_TAGS = ("XAU", "XAG", "GOLD", "SILVER", "US30", "NAS100", "US100", "US500", "SPX", "DJ30")


def week_hours(symbol: str) -> Tuple[Tuple[int, int], Tuple[int, int]]:
    """((close_h, close_m), (reopen_h, reopen_m)) New York time for a non-crypto symbol."""
    s = (symbol or "").upper()
    if any(t in s for t in _EU_INDEX_TAGS):
        return (16, 0), (18, 5)
    if any(t in s for t in _REOPEN_18_TAGS):
        return (17, 0), (18, 0)
    return (17, 0), (17, 0)


def _easter(y: int):
    """Gregorian Easter Sunday (anonymous / Meeus algorithm)."""
    from datetime import date
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    return date(y, month, (h + l_ - 7 * m + 114) % 31 + 1)


def symbol_class(symbol: str) -> str:
    """'EU_INDEX', 'US_HOURS' (metals, US indices) or 'FX' for a non-crypto symbol."""
    s = (symbol or "").upper()
    if any(t in s for t in _EU_INDEX_TAGS):
        return "EU_INDEX"
    return "US_HOURS" if any(t in s for t in _REOPEN_18_TAGS) else "FX"


@functools.lru_cache(maxsize=32)
def broker_holidays(cls: str, year: int) -> Dict[str, Dict[str, str]]:
    """Closures and 13:00 New York early closes that move a week close, per symbol class, as this
    broker actually trades them. Measured on real MT5 H1/M1 bars (Dec 2025 - Nov 2026):
      Dec 24, Dec 31   FX, metals, US indices last bar 12:00 NY (13:00 close); GER40 shut, UK100 ~08:00
      Dec 25, Jan 1    everything shut; Dec 26 GER40/UK100 shut, the rest open
      Good Friday      FX open all day; gold shut, US indices ~10:00; GER40/UK100 shut
      Juneteenth, Jul 3 (observed), Thanksgiving, Black Friday
                       metals and US indices 13:00 NY (US30 last bar 13:09 on 2026-11-27); FX, GER40, UK100 normal
    A day is listed as closed where trading ends before mid-morning. shortcut: rules, not the broker's
    own session table (the MT5 Python API does not expose it); recheck each December on real bars."""
    from datetime import date

    def observed(d):  # Saturday -> Friday, Sunday -> Monday
        return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d

    good_friday = _easter(year) - timedelta(days=2)
    nov1 = date(year, 11, 1)
    thanksgiving = nov1 + timedelta(days=(3 - nov1.weekday()) % 7 + 21)
    xmas, new_year = observed(date(year, 12, 25)), date(year, 1, 1)
    closed = {xmas.isoformat(): "Christmas", new_year.isoformat(): "New Year's Day"}
    early: Dict[str, str] = {}
    eves = [date(year, 12, 24), date(year, 12, 31)]
    if cls == "EU_INDEX":
        for d, n in ((good_friday, "Good Friday"), (date(year, 12, 26), "Boxing Day"),
                     (eves[0], "Christmas Eve"), (eves[1], "New Year's Eve")):
            closed[d.isoformat()] = n
    else:
        for d in eves:
            early[d.isoformat()] = "1:00 p.m."
        if cls == "US_HOURS":
            closed[good_friday.isoformat()] = "Good Friday"
            for d in (observed(date(year, 6, 19)), observed(date(year, 7, 4)), thanksgiving,
                      thanksgiving + timedelta(days=1)):
                early[d.isoformat()] = "1:00 p.m."
    return {"closed": closed, "early": {k: v for k, v in early.items() if k not in closed}}


def _holiday_calendar(symbol: str) -> Dict[str, Dict[str, str]]:
    """This symbol's broker holidays for last/this/next year; {} offline, so the backtest evidence
    keeps the regular hours it was measured on."""
    try:
        from jarvis.config.runtime import is_offline
        if is_offline():
            return {}
    except Exception:
        pass
    cls, year = symbol_class(symbol), datetime.now(timezone.utc).year
    out: Dict[str, Dict[str, str]] = {"closed": {}, "early": {}}
    for y in (year - 1, year, year + 1):
        h = broker_holidays(cls, y)  # cached; read-only here
        out["closed"].update(h["closed"])
        out["early"].update(h["early"])
    return out

from jarvis.data.schemas import SessionContext

class SessionEngine:
    """Calculates active trading sessions, prime volume hours, killzones, and global market open/closed status."""

    # Killzone definitions (UTC hours) — institutional high-probability entry windows
    KILLZONES: ClassVar[Dict[str, Tuple[int, int]]] = {
        "LONDON_OPEN":  (7, 10),   # 07:00-10:00 UTC — first directional move of the day
        "NY_OPEN":      (12, 15),  # 12:00-15:00 UTC — highest volume, news reactions
        "LONDON_CLOSE": (15, 17),  # 15:00-17:00 UTC — mean reversion / position unwinding
    }
    ASIAN_RANGE = (0, 7)  # 00:00-07:00 UTC — defines the daily range box

    # Phase 4: Killzone performance tracking
    KILLZONE_PERFORMANCE: ClassVar[Dict[str, Dict[str, float]]] = {
        kz: {"trades": 0, "wins": 0, "win_rate": 0.0, "expectancy_r": 0.0} for kz in KILLZONES.keys()
    }

    # Marks a 24/7 instrument. `jarvis.data.tradingview_provider._CRYPTO_SYMBOLS`
    # serves a longer list (XRP, ADA, DOGE, AVAX, DOT, BNB...); those were falling
    # through to the 24/5 Forex schedule below, so a crypto bar on a Saturday was
    # reported as a closed market.
    CRYPTO_TAGS = ("BTC", "ETH", "SOL", "XRP", "ADA", "DOGE", "AVAX", "DOT", "BNB", "CRYPTO")

    @staticmethod
    def _as_utc(dt: Optional[datetime]) -> datetime:
        """Normalise an input timestamp to UTC.

        Every window in this module is defined in UTC — the field is literally
        named `utc_hour` and the schedule is "closes 21:00 UTC" — so an aware
        datetime arriving in another zone has to be *converted*, not read as-is.
        `market_context` passes bar timestamps straight through when they already
        carry a tzinfo, and MT5-derived timestamps run on the broker's clock, so
        reading `.hour` off those shifts every boundary by the broker offset.
        """
        if dt is None:
            return datetime.now(timezone.utc)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    @staticmethod
    def get_current_session(dt: Optional[datetime] = None) -> SessionContext:
        dt = SessionEngine._as_utc(dt)

        hour = dt.hour
        weekday = dt.weekday()  # 0=Monday, 6=Sunday

        # The market is shut from Friday 21:00 UTC to Sunday 21:00 UTC, so there
        # is no session to name at the weekend. `is_prime_session` already
        # carried that, but `current_session` is also printed into analyst
        # narratives and the copilot context, where "LONDON_NY_OVERLAP" on a
        # Saturday afternoon is simply wrong.
        if weekday >= 5:
            return SessionContext(
                current_session="OFF_HOURS",
                is_prime_session=False,
                utc_hour=hour,
                day_of_week=weekday,
            )

        # Session intervals in UTC, checked most-specific first:
        # Asian:          00:00 - 07:00 UTC (Tokyo/Sydney) — 07:00 is the London open
        # London:         07:00 - 16:00 UTC
        # London/NY Overlap: 12:00 - 16:00 UTC
        # New York:       16:00 - 21:00 UTC — 12:00-16:00 is named as the overlap
        session_name = "OFF_HOURS"
        if 12 <= hour < 16:
            session_name = "LONDON_NY_OVERLAP"
        elif 7 <= hour < 16:
            session_name = "LONDON"
        elif 12 <= hour < 21:
            session_name = "NEW_YORK"
        elif 0 <= hour < 9:
            session_name = "ASIAN"
        elif 21 <= hour <= 23:
            session_name = "SYDNEY_PACIFIC"

        # Prime volume window is typically 07:00 - 20:59 UTC during weekdays (Monday to Friday)
        is_weekday = weekday < 5
        is_prime = is_weekday and (7 <= hour <= 20)

        return SessionContext(
            current_session=session_name,
            is_prime_session=is_prime,
            utc_hour=hour,
            day_of_week=weekday
        )

    @staticmethod
    def get_active_killzone(dt: Optional[datetime] = None) -> Dict[str, Any]:
        """Determine which killzone (if any) is currently active.
        
        Returns dict with:
        - 'active_killzone': str or None — 'LONDON_OPEN', 'NY_OPEN', 'LONDON_CLOSE', or None
        - 'is_in_killzone': bool — True if in any killzone
        - 'is_asian_range': bool — True if in Asian range accumulation window
        - 'killzone_minutes_remaining': int — minutes until current killzone ends

        Weekends return no killzone: these are institutional weekday windows, and
        `is_forex_killzone_active` is used as a hard Forex entry filter while
        `is_in_killzone` is written into the online-ML feature vector — a weekend
        bar would have trained `is_killzone=1` on a closed market.
        """
        dt = SessionEngine._as_utc(dt)

        hour = dt.hour
        active_kz = None
        minutes_remaining = 0

        if dt.weekday() < 5:
            for kz_name, (start_h, end_h) in SessionEngine.KILLZONES.items():
                if start_h <= hour < end_h:
                    active_kz = kz_name
                    minutes_remaining = (end_h - hour) * 60 - dt.minute
                    break

        is_asian = dt.weekday() < 5 and (
            SessionEngine.ASIAN_RANGE[0] <= hour < SessionEngine.ASIAN_RANGE[1]
        )

        return {
            "active_killzone": active_kz,
            "is_in_killzone": active_kz is not None,
            "is_asian_range": is_asian,
            "killzone_minutes_remaining": minutes_remaining
        }

    @staticmethod
    def is_forex_killzone_active(dt: Optional[datetime] = None) -> bool:
        """Quick check: is the current time within a Forex killzone window?
        Used as a hard filter for Forex entries — only trade during London/NY killzones."""
        kz = SessionEngine.get_active_killzone(dt)
        return kz["is_in_killzone"]

    @staticmethod
    def update_killzone_performance(killzone: str, outcome_r: float) -> None:
        """Update killzone performance with trade outcome."""
        if killzone in SessionEngine.KILLZONE_PERFORMANCE:
            perf = SessionEngine.KILLZONE_PERFORMANCE[killzone]
            perf["trades"] += 1
            if outcome_r > 0:
                perf["wins"] += 1
            perf["win_rate"] = perf["wins"] / perf["trades"]
            # Update expectancy using running average
            old_total = perf.get("total_r", 0.0)
            perf["total_r"] = old_total + outcome_r
            perf["expectancy_r"] = perf["total_r"] / perf["trades"]

    @staticmethod
    def get_killzone_performance(killzone: str) -> Dict[str, float]:
        """Get performance stats for a killzone."""
        if killzone in SessionEngine.KILLZONE_PERFORMANCE:
            return dict(SessionEngine.KILLZONE_PERFORMANCE[killzone])
        return {"trades": 0, "wins": 0, "win_rate": 0.0, "expectancy_r": 0.0}

    @staticmethod
    def is_index_prime_session(dt: Optional[datetime] = None) -> bool:
        """Determines if the current time falls within US Equity Cash Market core liquidity hours (14:00 to 19:59 UTC).
        Captures institutional morning trend and afternoon continuation while avoiding opening/closing whipsaws."""
        dt = SessionEngine._as_utc(dt)
        return dt.weekday() < 5 and (14 <= dt.hour <= 19)

    @staticmethod
    def minutes_to_week_close(symbol: str, dt: Optional[datetime] = None) -> Optional[float]:
        """Minutes until this symbol's weekend close (0.0 while closed); None for 24/7 crypto."""
        win = SessionEngine.week_window(symbol, dt)
        if win is None:
            return None
        dt = SessionEngine._as_utc(dt)
        close, reopen = win
        return 0.0 if close <= dt < reopen else (close - dt).total_seconds() / 60.0

    @staticmethod
    def week_window(symbol: str, dt: Optional[datetime] = None) -> Optional[Tuple[datetime, datetime]]:
        """(close, reopen) UTC of this symbol's weekend (broker hours, US holidays); None for crypto."""
        if any(tag in (symbol or "").upper() for tag in SessionEngine.CRYPTO_TAGS):
            return None
        close_hm, reopen_hm = week_hours(symbol)
        return fx_weekend_window(SessionEngine._as_utc(dt), close_hm, reopen_hm, _holiday_calendar(symbol))

    @staticmethod
    def get_market_trading_status(symbol: str = "XAUUSD", dt: Optional[datetime] = None) -> Dict[str, Any]:
        """
        Determines exact market operational status, weekend closure, and opening schedules in IST & UTC.
        """
        dt = SessionEngine._as_utc(dt)

        sym_upper = (symbol or "XAUUSD").upper()

        # 1. Crypto assets operate 24/7 continuously
        if any(tag in sym_upper for tag in SessionEngine.CRYPTO_TAGS):
            return {
                "symbol": symbol,
                "is_open": True,
                "market_type": "CRYPTO_24_7",
                "status": "OPEN",
                "status_badge": "🟢 24/7 LIVE MARKET",
                "status_text": "Market is OPEN (Continuous 24/7 Crypto Trading)",
                "next_event": "Continuous 24/7 Trading",
                "next_open_ist": "Always Open",
                "next_open_utc": "",
                "countdown_seconds": 0,
                "countdown_formatted": "Live Now",
                "reason": "Crypto instruments trade continuously, including weekends.",
            }

        # 2. Forex & Spot Metals (Gold / Currencies / Indices)
        # Week: Friday 17:00 New York close to Sunday 17:00 New York open (fx_weekend_window).
        weekday = dt.weekday()  # 0=Mon, 1=Tue, 2=Wed, 3=Thu, 4=Fri, 5=Sat, 6=Sun
        hour = dt.hour
        week_close_utc, week_open_utc = SessionEngine.week_window(sym_upper, dt)
        is_weekend_closed = week_close_utc <= dt < week_open_utc

        if is_weekend_closed:
            next_open_utc = week_open_utc
            diff_sec = max(0, (next_open_utc - dt).total_seconds())

            hours = int(diff_sec // 3600)
            mins = int((diff_sec % 3600) // 60)
            days = hours // 24
            rem_hours = hours % 24

            countdown_str = f"{days}d {rem_hours}h {mins}m" if days > 0 else f"{hours}h {mins}m"
            next_open_ist_dt = next_open_utc.astimezone(IST_TZ)
            next_open_ist_str = next_open_ist_dt.strftime("%a %b %d, %I:%M %p IST")

            return {
                "symbol": symbol,
                "is_open": False,
                "market_type": "FOREX_METALS_24_5",
                "status": "CLOSED_WEEKEND",
                "status_badge": "🔴 MARKET CLOSED (WEEKEND)",
                "status_text": f"Market is CLOSED for the weekend. Re-opens {next_open_ist_str} (in {countdown_str}).",
                "next_event": f"Re-opens {next_open_ist_str}",
                "next_open_ist": next_open_ist_str,
                "next_open_utc": next_open_utc.isoformat(),
                "countdown_seconds": int(diff_sec),
                "countdown_formatted": countdown_str,
                "reason": "Global Forex & Spot Metals markets are closed on weekends (Friday 17:00 to Sunday 17:00 New York time)."
            }
        else:
            # Check weekday daily rollover break on spot metals (XM / MT5 server 23:59-01:05 EET = ~21:58-23:06 UTC)
            is_metals = any(k in sym_upper for k in ["XAU", "GOLD", "XAG", "SILVER"])
            if is_metals and weekday in (0, 1, 2, 3, 4):
                if (hour == 21 and dt.minute >= 58) or hour == 22 or (hour == 23 and dt.minute < 6):
                    target_date = dt.date()
                    next_open_utc = datetime(target_date.year, target_date.month, target_date.day, 23, 6, 0, tzinfo=timezone.utc)
                    if next_open_utc < dt:
                        next_open_utc += timedelta(days=1)
                    diff_sec = max(0, (next_open_utc - dt).total_seconds())
                    mins = max(1, int((diff_sec + 59) // 60))
                    next_open_ist_dt = next_open_utc.astimezone(IST_TZ)
                    next_open_ist_str = next_open_ist_dt.strftime("%I:%M %p IST")
                    return {
                        "symbol": symbol,
                        "is_open": False,
                        "market_type": "FOREX_METALS_24_5",
                        "status": "CLOSED_DAILY_ROLLOVER",
                        "status_badge": "🟡 DAILY ROLLOVER BREAK",
                        "status_text": f"Spot Metals in daily rollover break. Re-opens {next_open_ist_str} (in {mins}m).",
                        "next_event": f"Re-opens {next_open_ist_str}",
                        "next_open_ist": next_open_ist_str,
                        "next_open_utc": next_open_utc.isoformat(),
                        "countdown_seconds": int(diff_sec),
                        "countdown_formatted": f"{mins}m",
                        "reason": "Broker pauses trading on Spot Metals daily between 23:59 and 01:05 server time for maintenance and rollover."
                    }

            # Market is open on weekdays
            next_close_utc = week_close_utc
            diff_sec = max(0, (next_close_utc - dt).total_seconds())

            hours = int(diff_sec // 3600)
            mins = int((diff_sec % 3600) // 60)
            days = hours // 24
            rem_hours = hours % 24
            countdown_str = f"{days}d {rem_hours}h {mins}m" if days > 0 else f"{hours}h {mins}m"
            next_close_ist_dt = next_close_utc.astimezone(IST_TZ)
            next_close_ist_str = next_close_ist_dt.strftime("%a %b %d, %I:%M %p IST")

            return {
                "symbol": symbol,
                "is_open": True,
                "market_type": "FOREX_METALS_24_5",
                "status": "OPEN",
                "status_badge": "🟢 MARKET OPEN (24/5)",
                "status_text": f"Market is OPEN (Closes {next_close_ist_str} in {countdown_str})",
                "next_event": f"Closes {next_close_ist_str}",
                "next_open_ist": "Currently Open",
                "next_open_utc": "",
                "countdown_seconds": int(diff_sec),
                "countdown_formatted": countdown_str,
                "reason": "Global Forex & Spot Metals markets trade continuously from "
                          "Sunday 17:00 to Friday 17:00 New York time.",
            }
