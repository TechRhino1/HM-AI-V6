"""
HM Algo 2.0 — High-Performance Telemetry, Trading & Web Terminal Server.
Provides REST, JSON streaming, manual trading execution, position management, news feed, and static assets.
"""
import os
import json
import gzip
import hashlib
import logging
import mimetypes
import math
import socketserver
import sqlite3
from datetime import datetime, timezone, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse
from typing import Any, Optional, Dict, Tuple, ClassVar

from jarvis.application.state_manager import StateManager, GLOBAL_STATE
from jarvis.application.radar_sort import radar_sort_key
import threading
import time
from jarvis.market.data_feed import DataFeedEngine, first_untrusted_frame, first_unusable_frame
from jarvis.data.broker_symbols import terminal_live
from jarvis.api.copilot import JarvisCopilot
from jarvis.execution.mt5_client import MT5Client
from jarvis.data.schemas import ExecutionMode
from jarvis.data.symbol_registry import resolve as resolve_symbol, _REGISTRY
from jarvis.intelligence.symbol_profile_config import SYMBOL_PROFILES
from jarvis.market.sessions import SessionEngine
from jarvis.api.remote_auth import RemoteAuthEngine
from jarvis.config.settings import SETTINGS
from jarvis.common.bounded_cache import BoundedTTLCache
from jarvis.observability import bind, new_request_id, unbind
from jarvis.observability.instruments import HTTP_LATENCY, HTTP_REQUESTS
from jarvis.observability.metrics import REGISTRY
from jarvis.config.paths import resolve_db_path

# Present = the Windows watchdog task (tools/ensure_engine.ps1) leaves a stopped engine stopped.
ENGINE_KEEPALIVE_OFF = resolve_db_path("engine_keepalive.off")

logger = logging.getLogger("JARVIS_WebServer")

# The only /api/ routes reachable without a session: the auth flow itself.
PUBLIC_API_GETS = frozenset({"/api/auth/me", "/api/auth/verify"})

# The console, classic terminal and positions pages were merged into the
# dashboard as tabs; old bookmarks land on the matching tab.
LEGACY_PAGE_REDIRECTS = {
    "/console": "/#trading", "/console.html": "/#trading",
    "/classic": "/#controls", "/classic.html": "/#controls",
    "/positions": "/#positions", "/positions.html": "/#positions",
    # The old stocks / India / F&O pages were replaced by the SPA's live markets sections.
    **dict.fromkeys(("/stocks", "/stocks.html", "/screener"), "/#markets/us"),
    **dict.fromkeys(("/india", "/india.html", "/india/stocks", "/nse", "/bse"), "/#markets/india"),
    **dict.fromkeys(("/options", "/options.html", "/india/options", "/india-options", "/fno"), "/#markets/fno"),
}
PUBLIC_API_POSTS = frozenset({"/api/auth/login", "/api/auth/logout", "/api/auth/verify", "/api/auth/register"})


CHART_TFS = ("M1", "M5", "M15", "H1", "H4", "D1")


def _broker_frame(df: Any) -> bool:
    """Only frames the broker actually returned may leave the process; the feed's internal
    fallback frames (labelled, used by the engine only to refuse) never reach an API client."""
    return df is not None and not getattr(df, "empty", True) and df.attrs.get("data_source") == "LIVE_MT5"


def _bars_unavailable(df: Any) -> Dict[str, Any]:
    src = (getattr(df, "attrs", None) or {}).get("data_source") or "none"
    return {"source": "mt5", "kind": "unavailable", "as_of": None,
            "note": f"broker returned no bars for this symbol/timeframe (feed state: {str(src).lower()}); nothing is substituted"}


def _last_alert_id(last_event_id: str, market_alerts: Any) -> int:
    """Resume after the alert a reconnecting client last saw; a fresh client starts from now."""
    if last_event_id.startswith("alert-") and last_event_id[6:].isdigit():
        return int(last_event_id[6:])
    recent = market_alerts.recent_since(0)
    return recent[-1]["id"] if recent else 0


def _status_class(status_code: int) -> str:
    """`2xx` / `4xx` / `5xx`. A status code is not a usable metric label: one
    per code would be unbounded and unreadable, and the interesting question is
    almost always "did this fail, and was it our fault"."""
    try:
        return f"{int(status_code) // 100}xx"
    except (TypeError, ValueError):
        return "unk"


def _bound_route() -> str:
    """The route bound by `do_GET`/`do_POST`, or `unbound` off the web path."""
    from jarvis.observability.context import ROUTE, bound

    return str(bound().get(ROUTE) or "unbound")


def _strategy_routes():
    """The strategy modules' live routes for the Auto-tune card; [] if their state is unreadable."""
    try:
        from jarvis.forward_tests.modes import live_routes
        return live_routes()
    except Exception as exc:  # noqa: BLE001 - the symbols page must still load
        logger.warning("strategy routes unavailable: %s", exc)
        return []


class JarvisRequestHandler(BaseHTTPRequestHandler):
    timeout = 30  # socket timeout: a client that stalls mid-request no longer holds a handler thread forever
    state_manager: StateManager = GLOBAL_STATE
    # P5: `auto_init=False`. This line runs at IMPORT time, and an eager
    # `mt5.initialize()` here blocks in a native call holding the GIL when no
    # terminal is running — so `import jarvis.api.server` never returns and even
    # `pytest --collect-only` hangs forever. Connection now happens on first use
    # via `MT5Client._reconnect_if_needed()`.
    mt5_client: MT5Client = MT5Client(mode="live", auto_init=False)
    data_feed: DataFeedEngine = DataFeedEngine(mt5_client=mt5_client)
    # The copilot answers questions about working orders, which only the broker
    # knows, so it is handed the same client rather than opening its own.
    copilot: JarvisCopilot = JarvisCopilot(GLOBAL_STATE, mt5_client=mt5_client)
    # The live orchestrator, attached by whichever entry point owns it.
    #
    # This was the root of a real bug: the handler only ever received the broker
    # client, so the trade-style selector updated a global that the running
    # orchestrator never read — it silently changed nothing. ``None`` is a valid
    # state (API-only mode) and every consumer checks for it.
    orchestrator: Optional[Any] = None
    _bg_thread_started: bool = False
    _bg_lock = threading.Lock()
    _bg_stop = threading.Event()   # lets an embedding process (and tests) stop the syncer
    # Bounded. The key is `f"{sym}_{tf}"` and `sym` is read straight off the
    # query string, so the old plain dict grew one entry per distinct symbol a
    # caller asked for and never removed one. 256 entries covers every
    # symbol/timeframe pair the UI can render at once, many times over.
    _CANDLES_CACHE: ClassVar[BoundedTTLCache] = BoundedTTLCache(
        max_entries=256, ttl_sec=1.0, name="server.candles"
    )
    _CACHE_LOCK = threading.Lock()
    
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    root_dir = os.path.dirname(base_dir)

    @classmethod
    def configure_broker(cls, mt5_client: MT5Client):
        """Use the application's single broker client for API and orchestration work."""
        cls.mt5_client = mt5_client
        cls.data_feed = DataFeedEngine(mt5_client=mt5_client)

    @classmethod
    def configure_orchestrator(cls, orchestrator: Any):
        """Attach the running orchestrator so the API can drive the real engine.

        Propagates to the intelligence router as well, because auto-selection
        must call the same ``scan_all_modes`` the live loop uses — otherwise the
        preview would describe a different engine than the one trading.
        """
        cls.orchestrator = orchestrator
        try:
            from jarvis.api.intelligence_api import INTELLIGENCE
            INTELLIGENCE.configure_orchestrator(orchestrator)
        except Exception as exc:
            logger.warning(f"Could not attach orchestrator to the intelligence API: {exc}")

    @classmethod
    def get_orchestrator(cls) -> Optional[Any]:
        """Return the attached orchestrator or lazily initialize a shared fallback
        instance so the web server's AI selection engine, risk engine, and circuit
        breaker are NEVER unattached, regardless of entry point or port.
        """
        if cls.orchestrator is not None:
            return cls.orchestrator
        with cls._bg_lock:
            if cls.orchestrator is not None:
                return cls.orchestrator
            try:
                from jarvis.application.orchestrator import JarvisOrchestrator
                # Determine execution mode from MT5 client's actual mode
                # (live, demo, paper) rather than just connected/disconnected
                mt5_mode = getattr(cls.mt5_client, "mode", "paper")
                if mt5_mode in ("live", "demo", "paper"):
                    mode = mt5_mode
                else:
                    mode = "paper"
                logger.info("Initializing lazy fallback JarvisOrchestrator for web terminal (mode=%s)...", mode)
                orch = JarvisOrchestrator(mode=mode)
                cls.configure_orchestrator(orch)
                return cls.orchestrator
            except Exception as exc:
                logger.warning(f"Could not initialize lazy orchestrator: {exc}")
                return None

    def _extract_token(self) -> str:
        auth_header = self.headers.get("Authorization", "")
        cookie_header = self.headers.get("Cookie", "")
        token = ""

        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
        elif "jarvis_auth_token=" in cookie_header:
            try:
                for c in cookie_header.split(";"):
                    c = c.strip()
                    if c.startswith("jarvis_auth_token="):
                        token = c.split("=", 1)[1].strip()
                        break
            except Exception:
                pass

        return token

    @staticmethod
    def _allowed_cors_origin(request_origin: str = "") -> str:
        configured = os.environ.get("JARVIS_CORS_ORIGIN", SETTINGS.server.cors_origin).strip()
        return configured if configured and request_origin == configured else ""

    def _session_cookie(self, token: str, max_age: int) -> str:
        attrs = [f"jarvis_auth_token={token}", "Path=/", f"Max-Age={max_age}", "HttpOnly", "SameSite=Strict"]
        # The tunnel terminates HTTPS and forwards plain HTTP: honour its proto header.
        hdrs = getattr(self, "headers", None) or {}
        via_https = (hdrs.get("X-Forwarded-Proto", "")).lower() == "https" or bool(hdrs.get("CF-Ray"))
        if via_https or os.environ.get("JARVIS_COOKIE_SECURE", "").lower() in {"1", "true", "yes"}:
            attrs.append("Secure")
        return "; ".join(attrs)

    def _effective_client_ip(self) -> Tuple[str, bool]:
        """Return (client_ip, is_forwarded) so tunneled requests never inherit loopback rate-limit relaxations."""
        raw_ip = str(self.client_address[0]) if hasattr(self, "client_address") and self.client_address else ""
        hdrs = getattr(self, "headers", None) or {}
        has_proxy_hdr = any(hdrs.get(h) for h in (
            "X-Forwarded-For", "X-Forwarded-Host", "CF-Connecting-IP", "CF-Ray", "X-Real-IP", "Forwarded"
        ))
        if raw_ip in ("127.0.0.1", "::1", "localhost") and has_proxy_hdr:
            cf_ip = (hdrs.get("CF-Connecting-IP") or "").strip()
            # Rightmost entry: the one our tunnel appended. The leftmost is whatever the caller sent,
            # so keying the lockout on it would let an attacker rotate it per attempt.
            xff = (hdrs.get("X-Forwarded-For") or "").split(",")[-1].strip()
            x_real = (hdrs.get("X-Real-IP") or "").strip()
            return (cf_ip or xff or x_real or "tunneled"), True
        return raw_ip, has_proxy_hdr

    @staticmethod
    def _parse_int(val: Any, default: Optional[int] = None, *, min_val: Optional[int] = None, max_val: Optional[int] = None, label: str = "value") -> int:
        if val is None or (isinstance(val, str) and not val.strip()):
            if default is not None:
                return default
            raise ValueError(f"Invalid {label}")
        try:
            if isinstance(val, bool):
                raise ValueError(f"Invalid {label}")
            parsed = int(val)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid {label}") from exc
        if min_val is not None:
            parsed = max(min_val, parsed)
        if max_val is not None:
            parsed = min(max_val, parsed)
        return parsed

    @staticmethod
    def _parse_float(val: Any, default: Optional[float] = None, *, label: str = "value") -> float:
        if val is None or (isinstance(val, str) and not val.strip()):
            if default is not None:
                return default
            raise ValueError(f"Invalid {label}")
        try:
            if isinstance(val, bool):
                raise ValueError(f"Invalid {label}")
            parsed = float(val)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid {label}") from exc
        if not math.isfinite(parsed):
            raise ValueError(f"Invalid {label}")
        return parsed

    def address_string(self):
        """Avoid blocking reverse DNS lookup on each request."""
        if hasattr(self, "client_address") and self.client_address:
            return str(self.client_address[0])
        return "127.0.0.1"

    def _is_local_request(self) -> bool:
        """Check if request originates locally on the host machine without reverse proxying, and block cross-site CSRF."""
        client_ip = self.client_address[0] if hasattr(self, "client_address") and self.client_address else ""
        if client_ip in ("127.0.0.1", "::1", "localhost"):
            hdrs = getattr(self, "headers", None) or {}
            forwarded = any(hdrs.get(h) for h in (
                "X-Forwarded-For", "X-Forwarded-Host", "CF-Connecting-IP", "CF-Ray", "X-Real-IP", "Forwarded"
            ))
            if not forwarded:
                raw_host = hdrs.get("Host", "")
                parsed_host = urlparse(f"//{raw_host}")
                host = parsed_host.hostname or ""
                if host in ("127.0.0.1", "localhost", "::1"):
                    # Cross-site CSRF check
                    sec_fetch = hdrs.get("Sec-Fetch-Site", "")
                    sec_mode = hdrs.get("Sec-Fetch-Mode", "")
                    if sec_fetch in ("cross-site",) and sec_mode not in ("navigate", "nested-navigate", ""):
                        return False
                    origin = hdrs.get("Origin", "")
                    if origin:
                        parsed_origin = urlparse(origin)
                        if parsed_origin.hostname not in ("127.0.0.1", "localhost", "::1"):
                            return False
                        if parsed_host.port and parsed_origin.port != parsed_host.port:
                            return False
                    return True
        return False

    def _get_auth_user(self) -> Optional[Dict[str, Any]]:
        token = self._extract_token()
        if token:
            user = RemoteAuthEngine.validate_token(token)
            if user:
                return user
        if self._is_local_request():
            return {"username": "admin", "role": "ADMIN", "full_name": "Local Administrator"}
        return None

    def _copilot_session_id(self) -> Optional[str]:
        """A stable key for this caller's conversation thread.

        The token when there is one, so two browsers signed into the same
        account keep separate threads; otherwise the client address for a local
        request. Returns ``None`` when neither exists, which leaves the call
        stateless — exactly the behaviour before memory existed.

        The token is hashed rather than used directly. The store is in memory
        and never logs its keys, but a session id is the kind of string that
        ends up in a debug print, and a credential must not be.
        """
        token = self._extract_token()
        if token:
            return "tok:" + hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
        if self._is_local_request():
            addr = getattr(self, "client_address", None)
            ip = addr[0] if addr else "local"
            return f"local:{ip}"
        return None

    def _check_auth(self) -> bool:
        return self._get_auth_user() is not None

    def _require_role(self, *allowed_roles: str):
        user = self._get_auth_user()
        if not user:
            self._send_json({"status": "UNAUTHORIZED", "error": "Authentication required"}, status_code=401)
            return False, None
        if user.get("role") not in allowed_roles:
            self._send_json({"status": "FORBIDDEN", "error": f"Role '{user.get('role')}' is not permitted to perform this action"}, status_code=403)
            return False, None
        return True, user

    def _validate_trade_risk(
        self,
        lots: float,
        symbol: Optional[str] = None,
        price: Optional[float] = None,
        sl: Optional[float] = None,
        equity: Optional[float] = None,
    ) -> Optional[str]:
        """Pre-trade gate for manual/pending orders.

        Manual desk orders used to be checked only for breaker state, drawdown and
        a lot cap: no stop-distance monetary ceiling, no open-position cap. That
        let a 0.01 lot on gold with a 300-point stop risk several percent of a
        micro account while the bot's own orders were capped at 0.5%. The same
        ceiling now applies to every route.
        """
        has_inst_orch = "orchestrator" in getattr(self, "__dict__", {})
        orch = self.__dict__["orchestrator"] if has_inst_orch else getattr(self, "orchestrator", None)
        if orch is None and isinstance(self, JarvisRequestHandler) and not has_inst_orch:
            orch = JarvisRequestHandler.orchestrator
        cb = getattr(orch, "circuit_breaker", None) if orch is not None else None
        if cb and getattr(cb, "is_tripped", False):
            return f"Circuit breaker tripped: {getattr(cb, 'trip_reason', 'Active circuit breaker halt')}"
        
        acc = self.mt5_client.get_account_snapshot() if hasattr(self, "mt5_client") and self.mt5_client else None
        if equity is None:
            if acc is None:
                equity = 0.0
            elif isinstance(acc, dict):
                equity = float(acc.get("equity", 0.0) or 0.0)
            else:
                equity = float(getattr(acc, "equity", 0.0) or 0.0)
        else:
            equity = float(equity)

        if equity <= 0:
            return "Cannot verify account equity; order blocked until broker equity is readable."

        dg = getattr(orch, "drawdown_guard", None) if orch is not None else None
        if dg and equity > 0:
            if isinstance(acc, dict):
                balance = float(acc.get("balance", equity) or equity)
            elif acc is not None:
                balance = float(getattr(acc, "balance", equity) or equity)
            else:
                balance = equity
            dd = dg.check_limits(equity, balance)
            if not dd.get("passed", False):
                breaches = dd.get("breaches") or ["drawdown limit reached"]
                return f"Drawdown limit reached: {'; '.join(str(b) for b in breaches)}"

        from jarvis.risk.position_sizing import PositionSizer
        max_lot = PositionSizer.get_max_lot_cap(equity)
        if lots > max_lot:
            return f"Volume {lots} exceeds safety cap of {max_lot} lots for equity ${equity:.2f}"

        # Open-position cap, measured from the broker rather than assumed.
        try:
            from jarvis.config.settings import SETTINGS
            from jarvis.risk.account_tier import is_nano_account
            configured_max = int(getattr(SETTINGS.risk, "max_open_positions", 3) or 3)
            max_positions = 2 if is_nano_account(equity) else configured_max
            if hasattr(self, "mt5_client") and self.mt5_client:
                live_positions = self.mt5_client.get_open_positions() or []
                if len(live_positions) >= max_positions:
                    return (
                        f"Max open positions reached ({len(live_positions)}/{max_positions}); "
                        "close a position before opening another."
                    )
        except Exception as exc:
            # Unknown position count must not authorise an unbounded add.
            logger.warning("Manual-order position-count check unavailable: %s", exc)
            return "Cannot verify open-position count; manual order blocked until the broker state is readable."

        # Stop-distance monetary ceiling, identical to the dispatch ceiling.
        if symbol and sl and equity > 0:
            if not price or float(price) <= 0:
                return f"Cannot verify stop distance without a valid price for {symbol}; order blocked."
            try:
                from jarvis.config.settings import SETTINGS
                from jarvis.data.symbol_registry import get_dollar_risk_per_price_unit
                pct = float(getattr(SETTINGS.risk, "max_risk_per_trade_pct", 0.5) or 0.5)
                mpu = float(get_dollar_risk_per_price_unit(symbol) or 0.0)
                risk_usd = abs(float(price) - float(sl)) * mpu * float(lots)
                from jarvis.risk.account_tier import get_nano_risk_cap
                max_allowed_usd, max_allowed_pct = get_nano_risk_cap(equity, str(symbol))
                if equity < 250.0:
                    pct_ceiling = equity * (max_allowed_pct / 100.0)
                    ceiling = max(min(pct_ceiling, max_allowed_usd), min(3.50, max_allowed_usd))
                    cap_pct = (ceiling / equity) * 100.0
                elif equity < 2500.0:
                    ceiling = min(equity * (max_allowed_pct / 100.0), max_allowed_usd)
                    cap_pct = (ceiling / equity) * 100.0
                else:
                    ceiling = equity * pct / 100.0
                    cap_pct = pct

                if mpu <= 0 or risk_usd > ceiling + 1e-9:
                    return (
                        f"Trade risk ${risk_usd:.2f} ({cap_pct:.2f}% ceiling is ${ceiling:.2f}) "
                        f"for {lots} lots on {symbol}; tighten the stop or reduce size."
                    )
            except Exception as exc:
                logger.warning("Manual-order risk-ceiling check unavailable: %s", exc)
                return "Cannot verify trade risk; manual order blocked until pricing is readable."
        return None


    @classmethod
    def stop_background_syncer(cls) -> None:
        """Stop the telemetry syncer. It had no stop: once started (e.g. by a test server) it kept
        sweeping every 3s for the life of the process."""
        with cls._bg_lock:
            cls._bg_stop.set()
            cls._bg_thread_started = False

    @classmethod
    def start_background_syncer(cls):
        with cls._bg_lock:
            if cls._bg_thread_started:
                return
            cls._bg_thread_started = True
            cls._bg_stop = threading.Event()   # a fresh event per thread, so a stopped one stays stopped
            stop = cls._bg_stop

        def _bg_loop():
            from jarvis.market.market_context import MarketContextEngine
            from jarvis.intelligence.regime_engine import MarketRegimeClassifier
            from jarvis.analysts.parallel_runner import ParallelAnalystCluster
            from jarvis.intelligence.decision_engine import DecisionEngine

            # Third hardcoded universe. `trading.allowed_symbols` is the single
            # source of truth; this fallback matches it so the telemetry sweep
            # and the trading engine cannot disagree about what we cover.
            try:
                symbols = [str(s).strip().upper()
                           for s in (SETTINGS.trading.symbols or []) if str(s).strip()]
            except Exception:
                symbols = []
            if not symbols:
                symbols = ["XAUUSD", "EURUSD", "GBPUSD", "BTCUSD", "USDJPY"]
            ce = rc = ac = de = None  # built on the first standalone pass; unused while the orchestrator runs

            while not stop.is_set():
                try:
                    # If the main Orchestrator is actively running, let it drive state synchronization and radar
                    if cls.state_manager.is_orchestrator_active():
                        stop.wait(2.0)
                        continue
                    if ce is None:
                        ce, rc, ac, de = (MarketContextEngine(), MarketRegimeClassifier(),
                                          ParallelAnalystCluster(parallel=False), DecisionEngine())

                    # 1. Standalone Sync Account & Positions when Orchestrator is not running
                    acc = cls.mt5_client.get_account_snapshot()
                    pos = cls.mt5_client.get_open_positions()
                    cls.state_manager.sync_broker_state(acc, pos)

                    # 2. Standalone Fallback: Sweep Multi-Asset Radar across all active styles
                    radar_results = []
                    account = cls.state_manager.account or acc
                    active_styles = ["SWING", "H4_SWING", "D1_SWING", "DAY_TRADING", "SCALP"]

                    for t_style in active_styles:
                        for sym in symbols:
                            try:
                                mtf = cls.data_feed.fetch_multi_timeframe(sym, trade_style=t_style)

                                # A frame that claims to be live but cannot be
                                # shown to be current must not become a signal.
                                # This path builds its decision directly rather
                                # than going through the orchestrator's cycle,
                                # so the guard has to be applied here too -
                                # enforcing it in one entry point and not the
                                # other is how the same defect comes back. Both
                                # STALE and unverifiable-age-on-a-live-frame
                                # block; see first_untrusted_frame.
                                _untrusted_role, _untrusted_reason, _untrusted_age = \
                                    first_untrusted_frame(mtf)
                                if _untrusted_role:
                                    if _untrusted_reason == "stale":
                                        logger.warning(
                                            "Skipping %s (%s) in auto-selection: %s frame is "
                                            "STALE (%.0fs old).",
                                            sym, t_style, _untrusted_role, _untrusted_age,
                                        )
                                    else:
                                        logger.warning(
                                            "Skipping %s (%s) in auto-selection: %s frame is "
                                            "LIVE_MT5 but its age cannot be verified.",
                                            sym, t_style, _untrusted_role,
                                        )
                                    continue

                                # Fabricated bars must not be selected on, for the
                                # same reason and with the same
                                # only-when-the-broker-is-reachable scope as the
                                # orchestrator's gate.
                                if terminal_live():
                                    _bad_role, _bad_source = first_unusable_frame(mtf)
                                    if _bad_role:
                                        logger.warning(
                                            "Skipping %s (%s) in auto-selection: %s frame "
                                            "is %s, not real market data.",
                                            sym, t_style, _bad_role, _bad_source,
                                        )
                                        continue

                                spec = resolve_symbol(sym)
                                ctx = ce.build_context(sym, mtf, current_spread_pips=spec.typical_spread_pips, max_allowed_spread_pips=spec.max_spread_pips, trade_style=t_style)
                                cls.state_manager.update_market_context(sym, ctx)
                                regime = rc.classify_regime(ctx)
                                tentative_bias = "BUY" if ctx.structure.bias == "BULLISH" else ("SELL" if ctx.structure.bias == "BEARISH" else ("SELL" if getattr(ctx.momentum, "trend_score", 0.0) < 0 else "BUY"))
                                reports, devil = ac.run_all_parallel(ctx, regime, tentative_bias)
                                d = de.evaluate(ctx, regime, reports, devil, account_balance=account.equity if account else 10000.0, mtf_data=mtf, trade_style=t_style)
                                
                                active_state_style = getattr(cls.state_manager, "trade_style", "SWING")
                                if t_style.upper() == active_state_style.upper() or (t_style == "DAY_TRADING" and active_state_style in ("DAY", "INTRADAY")):
                                    cls.state_manager.record_decision(sym, d)

                                mkt_status = SessionEngine.get_market_trading_status(sym)
                                is_mkt_open = mkt_status.get("is_open", True)

                                win_p = d.probabilities.get(d.bias.lower(), d.model_confidence) if (d.probabilities and d.bias in ["BUY", "SELL"]) else d.model_confidence
                                if not is_mkt_open:
                                    status_label = "MARKET CLOSED"
                                elif d.decision == "EXECUTE":
                                    status_label = f"{d.bias} READY"
                                elif d.decision == "WAIT" and d.bias in ["BUY", "SELL"]:
                                    status_label = f"WAIT: {d.bias}"
                                elif d.decision == "NO_TRADE":
                                    if d.quality_gate and not d.quality_gate.passed and any("Invalid" in r or "Devil" in r or "Adversarial" in r for r in d.quality_gate.failing_reasons):
                                        status_label = f"INVALID: {d.bias}" if d.bias in ["BUY", "SELL"] else "TRADE INVALIDATED"
                                    elif d.bias in ["BUY", "SELL"]:
                                        status_label = f"NO TRADE: {d.bias}"
                                    else:
                                        status_label = "NO SETUP"
                                elif d.bias in ["BUY", "SELL"]:
                                    status_label = f"WAIT: {d.bias}"
                                else:
                                    status_label = "NO SETUP"

                                tf_str = (
                                    "W1/D1/H4" if t_style in ("D1_SWING", "D1", "DAILY") else (
                                        "D1/H4/H1" if t_style in ("H4_SWING", "H4", "SWING") else (
                                            "H1/M15/M5" if t_style in ("DAY_TRADING", "INTRADAY", "DAY") else "M15/M5/M1"
                                        )
                                    )
                                )

                                curr_price = d.entry_price
                                if ctx and hasattr(ctx, "current_price") and ctx.current_price is not None:
                                    try:
                                        curr_price = round(float(ctx.current_price), getattr(spec, "digits", 2 if "XAU" in sym or "BTC" in sym else 5))
                                    except Exception:
                                        curr_price = d.entry_price

                                radar_results.append({
                                    "symbol": sym,
                                    "trade_style": t_style,
                                    "timeframe": tf_str,
                                    "current_price": curr_price,
                                    "entry_price": d.entry_price,
                                    "stop_loss": d.stop_loss,
                                    "take_profit": d.take_profit,
                                    "tp1_price": getattr(d, "tp1_price", d.first_target_price),
                                    "tp2_price": getattr(d, "tp2_price", d.take_profit),
                                    "tp3_price": getattr(d, "tp3_price", None),
                                    "risk_reward_ratio": round(d.risk_reward_ratio, 2) if d.risk_reward_ratio else 2.50,
                                    "ev": round(d.expected_value, 2) if d.expected_value else 0.0,
                                    "bias": d.bias,
                                    "action": status_label,
                                    "status_label": status_label,
                                    "decision": d.decision,
                                    "score": round(win_p * 100.0, 0),
                                    "win_prob": round(win_p * 100.0, 0),
                                    "confluence_score": getattr(d, "master_confluence_score", 0.0),
                                    "confluence_tier": getattr(d, "master_confluence_tier", "MODERATE"),
                                    "regime": d.regime.primary_regime.value if (d.regime and hasattr(d.regime, "primary_regime")) else "UNKNOWN",
                                    "strategy": d.strategy or "STRUCTURE",
                                    "gate_passed": d.quality_gate.passed if d.quality_gate else False,
                                    "failing_reasons": d.quality_gate.failing_reasons if d.quality_gate else [],
                                    "checks": d.quality_gate.checks if d.quality_gate else {},
                                    "not_evaluated": list(d.quality_gate.not_evaluated) if d.quality_gate else [],
                                    "waiting_reasons": getattr(d, "waiting_reasons", []),
                                    "rejection_reasons": getattr(d, "rejection_reasons", []),
                                    "risk_factors": d.risk_factors or [],
                                    "adversarial_penalty": round(d.adversarial_penalty, 1) if d.adversarial_penalty else 0.0,
                                    "invalidation_levels": d.invalidation_levels or [],
                                    "mtf_alignment": getattr(ctx, "mtf_alignment", {}),
                                    "mtf_confluence": getattr(ctx, "mtf_confluence_score", 0.0),
                                })
                            except Exception as e_sym:
                                logger.error(f"Radar sweep error for {sym} ({t_style}): {e_sym}", exc_info=True)

                    if radar_results:
                        # A1: one canonical radar sort key, shared with
                        # orchestrator.py — see jarvis/application/radar_sort.py.
                        radar_results.sort(key=radar_sort_key, reverse=True)
                        cls.state_manager.update_radar(radar_results)

                except Exception as e:
                    logger.error(f"Background telemetry sync error: {e}", exc_info=True)

                stop.wait(3.0)

        t = threading.Thread(target=_bg_loop, daemon=True, name="web_bg_telemetry_syncer")
        t.start()

    def log_message(self, format, *args):
        logger.debug(f"{self.address_string()} - {format % args}")

    @staticmethod
    def _normalize_route(path: str) -> str:
        """Collapse a request path into a bounded set of metric label values.

        The path arrives from the client and is therefore unvalidated input.
        Using it directly as a metric label lets any caller mint a new time
        series per request, which is a memory leak with a metrics-shaped hat.
        Non-API paths collapse to a coarse bucket; an over-long or non-ASCII
        path collapses to `other`.
        """
        if not isinstance(path, str) or not path:
            return "empty"
        if not path.startswith("/api/") or len(path) > 64:
            return "page" if path in ("/", "/index.html") else "other"
        try:
            path.encode("ascii")
        except UnicodeEncodeError:
            return "other"
        # One dynamic id in the middle of a path is still unbounded, so keep the
        # prefix (the route) and drop the tail (the parameter).
        head = path.split("?")[0]
        return head if head.count("/") <= 4 else "/".join(head.split("/")[:5]) + "/*"

    def do_GET(self):
        JarvisRequestHandler.start_background_syncer()
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        # One correlation id per request. Bound here rather than in a wrapper so
        # every log line this request causes — including ones emitted deep in the
        # market or execution layer — carries the same id and can be recovered
        # with a single grep.
        _route = self._normalize_route(path)
        _request_timer = HTTP_LATENCY.time(route=_route)
        _bind_token = bind(request_id=new_request_id(), route=_route)

        try:
            # Public unauthenticated GET endpoints for remote visitors.
            # Page shells, static assets, health probes, and auth verification endpoints are public.
            # When accessed remotely, all telemetry and data APIs (/api/telemetry_state, /api/radar, etc.)
            # require an authenticated session (401 if unauthenticated).
            # On localhost (127.0.0.1 / localhost), self._check_auth() automatically passes as ADMIN.
            # Public read-only GET endpoints (page shells, static assets, telemetry, market data, and intelligence feeds)
            # are freely readable without login barriers on all devices (mobile, tablet, Wi-Fi, tunnels).
            # Only admin management routes (/api/admin/*) require an authenticated ADMIN session on GET.
            # Every data API needs a session: account, positions, history and radar
            # were readable by anyone holding the public tunnel URL. Page shells,
            # static assets, health probes and the auth checks stay public so the
            # login screen can load; localhost is still auto-admin.
            if path.startswith("/api/") and path not in PUBLIC_API_GETS and not self._check_auth():
                self._send_json({"status": "UNAUTHORIZED", "error": "Authentication required"}, status_code=401)
                return

            if path in ("/health", "/ready"):
                self._get_health()
            elif path in ("/", "/index.html", "/dashboard", "/dashboard.html"):
                self._get_root()
            elif path in LEGACY_PAGE_REDIRECTS:
                self._get_path_in_legacy_page_redirects(path)
            elif path.startswith("/static/"):
                self._get_static_prefix(path)
            elif path.startswith("/api/markets/"):
                self._get_markets_prefix(path, query)
            elif path == "/api/admin/users":
                self._get_admin_users()
            elif path.startswith("/api/intelligence/") or path.startswith("/api/backtest/"):
                self._get_intelligence_prefix(path, query)
            elif path in ("/api/telemetry_state", "/api/telemetry"):
                self._get_telemetry_state(query)
            elif path in ("/api/monitor", "/api/gates/stats", "/api/decisions", "/api/verifier/recent", "/api/strategies", "/api/features"):
                self._get_monitor(path, query)
            elif path == "/api/alerts":
                self._get_alerts(query)
            elif path == "/api/alerts/fired":
                self._get_alerts_fired(query)
            elif path.startswith("/api/ai/"):
                self._get_ai_prefix(path, query)
            elif path == "/api/market-status":
                self._get_market_status(query)
            elif path == "/api/historical/manifest":
                self._get_historical_manifest()
            elif path == "/api/historical/status":
                self._get_historical_status()
            elif path == "/api/historical/data":
                self._get_historical_data(query)
            elif path == "/api/tunnel_info":
                self._get_tunnel_info()
            elif path == "/api/candles":
                self._get_candles(query)
            elif path == "/api/quote":
                self._get_quote(query)
            elif path == "/api/rates":
                self._get_rates(query)
            elif path == "/api/radar":
                self._get_radar(query)
            elif path == "/api/analytics/performance":
                self._get_analytics_performance(query)
            elif path == "/api/calibration/deployment":
                self._get_calibration_deployment()
            elif path == "/api/history":
                self._get_history(query)
            elif path == "/api/news":
                self._get_news()
            elif path == "/api/news/headlines":
                self._get_news_headlines(query)
            elif path == "/api/pending_orders":
                self._get_pending_orders()
            elif path in ["/api/auth/me", "/api/auth/verify"]:
                self._get_auth_me()
            elif path == "/api/stream/telemetry":
                self._get_stream_telemetry()
            elif path == "/api/diagnostics":
                self._get_diagnostics()
            elif path in ("/api/risk_status", "/api/risk/portfolio-heat"):
                self._get_risk_status()
            elif path == "/api/engine_keepalive":
                self._send_json({"enabled": not os.path.exists(ENGINE_KEEPALIVE_OFF)})
            elif path == "/api/metrics":
                self._get_metrics(query)
            elif path == "/api/symbols/intelligence":
                self._get_symbols_intelligence()
            else:
                self._get_not_found()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass
        except ValueError as e:
            self._send_json({"status": "FAILED", "error": str(e)}, status_code=400)
        except Exception as e:
            logger.error(f"Error handling GET {path}: {e}", exc_info=True)
            try:
                self._send_json({"error": "Internal server error"}, status_code=500)
            except Exception:
                pass
        finally:
            # Unbind even on the SSE path, which holds this thread for ~60s and
            # would otherwise hand its request id to whatever runs next here.
            unbind(_bind_token)
            # The telemetry stream is held open ~60s by design; timing it as a request made the pooled
            # p95 read "> 30s" and raised a latency alert whenever a dashboard tab was open.
            if path != "/api/stream/telemetry":
                _request_timer.stop()

    def _get_health(self):
        """GET /health, /ready"""
        self._send_health()

    def _get_root(self):
        """GET /, /index.html, /dashboard, /dashboard.html"""
        self._serve_dashboard_ui()

    def _get_path_in_legacy_page_redirects(self, path):
        """GET path in LEGACY_PAGE_REDIRECTS"""
        self._redirect(LEGACY_PAGE_REDIRECTS[path])

    def _get_static_prefix(self, path):
        """GET /static/*"""
        self._serve_static_file(path)

    def _get_markets_prefix(self, path, query):
        """GET /api/markets/*"""
        from jarvis.markets.api import handle_request as markets_request
        if not markets_request(path, query, self):
            self.send_error(404, f"Markets API {path} not found")

    def _get_admin_users(self):
        """GET /api/admin/users"""
        ok, _ = self._require_role("ADMIN")
        if not ok:
            return
        users = RemoteAuthEngine.get_all_users()
        self._send_json({"status": "SUCCESS", "users": users})

    def _get_intelligence_prefix(self, path, query):
        """GET /api/intelligence/*, /api/backtest/*"""
        from jarvis.api.intelligence_api import INTELLIGENCE
        if not INTELLIGENCE.handle_get(path, query, self):
            self.send_error(404, f"Intelligence API {path} not found")

    def _get_telemetry_state(self, query):
        """GET /api/telemetry_state, /api/telemetry"""
        snap = self.state_manager.get_state_snapshot()
        acc_dict = snap.get("account")
        # Refresh from broker if: no account data, zero balance, OR MT5 is connected in live/demo mode
        # (so we get real account info instead of paper/synthetic data)
        mt5_connected = getattr(self.mt5_client, "is_connected", False)
        mt5_mode = getattr(self.mt5_client, "mode", "paper")
        should_refresh = (not acc_dict or acc_dict.get("balance", 0) == 0 or
                         (mt5_connected and mt5_mode in ("live", "demo")))
        if should_refresh and getattr(self.mt5_client, "is_connected", False):
            acc = self.mt5_client.get_account_snapshot()
            pos = self.mt5_client.get_open_positions()
            if acc and acc.login > 0:
                self.state_manager.sync_broker_state(acc, pos)
                snap = self.state_manager.get_state_snapshot()
        
        sym = query.get("symbol", ["XAUUSD"])[0]
        snap["active_market_status"] = SessionEngine.get_market_trading_status(sym)
        configured_syms = [str(s).strip() for s in (SETTINGS.trading.symbols or []) if str(s).strip()]
        if not configured_syms:
            configured_syms = ["XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "BTCUSD", "ETHUSD", "SOLUSD", "ETHBTC"]
        elif "ETHBTC" not in configured_syms:
            configured_syms.append("ETHBTC")
        snap["market_statuses"] = {
            s: SessionEngine.get_market_trading_status(s)
            for s in configured_syms
        }
        self._send_json(snap)

    def _get_monitor(self, path, query):
        """GET /api/monitor, /api/gates/stats, /api/decisions, /api/verifier/recent, /api/strategies"""
        self._send_monitoring(path, query)

    def _get_alerts(self, query):
        """GET /api/alerts"""
        # `alerts`/`count` are the system (observability) alerts as before; `rules` are user market alert rules.
        from jarvis.observability.alerting import ALERT_MANAGER
        from jarvis.markets import alerts as market_alerts
        limit = self._parse_int(query.get("limit", [50])[0], default=50, min_val=1, max_val=500, label="limit")
        alerts = ALERT_MANAGER.get_recent_alerts(limit=limit)
        self._send_json({"alerts": alerts, "count": len(alerts), "rules": market_alerts.list_rules(),
                         "rule_types": market_alerts.RULE_TYPES})

    def _get_alerts_fired(self, query):
        """GET /api/alerts/fired"""
        from jarvis.markets import alerts as market_alerts
        try:
            since = float(query.get("since", ["0"])[0] or 0)
        except ValueError:
            since = 0.0
        rows = market_alerts.fired(since=since)
        self._send_json({"fired": rows, "count": len(rows)})

    def _get_ai_prefix(self, path, query):
        """GET /api/ai/*"""
        self._ai_get(path, query)

    def _get_market_status(self, query):
        """GET /api/market-status"""
        sym = query.get("symbol", ["XAUUSD"])[0]
        status = SessionEngine.get_market_trading_status(sym)
        self._send_json(status)

    def _get_historical_manifest(self):
        """GET /api/historical/manifest"""
        from jarvis.historical.historical_engine import HISTORICAL_DATA_ENGINE
        datasets = HISTORICAL_DATA_ENGINE.list_datasets()
        stats = HISTORICAL_DATA_ENGINE.get_engine_stats()
        self._send_json({"datasets": datasets, "stats": stats})

    def _get_historical_status(self):
        """GET /api/historical/status"""
        from jarvis.historical.historical_engine import HISTORICAL_DATA_ENGINE
        self._send_json(HISTORICAL_DATA_ENGINE.get_engine_stats())

    def _get_historical_data(self, query):
        """GET /api/historical/data"""
        from jarvis.historical.historical_engine import HISTORICAL_DATA_ENGINE
        sym = query.get("symbol", ["XAUUSD"])[0]
        tf = query.get("timeframe", query.get("tf", ["H1"]))[0]
        bars = self._parse_int(query.get("num_bars", query.get("bars", [200]))[0], default=200, min_val=1, max_val=5000, label="bars")
        with_reg = query.get("with_regimes", ["false"])[0].lower() in ("true", "1")
        df = HISTORICAL_DATA_ENGINE.get_market_data(sym, tf, num_bars=bars, with_regimes=with_reg)
        records = df.to_dict(orient="records") if not df.empty else []
        for r in records:
            if "time" in r:
                r["time"] = str(r["time"])
        self._send_json({"symbol": sym, "timeframe": tf, "count": len(records), "data": records})

    def _get_tunnel_info(self):
        """GET /api/tunnel_info"""
        tunnel_url = ""
        provider = "None"
        status = "DISCONNECTED"
        tunnel_file = os.path.join(self.root_dir, "active_tunnel_url.txt")
        if os.path.exists(tunnel_file):
            try:
                with open(tunnel_file, "r", encoding="utf-8") as f:
                    tunnel_url = f.read().strip()
                if tunnel_url.startswith("http"):
                    status = "CONNECTED"
                    if "trycloudflare" in tunnel_url:
                        provider = "Cloudflare Tunnel"
                    elif "lhr.life" in tunnel_url:
                        provider = "localhost.run"
                    elif "pinggy" in tunnel_url:
                        provider = "pinggy.io"
                    elif "serveo" in tunnel_url:
                        provider = "serveo.net"
            except Exception as e:
                logger.warning(f"Could not read tunnel URL file {tunnel_file}: {e}")
        from HM_start import get_local_wifi_ip
        local_ip = get_local_wifi_ip()
        self._send_json({
            "url": tunnel_url,
            "status": status,
            "provider": provider,
            "local_ip": local_ip,
            "port": 8501
        })

    def _get_candles(self, query):
        """GET /api/candles"""
        sym = query.get("symbol", ["XAUUSD"])[0]
        # Accept `timeframe` as well as `tf`, matching /api/rates and
        # /api/historical/data below. A caller that sends the longer name
        # used to get a silent H1 fallback rather than an error.
        tf = str(query.get("tf", query.get("timeframe", ["H1"]))[0]).upper()
        if tf not in CHART_TFS:  # the feed turns an unknown timeframe into H1 bars; refuse it here
            self._send_json({"error": f"tf must be one of {', '.join(CHART_TFS)}"}, 400)
            return
        try:
            bars = max(50, min(1500, int(query.get("bars", [500])[0])))
        except (TypeError, ValueError):
            bars = 500
        cache_key = f"{sym}_{tf}_{bars}"
        now = time.time()
        with self._CACHE_LOCK:
            cached = self._CANDLES_CACHE.get(cache_key)
        if cached and (now - cached[1] < 1.0):
            self._send_json(cached[0])
            return

        # max_age_sec: the forming bar on a live chart must not sit in the feed's 8 s cache
        df = self.data_feed.fetch_rates(sym, timeframe=tf, num_bars=bars, include_current_bar=True, max_age_sec=2.0)
        spec = resolve_symbol(sym)
        digits = getattr(spec, "digits", 2 if "XAU" in sym or "BTC" in sym else 5)
        candles = []
        if not _broker_frame(df):
            # Never serve generated bars: the chart shows its empty/error state instead.
            payload = {"symbol": sym, "timeframe": tf, "candles": [], "prov": _bars_unavailable(df)}
            with self._CACHE_LOCK:
                self._CANDLES_CACHE[cache_key] = (payload, now)
            self._send_json(payload)
            return
        if df is not None and not df.empty:
            records = df.to_dict(orient="records")
            for r in records:
                t_val = r["time"]
                if hasattr(t_val, "tzinfo") and t_val.tzinfo is None:
                    t_val = t_val.tz_localize("UTC")
                ts = int(t_val.timestamp()) if hasattr(t_val, "timestamp") else int(t_val)
                candles.append({
                    "time": ts,
                    "open": round(float(r["open"]), digits),
                    "high": round(float(r["high"]), digits),
                    "low": round(float(r["low"]), digits),
                    "close": round(float(r["close"]), digits),
                    "volume": float(r.get("volume", 0.0))
                })
        payload = {"symbol": sym, "timeframe": tf, "candles": candles,
                   "prov": {"source": "mt5:copy_rates_from_pos", "kind": "live", "as_of": candles[-1]["time"] if candles else None,
                            "freshness": str(df.attrs.get("freshness"))}}
        with self._CACHE_LOCK:
            self._CANDLES_CACHE[cache_key] = (payload, now)
        self._send_json(payload)

    def _get_quote(self, query):
        """GET /api/quote: the broker's last bid and ask for one symbol, or 'unavailable'. Never derived."""
        sym = query.get("symbol", ["XAUUSD"])[0]
        key, now = f"quote_{sym}", time.time()
        with self._CACHE_LOCK:
            cached = self._CANDLES_CACHE.get(key)
        if cached and (now - cached[1] < 0.5):
            self._send_json(cached[0])
            return
        tick = self.mt5_client.get_tick(sym) if hasattr(self.mt5_client, "get_tick") else None
        if tick:
            # The tick's own time in UTC. age_s is measured against the freshest EURUSD tick, so it reads
            # zero on a closed market; the stamp minus the broker's UTC offset does not.
            if tick.get("time"):
                from jarvis.data.broker_time import broker_utc_offset
                as_of = float(tick["time"]) - broker_utc_offset(symbols=[sym])
            else:
                as_of = now - float(tick.get("age_s") or 0.0)
            payload = {"symbol": sym, "bid": tick["bid"], "ask": tick["ask"], "time": as_of,
                       "prov": {"source": "mt5:symbol_info_tick", "kind": "live", "as_of": as_of}}
        else:
            payload = {"symbol": sym, "bid": None, "ask": None, "time": None,
                       "prov": {"source": "mt5", "kind": "unavailable", "as_of": None,
                                "note": "the broker returned no tick for this symbol; nothing is substituted"}}
        with self._CACHE_LOCK:
            self._CANDLES_CACHE[key] = (payload, now)
        self._send_json(payload)

    def _get_rates(self, query):
        """GET /api/rates"""
        sym = query.get("symbol", ["XAUUSD"])[0]
        tf = query.get("tf", query.get("timeframe", ["H1"]))[0]
        trade_style = query.get("trade_style", [None])[0]
        bars = self._parse_int(query.get("num_bars", query.get("bars", [150]))[0], default=150, min_val=1, max_val=5000, label="bars")
        if trade_style:
            mtf = self.data_feed.fetch_multi_timeframe(sym, trade_style=trade_style, num_bars=bars)
            res, prov = {}, {}
            for role, df in mtf.items():
                ok = _broker_frame(df)
                res[role] = df.tail(bars).to_dict(orient="records") if ok else []
                prov[role] = {"source": "mt5", "kind": "live", "as_of": None} if ok else _bars_unavailable(df)
            self._send_json({"symbol": sym, "trade_style": trade_style, "rates": res, "prov": prov})
        else:
            df = self.data_feed.fetch_rates(sym, timeframe=tf, num_bars=bars, include_current_bar=True)
            ok = _broker_frame(df)
            self._send_json({"symbol": sym, "timeframe": tf, "rates": df.to_dict(orient="records") if ok else [],
                             "prov": {"source": "mt5", "kind": "live", "as_of": None} if ok else _bars_unavailable(df)})

    def _get_radar(self, query):
        """GET /api/radar"""
        style_filter = query.get("trade_style", query.get("style", [None]))[0]
        opps = list(self.state_manager.radar_opportunities)

        # A1: one canonical radar sort key, shared with orchestrator.py —
        # see jarvis/application/radar_sort.py. (Used to be a drifted copy
        # here, the only one that also fell back to `status_label`.)
        if style_filter and style_filter.strip().upper() not in ("ALL", "", "NONE"):
            s_norm = style_filter.strip().upper()
            if s_norm in ("DAY", "DAY_TRADING", "INTRADAY"):
                target_styles = {"DAY_TRADING", "DAY", "INTRADAY"}
            elif s_norm in ("SCALP", "SCALPING"):
                target_styles = {"SCALP", "SCALPING"}
            elif s_norm in ("H4", "H4_SWING", "H4_TRADING"):
                target_styles = {"H4_SWING", "H4", "H4_TRADING"}
            elif s_norm in ("D1", "D1_SWING", "DAILY", "D1_TRADING"):
                target_styles = {"D1_SWING", "D1", "DAILY", "D1_TRADING"}
            elif s_norm == "SWING":
                target_styles = {"SWING"}
            else:
                target_styles = {s_norm}
            opps = [o for o in opps if str(o.get("trade_style", "")).upper() in target_styles]

        opps.sort(key=radar_sort_key, reverse=True)
        self._send_json({"opportunities": opps})

    def _get_analytics_performance(self, query):
        """GET /api/analytics/performance"""
        from jarvis.analytics.performance import performance_report, GROUPS
        from jarvis.data.database import TRADE_DB
        by = (query.get("by", ["symbol"])[0] or "symbol").strip()
        if by not in GROUPS:
            self._send_json({"status": "FAILED", "error": f"by must be one of {list(GROUPS)}"}, status_code=400)
        else:
            mode = (query.get("mode", [""])[0] or "").strip() or None
            acct_raw = (query.get("account", [""])[0] or "").strip()
            acct = int(acct_raw) if acct_raw.isdigit() else None
            self._send_json(performance_report(TRADE_DB, group_by=by, execution_mode=mode, account_login=acct))

    def _get_calibration_deployment(self):
        """GET /api/calibration/deployment"""
        # Read-only: each traded symbol's calibrated out-of-sample evidence and
        # whether the live deployment gate lets it trade.
        from jarvis.backtesting import exit_geometry as _eg
        from jarvis.config.settings import SETTINGS as _S
        rows = []
        for sym in list(getattr(_S.trading, "symbols", []) or []):
            prof = _eg.live_profile(sym)
            geom = getattr(prof, "geometry", None)
            rows.append({
                "symbol": sym,
                "geometry_mode": getattr(prof, "geometry_mode", None),
                "tp_r": getattr(geom, "tp_r", None),
                "oos_trades": getattr(prof, "oos_trades", None),
                "oos_win_rate": getattr(prof, "oos_win_rate", None),
                "oos_expectancy_r": getattr(prof, "oos_expectancy_r", None),
                "oos_profit_factor": getattr(prof, "oos_profit_factor", None),
                "refusal": _eg.deployment_refusal(sym),
                # What the evidence says; text here with no refusal = trading only by operator override.
                "override": None if _eg.deployment_refusal(sym) else _eg._evidence_refusal(sym),
                # The per-style engine holdout the gate actually decides on (the oos_* above are
                # the calibrator's stamps, used only when no engine evidence exists).
                "styles": {st: {"holdout_trades": ev.get("trades"),
                                "holdout_expectancy_r": ev.get("expectancy_r"),
                                "train_expectancy_r": ev.get("train_expectancy_r"),
                                "dsr": ev.get("dsr"),
                                "refusal": _eg.deployment_refusal(sym, st)}
                           for st, ev in sorted((_eg._engine_evidence(sym) or {}).items())},
            })
        parity = None
        try:  # tools/research/parity_report.py: does the replay behind this gate take the trades live sends?
            with open(resolve_db_path(os.path.join("models", "calibration", "parity.json")), encoding="utf-8") as f:
                parity = json.load(f)
        except (OSError, ValueError):
            pass
        self._send_json({"min_oos_expectancy_r": _eg.MIN_OOS_EXPECTANCY_R,
                         "min_oos_trades": _eg.MIN_OOS_TRADES, "symbols": rows, "parity": parity})

    def _get_history(self, query):
        """GET /api/history"""
        try:
            from jarvis.data.database import TRADE_DB

            # The route answers with a bare array — both existing
            # consumers (the classic terminal and the console) read it
            # that way — so query params narrow the result rather than
            # wrapping it. Callers already send `limit` and `symbol`;
            # until now both were ignored and the cap was hardcoded.
            try:
                limit = int((query.get("limit") or ["200"])[0])
            except (TypeError, ValueError):
                limit = 200
            limit = max(1, min(limit, 2000))

            try:
                days = int((query.get("days") or ["60"])[0])
            except (TypeError, ValueError):
                days = 60
            days = max(1, min(days, 3650))
            symbol_filter = str((query.get("symbol") or [""])[0]).strip().upper()

            # `days` has to reach the journal query as well as the MT5
            # fetch below. It used to reach only MT5, so the Window
            # filter left every journal row unfiltered — a "1 day"
            # window answered with a month of trades.
            # D1: `origin` is how a caller asks for real money only.
            # Absent, it changes nothing; present but unrecognised, it
            # selects nothing rather than quietly widening to
            # everything — a filter that matches everything is
            # indistinguishable from no filter, and far more dangerous
            # because the caller believes it filtered.
            raw_origin = str((query.get("origin") or [""])[0]).strip()
            origin_filter = [p.strip() for p in raw_origin.split(",") if p.strip()] or None

            trades = TRADE_DB.fetch_recent_trades(
                # one symbol's rows are picked below: the limit must not cut them first
                limit=2000 if symbol_filter else limit, days=days, origin=origin_filter) or []

            # Also fetch live closed deals from MT5 broker account
            # Deals merged in from MT5 are broker rows, so they only
            # belong in an answer that is allowed to contain broker
            # rows. Appending them under `origin=paper` would hand back
            # real money inside a result the caller asked to be
            # simulated — the exact mix D1 exists to prevent.
            if (hasattr(self, "mt5_client") and self.mt5_client
                    and getattr(self.mt5_client, "is_connected", False)
                    and (origin_filter is None or "broker" in origin_filter)):
                import MetaTrader5 as _mt5
                now_ts = time.time()
                # keyed by `days`: a 1-day answer was served to a 90-day request inside the 4 s window
                _hc = getattr(self.mt5_client, "_history_deals_cache", None)
                cached_time, cached_deals = (_hc[0], _hc[1]) if _hc and len(_hc) == 3 and _hc[2] == days else (0.0, None)
                mt5_deals = None
                if cached_deals is not None and (now_ts - cached_time) < 4.0:
                    mt5_deals = cached_deals
                else:
                    try:
                        self.mt5_client._shared_lock.acquire(timeout=0.25, task="api_history_deals")
                        try:
                            raw = _mt5.history_deals_get(datetime.now() - timedelta(days=days), datetime.now())
                            mt5_deals = list(raw) if raw else []
                            # deal.time is broker SERVER time; read the offset under the same lock (cached there).
                            from jarvis.data.broker_time import broker_utc_offset
                            self.mt5_client._history_utc_offset = broker_utc_offset(
                                mt5_module=_mt5, symbols=sorted({str(d.symbol) for d in mt5_deals if getattr(d, "symbol", "")}))
                            setattr(self.mt5_client, "_history_deals_cache", (now_ts, mt5_deals, days))
                        finally:
                            self.mt5_client._shared_lock.release()
                    except Exception as lock_err:
                        logger.debug(f"/api/history lock contention, fallback to cache: {lock_err}")
                        mt5_deals = cached_deals or []
                if mt5_deals:
                    # Only positions the journal does not hold. Matching the closing DEAL ticket against
                    # journal tickets (which are position ids) never matched, so every close was
                    # appended again: 255 of 2000 rows in a 90-day answer were duplicates (audit 2026-12-12).
                    from jarvis.data.symbol_registry import resolve as _resolve
                    _known = {int(r[0]) for r in TRADE_DB._get_conn().execute(
                        "SELECT position_id FROM executed_trades WHERE position_id IS NOT NULL "
                        "UNION SELECT ticket FROM executed_trades WHERE ticket IS NOT NULL")}
                    _costs: Dict[int, float] = {}
                    _entries = {int(getattr(d, "position_id", 0) or 0): float(d.price)
                                for d in mt5_deals if getattr(d, "entry", None) == 0}
                    for d in mt5_deals:  # commission and swap booked on BOTH legs: net like the journal
                        _pid = int(getattr(d, "position_id", 0) or 0)
                        _costs[_pid] = _costs.get(_pid, 0.0) + float(getattr(d, "commission", 0.0) or 0.0) \
                            + float(getattr(d, "swap", 0.0) or 0.0)
                    _offset = int(getattr(self.mt5_client, "_history_utc_offset", 0) or 0)
                    for d in reversed(list(mt5_deals)):
                        if getattr(d, "entry", 0) == 1 and getattr(d, "symbol", ""):
                            _pid = int(getattr(d, "position_id", 0) or 0)
                            if _pid not in _known and int(d.ticket) not in _known:
                                _spec = _resolve(str(d.symbol))
                                sym_clean = _spec.canonical if _spec else str(d.symbol)
                                comm = str(getattr(d, "comment", "") or "")
                                if "[sl" in comm.lower():
                                    exec_tag = "SL EXIT"
                                elif "[tp" in comm.lower():
                                    exec_tag = "TP EXIT"
                                elif "jarvis" in comm.lower():
                                    exec_tag = "BOT (AI)"
                                else:
                                    exec_tag = "MT5 BROKER"
                                    
                                # In MT5: entry 1 with type 1 (SELL) closed a BUY position; type 0 (BUY) closed a SELL position
                                orig_action = "BUY" if d.type == 1 else ("SELL" if d.type == 0 else "CLOSE")
                                trades.append({
                                    "id": int(d.ticket),
                                    "ticket": int(d.ticket),
                                    "symbol": sym_clean,
                                    "action": orig_action,
                                    "type": orig_action,
                                    # None when the opening deal is older than the window
                                    "entry_price": _entries.get(_pid),
                                    "volume": float(d.volume),
                                    # The merge only keeps out-deals
                                    # (entry == 1), so this moment
                                    # really is the close — unlike a
                                    # journal row, whose `timestamp` is
                                    # the time it was logged.
                                    # deal.time is broker SERVER time (GMT+2/+3), as in the sync
                                    "timestamp": datetime.fromtimestamp(d.time - _offset, tz=timezone.utc).isoformat(),
                                    "closed_at": datetime.fromtimestamp(d.time - _offset, tz=timezone.utc).isoformat(),
                                    "position_id": _pid or None,
                                    "executor": exec_tag,
                                    # D1: these rows are broker deals
                                    # merged in from MT5, so their
                                    # origin is `broker` by definition.
                                    # Without the key a client filtering
                                    # on `origin` matches nothing and
                                    # renders the empty state on
                                    # success — the exact failure of a
                                    # frontend reading a field the
                                    # server never sends.
                                    "origin": "broker",
                                    # The closing deal's own fill price.
                                    # `d.price` on an out-deal is the
                                    # EXIT price, so the row carries the
                                    # outcome a client needs to draw an
                                    # exit marker — without it the API
                                    # sent a `realized_pnl` with no price
                                    # it could have come from.
                                    "exit_price": float(d.price),
                                    "realized_pnl": round(float(d.profit) + _costs.get(_pid, 0.0), 2),
                                    "profit": round(float(d.profit) + _costs.get(_pid, 0.0), 2)
                                })
            # Sort newest first
            trades.sort(key=lambda x: str(x.get("timestamp", "")), reverse=True)

            if symbol_filter:
                trades = [t for t in trades if str(t.get("symbol", "")).upper() == symbol_filter]

            self._send_json(trades[:limit])
        except Exception as e:
            logger.error(f"Error fetching trade history: {e}")
            self._send_json({"error": "Failed to fetch trade history"}, status_code=500)

    def _get_news(self):
        """GET /api/news"""
        # Institutional Macro News & Economic Calendar (Unified State)
        from jarvis.market.news import GLOBAL_NEWS_ENGINE
        open_pos = getattr(self.state_manager, "positions", []) if self.state_manager else []
        # On a cold cache, wait for the single in-flight live fetch
        # instead of answering with the synthetic plan. Polling a warm
        # calendar is still instant: nothing waits when real events are
        # already cached.
        cold_wait = 0.0 if GLOBAL_NEWS_ENGINE.has_cached_events() else 5.0
        macro_state = GLOBAL_NEWS_ENGINE.get_unified_macro_state(
            open_positions=open_pos, calendar_max_wait=cold_wait)
        self._send_json(macro_state)

    def _get_news_headlines(self, query):
        """GET /api/news/headlines"""
        from jarvis.market.news import GLOBAL_NEWS_ENGINE
        curr = query.get("currency", ["ALL"])[0]
        asset = query.get("asset_class", ["ALL"])[0]
        sent = query.get("sentiment", ["ALL"])[0]
        try:
            lim = int(query.get("limit", [50])[0])
        except (ValueError, TypeError):
            lim = 50
        headlines = GLOBAL_NEWS_ENGINE.get_live_headlines(
            currency=curr, asset_class=asset, sentiment=sent, limit=lim
        )
        self._send_json({
            "status": "SUCCESS",
            "headlines": headlines,
            "count": len(headlines),
            "timestamp": datetime.now(timezone.utc).isoformat()
        })

    def _get_pending_orders(self):
        """GET /api/pending_orders"""
        pending = self.mt5_client.get_pending_orders()
        self._send_json(pending)

    def _get_auth_me(self):
        """GET /api/auth/me, /api/auth/verify"""
        user = self._get_auth_user()
        if user:
            # Never echo the session token: it is HttpOnly for a reason (POST /verify strips it too).
            self._send_json({"status": "AUTHENTICATED", "valid": True,
                             "user": {k: v for k, v in user.items() if k != "token"}})
        else:
            self._send_json({"status": "UNAUTHORIZED", "valid": False, "error": "Not authenticated"}, status_code=401)

    def _get_stream_telemetry(self):
        """GET /api/stream/telemetry"""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        cors_origin = self._allowed_cors_origin(self.headers.get("Origin", ""))
        if cors_origin:
            self.send_header("Access-Control-Allow-Origin", cors_origin)
        self.end_headers()

        # Stream initial state DIGEST, not the full snapshot.
        # A10: the full one measured 63 KB and was re-sent on every state
        # change, up to once a second (~63 KB/s per client). The digest is
        # ~30% of that and names the endpoint that still has the detail.
        snap = self.state_manager.get_state_digest()
        init_msg = f"event: telemetry\ndata: {json.dumps(snap, default=str)}\n\n"
        try:
            self.wfile.write(init_msg.encode("utf-8"))
            self.wfile.flush()
        except Exception:
            return

        # SSE Event Loop
        from jarvis.markets import alerts as market_alerts
        last_alert = _last_alert_id(self.headers.get("Last-Event-ID", ""), market_alerts)
        last_ver = self.state_manager.get_state_version()
        for _ in range(60): # 60 iterations (approx 1-2 mins before clean client reconnect)
            time.sleep(1.0)
            cur_ver = self.state_manager.get_state_version()
            try:
                fresh = market_alerts.recent_since(last_alert)
                for a in fresh:
                    self.wfile.write(market_alerts.sse_event(a).encode("utf-8"))
                    last_alert = a["id"]
                if fresh:
                    self.wfile.flush()
                if cur_ver != last_ver:
                    last_ver = cur_ver
                    cur_snap = self.state_manager.get_state_digest()
                    msg = f"event: telemetry\ndata: {json.dumps(cur_snap, default=str)}\n\n"
                    self.wfile.write(msg.encode("utf-8"))
                    self.wfile.flush()
                else:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
            except Exception:
                break
        return

    def _get_diagnostics(self):
        """GET /api/diagnostics"""
        snap = self.state_manager.get_state_snapshot()
        self._send_json({
            "status": "SAFE_MODE" if snap["safe_mode"] else "OPERATIONAL",
            "services": snap["services"],
            "account": snap["account"],
            "timestamp": snap["timestamp"]
        })

    def _get_risk_status(self):
        """GET /api/risk_status, /api/risk/portfolio-heat"""
        try:
            acc = self.mt5_client.get_account_snapshot() if (hasattr(self, "mt5_client") and self.mt5_client) else None
            pos = self.mt5_client.get_open_positions() if (hasattr(self, "mt5_client") and self.mt5_client) else []
            # No broker handle: use the last synced account rather than an invented
            # 10,000 (which showed a 94% "drawdown" on a $520 account).
            synced = (self.state_manager.get_state_snapshot().get("account") or {}) if acc is None else {}
            equity = float(getattr(acc, "equity", 0.0) or synced.get("equity") or 0.0)
            balance = float(getattr(acc, "balance", 0.0) or synced.get("balance") or 0.0)
            if equity <= 0:
                self._send_json({"status": "UNAVAILABLE", "error": "No broker account synced yet"}, status_code=503)
                return
            tail = None
            try:
                from jarvis.risk import tail_risk as _tr
                tail = _tr.book_tail_risk(pos or [], _tr.from_feed(self.data_feed), equity)
            except Exception as tail_exc:
                logger.warning("Tail risk unavailable: %s", tail_exc)
            if hasattr(self, "orchestrator") and self.orchestrator and hasattr(self.orchestrator, "risk_engine"):
                re = self.orchestrator.risk_engine
            else:
                from jarvis.risk.risk_engine import RiskEngine
                re = RiskEngine(mode=self._account_mode())
            r_status = re.get_risk_status(equity, balance, account=acc, positions=pos, tail=tail)
            self._send_json(r_status)
        except Exception as e:
            logger.error(f"Error fetching risk status: {e}")
            self._send_json({"error": str(e)}, status_code=500)


    def _get_metrics(self, query):
        """GET /api/metrics"""
        self._send_metrics(query)

    def _get_symbols_intelligence(self):
        """GET /api/symbols/intelligence"""
        try:
            orch = self.orchestrator or JarvisRequestHandler.get_orchestrator()
            active_symbols = set(orch.get_active_symbols() if orch and hasattr(orch, "get_active_symbols") else (SETTINGS.trading.symbols or []))

            radar_map = {}
            for item in list(self.state_manager.radar_opportunities):
                s = item.get("symbol")
                if s and s not in radar_map:
                    radar_map[s] = item

            latest_decisions = getattr(self.state_manager, "latest_decisions", {}) or {}

            from jarvis.forward_tests.modes import order_status
            _orders = order_status()
            _session = SessionEngine.get_current_session().current_session
            symbols_data = []
            for sym_name, spec in _REGISTRY.items():
                is_enabled = sym_name in active_symbols
                profile = SYMBOL_PROFILES.get(sym_name)

                # Session status
                mkt_status = SessionEngine.get_market_trading_status(sym_name)
                is_open = mkt_status.get("is_open", True)
                session_name = _session

                # Live quote / spread
                sym_spec = self.mt5_client.get_symbol_trading_spec(sym_name) if (hasattr(self, "mt5_client") and self.mt5_client and hasattr(self.mt5_client, "get_symbol_trading_spec")) else {}
                digits = int(sym_spec.get("digits") or spec.digits or 5)
                pip_size = float(spec.pip_size or 0.0001)
                point = float(sym_spec.get("point") or (10 ** -digits))
                spread_pts = float(sym_spec.get("spread") or 0.0)
                spread_pips = round((spread_pts * point) / pip_size, 1) if (pip_size > 0 and point > 0 and spread_pts > 0) else spec.typical_spread_pips

                # Radar and decision data
                radar_item = radar_map.get(sym_name, {})
                dec_obj = latest_decisions.get(sym_name)

                current_price = float(radar_item.get("current_price") or 0.0)
                if current_price <= 0 and hasattr(self, "mt5_client") and self.mt5_client:
                    try:
                        resolved = self.mt5_client.resolve_symbol_name(sym_name)
                        import MetaTrader5 as mt5
                        t = mt5.symbol_info_tick(resolved)
                        if t and getattr(t, "bid", 0.0) > 0:
                            current_price = float(t.bid)
                    except Exception:
                        pass
                bid = current_price
                ask = round(current_price + (spread_pips * pip_size), digits) if current_price > 0 else 0.0

                bias = radar_item.get("bias") or (getattr(dec_obj, "bias", None) if dec_obj else None) or "NEUTRAL"
                decision = radar_item.get("decision") or (getattr(dec_obj, "decision", None) if dec_obj else None) or "NO_TRADE"
                regime = radar_item.get("regime") or (dec_obj.regime.primary_regime.value if (dec_obj and hasattr(dec_obj, "regime") and dec_obj.regime and hasattr(dec_obj.regime, "primary_regime")) else None)  # unknown, not "NORMAL"
                default_strat = (list(profile.strategy_weights.keys())[0] if (profile and getattr(profile, "strategy_weights", None)) else "STRUCTURE")
                strategy = radar_item.get("strategy") or (getattr(dec_obj, "strategy", None) if dec_obj else None) or default_strat
                # No radar item and no decision (unscanned symbol): unknown, not a made-up 50% / 2R / MODERATE.
                _wp = radar_item.get("win_prob") or (round(dec_obj.model_confidence * 100.0, 1) if (dec_obj and getattr(dec_obj, "model_confidence", None) is not None) else None)
                win_prob = float(_wp) if _wp is not None else None
                confluence_score = float(radar_item.get("confluence_score") or getattr(dec_obj, "master_confluence_score", 0.0) or 0.0)
                confluence_tier = radar_item.get("confluence_tier") or getattr(dec_obj, "master_confluence_tier", None)
                _rr = radar_item.get("risk_reward_ratio") or getattr(dec_obj, "risk_reward_ratio", None)
                rr_ratio = float(_rr) if _rr else None
                ev = float(radar_item.get("ev") or getattr(dec_obj, "expected_value", 0.0) or 0.0)

                # Grade calculation
                if win_prob is None:
                    grade = None
                elif confluence_score >= 70 and win_prob >= 65 and decision == "EXECUTE":
                    grade = "A+"
                elif confluence_score >= 55 or (win_prob >= 60 and decision in ("EXECUTE", "WAIT")):
                    grade = "A"
                elif win_prob >= 52:
                    grade = "B"
                elif win_prob >= 45:
                    grade = "C"
                else:
                    grade = "F"

                # Actionable Master Trader AI suggestion
                suggestion_type = "neutral"
                if not is_open:
                    suggestion = "Market Closed — Standby"
                    suggestion_type = "closed"
                elif spread_pips > (spec.max_spread_pips * 1.5):
                    suggestion = f"Spread Alert ({spread_pips:.1f}p > {spec.max_spread_pips:.1f}p) — High Volatility"
                    suggestion_type = "warning"
                elif decision == "EXECUTE" and confluence_score >= 60:
                    suggestion = f"Prime {bias} Opportunity (Grade {grade}) — High Confluence"
                    suggestion_type = "prime"
                elif decision == "WAIT" and bias in ("BUY", "SELL"):
                    suggestion = f"High Potential {bias} Setup — Awaiting Retest / Confirmation"
                    suggestion_type = "wait"
                elif any(r in str(regime).upper() for r in ("CHOP", "RANGE", "COMPRESSION")) and confluence_score < 35:
                    suggestion = "Choppy Low-Volume Range — Recommend Disabling to Conserve Capital"
                    suggestion_type = "caution"
                else:
                    suggestion = f"Scanning {strategy} Patterns | Regime: {regime}"
                    suggestion_type = "info"

                allowed_strats = list(profile.strategy_weights.keys()) if (profile and getattr(profile, "strategy_weights", None)) else []
                banned_strats = list(profile.banned_strategies) if (profile and getattr(profile, "banned_strategies", None)) else []

                symbols_data.append({
                    "symbol": sym_name,
                    "canonical": spec.canonical,
                    "asset_class": spec.asset_class,
                    "is_enabled": is_enabled,
                    "orders": _orders(spec.canonical, is_enabled),
                    "is_open": is_open,
                    "session_name": session_name,
                    "bid": bid,
                    "ask": ask,
                    "digits": digits,
                    "spread_pips": spread_pips,
                    "max_spread_pips": spec.max_spread_pips,
                    # Contract data for the order ticket's money-at-risk preview.
                    "tick_value": float(sym_spec.get("trade_tick_value") or spec.pip_value_per_lot or 0.0),
                    "tick_size": float(sym_spec.get("trade_tick_size") or pip_size),
                    "volume_min": float(sym_spec.get("volume_min") or 0.01),
                    "volume_step": float(sym_spec.get("volume_step") or 0.01),
                    "volume_max": float(sym_spec.get("volume_max") or 100.0),
                    "bias": bias,
                    "decision": decision,
                    "regime": regime,
                    "strategy": strategy,
                    "win_prob": win_prob,
                    "confluence_score": confluence_score,
                    "confluence_tier": confluence_tier,
                    "grade": grade,
                    "risk_reward_ratio": rr_ratio,
                    "ev": ev,
                    "suggestion": suggestion,
                    "suggestion_type": suggestion_type,
                    "allowed_strategies": allowed_strats,
                    "banned_strategies": banned_strats,
                })

            self._send_json({
                "status": "SUCCESS",
                "total_universe": len(symbols_data),
                "active_count": len(active_symbols),
                "active_symbols": sorted(list(active_symbols)),
                "symbols": symbols_data,
                "auto_tune": str(getattr(SETTINGS.trading, "auto_tune", "off") or "off"),
                "last_auto_tune": getattr(orch, "last_auto_tune", None),
                # The symbol list feeds only the legacy engine; say whether it may send orders, and
                # which strategy modules trade regardless of the list.
                "engine_dispatch": bool(getattr(SETTINGS.trading, "engine_dispatch", True)),
                "strategy_routes": _strategy_routes(),
            })
        except Exception as e:
            logger.error(f"Error fetching symbols intelligence: {e}", exc_info=True)
            self._send_json({"error": "Internal server error"}, status_code=500)


    def _get_not_found(self):
        """GET: no route matched."""
        self.send_error(404, "Endpoint not found")

    def do_OPTIONS(self):
        try:
            self.send_response(200)
            cors_origin = self._allowed_cors_origin(self.headers.get("Origin", ""))
            if cors_origin:
                self.send_header("Access-Control-Allow-Origin", cors_origin)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
                self.send_header("Access-Control-Max-Age", "86400")
            self.end_headers()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        _route = self._normalize_route(path)
        _request_timer = HTTP_LATENCY.time(route=_route)
        _bind_token = bind(request_id=new_request_id(), route=_route)

        try:
            content_length = self._parse_int(self.headers.get("Content-Length", 0), default=0, label="Content-Length")
            if content_length < 0 or content_length > 1_048_576:
                self._send_json({"status": "FAILED", "error": "Request body is too large"}, status_code=413)
                return
            body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
            try:
                parsed = json.loads(body)
            except Exception:
                parsed = {}
            data = parsed if isinstance(parsed, dict) else {}

            if path == "/api/auth/login":
                username = str(data.get("username", "") or "").strip()
                password = str(data.get("password", "") or "").strip()
                client_ip, is_forwarded = self._effective_client_ip()
                user_info, err_msg = RemoteAuthEngine.verify_credentials(username, password, client_ip=client_ip, force_remote=is_forwarded)
                if user_info:
                    session_info = RemoteAuthEngine.create_session_token(username)
                    token = session_info["token"]
                    cookie_header = self._session_cookie(token, int(RemoteAuthEngine._token_ttl))
                    public_session = {k: v for k, v in session_info.items() if k != "token"}
                    self._send_json(public_session, cookies=[cookie_header])
                else:
                    status_code = 429 if "locked" in (err_msg or "").lower() else 401
                    self._send_json({"status": "UNAUTHORIZED" if status_code == 401 else "LOCKED", "error": err_msg or "Invalid username or password"}, status_code=status_code)
                return
            elif path == "/api/auth/logout":
                token = self._extract_token()
                RemoteAuthEngine.revoke_token(token)
                logout_cookie = self._session_cookie("", 0) + "; Expires=Thu, 01 Jan 1970 00:00:00 GMT"
                self._send_json({"status": "LOGGED_OUT", "message": "Session terminated successfully"}, cookies=[logout_cookie])
                return
            elif path == "/api/auth/verify":
                token = self._extract_token()
                user = RemoteAuthEngine.validate_token(token) if token else None
                if not user and self._is_local_request():
                    try:
                        session_info = RemoteAuthEngine.create_session_token("admin")
                        token = session_info.get("token")
                        user = {"username": "admin", "role": "ADMIN", "full_name": "System Administrator"}
                    except Exception:
                        user = {"username": "admin", "role": "ADMIN", "full_name": "System Administrator"}
                if user:
                    refresh_cookie = self._session_cookie(token, int(RemoteAuthEngine._token_ttl)) if token else ""
                    public_user = {k: v for k, v in user.items() if k != "token"}
                    cookies = [refresh_cookie] if refresh_cookie else []
                    self._send_json({"status": "AUTHENTICATED", "valid": True, "user": public_user}, cookies=cookies)
                else:
                    self._send_json({"status": "UNAUTHORIZED", "valid": False, "error": "Invalid or expired session"}, status_code=401)
                return
            elif path == "/api/auth/change_password":
                user = self._get_auth_user()
                if not user:
                    self._send_json({"status": "UNAUTHORIZED", "error": "Authentication required"}, status_code=401)
                    return
                old_pwd = data.get("old_password", "")
                new_pwd = data.get("new_password", "")
                success, msg = RemoteAuthEngine.change_password(user["username"], old_pwd, new_pwd)
                if success:
                    self._send_json({"status": "SUCCESS", "message": msg})
                else:
                    self._send_json({"status": "FAILED", "error": msg}, status_code=400)
                return
            elif path == "/api/auth/register":
                username = str(data.get("username", "") or "").strip()
                password = str(data.get("password", "") or "").strip()
                full_name = str(data.get("full_name", "") or "").strip()
                client_ip, _ = self._effective_client_ip()
                ok, msg = RemoteAuthEngine.register_user(username, password, full_name, client_ip=client_ip)
                status_code = 200 if ok else 400
                self._send_json({"status": "SUCCESS" if ok else "FAILED", "message": msg, "error": msg if not ok else None}, status_code=status_code)
                return
            elif path == "/api/admin/approve_user":
                ok, admin_user = self._require_role("ADMIN")
                if not ok:
                    return
                target_user = data.get("username", "").strip()
                role = data.get("role", "TRADER").strip()
                approver = admin_user.get("username", "admin")
                success, msg = RemoteAuthEngine.approve_user(target_user, role=role, approved_by=approver)
                status_code = 200 if success else 400
                self._send_json({"status": "SUCCESS" if success else "FAILED", "message": msg, "error": msg if not success else None}, status_code=status_code)
                return
            elif path == "/api/admin/reject_user":
                ok, admin_user = self._require_role("ADMIN")
                if not ok:
                    return
                target_user = data.get("username", "").strip()
                approver = admin_user.get("username", "admin")
                success, msg = RemoteAuthEngine.reject_user(target_user, rejected_by=approver)
                status_code = 200 if success else 400
                self._send_json({"status": "SUCCESS" if success else "FAILED", "message": msg, "error": msg if not success else None}, status_code=status_code)
                return
            elif path == "/api/admin/delete_user":
                ok, _ = self._require_role("ADMIN")
                if not ok:
                    return
                target_user = data.get("username", "").strip()
                success, msg = RemoteAuthEngine.delete_user(target_user)
                status_code = 200 if success else 400
                self._send_json({"status": "SUCCESS" if success else "FAILED", "message": msg, "error": msg if not success else None}, status_code=status_code)
                return

            if path.startswith("/api/") and path not in PUBLIC_API_POSTS and not self._check_auth():
                self._send_json({"status": "UNAUTHORIZED", "error": "Authentication required"}, status_code=401)
                return

            # Operator / capital-risk configuration and kill controls: ADMIN only.
            _ADMIN_ONLY_POSTS = (
                "/api/action/resume_trading",
                "/api/action/reset_drawdown",
                "/api/action/reset_daily_limit",
                "/api/action/reset_drawdown_peak",
                "/api/action/set_mode",
                "/api/action/emergency_stop",
                "/api/action/set_strategy_mode",
                "/api/action/set_feature",
                "/api/action/reset_kill_switch",
                "/api/action/rollback_settings",
                "/api/action/set_governor_throttle",
                "/api/action/engine_keepalive",
                "/api/action/toggle_safe_mode",
                "/api/action/batch_symbols",
                "/api/action/toggle_symbol",
            )
            if path in _ADMIN_ONLY_POSTS:
                ok, _ = self._require_role("ADMIN")
                if not ok:
                    return

            # Protected Action / AI / Alert Endpoints — Require ADMIN or TRADER
            if (path.startswith("/api/action/")
                    or path.startswith("/api/historical/")
                    or path.startswith("/api/backtest/")
                    or path.startswith("/api/intelligence/")
                    or path.startswith("/api/ai/")
                    or path.startswith("/api/alerts")
                    or path == "/api/system-alerts/ack"):
                ok, _ = self._require_role("ADMIN", "TRADER")
                if not ok:
                    return
            elif path.startswith("/api/copilot/"):
                if not self._check_auth():
                    self._send_json({"status": "UNAUTHORIZED", "error": "Authentication required"}, status_code=401)
                    return

            if path == "/api/copilot/ask":
                self._post_copilot_ask(data)
            elif path == "/api/system-alerts/ack":
                self._post_system_alerts_ack(data)
            elif path.startswith("/api/ai/") or path in ("/api/alerts", "/api/alerts/delete", "/api/alerts/ack"):
                self._post_ai_prefix(path, data)
            elif path == "/api/action/auto-select" or path.startswith("/api/backtest/") or path.startswith("/api/intelligence/"):
                self._post_action_auto_select_prefix(path, data)
            elif path == "/api/action/toggle_safe_mode":
                self._post_action_toggle_safe_mode()
            elif path in ("/api/action/engine_keepalive", "/api/action/set_governor_throttle") and not isinstance(
                    data.get("enabled" if path.endswith("keepalive") else "on"), bool):
                self._send_json({"status": "ERROR", "error": "the body must say true or false"}, 400)
            elif path == "/api/action/engine_keepalive":
                if data.get("enabled") is True:
                    if os.path.exists(ENGINE_KEEPALIVE_OFF):
                        os.remove(ENGINE_KEEPALIVE_OFF)
                else:
                    open(ENGINE_KEEPALIVE_OFF, "w").close()
                self._send_json({"enabled": not os.path.exists(ENGINE_KEEPALIVE_OFF)})
            elif path == "/api/action/set_strategy_mode":
                self._set_strategy_mode(data)
            elif path == "/api/action/set_feature":
                self._set_feature(data)
            elif path == "/api/action/set_governor_throttle":
                from jarvis.config.settings import persist_governor_throttle
                on = data.get("on") is True
                if not persist_governor_throttle(on, author=self._actor()):
                    self._send_json({"status": "ERROR", "error": "could not persist config/settings.json"}, 500)
                else:
                    self._send_json({"status": "SUCCESS", "on": on})
            elif path == "/api/action/reset_kill_switch":
                self._reset_kill_switch(data)
            elif path == "/api/action/rollback_settings":
                self._rollback_settings(data)
            elif path == "/api/action/set_trade_style":
                self._post_action_set_trade_style(data)
            elif path == "/api/action/toggle_symbol":
                self._post_action_toggle_symbol(data)
            elif path == "/api/action/batch_symbols":
                self._post_action_batch_symbols(data)
            elif path == "/api/historical/download":
                self._post_historical_download(data)
            elif path == "/api/historical/replay":
                self._post_historical_replay(data)
            elif path == "/api/action/set_mode":
                self._post_action_set_mode(data)
            elif path == "/api/action/close_position":
                self._post_action_close_position(data)
            elif path == "/api/action/close_all_positions":
                self._post_action_close_all_positions()
            elif path == "/api/action/emergency_stop":
                self._post_action_emergency_stop(data)
            elif path in ("/api/action/resume_trading", "/api/action/reset_drawdown"):
                self._post_action_resume_trading()
            elif path in ("/api/action/reset_daily_limit", "/api/action/reset_drawdown_peak"):
                if not getattr(self, "orchestrator", None):
                    self._send_json({"status": "FAILED", "error": "engine not running"}, 503)
                else:
                    from jarvis.learning.model_registry import audit
                    peak = path.endswith("peak")
                    res = self.orchestrator.reset_drawdown_peak() if peak else self.orchestrator.reset_daily_limit()
                    audit("drawdown_peak_reset" if peak else "daily_limit_reset", user=self._actor(), result=res)
                    self._send_json(res, 200 if res.get("status") == "SUCCESS" else 409)
            elif path == "/api/action/cancel_pending_order":
                self._post_action_cancel_pending_order(data)
            elif path == "/api/action/place_pending_order":
                self._post_action_place_pending_order(data)
            elif path == "/api/action/modify_pending_order":
                self._post_action_modify_pending_order(data)
            elif path == "/api/action/manual_trade":
                self._post_action_manual_trade(data)
            elif path in ("/api/action/news_refresh", "/api/news/refresh"):
                self._post_action_news_refresh()
            elif path == "/api/action/set_manual_mode":
                self._post_action_set_manual_mode(data)
            else:
                self._post_not_found()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass
        except ValueError as e:
            self._send_json({"status": "FAILED", "error": str(e)}, status_code=400)
        except Exception as e:
            logger.error(f"Error handling POST {path}: {e}", exc_info=True)
            try:
                self._send_json({"error": "Internal server error"}, status_code=500)
            except Exception:
                pass
        finally:
            unbind(_bind_token)
            _request_timer.stop()

    def _post_copilot_ask(self, data):
        """POST /api/copilot/ask"""
        query = data.get("query", "")
        # The page tells us which instrument the trader is looking at so
        # "why?" is answered about the chart on screen. Extra keys are
        # ignored rather than rejected — this endpoint must stay usable
        # from a one-line curl.
        context = data.get("context") if isinstance(data.get("context"), dict) else None
        # Conversation memory is per caller. A curl with no token and no
        # local origin still gets the old stateless behaviour.
        session_id = self._copilot_session_id()
        from jarvis.ai import client as ai_client
        if ai_client.get_provider() is not None:
            from jarvis.ai import copilot as ai_copilot
            ai = ai_copilot.ask(query, session_id=session_id, context=context)
            self._send_json({"query": query, "response": ai["answer"], "session": bool(session_id),
                             "provider": True, "ai": ai})
            return
        response_text = self.copilot.ask(query, context=context,
                                         session_id=session_id)
        # `session` and `provider` are additive: both front ends read
        # `response` and nothing else. They exist so a caller can tell a
        # stateless answer from a continued one without guessing.
        self._send_json({
            "query": query,
            "response": response_text,
            "session": bool(session_id),
            "provider": bool(self.copilot.provider.available),
        })

    def _post_system_alerts_ack(self, data):
        """POST /api/system-alerts/ack"""
        # System (monitor/self-heal) alerts; /api/alerts/ack is for the user's market alert rules.
        from jarvis.observability.alerting import ALERT_MANAGER
        ids = data.get("ids") if isinstance(data.get("ids"), list) else [data.get("id")]
        self._send_json({"acked": ALERT_MANAGER.acknowledge([str(i) for i in ids if i])})

    def _post_ai_prefix(self, path, data):
        """POST /api/ai/*, /api/alerts, /api/alerts/delete, /api/alerts/ack"""
        self._ai_post(path, data)

    def _post_action_auto_select_prefix(self, path, data):
        """POST /api/action/auto-select, /api/backtest/*, /api/intelligence/*"""
        from jarvis.api.intelligence_api import INTELLIGENCE
        if not INTELLIGENCE.handle_post(path, data, self):
            self.send_error(404, f"Intelligence API {path} not found")

    def _post_action_toggle_safe_mode(self):
        """POST /api/action/toggle_safe_mode"""
        is_safe = self.state_manager.toggle_safe_mode()
        self._send_json({"safe_mode": is_safe})

    def _post_action_set_trade_style(self, data):
        """POST /api/action/set_trade_style"""
        style = str(data.get("trade_style", "SWING")).strip().upper()
        if style not in ("ALL", "AUTO", "SCALP", "DAY_TRADING", "SWING", "H4_SWING", "D1_SWING"):
            self._send_json({"status": "ERROR", "error": f"Unknown trade style {style!r}"}, 400)
            return
        self.state_manager.set_trade_style(style)
        # Propagate to the LIVE orchestrator. This is the fix for a real
        # bug: the old check was `hasattr(self, "orchestrator")` against
        # an attribute that was never set, so it was always False and the
        # selector silently changed nothing. The response now states
        # whether the engine actually picked the change up.
        applied = False
        orch = self.orchestrator
        if orch is not None:
            try:
                orch.trade_style = style
                applied = True
            except Exception as exc:
                logger.warning(f"Could not apply trade_style to orchestrator: {exc}")
        self._send_json({
            "status": "SUCCESS",
            "trade_style": style,
            "applied_to_orchestrator": applied,
            "orchestrator_attached": orch is not None,
        })

    def _post_action_toggle_symbol(self, data):
        """POST /api/action/toggle_symbol"""
        sym = str(data.get("symbol", "")).strip().upper()
        enabled = bool(data.get("enabled", True))
        if not sym:
            self._send_json({"status": "FAILED", "error": "Symbol is required"}, status_code=400)
            return
        orch = self.orchestrator or JarvisRequestHandler.get_orchestrator()
        if orch and hasattr(orch, "toggle_symbol"):
            orch.toggle_symbol(sym, enabled, persist=True)
            active_syms = orch.get_active_symbols()
        else:
            from jarvis.config.settings import persist_allowed_symbols
            curr = set(SETTINGS.trading.symbols or [])
            if enabled:
                curr.add(sym)
            else:
                curr.discard(sym)
            active_syms = sorted(list(curr))
            persist_allowed_symbols(active_syms)

        self.state_manager._bump_version()
        self._send_json({
            "status": "SUCCESS",
            "symbol": sym,
            "enabled": enabled,
            "active_symbols": active_syms,
            "active_count": len(active_syms)
        })

    def _post_action_batch_symbols(self, data):
        """POST /api/action/batch_symbols"""
        action = str(data.get("action", "")).strip().upper()
        asset_class = str(data.get("asset_class", "ALL")).strip().upper()
        target_symbols = data.get("symbols", None)

        from jarvis.data.symbol_registry import _REGISTRY
        all_universe = list(_REGISTRY.keys())
        orch = self.orchestrator or JarvisRequestHandler.get_orchestrator()
        curr_active = set(orch.get_active_symbols() if orch and hasattr(orch, "get_active_symbols") else (SETTINGS.trading.symbols or []))

        if action == "ENABLE_ALL":
            if asset_class == "ALL":
                curr_active = set(all_universe)
            else:
                for s, spec in _REGISTRY.items():
                    if spec.asset_class.upper() == asset_class:
                        curr_active.add(s)
        elif action == "DISABLE_ALL":
            if asset_class == "ALL":
                curr_active = set()
            else:
                for s, spec in _REGISTRY.items():
                    if spec.asset_class.upper() == asset_class:
                        curr_active.discard(s)
        elif action == "SET" and isinstance(target_symbols, list):
            clean_targets = {str(s).strip().upper() for s in target_symbols if str(s).strip()}
            curr_active = clean_targets
        elif action == "SET_AUTO_TUNE":
            from jarvis.config.settings import persist_auto_tune
            want = str(data.get("auto_tune", "")).strip().lower()
            if not persist_auto_tune(want):
                self._send_json({"status": "FAILED", "error": "auto_tune must be 'off' or 'dynamic'"}, status_code=400)
                return
            if orch is not None:
                orch._last_auto_tune_at = 0.0  # switching on runs it at the next watchdog tick
            self.state_manager._bump_version()
            self._send_json({"status": "SUCCESS", "action": action, "auto_tune": want})
            return
        elif action == "AUTO_TUNE":
            from jarvis.intelligence.auto_tune_engine import AutoTuneEngine
            tune_mode = str(data.get("mode", "BALANCED")).strip().upper()
            target_class = str(data.get("asset_class", "ALL")).strip().upper()

            tune_result = AutoTuneEngine.tune_universe(
                orchestrator=orch,
                state_manager=self.state_manager,
                mt5_client=self.mt5_client,
                mode=tune_mode,
                asset_class=target_class
            )
            curr_active = set(tune_result["active_symbols"])
            new_active = sorted(list(curr_active))
            if orch is not None:
                tune_result.update(at=time.time(), trigger="manual",
                                   changed=new_active != sorted(orch.get_active_symbols() if hasattr(orch, "get_active_symbols") else []))
                orch.last_auto_tune = tune_result
            if orch and hasattr(orch, "set_active_symbols"):
                orch.set_active_symbols(new_active, persist=True)
            else:
                from jarvis.config.settings import persist_allowed_symbols
                persist_allowed_symbols(new_active)

            self.state_manager._bump_version()
            self._send_json({
                "status": "SUCCESS",
                "action": action,
                "mode": tune_mode,
                "active_symbols": new_active,
                "active_count": len(new_active),
                "summary": tune_result.get("summary", ""),
                "details": tune_result.get("details", [])
            })
            return

        new_active = sorted(list(curr_active))
        if orch and hasattr(orch, "set_active_symbols"):
            orch.set_active_symbols(new_active, persist=True)
        else:
            from jarvis.config.settings import persist_allowed_symbols
            persist_allowed_symbols(new_active)

        self.state_manager._bump_version()
        self._send_json({
            "status": "SUCCESS",
            "action": action,
            "active_symbols": new_active,
            "active_count": len(new_active)
        })


    def _post_historical_download(self, data):
        """POST /api/historical/download"""
        from jarvis.historical.historical_engine import HISTORICAL_DATA_ENGINE
        sym = data.get("symbol", "XAUUSD").upper()
        tf = data.get("timeframe", "H1").upper()
        months = self._parse_int(data.get("months", 6), default=6, min_val=1, max_val=120, label="months")
        from datetime import datetime, timezone, timedelta
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=months * 30)
        res = HISTORICAL_DATA_ENGINE.download(sym, tf, start=start, end=end, force=data.get("force", False))
        self._send_json(res)

    def _post_historical_replay(self, data):
        """POST /api/historical/replay"""
        from jarvis.historical.historical_engine import HISTORICAL_DATA_ENGINE
        from jarvis.historical.replay_engine import MarketReplayEngine, RealisticExecutionSimulator
        sym = data.get("symbol", "XAUUSD").upper()
        tf = data.get("timeframe", "H1").upper()
        bars = self._parse_int(data.get("bars", 150), default=150, min_val=25, max_val=5000, label="bars")
        df = HISTORICAL_DATA_ENGINE.get_market_data(sym, tf, num_bars=bars)
        sim = RealisticExecutionSimulator()
        engine = MarketReplayEngine(df, symbol=sym, timeframe=tf, simulator=sim)
        def dummy_strat(b, h, s):
            pass
        res = engine.run_replay(dummy_strat, start_idx=20)
        self._send_json(res)

    def _post_action_set_mode(self, data):
        """POST /api/action/set_mode"""
        mode_str = data.get("mode", "PAPER").upper()
        if mode_str == "LIVE":
            env_confirm = os.environ.get("JARVIS_CONFIRM_LIVE", "").strip().lower() in ("1", "true", "yes")
            payload_confirm = bool(data.get("confirm_live", False))
            if not (env_confirm or payload_confirm):
                self._send_json({
                    "status": "FAILED",
                    "error": "Switching to LIVE requires confirmation. Pass confirm_live=true or set JARVIS_CONFIRM_LIVE=1."
                }, status_code=403)
                return
        try:
            mode = ExecutionMode(mode_str)
            if hasattr(self, "orchestrator") and self.orchestrator:
                res = self.orchestrator.apply_execution_mode(mode_str)
                self._send_json(
                    res,
                    status_code=200 if res.get("status") == "SUCCESS" else 409,
                )
                return
            self.state_manager.set_execution_mode(mode)
            self.mt5_client.mode = mode.value.lower()
            self._send_json({"status": "SUCCESS", "mode": mode.value})
        except Exception as e:
            self._send_json({"status": "FAILED", "error": str(e)}, status_code=400)

    def _post_action_close_position(self, data):
        """POST /api/action/close_position"""
        ticket = self._parse_int(data.get("ticket", 0), default=0, label="ticket")
        if ticket <= 0:
            self._send_json({"status": "FAILED", "error": "Invalid ticket number"}, status_code=400)
            return
        res = self.mt5_client.close_position(ticket)
        # Re-sync positions in state manager immediately
        self._resync_broker_state()
        self._send_json(res)

    def _resync_broker_state(self):
        """Re-sync the state manager after an order action. A failed positions read returns []:
        syncing it would wipe the known positions, so skip and let the synchronizer retry."""
        fresh_pos = self.mt5_client.get_open_positions()
        if not fresh_pos and getattr(self.mt5_client, "last_positions_ok", True) is False:
            logger.warning("post-action re-sync skipped: broker positions could not be read")
            return
        self.state_manager.sync_broker_state(self.mt5_client.get_account_snapshot(), fresh_pos)

    def _post_action_close_all_positions(self):
        """POST /api/action/close_all_positions"""
        from jarvis.execution.mt5_client import close_all_checked
        results, closed, problem = close_all_checked(self.mt5_client)
        self._resync_broker_state()
        self._send_json({"status": "FAILED" if problem else "SUCCESS", "closed_count": closed, "details": results,
                         **({"error": f"Closed {closed}; {problem}. Check MT5."} if problem else {})})

    def _account_mode(self) -> str:
        mode = str(getattr(getattr(self, "mt5_client", None), "mode", "") or "").lower()
        return mode if mode in ("live", "demo", "paper") else "paper"

    def _account_circuit_breaker(self):
        """The breaker on the connected account's own state file (no engine attached): a bare
        CircuitBreaker() wrote the live file, which a demo engine never reads."""
        from jarvis.config.paths import mode_scoped_db_path
        from jarvis.risk.circuit_breaker import CircuitBreaker
        return CircuitBreaker(db_path=mode_scoped_db_path("jarvis_circuit_state.db", self._account_mode(), False))

    def _post_action_emergency_stop(self, data):
        """POST /api/action/emergency_stop"""
        reason = str(data.get("reason") or "OPERATOR_EMERGENCY_STOP: Trading manually halted by user")
        close_pos = bool(data.get("close_positions", False))
        if hasattr(self, "orchestrator") and self.orchestrator:
            res = self.orchestrator.emergency_stop(reason=reason, close_positions=close_pos)
        else:
            cb = self._account_circuit_breaker()
            cb.trip(reason)
            from jarvis.execution.mt5_client import cancel_all_checked, close_all_checked, stop_result
            client = getattr(self, "mt5_client", None)
            cancelled, p1 = cancel_all_checked(client) if client else (0, None)
            _, closed, p2 = close_all_checked(client) if (close_pos and client) else ([], 0, None)
            res = stop_result(reason, cancelled, closed, [p1, p2])
        if close_pos and hasattr(self, "mt5_client") and self.mt5_client:
            self._resync_broker_state()
        self._send_json(res)

    def _post_action_resume_trading(self):
        """POST /api/action/resume_trading, /api/action/reset_drawdown"""
        if hasattr(self, "orchestrator") and self.orchestrator:
            res = self.orchestrator.resume_trading()
        else:
            cb = self._account_circuit_breaker()
            cb.reset()
            res = {"status": "SUCCESS", "circuit_breaker": "RESET"}
        self._send_json(res)

    def _post_action_cancel_pending_order(self, data):
        """POST /api/action/cancel_pending_order"""
        ticket = self._parse_int(data.get("ticket", 0), default=0, label="ticket")
        if ticket <= 0:
            self._send_json({"status": "FAILED", "error": "Invalid ticket number"}, status_code=400)
            return
        res = self.mt5_client.cancel_pending_order(ticket)
        self._send_json(res)

    def _post_action_place_pending_order(self, data):
        """POST /api/action/place_pending_order"""
        sym = str(data.get("symbol", "") or "").strip().upper()
        otype = str(data.get("order_type", data.get("type", "")) or "").strip().upper()
        valid_types = {"BUY_LIMIT", "SELL_LIMIT", "BUY_STOP", "SELL_STOP"}
        if otype not in valid_types:
            self._send_json({"status": "FAILED", "error": f"order_type must be one of {sorted(valid_types)}"}, status_code=400)
            return
        if not sym:
            self._send_json({"status": "FAILED", "error": "symbol is required"}, status_code=400)
            return
        try:
            price = float(data.get("price", 0.0))
            lots = float(data.get("lots", data.get("volume", 0.01)))
        except (TypeError, ValueError):
            self._send_json({"status": "FAILED", "error": "price and volume must be numbers"}, status_code=400)
            return
        if not math.isfinite(price) or price <= 0:
            self._send_json({"status": "FAILED", "error": "a pending order needs a positive price"}, status_code=400)
            return
        if not math.isfinite(lots) or lots <= 0:
            self._send_json({"status": "FAILED", "error": "volume must be a positive finite number"}, status_code=400)
            return
        # A pending entry is a market order that fires later, so it must
        # carry a protective stop for the same reason a market order does.
        # Leaving it blank meant the eventual position had unbounded risk
        # that no gate had measured.
        sl = self._parse_float(data.get("sl", data.get("sl_price", 0.0)), default=0.0, label="sl")
        tp = self._parse_float(data.get("tp", data.get("tp_price", 0.0)), default=0.0, label="tp")
        if not (math.isfinite(sl) and sl > 0):
            self._send_json({
                "status": "FAILED",
                "error": "a pending entry requires a positive stop-loss (sl)",
            }, status_code=400)
            return
        risk_err = self._validate_trade_risk(lots, symbol=sym, price=price, sl=sl)
        if risk_err:
            self._send_json({"status": "FAILED", "reason": risk_err, "error": risk_err}, status_code=200)
            return
        res = self.mt5_client.place_pending_order(
            symbol=sym,
            order_type=otype,
            price=price,
            volume=lots,
            sl_price=sl if math.isfinite(sl) and sl > 0 else 0.0,
            tp_price=tp if math.isfinite(tp) and tp > 0 else 0.0,
            comment=str(data.get("comment", "HMAlgo2_Pending"))[:26] or "HMAlgo2_Pending",
        )
        self._send_json(res)

    def _post_action_modify_pending_order(self, data):
        """POST /api/action/modify_pending_order"""
        ticket = self._parse_int(data.get("ticket", 0), default=0, label="ticket")
        if ticket <= 0:
            self._send_json({"status": "FAILED", "error": "Invalid ticket number"}, status_code=400)
            return

        def _level(key: str, *aliases: str) -> Optional[float]:
            """None = leave alone; a number = set it (0 clears TP only; SL cannot be cleared)."""
            for k in (key,) + aliases:
                if k in data and data[k] not in (None, "", "null"):
                    v = self._parse_float(data[k], label=key)
                    return v if v >= 0 else None
            return None

        price = _level("price")
        sl = _level("sl", "sl_price")
        tp = _level("tp", "tp_price")
        if price is None and sl is None and tp is None:
            self._send_json({"status": "FAILED", "error": "supply at least one of price, sl, tp"}, status_code=400)
            return
        if sl is not None and sl <= 0:
            self._send_json({"status": "FAILED", "error": "a pending order requires a positive stop-loss (sl)"}, status_code=400)
            return
        if price is not None or sl is not None:
            existing = None
            try:
                for o in (self.mt5_client.get_pending_orders() or []):
                    t = o.get("ticket") if isinstance(o, dict) else getattr(o, "ticket", None)
                    if t == ticket:
                        existing = o
                        break
            except Exception:
                existing = None
            sym = (existing.get("symbol") if isinstance(existing, dict) else getattr(existing, "symbol", None)) if existing else str(data.get("symbol", "") or "").strip().upper()
            lots = float((existing.get("volume") if isinstance(existing, dict) else getattr(existing, "volume", 0.0)) or data.get("lots", 0.01) or 0.01) if existing else float(data.get("lots", 0.01) or 0.01)
            eff_price = price if price is not None else float((existing.get("price") if isinstance(existing, dict) else getattr(existing, "price", 0.0)) or 0.0) if existing else 0.0
            eff_sl = sl if sl is not None else float((existing.get("sl") if isinstance(existing, dict) else getattr(existing, "sl", 0.0)) or 0.0) if existing else 0.0
            if eff_price > 0 and eff_sl > 0 and sym:
                risk_err = self._validate_trade_risk(lots, symbol=sym, price=eff_price, sl=eff_sl)
                if risk_err:
                    self._send_json({"status": "FAILED", "reason": risk_err, "error": risk_err}, status_code=200)
                    return
        res = self.mt5_client.modify_pending_order(ticket, price=price, sl=sl, tp=tp)
        self._send_json(res)

    def _manual_risk_warnings(self, sym, action, price, sl, lots) -> list:
        """Engine account limits a manual order would exceed (the desk warns, then allows)."""
        risk_engine = getattr(getattr(self, "orchestrator", None), "risk_engine", None)
        if risk_engine is None:
            return []
        if not price or price <= 0:
            return [f"No live quote for {sym}: the dollar risk of this order could not be checked."]
        try:
            client = self.mt5_client
            positions = list(client.get_open_positions() or [])
            if not positions and getattr(client, "last_positions_ok", True) is False:
                return [f"Open positions could not be read from the broker: the risk of this {sym} order could not be checked."]
            need = client.calc_margin(sym, action, float(lots), float(price)) if hasattr(client, "calc_margin") else None
            auth = risk_engine.authorize_forward_test(
                sym, action, price, sl, lots, client.get_account_snapshot(), positions,
                symbol_info=client.get_symbol_trading_spec(sym) or {}, style="MANUAL",
                margin_needed=need if isinstance(need, (int, float)) else None)
            group = risk_engine.exposure_manager.check_currency_directional_exposure(sym, action, positions)
            return list(auth.get("reasons") or []) + list(group.get("breaches") or [])
        except Exception as exc:
            logger.warning("Manual-order risk limits could not be checked: %s", exc)
            return [f"Risk limits could not be checked ({type(exc).__name__})."]

    def _post_action_manual_trade(self, data):
        """POST /api/action/manual_trade, /api/action/place_order"""
        sym = str(data.get("symbol", "XAUUSD") or "XAUUSD")
        action = str(data.get("action", data.get("order_type", data.get("side", "BUY"))) or "BUY").upper()
        lots = self._parse_float(data.get("lots", data.get("volume", 0.01)), default=0.01, label="lots")
        sl = self._parse_float(data.get("sl", data.get("sl_price", 0.0)), default=0.0, label="sl")
        tp = self._parse_float(data.get("tp", data.get("tp_price", 0.0)), default=0.0, label="tp")
        comment = "HMAlgo2_ManualDesk"  # always the desk's own label: a caller's could pose as an engine or FT_ order
        current_price = self._parse_float(data.get("price", data.get("current_price", 0.0)), default=0.0, label="price")
        if action not in {"BUY", "SELL"}:
            self._send_json({"status": "FAILED", "error": "action must be BUY or SELL"}, status_code=400)
            return
        if current_price <= 0 and hasattr(self.mt5_client, "get_tick"):
            # No price on the ticket: take the live quote, so the dollar-risk check below still runs.
            _quote = self.mt5_client.get_tick(sym)
            if isinstance(_quote, dict):
                current_price = float(_quote.get("ask" if action == "BUY" else "bid") or 0.0)
        if not math.isfinite(lots) or lots <= 0:
            self._send_json({"status": "FAILED", "error": "lots must be a positive finite number"}, status_code=400)
            return

        # If sl <= 0 or tp <= 0, compute AI structural levels
        levels_err = ""
        if sl <= 0 or tp <= 0:
            try:
                from jarvis.intelligence.dynamic_levels import DYNAMIC_LEVELS_ENGINE
                ai_levels = DYNAMIC_LEVELS_ENGINE.calculate_manual_trade_levels(
                    symbol=sym,
                    action=action,
                    current_price=current_price if current_price > 0 else None,
                    data_feed=self.data_feed,  # real broker bars; a bare feed generates them
                )
                if sl <= 0:
                    sl = float(ai_levels.get("sl", 0.0))
                if tp <= 0:
                    tp = float(ai_levels.get("tp", 0.0))
            except Exception as ex:
                levels_err = f" ({ex})"
                logger.error(f"Error computing AI structural levels for {sym}: {ex}")
        if not all(math.isfinite(v) and v > 0 for v in (sl, tp)):
            self._send_json({"status": "FAILED", "error": f"Valid stop-loss and take-profit are required{levels_err}"}, status_code=400)
            return

        risk_err = self._validate_trade_risk(
            lots,
            symbol=sym,
            price=current_price if current_price > 0 else None,
            sl=sl,
        )
        if risk_err:
            self._send_json({"status": "FAILED", "reason": risk_err, "error": risk_err}, status_code=200)
            return
        # Engine account limits: warn, then allow. Nothing is sent until the operator confirms.
        risk_warnings = self._manual_risk_warnings(sym, action, current_price, sl, lots)
        if risk_warnings and not data.get("confirm_risk"):
            self._send_json({"status": "NEEDS_CONFIRM", "warnings": risk_warnings, "reason": "; ".join(risk_warnings)})
            return

        # Operator override: verified in SHADOW only (never blocks) and journaled
        # as origin=manual so manual orders are traceable next to the engine's.
        _manual_trace = None
        try:
            from types import SimpleNamespace as _NS
            from datetime import datetime as _dt, timezone as _tz
            from jarvis.risk import trade_guard as _tg
            from jarvis.observability import decision_journal as _dj
            _manual_trace = _dj.GateTrace(sym, "MANUAL", str(action).upper(), origin="manual")
            _manual_trace.add("RISK_LIMITS", "OVERRIDDEN" if risk_warnings else "PASS", "; ".join(risk_warnings))
            if risk_warnings:
                logger.warning("Manual %s %s %s sent over risk limits by operator confirmation: %s",
                               action, lots, sym, "; ".join(risk_warnings))
            _acct = self.mt5_client.get_account_snapshot()
            _vres = _tg.verify_pre_send(_tg.PreSendContext(
                decision=_NS(symbol=sym, bias=str(action).upper(),
                             entry_price=float(current_price or 0.0) or float(sl),
                             stop_loss=float(sl), take_profit=float(tp), trade_style="MANUAL",
                             order_type="MARKET", timestamp=_dt.now(_tz.utc), dispatch_vetoes=[],
                             context=None),
                lots=float(lots), spec=self.mt5_client.get_symbol_trading_spec(sym) or {},
                tick=self.mt5_client.get_tick(sym) if hasattr(self.mt5_client, "get_tick") else None,
                positions=list(self.mt5_client.get_open_positions() or []),
                equity=float(getattr(_acct, "equity", 0.0) or 0.0), origin="manual"))
            _manual_trace.add("PRE_SEND_VERIFIER",
                              "PASS" if _vres["outcome"] == _tg.APPROVED else "SHADOW_REJECT",
                              "; ".join(f"{r['rule']}: {r['detail']}" for r in _vres["reasons"] if not r["ok"]),
                              ms=_vres["ms"])
        except Exception as _mv_exc:
            logger.debug("manual-order shadow verification skipped: %s", _mv_exc)
        res = self.mt5_client.send_market_order(
            symbol=sym,
            order_type=action,
            volume=lots,
            sl_price=sl,
            tp_price=tp,
            comment=comment,
            reference_price=current_price
        )
        if _manual_trace is not None:
            try:
                from jarvis.observability import decision_journal as _dj
                _dj.record_attempt(_manual_trace, status=(res or {}).get("status"),
                                   ticket=(res or {}).get("ticket"), lots=lots)
            except Exception:
                pass
        if res and res.get("status") in ("FILLED", "PARTIAL"):
            try:
                from jarvis.data.database import TRADE_DB
                TRADE_DB.log_trade(
                    ticket=res.get("ticket", 0),
                    symbol=sym,
                    action=action,
                    entry=float(res.get("price", 0.0)),
                    sl=float(res.get("sl", sl) or sl),
                    tp=float(res.get("tp", tp) or tp),
                    volume=float(res.get("volume", lots) or lots),
                    score=100.0,
                    regime="MANUAL_EXECUTION",
                    ev=0.0,
                    executor="MANUAL_AI_ASSISTED",
                    # D2: so the exit deal can find this row again.
                    position_id=res.get("position_id"),
                    # D1: the manual desk trades real money through the
                    # same client; a fallback price must still be marked.
                    origin=("synthetic" if res.get("is_fallback")
                            else ("paper" if self.mt5_client.mode == "paper"
                                  else "broker")),
                    # D1 (completed): the mode is a separate question
                    # from the price. A fallback price on a live client
                    # is still a live trade.
                    execution_mode=(
                        str(getattr(self.mt5_client, "mode", "") or "").lower()
                        if str(getattr(self.mt5_client, "mode", "") or "").lower()
                        in ("live", "paper", "demo") else "unknown"
                    ),
                )
            except Exception as ex:
                logger.error(f"Error logging manual trade to DB: {ex}")

        self._resync_broker_state()
        self._send_json(res)

    def _post_action_news_refresh(self):
        """POST /api/action/news_refresh, /api/news/refresh"""
        from jarvis.market.news import GLOBAL_NEWS_ENGINE
        open_pos = getattr(self.state_manager, "positions", []) if self.state_manager else []
        # Wait on a REAL fetch (bounded), rather than asking a
        # background thread to start and then reporting the old cache
        # as "refreshed". 8s covers the feeds' 5-6s socket timeouts.
        macro_state = GLOBAL_NEWS_ENGINE.get_unified_macro_state(
            open_positions=open_pos,
            force_refresh=True,
            calendar_max_wait=8.0,
            headlines_max_wait=5.0,
        )
        refreshed = bool(macro_state.get("calendar_refreshed"))
        payload = {
            "status": "SUCCESS" if refreshed else "REFRESHING",
            "success": refreshed,
            "refreshed": refreshed,
            "macro_state": macro_state,
        }
        if not refreshed:
            payload["reason"] = (
                "The calendar feed did not answer within 8s; the "
                "previous snapshot is still on screen and a background "
                "refresh is running."
            )
        self._send_json(payload)

    def _post_action_set_manual_mode(self, data):
        """POST /api/action/set_manual_mode"""
        ticket_raw = data.get("ticket")
        ticket = self._parse_int(ticket_raw, label="ticket") if ticket_raw is not None and str(ticket_raw).strip() != "" else None
        mode = str(data.get("mode", "AUTO_PILOT")).upper().strip()
        if mode not in ("AUTO_PILOT", "TRAIL", "PROTECT_ONLY", "OFF"):
            self._send_json({"status": "FAILED", "reason": f"Invalid mode '{mode}'. Choose AUTO_PILOT, TRAIL, PROTECT_ONLY, or OFF", "success": False}, status_code=200)
            return

        monitor = getattr(getattr(self, "orchestrator", None), "position_monitor", None)
        if monitor:
            pos = next((p for p in getattr(self.state_manager, "positions", None) or [] if p.ticket == ticket), None)
            if pos is not None and not monitor._is_manual_trade(pos):
                why = "The engine opened this trade and manages it by its own exit rules; a management mode applies only to manual trades."
                self._send_json({"status": "FAILED", "reason": why, "error": why, "success": False})
                return
            applied_mode = self.orchestrator.position_monitor.set_manual_mode(ticket=ticket, mode=mode)
        else:
            applied_mode = mode
        if ticket is not None and self.state_manager:
            self.state_manager.enrich_position_telemetry(ticket, {"monitoring_mode": applied_mode})
        self._send_json({"status": "SUCCESS", "ticket": ticket, "mode": applied_mode, "success": True})

    def _post_not_found(self):
        """POST: no route matched."""
        self.send_error(404, "Endpoint not found")

    # Response headers applied to every JSON, HTML and static response.
    #
    # CSP is deliberately wider than `default-src 'self'`. The pages load Google
    # Fonts, jsDelivr (Bootstrap / Chart.js / lightweight-charts) and, on demand,
    # TradingView's tv.js; the favicons are `data:` URIs. A bare `default-src
    # 'self'` blocks all of those and would regress every page, so the directive
    # names exactly the origins the UI actually uses and nothing else. Inline
    # styles and scripts are allowed because the dashboard uses both.
    _SECURITY_HEADERS = (
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Content-Security-Policy",
         "default-src 'self'; "
         "img-src 'self' data:; "
         "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net; "
         "font-src 'self' data: https://fonts.gstatic.com; "
         "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://s3.tradingview.com; "
         "frame-src 'self' https://*.tradingview.com; "
         "connect-src 'self' https://cdn.jsdelivr.net https://*.tradingview.com wss://*.tradingview.com"),
    )

    def _send_security_headers(self):
        for name, value in self._SECURITY_HEADERS:
            self.send_header(name, value)

    #: A broker lock held longer than this is not a slow call, it is a wedged one:
    #: `BrokerLock` gives up waiting after 10s (broker_lock.DEFAULT_WAIT_SEC), so
    #: past that point callers are already failing. Kept in step with that module.
    _HEALTH_LOCK_STALE_SEC = 10.0
    # The watchdog runs the monitor every 60 s; three missed passes means it stopped.
    _HEALTH_MONITOR_STALE_SEC = 180.0

    @classmethod
    def _history_db_path(cls) -> str:
        """The canonical history DB (``data/jarvis_history.db``), taken from the
        single resolver in ``jarvis.data.database`` — not a second copy of it."""
        from jarvis.data.database import TRADE_DB
        return TRADE_DB.db_path

    def _send_monitoring(self, path: str, query: Dict[str, list]) -> None:
        """Read-only monitoring surface for the dashboard (2026-11-25 plan, Phase 7)."""
        import time as _t
        from dataclasses import asdict
        from jarvis.observability import decision_journal as _dj, system_monitor as _sm

        def _q(name: str, default: str = "") -> str:
            return (query.get(name, [default])[0] or default).strip()

        def _num(name: str, default: float, lo: float, hi: float) -> float:
            try:
                return max(lo, min(hi, float(_q(name, str(default)))))
            except ValueError:
                return default

        orch = getattr(self, "orchestrator", None)
        if path == "/api/monitor":
            llm = getattr(orch, "llm_controller", None)
            self._send_json({
                "monitor": getattr(orch, "monitor_state", {}) or {},
                "position_monitor": (orch._position_monitor_status()
                                     if hasattr(orch, "_position_monitor_status") else None),
                "advisory": getattr(llm, "last_advisory", None),
                "monitor_actions": list(_dj.MONITOR_ACTIONS)[-60:][::-1],
                "config": {"verifier": asdict(SETTINGS.verifier), "gates": asdict(SETTINGS.gates),
                           "forward_tests": asdict(SETTINGS.forward_tests), "monitor": asdict(SETTINGS.monitor)},
                "maintenance": getattr(orch, "last_maintenance", None),
                "history": list(getattr(orch, "monitor_history", None) or []),
            })
        elif path == "/api/features":
            from jarvis.config.features import status as _features
            self._send_json({"features": _features()})
        elif path == "/api/strategies":
            from jarvis.forward_tests import modes as _modes
            from jarvis.intelligence import allocator as _alloc
            from jarvis.learning.model_registry import versions as _versions
            reg = _versions("settings") or {}
            hist = sorted(((v, i) for v, i in (reg.get("versions") or {}).items()),
                          key=lambda x: (str(x[1].get("created", "")), int(str(x[0])[1:] or 0)), reverse=True)[:20]
            self._send_json({
                "modules": _modes.status(), "legacy": _modes.legacy_status(),
                "valid_modes": list(_modes.VALID_MODES),
                "allocator_validated": _alloc.VALIDATED,
                "auto_live": _modes.auto_live(),
                "max_real_positions": int(getattr(SETTINGS.forward_tests, "max_real_positions", 0) or 0),
                "settings_versions": [{"version": v, "active": v == reg.get("active"),
                                       **{k: i.get(k) for k in ("created", "reason", "author", "status")}}
                                      for v, i in hist],
            })
        elif path == "/api/gates/stats":
            from jarvis.observability.instruments import GATE_VERDICTS
            hours = _num("hours", 24.0, 0.25, 168.0)
            since = _t.time() - hours * 3600.0
            from jarvis.config.paths import DATA_DIR
            rows = _sm.read_decisions(os.path.join(DATA_DIR, "decisions"), since=since, limit=100_000,
                                      max_lines=1_000_000, origin=_q("origin"))
            if not rows:  # no journal file in the window (e.g. offline): fall back to memory
                rows = list(_dj.RECENT)
            stats = _sm.gate_stats(rows, hours, _t.time(), origin=_q("origin") or None)
            stats["verdicts_since_start"] = _sm.verdict_counts(GATE_VERDICTS)[:60]
            self._send_json(stats)
        elif path == "/api/decisions":
            from jarvis.config.paths import DATA_DIR
            hours = _num("hours", 24.0, 0.25, 720.0)
            rows = _sm.read_decisions(os.path.join(DATA_DIR, "decisions"), since=_t.time() - hours * 3600.0,
                                      symbol=_q("symbol"), origin=_q("origin"), blocked_by=_q("blocked_by"),
                                      limit=int(_num("limit", 200, 1, 1000)))
            self._send_json({"rows": rows, "count": len(rows)})
        else:  # /api/verifier/recent
            from jarvis.risk.trade_guard import VERIFICATIONS
            n = int(_num("limit", 100, 1, 1000))
            rows = list(VERIFICATIONS)[-n:][::-1]
            self._send_json({"mode": SETTINGS.verifier.mode, "rows": rows, "count": len(rows)})

    def _send_health(self):
        """Liveness/readiness probe for ``/health`` and ``/ready``.

        Never raises: a probe that 500s tells a monitor nothing, so each
        dependency is isolated and a failure degrades the answer instead of
        propagating. 200 only when all three checks pass, else 503.
        """
        try:
            broker_lock = self.mt5_client.broker_lock_health()
        except Exception as exc:
            broker_lock = {"error": str(exc)}
        try:
            # Phase 3 relocated this module (jarvis.application -> jarvis.common).
            # Accept either location so the probe is correct whether the move is
            # present or not.
            try:
                from jarvis.common.timeout_guard import TimeoutGuard
            except ImportError:
                from jarvis.application.timeout_guard import TimeoutGuard
            guard = TimeoutGuard.health()
        except Exception as exc:
            guard = {"error": str(exc)}
        try:
            conn = sqlite3.connect(self._history_db_path())
            try:
                conn.execute("SELECT 1").fetchone()
            finally:
                conn.close()
            db_ok = True
        except Exception:
            db_ok = False

        # A probe that raised carries no verdict keys, so reading it back with
        # .get("held") / .get("wedged") silently yields "healthy". Treat an
        # unprobed subsystem as degraded: a monitor must never be told "ok" by an
        # endpoint that could not actually look.
        lock_failed = "error" in broker_lock or broker_lock.get("held") is None
        guard_failed = "error" in guard or guard.get("wedged") is None

        lock_stale = bool(broker_lock.get("held")) and \
            float(broker_lock.get("age_sec") or 0.0) > self._HEALTH_LOCK_STALE_SEC
        # Orchestration-loop liveness from the watchdog's monitor (a stalled loop
        # trades nothing while every other probe still looks green).
        state = getattr(getattr(self, "orchestrator", None), "monitor_state", None) or {}
        loop = state.get("checks", {}).get("loop_heartbeat")
        loop_stalled = bool(loop and loop.get("status") == "CRITICAL")
        # A monitor that stopped running leaves its last OK here forever: judge its age too.
        monitor_age = None
        try:
            if state.get("checked_at"):
                monitor_age = (datetime.now(timezone.utc)
                               - datetime.fromisoformat(state["checked_at"])).total_seconds()
        except (TypeError, ValueError):
            monitor_age = None
        monitor_stale = (state != {} and (monitor_age is None or monitor_age > self._HEALTH_MONITOR_STALE_SEC)) or (
            bool(getattr(getattr(self, "orchestrator", None), "running", False))
            and state == {}
            and REGISTRY.uptime_seconds() > self._HEALTH_MONITOR_STALE_SEC
        )
        workers = {k: (state.get("checks", {}).get(k) or {}).get("status")
                   for k in ("position_monitor", "state_sync", "symbol_feeds", "timeouts", "broker_account",
                             "unmanaged_positions")}
        try:
            workers["mt5"] = (self.state_manager.services_health or {}).get("MT5")
        except Exception:  # noqa: BLE001 - a probe never raises
            workers["mt5"] = None
        ok = (db_ok and not lock_stale and not bool(guard.get("wedged"))
              and not lock_failed and not guard_failed and not loop_stalled and not monitor_stale
              and "CRITICAL" not in workers.values()
              # MT5 counts once the watchdog has measured it (a monitor pass ran); before, the
              # boot default DISCONNECTED would fail every probe for the first seconds.
              and not (state and workers.get("mt5") in ("RECONNECTING", "DISCONNECTED")))
        self._send_json({
            "status": "ok" if ok else "degraded",
            "broker_lock": broker_lock,
            "guard": guard,
            "db": db_ok,
            "loop": loop,
            "monitor_age_sec": None if monitor_age is None else round(monitor_age, 1),
            "monitor_stale": monitor_stale,
            "workers": workers,
            "ts": datetime.now(timezone.utc).isoformat(),
        }, status_code=200 if ok else 503)

    def _send_metrics(self, query: Dict[str, list]) -> None:
        """The scrape surface. Deliberately NOT in `public_get_endpoints`.

        `/health` is public because a proxy has to be able to reach it, but a
        metrics page enumerates the platform's internals — how many orders were
        refused, how often the news calendar is synthetic — and that is not
        information an anonymous caller needs. It is reachable from loopback by
        the existing bypass, which is what a local scraper wants.

        `?format=prometheus` returns text exposition; the default is JSON.
        """
        fmt = (query.get("format", ["json"])[0] or "json").strip().lower()
        if fmt in ("prometheus", "text", "txt"):
            body = REGISTRY.render_prometheus().encode("utf-8")
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self._send_security_headers()
                self.end_headers()
                self.wfile.write(body)
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                pass
            return
        self._send_json({
            "metrics": REGISTRY.collect(),
            "uptime_seconds": REGISTRY.uptime_seconds(),
            "ts": datetime.now(timezone.utc).isoformat(),
        })

    # ------------------------------------------------------------ AI layer + market alerts
    def _ai_get(self, path: str, query: Dict[str, list]) -> None:
        q = lambda k, d="": (query.get(k) or [d])[0].strip()
        try:
            if path == "/api/ai/status":
                from jarvis.ai import client as ai_client
                from jarvis.intelligence.llm_controller import governor_status
                # Only an already-attached orchestrator: get_orchestrator() would create one.
                orch = JarvisRequestHandler.orchestrator
                self._send_json({**ai_client.status(), "governor": governor_status(
                    getattr(orch, "llm_controller", None), GLOBAL_STATE.llm_governor_state),
                    "throttle_mult": float(getattr(SETTINGS.trading, "governor_throttle_mult", 1.0) or 1.0)})
            elif path == "/api/ai/brief":
                from jarvis.ai import briefs
                kind = q("kind", "pre")
                if kind not in ("pre", "post"):
                    self._send_json({"error": "kind must be pre or post"}, status_code=400)
                    return
                b = briefs.latest(kind)
                self._send_json(b or {"kind": kind, "text": None, "error": "no brief generated yet"}, status_code=200 if b else 404)
            elif path == "/api/ai/explain":
                from jarvis.ai import explain
                if not q("metric"):
                    self._send_json({"error": "metric is required"}, status_code=400)
                    return
                self._send_json(explain.explain(q("metric"), q("value"), {"symbol": q("symbol")}))
            elif path == "/api/ai/review":
                from jarvis.ai import review
                self._send_json(review.weekly_review())
            elif path == "/api/ai/insights":
                from jarvis.ai import insights
                self._send_json(insights.overview())
            else:
                self.send_error(404, f"AI API {path} not found")
        except Exception as exc:
            from jarvis.ai.providers.base import redact
            logger.warning("AI GET %s failed: %s", path, redact(exc))
            self._send_json({"status": "ERROR", "error": redact(f"{type(exc).__name__}: {exc}")}, status_code=500)

    def _ai_post(self, path: str, data: Dict[str, Any]) -> None:
        from jarvis.markets import alerts as market_alerts
        try:
            if path == "/api/alerts":
                self._send_json({"rule": market_alerts.create(data.get("rule") if isinstance(data.get("rule"), dict) else data)})
            elif path == "/api/alerts/delete":
                self._send_json({"deleted": market_alerts.delete(str(data.get("id", "")))})
            elif path == "/api/alerts/ack":
                ids = data.get("ids") if isinstance(data.get("ids"), list) else [data.get("id")]
                self._send_json({"acked": market_alerts.ack([i for i in ids if str(i).isdigit()])})
            elif path == "/api/ai/chat":
                from jarvis.ai import copilot as ai_copilot
                ctx = data.get("context") if isinstance(data.get("context"), dict) else None
                self._send_json(ai_copilot.ask(str(data.get("message", "")), session_id=self._ai_session(data), context=ctx))
            elif path == "/api/ai/chat/stream":
                self._ai_chat_stream(data)
            elif path == "/api/ai/brief/generate":
                from jarvis.ai import briefs
                self._send_json(briefs.generate(str(data.get("kind", "pre"))))
            elif path == "/api/ai/alerts/parse":
                from jarvis.ai import nl_alerts
                self._send_json(nl_alerts.parse(str(data.get("text", ""))))
            else:
                self.send_error(404, f"API {path} not found")
        except ValueError as exc:
            self._send_json({"status": "FAILED", "error": str(exc)}, status_code=400)
        except Exception as exc:
            from jarvis.ai.providers.base import redact
            logger.warning("POST %s failed: %s", path, redact(exc))
            self._send_json({"status": "ERROR", "error": redact(f"{type(exc).__name__}: {exc}")}, status_code=500)

    def _ai_session(self, data: Dict[str, Any]) -> Optional[str]:
        """Caller's own session key, optionally sub-threaded by a client-chosen session_id."""
        base = self._copilot_session_id()
        sub = str(data.get("session_id") or "")[:64]
        return f"{base}|{sub}" if base and sub else base

    def _ai_chat_stream(self, data: Dict[str, Any]) -> None:
        """text/event-stream: `event: tool` per tool call, then one `event: answer` (same body as /api/ai/chat), then `event: done`."""
        from jarvis.ai import copilot as ai_copilot
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self._send_security_headers()
        cors_origin = self._allowed_cors_origin(self.headers.get("Origin", ""))
        if cors_origin:
            self.send_header("Access-Control-Allow-Origin", cors_origin)
        self.end_headers()

        def emit(event: str, payload: Dict[str, Any]) -> None:
            try:
                self.wfile.write(f"event: {event}\ndata: {json.dumps(payload, default=str)}\n\n".encode("utf-8"))
                self.wfile.flush()
            except Exception:
                pass
        ctx = data.get("context") if isinstance(data.get("context"), dict) else None
        try:
            out = ai_copilot.ask(str(data.get("message", "")), session_id=self._ai_session(data), context=ctx, on_event=emit)
            emit("answer", out)
        except Exception as exc:
            from jarvis.ai.providers.base import redact
            logger.warning("AI stream failed: %s", redact(exc))
            emit("error", {"status": "ERROR", "error": "Assistant request failed"})
        finally:
            emit("done", {})

    # ── strategy modes (Phase C, reports/STYLE_REDESIGN_PREREG_2026-12-02.md) ──────────────────
    def _actor(self) -> str:
        user = self._get_auth_user() or {}
        return str(user.get("username") or "unknown")

    def _set_strategy_mode(self, data: Dict[str, Any]) -> None:
        """{name, mode, confirm_unproven}: a module (gold_asia, ...) or a legacy style (legacy:SWING).
        Real mode on a FAILED module or any legacy style needs confirm_unproven: true (HTTP 409 otherwise)."""
        from jarvis.config import settings as _cfg
        from jarvis.forward_tests import modes as _modes
        from jarvis.learning.model_registry import audit
        name = str(data.get("name", "")).strip()
        mode = str(data.get("mode", "")).strip().lower()
        confirm = data.get("confirm_unproven") is True
        legacy = name.upper().startswith("LEGACY:")
        style = name.split(":", 1)[1].upper() if legacy else ""
        if legacy:
            if style not in _cfg.LEGACY_STYLES or mode not in ("shadow", "real"):
                self._send_json({"status": "ERROR", "error": f"legacy styles take shadow or real; got {name!r} {mode!r}"}, 400)
                return
            old = next(r["mode"] for r in _modes.legacy_status() if r["module"] == f"legacy:{style}")
        else:
            if name not in _modes.MODULES or mode not in _modes.VALID_MODES:
                self._send_json({"status": "ERROR", "error": f"unknown module {name!r} or mode {mode!r}"}, 400)
                return
            old = _modes.module_mode(name)
        unproven = legacy or _modes.GATE.get(name) != "PASSED"
        if mode == "real" and unproven and not confirm:
            self._send_json({"status": "CONFIRM_REQUIRED", "error": f"{name} failed the research gate; real mode "
                             "risks money on an unproven rule. Resend with confirm_unproven: true."}, 409)
            return
        actor = self._actor()
        ok = (_cfg.persist_legacy_dispatch(style, mode == "real", author=actor) if legacy
              else _cfg.persist_strategy_mode(name, mode, author=actor))
        if not ok:
            self._send_json({"status": "ERROR", "error": "could not persist config/settings.json"}, 500)
            return
        if mode == "auto" and not legacy and old != "auto":
            from jarvis.intelligence import allocator as _alloc
            _alloc.start(name, was_real=(old == "real"), state_dir=_modes.STATE_DIR)  # starts where it was
        audit("strategy_mode_changed", user=actor, name=name, old=old, new=mode, confirm_unproven=confirm)
        self._send_json({"status": "SUCCESS", "name": name, "old": old, "mode": mode, "applied": True})

    def _set_feature(self, data: Dict[str, Any]) -> None:
        """{key, on, confirm}: flip one dashboard feature (jarvis/config/features.py). Turning on one that adds
        orders, loosens a gate or failed its test, or turning off a safety check, needs confirm: true (else 409)."""
        from jarvis.config import features as _f
        from jarvis.learning.model_registry import audit
        key, on = data.get("key"), data.get("on")
        if not isinstance(key, str) or key not in _f.FEATURES or not isinstance(on, bool):
            self._send_json({"status": "ERROR", "error": f"unknown feature {key!r} or value {on!r}"}, 400)
            return
        f = _f.FEATURES[key]
        if (f.confirm if on else f.group == "safety") and data.get("confirm") is not True:
            self._send_json({"status": "CONFIRM_REQUIRED", "error": f"{key}: {f.note} "
                             "Resend with confirm: true."}, 409)
            return
        actor, old = self._actor(), _f.is_on(key)
        if not _f.set_feature(key, on, author=actor):
            self._send_json({"status": "ERROR", "error": "could not persist config/settings.json"}, 500)
            return
        audit("feature_changed", user=actor, name=key, old=old, new=on)
        self._send_json({"status": "SUCCESS", "key": key, "on": on})

    def _reset_kill_switch(self, data: Dict[str, Any]) -> None:
        from jarvis.forward_tests import modes as _modes
        from jarvis.learning.model_registry import audit
        name = str(data.get("name", "")).strip()
        st = _modes._kill_state(_modes.STATE_DIR)
        if name not in st:
            self._send_json({"status": "ERROR", "error": f"no tripped kill switch for {name!r}"}, 404)
            return
        was = st.pop(name)
        tmp = os.path.join(_modes.STATE_DIR, _modes.KILL_FILE + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, indent=1)
        os.replace(tmp, os.path.join(_modes.STATE_DIR, _modes.KILL_FILE))
        audit("kill_switch_reset", user=self._actor(), name=name, was=was)
        self._send_json({"status": "SUCCESS", "name": name, "was": was})

    def _rollback_settings(self, data: Dict[str, Any]) -> None:
        from jarvis.config import settings as _cfg
        version = str(data.get("version", "")).strip()
        try:
            _cfg.restore_settings_version(version, author=self._actor())
        except KeyError:
            self._send_json({"status": "ERROR", "error": f"no settings version {version!r}"}, 404)
            return
        self._send_json({"status": "SUCCESS", "version": version,
                         "note": "strategy modes applied now; other settings in the file apply at the next restart"})

    def _send_json(self, data: Any, status_code: int = 200, cookies: Optional[list] = None):
        try:
            payload = json.dumps(data, default=str).encode("utf-8")
            is_gzip = len(payload) > 1024 and "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
            if is_gzip:
                payload = gzip.compress(payload, compresslevel=5)
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            if is_gzip:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(payload)))
            self._send_security_headers()
            cors_origin = self._allowed_cors_origin(self.headers.get("Origin", ""))
            if cors_origin:
                self.send_header("Access-Control-Allow-Origin", cors_origin)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            if cookies:
                for c in cookies:
                    if c:
                        self.send_header("Set-Cookie", c)
            self.end_headers()
            self.wfile.write(payload)
            HTTP_REQUESTS.inc(route=str(_bound_route()),
                              status_class=_status_class(status_code))
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass
        except Exception as e:
            logger.debug(f"Socket write exception (non-fatal): {e}")

    _STATIC_CACHE: ClassVar[BoundedTTLCache] = BoundedTTLCache(
        max_entries=128, ttl_sec=3600.0, name="server.static"
    )

    def _serve_static_file(self, req_path: str):
        now = time.time()
        # Vendored libs and the SPA's content-hashed bundles never change under one URL.
        is_vendor = "vendor" in req_path or req_path.startswith("/static/app/assets/")
        is_asset = req_path.endswith((".css", ".js", ".svg", ".png", ".woff2"))
        cache_ttl = 3600.0 if (is_vendor or is_asset) else 5.0

        def _send_static_bytes(body: bytes, mtype: str):
            is_gzip = len(body) > 512 and "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
            out_bytes = gzip.compress(body, compresslevel=5) if is_gzip else body
            self.send_response(200)
            self.send_header("Content-Type", mtype)
            if is_gzip:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(out_bytes)))
            self._send_security_headers()
            if is_vendor:
                self.send_header("Cache-Control", "public, max-age=604800, immutable")
            elif is_asset:
                self.send_header("Cache-Control", "no-cache, must-revalidate")
            else:
                self.send_header("Cache-Control", "no-cache, must-revalidate")
            self.end_headers()
            self.wfile.write(out_bytes)

        static_dir = os.path.abspath(os.path.join(self.base_dir, "ui", "static"))
        rel = req_path.lstrip("/").replace("static/", "", 1)
        target_path = os.path.abspath(os.path.join(static_dir, rel))
        found_path = None
        if os.path.commonpath([static_dir, target_path]) == static_dir and os.path.exists(target_path) and os.path.isfile(target_path):
            found_path = target_path

        if found_path:
            file_mtime = os.path.getmtime(found_path)
            with self._CACHE_LOCK:
                cached = self._STATIC_CACHE.get(req_path)
            if cached:
                if len(cached) == 4:
                    content, mime_type, ts, cached_mtime = cached
                else:
                    content, mime_type, ts = cached[:3]
                    cached_mtime = 0
                if (now - ts < cache_ttl) and (cached_mtime == file_mtime):
                    try:
                        _send_static_bytes(content, mime_type)
                    except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                        pass
                    return

            mime_type, _ = mimetypes.guess_type(found_path)
            if not mime_type:
                mime_type = "text/plain"
            if found_path.endswith(".css"):
                mime_type = "text/css; charset=utf-8"
            elif found_path.endswith(".js"):
                mime_type = "application/javascript; charset=utf-8"

            with open(found_path, "rb") as f:
                content = f.read()

            with self._CACHE_LOCK:
                self._STATIC_CACHE[req_path] = (content, mime_type, now, file_mtime)

            try:
                _send_static_bytes(content, mime_type)
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                pass
        else:
            self.send_error(404, f"Static file {req_path} not found")

    def _serve_template(self, template_name: str):
        templates_dir = os.path.abspath(os.path.join(self.base_dir, "ui", "templates"))
        clean_name = os.path.basename(template_name)
        ui_path = os.path.abspath(os.path.join(templates_dir, clean_name))
        if ui_path.startswith(templates_dir) and os.path.exists(ui_path) and os.path.isfile(ui_path):
            with open(ui_path, "r", encoding="utf-8") as f:
                content = f.read()
            content_bytes = content.encode("utf-8")
            is_gzip = len(content_bytes) > 1024 and "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
            if is_gzip:
                content_bytes = gzip.compress(content_bytes, compresslevel=5)

            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                if is_gzip:
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(content_bytes)))
                self._send_security_headers()
                self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
                self.send_header("Pragma", "no-cache")
                self.send_header("Expires", "0")
                self.end_headers()
                self.wfile.write(content_bytes)
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                pass
        else:
            self.send_error(404, f"Template {template_name} not found")

    def _serve_dashboard_ui(self):
        """Primary surface: the React trading console.

        Source lives in ``frontend/`` and is built (``npm run build``) into
        ``ui/static/app``, so the server needs no Node at runtime. Its assets are
        content-hashed; the shell itself is never cached so a rebuild shows at once.
        """
        index = os.path.join(self.base_dir, "ui", "static", "app", "index.html")
        try:
            with open(index, "rb") as f:
                body = f.read()
        except OSError:
            self.send_error(503, "Trading console is not built: run `npm install && npm run build` in frontend/")
            return
        is_gzip = "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
        if is_gzip:
            body = gzip.compress(body, compresslevel=5)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            if is_gzip:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self._send_security_headers()
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass

    def _redirect(self, location: str):
        try:
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self._send_security_headers()
            self.end_headers()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass

class _NoReverseDNSHTTPServer(ThreadingHTTPServer):
    """`ThreadingHTTPServer` without the blocking reverse-DNS lookup on bind.
    `http.server.HTTPServer.server_bind` ends with
    `self.server_name = socket.getfqdn(host)`. `getfqdn` is a REVERSE DNS
    lookup, and where that lookup does not answer it blocks for as long as the
    resolver takes. Measured here on `HM_start.py live`: `py-spy dump` put
    MainThread in `server_bind -> getfqdn (socket.py:811)` while the port was
    never opened, so the platform looked like it had hung at startup even
    though nothing about the broker was involved. Every other symptom of a
    wedged start (tunnels up, workers busy, banner printed) was present.

    `server_name` only fills the `Server:` response header, so the literal host
    is a correct substitute and costs nothing.
    """

    # `socketserver.TCPServer` ships `request_queue_size = 5`. Every page load
    # opens six-plus parallel sockets and the SSE endpoints park a request
    # thread for ~60s, so a normal load bursts straight through that backlog -
    # and on Windows an overflowed backlog is REFUSED (WSAECONNREFUSED), not
    # queued. Intermittent `ERR_CONNECTION_REFUSED` on static assets
    # (theme_bugatti.css, hm_ui.js) under the layout verifier's rapid page
    # loads traced back here.
    request_queue_size = 128

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = host
        self.server_port = port


def _build_server(host: str, port: int) -> ThreadingHTTPServer:
    """One place that constructs the listener, so both entry points agree."""
    _NoReverseDNSHTTPServer.allow_reuse_address = True
    return _NoReverseDNSHTTPServer((host, port), JarvisRequestHandler)


def start_server(host: str = "127.0.0.1", port: int = 8501, mt5_client: Optional[MT5Client] = None,
                 orchestrator: Optional[Any] = None) -> ThreadingHTTPServer:
    if host not in {"127.0.0.1", "::1", "localhost"} and os.environ.get("JARVIS_COOKIE_SECURE", "").lower() not in {"1", "true", "yes"}:
        raise ValueError("Remote binding requires HTTPS session cookies: set JARVIS_COOKIE_SECURE=1 behind TLS.")
    if mt5_client:
        JarvisRequestHandler.configure_broker(mt5_client)
    if orchestrator is not None:
        JarvisRequestHandler.configure_orchestrator(orchestrator)
    else:
        JarvisRequestHandler.get_orchestrator()
    ThreadingHTTPServer.allow_reuse_address = True
    server = _build_server(host, port)
    JarvisRequestHandler.start_background_syncer()
    _start_markets_recorder()
    logger.info(f"HM Algo 2.0 Web Terminal Server running at http://{host}:{port}")
    return server

def _start_markets_recorder() -> None:
    """Record real option-chain snapshots / FII-DII during NSE hours (never in tests or offline runs)."""
    try:
        from jarvis.config.runtime import is_offline
        if is_offline() or os.environ.get("PYTEST_CURRENT_TEST"):
            return
        from jarvis.markets.data.store import start_recorder
        start_recorder()
    except Exception as exc:
        logger.warning(f"markets recorder not started: {exc}")


def run_web_server(port: int = 8501, host: str = "127.0.0.1", mt5_client: Optional[MT5Client] = None,
                   orchestrator: Optional[Any] = None):
    if host not in {"127.0.0.1", "::1", "localhost"} and os.environ.get("JARVIS_COOKIE_SECURE", "").lower() not in {"1", "true", "yes"}:
        raise ValueError("Remote binding requires HTTPS session cookies: set JARVIS_COOKIE_SECURE=1 behind TLS.")
    if mt5_client:
        JarvisRequestHandler.configure_broker(mt5_client)
    if orchestrator is not None:
        JarvisRequestHandler.configure_orchestrator(orchestrator)
    else:
        JarvisRequestHandler.get_orchestrator()
    ThreadingHTTPServer.allow_reuse_address = True
    server = _build_server(host, port)
    JarvisRequestHandler.start_background_syncer()
    _start_markets_recorder()
    logger.info(f"HM Algo 2.0 Web Terminal Server running at http://{host}:{port}")
    try:
        server.serve_forever()
    except Exception as e:
        logger.error(f"Web server serve_forever error: {e}", exc_info=True)
        raise

