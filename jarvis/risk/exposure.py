"""
HM Algo 2.0 — Adaptive Portfolio Exposure & Margin Management Engine.
Enforces soft/hard same-symbol position limits, currency directional concentration,
and total portfolio monetary risk budget.
"""
from typing import List, Dict, Any
from jarvis.data.schemas import PositionSnapshot, AccountSnapshot
from jarvis.data.symbol_registry import resolve as resolve_symbol

BASE_MAX_TRADES_PER_SYMBOL = 1        # Soft limit: Standard baseline
AI_ADAPTIVE_MAX_TRADES_PER_SYMBOL = 2 # Adaptive limit: Allowed if all 15 conditions pass
HARD_MAX_TRADES_PER_SYMBOL = 2        # Hard ceiling: Never exceeded under any circumstances
RESERVED_SYMBOL = "XAUUSD"            # one concurrent slot is always held for gold (user directive 2026-11-26)
MAX_PORTFOLIO_RISK_PCT = 2.5          # Hard ceiling for total combined open monetary risk


# Used margin may not exceed this share of equity, counting the order being placed.
MAX_MARGIN_UTILIZATION_PCT = 40.0


def is_forward_test(item: Any) -> bool:
    """True for a forward-test ("FT_") position or pending order (object or MT5 dict)."""
    c = item.get("comment") if isinstance(item, dict) else getattr(item, "comment", "")
    return str(c or "").startswith("FT_")


class ExposureManager:
    def __init__(
        self,
        max_open_positions: int = 3,
        max_symbol_positions: int = 2,
        max_margin_utilization_pct: float = MAX_MARGIN_UTILIZATION_PCT,
        max_notional_exposure_pct: float = 200.0,
        max_portfolio_risk_pct: float = 2.5
    ):
        self.max_open_positions = max_open_positions
        self.base_max_symbol_positions = BASE_MAX_TRADES_PER_SYMBOL
        # risk.max_symbol_positions was loaded and never enforced; it may tighten the hard ceiling.
        self.hard_max_symbol_positions = min(HARD_MAX_TRADES_PER_SYMBOL, max(1, int(max_symbol_positions)))
        self.max_symbol_positions = max_symbol_positions
        self.max_margin_utilization_pct = max_margin_utilization_pct
        self.max_notional_exposure_pct = max_notional_exposure_pct
        self.max_portfolio_risk_pct = max_portfolio_risk_pct

    def calculate_portfolio_monetary_risk(
        self,
        positions: List[PositionSnapshot],
        account: AccountSnapshot
    ) -> float:
        """
        Calculates total monetary stop-loss risk ($) across all active positions.
        Properly handles quote currency conversions (e.g. JPY pairs) using get_dollar_risk_per_price_unit.
        """
        from jarvis.data.symbol_registry import get_dollar_risk_per_price_unit
        total_risk_usd = 0.0
        for pos in positions:
            dollar_per_unit = get_dollar_risk_per_price_unit(pos.symbol)

            open_price = float(pos.open_price or 1.0)
            sl_price = float(pos.sl or 0.0)
            side = str(getattr(pos, "side", getattr(pos, "type", "BUY")) or "BUY").upper()

            if sl_price > 0:
                # Downside capital risk: if SL is trailed into profit or at breakeven, downside risk is $0.00
                if side in ("BUY", "LONG", "0"):
                    risk_dist = max(0.0, open_price - sl_price)
                else:
                    risk_dist = max(0.0, sl_price - open_price)
            else:
                # Conservative fallback: 1.5% of open price if SL not set
                risk_dist = open_price * 0.015

            pos_risk_usd = float(pos.volume) * dollar_per_unit * risk_dist
            total_risk_usd += pos_risk_usd

        return round(total_risk_usd, 2)

    def _reserved_symbol_affordable(self, equity: float) -> bool:
        """False when AUTO's last look at the reserved symbol found its minimum lot over the min-lot
        ceiling at this equity (auto_style records that for a day)."""
        import time
        from jarvis.intelligence.auto_style import _UNAFFORDABLE, UNAFFORDABLE_TTL_S
        now = time.time()
        return not any(self.resolve_canonical(s) == RESERVED_SYMBOL and now - at < UNAFFORDABLE_TTL_S
                       and equity <= eq + 1e-9 for (s, _st), (eq, at) in list(_UNAFFORDABLE.items()))

    def resolve_canonical(self, symbol: str) -> str:
        try:
            return resolve_symbol(symbol).canonical
        except Exception:
            return symbol

    def get_active_risk_positions_for_symbol(self, symbol: str, open_positions: list) -> int:
        """
        Count active risk positions for symbol, ignoring risk-free runners where
        SL is locked at or beyond break-even.
        """
        target_canon = self.resolve_canonical(symbol)
        sym_positions = [
            p for p in open_positions
            if self.resolve_canonical(getattr(p, "symbol", "")) == target_canon and not is_forward_test(p)
        ]

        at_risk_count = 0
        for p in sym_positions:
            side = getattr(p, "side", getattr(p, "type", "BUY"))
            is_buy = str(side).upper() in ("BUY", "LONG", "0")
            sl = float(getattr(p, "sl", 0.0) or 0.0)
            open_p = float(getattr(p, "open_price", getattr(p, "entry_price", 0.0)) or 0.0)
            status = str(getattr(p, "milestone_status", "") or "")
            if status in ("TP1_HIT_BE_LOCKED", "BE_LOCKED", "RUNNER_TRAILING", "TP2_HIT_PROFIT_LOCKED", "TP3_RUNNER_TRAILING"):
                continue  # Risk-free runner
            if is_buy and sl > 0 and open_p > 0 and sl >= (open_p - 1e-5):
                continue  # Risk-free runner; allow fresh pullback entry
            if (not is_buy) and sl > 0 and open_p > 0 and sl <= (open_p + 1e-5):
                continue  # Risk-free runner; allow fresh pullback entry
            at_risk_count += 1
        return at_risk_count

    def check_currency_directional_exposure(
        self,
        target_symbol: str,
        target_bias: str,
        positions: List[PositionSnapshot],
        max_same_currency_direction: int = 3,
        max_same_group_direction: int = 1,
    ) -> Dict[str, Any]:
        """
        Calculates net directional currency exposure (e.g. USD Short across EURUSD, GBPUSD, AUDUSD),
        and counts each correlated group (metals, crypto, equity indices) as ONE bet per direction:
        gold+silver, BTC+ETH+SOL and the four cash indices move together, so a second same-way
        position in a group doubles one risk rather than diversifying it.
        """
        # Map common symbols to currency exposures (Base, Quote)
        currency_map = {
            "EURUSD": ("EUR", "USD"),
            "GBPUSD": ("GBP", "USD"),
            "AUDUSD": ("AUD", "USD"),
            "NZDUSD": ("NZD", "USD"),
            "USDJPY": ("USD", "JPY"),
            "USDCHF": ("USD", "CHF"),
            "USDCAD": ("USD", "CAD"),
            "XAUUSD": ("XAU", "USD"),
            "BTCUSD": ("BTC", "USD"),
            "XAGUSD": ("XAG", "USD"),
            "ETHUSD": ("ETH", "USD"),
            "SOLUSD": ("SOL", "USD"),
            "US30": ("US30", "USD"),
            "NAS100": ("NAS100", "USD"),
            "GER40": ("GER40", "EUR"),
            "UK100": ("UK100", "GBP"),
        }

        # Net directional tallies: currency -> count (positive = Long, negative = Short)
        net_dir: Dict[str, int] = {}
        group_of = {"XAUUSD": "METALS", "XAGUSD": "METALS",
                    "BTCUSD": "CRYPTO", "ETHUSD": "CRYPTO", "SOLUSD": "CRYPTO",
                    "US30": "EQ_BETA", "NAS100": "EQ_BETA", "GER40": "EQ_BETA", "UK100": "EQ_BETA"}
        group_dir: Dict[str, int] = {}

        def _add_exposure(sym: str, bias: str, grouped: bool = True):
            canon = resolve_symbol(sym).canonical
            if canon in currency_map:
                base, quote = currency_map[canon]
                if bias.upper() in ("BUY", "LONG", "0"):
                    net_dir[base] = net_dir.get(base, 0) + 1
                    net_dir[quote] = net_dir.get(quote, 0) - 1
                else:
                    net_dir[base] = net_dir.get(base, 0) - 1
                    net_dir[quote] = net_dir.get(quote, 0) + 1
            if grouped and canon in group_of:
                g = group_of[canon]
                group_dir[g] = group_dir.get(g, 0) + (1 if bias.upper() in ("BUY", "LONG", "0") else -1)

        for p in positions:
            if is_forward_test(p):  # FT_ research positions are not engine exposure (ADAPTIVE_GATE_12)
                continue
            p_bias = getattr(p, "side", getattr(p, "type", "BUY"))
            # A runner whose stop is at breakeven or better carries no risk: it does not use up
            # its group's one bet (same rule as get_active_risk_positions_for_symbol).
            _sl, _op = float(getattr(p, "sl", 0) or 0), float(getattr(p, "open_price", 0) or 0)
            _buy = str(p_bias).upper() in ("BUY", "LONG", "0")
            _risk_free = _sl > 0 and _op > 0 and ((_buy and _sl >= _op - 1e-5) or (not _buy and _sl <= _op + 1e-5))
            _add_exposure(p.symbol, p_bias, grouped=not _risk_free)

        # Hypothetically add target
        _add_exposure(target_symbol, target_bias)

        breaches = []
        for curr, count in net_dir.items():
            if abs(count) > max_same_currency_direction:
                dir_label = "LONG" if count > 0 else "SHORT"
                breaches.append(f"Excessive currency concentration: {abs(count)} concurrent {dir_label} {curr} positions (max {max_same_currency_direction}).")
        for grp, count in group_dir.items():
            if abs(count) > max_same_group_direction:
                dir_label = "LONG" if count > 0 else "SHORT"
                breaches.append(f"Correlated group concentration: {abs(count)} concurrent {dir_label} {grp} positions "
                                f"(max {max_same_group_direction}; the group is one bet).")

        return {
            "passed": len(breaches) == 0,
            "net_exposures": net_dir,
            "group_exposures": group_dir,
            "breaches": breaches
        }

    def check_exposure(
        self,
        symbol: str,
        positions: List[PositionSnapshot],
        account: AccountSnapshot,
        is_second_trade_approved: bool = False,
        incoming_risk_usd: float = 0.0,
        pending_risk_usd: float = 0.0,
        trade_style: str = "",
    ) -> Dict[str, Any]:
        breaches = []
        target_canon = resolve_symbol(symbol).canonical

        # 1. Total Concurrent Positions Limit (with Risk-Free Breakeven Exemption)
        # Positions that have reached Breakeven or locked in profit carry $0 capital risk.
        active_risk_positions = []
        # Forward-test ("FT_") positions run their own pre-registered book; they must not
        # use up the main engine's slots (2026-11-18: 4 FT trades filled all 4).
        main_positions = [p for p in positions if not is_forward_test(p)]
        for p in main_positions:
            side = str(getattr(p, "side", getattr(p, "type", "")) or "").upper()
            sl = float(getattr(p, "sl", 0.0) or 0.0)
            entry = float(getattr(p, "entry_price", getattr(p, "open_price", 0.0)) or 0.0)
            status = str(getattr(p, "milestone_status", "") or "")
            is_derisked = False
            if status in ("TP1_HIT_BE_LOCKED", "BE_LOCKED", "RUNNER_TRAILING", "TP2_HIT_PROFIT_LOCKED", "TP3_RUNNER_TRAILING"):
                is_derisked = True
            elif sl > 0 and entry > 0:
                if side in ("BUY", "LONG", "0") and sl >= (entry - 1e-5):
                    is_derisked = True
                elif side in ("SELL", "SHORT", "1") and sl <= (entry + 1e-5):
                    is_derisked = True
            if not is_derisked:
                active_risk_positions.append(p)

        # The operator's settings are the limits. The account tiers used to raise them (10-12% open
        # risk and 4 positions under $500); a tier may now only tighten: 2 positions under $250.
        effective_max_open_positions = self.max_open_positions
        effective_portfolio_risk_cap = self.max_portfolio_risk_pct
        equity = float(account.equity) if account and account.equity > 0 else 0.0
        if 0 < equity < 250.0:
            effective_max_open_positions = min(self.max_open_positions, 2)

        max_total_ceiling = effective_max_open_positions + 2
        # Hold one slot for gold so a gold entry is never crowded out; once gold holds it, it is used.
        # Not while the account cannot place gold at all: that slot only blocked the other symbols.
        reserve_note = ""
        if target_canon != RESERVED_SYMBOL and self._reserved_symbol_affordable(equity) and not any(
                self.resolve_canonical(p.symbol) == RESERVED_SYMBOL for p in main_positions):
            effective_max_open_positions = max(1, effective_max_open_positions - 1)
            max_total_ceiling = max(1, max_total_ceiling - 1)
            reserve_note = f"; 1 slot reserved for {RESERVED_SYMBOL}"
        if len(active_risk_positions) >= effective_max_open_positions or len(main_positions) >= max_total_ceiling:
            breaches.append(f"Max Concurrent Positions reached ({len(active_risk_positions)} active risk / {len(main_positions)} total >= {effective_max_open_positions} allowed{reserve_note}).")

        # 2. Per-Symbol Exposure (Soft Limit = 1, Hard Limit = 2)
        # FT positions keep their own book: they count in portfolio risk, not in symbol slots.
        sym_positions = [p for p in main_positions if self.resolve_canonical(p.symbol) == target_canon]
        symbol_count = len(sym_positions)
        at_risk_sym_count = self.get_active_risk_positions_for_symbol(symbol, positions)
        sym_has_derisked = at_risk_sym_count < symbol_count

        if symbol_count >= self.hard_max_symbol_positions:
            breaches.append(f"Hard Max Exposure for symbol {symbol} reached ({symbol_count} >= {self.hard_max_symbol_positions}).")
        elif at_risk_sym_count >= self.base_max_symbol_positions and not (is_second_trade_approved or sym_has_derisked):
            breaches.append(f"Base Exposure limit for symbol {symbol} reached ({at_risk_sym_count} active risk positions >= {self.base_max_symbol_positions}). Requires Adaptive Second-Trade Approval.")

        # 3. Portfolio Monetary Risk Budget
        # Resting orders are open risk: they can fill without another check.
        open_risk_usd = self.calculate_portfolio_monetary_risk(positions, account) + pending_risk_usd
        total_risk_usd = open_risk_usd + incoming_risk_usd
        if account and account.equity > 0:
            total_risk_pct = (total_risk_usd / account.equity) * 100.0
            # A broker-minimum lot can exceed the portfolio budget on a small account. It may then
            # use its symbol's min-lot ceiling, but only as the single position at risk.
            if open_risk_usd <= 0:
                from jarvis.risk.account_tier import min_lot_risk_cap
                effective_portfolio_risk_cap = max(effective_portfolio_risk_cap, min_lot_risk_cap(account.equity, symbol, trade_style)[1])
            max_acceptable_dollar_risk = (effective_portfolio_risk_cap / 100.0) * account.equity

            if total_risk_pct > effective_portfolio_risk_cap + 1e-9:
                breaches.append(f"Portfolio Risk Budget exceeded ({total_risk_pct:.2f}% / ${total_risk_usd:.2f} > {effective_portfolio_risk_cap:.1f}% / ${max_acceptable_dollar_risk:.2f} max portfolio risk).")

        # 4. Margin Utilization & Notional Exposure
        exposure_pct = 0.0
        if account and account.equity > 0:
            margin_pct = (account.margin / account.equity) * 100.0
            if margin_pct >= self.max_margin_utilization_pct:
                breaches.append(f"High Margin Utilization ({margin_pct:.1f}% >= {self.max_margin_utilization_pct:.1f}%).")

            # Notional exposure calculation
            long_notional = 0.0
            short_notional = 0.0
            for pos in positions:
                spec = resolve_symbol(pos.symbol)
                contract_size = getattr(pos, 'contract_size', spec.contract_size) or 100000.0
                current_price = getattr(pos, 'current_price', getattr(pos, 'entry_price', 1.0))

                # Currency conversion to USD
                if spec.canonical.startswith("USD") and not spec.canonical.endswith("USD"):
                    pos_notional = pos.volume * contract_size
                elif spec.canonical.endswith("USD"):
                    pos_notional = pos.volume * contract_size * current_price
                elif "JPY" in spec.canonical:
                    usdjpy_rate = 150.0
                    if account and hasattr(account, "rates") and isinstance(account.rates, dict) and "USDJPY" in account.rates:
                        usdjpy_rate = float(account.rates["USDJPY"])
                    pos_notional = (pos.volume * contract_size * current_price) / max(usdjpy_rate, 1.0)
                else:
                    pos_notional = pos.volume * contract_size * current_price
                if str(getattr(pos, 'side', getattr(pos, 'type', '')) or '').upper() in ('BUY', 'LONG', '0'):
                    long_notional += pos_notional
                else:
                    short_notional += pos_notional

            notional = long_notional + short_notional
            exposure_pct = (notional / account.equity) * 100.0

            # Adaptive notional exposure ceiling based on account tier:
            # Micro-accounts ($50-$2500) trading retail 0.01 micro-lots need adequate leverage allowance
            # (e.g. 0.01 lot XAUUSD @ 4150 is $4,150 notional = 876% on a $473 account).
            # True stop-loss monetary risk is independently capped by calculate_portfolio_monetary_risk and max_portfolio_risk_pct.
            if account.equity < 500.0:
                effective_notional_cap = max(self.max_notional_exposure_pct, 5000.0)
            elif account.equity < 1000.0:
                effective_notional_cap = max(self.max_notional_exposure_pct, 3500.0)
            elif account.equity < 2500.0:
                effective_notional_cap = max(self.max_notional_exposure_pct, 2000.0)
            else:
                effective_notional_cap = self.max_notional_exposure_pct

            if exposure_pct >= effective_notional_cap:
                breaches.append(f"Max Notional Exposure reached ({exposure_pct:.1f}% >= {effective_notional_cap:.1f}%).")

        return {
            "passed": len(breaches) == 0,
            "open_positions": len(positions),
            "symbol_count": symbol_count,
            "open_risk_usd": open_risk_usd,
            "breaches": breaches,
            "exposure_pct": exposure_pct if account and account.equity > 0 else 0.0
        }

ExposureEngine = ExposureManager
