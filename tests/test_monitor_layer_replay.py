"""Counterfactual plumbing of tools/exit_research.py on hand-built bars (pure arithmetic, no market data)."""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import exit_research as er  # noqa: E402

FRI_1955 = datetime(2026, 11, 20, 19, 55, tzinfo=timezone.utc).timestamp()   # a Friday


def trade(path, opens=None, t0=FRI_1955, style="", cls="FOREX", tp_r=2.0, news=(), msd=0.05):
    return dict(side=1, entry=1.0, risk=0.01, tp_r=tp_r, splittable=False, path=path, opens=opens,
                times=[t0 + 60 * j for j in range(len(path))], t0=t0, style=style, cls=cls, pip_r=0.01,
                msd=[msd] * len(path), news=list(news))


def test_weekend_floor_turns_monday_gap_loss_into_small_loss():
    # Friday 20:00 at +0.5R, then the Monday open gaps to -0.8R and keeps falling through the stop.
    path = [(0.5, 0.4, 0.5)] * 6 + [(-0.8, -1.2, -1.1)]
    opens = [0.45] * 6 + [-0.8]
    t = trade(path, opens)
    assert er.replay_live_trade(t, None) == -1.0                              # baseline: the original stop
    assert er.replay_live_trade(t, None, er.layer_weekend_floor) == -0.8      # floor at 0.05R, gap fills at the open
    assert er.replay_live_trade(dict(t, cls="CRYPTO"), None, er.layer_weekend_floor) == -1.0   # crypto excluded


def test_weekend_bank_closes_deep_winner_on_friday_evening():
    t = trade([(1.0, 0.9, 0.95)] * 8)
    assert er.replay_live_trade(t, None) == 0.95                               # held: marked at the last close
    assert er.layer_weekend_bank(t, 3, 1.0, 0.95, 1.0) is None                 # bar closing 19:59
    assert er.layer_weekend_bank(t, 4, 1.0, 0.95, 1.0) == ("close", 0.95)     # bar closing 20:00


def test_scalp_stagnation_closes_after_45_minutes_underwater():
    t = trade([(0.1, -0.3, -0.2)] * 59 + [(0.5, 0.1, 0.4)], t0=0, style="SCALP")
    assert er.replay_live_trade(t, None, er.layer_scalp_stagnation) == -0.2
    assert er.replay_live_trade(dict(t, style="DAY_TRADING"), None, er.layer_scalp_stagnation) == 0.4
    assert er.layer_scalp_stagnation(t, 43, 0.1, -0.2, 0.1) is None           # 44 min: not yet
    assert er.layer_scalp_stagnation(t, 44, 0.1, -0.2, 0.1) == ("close", -0.2)


def test_tp_zone_harvest_fills_at_zone_edge_before_reversal():
    t = trade([(1.97, 1.5, 1.6), (1.0, -1.1, -1.0)], t0=0, msd=0.05)
    assert er.replay_live_trade(t, None) == -1.0
    assert abs(er.replay_live_trade(t, None, er.layer_tp_zone_harvest) - 1.95) < 1e-12


def test_news_floor_uses_the_recorded_release_time():
    ev = 1_000_000.0
    path = [(0.0, -0.1, 0.0)] * 50 + [(0.7, 0.2, 0.3), (0.3, -1.1, -1.0)]
    t = trade(path, t0=ev - 53 * 60, news=[ev])                 # bar 51 closes at the release
    floor = er.NEWS_FLOOR_R + 0.05                               # buffer max(2.5 pips, 0.05R)
    assert er.replay_live_trade(t, None) == -1.0
    assert abs(er.replay_live_trade(t, None, er.layer_news_floor) - floor) < 1e-12   # set at bar 50 (+0.3R)
    assert er.replay_live_trade(dict(t, news=[]), None, er.layer_news_floor) == -1.0


def test_layer_stats_promotion_gate():
    base = [0.0] * 80
    better = [0.1 + 0.01 * (i % 3) for i in range(80)]
    s = er.layer_stats(base, better, 2, [er.improvement_sr(base, better)["sr"], 0.0])
    assert s["affected"] == 80 and s["delta_h1"] > 0 and s["delta_h2"] > 0 and s["verdict"] == "PROMOTE"
    few = [0.1] * 10 + [0.0] * 70
    assert er.layer_stats(base, few, 2, [1.0, 0.0])["verdict"] == "KEEP SHADOW"   # < 30 affected
    assert er.max_dd([1, -2, -1, 3]) == 3.0
    assert abs(er.top_decile_share([5, 1, 1, 1, 1, 1, 1, 1, 1, -3]) - 5 / 13) < 1e-12
