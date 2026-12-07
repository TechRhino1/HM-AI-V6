"""Regression tests for the corrections made while reviewing the 2026-12-07 hardening changes
(reports/WIP_REVIEW_2026-12-08.md)."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from jarvis.api.server import JarvisRequestHandler
from jarvis.execution.execution_engine import ExecutionEngine
from jarvis.execution.mt5_client import MT5Client
from jarvis.risk import trade_guard as tg


def _decision(order_type="MARKET", entry=1.1000):
    return SimpleNamespace(
        symbol="EURUSD", bias="BUY", entry_price=entry, stop_loss=1.0980, take_profit=1.1040,
        trade_style="SWING", order_type=order_type, timestamp=datetime.now(timezone.utc),
        context=SimpleNamespace(volatility=SimpleNamespace(atr=0.0020)), dispatch_vetoes=[], origin="arbiter",
    )


def test_failed_positions_read_never_leaves_a_stale_ok_flag():
    c = MT5Client.__new__(MT5Client)
    c.last_positions_ok = True  # a previous read succeeded

    def boom():
        raise RuntimeError("reconnect failed")
    c._reconnect_if_needed = boom
    with pytest.raises(RuntimeError):
        c.get_open_positions()
    assert c.last_positions_ok is False


def test_pre_send_requires_a_live_tick_on_a_live_client(monkeypatch):
    seen = {}

    def fake_verify(ctx, cfg=None):
        seen["require_live_tick"] = ctx.require_live_tick
        return {"outcome": tg.APPROVED, "ms": 0.0, "mode": "enforce", "reasons": []}
    monkeypatch.setattr(tg, "verify_pre_send", fake_verify)
    from jarvis.config.settings import SETTINGS
    monkeypatch.setattr(SETTINGS.verifier, "mode", "enforce", raising=False)
    eng = ExecutionEngine.__new__(ExecutionEngine)
    eng.mt5_client = SimpleNamespace(is_paper_or_offline=False, get_tick=lambda s: None,
                                     get_open_positions=lambda: [], last_positions_ok=True)
    eng.state_manager = SimpleNamespace(positions=[SimpleNamespace(symbol="GBPUSD")],
                                        account=SimpleNamespace(equity=500.0))
    eng._pre_send_verify(_decision(), 0.01, {})
    assert seen["require_live_tick"] is True  # is_paper_or_offline is a property, not a method


def test_pre_send_blocks_when_the_positions_read_failed(monkeypatch):
    monkeypatch.setattr(tg, "verify_pre_send", lambda ctx, cfg=None: pytest.fail("must not verify"))
    from jarvis.config.settings import SETTINGS
    monkeypatch.setattr(SETTINGS.verifier, "mode", "enforce", raising=False)
    eng = ExecutionEngine.__new__(ExecutionEngine)
    eng.mt5_client = SimpleNamespace(is_paper_or_offline=False, get_tick=lambda s: None,
                                     get_open_positions=lambda: [], last_positions_ok=False)
    eng.state_manager = SimpleNamespace(positions=[], account=SimpleNamespace(equity=500.0))
    res = eng._pre_send_verify(_decision(), 0.01, {})
    assert res is not None and res.get("status") != "SUCCESS"


def test_price_drift_skips_directional_limit_orders():
    far = _decision(order_type="BUY_LIMIT", entry=1.0900)  # 50 ATR from the tick
    ctx = tg.PreSendContext(decision=far, lots=0.01, spec={"point": 0.00001, "volume_min": 0.01},
                            tick={"bid": 1.1000, "ask": 1.1001, "age_s": 0.1}, positions=[],
                            equity=500.0, check_news=False)
    ok, *_ = tg._r_price_drift(ctx, SimpleNamespace(max_drift_atr=0.5))
    assert ok is True
    far.order_type = "MARKET"
    ok, *_ = tg._r_price_drift(ctx, SimpleNamespace(max_drift_atr=0.5))
    assert ok is False


def test_client_ip_uses_the_tunnel_appended_forwarded_entry():
    h = JarvisRequestHandler.__new__(JarvisRequestHandler)
    h.client_address = ("127.0.0.1", 55555)
    h.headers = {"Host": "x.example", "X-Forwarded-For": "6.6.6.6, 203.0.113.9"}
    assert h._effective_client_ip() == ("203.0.113.9", True)


def test_post_action_resync_skips_a_failed_positions_read():
    synced = []
    h = JarvisRequestHandler.__new__(JarvisRequestHandler)
    h.mt5_client = SimpleNamespace(get_open_positions=lambda: [], last_positions_ok=False,
                                   get_account_snapshot=lambda: "acct")
    h.state_manager = SimpleNamespace(sync_broker_state=lambda a, p: synced.append(p))
    h._resync_broker_state()
    assert synced == []
    h.mt5_client.last_positions_ok = True
    h._resync_broker_state()
    assert synced == [[]]  # a successful empty read is a real "flat"


# ── Phase 2 (audit 2026-12-08): one broker lock for every MetaTrader5 call ─────────────────────

def test_client_and_modules_share_one_broker_lock():
    from jarvis.execution import broker_lock
    assert MT5Client._shared_lock is broker_lock.SHARED


def test_locked_holds_the_shared_lock_during_the_call():
    from jarvis.execution import broker_lock
    from jarvis.market import smt_divergence
    seen = []
    assert broker_lock.locked(lambda x: seen.append(broker_lock.SHARED._is_owned()) or x, 7) == 7
    assert smt_divergence.locked(lambda: seen.append(broker_lock.SHARED._is_owned())) is None
    assert seen == [True, True]
    assert broker_lock.SHARED._is_owned() is False


def test_market_data_provider_lock_is_the_shared_lock():
    from jarvis.data import market_data_provider as mdp
    from jarvis.execution import broker_lock
    with mdp._MT5_LOCK:
        assert broker_lock.SHARED._is_owned() is True
    assert broker_lock.SHARED._is_owned() is False


def test_orchestrator_scores_setups_at_the_configured_risk():
    import inspect
    from jarvis.application import orchestrator
    src = inspect.getsource(orchestrator)
    assert "2.0 if active_equity < 250.0" not in src  # the old equity tiers disagreed with sizing above $500
