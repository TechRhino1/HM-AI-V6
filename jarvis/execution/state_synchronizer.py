"""
HM Algo 2.0 — Strict MT5 State Synchronization & Reconciliation Engine.
Guarantees real-time consistency between broker terminal state and internal application memory.
"""
import contextlib
import time
import logging
import threading
from typing import Dict, Set, Any, Optional

from jarvis.execution.mt5_client import MT5Client
from jarvis.application.state_manager import StateManager, GLOBAL_STATE
from jarvis.application.event_bus import EventBus, GLOBAL_EVENT_BUS

logger = logging.getLogger("JARVIS_StateSynchronizer")

# MetaTrader5 DEAL_REASON_* codes of an exit deal.
_DEAL_REASONS = {0: "MANUAL_CLIENT", 1: "MANUAL_MOBILE", 2: "MANUAL_WEB", 3: "EXPERT",
                 4: "STOP_LOSS", 5: "TAKE_PROFIT", 6: "STOP_OUT"}


class MT5StateSynchronizer:
    """Active background synchronizer and reconciler for MT5 broker states."""
    
    def __init__(
        self,
        mt5_client: MT5Client,
        state_manager: StateManager = GLOBAL_STATE,
        event_bus: EventBus = GLOBAL_EVENT_BUS,
        sync_interval_sec: float = 1.0
    ):
        self.mt5_client = mt5_client
        self.state_manager = state_manager
        self.event_bus = event_bus
        self.sync_interval_sec = sync_interval_sec
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._last_position_tickets: Set[int] = set()
        self._last_position_volumes: Dict[int, float] = {}
        # Closed tickets whose exit deal MT5 has not published yet -> first-seen time.
        self._pending_closes: Dict[int, float] = {}
        self._backoff_delay = 1.0
        self._max_backoff = 30.0

    CLOSE_RETRY_SEC = 300.0

    def _emit_trade_closed(self, t: int, account) -> bool:
        """Publish trade_closed for ticket t; False = exit deal not visible yet, retry later."""
        deals = None
        is_paper_or_offline = bool(getattr(self.mt5_client, "is_paper_or_offline", self.mt5_client.mode == "paper"))
        if not is_paper_or_offline and getattr(self.mt5_client, "is_connected", True):
            try:
                import MetaTrader5 as mt5
            except ImportError:
                mt5 = None
            if mt5 is not None:
                with self.mt5_client._shared_lock:
                    deals = mt5.history_deals_get(position=t)
        exit_deals = [d for d in (deals or []) if getattr(d, "entry", 0) in (1, 3)]
        expired = (time.time() - self._pending_closes.get(t, time.time())) >= self.CLOSE_RETRY_SEC
        if not exit_deals and not is_paper_or_offline and not expired:
            return False
        payload = {"ticket": t, "equity": getattr(account, "equity", 0.0)}
        paper_deals = getattr(self.mt5_client, "_paper_closed_deals", None)
        paper_info = paper_deals.pop(t, None) if isinstance(paper_deals, dict) else None
        if exit_deals:
            payload.update({
                "symbol": deals[0].symbol,
                "pnl": sum(d.profit + d.swap + d.commission for d in deals),
                "exit_price": float(exit_deals[-1].price),
            })
            payload["is_win"] = 1 if payload["pnl"] > 0 else 0
            # Broker-side exits (SL/TP/stop-out) never set exit_reason; the engine's own
            # reason, written before it closes, wins via COALESCE in set_exit_reason.
            reason = _DEAL_REASONS.get(int(getattr(exit_deals[-1], "reason", -1)), "BROKER_OTHER")
            payload["exit_reason"] = reason
            try:
                from jarvis.data.database import TRADE_DB
                TRADE_DB.set_exit_reason(t, reason)
            except Exception as e:
                logger.warning(f"Could not record exit reason for #{t}: {e}")
        elif isinstance(paper_info, dict):
            payload.update({
                "symbol": paper_info.get("symbol", ""),
                "pnl": float(paper_info.get("pnl", 0.0)),
                "exit_price": float(paper_info.get("exit_price", 0.0)),
            })
            payload["is_win"] = 1 if payload["pnl"] > 0 else (0 if payload["pnl"] < 0 else None)
            payload["exit_reason"] = "PAPER_CLOSE"
        else:
            # Paper mode without recorded deal, or MT5 never published the exit deal: close with UNMEASURED P&L.
            logger.warning(f"Position #{t}: no exit deal available; closing with unmeasured P&L.")
        self.event_bus.publish_sync("trade_closed", payload)
        return True

    def start(self):
        if not self._running:
            self._running = True
            self._thread = threading.Thread(target=self._sync_loop, daemon=True, name="mt5_state_sync")
            self._thread.start()
            logger.info("MT5 State Synchronizer background worker started.")

    def stop(self):
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
            logger.info("MT5 State Synchronizer background worker stopped.")

    def sync_once(self) -> Dict[str, Any]:
        """Performs a single atomic synchronization pass and returns reconciliation report."""
        try:
            account = self.mt5_client.get_account_snapshot()
            # Read + flag under the client's (re-entrant) lock, or another thread's
            # successful read could flip last_positions_ok between the two.
            with (getattr(self.mt5_client, "_lock", None) or contextlib.nullcontext()):
                positions = self.mt5_client.get_open_positions()
                read_ok = getattr(self.mt5_client, "last_positions_ok", True)
            if not read_ok:
                # A failed read is not "flat": publishing it emptied the book and
                # fired POSITION_CLOSED for every ticket, so the per-symbol limits
                # saw 0 positions. Keep the last known state.
                logger.warning("State sync skipped: broker position read failed.")
                self.state_manager.update_service_health("STATE_SYNC", "DEGRADED")
                return {"status": "SKIPPED", "reason": "positions_read_failed"}

            self.state_manager.update_account(account)
            self.state_manager.update_positions(positions)

            # Reconcile closed/opened positions and partial fills
            current_positions_by_ticket = {p.ticket: p for p in positions}
            current_tickets = set(current_positions_by_ticket.keys())
            
            # Detect partial closes on surviving positions
            for t, p in current_positions_by_ticket.items():
                if t in self._last_position_volumes:
                    old_vol = self._last_position_volumes[t]
                    if p.volume < (old_vol - 1e-4):
                        closed_vol = round(old_vol - p.volume, 4)
                        logger.info(
                            f"State Reconciliation: Partial close detected on Position #{t} "
                            f"(volume {old_vol} -> {p.volume}, closed {closed_vol} lots)."
                        )
                        partial_deal_pnl = 0.0
                        exit_price = p.current_price
                        try:
                            is_paper_or_offline = bool(getattr(self.mt5_client, "is_paper_or_offline", self.mt5_client.mode == "paper"))
                            from jarvis.execution.mt5_client import MT5_AVAILABLE
                            deals = None
                            if not is_paper_or_offline and MT5_AVAILABLE and getattr(self.mt5_client, "is_connected", False):
                                import MetaTrader5 as mt5
                                with self.mt5_client._shared_lock:
                                    deals = mt5.history_deals_get(position=t)
                            if deals:
                                exit_deals = [d for d in deals if getattr(d, "entry", 0) in (1, 3)]
                                if exit_deals:
                                    last_deal = exit_deals[-1]
                                    partial_deal_pnl = float(last_deal.profit + last_deal.swap + last_deal.commission)
                                    exit_price = float(last_deal.price)
                        except Exception as e:
                            logger.error(f"Failed to fetch deal history for partial close on position #{t}: {e}")

                        self.event_bus.publish_sync("POSITION_PARTIALLY_CLOSED", {
                            "ticket": t,
                            "symbol": p.symbol,
                            "remaining_volume": p.volume,
                            "closed_volume": closed_vol,
                            "realized_pnl": partial_deal_pnl,
                            "exit_price": exit_price,
                            "equity": account.equity
                        })

            # Detect newly closed positions
            closed_tickets = self._last_position_tickets - current_tickets
            for t in list(closed_tickets):
                try:
                    logger.info(f"State Reconciliation: Position #{t} closed on broker terminal.")
                    self.event_bus.publish_sync("POSITION_CLOSED", {"ticket": t})
                    self._last_position_volumes.pop(t, None)
                    self._pending_closes.setdefault(t, time.time())
                except Exception as ex:
                    logger.error(f"Error handling closed ticket #{t}: {ex}")
                finally:
                    self._last_position_tickets.discard(t)
            # Emit trade_closed once the exit deal is visible. MT5 publishes deal history
            # with a lag; the old code dropped the ticket on an empty/entry-only history,
            # so the close never reached the journal, learners or circuit breaker.
            reappeared_tickets: Set[int] = set()
            for t in list(self._pending_closes):
                if t in current_tickets:
                    # It dropped out of one snapshot and came back: still open, not closed
                    # (2026-11-18: four open FT positions were journaled closed this way).
                    logger.warning(f"Position #{t} reappeared on the broker terminal; cancelling its pending close.")
                    self._pending_closes.pop(t, None)
                    reappeared_tickets.add(t)
                    continue
                try:
                    if self._emit_trade_closed(t, account):
                        self._pending_closes.pop(t, None)
                except Exception as e:
                    logger.error(f"Failed to resolve close for position #{t}: {e}")

            # Detect newly opened positions (suppress spurious reopen if ticket just reappeared)
            opened_tickets = (current_tickets - self._last_position_tickets) - reappeared_tickets
            for t in opened_tickets:
                logger.info(f"State Reconciliation: Position #{t} discovered on broker terminal.")
                self.event_bus.publish_sync("POSITION_OPENED", {"ticket": t})

            self._last_position_tickets = current_tickets
            self._last_position_volumes = {t: p.volume for t, p in current_positions_by_ticket.items()}

            # MT5 status has one writer, the watchdog: this loop wrote DISCONNECTED in paper mode
            # while the watchdog wrote SIMULATED, and the dashboard flipped between the two.
            self.state_manager.update_service_health("STATE_SYNC", "ONLINE")
            self.last_sync_ok_at = time.time()  # read by the system monitor's state_sync check

            # Reset backoff on success
            self._backoff_delay = 1.0

            return {
                "success": True,
                "login": account.login,
                "equity": account.equity,
                "open_positions": len(positions),
                "closed_detected": len(closed_tickets),
                "opened_detected": len(opened_tickets)
            }
        except Exception as e:
            logger.error(f"State Synchronization error: {e}", exc_info=True)
            self.state_manager.update_service_health("STATE_SYNC", "DEGRADED")
            raise  # Re-raise to trigger backoff in sync_loop

    def _sync_loop(self):
        while self._running:
            try:
                self.sync_once()
                time.sleep(self.sync_interval_sec)
            except Exception:
                # Apply exponential backoff
                delay = self._backoff_delay
                logger.warning(f"Sync loop failed. Retrying in {delay}s...")
                time.sleep(delay)
                self._backoff_delay = min(delay * 2, self._max_backoff)
