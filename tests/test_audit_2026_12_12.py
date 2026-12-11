"""Audit 2026-12-12: fixes verified against the live journal and MT5 deal history.

1. The executor is decided by the deal that OPENED the position (48 + 18 desk rows were mislabelled
   because the engine's own closing deal carries its magic).
2. The journal stores canonical symbols (GOLD.i# and XAUUSD were two groups for the same trades).
3. A new order must fit the day's remaining loss budget (10 Dec: day ~-4.9%, a 4.9% min-lot gold
   order was authorised and the day closed ~-9.6% against a 5% cap).
4. /api/history no longer re-adds closing deals of positions the journal already holds.
5. The performance mode filter is case-insensitive (the dashboard sent LIVE/DEMO and matched 0 rows).
"""
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from jarvis.data.database import SQLiteTradeDB
from jarvis.risk.drawdown import DrawdownGuard


@pytest.fixture
def db(tmp_path):
    d = SQLiteTradeDB(db_path=str(tmp_path / "j.db"))
    yield d
    d.close()


def _sync(db, deals):
    fake = SimpleNamespace(history_deals_get=lambda *a, **k: deals, history_orders_get=lambda *a, **k: [],
                           account_info=lambda: SimpleNamespace(login=1, server="S", trade_mode=0))
    with patch("jarvis.data.database.broker_utc_offset", return_value=0):
        db._last_mt5_sync = 0.0
        db.sync_mt5_history(days=1, mt5_module=fake)


def _deal(pid, entry, magic, comment="", profit=0.0, t=1792501000):
    return SimpleNamespace(symbol="GOLD.i#", position_id=pid, entry=entry, type=0 if entry == 0 else 1, price=3728.0,
                           volume=0.01, profit=profit, swap=0.0, commission=0.0, time=t + entry,
                           magic=magic, comment=comment, reason=3 if entry else 0)


def _executor(db, pid):
    return db._get_conn().execute("SELECT executor FROM executed_trades WHERE position_id=?", (pid,)).fetchone()[0]


def test_executor_comes_from_the_opening_deal(db):
    _sync(db, [
        _deal(1, 0, 0), _deal(1, 1, 888999, "Close #1", -0.3),                        # terminal trade, engine flattened it
        _deal(2, 0, 888999, "HMAlgo2_ManualDesk"), _deal(2, 1, 888999, "[sl 3700]"),  # dashboard desk order
        _deal(3, 0, 888999, "HMA2_SWNG_TREN_DEMO"), _deal(3, 1, 0, "", 2.0),           # engine trade closed by hand
    ])
    assert (_executor(db, 1), _executor(db, 2), _executor(db, 3)) == ("MANUAL", "MANUAL_AI_ASSISTED", "BOT (AI)")


def test_a_sync_without_the_entry_deal_keeps_the_known_executor(db):
    db.log_trade(ticket=4, position_id=4, symbol="XAUUSD", action="BUY", entry=3728.0, sl=3700.0, tp=0.0,
                 volume=0.01, score=0, regime="X", ev=None, executor="MANUAL_AI_ASSISTED", origin="broker")
    _sync(db, [_deal(4, 1, 888999, "Close #4", -0.3)])                             # entry deal outside the window
    assert _executor(db, 4) == "MANUAL_AI_ASSISTED"


def test_journal_stores_the_canonical_symbol(db):
    db.log_trade(ticket=5, position_id=5, symbol="GOLD.i#", action="BUY", entry=3728.0, sl=3700.0, tp=0.0,
                 volume=0.01, score=0, regime="FORWARD_TEST", ev=None, origin="broker")
    assert db._get_conn().execute("SELECT symbol FROM executed_trades WHERE ticket=5").fetchone()[0] == "XAUUSD"


def test_order_must_fit_the_days_remaining_loss_budget():
    g = DrawdownGuard(max_daily_loss_pct=5.0)
    g.daily_start_equity = 468.0
    # 10 Dec 23:02 UTC: the day is -4.9% (not yet breached) and min-lot gold risks $21.76.
    assert g.daily_budget_breach(445.0, 21.76) is not None
    assert g.daily_budget_breach(468.0, 21.76) is None                 # a fresh day still fits a 4.6% order
    assert g.daily_budget_breach(445.0, 21.76, cap_pct=10.0) is None   # the recovery channel's own cap
    g.daily_start_equity = 0.0
    assert g.daily_budget_breach(445.0, 21.76) is None                 # no baseline yet: nothing to measure


def test_performance_mode_filter_ignores_case(db):
    from jarvis.analytics.performance import performance_report
    db.log_trade(ticket=6, position_id=6, symbol="EURUSD", action="BUY", entry=1.1, sl=1.09, tp=1.12, volume=0.01,
                 score=0, regime="X", ev=None, origin="broker", execution_mode="demo")
    conn = db._get_conn()
    conn.execute("UPDATE executed_trades SET realized_pnl=1.0, closed_at='2026-12-11T00:00:00+00:00' WHERE ticket=6")
    conn.commit()
    assert performance_report(db, execution_mode="DEMO")["closed_trades"] == 1


def test_history_does_not_re_add_a_journaled_position(db, monkeypatch):
    import jarvis.api.server as server
    db.log_trade(ticket=7, position_id=7, symbol="XAUUSD", action="BUY", entry=3728.0, sl=3700.0, tp=0.0,
                 volume=0.01, score=0, regime="X", ev=None, origin="broker")
    now = int(time.time())
    out = SimpleNamespace(ticket=99, position_id=7, entry=1, symbol="GOLD.i#", type=1, price=3700.0, volume=0.01,
                          profit=-28.0, commission=-0.1, swap=0.0, time=now, comment="[sl 3700]")
    orphan = SimpleNamespace(ticket=98, position_id=8, entry=1, symbol="GOLD.i#", type=1, price=3700.0, volume=0.01,
                             profit=-5.0, commission=-0.1, swap=-0.2, time=now + 7200, comment="")
    lock = SimpleNamespace(acquire=lambda **k: True, release=lambda: None)
    h = server.JarvisRequestHandler.__new__(server.JarvisRequestHandler)
    h.mt5_client = SimpleNamespace(is_connected=True, _shared_lock=lock, _history_utc_offset=7200,
                                   _history_deals_cache=(time.time(), [out, orphan], 1))
    sent = {}
    h._send_json = lambda obj, status_code=200: sent.setdefault("body", obj)
    monkeypatch.setattr("jarvis.data.database.TRADE_DB", db)
    with patch.dict("sys.modules", {"MetaTrader5": SimpleNamespace()}):
        h._get_history({"days": ["1"]})
    rows = sent["body"]
    assert not any(r["ticket"] == 99 for r in rows)      # the journaled position's own close, not re-added
    merged = [r for r in rows if r["ticket"] == 98]
    assert len(merged) == 1 and merged[0]["realized_pnl"] == pytest.approx(-5.3)   # net, like the journal
    assert merged[0]["symbol"] == "XAUUSD"
    assert merged[0]["closed_at"].startswith(time.strftime("%Y-%m-%dT%H", time.gmtime(now)))  # true UTC


def _day_down(guard, start):
    guard.reset_baselines(start)
    guard.max_weekly_loss_pct = 100.0
    guard._last_seen_date = guard._today()


def test_engine_authorisation_refuses_an_order_past_the_daily_budget():
    from jarvis.risk.risk_engine import RiskEngine
    from tests.test_phase_b_risk_enforcement import _mock_account, _mock_decision
    sym = {"volume_min": 0.01, "volume_max": 100.0, "volume_step": 0.01, "trade_contract_size": 100000.0, "digits": 5}
    re = RiskEngine(is_backtest=True)
    _day_down(re.drawdown_guard, 10000.0)
    fresh = re.authorize_execution(_mock_decision(), _mock_account(balance=10000.0, equity=10000.0), [], sym,
                                   entry_authorized_override=True)
    assert fresh["authorized"] is True
    _day_down(re.drawdown_guard, 10515.0)   # day already -4.9%
    late = re.authorize_execution(_mock_decision(), _mock_account(balance=10000.0, equity=10000.0), [], sym,
                                  entry_authorized_override=True)
    assert late["authorized"] is False and any(r.startswith("DAILY_LOSS_BUDGET") for r in late["reasons"])


def test_forward_test_authorisation_refuses_the_10_dec_gold_order():
    from jarvis.data.schemas import AccountSnapshot
    from jarvis.risk.risk_engine import RiskEngine
    eng = RiskEngine(mode="demo")
    acct = AccountSnapshot(login=1, server="s", balance=444.6, equity=444.6, margin=0.0,
                           free_margin=444.6, margin_level=0.0, leverage=1000)
    _day_down(eng.drawdown_guard, 467.5)    # 10 Dec 23:02 UTC: about -4.9% on the day
    res = eng.authorize_forward_test("XAUUSD", "BUY", 3688.1, 3666.37, 0.01, acct, [],
                                     symbol_info={"volume_min": 0.01}, strategy="FT_GAS")
    assert any(r.startswith("DAILY_LOSS_BUDGET") for r in res["reasons"])
    _day_down(eng.drawdown_guard, 444.6)    # the same order on a flat day is not refused by this gate
    res = eng.authorize_forward_test("XAUUSD", "BUY", 3688.1, 3666.37, 0.01, acct, [],
                                     symbol_info={"volume_min": 0.01}, strategy="FT_GAS")
    assert not any(r.startswith("DAILY_LOSS_BUDGET") for r in res["reasons"])


def test_profit_factor_is_undefined_without_a_loss(db):
    from jarvis.analytics.performance import performance_report
    db.log_trade(ticket=9, position_id=9, symbol="EURUSD", action="BUY", entry=1.1, sl=1.09, tp=1.12, volume=0.01,
                 score=0, regime="X", ev=None, origin="broker", execution_mode="demo")
    conn = db._get_conn()
    conn.execute("UPDATE executed_trades SET realized_pnl=2.0, closed_at='2026-12-11T00:00:00+00:00', "
                 "exit_reason='TAKE_PROFIT' WHERE ticket=9")
    conn.commit()
    assert performance_report(db, group_by="exit_reason")["groups"]["TAKE_PROFIT"]["profit_factor"] is None
