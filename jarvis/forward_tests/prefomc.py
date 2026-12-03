"""SHADOW-ONLY forward journal: long US500 for the 24 h before each scheduled FOMC statement (T1 of
reports/ROUND3_PREREG_2026-12-03.md; Lucca & Moench 2015).

The rule FAILED its gate (reports/ROUND3_RESULTS_2026-12-03.md: t 1.95 on 62 trades, holdout -2.25%), so this
module has no order code at all: it only books what the rule would have done at the live ask/bid, to
data/forward_tests/prefomc_shadow.jsonl, about 8 rows a year. Operator decision 2026-12-03 ("shadow only").

Entry: the first fresh tick in [statement - 24 h, statement - 24 h + 30 min). Exit: the first fresh tick at or
after statement - 15 min. An entry window missed (engine down, market shut) skips that meeting.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from jarvis.forward_tests.index_dipbuy import rollovers, swap_frac

logger = logging.getLogger("JARVIS_ForwardTest")

TAG = "FT_FOMC"
SYMBOL = "US500Cash#"
ENTRY_BEFORE, ENTRY_WINDOW, EXIT_BEFORE = timedelta(hours=24), timedelta(minutes=30), timedelta(minutes=15)
UNSCHEDULED = {"2020-03-03", "2020-03-15"}
CHECK_SEC = 30.0
FRESH_TICK_S = 120.0
_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_DIR = os.path.join(_REPO, "data", "forward_tests")
NEWS = os.path.join(_REPO, "data", "news_history_usd.json")


def statements(path: str = NEWS) -> List[datetime]:
    """Scheduled FOMC statement times (UTC), oldest first; [] if the calendar is unreadable."""
    try:
        with open(path, encoding="utf-8") as f:
            ev = json.load(f)["events"]
    except (OSError, ValueError, KeyError):
        return []
    return sorted(datetime.fromisoformat(e["utc_iso"]) for e in ev
                  if e.get("event") == "FOMC" and e["utc_iso"][:10] not in UNSCHEDULED)


def action(now: datetime, sts: List[datetime], open_event: Optional[str], last_event: Optional[str]
           ) -> Optional[Tuple[str, datetime]]:
    """("BUY", statement) inside its entry window, ("EXIT", statement) once the open trade's exit time has come."""
    if open_event:
        st = datetime.fromisoformat(open_event)
        return ("EXIT", st) if now >= st - EXIT_BEFORE else None
    for st in sts:
        if st - ENTRY_BEFORE <= now < st - ENTRY_BEFORE + ENTRY_WINDOW and st.isoformat() != last_event:
            return ("BUY", st)
    return None


class PreFomcShadow:
    def __init__(self, orchestrator, state_dir: str = STATE_DIR):
        self.orch = orchestrator
        self.state_path = os.path.join(state_dir, "prefomc_state.json")
        self.journal_path = os.path.join(state_dir, "prefomc_shadow.jsonl")
        self.statements = statements()
        self._last_check = 0.0
        try:
            with open(self.state_path, encoding="utf-8") as f:
                self.state = json.load(f)
        except (OSError, ValueError):
            self.state = {"open": None, "last_event": None}

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=1)
        os.replace(tmp, self.state_path)

    def _symbol_info(self):
        try:
            import MetaTrader5 as mt5
            return mt5.symbol_info(SYMBOL)
        except Exception:  # noqa: BLE001
            return None

    def step(self) -> None:
        """Every CHECK_SEC: open or close the shadow trade on a fresh tick. Sends no orders. Never raises."""
        try:
            from jarvis.forward_tests.research_leads import forward_test_enabled
            if not forward_test_enabled(self.orch) or time.time() - self._last_check < CHECK_SEC:
                return
            self._last_check = time.time()
            now = datetime.now(timezone.utc)
            o = self.state.get("open")
            act = action(now, self.statements, o and o["event_utc"], self.state.get("last_event"))
            if act is None:
                return
            tick = self.orch.mt5_client.get_tick(SYMBOL)
            if not isinstance(tick, dict) or float(tick.get("age_s", 1e9)) > FRESH_TICK_S:
                return                                                   # market shut: wait for a quote
            if act[0] == "BUY":
                ev = act[1].isoformat()
                self.state.update(open={"event_utc": ev, "entry_utc": now.isoformat(), "entry_ask": float(tick["ask"])},
                                  last_event=ev)
                logger.info("%s shadow opened before the %s statement at %.2f", TAG, ev, float(tick["ask"]))
            else:
                row = self._row(o, float(tick["bid"]), now)
                os.makedirs(os.path.dirname(self.journal_path), exist_ok=True)
                with open(self.journal_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
                self.state["open"] = None
                logger.info("%s shadow closed: %s", TAG, row)
            self._save()
        except Exception as e:  # noqa: BLE001
            logger.warning("Forward test %s step failed: %s", TAG, e)

    def _row(self, o: Dict[str, Any], bid: float, now: datetime) -> Dict[str, Any]:
        info = self._symbol_info()
        nights = rollovers(datetime.fromisoformat(o["entry_utc"]), now, int(getattr(info, "swap_rollover3days", 5)))
        sw = swap_frac(o["entry_ask"], float(getattr(info, "swap_long", 0.0)), int(getattr(info, "swap_mode", 1)),
                       float(getattr(info, "point", 0.01)), float(getattr(info, "trade_contract_size", 1.0))) if info else 0.0
        gross = bid / o["entry_ask"] - 1.0                               # the spread is inside ask -> bid
        return {"symbol": SYMBOL, "event_utc": o["event_utc"], "entry_utc": o["entry_utc"], "exit_utc": now.isoformat(),
                "entry_ask": o["entry_ask"], "exit_bid": bid, "gross_pct": round(gross * 100, 4), "nights": nights,
                "net_pct": round((gross + nights * sw) * 100, 4)}


def build(orchestrator) -> List[PreFomcShadow]:
    return [PreFomcShadow(orchestrator)]
