"""Live signal() == research replay, bar by bar, on real history (run: pytest -m research_data).

Each live module computes its signal on the window it fetches (IBS 15 D1 bars, dip-buy 120 D1, USDJPY 250 H1);
the replay computes over the whole history. Two implementations drifting apart caused both 2026-12-02 findings
(the D1 date label, the IBS re-entry rule), so they are pinned here.
"""
import os

import numpy as np
import pytest

pytestmark = pytest.mark.research_data

from tools.research import data as D  # noqa: E402

if not os.path.isdir(D.DATA_ROOT):
    pytest.skip(f"research data not found at {D.DATA_ROOT}", allow_module_level=True)

from tools.research import baselines as BL  # noqa: E402


def _sample(n, k=400, start=300):
    return np.linspace(start, n - 1, k).astype(int)


def test_ibs_live_signal_matches_the_replay_rule():
    from jarvis.forward_tests import index_ibs
    d1 = D.resample(D.bars("US500"), "1D")
    c, h, l = d1["close"].to_numpy(), d1["high"].to_numpy(), d1["low"].to_numpy()
    ibs = (c - l) / np.where(h > l, h - l, np.nan)
    for i in _sample(len(d1)):
        if np.isnan(ibs[i]):
            continue
        s = index_ibs.signal(d1.iloc[i - 14:i + 1])
        assert s["entry"] == bool(ibs[i] < 0.25), d1.index[i]
        assert s["exit"] == bool(c[i] > h[i - 1] or ibs[i] > 0.75), d1.index[i]


def test_dipbuy_live_signal_matches_the_replay_rule():
    from jarvis.forward_tests import index_dipbuy
    d1 = D.resample(D.bars("NAS100"), "1D")
    c = d1["close"]
    m, sd = c.rolling(50, min_periods=50).mean(), c.rolling(50, min_periods=50).std()
    z = ((c - m) / sd).to_numpy()
    for i in _sample(len(d1)):
        s = index_dipbuy.signal(d1.iloc[i - 119:i + 1])
        assert s["entry"] == bool(z[i] < -2.5) and s["exit"] == bool(c.iloc[i] >= m.iloc[i]), d1.index[i]


def test_usdjpy_250_bar_window_agrees_with_the_full_history_supertrend():
    """SuperTrend is path dependent; the live 250-bar window restarts it 'up'. Measure the agreement."""
    from jarvis.forward_tests import usdjpy_carry
    h1 = D.resample(D.bars("USDJPY"), "1h")
    dirs, _, _ = BL.supertrend_band(h1)
    idx = _sample(len(h1), k=600, start=1000)
    agree = sum((usdjpy_carry.supertrend_signal(h1.iloc[i - 249:i + 1])["dir"] == 1) == (dirs[i] == 1) for i in idx)
    assert agree / len(idx) >= 0.99, f"live window agrees with the replay on {agree}/{len(idx)} bars"
