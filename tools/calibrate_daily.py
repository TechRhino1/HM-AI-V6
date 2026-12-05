"""Daily calibration of every symbol x style from real records -> data/models/calibration/latest.json.

1. Refresh one-minute history for the symbols in the decision journal (tools.research.fetch_history).
2. Score every journaled setup on real prices (tools.research.counterfactual), net of spread.
3. Apply the fixed rules in jarvis/intelligence/calibration.py: the measured record per cell, the
   switch-on test, and which cells earn or lose real demo orders. Every change is one audit row.

Run once a day by the Windows task "JARVIS daily calibration" (see --help), from the live checkout:

    python -m tools.calibrate_daily [--no-fetch] [--since 2026-11-18]
    schtasks /Create /TN "JARVIS daily calibration" /SC DAILY /ST 03:30 /TR "<repo>/tools/calibrate_daily.bat"
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default="2026-11-18", help="first journal day to score")
    ap.add_argument("--no-fetch", action="store_true", help="skip the price-history refresh")
    a = ap.parse_args(argv)

    import pandas as pd
    from jarvis.backtesting.exit_geometry import _live_style_r, _norm_style
    from jarvis.data.symbol_registry import resolve
    from jarvis.intelligence import calibration as C
    from jarvis.learning.model_registry import audit
    from tools.research import counterfactual as CF
    from tools.research.studies import OUT

    setups = CF.setups(a.since)
    if setups.empty:
        print("no journaled setups since", a.since)
        return 1
    if not a.no_fetch:
        syms = ",".join(sorted(setups["symbol"].unique()))
        # --start only matters for a symbol with no multi-year file yet (crypto): one year, not from 2015
        year_ago = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 365 * 86400))
        rc = subprocess.run([sys.executable, "-m", "tools.research.fetch_history", "--tf", "M1", "--append",
                             "--start", year_ago, "--symbols", syms], cwd=REPO).returncode
        if rc:
            print(f"history refresh exited {rc}; scoring what is on disk")

    with contextlib.redirect_stdout(io.StringIO()):  # the scorer prints its whole payload
        CF.main(["--since", a.since])
    res = pd.read_parquet(os.path.join(OUT, "counterfactual.parquet"))
    done = res[(res["status"] == "done") & ~res["open_at_data_end"].fillna(False).astype(bool)]
    ready = CF.is_ready(done)
    _opt = lambda v: None if v is None or pd.isna(v) else v  # noqa: E731 - absent on rows older than the field
    rows = [{"symbol": str(resolve(r.symbol).canonical).upper(), "style": _norm_style(r.style), "R": float(r.R),
             "ts": str(r.ts), "exit_ts": str(r.ts + pd.Timedelta(minutes=int(r.held_min))),
             "ready": bool(rdy), "paper": bool(r.paper),
             "strategy": _opt(r.strategy), "regime": _opt(getattr(r, "regime", None)),
             "news_min": _opt(getattr(r, "news_min", None)),
             "win_prob": None if pd.isna(r.win_prob) else float(r.win_prob),
             "cal_refuse": None if pd.isna(r.cal_refuse) else bool(r.cal_refuse)}
            for r, rdy in zip(done.itertuples(), ready)]

    path = C.path()
    try:
        with open(path, encoding="utf-8") as f:
            prev = json.load(f)
    except (OSError, ValueError):
        prev = None
    payload, events = C.build(rows, prev, time.strftime("%Y-%m-%d", time.gmtime()), live_r=_live_style_r)
    payload["scored"] = {"setups": int(len(res)), "done": int(len(done)), "ready": int(ready.sum()),
                         "status": {str(k): int(v) for k, v in res["status"].value_counts().items()},
                         "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=1)
    os.replace(tmp, path)  # the engine never reads a half-written file
    for e in events:
        audit(e.pop("event"), **e)
    sw = payload["switch"]
    print(f"calibration written: {len(payload['cells'])} cells, {payload['scored']['ready']} would-send setups, "
          f"switch {'ON' if sw['enforce'] else 'shadow'} ({sw['refused_n']} of {sw['need_n']} refused paper trades, "
          f"mean {sw['refused_mean_r']:+.3f}R), {len(payload['earned'])} earned, {len(events)} change(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
