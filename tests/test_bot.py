import datetime as dt
import numpy as np
import pandas as pd
import yaml, pathlib
from zoneinfo import ZoneInfo

from stockbot.indicators import add_indicators
from stockbot.signals import evaluate, decide
from stockbot.main import pick_slot

CFG = yaml.safe_load((pathlib.Path(__file__).parent.parent / "config.yaml").read_text())
R, SZ = CFG["rules"], CFG["buy_sizing"]
ET = ZoneInfo("America/New_York")


def frame(closes, vol=None):
    c = np.array(closes, float)
    idx = pd.bdate_range(end="2026-12-18", periods=len(c))
    return add_indicators(pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c,
                                        "Volume": vol if vol is not None else np.full(len(c), 1e6)}, idx))


def ids(v):
    return {s.id for s in v.signals}


def test_stop_loss_is_urgent_sell():
    df = frame(np.linspace(100, 80, 60))
    v = decide(evaluate("X", "X", df, R, {"shares": 2, "avg_cost": 100}), R, SZ, 160, 2)
    assert "stop_loss" in ids(v) and v.urgent and v.action == "SELL"


def test_take_profit_once_per_tier():
    df = frame(np.linspace(100, 160, 60))
    v = evaluate("X", "X", df, R, {"shares": 1, "avg_cost": 80})       # +100%
    assert "tp_100" in ids(v) and "tp_50" not in ids(v)
    v = evaluate("X", "X", df, R, {"shares": 1, "avg_cost": 80}, tiers_hit=[50, 100])
    assert not any(i.startswith("tp_") for i in ids(v))


def test_oversold_dip_in_uptrend_is_buy():
    c = list(np.linspace(50, 120, 250)) + [118, 114, 110, 106, 102, 99, 96]
    v = decide(evaluate("X", "X", frame(c), R), R, SZ)
    assert "oversold_uptrend" in ids(v) and v.action == "BUY" and v.detail.startswith("~$")


def test_breakout_on_volume():
    c = [100 + (i % 5) for i in range(80)] + [110]
    vol = np.full(81, 1e6); vol[-1] = 3e6
    assert "breakout" in ids(evaluate("X", "X", frame(c, vol), R))


def test_new_listing_doesnt_crash():
    v = evaluate("ANT", "Anthropic", frame(np.linspace(83, 155, 20)), R, {"shares": 3, "avg_cost": 87})
    assert v.price == 155


def test_no_buy_when_position_maxed():
    c = list(np.linspace(50, 120, 250)) + [118, 114, 110, 106, 102, 99, 96]
    v = decide(evaluate("X", "X", frame(c), R), R, SZ, position_value=5000)
    assert v.action == "HOLD"


def test_slots():
    fri = lambda h, m: dt.datetime(2026, 12, 18, h, m, tzinfo=ET)
    assert pick_slot(fri(9, 55), CFG, {}) == "open"
    assert pick_slot(fri(9, 55), CFG, {"sent": {"2026-12-18": ["open"]}}) == "urgent"
    assert pick_slot(fri(16, 30), CFG, {}) == "close"
    assert pick_slot(fri(20, 0), CFG, {}) is None
    assert pick_slot(dt.datetime(2026, 12, 19, 12, 50, tzinfo=ET), CFG, {}) is None   # Saturday
