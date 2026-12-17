"""

HM Algo 2.0 — Master Execution Engine.

Orchestrates order dispatch, mode verification (LIVE/PAPER/DEMO), and execution logging.

"""

import logging
import math
import uuid

from typing import Dict, Any, Optional

from jarvis.data.schemas import DecisionObject

from jarvis.execution.mt5_client import MT5Client

from jarvis.application.state_manager import StateManager, GLOBAL_STATE

from jarvis.observability import log_event

from jarvis.observability.instruments import ORDERS_SUBMITTED, ORDER_LATENCY

from jarvis.data.symbol_registry import resolve as resolve_symbol_spec, volume_decimals


def _RISK_SETTINGS_RR():
    from jarvis.config.settings import SETTINGS
    return SETTINGS



logger = logging.getLogger("JARVIS_ExecutionEngine")

# No new non-crypto entry this close to the symbol's weekend close (sessions.week_window): anything opened now
# would have to be flattened again before the weekend (position_monitor WEEKEND_FLATTEN).
WEEKEND_ENTRY_CUTOFF_MIN = 240.0
# The arbiter's own reward-to-risk floor, applied to what is left when a demo limit goes at market.
LATE_ENTRY_MIN_RR = 1.4



class ExecutionEngine:

    def __init__(self, mt5_client: MT5Client, state_manager: StateManager = GLOBAL_STATE):

        self.mt5_client = mt5_client

        self.state_manager = state_manager or GLOBAL_STATE



    def _classify_broker_response(self, res: Optional[Dict[str, Any]]) -> str:

        """Classify broker response according to Spec v2.2 taxonomy:

        - FILLED: Order executed fully with ticket and fill price.

        - ACCEPTED: Order placed as pending (e.g. BUY_LIMIT/SELL_LIMIT) or resting in broker queue.

        - PARTIAL: Order partially executed.

        - REJECTED: Broker explicitly rejected order (e.g. invalid volume, price, stops, off quotes).

        - FAILED: Internal failure before reaching broker or explicit broker failure code.

        - UNKNOWN: Timeout, disconnect, or ambiguous broker response requiring state reconciliation.

        - POSITION_CONFIRMED: Position confirmed active on terminal.

        """

        if not res:

            return "UNKNOWN"

        raw_status = str(res.get("status", "")).upper()

        if raw_status in ("FILLED", "POSITION_CONFIRMED", "PARTIAL"):

            return raw_status

        if raw_status in ("PLACED", "ACCEPTED", "PENDING"):

            return "ACCEPTED"

        if raw_status in ("REJECTED", "BLOCKED"):

            return "REJECTED"

        if raw_status in ("FAILED", "SAFETY_BLOCK", "TIMEOUT_FALLBACK_BLOCKED"):

            return "FAILED"

        if raw_status in ("UNKNOWN", "TIMEOUT", "DISCONNECTED"):

            return "UNKNOWN"

        retcode = res.get("retcode")

        if retcode is not None:

            if retcode in (10009,):

                return "FILLED" if res.get("ticket") else "ACCEPTED"

            if retcode in (10008,):

                return "ACCEPTED"

            if retcode in (10010,):

                return "PARTIAL"

            if retcode in (10004, 10006, 10013, 10014, 10015, 10016, 10017, 10018, 10019, 10020, 10021):

                return "REJECTED"

            if retcode in (10022, 10024):

                return "UNKNOWN"

        return "UNKNOWN"



    def _execution_quality(self, decision, res, use_limit, bid_price, ask_price, order_timer) -> Dict[str, Any]:
        """{requested_price, fill_price, spread_at_fill, fill_latency_ms} for the journal; any
        unmeasurable field is None. Never raises: it must not cost a trade its journal row."""
        out: Dict[str, Any] = {"requested_price": None, "fill_price": None, "spread_at_fill": None,
                               "fill_latency_ms": None}
        try:
            buy = str(decision.bias).upper().startswith("BUY")
            out["requested_price"] = float(decision.entry_price) if use_limit else float(ask_price if buy else bid_price)
            out["fill_price"] = float((res or {}).get("price")) if (res or {}).get("price") else None
            out["fill_latency_ms"] = float(getattr(order_timer, "elapsed_ms", 0.0) or 0.0) or None
            tick = self.mt5_client.get_tick(decision.symbol) if hasattr(self.mt5_client, "get_tick") else None
            if tick:
                from jarvis.data.symbol_registry import resolve
                out["spread_at_fill"] = round((float(tick["ask"]) - float(tick["bid"])) / float(resolve(decision.symbol).pip_size), 2)
        except Exception as exc:  # noqa: BLE001
            logger.debug("execution quality not measured for %s: %s", getattr(decision, "symbol", "?"), exc)
        return out

    def _price_origin(self, res: Dict[str, Any]) -> str:

        """Where the fill price came from — `broker`, `paper` or `synthetic` (D1).



        Paper and live fills land in the same table and were indistinguishable,

        so every realised-P&L number read from it mixed simulated money with

        real. A fallback price is worse than paper: it means the quote was

        missing and a stand-in was used, and the row must not be counted as a

        market result at all.

        """

        if res.get("is_fallback"):

            return "synthetic"

        mode = str(getattr(self.mt5_client, "mode", "") or "").lower()

        if mode == "paper":

            return "paper"

        if mode in ("live", "demo"):

            # A live client that could not reach the terminal falls back too;

            # `not MT5_AVAILABLE` in send_market_order takes the same branch as

            # paper, so ask whether the client actually connected.

            return "broker" if getattr(self.mt5_client, "is_connected", True) else "synthetic"

        return "unknown"



    def _execution_mode(self, res: Dict[str, Any] = None) -> str:

        """The execution mode this fill was produced under (D1, completed).



        Deliberately NOT derived from :meth:`_price_origin`. A live client that

        has lost the terminal takes the same branch as paper inside

        `send_market_order`, so its price is a stand-in — but the order was

        still routed to a real account, and the row has to say so. Conflating

        "the price is a stand-in" with "this was simulated money" is what left

        paper and live fills indistinguishable in the first place.

        """

        mode = str(getattr(self.mt5_client, "mode", "") or "").lower()

        return mode if mode in ("live", "paper", "demo") else "unknown"



    @staticmethod

    def _quantize_price(price: float, tick_size: float, digits: int) -> float:

        if tick_size > 0:

            return round(round(price / tick_size) * tick_size, digits)

        return round(price, digits)



    def execute_decision(
        self,
        decision: DecisionObject,
        lots: float,
        sym_spec: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Pre-send verification (fail closed), then dispatch. Every origin passes here."""
        if decision.execution_authorized and lots > 0:
            from jarvis.market.sessions import SessionEngine
            to_close = SessionEngine.minutes_to_week_close(decision.symbol)
            if to_close is not None and to_close <= WEEKEND_ENTRY_CUTOFF_MIN:
                ORDERS_SUBMITTED.inc(mode=self._execution_mode(), status="BLOCKED")
                return {"status": "BLOCKED", "reason": f"WEEKEND_ENTRY_CUTOFF: {to_close:.0f} min to the week "
                                                       f"close (cut-off {WEEKEND_ENTRY_CUTOFF_MIN:.0f})"}
            if sym_spec is None and hasattr(self.mt5_client, "get_symbol_trading_spec"):
                sym_spec = self.mt5_client.get_symbol_trading_spec(decision.symbol) or {}
            blocked = self._pre_send_verify(decision, lots, sym_spec)
            if blocked is not None:
                return blocked
        res = self._execute_decision_impl(decision, lots, sym_spec)
        if isinstance(res, dict) and res.get("status") in ("FILLED", "PARTIAL", "PLACED", "UNKNOWN", "POSITION_CONFIRMED"):
            try:
                from jarvis.risk.trade_guard import note_sent
                note_sent(decision.symbol, getattr(decision, "bias", ""), str(getattr(decision, "origin", "") or "arbiter"))
            except Exception as exc:  # the duplicate-order rule cannot see this order: say so
                logger.warning("note_sent failed for %s (%s); duplicate-order guard will not see this order.",
                               decision.symbol, exc)
        return res

    def _late_entry_reason(self, decision: DecisionObject, mode_val: Any) -> str:
        """'' when a pullback limit may be sent at market on demo, else why it is too late.

        Operator choice 2026-12-18: judged from the live price to the PLANNED stop and target, because
        the market path moves both by the same distance and so always shows the planned ratio."""
        from jarvis.config.settings import SETTINGS
        if str(mode_val).lower() != "demo" or not SETTINGS.trading.market_entry_on_demo:
            return ""
        sl, tp = float(decision.stop_loss or 0.0), float(decision.take_profit or 0.0)
        if decision.bias not in ("BUY", "SELL") or sl <= 0 or tp <= 0:
            return ""
        side = "ask" if decision.bias == "BUY" else "bid"
        quote = self.mt5_client.get_tick(decision.symbol) if hasattr(self.mt5_client, "get_tick") else None
        price = quote.get(side) if isinstance(quote, dict) else getattr(getattr(decision, "context", None), side, None)
        if not isinstance(price, (int, float)) or price <= 0:
            return ""  # no quote: the pre-send verifier refuses real orders without one
        sign = 1.0 if decision.bias == "BUY" else -1.0
        risk, reward = sign * (price - sl), sign * (tp - price)
        rr = reward / risk if risk > 0 else 0.0
        if rr >= LATE_ENTRY_MIN_RR:
            return ""
        return (f"LATE_ENTRY: price {price:g} is past the planned entry {decision.entry_price:g}; {rr:.2f} "
                f"reward-to-risk left to the planned stop and target (minimum {LATE_ENTRY_MIN_RR})")

    def _pre_send_verify(self, decision: DecisionObject, lots: float,
                         sym_spec: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Run TradeGuard.verify_pre_send. Returns a BLOCKED result in enforce mode, else None.

        shadow mode records the verdict (GateTrace SHADOW_REJECT, metrics, VERIFICATIONS)
        without blocking; any failure to even run the verifier is BLOCKED_RISK.
        """
        from jarvis.config.settings import SETTINGS
        from jarvis.observability.decision_journal import trace_of
        from jarvis.risk import trade_guard as _tg
        cfg = SETTINGS.verifier
        if cfg.mode == "off":
            return None
        state_mgr = self.state_manager or GLOBAL_STATE
        origin = str(getattr(decision, "origin", "") or "arbiter")
        try:
            positions = list(getattr(state_mgr, "positions", None) or [])
            if not positions and hasattr(self.mt5_client, "get_open_positions"):
                positions = list(self.mt5_client.get_open_positions() or [])
                if not positions and getattr(self.mt5_client, "last_positions_ok", True) is False:
                    raise RuntimeError("broker positions read failed; cannot verify the book is flat")
            acct = getattr(state_mgr, "account", None)
            equity = float(getattr(acct, "equity", 0.0) or 0.0)
            tick = self.mt5_client.get_tick(decision.symbol) if hasattr(self.mt5_client, "get_tick") else None
            _req_live = not bool(getattr(self.mt5_client, "is_paper_or_offline", True))  # a property, not a method
            res = _tg.verify_pre_send(_tg.PreSendContext(
                decision=decision, lots=float(lots), spec=dict(sym_spec or {}),
                tick=tick if isinstance(tick, dict) else None, positions=positions,
                equity=equity, origin=origin, require_live_tick=bool(_req_live)), cfg)
        except Exception as exc:  # fail closed
            res = {"outcome": _tg.BLOCKED_RISK, "ms": 0.0, "mode": cfg.mode,
                   "reasons": [{"rule": "verifier_error", "ok": False, "detail": f"{type(exc).__name__}: {exc}"}]}
        try:
            from jarvis.observability.instruments import VERIFIER_RESULTS
            VERIFIER_RESULTS.inc(outcome=res["outcome"], mode=cfg.mode)
        except Exception:
            pass
        decision.verification = res
        failed = [r for r in res.get("reasons", []) if not r.get("ok")]
        detail = "; ".join(f"{r.get('rule')}: {r.get('detail')}" for r in failed)[:300]
        _tg.VERIFICATIONS.append({"ts": __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime()),
                                  "symbol": decision.symbol, "side": getattr(decision, "bias", ""),
                                  "origin": origin, "lots": lots, **res})
        trace = trace_of(decision)
        if res["outcome"] == _tg.APPROVED:
            if trace is not None:
                trace.add("PRE_SEND_VERIFIER", "PASS", ms=res.get("ms"))
            return None
        if cfg.mode != "enforce":
            if trace is not None:
                trace.add("PRE_SEND_VERIFIER", "SHADOW_REJECT", f"{res['outcome']}: {detail}", ms=res.get("ms"))
            return None
        if trace is not None:
            trace.reject("PRE_SEND_VERIFIER", f"{res['outcome']}: {detail}", ms=res.get("ms"))
        logger.warning("PRE_SEND_VERIFIER blocked %s %s: %s %s", decision.symbol, getattr(decision, "bias", ""),
                       res["outcome"], detail)
        try:
            from jarvis.observability.alerting import AlertSeverity, dispatch_alert
            dispatch_alert(title="Order blocked by pre-send verifier",
                           message=f"{decision.symbol} {getattr(decision, 'bias', '')}: {res['outcome']} - {detail}",
                           severity=AlertSeverity.WARNING, source="PreSendVerifier",
                           details={"origin": origin, "reasons": failed},
                           event_key=f"verifier_{decision.symbol}_{res['outcome']}", debounce_seconds=300.0)
        except Exception:
            pass
        ORDERS_SUBMITTED.inc(mode=self._execution_mode(), status="BLOCKED")
        return {"status": "BLOCKED", "reason": f"VERIFIER_{res['outcome']}: {detail}"}

    def _execute_decision_impl(

        self,

        decision: DecisionObject,

        lots: float,

        sym_spec: Optional[Dict[str, Any]] = None,

    ) -> Dict[str, Any]:

        """Dispatches authorized decision to MT5 or Paper Simulator."""

        if not decision.execution_authorized or lots <= 0:

            logger.warning(f"Execution rejected for {decision.symbol}: Not authorized or invalid lot size ({lots}).")

            ORDERS_SUBMITTED.inc(mode=self._execution_mode(), status="BLOCKED")

            return {"status": "BLOCKED", "reason": "Execution unauthorized"}

        _orig_order_type = str(getattr(decision, "order_type", "MARKET") or "MARKET").upper()
        _orig_is_limit = "LIMIT" in _orig_order_type or "PENDING" in _orig_order_type
        _orig_sl = round(float(getattr(decision, "stop_loss", 0.0) or 0.0), 8)
        _orig_tp = round(float(getattr(decision, "take_profit", 0.0) or 0.0), 8)
        _orig_lots = float(lots)



        state_mgr = self.state_manager or GLOBAL_STATE

        if getattr(state_mgr, "is_safe_mode", False):

            logger.warning(f"Execution blocked for {decision.symbol}: SAFE MODE is ACTIVE.")

            ORDERS_SUBMITTED.inc(mode=self._execution_mode(), status="BLOCKED")

            return {"status": "BLOCKED", "reason": "Safe mode active"}



        setup_id_val = getattr(decision, "setup_id", None)

        cand_id_val = getattr(decision, "candidate_id", None)

        if not isinstance(setup_id_val, str) or not setup_id_val:

            if isinstance(cand_id_val, str) and cand_id_val:

                setup_id_val = cand_id_val

            else:

                setup_id_val = str(uuid.uuid4())

        decision.setup_id = setup_id_val

        setup_id = setup_id_val



        mode = getattr(state_mgr, "execution_mode", "demo")

        _raw_ts = getattr(decision, "trade_style", None)
        if not isinstance(_raw_ts, str) or not _raw_ts.strip():
            _raw_ts = getattr(decision, "style", None)
        trade_style = _raw_ts if (isinstance(_raw_ts, str) and _raw_ts.strip()) else "DAY_TRADING"

        ts_str = str(trade_style).upper()

        if "SWING" in ts_str:

            style_code = "SWNG"

        elif "SCALP" in ts_str:

            style_code = "SCLP"

        else:

            style_code = "DAY"

        strat_code = str(getattr(decision, "strategy", "TRND") or "TRND")[:4].upper()

        mode_code = getattr(mode, "value", str(mode))[:4].upper()

        comment = str(getattr(decision, "order_comment", "") or "") or f"HMA2_{style_code}_{strat_code}_{mode_code}"



        # ── Pre-fill Broker-Safe Sizing and SL Distance Calculation (Spec v2.1 Refinement 1) ──

        if sym_spec is None:

            sym_spec = {}

            if hasattr(self.mt5_client, "get_symbol_trading_spec"):

                sym_spec = self.mt5_client.get_symbol_trading_spec(decision.symbol) or {}

        

        reg_spec = resolve_symbol_spec(decision.symbol)

        point = float(sym_spec.get("point") or (reg_spec.pip_size if reg_spec else 0.0001) or 0.0001)

        digits = int(sym_spec.get("digits") or (reg_spec.digits if reg_spec else 5) or 5)

        tick_sz = float(sym_spec.get("trade_tick_size") or (reg_spec.pip_size if reg_spec else point) or point)

        tick_val = float(sym_spec.get("trade_tick_value") or (reg_spec.pip_value_per_lot if reg_spec else 1.0) or 1.0)

        dollar_risk_per_price_unit = tick_val / max(tick_sz, 1e-9)



        stops_level = int(sym_spec.get("trade_stops_level", 0) or 0)
        spread_points = int(sym_spec.get("spread", 0) or 0)
        spread_dist = spread_points * point
        stops_level_dist = stops_level * point
        min_broker_stop_dist = max(stops_level_dist, spread_dist * 2.0, 10.0 * point)
        min_pending_dist = max(stops_level_dist, float(tick_sz))



        planned_sl_dist = abs(decision.entry_price - decision.stop_loss)

        executable_sl_dist = max(planned_sl_dist, min_broker_stop_dist)

        # A Scalp's cost is its spread. The scan judged the bar's spread; refuse here when the live
        # quote is too wide for the stop at the moment of sending. No quote (paper): the scan's verdict stands.
        from jarvis.intelligence.decision_engine import _scalp_cost_cap
        _spread_cap = _scalp_cost_cap(ts_str)
        if _spread_cap > 0 and executable_sl_dist > 0 and hasattr(self.mt5_client, "get_tick"):
            _quote = self.mt5_client.get_tick(decision.symbol)
            if isinstance(_quote, dict):
                _share = (float(_quote["ask"]) - float(_quote["bid"])) / executable_sl_dist
                if _share > _spread_cap:
                    return {"status": "BLOCKED", "reason": f"SCALP_SPREAD_AT_SEND: live spread is {_share:.1%} of "
                                                           f"the stop (limit {_spread_cap:.0%})"}

        # Fixed-target symbols (gold): the take profit is exactly N x the stop distance.
        # Calibrated symbols target what the calibration measured; others keep fixed_target_r.
        from jarvis.backtesting.exit_geometry import live_target_r
        _fixed_r = live_target_r(decision.symbol)
        if _fixed_r and planned_sl_dist > 0 and decision.bias in ("BUY", "SELL"):
            decision.take_profit = decision.entry_price + (1 if decision.bias == "BUY" else -1) * _fixed_r * planned_sl_dist
            decision.risk_reward_ratio = _fixed_r
            # Keep the distances in sync, or the post-fill re-anchor restores the pre-rewrite TP.
            decision.sl_distance = planned_sl_dist
            decision.tp_distance = _fixed_r * planned_sl_dist
        executable_tp_dist = abs(decision.take_profit - decision.entry_price) if decision.take_profit > 0 else 0.0
        decision.sl_distance = executable_sl_dist
        decision.tp_distance = executable_tp_dist



        # If planned stop is too close to entry for the broker, adjust SL and TP proportionally

        if executable_sl_dist > planned_sl_dist + 1e-9:

            # Take Profit MUST be proportionally expanded

            # to preserve at least 1.8:1 (or 2.0:1 for Gold) Risk:Reward ratio!

            # to preserve at least 1.8:1 (or 2.0:1 for Gold) Risk:Reward ratio!

            min_target_rr = 2.0 if ("XAU" in decision.symbol.upper() or "GOLD" in decision.symbol.upper()) else 1.8

            expansion_ratio = executable_sl_dist / max(planned_sl_dist, 1e-6)

            executable_tp_dist = max(executable_tp_dist * expansion_ratio, executable_sl_dist * min_target_rr)



            if decision.bias == "BUY":

                decision.stop_loss = self._quantize_price(decision.entry_price - executable_sl_dist, tick_sz, digits)

                decision.take_profit = self._quantize_price(decision.entry_price + executable_tp_dist, tick_sz, digits)

            else:

                decision.stop_loss = self._quantize_price(decision.entry_price + executable_sl_dist, tick_sz, digits)

                decision.take_profit = self._quantize_price(decision.entry_price - executable_tp_dist, tick_sz, digits)



            decision.sl_distance = executable_sl_dist

            decision.tp_distance = executable_tp_dist

            decision.risk_reward_ratio = round(executable_tp_dist / executable_sl_dist, 2)

            logger.info(

                f"🔧 RE-ALIGNED SL & TP to Broker Minimum: SL={decision.stop_loss} ({executable_sl_dist:.2f} pts), "

                f"TP={decision.take_profit} ({executable_tp_dist:.2f} pts), R:R={decision.risk_reward_ratio}:1"

            )



            # Adjust lot size down if widening the SL would breach the risk budget

            # Unknown equity fails closed: the old $10,000 stand-in judged the min-lot ceiling as if
            # the account were 20-100x its size.
            account_equity = float(getattr(self.state_manager.account, "equity", 0.0) or 0.0)
            if account_equity <= 0:
                return {"status": "BLOCKED", "reason": "Account equity unknown; cannot size the order"}

            from jarvis.config.settings import SETTINGS

            max_risk_pct = SETTINGS.risk.max_risk_per_trade_pct

            target_risk_usd = account_equity * (max_risk_pct / 100.0)

            

            safe_lots = target_risk_usd / (executable_sl_dist * dollar_risk_per_price_unit)

            vol_step = float(sym_spec.get("volume_step", 0.01) or 0.01)

            vol_min = float(sym_spec.get("volume_min", 0.01) or 0.01)

            

            # Capital preservation: the minimum lot may not risk more than the
            # policy's min-lot ceiling (it was a hard-coded $12 under $500).
            from jarvis.risk.account_tier import min_lot_risk_cap
            min_lot_risk_usd = vol_min * executable_sl_dist * dollar_risk_per_price_unit
            min_lot_cap_usd, min_lot_cap_pct = min_lot_risk_cap(account_equity, decision.symbol, ts_str)
            if min_lot_risk_usd > min_lot_cap_usd + 1e-9:
                logger.error(
                    f"🛑 EXECUTION BLOCKED for {decision.symbol}: Minimum lot {vol_min} would risk "
                    f"${min_lot_risk_usd:.2f} on equity ${account_equity:.2f} "
                    f"(max {min_lot_cap_pct:.2f}% = ${min_lot_cap_usd:.2f})."
                )
                return {"status": "BLOCKED", "reason": f"Risk ${min_lot_risk_usd:.2f} exceeds min-lot ceiling ${min_lot_cap_usd:.2f}"}



            # Floor, not nearest: rounding up re-breaches the ceiling being enforced.
            safe_lots = max(vol_min, math.floor(safe_lots / vol_step + 1e-6) * vol_step)

            safe_lots = round(safe_lots, volume_decimals(vol_step))

            if safe_lots < lots:

                logger.info(

                    f"🛡️ SIZING DOWN VOLUME to protect risk ceiling: {lots} lots -> {safe_lots} lots "

                    f"(target risk ${target_risk_usd:.2f} on {executable_sl_dist:.5f} stop distance)"

                )

                lots = safe_lots



        # FINAL PRE-DISPATCH R:R GATE: Never dispatch any order with degenerate R:R < 1.30:1!

        final_risk = abs(decision.entry_price - decision.stop_loss)

        final_reward = abs(decision.take_profit - decision.entry_price)

        final_rr = (final_reward / max(final_risk, 1e-6)) if final_risk > 0 else 0.0

        # Single-source R:R floor (TradeGuard.rr_assessment), rolled out via gates.rr_floor_mode.
        # shadow: record disagreements only; enforce: the single source decides.
        try:
            from jarvis.risk.trade_guard import TradeGuard as _TG
            from jarvis.observability.decision_journal import trace_of as _trace_of
            _rr = _TG.rr_assessment(decision)
            _rr_mode = getattr(getattr(_RISK_SETTINGS_RR(), "gates", None), "rr_floor_mode", "shadow")
            _legacy_ok = final_rr >= 1.30
            if _rr_mode == "enforce" and not _rr["ok"]:
                return {"status": "BLOCKED", "reason": f"RR_FLOOR: {_rr['rr']:.2f} < {_rr['floor']:.2f}"}
            if _rr_mode == "shadow" and _rr["ok"] != _legacy_ok:
                _t = _trace_of(decision)
                if _t is not None:
                    _t.add("RR_FLOOR_SINGLE_SOURCE", "SHADOW_REJECT" if not _rr["ok"] else "SKIP",
                           f"single-source {'refuses' if not _rr['ok'] else 'allows'}; legacy 1.30 "
                           f"{'allows' if _legacy_ok else 'refuses'}", value=round(_rr["rr"], 2),
                           threshold=_rr["floor"])
        except Exception as _rr_exc:
            logger.debug("single-source R:R check skipped: %s", _rr_exc)
        if final_rr < 1.30:

            logger.error(f"🛑 REJECTED DISPATCH for {decision.symbol}: Final R:R ratio {final_rr:.2f}:1 is below 1.30:1 minimum!")

            return {"status": "BLOCKED", "reason": f"Final R:R {final_rr:.2f}:1 < 1.30"}


        # ── Hard pre-dispatch monetary risk ceiling ──────────────────────
        # The risk engine sizes to `max_risk_per_trade_pct`, but a caller-
        # supplied lot, a broker minimum-lot floor, or a widened stop can still
        # exceed it. Refuse here, before any broker call, instead of discovering
        # the breach after the fill. On a small account this deliberately
        # rejects instruments whose minimum lot cannot fit the budget (e.g.
        # 0.01 lot of gold with a wide stop); that is the honest outcome, not a
        # reason to raise the ceiling.
        from jarvis.config.settings import SETTINGS as _RISK_SETTINGS

        _acct = getattr(self.state_manager, "account", None)
        _equity = float(getattr(_acct, "equity", 0.0) or 0.0) if _acct else 0.0
        _max_pct = float(getattr(_RISK_SETTINGS.risk, "max_risk_per_trade_pct", 0.0) or 0.0)
        if _equity <= 0:
            # No account snapshot: the ceiling below cannot be checked, so nothing is sent.
            return {"status": "BLOCKED", "reason": "Account equity unknown; risk ceiling cannot be checked"}
        if _max_pct > 0:
            _vol_min = float(sym_spec.get("volume_min", 0.01) or 0.01)
            _vol_step = float(sym_spec.get("volume_step", 0.01) or 0.01)
            _risk_usd = executable_sl_dist * dollar_risk_per_price_unit * float(lots)
            from jarvis.risk.account_tier import min_lot_risk_cap
            _max_allowed_usd, _max_allowed_pct = min_lot_risk_cap(_equity, decision.symbol, ts_str)
            # Risk policy: a broker-minimum lot may use the min-lot ceiling; any
            # larger size must fit the per-trade target.
            if float(lots) <= _vol_min + 1e-9:
                _budget_usd = min(_max_allowed_usd, _equity * (_max_allowed_pct / 100.0))
                _display_pct = _max_allowed_pct
            else:
                _budget_usd = _equity * (_max_pct / 100.0)
                _display_pct = _max_pct

            # Auto size-down volume if planned lots breach the equity risk budget
            if _risk_usd > (_budget_usd * 1.01) + 0.01:
                _risk_per_lot = executable_sl_dist * dollar_risk_per_price_unit
                if _risk_per_lot > 0 and float(lots) > _vol_min:
                    _safe_lots = _budget_usd / _risk_per_lot
                    _safe_lots = max(_vol_min, math.floor(_safe_lots / _vol_step) * _vol_step)
                    _safe_lots = round(_safe_lots, volume_decimals(_vol_step))
                    _safe_risk = _safe_lots * _risk_per_lot
                    if _safe_lots >= _vol_min and _safe_risk <= (_budget_usd * 1.01) + 0.01:
                        logger.info(
                            f"🛡️ SIZING DOWN VOLUME to fit risk ceiling: {lots} lots -> {_safe_lots} lots "
                            f"(${_safe_risk:.2f} <= ${_budget_usd:.2f} ceiling on ${_equity:.2f} equity)"
                        )
                        lots = _safe_lots
                        _risk_usd = _safe_risk

            if _risk_usd > (_budget_usd * 1.01) + 0.01:
                logger.error(
                    f"🛑 REJECTED DISPATCH for {decision.symbol}: monetary risk "
                    f"${_risk_usd:.2f} exceeds {_display_pct:.2f}% of equity "
                    f"(${_budget_usd:.2f} on ${_equity:.2f}) at {lots} lots and "
                    f"a {executable_sl_dist:.5f} stop."
                )
                return {
                    "status": "BLOCKED",
                    "reason": (
                        f"Risk ${_risk_usd:.2f} exceeds {_display_pct:.2f}% equity "
                        f"ceiling (${_budget_usd:.2f})"
                    ),
                }



        # Free-margin protection, counting THIS order (the exposure check only
        # sees margin already in use).
        if _acct and float(getattr(_acct, "equity", 0.0) or 0.0) > 0 and hasattr(self.mt5_client, "calc_margin"):
            from jarvis.risk.exposure import MAX_MARGIN_UTILIZATION_PCT
            _need = self.mt5_client.calc_margin(decision.symbol, decision.bias, float(lots), float(decision.entry_price))
            if isinstance(_need, (int, float)):
                _used_pct = (float(getattr(_acct, "margin", 0.0) or 0.0) + _need) / float(_acct.equity) * 100.0
                if _used_pct > MAX_MARGIN_UTILIZATION_PCT:
                    logger.error(
                        f"🛑 REJECTED DISPATCH for {decision.symbol}: margin after this order "
                        f"{_used_pct:.1f}% of equity > {MAX_MARGIN_UTILIZATION_PCT:.0f}% limit."
                    )
                    return {"status": "BLOCKED", "reason": f"Margin {_used_pct:.1f}% > {MAX_MARGIN_UTILIZATION_PCT:.0f}% limit"}

        # Pre-quantize initial levels

        decision.entry_price = self._quantize_price(decision.entry_price, tick_sz, digits)

        decision.stop_loss = self._quantize_price(decision.stop_loss, tick_sz, digits)

        if decision.take_profit > 0:

            decision.take_profit = self._quantize_price(decision.take_profit, tick_sz, digits)



        mode_val = getattr(mode, "value", str(mode))
        logger.info(f"DISPATCHING ORDER [{mode_val}]: {decision.bias} {lots} {decision.symbol} @ Entry={decision.entry_price} SL={decision.stop_loss} TP={decision.take_profit}")



        order_kind = getattr(decision, "order_type", "MARKET").upper()

        use_limit = "LIMIT" in order_kind or "PENDING" in order_kind

        # Dynamic Order Routing: In explosive breakout or strong trending momentum, convert LIMIT to MARKET
        # to guarantee execution instead of suffering unfilled order expiration
        if use_limit:
            ctx_regime = getattr(decision, "regime", None)
            regime_val = str(getattr(ctx_regime, "primary_regime", "")).upper()
            strat_val = str(getattr(decision, "best_strategy", "")).upper()
            is_breakout_or_strong_trend = (
                "BREAKOUT" in regime_val
                or "STRONG_TREND" in regime_val
                or "BREAKOUT" in strat_val
            )
            if is_breakout_or_strong_trend:
                logger.info(
                    f"🚀 DYNAMIC ORDER ROUTING [{decision.symbol}]: Routing {decision.bias} order as MARKET "
                    f"instead of {order_kind} due to explosive momentum regime ({regime_val} / {strat_val})."
                )
                use_limit = False
            elif str(mode_val).lower() == "demo" and _RISK_SETTINGS_RR().trading.market_entry_on_demo:
                # Operator choice 2026-12-04: pullback limits expired unfilled (18 of 18 overnight, 28%
                # filled over 30 days). The market path below keeps the stop and target distances.
                logger.info(
                    f"MARKET ENTRY ON DEMO [{decision.symbol}]: {decision.bias} at market instead of a resting "
                    f"{order_kind} at {decision.entry_price} (trading.market_entry_on_demo)."
                )
                use_limit = False



        if ("LIMIT" in order_kind or "PENDING" in order_kind) and not use_limit:
            _late = self._late_entry_reason(decision, mode_val)
            if _late:
                return {"status": "BLOCKED", "reason": _late}

        _order_timer = ORDER_LATENCY.time(route="pending" if use_limit else "market")



        ctx = getattr(decision, "context", None)

        cur_price = getattr(ctx, "current_price", decision.entry_price) if ctx else decision.entry_price

        if not isinstance(cur_price, (int, float)):

            cur_price = decision.entry_price

        bid_price = getattr(ctx, "bid", cur_price) if ctx else cur_price

        if not isinstance(bid_price, (int, float)):

            bid_price = cur_price

        ask_price = getattr(ctx, "ask", cur_price) if ctx else cur_price

        if not isinstance(ask_price, (int, float)):

            ask_price = cur_price

        if hasattr(self.mt5_client, "get_tick"):
            _live_q = self.mt5_client.get_tick(decision.symbol)
            if isinstance(_live_q, dict):
                if isinstance(_live_q.get("bid"), (int, float)) and _live_q["bid"] > 0:
                    bid_price = float(_live_q["bid"])
                if isinstance(_live_q.get("ask"), (int, float)) and _live_q["ask"] > 0:
                    ask_price = float(_live_q["ask"])



        valid_bid = isinstance(bid_price, (int, float)) and bid_price > 0

        valid_ask = isinstance(ask_price, (int, float)) and ask_price > 0



        if use_limit:

            # Task 1: Deduplication Guard — Block duplicate pending limit orders on the same symbol

            if hasattr(self.mt5_client, "get_pending_orders"):

                existing_pending = self.mt5_client.get_pending_orders(decision.symbol)

                if isinstance(existing_pending, (list, tuple)) and len(existing_pending) > 0:

                    ticket_id = existing_pending[0].get('ticket') if isinstance(existing_pending[0], dict) else getattr(existing_pending[0], 'ticket', '?')

                    logger.info(

                        f"🛡️ PENDING ORDER DEDUPLICATION: Symbol {decision.symbol} already has "

                        f"{len(existing_pending)} open pending order(s) (Ticket #{ticket_id}). "

                        f"Suppressing duplicate limit order dispatch."

                    )

                    return {"status": "BLOCKED", "reason": "Existing pending order active"}



            # Task 2b: Direction-vs-price sanity check for resting limit orders

            is_sane_limit = True

            raw_atr = getattr(getattr(ctx, "volatility", None), "atr", None)

            if isinstance(raw_atr, (int, float)) and raw_atr > 0:

                atr_val = float(raw_atr)

            else:

                atr_val = (float(cur_price) * 0.005) if isinstance(cur_price, (int, float)) and cur_price > 0 else 1.0

            max_tolerable_drift = max(0.20 * atr_val, spread_dist * 2.0, float(tick_sz) * 10)
            style_name = ts_str
            if "SCALP" in style_name:
                max_limit_dist = min(0.50 * atr_val, cur_price * 0.005)
                order_ttl_sec = 600
            elif "DAY" in style_name:
                max_limit_dist = min(0.85 * atr_val, cur_price * 0.015)
                order_ttl_sec = 1200
            else:
                max_limit_dist = min(1.30 * atr_val, cur_price * 0.030)
                order_ttl_sec = 2400
            max_limit_dist = max(max_limit_dist, spread_dist * 4.0, float(tick_sz) * 15)

            pip_sz = float(reg_spec.pip_size if reg_spec else point) or point
            capture_dist = max(
                min_pending_dist,
                min(spread_dist + max(pip_sz * 2.0, 0.06 * atr_val), 0.15 * atr_val),
            )

            if decision.bias == "BUY" and valid_bid:
                if decision.entry_price >= (bid_price - min_pending_dist):
                    if decision.entry_price > bid_price:
                        drift = decision.entry_price - bid_price
                        if drift > max_tolerable_drift:
                            logger.info(
                                f"🚫 BUY_LIMIT rejected: market bid ({bid_price}) has drifted away from intended structural limit "
                                f"({decision.entry_price}, drift={drift:.5f} > {max_tolerable_drift:.5f}). Chasing prohibited."
                            )
                            return {"status": "BLOCKED", "reason": "LIMIT_DRIFT_EXCEEDED_NO_CHASE"}
                    logger.info(
                        f"⚡ BUY_LIMIT price ({decision.entry_price}) is within broker minimum distance of current bid ({bid_price}, min_stop={min_pending_dist:.5f}). "
                        f"Routing seamlessly to instant MARKET order."
                    )
                    is_sane_limit = False
                elif valid_ask and (ask_price - decision.entry_price) <= capture_dist:
                    logger.info(
                        f"⚡ BUY_LIMIT price ({decision.entry_price}) is within micro capture band of live Ask ({ask_price}, cap={capture_dist:.5f}). "
                        f"Executing directly at MARKET to prevent 1-2 pip miss."
                    )
                    is_sane_limit = False
                else:
                    # Normal resting BUY limit below market
                    if executable_tp_dist > 0 and bid_price >= (decision.entry_price + 0.40 * executable_tp_dist):
                        logger.info(
                            f"🚫 BUY_LIMIT rejected: market bid ({bid_price}) has already traversed >= 40% towards TP "
                            f"(entry={decision.entry_price}, tp_dist={executable_tp_dist:.5f}). Setup boat has sailed."
                        )
                        return {"status": "BLOCKED", "reason": "LIMIT_SETUP_MISSED_BOAT_NEAR_TP"}
                    limit_dist = bid_price - decision.entry_price
                    if limit_dist > max_limit_dist:
                        clamped_entry = self._quantize_price(
                            min(bid_price - min_pending_dist, bid_price - max_limit_dist + spread_dist),
                            tick_sz, digits,
                        )
                        logger.info(
                            f"⚡ BUY_LIMIT entry clamped from {decision.entry_price} to {clamped_entry} "
                            f"(drift={limit_dist:.5f} > max_limit_dist={max_limit_dist:.5f}). Distance to market bounded."
                        )
                        decision.entry_price = clamped_entry

            elif decision.bias == "SELL" and valid_ask:
                if decision.entry_price <= (ask_price + min_pending_dist):
                    if decision.entry_price < ask_price:
                        drift = ask_price - decision.entry_price
                        if drift > max_tolerable_drift:
                            logger.info(
                                f"🚫 SELL_LIMIT rejected: market ask ({ask_price}) has drifted away from intended structural limit "
                                f"({decision.entry_price}, drift={drift:.5f} > {max_tolerable_drift:.5f}). Chasing prohibited."
                            )
                            return {"status": "BLOCKED", "reason": "LIMIT_DRIFT_EXCEEDED_NO_CHASE"}
                    logger.info(
                        f"⚡ SELL_LIMIT price ({decision.entry_price}) is within broker minimum distance of current ask ({ask_price}, min_stop={min_pending_dist:.5f}). "
                        f"Routing seamlessly to instant MARKET order."
                    )
                    is_sane_limit = False
                elif valid_bid and (decision.entry_price - bid_price) <= capture_dist:
                    logger.info(
                        f"⚡ SELL_LIMIT price ({decision.entry_price}) is within micro capture band of live Bid ({bid_price}, cap={capture_dist:.5f}). "
                        f"Executing directly at MARKET to prevent 1-2 pip miss."
                    )
                    is_sane_limit = False
                else:
                    # Normal resting SELL limit above market
                    if executable_tp_dist > 0 and ask_price <= (decision.entry_price - 0.40 * executable_tp_dist):
                        logger.info(
                            f"🚫 SELL_LIMIT rejected: market ask ({ask_price}) has already traversed >= 40% towards TP "
                            f"(entry={decision.entry_price}, tp_dist={executable_tp_dist:.5f}). Setup boat has sailed."
                        )
                        return {"status": "BLOCKED", "reason": "LIMIT_SETUP_MISSED_BOAT_NEAR_TP"}
                    limit_dist = decision.entry_price - ask_price
                    if limit_dist > max_limit_dist:
                        clamped_entry = self._quantize_price(ask_price + max_limit_dist, tick_sz, digits)
                        logger.info(
                            f"⚡ SELL_LIMIT entry clamped from {decision.entry_price} to {clamped_entry} "
                            f"(drift={limit_dist:.5f} > max_limit_dist={max_limit_dist:.5f}). Distance to market bounded."
                        )
                        decision.entry_price = clamped_entry



            if is_sane_limit:

                limit_dir = "BUY_LIMIT" if decision.bias == "BUY" else "SELL_LIMIT"

                # Anchor SL and TP strictly to the quantized limit entry price

                decision.entry_price = self._quantize_price(decision.entry_price, tick_sz, digits)

                if decision.bias == "BUY":

                    decision.stop_loss = self._quantize_price(decision.entry_price - executable_sl_dist, tick_sz, digits)

                    if executable_tp_dist > 0:

                        decision.take_profit = self._quantize_price(decision.entry_price + executable_tp_dist, tick_sz, digits)

                else:

                    decision.stop_loss = self._quantize_price(decision.entry_price + executable_sl_dist, tick_sz, digits)

                    if executable_tp_dist > 0:

                        decision.take_profit = self._quantize_price(decision.entry_price - executable_tp_dist, tick_sz, digits)

                decision.order_type = limit_dir
                if (
                    not _orig_is_limit
                    or abs(round(float(decision.stop_loss or 0.0), 8) - _orig_sl) > tick_sz
                    or abs(round(float(decision.take_profit or 0.0), 8) - _orig_tp) > tick_sz
                    or float(lots) != _orig_lots
                ):
                    _recheck = self._pre_send_verify(decision, lots, sym_spec)
                    if _recheck is not None:
                        return _recheck

                res = self.mt5_client.place_pending_order(

                    symbol=decision.symbol,

                    order_type=limit_dir,

                    price=decision.entry_price,

                    volume=lots,

                    sl_price=decision.stop_loss,

                    tp_price=decision.take_profit,

                    comment=comment,

                    expiration_sec=order_ttl_sec

                )

            else:

                # Limit order was too close/invalid: route to market order re-anchored to live market price

                ref_mkt_entry = ask_price if decision.bias == "BUY" and valid_ask else (bid_price if decision.bias == "SELL" and valid_bid else cur_price)

                ref_mkt_entry = self._quantize_price(ref_mkt_entry, tick_sz, digits)

                decision.entry_price = ref_mkt_entry

                if decision.bias == "BUY":

                    decision.stop_loss = self._quantize_price(ref_mkt_entry - executable_sl_dist, tick_sz, digits)

                    if executable_tp_dist > 0:

                        decision.take_profit = self._quantize_price(ref_mkt_entry + executable_tp_dist, tick_sz, digits)

                else:

                    decision.stop_loss = self._quantize_price(ref_mkt_entry + executable_sl_dist, tick_sz, digits)

                    if executable_tp_dist > 0:

                        decision.take_profit = self._quantize_price(ref_mkt_entry - executable_tp_dist, tick_sz, digits)

                decision.order_type = "MARKET"
                if (
                    _orig_is_limit
                    or abs(round(float(decision.stop_loss or 0.0), 8) - _orig_sl) > tick_sz
                    or abs(round(float(decision.take_profit or 0.0), 8) - _orig_tp) > tick_sz
                    or float(lots) != _orig_lots
                ):
                    _recheck = self._pre_send_verify(decision, lots, sym_spec)
                    if _recheck is not None:
                        return _recheck

                res = self.mt5_client.send_market_order(

                    symbol=decision.symbol,

                    order_type=decision.bias,

                    volume=lots,

                    sl_price=decision.stop_loss,

                    tp_price=decision.take_profit,

                    comment=comment,

                    reference_price=decision.entry_price

                )

        else:

            # Standard Market order: re-anchor to live market price if observed

            ref_mkt_entry = ask_price if decision.bias == "BUY" and valid_ask else (bid_price if decision.bias == "SELL" and valid_bid else decision.entry_price)

            ref_mkt_entry = self._quantize_price(ref_mkt_entry, tick_sz, digits)

            decision.entry_price = ref_mkt_entry

            if decision.bias == "BUY":

                decision.stop_loss = self._quantize_price(ref_mkt_entry - executable_sl_dist, tick_sz, digits)

                if executable_tp_dist > 0:

                    decision.take_profit = self._quantize_price(ref_mkt_entry + executable_tp_dist, tick_sz, digits)

            else:

                decision.stop_loss = self._quantize_price(ref_mkt_entry + executable_sl_dist, tick_sz, digits)

                if executable_tp_dist > 0:

                    decision.take_profit = self._quantize_price(ref_mkt_entry - executable_tp_dist, tick_sz, digits)

            decision.order_type = "MARKET"
            if (
                _orig_is_limit
                or abs(round(float(decision.stop_loss or 0.0), 8) - _orig_sl) > tick_sz
                or abs(round(float(decision.take_profit or 0.0), 8) - _orig_tp) > tick_sz
                or float(lots) != _orig_lots
            ):
                _recheck = self._pre_send_verify(decision, lots, sym_spec)
                if _recheck is not None:
                    return _recheck

            res = self.mt5_client.send_market_order(

                symbol=decision.symbol,

                order_type=decision.bias,

                volume=lots,

                sl_price=decision.stop_loss,

                tp_price=decision.take_profit,

                comment=comment,

                reference_price=decision.entry_price

            )



        _order_timer.stop()

        _order_status = self._classify_broker_response(res)

        if res is not None and isinstance(res, dict):

            res["classified_status"] = _order_status



        ORDERS_SUBMITTED.inc(mode=self._execution_mode(), status=_order_status)

        log_event(

            logger,

            logging.WARNING if _order_status not in ("FILLED", "ACCEPTED", "POSITION_CONFIRMED") else logging.INFO,

            "order_dispatched",

            f"{decision.symbol}: {_order_status} (setup_id={setup_id})",

            symbol=decision.symbol,

            action=decision.bias,

            status=_order_status,

            route="pending" if use_limit else "market",

            volume=lots,

            duration_ms=_order_timer.elapsed_ms,

            setup_id=setup_id,

        )



        if _order_status == "UNKNOWN":

            logger.error(

                f"🚨 UNKNOWN broker execution state for setup_id={setup_id} {decision.symbol}. "

                f"Broker response: {res}. Risk reservation held. Reconcile with MT5 positions/deals before any duplicate dispatch."

            )



        # §2: Re-anchor SL/TP to actual fill price if slippage occurred & validate post-fill risk

        is_fill = bool(res) and (res.get("status") in ("FILLED", "PARTIAL") or _order_status in ("FILLED", "PARTIAL"))

        is_placed = res and (res.get("status") == "PLACED" or _order_status == "ACCEPTED")



        if is_fill:

            ticket = res.get("ticket")

            # modify_position needs the POSITION ticket, not the order ticket.
            position_ticket = res.get("position_id") or ticket

            # `or`: a 0.0 price would re-anchor a BUY stop below zero, which MT5 reads as "no stop".
            fill_price = float(res.get("price") or decision.entry_price)

            sl_dist = getattr(decision, "sl_distance", 0.0)

            tp_dist = getattr(decision, "tp_distance", 0.0)



            if ticket and sl_dist > 0 and abs(fill_price - decision.entry_price) > 1e-5:

                if decision.bias == "BUY":

                    actual_sl = fill_price - sl_dist

                    actual_tp = (fill_price + tp_dist) if tp_dist > 0 else decision.take_profit

                else:

                    actual_sl = fill_price + sl_dist

                    actual_tp = (fill_price - tp_dist) if tp_dist > 0 else decision.take_profit



                actual_rr = round(tp_dist / (sl_dist + 1e-9), 2)

                logger.info(

                    f"⚓ RE-ANCHORING SL/TP to real fill: Ticket=#{ticket} Fill={fill_price} "

                    f"(planned {decision.entry_price}) -> Real SL={actual_sl:.4f}, TP={actual_tp:.4f} (R:R={actual_rr})"

                )

                mod_res = self.mt5_client.modify_position(ticket=position_ticket, sl=actual_sl, tp=actual_tp)

                if mod_res and mod_res.get("status") == "MODIFIED":

                    res["sl"] = actual_sl

                    res["tp"] = actual_tp

                    res["real_fill_anchored"] = True

                else:
                    # A failed re-anchor leaves the position at the PLANNED stop
                    # (possibly the pre-send clamped one) while the journal
                    # believes the new level. That must not be swallowed: log it,
                    # flag it for the position monitor, and alert.
                    logger.error(
                        f"🚨 SL/TP RE-ANCHOR FAILED for ticket #{position_ticket} "
                        f"(order #{ticket}): {mod_res}. The live stop may not match the journal."
                    )
                    res["sl_reanchor_failed"] = True
                    try:
                        from jarvis.observability.alerting import AlertSeverity, dispatch_alert
                        dispatch_alert(
                            title="SL/TP Re-anchor Failed",
                            message=f"Position #{position_ticket} ({decision.symbol}) kept its pre-fill stop after a failed modify.",
                            severity=AlertSeverity.CRITICAL,
                            source="ExecutionEngine",
                            details={"ticket": position_ticket, "order": ticket, "response": str(mod_res)},
                            event_key=f"reanchor_failed_{position_ticket}",
                            debounce_seconds=60.0,
                        )
                    except Exception:
                        pass



            # ── Post-Fill Monetary Risk Audit (LOG ONLY) ──────────────────

            # IMPORTANT: This block no longer tightens the SL.  The old code

            # crushed structural stops (e.g. 35-pt Gold) down to $13–$15 of

            # monetary risk, placing the SL inside sub-session noise.  Forensic

            # analysis of 465 trades showed 92.5% exiting by SL hit, with 269

            # trades lasting < 5 minutes (–$884).  The position sizer already

            # approved this trade at the given lot size; if the monetary risk is

            # too large, the correct place to reject is BEFORE dispatch — not

            # after fill by destroying the structural stop.

            if ticket:

                tick_val = float(sym_spec.get("trade_tick_value", 1.0) or 1.0)

                tick_sz = float(sym_spec.get("trade_tick_size", point) or point)

                dollar_per_unit = tick_val / max(tick_sz, 1e-9)

                actual_sl_final = float(res.get("sl", decision.stop_loss))

                realized_risk_usd = abs(fill_price - actual_sl_final) * dollar_per_unit * lots

                

                account_equity = self.state_manager.account.equity if self.state_manager.account else 10000.0

                from jarvis.config.settings import SETTINGS

                base_target = account_equity * (SETTINGS.risk.max_risk_per_trade_pct / 100.0)

                is_gold_trade = any(k in str(decision.symbol).upper() for k in ["XAU", "GOLD"])

                micro_floor = 28.0 if is_gold_trade else 15.0

                target_risk_usd = max(base_target, micro_floor) if account_equity < 2500.0 else base_target

                

                if realized_risk_usd > target_risk_usd * 1.10:

                    logger.warning(

                        f"⚠️ POST-FILL RISK NOTE on #{ticket}: Realized risk ${realized_risk_usd:.2f} > target ${target_risk_usd:.2f} "

                        f"(Lots: {lots}, Stop Dist: {abs(fill_price - actual_sl_final):.5f}). "

                        f"Structural SL preserved — position sizer approved this geometry."

                    )



        if is_fill or is_placed:

            ticket = (res or {}).get("ticket")

            fill_price = float((res or {}).get("price", decision.entry_price))

            try:

                import json

                from jarvis.data.database import TRADE_DB

                

                # Extract rich feature vector from MarketContext and DecisionObject

                ctx = getattr(decision, "context", None)

                if not ctx and hasattr(self.state_manager, "get_market_context"):

                    ctx = self.state_manager.get_market_context(decision.symbol)

                if not ctx and hasattr(self.state_manager, "market_contexts") and isinstance(self.state_manager.market_contexts, dict):

                    ctx = self.state_manager.market_contexts.get(decision.symbol)



                session_name = ctx.session.current_session if ctx and ctx.session else "UNKNOWN"

                is_prime = ctx.session.is_prime_session if ctx and ctx.session else True

                adx_val = float(ctx.momentum.adx) if ctx and ctx.momentum else 0.0

                plus_di = float(ctx.momentum.plus_di) if ctx and ctx.momentum else 0.0

                minus_di = float(ctx.momentum.minus_di) if ctx and ctx.momentum else 0.0

                # Reporting only: prefer the real per-bar spread the feed

                # measured (points→pips) over the registry constant, so trade

                # analytics record what was actually quoted. `getattr` keeps a

                # context built before this field existed working. No decision

                # reads this value.

                _live_spread = getattr(ctx, "live_spread_pips", None) if ctx else None

                spread_pips = (

                    float(_live_spread)

                    if _live_spread is not None

                    else (float(ctx.volatility.current_spread_pips) if ctx and ctx.volatility else 0.0)

                )

                mtf_str = json.dumps(ctx.mtf_alignment) if ctx and ctx.mtf_alignment else ""

                threats_json = json.dumps(decision.risk_factors or [])

                real_ai_score = getattr(decision, "ai_score", 0.0) or 0.0

                if real_ai_score <= 0.0:

                    real_ai_score = decision.model_confidence * 100.0

                features_json = json.dumps({

                    "strategy": decision.strategy,

                    "adversarial_penalty": decision.adversarial_penalty,

                    "expected_value": decision.expected_value,

                    "rr_ratio": decision.risk_reward_ratio,

                    "model_confidence": decision.model_confidence,

                    "ai_score": round(real_ai_score, 1),

                    "setup_id": setup_id

                })



                TRADE_DB.log_trade(

                    ticket=ticket,

                    symbol=decision.symbol,

                    action=decision.bias,

                    entry=fill_price,

                    sl=res.get("sl", decision.stop_loss),

                    tp=res.get("tp", decision.take_profit),

                    volume=float(res.get("volume") or lots),  # a partial fill journals what was filled

                    score=round(real_ai_score, 1),

                    regime=decision.regime.primary_regime.value if decision.regime else "UNKNOWN",

                    ev=decision.expected_value,

                    executor="BOT (AI)",

                    session_name=session_name,

                    is_prime_session=is_prime,

                    adx=adx_val,

                    plus_di=plus_di,

                    minus_di=minus_di,

                    spread_pips=spread_pips,

                    mtf_alignment=mtf_str,

                    threats_json=threats_json,

                    features_json=features_json,

                    # D2: the position id, not the order ticket, is what the exit

                    # deal will be keyed on. Without it the row can never close.

                    position_id=res.get("position_id"),
                    # Execution quality: asked vs filled, spread right after the fill, latency.
                    **self._execution_quality(decision, res, use_limit, bid_price, ask_price, _order_timer),

                    # D1: say where the fill price came from, so a statistic over

                    # this table can separate real money from simulated.

                    origin=self._price_origin(res),

                    # D1 (completed): and say whether it WAS real money. These

                    # are different questions -- a live fill whose client had

                    # lost the terminal is origin='synthetic' but

                    # execution_mode='live', and that row used to be

                    # unclassifiable.

                    execution_mode=self._execution_mode(res),
                    account_login=getattr(getattr(self.state_manager, "account", None), "login", None),
                    server=getattr(getattr(self.state_manager, "account", None), "server", None),
                    strategy=getattr(decision, "strategy", None),
                    trade_style=getattr(decision, "trade_style", None),
                    planned_rr=getattr(decision, "risk_reward_ratio", None),

                )

            except Exception as e:

                logger.error(f"Failed to log trade to DB: {e}")



        return res

