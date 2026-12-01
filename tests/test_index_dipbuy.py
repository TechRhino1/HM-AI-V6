"""forward_tests/index_dipbuy.py: same rule as the research, honest shadow accounting, off by default."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pandas as pd

from jarvis.forward_tests import index_dipbuy as idb
from tools import strategy_lab as lab


def _frame(closes, start="2026-01-05"):
    c = np.asarray(closes, float)
    return pd.DataFrame({"time": pd.date_range(start, periods=len(c), freq="D"), "open": c, "high": c + 1,
                         "low": c - 1, "close": c})


def _path():
    x = np.arange(260, dtype=float)
    c = 1000 + np.sin(x / 9) * 12 + x * 0.3
    c[120:126] -= np.array([25, 45, 60, 55, 40, 20])                 # a sharp dip, then recovery
    c[200:204] -= np.array([30, 50, 35, 10])
    return c


def test_signal_matches_the_researched_rule_bar_by_bar():
    df = _frame(_path())
    pos = np.maximum(lab.boll(df, 50, 2.5), 0.0)
    entries = exits = 0
    for i in range(60, len(df)):
        s = idb.signal(df.iloc[: i + 1])
        if pos[i] == 1 and pos[i - 1] == 0:
            assert s["entry"], i
            entries += 1
        if pos[i] == 0 and pos[i - 1] == 1:
            assert s["exit"], i
            exits += 1
    assert entries >= 2 and exits >= 2                                # the path really exercises the rule


def test_rollovers_weekdays_weekend_and_triple_day():
    utc = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    assert idb.rollovers(utc("2026-01-05 12:00"), utc("2026-01-06 12:00"), 3) == 1   # Mon -> Tue
    assert idb.rollovers(utc("2026-01-07 12:00"), utc("2026-01-08 12:00"), 3) == 3   # through Wednesday (triple)
    assert idb.rollovers(utc("2026-01-09 12:00"), utc("2026-01-12 12:00"), 3) == 1   # Fri -> Mon: one rollover
    assert idb.rollovers(utc("2026-01-05 12:00"), utc("2026-01-05 20:00"), 3) == 0   # same broker day


def test_shadow_result_pays_the_spread_and_swap():
    r = idb.shadow_result(entry_ask=100.0, exit_bid=101.0, nights=2, swap_long_frac=-0.0001)
    assert r["gross_pct"] == 1.0 and r["swap_pct"] == -0.02 and abs(r["net_pct"] - 0.98) < 1e-9


def test_off_by_default(monkeypatch):
    from jarvis.config.settings import SETTINGS
    monkeypatch.setattr(SETTINGS.forward_tests, "index_dipbuy", False, raising=False)   # settings.json may switch it on
    assert idb.build(object()) == []
    monkeypatch.setattr(SETTINGS.forward_tests, "index_dipbuy", True, raising=False)
    assert len(idb.build(SimpleNamespace(mode="demo"))) == 1


def test_shadow_round_trip_on_an_unregistered_index(tmp_path, monkeypatch):
    c = _path()
    i_entry = next(i for i in range(60, len(c)) if idb.signal(_frame(c[: i + 1]))["entry"])
    i_exit = next(i for i in range(i_entry + 1, len(c)) if idb.signal(_frame(c[: i + 1]))["exit"])
    frame = {"df": _frame(c[: i_entry + 1])}
    quotes = iter([{"bid": 990.0, "ask": 991.0, "age_s": 3.0}, {"bid": 1005.0, "ask": 1006.0, "age_s": 3.0}])
    client = SimpleNamespace(get_tick=lambda s: next(quotes), get_open_positions=lambda: [],
                             resolve_symbol_name=lambda s: s)
    orch = SimpleNamespace(mode="demo", mt5_client=client,
                           data_feed=SimpleNamespace(fetch_rates=lambda *a, **k: frame["df"]))
    monkeypatch.setattr(idb.IndexDipBuyForwardTest, "_symbol_info", lambda self, s: SimpleNamespace(
        swap_rollover3days=3, swap_long=-1.0, swap_mode=3, point=0.01, trade_contract_size=1.0))
    ft = idb.IndexDipBuyForwardTest(orch, symbols=("FRA40Cash#",), state_dir=str(tmp_path))
    ft.step()                                                          # entry signal -> shadow fill at the ask
    assert ft.state["open"]["FRA40Cash#"]["entry_ask"] == 991.0
    frame["df"] = _frame(c[: i_exit + 1])
    ft._last_check = 0.0
    ft.step()                                                          # exit signal -> shadow close at the bid
    rows = [json.loads(x) for x in open(tmp_path / "index_dipbuy_shadow.jsonl", encoding="utf-8")]
    assert len(rows) == 1 and rows[0]["entry_ask"] == 991.0 and rows[0]["exit_bid"] == 1005.0
    assert "FRA40Cash#" not in ft.state["open"] and not ft.state["pending"]
