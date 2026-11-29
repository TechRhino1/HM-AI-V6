"""profile.score_col -> the DecisionObject attribute signal_scan recorded under that column.

Shared by live (orchestrator) and the backtest engine so both gate on the same score."""
CALIBRATED_SCORE_ATTR = {"score": "model_confidence", "master_score": "master_confluence_score",
                         "dissection_score": "dissection_score"}


def calibrated_score(decision, profile) -> float:
    """The score the profile's threshold was calibrated on, read off ``decision``."""
    attr = CALIBRATED_SCORE_ATTR.get(getattr(profile, "score_col", "score"), "model_confidence")
    return float(getattr(decision, attr, 0.0) or 0.0)
