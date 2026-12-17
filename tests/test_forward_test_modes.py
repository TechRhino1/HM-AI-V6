"""jarvis/forward_tests/modes.py: per-module modes, the latched kill switch and the SPRT evidence."""
import json

import pytest

from jarvis.config.settings import SETTINGS
from jarvis.forward_tests import modes as M


@pytest.fixture
def ft(monkeypatch):
    f = SETTINGS.forward_tests
    monkeypatch.setattr(f, "modes", {})
    for k, v in (("gold_asia", True), ("index_ibs", True), ("index_ibs_real", False), ("usdjpy_carry", False)):
        monkeypatch.setattr(f, k, v)
    return f


def _journal(tmp_path, module, nets):
    with open(tmp_path / f"{module}_shadow.jsonl", "w", encoding="utf-8") as fh:
        for i, n in enumerate(nets):
            fh.write(json.dumps({"entry_utc": f"2026-12-{i % 28 + 1:02d}T01:00:00+00:00", "net_pct": n}) + "\n")


def test_legacy_switches_map_to_modes_and_an_explicit_mode_wins(ft, monkeypatch):
    assert M.module_mode("gold_asia") == "real"           # on, no real switch
    assert M.module_mode("index_ibs") == "shadow"         # on, real switch off
    assert M.module_mode("usdjpy_carry") == "off"
    monkeypatch.setattr(ft, "modes", {"usdjpy_carry": "shadow", "gold_asia": "auto", "index_ibs": "bogus"})
    assert M.module_mode("usdjpy_carry") == "shadow"
    assert M.module_mode("gold_asia") == "auto"
    assert M.module_mode("index_ibs") == "shadow"         # invalid value: legacy switches apply


def test_only_real_mode_sends_orders(ft, monkeypatch, tmp_path):
    assert M.real_allowed("gold_asia", str(tmp_path)) == (True, "")
    for mode in ("shadow", "auto", "off"):
        monkeypatch.setattr(ft, "modes", {"gold_asia": mode})
        assert M.real_allowed("gold_asia", str(tmp_path))[0] is False


def test_equity_gate_blocks_a_sleeve_that_cannot_carry_its_minimum_lot(ft, tmp_path, monkeypatch):
    """NEEDS_EQUITY was display-only; a compressed stop is a documented loss driver for gold."""
    monkeypatch.setattr(M, "account_equity", lambda engine=None: 419.0)
    ok, why = M.real_allowed("gold_asia", str(tmp_path))
    assert ok is False and "equity" in why and "419" in why
    monkeypatch.setattr(M, "account_equity", lambda engine=None: 500.0)
    assert M.real_allowed("gold_asia", str(tmp_path)) == (True, "")
    monkeypatch.setattr(M, "account_equity", lambda engine=None: None)
    assert M.real_allowed("gold_asia", str(tmp_path))[0] is True   # unknown equity: fail-safe


def test_kill_switch_trips_on_a_streak_and_stays_latched(ft, tmp_path):
    limit = -(-M.REPLAY["gold_asia"]["streak"] * 3 // 2)   # ceil(10 * 1.5) = 15
    _journal(tmp_path, "gold_asia", [0.1] + [-0.01] * (limit - 1))
    assert M.real_allowed("gold_asia", str(tmp_path))[0] is True
    _journal(tmp_path, "gold_asia", [0.1] + [-0.01] * limit)
    ok, why = M.real_allowed("gold_asia", str(tmp_path))
    assert ok is False and "losing streak" in why
    _journal(tmp_path, "gold_asia", [0.5] * 5)             # recovers: still latched until an operator resets
    assert M.real_allowed("gold_asia", str(tmp_path))[0] is False
    (tmp_path / M.KILL_FILE).unlink()
    assert M.real_allowed("gold_asia", str(tmp_path))[0] is True


def test_kill_switch_trips_on_drawdown(ft, tmp_path):
    _journal(tmp_path, "gold_asia", [1.0, -10.0, 0.2, -10.0])   # -19.8 from the peak < -12.87 * 1.5
    assert "drawdown" in (M.kill_check("gold_asia", M.journal("gold_asia", str(tmp_path))) or "")


def test_sprt_moves_toward_the_evidence_and_skips_known_bad_rows(tmp_path):
    mu = M.REPLAY["usdjpy_carry"]["mean_pct"]
    assert M.sprt("usdjpy_carry", [mu * 3] * 400)["verdict"] == "edge"
    assert M.sprt("usdjpy_carry", [-mu] * 400)["verdict"] == "no_edge"
    assert M.sprt("usdjpy_carry", [mu] * 3)["verdict"] == "undecided"
    with open(tmp_path / "gold_asia_shadow.jsonl", "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"entry_utc": "2026-12-01T23:00:21.649785+00:00", "net_pct": -0.0488}) + "\n")
    assert M.journal("gold_asia", str(tmp_path)) == []


def test_order_status_says_per_symbol_whether_real_orders_can_go_and_why_not(ft, monkeypatch, tmp_path):
    monkeypatch.setattr(ft, "modes", {"gold_asia": "real", "index_ibs": "real", "usdjpy_carry": "auto", "index_dipbuy": "off"})
    monkeypatch.setattr(SETTINGS.trading, "engine_dispatch", False)
    st = M.order_status(str(tmp_path))
    gold = st("XAUUSD", True)
    assert gold["real"] and gold["via"] == ["Gold Asia session"] and gold["why"] == [M.ENGINE_OFF_WHY]
    jpy = st("USDJPY", False)
    assert not jpy["real"] and "Auto mode sends no real orders" in jpy["why"][0]
    assert st("US500", False)["real"]                                  # index IBS trades it
    assert not st("UK100", False)["real"]                              # IBS never trades UK100 for real
    eth = st("ETHUSD", True)
    assert not eth["real"] and eth["why"] == [M.ENGINE_OFF_WHY]
    assert st("EURUSD", False)["why"] == ["Not in the symbol list, and no strategy trades it"]
    monkeypatch.setattr(SETTINGS.trading, "engine_dispatch", True)
    assert M.order_status(str(tmp_path))("ETHUSD", True) == {"real": True, "via": ["Main engine"], "why": []}
