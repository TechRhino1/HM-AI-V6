"""forward_tests/index_ibs.py: D1 equity-index IBS<0.25 mean reversion, symbol-specific stops, shadow + real."""
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd

from jarvis.forward_tests import index_ibs as ibs


def _frame(bars):
    return pd.DataFrame({
        "time": pd.date_range("2026-01-05", periods=len(bars), freq="D"),
        "open": [b[0] for b in bars],
        "high": [b[1] for b in bars],
        "low": [b[2] for b in bars],
        "close": [b[3] for b in bars],
    })


def test_ibs_signal_entry_and_exit_rules():
    # Bar 0: normal day (high=102); Bar 1: closes near low (IBS=0.10 < 0.25) -> ENTRY
    df_in = _frame([(100, 102, 98, 100), (100, 101, 91, 92)])
    s_in = ibs.signal(df_in)
    assert s_in["entry"] is True and s_in["exit"] is False and abs(s_in["ibs"] - 0.1) < 1e-9

    # Bar 2: closes above Bar 1 high (101) -> EXIT
    df_out = _frame([(100, 102, 98, 100), (100, 101, 91, 92), (93, 103, 92, 102)])
    s_out = ibs.signal(df_out)
    assert s_out["exit"] is True and s_out["entry"] is False


def test_off_by_default(monkeypatch):
    from jarvis.config.settings import SETTINGS
    monkeypatch.setattr(SETTINGS.forward_tests, "index_ibs", False, raising=False)
    assert ibs.build(object()) == []
    monkeypatch.setattr(SETTINGS.forward_tests, "index_ibs", True, raising=False)
    assert len(ibs.build(SimpleNamespace(mode="demo"))) == 1


def test_shadow_stop_and_real_entry_us500(tmp_path, monkeypatch):
    from jarvis.config.settings import SETTINGS
    from jarvis.forward_tests import research_leads
    monkeypatch.setattr(research_leads, "forward_test_enabled", lambda o: True)
    monkeypatch.setattr(SETTINGS.forward_tests, "index_ibs_real", True, raising=False)

    frame = {"df": _frame([(100, 102, 98, 100), (100, 101, 91, 92), (92, 95, 90, 91)])}
    tick = {"ask": 7401.0, "bid": 7400.0, "age_s": 2.0}
    spec = {
        "name": "US500Cash#", "trade_contract_size": 1.0, "volume_min": 0.1, "volume_max": 50.0,
        "volume_step": 0.1, "point": 0.01, "digits": 2, "trade_tick_value": 0.01, "trade_tick_size": 0.01,
    }
    sent = {}
    monkeypatch.setattr(research_leads, "gated_forward_entry",
                        lambda o, sym, side, lots, stop, tp, ref, **kw:
                        sent.update(sym=sym, side=side, lots=lots, stop=stop, tp=tp, ref=ref, **kw)
                        or {"status": "BLOCKED", "reason": "test"})

    client = SimpleNamespace(
        get_tick=lambda s: tick,
        get_open_positions=lambda: [],
        get_account_snapshot=lambda: SimpleNamespace(equity=449.0, balance=449.0),
        get_symbol_trading_spec=lambda s: dict(spec),
        resolve_symbol_name=lambda s: s,
    )
    orch = SimpleNamespace(
        mode="demo", mt5_client=client,
        data_feed=SimpleNamespace(fetch_rates=lambda *a, **k: frame["df"]),
        circuit_breaker=SimpleNamespace(check_status=lambda: {"active": False}),
        drawdown_guard=SimpleNamespace(check_limits=lambda equity, balance: {"passed": True}),
    )
    ft = ibs.IndexIBSForwardTest(orch, symbols=("US500Cash#",), state_dir=str(tmp_path))
    monkeypatch.setattr(ft, "_symbol_info", lambda s: None)
    ft.step()
    assert sent["sym"] == "US500Cash#" and sent["lots"] == 0.1 and sent["comment"] == ibs.TAG
    stop_px = ft.state["open"]["US500Cash#"]["stop_px"]
    assert abs(stop_px - 7401.0 * (1.0 - 0.015)) < 1e-6

    # Price drops below 1.5% protective stop -> shadow closes as stopped
    tick["bid"] = stop_px - 5.0
    ft._last_check = 0.0
    ft.step()
    rows = [json.loads(x) for x in open(tmp_path / "index_ibs_shadow.jsonl", encoding="utf-8")]
    assert len(rows) == 1 and rows[0]["stopped"] is True and "US500Cash#" not in ft.state["open"]


def test_uk100_and_ger40_never_trade_real(tmp_path, monkeypatch):
    from jarvis.config.settings import SETTINGS
    from jarvis.forward_tests import research_leads
    monkeypatch.setattr(SETTINGS.forward_tests, "index_ibs_real", True, raising=False)
    sent = []
    monkeypatch.setattr(research_leads, "gated_forward_entry", lambda *a, **k: sent.append(a) or {"status": "FILLED"})
    ft = ibs.IndexIBSForwardTest(SimpleNamespace(mode="demo", mt5_client=None), state_dir=str(tmp_path))
    for sym in ("UK100Cash#", "GER40Cash#"):
        ft._real_entry(sym, 8000.0, 7800.0)  # returns before touching the (absent) MT5 client
    assert sent == [] and "US500Cash#" not in ibs.SHADOW_ONLY and "US100Cash#" not in ibs.SHADOW_ONLY


def test_fill_quality_uses_the_quote_before_sending():
    from jarvis.forward_tests.research_leads import fill_quality
    q = fill_quality("US500", "BUY", 7400.0, {"status": "FILLED", "price": 7401.2},
                     {"ask": 7400.9, "bid": 7400.3}, 38.44)
    assert q["requested_price"] == 7400.9 and q["fill_price"] == 7401.2 and q["fill_latency_ms"] == 38.4
    assert q["spread_at_fill"] is not None and q["spread_at_fill"] > 0
    q = fill_quality("US500", "SELL", 7400.0, {"status": "BLOCKED"}, None, 5.0)   # no quote, no fill: no crash
    assert q["requested_price"] == 7400.0 and q["fill_price"] is None


def test_market_closed_order_is_retried_until_filled_or_the_hour_is_over(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    sym, closed = "US500Cash#", {"status": "FAILED", "reason": "Market closed"}

    def run(results):
        tick = {"ask": 7401.0, "bid": 7400.0, "age_s": 2.0}
        ft = ibs.IndexIBSForwardTest(SimpleNamespace(mt5_client=SimpleNamespace(get_tick=lambda s: tick)),
                                     state_dir=str(tmp_path))
        calls = []
        monkeypatch.setattr(ft, "_alt_arm", lambda *a: None)
        monkeypatch.setattr(ft, "_real_entry", lambda s, ask, stop: calls.append((ask, stop)) or results.pop(0))
        ft.state["pending"][sym] = {"action": "BUY", "bar": "b", "at": datetime.now(timezone.utc).isoformat()}
        ft._act(sym)
        return ft, tick, calls

    ft, tick, calls = run([closed, closed, {"status": "FILLED"}])
    assert len(calls) == 1 and ft.state["open"][sym]["real_retry"] is True and not ft.state["pending"]
    tick["age_s"] = 999.0
    ft._act(sym)
    assert len(calls) == 1                                                # stale quote: wait
    tick.update(age_s=2.0, ask=7410.0)
    for _ in range(4):
        ft._act(sym)
    assert len(calls) == 3 and calls[-1] == (7410.0, 7410.0 * 0.985)      # live price, then no order once filled
    assert ft.state["open"][sym]["entry_ask"] == 7401.0                   # the paper entry is untouched

    ft, _, calls = run([closed])
    ft.state["open"][sym]["entry_utc"] = (datetime.now(timezone.utc) - timedelta(hours=1.1)).isoformat()
    ft._act(sym)
    assert len(calls) == 1 and ft.state["open"][sym]["real_retry"] is False

    ft, _, calls = run([{"status": "BLOCKED", "reason": "daily loss"}])   # a risk refusal is final
    ft._act(sym)
    assert len(calls) == 1
