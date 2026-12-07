"""Targeted regression tests for core audit hardening fixes across Phases 1-5."""
from __future__ import annotations

import json
import types
from datetime import datetime, timezone
from types import SimpleNamespace
from urllib import error as urllib_error

import numpy as np
import pandas as pd
import pytest

from jarvis.api.remote_auth import RemoteAuthEngine
from jarvis.api.server import JarvisRequestHandler
from jarvis.backtesting.exit_geometry import ExitGeometry, ExitLeg, simulate_exit_geometry
from jarvis.execution.position_monitor import PositionMonitorEngine
from jarvis.intelligence.opportunity_arbiter import is_exec_ready
from jarvis.learning.walk_forward import walk_forward_optimize
from jarvis.markets.data import store as markets_store
from jarvis.risk.circuit_breaker import CircuitBreaker
from jarvis.risk.exposure import ExposureManager
from jarvis.risk.loss_cooldown import LossCooldownManager
from jarvis.risk.position_sizing import PositionSizer
from jarvis.risk import tail_risk, trade_guard as tg
from tools import hm_supervisor


def _handler(client_ip="127.0.0.1", headers=None, host_port=8501):
    h = JarvisRequestHandler.__new__(JarvisRequestHandler)
    h.client_address = (client_ip, 55555)
    base = {"Host": f"127.0.0.1:{host_port}"}
    if headers:
        base.update(headers)
    h.headers = base
    h.server = SimpleNamespace(server_port=host_port)
    return h


def test_server_effective_client_ip_and_proxy_local_bypass_blocked():
    proxied = _handler("127.0.0.1", {"CF-Connecting-IP": "203.0.113.5"})
    assert proxied._effective_client_ip() == ("203.0.113.5", True)
    assert proxied._is_local_request() is False

    bad_port_origin = _handler("127.0.0.1", {"Origin": "http://localhost:9999"}, host_port=8501)
    assert bad_port_origin._is_local_request() is False

    good_origin = _handler("127.0.0.1", {"Origin": "http://127.0.0.1:8501"}, host_port=8501)
    assert good_origin._is_local_request() is True


def test_remote_auth_does_not_leak_pending_status_on_wrong_password():
    ok, _msg = RemoteAuthEngine.register_user("pending_probe", "CorrectPass#99", client_ip="198.51.100.1")
    assert ok is True
    user, err = RemoteAuthEngine.verify_credentials("pending_probe", "WrongPass#1", client_ip="198.51.100.2", force_remote=True)
    assert user is None
    assert "pending" not in err.lower()
    user2, err2 = RemoteAuthEngine.verify_credentials("pending_probe", "CorrectPass#99", client_ip="198.51.100.3", force_remote=True)
    assert user2 is None
    assert "pending" in err2.lower()


def test_position_sizer_rejects_nonpositive_risk_pct():
    assert PositionSizer.calculate_lot_size(10000.0, 1.1000, 1.0950, 0.0, {"symbol": "EURUSD"}) == 0.0
    assert PositionSizer.calculate_lot_size(10000.0, 1.1000, 1.0950, -0.5, {"symbol": "EURUSD"}) == 0.0


def test_exposure_manager_handles_int_mt5_side_without_crashing():
    em = ExposureManager()
    acct = SimpleNamespace(equity=10000.0, balance=10000.0, margin=100.0)
    pos = SimpleNamespace(symbol="EURUSD", type=0, volume=0.1, open_price=1.1000, sl=1.0950, current_price=1.1010, comment="")
    res = em.check_exposure("GBPUSD", [pos], acct)
    assert "passed" in res and res["open_positions"] == 1


def test_trade_guard_handles_int_position_type_and_live_missing_tick():
    d = SimpleNamespace(
        symbol="EURUSD", bias="BUY", entry_price=1.1000, stop_loss=1.0980, take_profit=1.1040,
        trade_style="SWING", order_type="MARKET", timestamp=datetime.now(timezone.utc),
        context=SimpleNamespace(volatility=SimpleNamespace(atr=0.0020)), dispatch_vetoes=[],
    )
    pos_buy_int = SimpleNamespace(symbol="EURUSD", type=0, comment="")
    ctx_missing_tick = tg.PreSendContext(
        decision=d, lots=0.01, spec={"point": 0.00001, "trade_stops_level": 10, "volume_min": 0.01},
        tick=None, positions=[pos_buy_int], equity=10000.0, check_news=False, require_live_tick=True,
    )
    res = tg.verify_pre_send(ctx_missing_tick)
    failed = {r["rule"] for r in res["reasons"] if not r["ok"]}
    assert "stale_data" in failed
    assert "conflict" not in failed  # int 0 == BUY matches decision.bias


def test_circuit_breaker_velocity_records_symbol_loss_and_streak_probe():
    t = [1000.0]
    cb = CircuitBreaker(db_path="", clock=lambda: t[0], consecutive_loss_limit=6)
    for _ in range(3):
        t[0] += 10.0
        cb.record_trade_result(is_win=False, symbol="EURUSD", regime="RANGE", r_multiple=-1.0)
    assert cb.is_tripped is True
    assert cb.symbol_losses.get("EURUSD") == 3
    assert cb.is_symbol_paused("EURUSD") is True
    t[0] += cb._get_adaptive_cooldown() + 1.0
    assert cb.check_status()["active"] is False
    # Streak resumes at 0.25x probe for limit=6 as well (streak=3 -> 0.45 or 5 -> 0.25)
    cb.consecutive_losses = 5
    assert cb.get_streak_risk_multiplier() == 0.25


def test_loss_cooldown_respects_injected_clock_and_4th_loss():
    t = [1_700_000_000.0]
    lc = LossCooldownManager(clock=lambda: t[0])
    for _ in range(4):
        lc.record_trade_result(-10.0, False, "EURUSD", current_date="2023-11-14")
    assert lc.cooldown_expiry_global == pytest.approx(t[0] + 900.0)
    assert lc.cooldown_bars_remaining == 2


def test_tail_risk_handles_epoch_second_daily_bars():
    n = 80
    times = np.arange(1_700_000_000, 1_700_000_000 + n * 86400, 86400)
    closes = 1.1000 + 0.001 * np.sin(np.arange(n))
    df = pd.DataFrame({"time": times, "close": closes})
    tail_risk._memo.clear()
    out = tail_risk.book_tail_risk([SimpleNamespace(symbol="EURUSD", type="BUY", volume=0.1, sl=1.09, open_price=1.10)], lambda s: df, 10000.0)
    assert out["days"] >= 60 and out["es_usd"] is not None


def test_exit_geometry_records_nonzero_tp_leg_pct():
    class _Bars:
        n = 3
        high = np.array([100.0, 100.5, 103.5])
        low = np.array([99.5, 99.8, 100.2])
        close = np.array([100.0, 100.3, 103.0])
        open = np.array([100.0, 100.0, 100.5])
        atr = np.array([0.5, 0.5, 0.5])

    geom = ExitGeometry(mode="fixed_tp", tp_r=2.0, legs=(ExitLeg(pct=1.0, r=None),), max_bars=10)
    res = simulate_exit_geometry(bars=_Bars(), entry_idx=0, side="BUY", fill=100.0, sl_initial=99.0, geom=geom)
    assert res["exit_reason"] == "TP"
    assert res["n_legs"] == 1
    assert res["legs"][0]["pct"] == pytest.approx(1.0)


def test_emergency_breakeven_never_loosens_tight_stop():
    pm = PositionMonitorEngine.__new__(PositionMonitorEngine)
    pos = SimpleNamespace(type="BUY", open_price=100.0, sl=105.0)
    # Price at 105.05 -> cand = 104.95, must not loosen SL below 105.0
    assert pm._emergency_breakeven(pos, c_price=105.05, atr=1.0, current_sl=105.0) == 105.0


def test_walk_forward_optimize_supports_fit_fn():
    X = np.arange(100.0).reshape(50, 2)
    y = (np.arange(50) % 2).astype(int)
    seen_fit = []

    def fit_fn(params, Xtr, ytr):
        seen_fit.append(len(ytr))
        return params["k"]

    out = walk_forward_optimize(
        [{"k": 1}, {"k": 2}],
        lambda model, Xte, yte: float(model),
        X, y, n_splits=3, fit_fn=fit_fn,
    )
    assert out["best_params"]["k"] == 2
    assert len(seen_fit) > 0 and all(n > 0 for n in seen_fit)


def test_arbiter_exec_ready_accepts_directional_limits():
    dobj = SimpleNamespace(bias="BUY", order_type="BUY_LIMIT")
    cand = SimpleNamespace(
        is_actionable=True, setup_grade="GRADE A", decision_obj=dobj,
        bias="BUY", expected_value=0.6, risk_reward_ratio=2.0,
    )
    assert is_exec_ready(cand, "EXECUTE", 0) is True


def test_markets_store_autoclose_conn():
    with markets_store._db() as con:
        con.execute("SELECT 1").fetchone()
    with pytest.raises(Exception):
        con.execute("SELECT 1")


def test_supervisor_fetch_health_returns_none_on_non_json_http_error(monkeypatch):
    def _boom(*args, **kwargs):
        raise urllib_error.HTTPError("http://127.0.0.1:8501/health", 503, "Service Unavailable", {}, types.SimpleNamespace(read=lambda: b"<html>503</html>", close=lambda: None))

    monkeypatch.setattr(hm_supervisor.urllib_request, "urlopen", _boom)
    assert hm_supervisor.fetch_health("http://127.0.0.1:8501/health") is None
