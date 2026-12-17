"""On/off switches the dashboard shows (System > Features): the one whitelist of what may be flipped there.

`value` is what the running engine uses (SETTINGS in memory), never what the file says.
Strategy modules, engine styles and the symbol auto-tune have their own controls and are not repeated here.
"""
from __future__ import annotations

from typing import Any, Dict, NamedTuple

from jarvis.config import settings as _cfg


class Feature(NamedTuple):
    label: str
    group: str            # entries | safety | exits
    on: Any
    off: Any
    note: str             # what it does, and what its test said
    confirm: bool = False  # adds orders, loosens a gate or failed its test: turning it on needs a yes
    restart: bool = False  # read once at engine start


_REPLAY = "Replay of 301 closed trades, 25 Nov: "
FEATURES: Dict[str, Feature] = {
    "trading.calibrated_policy_trader": Feature(
        "Calibrated swing entries", "entries", True, False,
        "Also takes swing setups that the main gates refused but each symbol's calibrated profile allows. "
        "Unproven: every enabled symbol lost in the profile's own holdout test.", confirm=True),
    "trading.use_calibrated_entry_policy": Feature(
        "Calibrated policy decides every style", "entries", True, False,
        "Replaces the main gates with the swing profiles for all five styles, so it refuses some symbols outright. "
        "Off since 26 Nov.", confirm=True),
    "gates.probability_boosts": Feature(
        "Win-chance boosts", "entries", True, False,
        "Lets hand-set bonuses raise the estimated win chance. Never checked against results; "
        "winners made about 0.66R against 2.54R planned.", confirm=True),
    "gates.elite_bypass_enabled": Feature(
        "Elite setup bypass", "entries", True, False,
        "An AI score of 80 or more overrides a refusal by the calibrated policy. Does nothing unless "
        "that policy is in charge. Never validated.", confirm=True),
    "forward_tests.legacy_leads": Feature(
        "Old research strategies", "entries", True, False,
        "The November test strategies. They did not pass research, and their minimum-lot trades use up "
        "position slots.", confirm=True, restart=True),
    "risk.recovery_channel_enabled": Feature(
        "Recovery trade after the daily stop", "entries", True, False,
        "Allows one more trade a day after the daily loss limit is hit, until the loss reaches 6.5%. "
        "Never validated.", confirm=True, restart=True),
    "verifier.mode": Feature(
        "Final check before sending", "safety", "enforce", "shadow",
        "Blocks an order if the price is stale or has moved, the stop is wrong, or the trade is a duplicate. "
        "Off means it only records."),
    "gates.rr_floor_mode": Feature(
        "Single reward-to-risk minimum", "safety", "enforce", "shadow",
        "Blocks an order whose final target is too close for its stop. Off means it only records."),
    "gates.promotion_hole_mode": Feature(
        "Block weak promoted setups", "safety", "enforce", "shadow",
        "Stops a setup that the engine marked as wait from being sent below the confidence floor."),
    "trading.stand_down_when_no_candidate": Feature(
        "Stand down without a strategy", "safety", True, False,
        "When no strategy fits the market, records no trade instead of forcing a pullback setup. "
        "Same trades as before in the backtest."),
    "monitor_layers.weekend_flatten": Feature(
        "Close before the weekend", "safety", "enforce", "shadow", "Closes non-crypto trades before the weekend gap."),
    "monitor_layers.rollover_flatten": Feature(
        "Close before the daily rollover", "safety", "enforce", "shadow",
        "Closes main-engine trades before 17:00 New York, so no overnight swap is paid."),
    "monitor_layers.tp_zone_harvest": Feature(
        "Take profit near the target", "exits", "enforce", "shadow",
        _REPLAY + "+5.4R over 46 trades and a smaller drawdown, but it did not pass the luck check.", confirm=True),
    "monitor_layers.news_floor": Feature(
        "Protect profit before news", "exits", "enforce", "shadow",
        _REPLAY + "changed one trade (+0.8R). Too few to judge.", confirm=True),
    "monitor_layers.news_bank": Feature(
        "Bank profit before news", "exits", "enforce", "shadow", _REPLAY + "−3.3R over 5 trades.", confirm=True),
    "monitor_layers.weekend_floor": Feature(
        "Protect profit on Friday", "exits", "enforce", "shadow", _REPLAY + "−1.6R over 2 trades.", confirm=True),
    "monitor_layers.weekend_bank": Feature(
        "Bank profit on Friday", "exits", "enforce", "shadow", _REPLAY + "changed no trades.", confirm=True),
    "monitor_layers.scalp_stagnation": Feature(
        "Close stalled scalps", "exits", "enforce", "shadow", _REPLAY + "−9.7R over 28 trades.", confirm=True),
}


def _target(key: str):
    section, attr = key.split(".")
    return getattr(_cfg.SETTINGS, section), section, attr


def is_on(key: str) -> bool:
    obj, _, attr = _target(key)
    return getattr(obj, attr) == FEATURES[key].on


#: Values when this process started: a `restart` switch runs on these until the engine restarts.
_AT_START = {k: is_on(k) for k, f in FEATURES.items() if f.restart}


def status() -> list:
    return [{"key": k, "label": f.label, "group": f.group, "on": is_on(k), "note": f.note, "confirm": f.confirm,
             "restart_needed": f.restart and is_on(k) != _AT_START[k]} for k, f in FEATURES.items()]


def set_feature(key: str, on: bool, author: str = "dashboard") -> bool:
    """Save the switch as a settings version, then apply it to the running engine."""
    obj, section, attr = _target(key)
    value = FEATURES[key].on if on else FEATURES[key].off
    if not _cfg._persist(section, {attr: value}, author):
        return False
    setattr(obj, attr, value)
    return True


def apply_from(doc: Dict[str, Any]) -> None:
    """Bring the running engine in line with a restored settings file (a missing key keeps its current value)."""
    for key, f in FEATURES.items():
        obj, section, attr = _target(key)
        block = doc.get(section)
        if isinstance(block, dict) and block.get(attr) in (f.on, f.off):
            setattr(obj, attr, block[attr])
