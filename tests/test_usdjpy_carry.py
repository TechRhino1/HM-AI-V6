"""forward_tests/usdjpy_carry.py: USDJPY H1 carry-aligned SuperTrend(10, 3.0) tests."""
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd

from jarvis.forward_tests import usdjpy_carry as ujc


def _h1_trend_df(n_down=30, n_up=25):
    p1 = 162.0 - np.linspace(0, 3.0, n_down)
    p2 = p1[-1] + np.linspace(0.2, 4.0, n_up)
    c = np.concatenate([p1, p2])
    return pd.DataFrame({
        "time": pd.date_range("2026-01-05", periods=len(c), freq="1h"),
        "open": c - 0.05, "high": c + 0.15, "low": c - 0.15, "close": c,
    })


def test_supertrend_flips_long_on_uptrend():
    df_down = _h1_trend_df(40, 0)
    assert ujc.supertrend_signal(df_down)["dir"] == -1
    df_up = _h1_trend_df(30, 25)
    sig = ujc.supertrend_signal(df_up)
    assert sig["dir"] == 1 and sig["entry"] is True and sig["stop_px"] < sig["close"]


def test_off_by_default(monkeypatch):
    from jarvis.config.settings import SETTINGS
    monkeypatch.setattr(SETTINGS.forward_tests, "usdjpy_carry", False, raising=False)
    assert ujc.build(object()) == []
    monkeypatch.setattr(SETTINGS.forward_tests, "usdjpy_carry", True, raising=False)
    assert len(ujc.build(SimpleNamespace(mode="demo"))) == 1


def test_leg_entered_prevents_reentry_and_exits_on_flip(tmp_path, monkeypatch):
    from jarvis.forward_tests import research_leads
    monkeypatch.setattr(research_leads, "forward_test_enabled", lambda o: True)

    df_up = _h1_trend_df(30, 25)
    frame = {"df": df_up}
    tick = {"ask": 160.52, "bid": 160.50, "age_s": 2.0}
    spec = {
        "name": "USDJPY#", "trade_contract_size": 100000.0, "volume_min": 0.01, "volume_max": 50.0,
        "volume_step": 0.01, "point": 0.001, "digits": 3, "trade_tick_value": 0.622, "trade_tick_size": 0.001,
    }
    sent = []
    monkeypatch.setattr(research_leads, "gated_forward_entry",
                        lambda o, sym, side, lots, stop, tp, ref, **kw:
                        sent.append((sym, side, lots, stop, kw.get("comment"))) or {"status": "BLOCKED", "reason": "test"})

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
    ft = ujc.USDJPYCarryForwardTest(orch, state_dir=str(tmp_path))
    monkeypatch.setattr(ft, "_symbol_info", lambda: None)
    ft.step()
    assert len(sent) == 1 and sent[0][0] == "USDJPY#" and sent[0][1] == "BUY" and sent[0][2] >= 0.01
    assert ft.state["leg_entered"] is True and ft.state["open"] is not None

    # Advancing H1 bar while stopped out on same +1 leg must NOT re-enter until SuperTrend flips -1
    tick["bid"] = ft.state["open"]["stop_px"] - 0.1
    ft._last_check = 0.0
    ft.step()
    assert ft.state["open"] is None and ft.state["leg_entered"] is True
    frame["df"] = pd.concat([df_up, pd.DataFrame({
        "time": [df_up["time"].iloc[-1] + pd.Timedelta(hours=1)],
        "open": [160.5], "high": [161.0], "low": [160.4], "close": [160.9],
    })], ignore_index=True)
    tick["bid"] = 160.9
    ft._last_check = 0.0
    ft.step()
    assert len(sent) == 1 and ft.state["open"] is None

    # Reversal bar flips SuperTrend to -1 -> leg_entered resets; next +1 leg can enter again
    df_rev = _h1_trend_df(30, 25)
    df_rev = pd.concat([df_rev, pd.DataFrame({
        "time": pd.date_range(df_rev["time"].iloc[-1] + pd.Timedelta(hours=1), periods=15, freq="1h"),
        "open": [157.0] * 15, "high": [157.2] * 15, "low": [155.0] * 15, "close": [155.2] * 15,
    })], ignore_index=True)
    frame["df"] = df_rev
    tick["bid"] = 155.20
    ft._last_check = 0.0
    ft.step()
    rows = [json.loads(x) for x in open(tmp_path / "usdjpy_carry_shadow.jsonl", encoding="utf-8")]
    assert len(rows) == 1 and rows[0]["stopped"] is True and ft.state["open"] is None and ft.state["leg_entered"] is False


def test_stop_moves_to_entry_at_plus_one_r(tmp_path, monkeypatch):
    from jarvis.forward_tests import research_leads
    monkeypatch.setattr(research_leads, "forward_test_enabled", lambda o: True)
    tick = {"ask": 160.52, "bid": 160.50, "age_s": 2.0}
    client = SimpleNamespace(get_tick=lambda s: tick, get_open_positions=lambda: [], resolve_symbol_name=lambda s: s)
    orch = SimpleNamespace(mode="demo", mt5_client=client, data_feed=SimpleNamespace(fetch_rates=lambda *a, **k: None))
    ft = ujc.USDJPYCarryForwardTest(orch, state_dir=str(tmp_path))
    monkeypatch.setattr(ft, "_symbol_info", lambda: None)
    ft.state["open"] = {"entry_ask": 160.0, "entry_utc": "2026-12-01T18:00:00+00:00", "entry_bar": "b",
                        "stop_px": 159.5, "r0": 0.5}

    tick["bid"] = 160.49  # below +1R: stop unchanged
    ft._check_stop()
    assert ft.state["open"]["stop_px"] == 159.5
    tick["bid"] = 160.50  # +1R reached: stop to entry
    ft._check_stop()
    assert ft.state["open"]["stop_px"] == 160.0
    tick["bid"] = 159.99  # retrace: closed at break-even, not at the original stop
    ft._check_stop()
    rows = [json.loads(x) for x in open(tmp_path / "usdjpy_carry_shadow.jsonl", encoding="utf-8")]
    assert ft.state["open"] is None and rows[0]["stopped"] is True and rows[0]["exit_bid"] == 159.99
