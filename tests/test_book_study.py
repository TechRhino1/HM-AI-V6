import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import book_study  # noqa: E402


def test_stats_and_load_skip_scalp(tmp_path):
    assert book_study.stats([]) == (0, 0.0, 0.0, 0.0)
    n, tot, m, t = book_study.stats([1.0, -1.0, 1.0, 1.0])
    assert (n, tot, m) == (4, 2.0, 0.5) and t > 0
    trade = {"symbol": "EURUSD", "type": "BUY", "open_time": "2026-11-23 10:00:00", "pnl_r": 1.0, "score": 85,
             "master_score": "HIGH", "strategy": "TREND_FOLLOWING", "regime": "TREND_BULL",
             "exit_reason": "TP", "mfe": 0.002, "risk_dist": 0.001}
    for win in ("train", "holdout"):
        (tmp_path / win).mkdir()
        for style in ("SWING", "SCALP"):
            (tmp_path / win / f"EURUSD__{style}.json").write_text(json.dumps({"style": style, "trades": [trade]}))
    assert [t["_style"] for t in book_study.load(str(tmp_path), "train")] == ["SWING"]
    assert len(book_study.load(str(tmp_path), "train", with_scalp=True)) == 2
    out = subprocess.run([sys.executable, str(Path(book_study.__file__)), str(tmp_path), "--min-n", "1"],
                         capture_output=True, text=True, check=True).stdout
    assert "B no Monday" in out and "n=    0" in out  # the only trade is on a Monday
