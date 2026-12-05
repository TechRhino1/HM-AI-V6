"""Does the weekly replay test the trades the live engine sends?

The replay (tools/revalidate.py) decides which symbol x style cells may send real orders. This report
compares, over the last DAYS days of the replay's holdout, the setups the live engine would have sent
(the scored decision journal, tools/research/counterfactual.py) with the replay's own trades: how many
live setups the replay also took, and the strategy and side mix of each. A low match rate means the
gate is deciding on a different set of trades than the engine sends.

Run as the last step of the weekly revalidation, or by hand (reads only; writes
data/models/calibration/parity.json for the dashboard):

    python -m tools.research.parity_report [--cells reports/staging/cells/<fingerprint>/holdout] [--days 15]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time
from typing import Any, Dict, Optional

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DAYS = 15
TOL_HOURS = 4   # a live setup and a replay trade this close, same symbol, style and side, are the same trade


def path() -> str:
    from jarvis.config.paths import DATA_DIR
    return os.path.join(DATA_DIR, "models", "calibration", "parity.json")


def _name(v: Any) -> str:
    return str(v or "not recorded").split(".")[-1].upper()


def replay_trades(holdout_dir: str) -> pd.DataFrame:
    rows = []
    for p in sorted(glob.glob(os.path.join(holdout_dir, "*__*.json"))):
        with open(p, encoding="utf-8") as f:
            cell = json.load(f)
        for t in cell.get("trades") or []:
            rows.append({"symbol": str(cell["symbol"]).upper(), "style": str(cell["style"]).upper(),
                         "side": 1 if str(t["type"]).upper() == "BUY" else -1, "ts": t["open_time"],
                         "strategy": _name(t.get("strategy"))})
    df = pd.DataFrame(rows, columns=["symbol", "style", "side", "ts", "strategy"])
    df["ts"] = pd.to_datetime(df["ts"], utc=True)   # the replay's bars are UTC-stamped
    return df


def live_setups(parquet: str) -> pd.DataFrame:
    from jarvis.backtesting.exit_geometry import _norm_style
    from jarvis.data.symbol_registry import resolve
    from tools.research import counterfactual as CF
    res = pd.read_parquet(parquet)
    res = res[CF.is_ready(res)]
    return pd.DataFrame({"symbol": [str(resolve(s).canonical).upper() for s in res["symbol"]],
                         "style": [_norm_style(s) for s in res["style"]], "side": res["side"].astype(int).values,
                         # a list, not .values: numpy drops the time zone
                         "ts": list(pd.to_datetime(res["ts"], utc=True)), "strategy": [_name(s) for s in res["strategy"]]})


def _mix(df: pd.DataFrame) -> Dict[str, Any]:
    return {"strategies": {k: int(v) for k, v in df["strategy"].value_counts().items()},
            "buy_pct": round(100.0 * float((df["side"] > 0).mean()), 1) if len(df) else None}


def compare(replay: pd.DataFrame, live: pd.DataFrame, days: int = DAYS, tol_hours: int = TOL_HOURS) -> Dict[str, Any]:
    """Pure: both frames carry symbol, style, side (+1/-1), ts (UTC) and strategy."""
    if replay.empty:
        return {"status": "NO_REPLAY", "match_pct": None}
    end = replay["ts"].max()
    start = end - pd.Timedelta(days=days)
    rp = replay[replay["ts"] >= start]
    lv = live[(live["ts"] >= start) & (live["ts"] <= end)].copy()
    # The journal repeats a standing setup every hour: one per symbol, style and side per block.
    lv["block"] = lv["ts"].dt.floor(f"{tol_hours}h")
    lv = lv.sort_values("ts").drop_duplicates(["symbol", "style", "side", "block"])
    tol = pd.Timedelta(hours=tol_hours)
    lv["matched"] = [bool(((rp.loc[(rp["symbol"] == r.symbol) & (rp["style"] == r.style) & (rp["side"] == r.side), "ts"]
                            - r.ts).abs() <= tol).any()) for r in lv.itertuples()]
    pct = lambda d: round(100.0 * float(d["matched"].mean()), 1) if len(d) else None  # noqa: E731
    by_style = {st: {"live": int((lv["style"] == st).sum()), "replay": int((rp["style"] == st).sum()),
                     "matched": int(lv.loc[lv["style"] == st, "matched"].sum()), "match_pct": pct(lv[lv["style"] == st]),
                     "live_mix": _mix(lv[lv["style"] == st]), "replay_mix": _mix(rp[rp["style"] == st])}
                for st in sorted(set(lv["style"]) | set(rp["style"]))}
    return {"status": "OK" if len(lv) else "NO_LIVE", "window": f"{start.date()}..{end.date()}", "days": days,
            "tolerance_hours": tol_hours, "live": int(len(lv)), "replay": int(len(rp)),
            "matched": int(lv["matched"].sum()), "match_pct": pct(lv), "by_style": by_style}


def run(holdout_dir: str, parquet: Optional[str] = None, days: int = DAYS, write: bool = True) -> Dict[str, Any]:
    from tools.research.studies import OUT
    out = compare(replay_trades(holdout_dir), live_setups(parquet or os.path.join(OUT, "counterfactual.parquet")), days)
    out.update(cells=os.path.relpath(holdout_dir, REPO).replace(os.sep, "/"),
               run_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    if write:
        os.makedirs(os.path.dirname(path()), exist_ok=True)
        with open(path() + ".tmp", "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1)
        os.replace(path() + ".tmp", path())
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cells", help="replay holdout folder (default: the active evidence's fingerprint)")
    ap.add_argument("--days", type=int, default=DAYS)
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args(argv)
    cells = a.cells
    if not cells:
        from jarvis.learning import evidence
        fp = (evidence.load(evidence.active_file()) or {}).get("fingerprint")
        if not fp:
            print("the active evidence names no replay fingerprint; pass --cells")
            return 1
        cells = os.path.join(REPO, "reports", "staging", "cells", str(fp), "holdout")
    out = run(cells, days=a.days, write=not a.no_write)
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
