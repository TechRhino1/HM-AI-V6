"""MT5 reports times on the BROKER's clock, not in UTC.

`position.time`, `deal.time` and `symbol_info_tick().time` are all seconds on the
broker server's clock. XM runs EET/EEST - GMT+2 in winter, GMT+3 in summer - so a
value read as UTC is 2-3 hours ahead of the truth.

That error is not cosmetic, because most consumers subtract such a value from the
real UTC clock:

    duration = datetime.now(timezone.utc) - open_time      # 2-3 hours SHORT

and then clamp it with `max(0.0, ...)`, which turns the whole first three hours of
a position's life into a flat zero. In `position_monitor.py` that duration drives
the horizon-adaptive stagnation exits, so the SCALP "45 minutes without progress"
rule could not fire until 3h45m, and the `if open_dur_sec > 0:` guard skipped the
entire time-decay block - in exactly the window those rules exist to police.

The offset is derived from the broker's own freshest tick rather than hardcoded,
because it moves by an hour with the broker's DST and varies by broker (GMT+2/+3
for XM, +5:30 for India, and so on). Deriving it also means the fix holds if the
account is ever pointed at a different server.

Failure is explicit, never silent: if no trustworthy offset can be derived this
returns 0, which is the previous behaviour, and logs a warning once so the
degradation is visible rather than buried.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Iterable, Optional

logger = logging.getLogger(__name__)

# Brokers sit on whole or half hours (GMT+2, +3, +5:30, +9:30). A freshly
# updated tick lands within seconds of one of those boundaries; a STALE tick
# (market closed over a weekend) lands at an arbitrary offset. Requiring the
# candidate to sit near a boundary is what separates the two.
_GRANULARITY_SEC = 1800
_TOLERANCE_SEC = 300

# Sanity range for a real broker offset. Anything outside this is a bad reading.
_MIN_OFFSET_SEC = -12 * 3600
_MAX_OFFSET_SEC = 14 * 3600

# The offset only changes at a DST transition, so it does not need re-deriving on
# every position sync - and each derivation costs an MT5 round-trip per symbol.
_CACHE_TTL_SEC = 600

# The offset is a property of the SERVER, so any symbol's fresh tick yields the
# same answer. That matters because the natural caller passes exactly one symbol
# (the position's), and a single slowly-updating symbol breaks the derivation:
# gold's tick runs ~17 minutes behind EURUSD's, which lands 799s away from the
# nearest 30-minute boundary and trips the 300s staleness tolerance. The result
# was a silent offset of 0 - the exact bug this module exists to prevent - for
# every caller that happened to hold gold. Retrying across liquid majors costs
# one extra round-trip only when the first attempt already failed.
_FALLBACK_OFFSET_SYMBOLS = ("EURUSD", "GBPUSD", "USDJPY", "US500", "US30", "AUDUSD")

# Trades through the daily close and the weekend, so it is asked every time: prices exactly 30 or 60
# minutes old land on a boundary and read as a clock that far behind (live 2026-12-15 22:24 UTC).
_ALWAYS_ON_SYMBOL = "BTCUSD"
_RECHECK_SEC = 60

_CACHE_LOCK = threading.Lock()
_cache: dict = {"offset": None, "at": 0.0, "warned": False, "low_ticks": {}}


def _derive_offset(mt5_module, symbols: Iterable[str], clock: float) -> Optional[tuple]:
    """Return (broker offset in seconds, the tick time it came from), or None if no trustworthy reading.

    Uses the FRESHEST tick across the given symbols: ticks are server-stamped, so
    the newest one is the closest thing to "now" on the broker's clock.

    Two things have to be true before a tick is readable at all, and each was
    independently fatal here:

    1. **The terminal must be initialized in THIS process.** `symbol_info_tick`
       returns ``None`` for every symbol otherwise, which looks exactly like "no
       trustworthy reading" and silently degrades the offset to 0. The execution
       client only initializes the terminal for modes that place orders, so a
       paper/backtest process that merely *reads* data never had it. Same defect
       as the market-data path — see `broker_symbols.ensure_mt5_terminal`.

       That ensure is handed THIS module, not the global package. It used to be
       the global one, which ignored the caller's injection outright: a test
       that passed a fake still attached to the real terminal, and with none
       installed `mt5.initialize()` never returns.
    2. **The symbol must be the BROKER's, not the canonical one.** MT5 knows gold
       as ``GOLD.i#``; ``symbol_info_tick("XAUUSD")`` is ``None``. Passing
       canonical names therefore dropped every symbol and returned 0 even with a
       healthy terminal. Callers that already hold broker symbols are unaffected;
       resolution is idempotent and cached.
    """
    # 1. Make sure the terminal exists in this process before asking it anything.
    try:
        from jarvis.data.broker_symbols import ensure_mt5_terminal  # local: avoid import cycle

        ensure_mt5_terminal(mt5_module=mt5_module)
    except Exception as e:
        logger.debug("ensure_mt5_terminal failed during broker-offset derivation: %s", e)

    # 2. Ask about the symbol the broker actually knows.
    try:
        from jarvis.data.broker_symbols import resolve_broker_symbol

        resolve = resolve_broker_symbol
    except Exception:
        resolve = lambda s: s  # noqa: E731 - degrade to the previous behaviour

    newest = 0
    for sym in symbols:
        try:
            broker_sym = resolve(sym, mt5_module=mt5_module) or sym
        except Exception:
            broker_sym = sym
        try:
            tick = mt5_module.symbol_info_tick(broker_sym)
        except Exception as e:
            logger.debug("symbol_info_tick failed for %s: %s", broker_sym, e)
            continue
        if tick is None:
            continue
        try:
            newest = max(newest, int(getattr(tick, "time", 0) or 0))
        except (TypeError, ValueError):
            continue

    if newest <= 0:
        return None

    candidate = newest - int(clock)
    snapped = round(candidate / _GRANULARITY_SEC) * _GRANULARITY_SEC

    if abs(candidate - snapped) > _TOLERANCE_SEC:
        # Not near a boundary: the tick is stale, not the offset.
        return None
    if not (_MIN_OFFSET_SEC <= snapped <= _MAX_OFFSET_SEC):
        return None
    return int(snapped), newest


def pending_order_age(setup_time: float, now: float, server_now: float,
                      raw_setup: Optional[float] = None) -> float:
    """Seconds since a pending order was placed: the smallest non-negative reading.

    ``setup_time`` is the UTC-converted stamp, ``raw_setup`` the broker's own ``time_setup``.
    Comparing ``raw_setup`` with the broker tick clock (``server_now``) needs no derived offset,
    so a wrong offset can no longer age a fresh order (2026-11-23: three EURUSD limits read
    exactly 120.0m old and were cancelled 1 s after placement).
    shortcut: an order older than the broker offset reads younger by that offset; TTLs are <= 40 min."""
    if not setup_time or setup_time <= 0:
        return 0.0
    ages = [now - setup_time, server_now - (raw_setup or setup_time)]
    ages = [a for a in ages if a >= 0]
    return min(ages) if ages else 0.0


# The broker's wall clock for BAR timestamps. Measured on XMGlobal-MT5 (2026-11-14):
# weekly opens sit at a fixed broker hour except in the week between the EU and US
# DST changes, i.e. the server follows the EU calendar (UTC+3 summer / UTC+2 winter).
BROKER_TZ = "Europe/Athens"


def broker_bar_times_to_utc(times, live_offset_sec: Optional[float] = None):
    """Convert MT5 bar times (broker wall clock) to a tz-aware UTC Series.

    Accepts MT5 epoch seconds or datetimes that carry the broker wall clock
    (naive, or mislabelled as UTC as the old lake files are). Per-bar DST comes
    from BROKER_TZ, so a 95-day history spanning a DST change is right on both
    sides. If the live measured offset disagrees with BROKER_TZ, the server is
    on another clock and its measured offset is applied instead.
    """
    import numpy as np
    import pandas as pd

    s = pd.Series(times)
    if pd.api.types.is_numeric_dtype(s):
        wall = pd.to_datetime(s, unit="s")
    else:
        wall = pd.to_datetime(s)
        if wall.dt.tz is not None:
            wall = wall.dt.tz_convert("UTC").dt.tz_localize(None)

    off = int(live_offset_sec or 0)  # 0 = offset unknown -> trust the measured calendar
    if off:
        cal_off = int(pd.Timestamp.now(tz=BROKER_TZ).utcoffset().total_seconds())
        if off != cal_off:
            # shortcut: a non-EET server gets one constant offset for every bar; give it its own tz if it has DST.
            return (wall - pd.Timedelta(seconds=off)).dt.tz_localize("UTC")

    # Ambiguous hour (EU fall-back Sunday) -> standard time; skipped hour -> next valid one.
    # A 24/7 market (crypto) prints that hour twice: the earlier bar is the DST one, else
    # both mapped to standard time and the series failed validation on duplicate timestamps.
    local = wall.dt.tz_localize(BROKER_TZ, ambiguous=wall.duplicated(keep="last").to_numpy(),
                                nonexistent="shift_forward")
    return local.dt.tz_convert("UTC")


def broker_utc_offset(mt5_module=None, symbols: Iterable[str] = (), now: Optional[float] = None) -> int:
    """Seconds the broker's server clock is AHEAD of real UTC.

    Returns 0 when no trustworthy reading is available - the previous (wrong, but
    visible) behaviour - and warns once so the degradation is not silent.

    `now` is injectable for tests.
    """
    clock = time.time() if now is None else now
    with _CACHE_LOCK:
        if _cache["offset"] is not None and (clock - _cache["at"]) < _CACHE_TTL_SEC:
            return _cache["offset"]

    if mt5_module is None:
        try:
            import MetaTrader5 as mt5_module  # type: ignore
        except Exception:
            with _CACHE_LOCK:
                return _cache["offset"] or 0

    reading = _derive_offset(mt5_module, dict.fromkeys([*symbols, _ALWAYS_ON_SYMBOL]), clock)
    if reading is None:
        extra = [s for s in _FALLBACK_OFFSET_SYMBOLS if s not in set(symbols)]
        if extra:
            reading = _derive_offset(mt5_module, extra, clock)

    with _CACHE_LOCK:
        if reading is None:
            if not _cache["warned"]:
                _cache["warned"] = True
                logger.warning(
                    "Could not derive the broker UTC offset from any tick. Times will be "
                    "treated as UTC, which under-reports holding durations by the broker's "
                    "offset (2-3h for XM). Passing the position symbols usually fixes this."
                )
            return _cache["offset"] or 0

        offset, tick = reading
        known, low_ticks = _cache["offset"], _cache["low_ticks"]
        key = frozenset(symbols)
        if known is not None and offset < known and tick <= low_ticks.get(key, tick):
            # An old price can only read LOW. Keep the known offset until a second look at the SAME symbols
            # finds a newer price, which is what a real clock change (autumn DST) does.
            low_ticks[key] = tick
            _cache["at"] = clock - _CACHE_TTL_SEC + _RECHECK_SEC
            return known

        _cache.update(offset=offset, at=clock, low_ticks={})
        return offset


def server_epoch_to_utc(server_epoch: float, mt5_module=None, symbols: Iterable[str] = ()) -> datetime:
    """Convert a broker-server epoch (MT5 `.time`) into a tz-aware UTC datetime."""
    offset = broker_utc_offset(mt5_module=mt5_module, symbols=symbols)
    return datetime.fromtimestamp(float(server_epoch) - offset, tz=timezone.utc)


def server_epoch_to_utc_str(server_epoch: float, mt5_module=None, symbols: Iterable[str] = ()) -> str:
    """Same as `server_epoch_to_utc`, formatted the way MT5 callers expect."""
    return server_epoch_to_utc(server_epoch, mt5_module=mt5_module, symbols=symbols).strftime(
        "%Y-%m-%d %H:%M:%S"
    )


def reset_cache() -> None:
    """Drop the cached offset. For tests and for a broker/server change."""
    with _CACHE_LOCK:
        _cache["offset"] = None
        _cache["at"] = 0.0
        _cache["warned"] = False
        _cache["low_ticks"] = {}
