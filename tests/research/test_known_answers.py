"""Known answers on the real 15-year MT5 history (outside the repo). Run: pytest -m research_data

They pin the harness to results already published in reports/ so a refactor cannot silently change a verdict.
"""
import json
import os

import pytest

pytestmark = pytest.mark.research_data

from tools.research import data as D  # noqa: E402

if not os.path.isdir(D.DATA_ROOT):
    pytest.skip(f"research data not found at {D.DATA_ROOT}", allow_module_level=True)

from tools.research import baselines as BL, replay as R, stats as S  # noqa: E402


def test_gold_asia_matches_lowtf_report():
    B = R.Bars("XAUUSD", D.bars("XAUUSD"))
    recs = R.run_trades(B, BL.gold_trades(B), {}, None, BL.GOLD_STOP)
    st = S.stats(R.book(B, recs))
    assert len(recs) == 3514 and st["t"] == pytest.approx(2.24, abs=0.05) and st["ho"] == pytest.approx(21.25, abs=0.1)


def test_ibs_us500_and_nas100_hold_on_mark_to_market():
    for sym, t in (("US500", 2.47), ("NAS100", 3.35)):
        m5 = D.bars(sym)
        B = R.Bars(sym, m5)
        st = S.stats(R.book(B, BL.run_ibs(B, D.resample(m5, "1D"), BL.IBS_STOPS[sym])))
        assert st["t"] == pytest.approx(t, abs=0.1), sym


def test_dipbuy_fresh_universe_book_t_is_095():
    """reports/FRESH_UNIVERSE_RESULTS_2026-12-01.md, reproduced with the lab's own code."""
    from tools import fresh_universe_test as F, strategy_lab as lab
    F.RESEARCH = os.path.join(D.DATA_ROOT, "research")
    F.SPECS = os.path.join(F.RESEARCH, "broker_specs_fresh.json")
    specs = json.load(open(F.SPECS, encoding="utf-8"))["symbols"]
    rule, dailies = F.RULES["R-IDX"], {}
    for s in rule["fresh"].split(","):
        if s in specs and os.path.exists(os.path.join(F.RESEARCH, F.folder(s), f"{F.folder(s)}_M5_5475d.parquet")):
            r = F.symbol_daily(s, specs[s], rule)
            if (r.index[-1] - r.index[0]).days / 365.25 >= F.MIN_YEARS:
                dailies[s] = r
    assert len(dailies) == 19 and lab.tstat(F.book(dailies)) == pytest.approx(0.95, abs=0.01)
