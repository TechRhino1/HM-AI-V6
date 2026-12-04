"""Daily calibration: the measured paper record per symbol x style, and the fixed rules that act on it.

tools/calibrate_daily.py scores every would-send setup on real prices once a day and writes
<DATA_DIR>/models/calibration/latest.json with build(). The engine reads it here.

- Calibration can only refuse: a setup must still pass every other gate. It refuses a symbol x style
  whose measured mean R (pulled toward its style's mean while the sample is small) is not above EV_MIN.
- It acts on the demo engine only, and only after the switch-on test has passed on paper.
- An earned cell is a deployment override on probation (exit_geometry._overrides_for).

The numbers below were fixed in the plan approved on 2026-12-05, before any paper data existed."""
from __future__ import annotations

import json
import math
import os
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

K = 30.0                 # prior weight in trades (auto-tune's DYN_K): a cell is pulled toward its style's mean
EV_MIN = 0.02            # FINAL_EV_BELOW_MIN's floor
MIN_STYLE_N = 30         # a style with fewer scored trades gives no verdict
ON_N, ON_T = 100, -2.0   # switch on: >= ON_N refused paper trades with mean R < 0 at t <= ON_T
OFF_T = 2.0              # switch off: the last ON_N refused paper trades average > 0 at t >= OFF_T
EARN_N, EARN_T = 40, 2.5  # a cell earns real demo orders
STOP_N, STOP_R = 10, -0.10  # ...and loses them (the operator overrides' own probation numbers)
BINS = (0.0, 0.4, 0.5, 0.55, 0.6, 0.65, 0.7, 1.01)

_CACHE: Dict[str, Any] = {"mtime": None, "data": {}}


def path() -> str:
    from jarvis.config.paths import DATA_DIR
    return os.path.join(DATA_DIR, "models", "calibration", "latest.json")


def key(symbol: Any, style: Any) -> str:
    from jarvis.backtesting.exit_geometry import _norm_style
    from jarvis.data.symbol_registry import resolve
    return f"{str(resolve(str(symbol)).canonical).upper()}|{_norm_style(style)}"


def stats(rs: Iterable[float]) -> Dict[str, Any]:
    """n, mean R, t, win rate and the average win and loss of a list of R outcomes."""
    rs = [float(r) for r in rs]
    n = len(rs)
    if not n:
        return {"n": 0, "mean_r": 0.0, "t": 0.0, "win_rate": 0.0, "avg_win": 0.0, "avg_loss": 0.0}
    mean = sum(rs) / n
    sd = math.sqrt(sum((r - mean) ** 2 for r in rs) / (n - 1)) if n > 1 else 0.0
    wins, losses = [r for r in rs if r > 0], [r for r in rs if r <= 0]
    return {"n": n, "mean_r": round(mean, 4), "t": round(mean / (sd / math.sqrt(n)), 2) if sd > 0 else 0.0,
            "win_rate": round(len(wins) / n, 4),
            "avg_win": round(sum(wins) / len(wins), 4) if wins else 0.0,
            "avg_loss": round(sum(losses) / len(losses), 4) if losses else 0.0}


def reliability(pairs: Iterable[Tuple[float, float]]) -> Dict[str, Any]:
    """The engine's win probability against what happened: per bucket, and its Brier score beside the
    score of always guessing the average (lower is better)."""
    pw = [(float(p), 1.0 if float(r) > 0 else 0.0) for p, r in pairs if p is not None and 0.0 < float(p) < 1.0]
    if not pw:
        return {"n": 0, "bins": []}
    base = sum(w for _, w in pw) / len(pw)
    bins = []
    for lo, hi in zip(BINS, BINS[1:]):
        g = [(p, w) for p, w in pw if lo <= p < hi]
        if g:
            bins.append({"lo": lo, "hi": min(hi, 1.0), "n": len(g),
                         "predicted": round(sum(p for p, _ in g) / len(g), 4),
                         "actual": round(sum(w for _, w in g) / len(g), 4)})
    return {"n": len(pw), "base_rate": round(base, 4), "bins": bins,
            "brier": round(sum((p - w) ** 2 for p, w in pw) / len(pw), 4),
            "brier_base": round(sum((base - w) ** 2 for _, w in pw) / len(pw), 4)}


def separate(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One trade at a time per symbol x style: a setup journaled while the previous counted one was
    still open (`exit_ts`) is the same position seen again, not a new trade. The journal repeats a
    standing setup every hour; counted each time, one lucky swing would read as a dozen wins."""
    out, busy = [], {}
    for r in sorted(rows, key=lambda r: str(r["ts"])):
        k = (r["symbol"], r["style"])
        if str(r["ts"]) >= busy.get(k, ""):
            out.append(r)
            busy[k] = str(r.get("exit_ts") or "")
    return out


def build(rows: List[Dict[str, Any]], prev: Optional[Dict[str, Any]], today: str,
          live_r: Optional[Callable[[str, str, str], Tuple[int, float]]] = None
          ) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """The calibration file and the audit events of this run. Pure.

    `rows`: scored setups, each {symbol, style, R, ts (ISO), exit_ts, ready, paper, win_prob, cal_refuse}.
    ready = the engine would have sent it; paper = journaled as a paper trade (so `cal_refuse` is the
    verdict that was in force BEFORE its outcome was known). `prev` is the last file (or None);
    `live_r(symbol, style, since)` returns (n, mean R) of real trades in a cell."""
    prev = prev or {}
    start = str(prev.get("start") or today)
    events: List[Dict[str, Any]] = []
    ready = separate([r for r in rows if r.get("ready")])

    styles = {st: stats(r["R"] for r in ready if r["style"] == st) for st in sorted({r["style"] for r in ready})}
    earned: Dict[str, Any] = dict(prev.get("earned") or {})
    earn_from: Dict[str, str] = dict(prev.get("earn_from") or {})

    cells: Dict[str, Any] = {}
    for k in sorted({(r["symbol"], r["style"]) for r in ready}):
        sym, st = k
        ck = f"{sym}|{st}"
        s = stats(r["R"] for r in ready if (r["symbol"], r["style"]) == k)
        pool = styles[st]
        edge = (s["n"] * s["mean_r"] + K * pool["mean_r"]) / (s["n"] + K) if pool["n"] >= MIN_STYLE_N else None
        since = max(start, earn_from.get(ck, start))
        paper = stats(r["R"] for r in ready if (r["symbol"], r["style"]) == k and r.get("paper")
                      and str(r["ts"])[:10] >= since)
        if ck in earned and live_r is not None:
            n_live, mean_live = live_r(sym, st, str(earned[ck].get("since") or today))
            if n_live >= STOP_N and mean_live < STOP_R:
                del earned[ck]
                earn_from[ck] = since = today
                paper = stats([])
                events.append({"event": "cell_stopped", "symbol": sym, "style": st, "trades": n_live,
                               "mean_r": round(mean_live, 3)})
        if ck not in earned and paper["n"] >= EARN_N and paper["mean_r"] > 0 and paper["t"] >= EARN_T:
            earned[ck] = {"since": today}
            events.append({"event": "cell_earned", "symbol": sym, "style": st, "trades": paper["n"],
                           "mean_r": paper["mean_r"], "t": paper["t"]})
        cells[ck] = {**s, "edge": None if edge is None else round(edge, 4),
                     "refuse": bool(edge is not None and edge <= EV_MIN),
                     "paper_n": paper["n"], "paper_mean_r": paper["mean_r"], "paper_t": paper["t"],
                     "paper_since": since, "state": "earned" if ck in earned else "paper"}

    # The switch test is forward only: paper rows carry the verdict that was in force when they were written.
    refused = [float(r["R"]) for r in ready
               if r.get("paper") and r.get("cal_refuse") is True and str(r["ts"])[:10] >= start]
    all_s, last_s = stats(refused), stats(refused[-ON_N:])
    enforce = bool((prev.get("switch") or {}).get("enforce"))
    if not enforce and all_s["n"] >= ON_N and all_s["mean_r"] < 0 and all_s["t"] <= ON_T:
        enforce = True
        events.append({"event": "calibration_switch", "enforce": True, "trades": all_s["n"],
                       "mean_r": all_s["mean_r"], "t": all_s["t"]})
    elif enforce and last_s["n"] >= ON_N and last_s["mean_r"] > 0 and last_s["t"] >= OFF_T:
        enforce = False
        events.append({"event": "calibration_switch", "enforce": False, "trades": last_s["n"],
                       "mean_r": last_s["mean_r"], "t": last_s["t"]})

    payload = {"generated": today, "start": start, "styles": styles, "cells": cells,
               "reliability": reliability((r.get("win_prob"), r["R"]) for r in separate(rows)),
               "switch": {"enforce": enforce, "refused_n": all_s["n"], "refused_mean_r": all_s["mean_r"],
                          "refused_t": all_s["t"], "need_n": ON_N, "need_t": ON_T},
               "earned": earned, "earn_from": earn_from,
               "rules": {"k": K, "ev_min": EV_MIN, "earn_n": EARN_N, "earn_t": EARN_T,
                         "stop_n": STOP_N, "stop_r": STOP_R}}
    return payload, events


# ── Engine side ──────────────────────────────────────────────────────────────

def load() -> Dict[str, Any]:
    """The current calibration file ({} when there is none); re-read when it changes on disk."""
    p = path()
    try:
        m = os.path.getmtime(p)
        if _CACHE["mtime"] != m:
            with open(p, encoding="utf-8") as f:
                _CACHE.update(mtime=m, data=json.load(f))
    except (OSError, ValueError):
        _CACHE.update(mtime=None, data={})
    return _CACHE["data"]


def setting() -> str:
    from jarvis.config.settings import SETTINGS
    return str(getattr(SETTINGS.trading, "calibration", "auto") or "auto").lower()


def _demo() -> bool:
    from jarvis.forward_tests import modes
    return modes.is_demo()


def shadow_refuses(symbol: Any, style: Any) -> Optional[bool]:
    """Whether the calibrated numbers refuse this symbol x style: its own record, else its style's
    mean while the cell has no scored trades. None = no verdict (setting off, or too little data)."""
    if setting() == "off":
        return None
    d = load()
    k = key(symbol, style)
    cell = (d.get("cells") or {}).get(k)
    if cell is not None:
        return None if cell.get("edge") is None else bool(cell.get("refuse"))
    pool = (d.get("styles") or {}).get(k.split("|", 1)[1])
    if not pool or int(pool.get("n") or 0) < MIN_STYLE_N:
        return None
    return float(pool.get("mean_r") or 0.0) <= EV_MIN


def earned(symbol: Any, style: Any) -> bool:
    """Whether this cell earned real orders on paper. Demo engine only."""
    return setting() != "off" and key(symbol, style) in (load().get("earned") or {}) and _demo()


def earned_overrides(names: Iterable[str]) -> List[Dict[str, Any]]:
    """Earned cells of a symbol as deployment overrides on probation (demo engine only)."""
    if setting() == "off" or not _demo():
        return []
    names = {str(n).upper() for n in names}
    out = []
    for k, e in (load().get("earned") or {}).items():
        sym, st = k.split("|", 1)
        if sym in names:
            out.append({"symbol": sym, "style": st, "since": str(e.get("since") or ""),
                        "stop_after_trades": STOP_N, "stop_below_r": STOP_R, "reason": "earned on paper"})
    return out


def refusal(symbol: Any, style: Any) -> Optional[str]:
    """Why calibration refuses this cell right now, or None. Only once switched on, only on demo."""
    if setting() != "auto" or not (load().get("switch") or {}).get("enforce") or not _demo():
        return None
    if earned(symbol, style) or not shadow_refuses(symbol, style):
        return None
    k = key(symbol, style)
    cell = (load().get("cells") or {}).get(k) or {}
    return (f"CALIBRATED_EV_BELOW_MIN: {k.replace('|', ' ')} measured {float(cell.get('edge') or 0.0):+.3f}R "
            f"over {int(cell.get('n') or 0)} paper trades (needs above {EV_MIN:+.2f}R)")
