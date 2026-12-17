"""Per-module run modes, kill switch and shadow evidence for the forward-test strategy modules.

Mode (forward_tests.modes[<module>], else the legacy switches):
    off     the module does not run
    shadow  the shadow journal runs; no orders
    real    shadow + real orders (through gated_forward_entry, max_real_positions, the risk gates)
    auto    shadow until the Phase D allocator exists (reports/STYLE_REDESIGN_PREREG_2026-12-02.md)

Kill switch: a module whose shadow journal shows a losing streak or a drawdown 1.5x worse than its worst in
the 2011-2026 replay (tools/research, 2026-12-02) loses real mode until an operator resets it
(data/forward_tests/kill_switch.json). Its shadow keeps running so the evidence keeps accruing.

Evidence: a Wald SPRT on the shadow journal's net per trade, H0 mean 0 against H1 mean = the replay's mean,
sigma = the replay's sd (alpha 0.05, beta 0.20). It only reports; Phase D decides what to do with it.
"""
from __future__ import annotations

import json
import logging
import math
import os
from datetime import datetime, timezone
from itertools import accumulate
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("JARVIS_ForwardTest")

VALID_MODES = ("off", "shadow", "real", "auto")
# module -> (legacy on switch, legacy real switch or None)
MODULES: Dict[str, Tuple[str, Optional[str]]] = {
    "gold_asia": ("gold_asia", None),
    "index_ibs": ("index_ibs", "index_ibs_real"),
    "usdjpy_carry": ("usdjpy_carry", None),
    "index_dipbuy": ("index_dipbuy", "index_dipbuy_real"),
}
# From the 2011-2026 live-rule replay (tools/research; Phase B, 2026-12-02), net % per trade:
# worst losing streak, worst drawdown of the summed net %, mean, sd, trades.
REPLAY = {
    "gold_asia": {"streak": 10, "dd_pct": -12.87, "mean_pct": 0.0200, "sd_pct": 0.4286, "n": 3514},
    "usdjpy_carry": {"streak": 11, "dd_pct": -10.58, "mean_pct": 0.0385, "sd_pct": 0.5907, "n": 1124},
    "index_ibs": {"streak": 17, "dd_pct": -67.81, "mean_pct": 0.1506, "sd_pct": 1.6638, "n": 2646},
    "index_dipbuy": {"streak": 11, "dd_pct": -200.7, "mean_pct": 1.6914, "sd_pct": 5.7206, "n": 390},
}
KILL_FACTOR = 1.5
SPRT_A, SPRT_B = math.log(0.80 / 0.05), math.log(0.20 / 0.95)   # accept H1 above A, H0 below B
_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_DIR = os.path.join(_REPO, "data", "forward_tests")
KILL_FILE = "kill_switch.json"
# Shadow rows known to be wrong; never counted (gold 2026-12-01: closed 46 s after entry by a fixed bug).
EXCLUDED_ROWS = {("gold_asia", "2026-12-01T23:00:21.649785+00:00")}
_ENGINE = None   # the orchestrator, set by build_all(); its mode can change at runtime


def auto_live() -> bool:
    """Whether `auto` may send real orders: a validated allocator, or a demo engine (operator choice
    2026-12-04: the unvalidated allocator may practise on demo money, never on a live account)."""
    from jarvis.intelligence import allocator
    return allocator.VALIDATED or is_demo()


def is_demo() -> bool:
    """Whether this process is the engine running on the demo account (read live: the mode can change)."""
    return str(getattr(_ENGINE, "mode", "") or "").lower() == "demo"


def module_mode(module: str) -> str:
    from jarvis.config.settings import SETTINGS
    ft = SETTINGS.forward_tests
    m = (getattr(ft, "modes", None) or {}).get(module)
    if m in VALID_MODES:
        return m
    if m is not None:
        logger.warning("forward_tests.modes[%s]=%r is not one of %s; using the legacy switches", module, m, VALID_MODES)
    on, real = MODULES[module]
    if not bool(getattr(ft, on, False)):
        return "off"
    return "real" if real is None or bool(getattr(ft, real, True)) else "shadow"


def runs(module: str) -> bool:
    return module_mode(module) != "off"


def journal(module: str, state_dir: str = STATE_DIR) -> List[float]:
    """Net % per closed shadow trade, oldest first."""
    p = os.path.join(state_dir, f"{module}_shadow.jsonl")
    out: List[float] = []
    if not os.path.exists(p):
        return out
    with open(p, encoding="utf-8") as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if (module, row.get("entry_utc")) in EXCLUDED_ROWS or row.get("net_pct") is None:
                continue
            out.append(float(row["net_pct"]))
    return out


def kill_check(module: str, nets: List[float]) -> Optional[str]:
    """The reason this module's real mode must stop, or None."""
    ref = REPLAY[module]
    streak = run = 0
    cum = peak = dd = 0.0
    for x in nets:
        run = run + 1 if x <= 0 else 0
        streak = max(streak, run)
        cum += x
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
    limit = math.ceil(ref["streak"] * KILL_FACTOR)
    if streak >= limit:
        return f"losing streak {streak} >= {limit} (replay worst {ref['streak']})"
    if dd <= ref["dd_pct"] * KILL_FACTOR:
        return f"drawdown {dd:.2f}% <= {ref['dd_pct'] * KILL_FACTOR:.2f}% (replay worst {ref['dd_pct']}%)"
    return None


def sprt(module: str, nets: List[float]) -> Dict[str, Any]:
    ref = REPLAY[module]
    mu, sd = ref["mean_pct"], ref["sd_pct"]
    llr = sum((x * mu - mu * mu / 2.0) / (sd * sd) for x in nets)
    verdict = "edge" if llr >= SPRT_A else ("no_edge" if llr <= SPRT_B else "undecided")
    return {"llr": round(llr, 3), "accept_edge_at": round(SPRT_A, 3), "reject_edge_at": round(SPRT_B, 3),
            "verdict": verdict, "trades": len(nets)}


def _kill_state(state_dir: str) -> Dict[str, Any]:
    try:
        with open(os.path.join(state_dir, KILL_FILE), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def tripped(module: str, state_dir: str = STATE_DIR, latch: bool = True) -> Optional[str]:
    """Latched kill switch: once tripped it stays until the entry is removed from kill_switch.json.
    latch=False only reads it (a dashboard poll must not write state)."""
    st = _kill_state(state_dir)
    if module in st:
        return st[module].get("reason", "tripped")
    reason = kill_check(module, journal(module, state_dir))
    if reason and latch:
        st[module] = {"reason": reason, "tripped_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        os.makedirs(state_dir, exist_ok=True)
        tmp = os.path.join(state_dir, KILL_FILE + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, indent=1)
        os.replace(tmp, os.path.join(state_dir, KILL_FILE))
        logger.warning("Kill switch tripped for %s: %s (real mode off; shadow continues)", module, reason)
    return reason


def allocator_view(module: str, state_dir: str = STATE_DIR) -> Dict[str, Any]:
    """The Phase D allocator's view of a module: its state when in auto mode, its posterior otherwise."""
    from jarvis.intelligence import allocator
    nets = journal(module, state_dir)
    ref = REPLAY[module]
    if module_mode(module) == "auto":
        return allocator.decide(module, nets, GATE.get(module) == "PASSED", sprt(module, nets)["verdict"] == "edge",
                                ref, state_dir, live=auto_live())
    post = allocator.posterior(nets, allocator.PRIOR_HAIRCUT * ref["mean_pct"], abs(ref["mean_pct"]) or 1e-6,
                               ref["sd_pct"])
    return {"state": None, "p_positive": round(post["p_positive"], 3), "trades": len(nets),
            "validated": allocator.VALIDATED}


def account_equity(engine=None) -> Optional[float]:
    """Current broker equity, or None when it cannot be read. The equity gate is fail-safe:
    when equity is unknown the existing per-order sizing cap remains the final guard."""
    eng = engine if engine is not None else _ENGINE
    if eng is None:
        return None
    try:
        acct = eng.mt5_client.get_account_snapshot()
        eq = float(getattr(acct, "equity", 0.0) or 0.0)
        return eq if eq > 0 else None
    except Exception:  # noqa: BLE001 - a dashboard poll must not break on a broker hiccup
        return None


def real_allowed(module: str, state_dir: str = STATE_DIR, latch: bool = True) -> Tuple[bool, str]:
    """latch=False reads the kill switch without tripping it (a dashboard poll must not write state)."""
    mode = module_mode(module)
    if mode == "auto":
        from jarvis.intelligence import allocator
        if not auto_live():
            return False, "Auto mode sends no real orders (its allocator failed validation); set it to Real to trade"
        if allocator_view(module, state_dir)["state"] != "real":
            return False, "Auto mode: the allocator is holding it in shadow"
    elif mode != "real":
        return False, {"shadow": "set to Shadow (paper journal only)", "off": "switched off"}.get(mode, f"mode {mode}")
    need = NEEDS_EQUITY.get(module)
    if need:
        eq = account_equity()
        if eq is not None and eq < need:
            return False, (f"equity ${eq:.0f} < ${need} needed for {module}'s minimum lot to fit "
                           "the risk cap; its stop would be compressed inside market noise")
    reason = tripped(module, state_dir, latch)
    return (False, f"kill switch: {reason}") if reason else (True, "")


# Research verdict per module (reports/MULTI_STYLE_EDGE_RESULTS_2026-12-01, LOWTF_RESEARCH_2026-12-02,
# FRESH_UNIVERSE_RESULTS_2026-12-01) and the equity at which its minimum lot fits the 3.5% risk cap
# (tools.research.account, 2026-12-02). Real mode on a FAILED module needs confirm_unproven.
GATE = {"gold_asia": "PASSED", "index_ibs": "PASSED", "usdjpy_carry": "PASSED", "index_dipbuy": "FAILED"}
NEEDS_EQUITY = {"gold_asia": 440, "index_ibs": 315, "usdjpy_carry": 137, "index_dipbuy": None}
STRATEGY = {"gold_asia": "GOLD_ASIA_SESSION", "index_ibs": "INDEX_IBS_D1", "usdjpy_carry": "USDJPY_H1_SUPERTREND_CARRY",
            "index_dipbuy": "INDEX_DIPBUY_D1"}
MARKETS = {"gold_asia": "gold", "index_ibs": "stock indices", "usdjpy_carry": "USDJPY", "index_dipbuy": "stock indices"}


def live_routes(state_dir: str = STATE_DIR) -> List[Dict[str, Any]]:
    """What each module may do right now, for the Auto-tune card: these trade outside the symbol list."""
    out = []
    for m in MODULES:
        try:
            real, why = real_allowed(m, state_dir, latch=False)
        except Exception as e:  # noqa: BLE001 - one module's state never hides the others
            real, why = False, str(e)[:120]
        out.append({"module": m, "market": MARKETS[m], "mode": module_mode(m), "real": real, "why": why})
    return out


LABELS = {"gold_asia": "Gold Asia session", "index_ibs": "Index IBS", "usdjpy_carry": "USDJPY carry",
          "index_dipbuy": "Index dip-buy"}
ENGINE_OFF_WHY = "Main engine: order switch is off (it failed the research test: it loses money after broker costs)"


def _module_symbols() -> Dict[str, Tuple[tuple, frozenset]]:
    """module -> (broker symbols it trades, the ones it never trades for real)."""
    from jarvis.forward_tests import gold_asia, index_dipbuy, index_ibs, usdjpy_carry
    return {"gold_asia": ((gold_asia.SYMBOL,), frozenset()), "usdjpy_carry": ((usdjpy_carry.SYMBOL,), frozenset()),
            "index_ibs": (index_ibs.SYMBOLS, index_ibs.SHADOW_ONLY), "index_dipbuy": (index_dipbuy.SYMBOLS, frozenset())}


def order_status(state_dir: str = STATE_DIR):
    """Returns f(canonical, enabled) -> {"real", "via", "why"}: can real orders be sent on this symbol right
    now, through which routes, and for every route that cannot, the reason. For the Symbol universe table."""
    from jarvis.config.settings import SETTINGS
    from jarvis.data.symbol_registry import is_registered, resolve
    dispatch = bool(getattr(SETTINGS.trading, "engine_dispatch", True))
    by_sym: Dict[str, List[Tuple[str, bool, str]]] = {}
    try:
        for m, (syms, never) in _module_symbols().items():
            ok, why = real_allowed(m, state_dir, latch=False)
            for s in syms:
                if not is_registered(s):     # not in the symbol table; resolve() would log an error per poll
                    continue
                real = ok and s not in never
                by_sym.setdefault(resolve(s).canonical, []).append(
                    (LABELS[m], real, "" if real else (why or "shadow only on this symbol (too weak in research)")))
    except Exception as e:  # noqa: BLE001 - the symbols page must still load
        logger.warning("strategy routes unavailable for the symbol table: %s", e)

    def status(canonical: str, enabled: bool) -> Dict[str, Any]:
        via, why = [], []
        if enabled:
            via.append("Main engine") if dispatch else why.append(ENGINE_OFF_WHY)
        for label, real, reason in by_sym.get(canonical, []):
            via.append(label) if real else why.append(f"{label}: {reason}")
        if not enabled and not by_sym.get(canonical):
            why.append("Not in the symbol list, and no strategy trades it")
        return {"real": bool(via), "via": via, "why": why}
    return status


NOTES = {"usdjpy_carry": "weak since 2015 (t 0.71)", "index_ibs": "UK100/GER40 shadow only; US100 needs ~$1,937",
         "index_dipbuy": "research book t ~1: unproven"}


def _real_stats(strategy: str) -> Dict[str, Any]:
    """Closed real trades of one strategy from the trade journal. Never raises."""
    try:
        import sqlite3
        from jarvis.data import database
        con = sqlite3.connect(f"file:{database.TRADE_DB.db_path}?mode=ro", uri=True)
        try:
            n, pnl = con.execute("SELECT COUNT(*), COALESCE(SUM(realized_pnl), 0) FROM executed_trades "
                                 "WHERE strategy = ? AND closed_at IS NOT NULL AND realized_pnl IS NOT NULL",
                                 (strategy,)).fetchone()
            opened = con.execute("SELECT COUNT(*) FROM executed_trades WHERE strategy = ? AND closed_at IS NULL",
                                 (strategy,)).fetchone()[0]
        finally:
            con.close()
        return {"closed": int(n), "pnl": round(float(pnl), 2), "open": int(opened)}
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:120]}


def allocator_v2_view(module: str, state_dir: str = STATE_DIR) -> Dict[str, Any]:
    """Read-only allocator-v2 research view (pre-registered 2026-12-16). It never writes
    state, never sends orders, and stays shadow until its gates pass. One module's failure
    must not hide the dashboard, so any error is reported inline."""
    try:
        from jarvis.intelligence import allocator_v2 as V2
        out = V2.decide(module, state_dir)
        return {**out, "explanation": V2.explain(module, out)}
    except Exception as e:  # noqa: BLE001 - a research view must never break the dashboard
        return {"module": module, "state": "shadow", "error": str(e)[:120], "validated": False}


def status(state_dir: str = STATE_DIR) -> List[Dict[str, Any]]:
    """One row per module for the dashboard (Phase C)."""
    kill = _kill_state(state_dir)
    rows = []
    for m in MODULES:
        nets = journal(m, state_dir)
        real_now, why = real_allowed(m, state_dir, latch=False)
        rows.append({"module": m, "real_now": real_now, "why": why, "strategy": STRATEGY[m], "mode": module_mode(m), "gate": GATE[m],
                     "needs_equity": NEEDS_EQUITY[m], "note": NOTES.get(m, ""), "kill_switch": kill.get(m),
                     "evidence": sprt(m, nets), "shadow": {"trades": len(nets),
                                                           "sum_pct": round(sum(nets), 3) if nets else 0.0,
                                                           "curve": [round(c, 3) for c in accumulate(nets)][-200:]},
                     "real": _real_stats(STRATEGY[m]), "replay": REPLAY[m], "allocator": allocator_view(m, state_dir),
                      "allocator_v2": allocator_v2_view(m, state_dir)})
    return rows


def legacy_status(counterfactual_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """The legacy engine's styles: real = may send orders; shadow = scanned and tracked counterfactually."""
    from jarvis.config.settings import LEGACY_STYLES, SETTINGS
    t = SETTINGS.trading
    styles = [s.upper() for s in (t.engine_dispatch_styles or [])]
    disabled = [s.upper() for s in (t.disabled_styles or [])]
    cf = {}
    p = counterfactual_path or os.path.join(os.environ.get("HM_RESEARCH_OUT", r"D:\HM_V5.0\research_out\phase_a"),
                                            "counterfactual.json")
    try:
        with open(p, encoding="utf-8") as f:
            cf = json.load(f).get("by_style", {})
    except (OSError, ValueError):
        pass
    from jarvis.intelligence import calibration
    cal = calibration.load()
    cells = cal.get("cells") or {}
    rows = []
    for s in LEGACY_STYLES:
        st = (cal.get("styles") or {}).get(s)
        if st:  # one trade at a time (the scorer's own table counts a standing setup once per hour)
            cf[s] = {**(cf.get(s) or {}), "engine_ready": {
                "n": st["n"], "mean_R": st["mean_r"], "win_pct": round(100 * st["win_rate"], 1)}}
        real = bool(t.engine_dispatch) and (not styles or s in styles) and s not in disabled
        rows.append({"module": f"legacy:{s}", "mode": "real" if real else ("off" if s in disabled else "shadow"),
                     "gate": "FAILED", "note": "not scanned (trading.disabled_styles)" if s in disabled else "",
                     "counterfactual": cf.get(s),
                     # the daily calibration's record per symbol (intelligence/calibration.py)
                     # a Scalp cell is symbol x session ("XAUUSD|SCALP@NEW_YORK"), shown as "XAUUSD New York"
                     "cells": [{"symbol": f"{k.split('|', 1)[0]} {k.partition('@')[2].replace('_', ' ').title()}".strip(),
                                **{f: c.get(f) for f in (
                                    "n", "mean_r", "win_rate", "edge", "refuse", "paper_n", "paper_mean_r", "paper_t", "state")}}
                               for k, c in sorted(cells.items()) if k.split("|", 1)[1].split("@")[0] == s]})
    return rows


def build_all(orchestrator) -> list:
    """The registered strategy modules, in one place (replaces the per-module build() chain)."""
    from jarvis.forward_tests.gold_asia import build as gold
    from jarvis.forward_tests.index_dipbuy import build as dipbuy
    from jarvis.forward_tests.index_ibs import build as ibs
    from jarvis.forward_tests.usdjpy_carry import build as ujc
    from jarvis.forward_tests.prefomc import build as prefomc   # shadow journal only: no order code, no mode
    from jarvis.forward_tests.paper_lab import build as lab     # paper journals only: no order code, no mode
    global _ENGINE
    _ENGINE = orchestrator
    out = []
    for b in (dipbuy, gold, ibs, ujc, prefomc, lab):
        out += b(orchestrator)
    return out
