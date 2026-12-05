"""The replay-versus-live report: a live would-send setup counts as tested when the replay took the
same symbol, style and side within the tolerance."""
import json

import pandas as pd

from tools.research import parity_report as P


def _frame(rows):
    df = pd.DataFrame(rows, columns=["symbol", "style", "side", "ts", "strategy"])
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return df


REPLAY = _frame([("XAUUSD", "DAY_TRADING", 1, "2026-12-01 10:00", "TREND_PULLBACK"),
                 ("EURUSD", "DAY_TRADING", -1, "2026-12-02 09:00", "TREND_PULLBACK"),
                 ("XAUUSD", "DAY_TRADING", 1, "2026-10-01 10:00", "TREND_PULLBACK")])      # before the window


def test_a_live_setup_is_matched_only_by_the_same_trade_in_the_replay():
    live = _frame([("XAUUSD", "DAY_TRADING", 1, "2026-12-01 12:30", "TREND_FOLLOWING"),       # 2.5h from the replay's
                   ("XAUUSD", "DAY_TRADING", 1, "2026-12-01 13:30", "TREND_FOLLOWING"),       # same standing setup
                   ("XAUUSD", "DAY_TRADING", -1, "2026-12-01 10:00", "CHOCH_STRUCTURAL_REVERSAL"),  # other side
                   ("EURUSD", "DAY_TRADING", -1, "2026-12-01 20:00", "TREND_FOLLOWING"),      # 13h away
                   ("EURUSD", "SCALP", -1, "2026-12-02 09:00", "TREND_PULLBACK"),             # other style
                   ("XAUUSD", "DAY_TRADING", 1, "2026-12-05 10:00", "TREND_FOLLOWING")])      # after the replay ends
    out = P.compare(REPLAY, live, days=15, tol_hours=4)
    assert (out["live"], out["matched"], out["match_pct"], out["replay"]) == (4, 1, 25.0, 2)
    day = out["by_style"]["DAY_TRADING"]
    assert (day["live"], day["matched"], day["replay"]) == (3, 1, 2)
    assert day["live_mix"]["strategies"] == {"TREND_FOLLOWING": 2, "CHOCH_STRUCTURAL_REVERSAL": 1}
    assert day["replay_mix"] == {"strategies": {"TREND_PULLBACK": 2}, "buy_pct": 50.0}
    assert out["by_style"]["SCALP"]["match_pct"] == 0.0 and out["window"] == "2026-11-17..2026-12-02"


def test_no_replay_or_no_live_setups_gives_no_percentage():
    assert P.compare(_frame([]), _frame([]))["status"] == "NO_REPLAY"
    out = P.compare(REPLAY, _frame([]))
    assert out["status"] == "NO_LIVE" and out["match_pct"] is None and out["replay"] == 2


def test_the_replay_trade_lists_are_read_from_the_cell_files(tmp_path):
    (tmp_path / "XAUUSD__DAY_TRADING.json").write_text(json.dumps({"symbol": "XAUUSD", "style": "DAY_TRADING", "trades": [
        {"type": "SELL", "open_time": "2026-12-01 10:00:00", "strategy": "StrategyType.TREND_PULLBACK"}]}), encoding="utf-8")
    df = P.replay_trades(str(tmp_path))
    assert df.iloc[0].to_dict() == {"symbol": "XAUUSD", "style": "DAY_TRADING", "side": -1,
                                    "ts": pd.Timestamp("2026-12-01 10:00", tz="UTC"), "strategy": "TREND_PULLBACK"}


def test_live_setups_keep_their_time_zone_so_they_compare_with_the_replay(tmp_path):
    scored = pd.DataFrame({"ts": pd.to_datetime(["2026-12-01 12:30"], utc=True), "symbol": ["XAUUSD"], "style": ["DAY_TRADING"],
                           "strategy": ["TREND_FOLLOWING"], "side": [1], "decision": ["EXECUTE"], "authorized": [True],
                           "paper": [False]})
    scored.to_parquet(tmp_path / "cf.parquet")
    out = P.compare(REPLAY, P.live_setups(str(tmp_path / "cf.parquet")))
    assert (out["live"], out["matched"]) == (1, 1)
