"""Turns indicator values into buy/sell signals.

Each signal has points: positive = reason to buy, negative = reason to sell.
A stock's score is the sum. Signals that need data the stock doesn't have yet
(e.g. a 200-day average for a recent IPO) are skipped.
"""
from dataclasses import dataclass, field
import math


@dataclass
class Signal:
    id: str           # stable key, used for cooldowns
    points: int       # +buy / -sell
    text: str
    urgent: bool = False


@dataclass
class Verdict:
    symbol: str
    name: str
    price: float
    chg_pct: float
    owned: bool
    signals: list = field(default_factory=list)
    action: str = "HOLD"      # BUY / SELL / TRIM / HOLD
    detail: str = ""          # e.g. "~$50" or "sell ~0.69 sh (~$107)"

    @property
    def score(self):
        return sum(s.points for s in self.signals)

    @property
    def urgent(self):
        return any(s.urgent for s in self.signals)


def ok(*vals):
    return all(v is not None and not (isinstance(v, float) and math.isnan(v)) for v in vals)


def _crossed_above(a_now, a_prev, b_now, b_prev):
    return ok(a_now, a_prev, b_now, b_prev) and a_prev <= b_prev and a_now > b_now


def evaluate(symbol, name, df, rules, holding=None, earnings_days=None, tiers_hit=()):
    """df: indicator DataFrame (see indicators.add_indicators).
    holding: {"shares", "avg_cost"} if owned.
    earnings_days: days until next earnings, or None.
    tiers_hit: take-profit tiers already alerted for this holding."""
    t, y = df.iloc[-1], df.iloc[-2]
    p = float(t["Close"])
    v = Verdict(symbol, name, p, float(t["chg_pct"]), holding is not None)
    S = v.signals.append
    r = rules
    uptrend = ok(t["sma200"]) and p > t["sma200"] and (not ok(t["sma50"]) or t["sma50"] > t["sma200"])
    downtrend = ok(t["sma200"]) and p < t["sma200"]

    # ── Owned: risk & profit-taking ─────────────────────────────
    if holding:
        cost = holding["avg_cost"]
        gain = (p / cost - 1) * 100
        if gain <= -r["stop_loss_pct"]:
            S(Signal("stop_loss", -4, f"Stop-loss: {gain:.0f}% below your ${cost:.2f} cost", urgent=True))
        new_tiers = [x for x in r["take_profit_tiers"] if gain >= x and x not in tiers_hit]
        if new_tiers:
            tier = max(new_tiers)
            S(Signal(f"tp_{tier}", -2, f"Up {gain:.0f}% on your cost — passed the +{tier}% profit level; consider locking some in"))
        if ok(t["high20"], t["atr"]):
            stop = t["high20"] - r["trailing_atr_mult"] * t["atr"]
            if p < stop:
                S(Signal("trailing", -3, f"Fell below trailing stop ${stop:.2f} (20-day high ${t['high20']:.2f} − {r['trailing_atr_mult']}×ATR)"))
        if abs(v.chg_pct) >= r["urgent_move_pct"]:
            S(Signal("urgent_move", 0, f"Huge move today: {v.chg_pct:+.1f}%", urgent=True))

    # ── Overbought / momentum fading ────────────────────────────
    if ok(t["rsi"]) and t["rsi"] >= r["rsi_overbought"]:
        extra = ok(t["bb_upper"]) and p > t["bb_upper"]
        S(Signal("overbought", -2 if extra else -1,
                 f"Overbought: RSI {t['rsi']:.0f}" + (", above upper Bollinger band" if extra else "")))
    if _crossed_above(t["macd_signal"], y["macd_signal"], t["macd"], y["macd"]):
        S(Signal("macd_bear", -1, "MACD turned bearish"))
    if ok(t["sma50"], y["sma50"]) and y["Close"] >= y["sma50"] and p < t["sma50"]:
        S(Signal("lost_sma50", -2, f"Closed below 50-day average (${t['sma50']:.2f})"))
    if _crossed_above(y["sma50"], t["sma50"], y["sma200"], t["sma200"]):
        S(Signal("death_cross", -2, "Death cross: 50-day fell below 200-day average"))

    # ── Buy setups ──────────────────────────────────────────────
    if ok(t["rsi"]) and t["rsi"] <= r["rsi_oversold"]:
        if uptrend:
            S(Signal("oversold_uptrend", 3, f"Oversold dip in an uptrend: RSI {t['rsi']:.0f}"))
        elif downtrend:
            S(Signal("oversold_downtrend", 1, f"Oversold (RSI {t['rsi']:.0f}) but in a downtrend — risky"))
        else:
            S(Signal("oversold", 2, f"Oversold: RSI {t['rsi']:.0f}"))
    if ok(t["bb_lower"]) and p < t["bb_lower"] and not downtrend:
        S(Signal("bb_lower", 1, "Below lower Bollinger band"))
    if _crossed_above(t["macd"], y["macd"], t["macd_signal"], y["macd_signal"]):
        S(Signal("macd_bull", 2 if t["macd"] < 0 else 1,
                 "MACD turned bullish" + (" from below zero" if t["macd"] < 0 else "")))
    if _crossed_above(t["sma50"], y["sma50"], t["sma200"], y["sma200"]):
        S(Signal("golden_cross", 2, "Golden cross: 50-day rose above 200-day average"))
    if ok(t["high20_prior"], t["vol_ratio"]) and p > t["high20_prior"] and t["vol_ratio"] >= r["breakout_volume_ratio"]:
        S(Signal("breakout", 2, f"Breakout above 20-day high ${t['high20_prior']:.2f} on {t['vol_ratio']:.1f}× volume"))
    if uptrend and ok(t["sma50"], t["rsi"]) and abs(p / t["sma50"] - 1) <= 0.02 and 35 <= t["rsi"] <= 55:
        S(Signal("pullback_sma50", 2, f"Pulled back to its 50-day average (${t['sma50']:.2f}) in an uptrend"))
    if v.chg_pct <= -r["big_move_pct"]:
        if uptrend:
            S(Signal("big_dip", 1, f"Dropped {v.chg_pct:.1f}% today while still in an uptrend"))
        else:
            S(Signal("big_drop", -1, f"Dropped {v.chg_pct:.1f}% today"))
    elif v.chg_pct >= r["big_move_pct"]:
        S(Signal("big_jump", 0, f"Jumped {v.chg_pct:+.1f}% today — don't chase; wait for a pullback"))

    if earnings_days is not None and 0 <= earnings_days <= r["earnings_warning_days"]:
        when = "today" if earnings_days == 0 else f"in {earnings_days} day{'s' * (earnings_days != 1)}"
        S(Signal("earnings", 0, f"Earnings {when} — expect big swings"))
    return v


def decide(v: Verdict, rules, sizing, position_value=0.0, shares=0.0):
    """Sets v.action / v.detail from the score."""
    sc = v.score
    if v.owned and (sc <= -3 or any(s.id == "stop_loss" for s in v.signals)):
        frac = 0.5 if sc > -5 else 1.0
        v.action = "SELL"
        v.detail = f"sell ~{frac:.0%} ({shares * frac:.4f} sh ≈ ${shares * frac * v.price:,.2f})"
    elif v.owned and sc <= -rules["min_score_to_alert"]:
        frac = rules["trim_fraction"]
        v.action = "TRIM"
        v.detail = f"trim ~{frac:.0%} ({shares * frac:.4f} sh ≈ ${shares * frac * v.price:,.2f})"
    elif sc >= rules["min_score_to_alert"]:
        if position_value >= sizing["max_position_value"]:
            v.action, v.detail = "HOLD", "buy signal, but position is at your max size"
        else:
            amt = (sizing["very_strong"] if sc >= 7 else sizing["score_5_plus"] if sc >= 5
                   else sizing[f"score_{sc}"])
            v.action, v.detail = "BUY", f"~${amt}"
    return v
