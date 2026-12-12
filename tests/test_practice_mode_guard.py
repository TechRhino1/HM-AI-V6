"""Practice mode may only loosen the consistent gate for a demo engine on a broker demo account."""
from types import SimpleNamespace

import pytest

from jarvis.config.settings import SETTINGS, practice_margin_for


class FakeMT5:
    ACCOUNT_TRADE_MODE_DEMO = 0

    def __init__(self, trade_mode):
        self.trade_mode = trade_mode

    def account_info(self):
        return None if self.trade_mode is None else SimpleNamespace(trade_mode=self.trade_mode)


@pytest.fixture
def practice(monkeypatch):
    monkeypatch.setattr(SETTINGS.gates, "practice_mode", True)
    monkeypatch.setattr(SETTINGS.gates, "practice_margin", 0.0)
    monkeypatch.setattr(SETTINGS.trading, "default_mode", "demo")


def test_demo_engine_on_demo_account_uses_the_practice_margin(practice):
    assert practice_margin_for(FakeMT5(0)) == 0.0


def test_real_unknown_or_unreachable_account_keeps_the_honest_margin(practice):
    assert practice_margin_for(FakeMT5(2)) is None      # ACCOUNT_TRADE_MODE_REAL
    assert practice_margin_for(FakeMT5(None)) is None   # account type unreadable
    assert practice_margin_for(None) is None            # terminal unreachable / backtest


def test_live_engine_or_practice_off_keeps_the_honest_margin(practice, monkeypatch):
    monkeypatch.setattr(SETTINGS.trading, "default_mode", "live")
    assert practice_margin_for(FakeMT5(0)) is None
    monkeypatch.setattr(SETTINGS.trading, "default_mode", "demo")
    monkeypatch.setattr(SETTINGS.gates, "practice_mode", False)
    assert practice_margin_for(FakeMT5(0)) is None
