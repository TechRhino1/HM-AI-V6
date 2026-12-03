"""tools.research.counterfactual: EXECUTE counts as ready; gate attribution never double-counts a setup."""
import pandas as pd

from tools.research import counterfactual as cf


def test_execute_is_ready_wait_is_not():
    df = pd.DataFrame({"decision": ["EXECUTE", "WAIT", "NO_TRADE", "TRADE", "WAIT"],
                       "authorized": [False, False, False, False, True]})
    assert cf.is_ready(df).tolist() == [True, False, False, True, True]


def test_sole_failures_and_co_failures_are_separate():
    rej = pd.DataFrame({
        "failing": [("A",), ("A",), ("B",), ("A", "B"), ("A", "B", "C"), ()],
        "R": [1.0, -1.0, 2.0, -1.0, -1.0, 0.5],
    })
    out = cf.gate_attribution(rej)
    assert out["unique_rejected_setups"] == 6
    assert out["sole_failure"]["A"]["n"] == 2 and out["sole_failure"]["A"]["mean_R"] == 0.0
    assert out["sole_failure"]["B"]["n"] == 1 and out["sole_failure"]["B"]["mean_R"] == 2.0
    assert "C" not in out["sole_failure"]                      # C never failed alone
    assert out["co_failure_top_pairs"] == {"A + B": 2, "A + C": 1, "B + C": 1}
    # every setup appears in exactly one failure-count bucket
    assert sum(v["n"] for v in out["by_failure_count"].values()) == 6
