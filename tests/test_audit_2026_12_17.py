"""Faults found in the 2026-12-17 audit; each test failed before its fix."""
from types import SimpleNamespace as NS

from jarvis.ai import insights
from jarvis.markets import overview
from jarvis.observability import system_monitor as sm


def test_concentration_is_judged_by_risk_to_the_stop_not_by_lots():
    """0.05 lots of SOLUSD ($1.81 at risk) was called 75% of the exposure next to 0.017 USDJPY ($4.11)."""
    pos = [{"symbol": "USDJPY#", "type": "BUY", "volume": 0.017, "open_price": 162.086, "sl": 161.694},
           {"symbol": "SOLUSD#", "type": "SELL", "volume": 0.05, "open_price": 55.07, "sl": 58.69}]
    item = next(i for i in insights.rules({"equity": 422.0}, pos, {}) if i["id"] == "concentration")
    assert item["symbol"] == "USDJPY" and "open risk" in item["title"]


def test_latency_check_skips_routes_that_wait_for_an_ai_answer():
    """A 23 s AI summary put the engine's health on WARN although every other page took milliseconds."""
    def hist(slow, fast):
        return NS(samples=lambda: [{"suffix": "_bucket", "labels": {"route": r, "le": le}, "value": v} for r, le, v in
                                   (("/api/ai/review", "1", 0), ("/api/ai/review", "+Inf", slow),
                                    ("/api/telemetry", "1", fast), ("/api/telemetry", "+Inf", fast))])
    sm.hist_p95("audit17", 1000.0, hist(0, 0), 1800, skip=sm.AI_ROUTES)
    assert sm.hist_p95("audit17", 1060.0, hist(50, 10), 1800, skip=sm.AI_ROUTES) == 1.0


def test_engine_changes_quote_a_verdict_that_really_changed():
    """Was: 'BTCUSD D1_SWING WAIT → WAIT (now failing: ...)'."""
    same = {"symbol": "BTCUSD", "style": "D1_SWING", "from": "WAIT", "to": "WAIT", "now_failing": ["AI"]}
    moved = {"symbol": "ETHUSD", "style": "SWING", "from": "WAIT", "to": "EXECUTE", "now_failing": []}
    line = lambda ch: overview._verdict_example(ch)  # noqa: E731
    assert line([same, moved]) == ", e.g. ETHUSD SWING WAIT → EXECUTE"
    assert line([same]) == ", e.g. BTCUSD D1_SWING still WAIT (now failing: AI)"
    assert line([]) == ""


def test_gold_daily_break_follows_new_york_time_in_summer_and_winter():
    """The break is 23:59-01:05 broker time (New York + 7 h); it was fixed at the winter UTC hours all year."""
    from datetime import datetime, timezone

    from jarvis.market.sessions import SessionEngine

    def status(*a):
        return SessionEngine.get_market_trading_status("XAUUSD", datetime(*a, tzinfo=timezone.utc))["status"]
    broken = "CLOSED_DAILY_ROLLOVER"
    assert status(2026, 7, 15, 21, 30) == broken and status(2026, 7, 15, 22, 30) != broken   # summer: 20:58-22:06 UTC
    assert status(2026, 7, 15, 20, 57) != broken and status(2026, 7, 15, 22, 5) == broken
    assert status(2026, 12, 16, 22, 30) == broken and status(2026, 12, 16, 21, 30) != broken  # winter: 21:58-23:06 UTC
    assert status(2026, 12, 16, 23, 5) == broken and status(2026, 12, 16, 23, 6) != broken
    r = SessionEngine.get_market_trading_status("XAUUSD", datetime(2026, 7, 15, 21, 0, tzinfo=timezone.utc))
    assert r["next_open_utc"].startswith("2026-07-15T22:06")


def test_a_reversal_is_not_refused_because_of_the_trade_it_just_closed(monkeypatch):
    """The final check reads the state manager, which the broker sync refreshes only once a second: right after
    a stop-and-reverse it still listed the closed trade and refused the new one as a conflict."""
    import threading
    from unittest import mock

    from jarvis.application.orchestrator import JarvisOrchestrator
    from jarvis.application.state_manager import StateManager
    from jarvis.config.settings import SETTINGS
    from jarvis.data.schemas import PositionSnapshot
    from jarvis.risk import trade_guard as tg

    old = PositionSnapshot(ticket=1, symbol="XAUUSD", type="SELL", volume=0.01, open_price=4150.0, current_price=4162.0,
                           sl=4170.0, tp=4100.0, profit=-12.0, swap=0.0, commission=0.0,
                           open_time="2026-12-16T08:00:00+00:00", magic=888999, comment="HMA2_SWNG_TREN_DEMO")
    orch = JarvisOrchestrator.__new__(JarvisOrchestrator)
    orch.state_manager, orch.mt5_client, orch._last_execution_time = StateManager(), mock.MagicMock(), {}
    orch._execution_lock = threading.RLock()
    orch._is_own_position, orch._label_close = (lambda p: True), (lambda *a: None)
    orch.mt5_client.close_position.return_value = {"status": "CLOSED", "ticket": 1}
    orch.state_manager.update_positions([old])
    d = NS(symbol="XAUUSD", bias="BUY", model_confidence=0.9, expected_value=2.0, risk_reward_ratio=3.0,
           trade_style="SWING", adversarial_penalty=0.0, decision="EXECUTE")
    ctx = NS(current_price=4162.0, volatility=NS(atr=10.0), session=NS(is_prime_session=True))
    _, _, flipped = orch._apply_stop_and_reverse_if_eligible(d, ctx, [old], [old], "XAUUSD")
    assert flipped
    ok, *_ = tg._r_conflict(tg.PreSendContext(decision=d, lots=0.01, positions=orch.state_manager.positions), SETTINGS.verifier)
    assert ok


def test_a_fill_stays_in_the_risk_books_until_the_next_broker_sync():
    """Two symbols have filled 0.3 s apart; the first was in neither the reservations nor the open positions."""
    from jarvis.risk.risk_engine import RiskEngine

    now = [1000.0]
    risk = RiskEngine(is_backtest=True)
    risk.set_clock(lambda: now[0])
    risk.reserve_risk("EURUSD", 5.0)
    risk.commit_risk("EURUSD")
    assert risk.get_total_reserved_risk_usd() == 5.0
    now[0] += 2.5
    assert risk.get_total_reserved_risk_usd() == 0.0


def test_quarantine_pools_the_broker_name_with_the_canonical_symbol(monkeypatch):
    """Closes sit in the journal as XAUUSD and as GOLD.i#: each half stayed under the 20-trade minimum."""
    from jarvis.execution import strategy_quarantine as sq

    assert sq._canon("GOLD.i#") == sq._canon("XAUUSD") == "XAUUSD" and sq._canon("USDJPY#") == "USDJPY"
    monkeypatch.setattr("jarvis.config.runtime.is_offline", lambda: False)
    stats = {("XAUUSD", "TREND_PULLBACK"): (25, -0.5)}
    monkeypatch.setattr(sq, "_load_full", lambda *a, **k: (stats, {}))
    assert sq.is_quarantined("GOLD.i#", "TREND_PULLBACK") and sq.expectancy_state("GOLD.i#", "TREND_PULLBACK")["n"] == 25


def test_broker_clock_keeps_moving_at_the_weekend(monkeypatch):
    """It was the last EURUSD tick: on Saturday a crypto limit order got an expiry that had already passed."""
    import threading

    from jarvis.execution import mt5_client as mc

    ticks = {"EURUSD#": 1000, "BTCUSD#": 90000}
    monkeypatch.setattr(mc, "MT5_AVAILABLE", True)
    monkeypatch.setattr(mc, "mt5", NS(symbol_info_tick=lambda s: NS(time=ticks[s]) if s in ticks else None))
    c = NS(is_paper_or_offline=False, is_connected=True, _lock=threading.RLock())
    assert mc.MT5Client.get_broker_time(c) == 90000


def test_nse_is_not_open_before_nine(monkeypatch):
    """NSE still answers "Open" around 05:30 IST: 165 ledger trades were closed on quotes of a shut market."""
    from datetime import datetime

    from jarvis.markets.data import nse

    monkeypatch.setattr(nse.CLIENT, "get_json", lambda *a, **k: (
        {"marketState": [{"market": "Capital Market", "marketStatus": "Open"}]}, "https://www.nseindia.com"))
    for hour, is_open in ((5, False), (10, True)):
        monkeypatch.setattr(nse, "datetime", NS(now=lambda tz, h=hour: datetime(2026, 12, 16, h, 30, tzinfo=tz)))
        assert nse.market_status()["open"] is is_open


def test_switches_refuse_a_body_without_a_true_or_false(monkeypatch, tmp_path):
    """An unreadable body counted as "off" and switched the safety feature off."""
    from unittest.mock import MagicMock

    from jarvis.api import server
    from tests.test_risk_upgrade_2026_12_05 import _post

    flag = tmp_path / "off"
    monkeypatch.setattr(server, "ENGINE_KEEPALIVE_OFF", str(flag))
    saved = []
    monkeypatch.setattr("jarvis.config.settings.persist_governor_throttle", lambda on, author=None: saved.append(on) or True)
    for path in ("engine_keepalive", "set_governor_throttle"):
        assert _post(f"/api/action/{path}", {}, MagicMock())[0] == 400
    assert not flag.exists() and not saved


def test_the_day_window_includes_a_trade_opened_earlier_but_closed_inside_it(monkeypatch, tmp_path):
    """Overview's "closed today" missed every trade held longer than two days."""
    from datetime import datetime, timedelta, timezone

    from jarvis.data.database import SQLiteTradeDB

    db = SQLiteTradeDB(str(tmp_path / "t.db"))
    monkeypatch.setattr(db, "sync_mt5_history", lambda **k: None)
    ago = lambda d: (datetime.now(timezone.utc) - timedelta(days=d)).isoformat()  # noqa: E731
    with db._get_conn() as con:
        for ticket, opened, closed in ((1, 5, 0.2), (2, 9, 8)):
            con.execute("INSERT INTO executed_trades (ticket, symbol, timestamp, closed_at) VALUES (?, 'XAUUSD', ?, ?)",
                        (ticket, ago(opened), ago(closed)))
    assert [r["ticket"] for r in db.fetch_recent_trades(days=2)] == [1]
