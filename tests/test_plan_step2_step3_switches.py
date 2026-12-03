"""Plan Steps 2/3 switches: the default reproduces the old behaviour; each switch does what it says."""
import math
from datetime import datetime, timezone

import pytest

from jarvis.intelligence.decision_engine import _filter_candidates, _probability_layer
from jarvis.market.data_feed import _is_weekend_gap
from tools.probability_layer_brier import compare


def _old_bayes(cal, ml, wr, n):
    """The inline code before 2026-11-30, except loss: it is 1 - the capped win probability since the
    2026-12-04 audit (it was taken before the cap, so win + loss did not sum to 1)."""
    if wr is not None and 0 < wr < 1:
        post = (wr * cal) / (wr * cal + (1 - wr) * (1 - cal))
        cal = round(max(0.01, min(0.99, post)), 2)
    final = max(0.01, min(0.99, round(0.45 * cal + 0.55 * ml, 2)))
    if wr is not None and n >= 20 and final > wr + 0.05:
        final = wr + 0.05
    return cal, final, round(1.0 - final, 2)


@pytest.mark.parametrize("cal,ml,wr,n", [(0.62, 0.55, 0.41, 120), (0.48, 0.70, 0.52, 15), (0.55, 0.5, None, 0),
                                         (0.90, 0.88, 0.35, 300)])
def test_bayes_default_reproduces_the_old_inline_layer(cal, ml, wr, n):
    assert _probability_layer(cal, ml, wr, n, 500, "bayes") == _old_bayes(cal, ml, wr, n)


def test_logodds_shrinks_toward_base_rate_and_gates_the_ml_blend():
    lo = lambda p: math.log(p / (1 - p))
    cal, _, _ = _probability_layer(0.70, 0.90, 0.40, 50, 10, "logodds")      # w = 50/(50+50) = 0.5
    assert abs(lo(cal) - (lo(0.40) + 0.5 * (lo(0.70) - lo(0.40)))) < 1e-3
    _, untrained, _ = _probability_layer(0.60, 0.90, None, 0, 109, "logodds")
    _, trained, _ = _probability_layer(0.60, 0.90, None, 0, 110, "logodds")
    assert untrained == 0.60 and trained == 0.75                             # ML only after 100 trained trades
    _, capped, _ = _probability_layer(0.80, 0.80, 0.40, 400, 500, "logodds")
    assert capped == pytest.approx(0.45)                                     # honest base rate + 5% cap kept


def test_candidate_filter_default_keeps_the_forced_pullback():
    assert _filter_candidates(["TREND_FOLLOWING"], True, False, [], False) == ["TREND_PULLBACK"]
    assert _filter_candidates(["TREND_FOLLOWING", "TREND_PULLBACK"], False, True, [], False) == \
        ["TREND_FOLLOWING", "TREND_PULLBACK"]


def test_stand_down_and_disabled_strategies():
    assert _filter_candidates(["TREND_FOLLOWING"], True, False, [], True) == []          # item 18: stand down
    assert _filter_candidates(["CHOCH_STRUCTURAL_REVERSAL", "BEAR_MARKET_SHORT", "TREND_PULLBACK"], False, True,
                              ["choch_structural_reversal", "BEAR_MARKET_SHORT"], False) == ["TREND_PULLBACK"]
    assert _filter_candidates(["TREND_FOLLOWING"], True, False, ["TREND_PULLBACK"], False) == []  # never forced back


def _ts(iso):
    return datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).timestamp()


@pytest.mark.parametrize("iso,closed", [
    ("2026-11-27T21:30", False),   # winter Friday: NY 16:30, still open (the old 21:00 UTC rule said closed)
    ("2026-11-27T22:00", True),    # winter Friday NY 17:00 close
    ("2026-11-29T21:30", True),    # winter Sunday: NY 16:30, not reopened yet (old rule said open)
    ("2026-11-29T22:00", False),   # winter Sunday NY 17:00 reopen
    ("2026-07-03T21:00", True),    # summer Friday NY 17:00 close
    ("2026-07-05T20:59", True),
    ("2026-07-05T21:00", False),   # summer Sunday reopen
    ("2026-11-28T12:00", True),    # Saturday
    ("2026-11-25T12:00", False),   # Wednesday
])
def test_weekend_gap_follows_the_new_york_close_across_dst(iso, closed):
    assert _is_weekend_gap(_ts(iso)) is closed


def test_paired_brier_rule():
    assert compare([])["switch"] is False
    better = [(0.6, 0.9, 1), (0.6, 0.1, 0)] * 60                              # logodds strictly sharper and right
    r = compare(better)
    assert r["n"] == 120 and r["hi"] < 0 and r["switch"] is True
    assert compare(better[:40])["switch"] is False                            # n < 100: keep bayes
