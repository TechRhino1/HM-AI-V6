"""Daily calibration (plan approved 2026-12-05): the paper record, the fixed switch-on / earn / stop
rules, and the engine side, which can only refuse and only on the demo engine."""
import json
from types import SimpleNamespace

import pytest

from jarvis.application.orchestrator import JarvisOrchestrator
from jarvis.backtesting import exit_geometry as EG
from jarvis.config.settings import SETTINGS
from jarvis.forward_tests import modes as M
from jarvis.intelligence import auto_style, calibration as C
from jarvis.observability import decision_journal as DJ

TODAY = "2026-12-20"


def _rows(symbol, style, values, *, paper=True, cal_refuse=None, day="2026-12-10", ready=True):
    return [{"symbol": symbol, "style": style, "R": v, "ts": f"{day}T{i % 24:02d}:00:00+00:00", "ready": ready,
             "paper": paper, "win_prob": 0.6, "cal_refuse": cal_refuse} for i, v in enumerate(values)]


def _alt(n, a, b):
    return [a if i % 2 == 0 else b for i in range(n)]


@pytest.fixture
def cal_file(tmp_path, monkeypatch):
    """Write a calibration file the engine side reads; returns the writer."""
    p = tmp_path / "latest.json"
    monkeypatch.setattr(C, "path", lambda: str(p))
    monkeypatch.setattr(SETTINGS.trading, "calibration", "auto")
    monkeypatch.setattr(M, "_ENGINE", SimpleNamespace(mode="demo"))

    def write(**payload):
        p.write_text(json.dumps(payload), encoding="utf-8")
        C._CACHE.update(mtime=None, data={})
    yield write
    C._CACHE.update(mtime=None, data={})


def test_a_small_cell_is_pulled_toward_its_style_and_refused_when_not_positive():
    rows = _rows("EURUSD", "DAY_TRADING", _alt(40, -1.0, 0.4)) + _rows("XAUUSD", "DAY_TRADING", [1.0, 1.0])
    payload, _ = C.build(rows, None, TODAY)
    gold, eur = payload["cells"]["XAUUSD|DAY_TRADING"], payload["cells"]["EURUSD|DAY_TRADING"]
    assert gold["mean_r"] == 1.0 and gold["edge"] < 0 and gold["refuse"] is True   # 2 wins do not beat 40 trades of the style
    assert eur["refuse"] is True and payload["styles"]["DAY_TRADING"]["n"] == 42
    assert payload["start"] == TODAY and payload["switch"]["enforce"] is False


def test_a_style_with_too_few_trades_gives_no_verdict():
    payload, _ = C.build(_rows("EURUSD", "SWING", [-1.0] * 10), None, TODAY)
    assert payload["cells"]["EURUSD|SWING"]["edge"] is None and payload["cells"]["EURUSD|SWING"]["refuse"] is False


@pytest.mark.parametrize("n, win, switched", [(99, 0.30, False), (100, 0.30, True), (100, 0.35, False)])
def test_calibration_switches_on_only_at_100_refused_losers_with_t_below_minus_2(n, win, switched):
    vals = _alt(n, -0.5, win)
    assert (C.stats(vals)["t"] <= C.ON_T) == (win == 0.30)            # 0.30 gives t -2.5, 0.35 gives t -1.8
    payload, events = C.build(_rows("EURUSD", "DAY_TRADING", vals, cal_refuse=True), {"start": "2026-12-05"}, TODAY)
    assert payload["switch"]["enforce"] is switched
    assert [e["event"] for e in events if e["event"] == "calibration_switch"] == (["calibration_switch"] if switched else [])


def test_refused_trades_before_the_start_day_or_without_a_verdict_do_not_count():
    old = _rows("EURUSD", "DAY_TRADING", _alt(100, -0.5, 0.3), cal_refuse=True, day="2026-12-01")
    unknown = _rows("EURUSD", "DAY_TRADING", _alt(100, -0.5, 0.3), cal_refuse=None)
    payload, _ = C.build(old + unknown, {"start": "2026-12-05"}, TODAY)
    assert payload["switch"] == {**payload["switch"], "enforce": False, "refused_n": 0}


def test_calibration_switches_off_again_when_the_last_100_refused_trades_made_money():
    prev = {"start": "2026-12-05", "switch": {"enforce": True}}
    winners = _rows("EURUSD", "DAY_TRADING", _alt(100, 0.6, -0.2), cal_refuse=True)
    payload, events = C.build(winners, prev, TODAY)
    assert payload["switch"]["enforce"] is False and events[-1] == {**events[-1], "event": "calibration_switch", "enforce": False}
    payload, _ = C.build(_rows("EURUSD", "DAY_TRADING", _alt(100, 0.3, -0.25), cal_refuse=True), prev, TODAY)
    assert payload["switch"]["enforce"] is True                         # positive but t under 2: stays on


@pytest.mark.parametrize("n, loss, earns", [(39, -0.3, False), (40, -0.3, True), (40, -0.5, False)])
def test_a_cell_earns_real_orders_only_at_40_paper_trades_with_t_of_2_5(n, loss, earns):
    vals = _alt(n, 1.0, loss)
    assert (C.stats(vals)["t"] >= C.EARN_T) == (loss == -0.3)
    payload, events = C.build(_rows("XAUUSD", "DAY_TRADING", vals), {"start": "2026-12-05"}, TODAY)
    assert ("XAUUSD|DAY_TRADING" in payload["earned"]) is earns
    assert payload["cells"]["XAUUSD|DAY_TRADING"]["state"] == ("earned" if earns else "paper")
    assert [e["event"] for e in events] == (["cell_earned"] if earns else [])


def test_history_that_was_never_a_paper_row_cannot_earn():
    payload, _ = C.build(_rows("XAUUSD", "DAY_TRADING", _alt(60, 1.0, -0.3), paper=False), {"start": "2026-12-05"}, TODAY)
    assert payload["earned"] == {} and payload["cells"]["XAUUSD|DAY_TRADING"]["paper_n"] == 0


def test_an_earned_cell_that_loses_10_real_trades_goes_back_to_paper_and_must_earn_again():
    prev = {"start": "2026-12-05", "earned": {"XAUUSD|DAY_TRADING": {"since": "2026-12-12"}}}
    rows = _rows("XAUUSD", "DAY_TRADING", _alt(60, 1.0, -0.3))
    kept, _ = C.build(rows, prev, TODAY, live_r=lambda s, st, since: (9, -0.5))
    assert "XAUUSD|DAY_TRADING" in kept["earned"]
    payload, events = C.build(rows, prev, TODAY, live_r=lambda s, st, since: (10, -0.11))
    assert payload["earned"] == {} and payload["earn_from"] == {"XAUUSD|DAY_TRADING": TODAY}
    assert payload["cells"]["XAUUSD|DAY_TRADING"]["paper_n"] == 0 and events[0]["event"] == "cell_stopped"


def test_reliability_is_measured_and_compared_with_always_guessing_the_average():
    rel = C.reliability([(0.75, -1.0)] * 30 + [(0.75, 1.0)] * 10 + [(0.35, 1.0)] * 10 + [(0.35, -1.0)] * 10)
    hi = [b for b in rel["bins"] if b["lo"] == 0.7][0]
    assert hi == {"lo": 0.7, "hi": 1.0, "n": 40, "predicted": 0.75, "actual": 0.25}
    assert rel["n"] == 60 and rel["brier"] > rel["brier_base"]          # worse than the base rate


# ── Engine side ──────────────────────────────────────────────────────────────

CELLS = {"EURUSD|DAY_TRADING": {"n": 50, "edge": -0.12, "refuse": True},
         "XAUUSD|DAY_TRADING": {"n": 50, "edge": 0.2, "refuse": False}}


def test_calibration_refuses_only_when_switched_on_and_only_on_the_demo_engine(cal_file, monkeypatch):
    cal_file(cells=CELLS, switch={"enforce": False})
    assert C.shadow_refuses("EURUSD", "DAY_TRADING") is True and C.refusal("EURUSD", "DAY_TRADING") is None
    cal_file(cells=CELLS, switch={"enforce": True})
    assert C.refusal("EURUSD", "DAY_TRADING").startswith("CALIBRATED_EV_BELOW_MIN")
    assert C.refusal("XAUUSD", "DAY_TRADING") is None
    monkeypatch.setattr(SETTINGS.trading, "calibration", "shadow")
    assert C.refusal("EURUSD", "DAY_TRADING") is None
    monkeypatch.setattr(SETTINGS.trading, "calibration", "auto")
    monkeypatch.setattr(M, "_ENGINE", SimpleNamespace(mode="live"))
    assert C.refusal("EURUSD", "DAY_TRADING") is None


def test_a_cell_with_no_record_takes_its_styles_mean_and_no_file_means_no_verdict(cal_file):
    assert C.shadow_refuses("EURUSD", "DAY_TRADING") is None and C.refusal("EURUSD", "DAY_TRADING") is None
    cal_file(cells={}, styles={"DAY_TRADING": {"n": 93, "mean_r": -0.13}, "SWING": {"n": 5, "mean_r": -0.5}})
    assert C.shadow_refuses("GBPUSD", "DAY_TRADING") is True and C.shadow_refuses("GBPUSD", "SWING") is None


@pytest.mark.calibrated_exits  # the real deployment_refusal, not conftest's stub
def test_calibration_never_lets_through_what_the_gate_refuses(cal_file, monkeypatch):
    cal_file(cells=CELLS, switch={"enforce": True})
    monkeypatch.setattr(EG, "_gate_refusal", lambda s, st=None: "STYLE_HOLDOUT_GATE: no evidence")
    assert EG.deployment_refusal("XAUUSD", "DAY_TRADING") == "STYLE_HOLDOUT_GATE: no evidence"
    monkeypatch.setattr(EG, "_gate_refusal", lambda s, st=None: None)
    assert EG.deployment_refusal("XAUUSD", "DAY_TRADING") is None
    assert EG.deployment_refusal("EURUSD", "DAY_TRADING").startswith("CALIBRATED_EV_BELOW_MIN")
    assert EG.deployment_refusal("EURUSD") is None                     # no style: the symbol-level read is unchanged


@pytest.mark.calibrated_exits
def test_an_earned_cell_is_an_override_on_probation_on_demo_only(cal_file, monkeypatch):
    cal_file(cells=CELLS, switch={"enforce": True}, earned={"EURUSD|DAY_TRADING": {"since": "2026-12-12"}})
    assert C.earned("EURUSD", "DAY_TRADING") is True and C.earned("XAUUSD", "DAY_TRADING") is False
    assert C.refusal("EURUSD", "DAY_TRADING") is None                        # its own paper record outranks the pooled read
    assert C.earned_overrides({"EURUSD"}) == [{"symbol": "EURUSD", "style": "DAY_TRADING", "since": "2026-12-12",
                                               "stop_after_trades": 10, "stop_below_r": -0.10, "reason": "earned on paper"}]
    assert any(o["reason"] == "earned on paper" for o in EG._overrides_for("EURUSD"))
    monkeypatch.setattr(M, "_ENGINE", SimpleNamespace(mode="live"))
    assert C.earned("EURUSD", "DAY_TRADING") is False and C.earned_overrides({"EURUSD"}) == []
    assert not any(o.get("reason") == "earned on paper" for o in EG._overrides_for("EURUSD"))


# ── Paper record ─────────────────────────────────────────────────────────────

def _candidate(symbol="EURUSD", style="SCALP", action="EXECUTE", vetoes=(), utility=1.0):
    d = SimpleNamespace(decision=action, bias="BUY", order_type="MARKET", dispatch_vetoes=list(vetoes),
                        quality_gate=SimpleNamespace(failing_reasons=[], softened_gates=[]), model_confidence=0.6,
                        waiting_reasons=[], min_confidence=0.0)
    return SimpleNamespace(symbol=symbol, trade_style=style, strategy="TREND_PULLBACK", bias="BUY", entry_price=1.1,
                           stop_loss=1.09, take_profit=1.12, risk_reward_ratio=2.0, expected_value=0.5,
                           setup_grade="GRADE A", is_actionable=True, decision_obj=d, utility_score=utility, regime="TREND")


@pytest.fixture
def journal(tmp_path, monkeypatch):
    monkeypatch.setattr(DJ, "_dir", lambda: str(tmp_path))
    monkeypatch.setattr("jarvis.config.runtime.is_offline", lambda: False)
    for k in [k for k in DJ._LAST if k and k[0] == "PAPER"]:
        DJ._LAST.pop(k)

    def rows():
        return [json.loads(line) for f in tmp_path.glob("decisions_*.jsonl") for line in f.read_text().splitlines()]
    return rows


def test_would_send_setups_are_journaled_once_an_hour_and_vetoed_ones_are_not(journal, cal_file):
    cal_file(cells=CELLS, switch={"enforce": False})
    orch = JarvisOrchestrator.__new__(JarvisOrchestrator)
    orch.mode = "demo"
    ranked = [_candidate(style="DAY_TRADING"), _candidate(style="DAY_TRADING"),
              _candidate("XAUUSD", vetoes=["SESSION_BLACKOUT"]), _candidate("GBPUSD", action="NO_TRADE")]
    orch._journal_paper(ranked)
    orch._journal_paper(ranked)
    rows = journal()
    assert len(rows) == 1
    assert rows[0] == {**rows[0], "kind": "paper", "decision": "PAPER_READY", "symbol": "EURUSD", "style": "DAY_TRADING",
                       "bias": "BUY", "entry": 1.1, "sl": 1.09, "tp": 1.12, "win_prob": 0.6, "cal_refuse": True,
                       "regime": None}
    assert "news_min" in rows[0]            # minutes since the last high-impact release, or None


def test_the_scorer_counts_a_paper_row_as_ready_and_keeps_it_over_the_plain_row(tmp_path, monkeypatch):
    from tools.research import counterfactual as CF
    d = tmp_path / "data" / "decisions"
    d.mkdir(parents=True)
    base = {"symbol": "EURUSD", "style": "SCALP", "strategy": "TREND_PULLBACK", "bias": "BUY", "entry": 1.1,
            "sl": 1.09, "tp": 1.12}
    (d / "decisions_20261210.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {**base, "ts": "2026-12-10T10:01:00Z", "decision": "WAIT", "authorized": False},
        {**base, "ts": "2026-12-10T10:02:00Z", "decision": "PAPER_READY", "kind": "paper", "cal_refuse": True,
         "win_prob": 0.6},
        {"kind": "dispatch", "symbol": "EURUSD", "style": "SCALP", "bias": "BUY", "ts": "2026-12-10T10:03:00Z"}]),
        encoding="utf-8")
    monkeypatch.setattr(CF, "REPO", str(tmp_path))
    df = CF.setups("2026-12-01")
    assert len(df) == 1 and bool(df["paper"].iloc[0]) and bool(CF.is_ready(df).iloc[0])
    assert df["cal_refuse"].iloc[0] is True


def test_a_scalp_candidate_the_gate_refuses_does_not_change_the_pick_of_another_style():
    day, scalp = _candidate(style="DAY_TRADING", utility=0.5), _candidate(style="SCALP", utility=5.0)
    refuse_scalp = lambda c: "refused_by_gate" if c.trade_style == "SCALP" else None  # noqa: E731
    with_scalp = auto_style.choose("EURUSD", [scalp, day], [], allowed=refuse_scalp)
    without = auto_style.choose("EURUSD", [day], [], allowed=refuse_scalp)
    assert with_scalp["pick"] is day and without["pick"] is day


def test_an_unearned_paper_style_stays_out_of_dispatch(cal_file):
    cal_file(cells=CELLS, switch={"enforce": False})
    assert C.earned("EURUSD", "SCALP") is False


# ── Read models ──────────────────────────────────────────────────────────────

def test_the_style_list_carries_each_symbols_record(cal_file, tmp_path):
    cal_file(cells={"EURUSD|SCALP": {"n": 50, "mean_r": -0.1, "edge": -0.12, "refuse": True, "paper_n": 7,
                                       "paper_mean_r": 0.1, "paper_t": 0.4, "state": "paper"},
                    "EURUSD|SWING": {"n": 3, "mean_r": 0.2, "edge": None, "refuse": False, "state": "paper"}})
    scalp = [r for r in M.legacy_status(str(tmp_path / "none.json")) if r["module"] == "legacy:SCALP"][0]
    assert scalp["cells"] == [{"symbol": "EURUSD", "n": 50, "mean_r": -0.1, "win_rate": None, "edge": -0.12,
                               "refuse": True, "paper_n": 7, "paper_mean_r": 0.1, "paper_t": 0.4, "state": "paper"}]


def test_the_style_chart_uses_the_one_at_a_time_count(cal_file, tmp_path):
    cal_file(cells={}, styles={"SCALP": {"n": 38, "mean_r": -0.41, "t": -2.2, "win_rate": 0.237}})
    scalp = [r for r in M.legacy_status(str(tmp_path / "none.json")) if r["module"] == "legacy:SCALP"][0]
    assert scalp["counterfactual"]["engine_ready"] == {"n": 38, "mean_R": -0.41, "win_pct": 23.7}


def test_the_calibration_endpoint_returns_measured_values_only(cal_file):
    import jarvis.api.intelligence_api as mod
    from jarvis.api.intelligence_api import INTELLIGENCE
    out = {}
    old = mod._json
    mod._json = lambda h, p, c=200: out.update(p)
    try:
        INTELLIGENCE.handle_get("/api/intelligence/calibration", {}, object())
        assert out["status"] == "NO_DATA" and out["reliability"] == {}
        assert not {"brier_score", "ece", "calibration_status", "calibration_bins"} & set(out)
        rel = C.reliability([(0.75, -1.0)] * 30 + [(0.35, 1.0)] * 30)
        cal_file(reliability=rel, switch={"enforce": False, "refused_n": 12}, styles={"SCALP": {"n": 60}},
                 scored={"run_at": "2026-12-20T03:30:00Z"}, start="2026-12-05")
        INTELLIGENCE.handle_get("/api/intelligence/calibration", {}, object())
        assert out["status"] == "OK" and out["reliability"] == rel and out["switch"]["refused_n"] == 12
        assert out["run_at"] == "2026-12-20T03:30:00Z" and out["setting"] == "auto"
    finally:
        mod._json = old


def test_a_standing_setup_seen_every_hour_is_one_trade():
    """Eleven journal rows of one open position count once; the next trade after its exit counts again."""
    rows = [{"symbol": "NZDUSD", "style": "D1_SWING", "R": 0.5, "ts": f"2026-11-24 {h:02d}:00:00+00:00",
             "exit_ts": "2026-11-27 00:00:00+00:00", "ready": True, "paper": False} for h in range(11)]
    rows.append({"symbol": "NZDUSD", "style": "D1_SWING", "R": -1.0, "ts": "2026-11-27 01:00:00+00:00",
                 "exit_ts": "2026-11-28 00:00:00+00:00", "ready": True, "paper": False})
    payload, _ = C.build(rows, None, "2026-12-04")
    assert payload["cells"]["NZDUSD|D1_SWING"]["n"] == 2
    assert payload["styles"]["D1_SWING"]["n"] == 2
