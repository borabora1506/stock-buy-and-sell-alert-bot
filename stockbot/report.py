"""Builds the push-notification text and the full markdown report."""
from .signals import ok

ICON = {"BUY": "🟢 BUY", "SELL": "🔴 SELL", "TRIM": "🟠 TRIM", "HOLD": "⚪ WATCH"}


def trend_label(t):
    p = t["Close"]
    if not ok(t["sma50"]):
        return "new listing — not enough history for a trend yet"
    if ok(t["sma200"]):
        if p > t["sma50"] > t["sma200"]:
            return "strong uptrend"
        if p > t["sma200"]:
            return "uptrend, but below its 50-day" if p < t["sma50"] else "uptrend"
        return "downtrend, bouncing" if p > t["sma50"] else "downtrend"
    return "above 50-day average" if p > t["sma50"] else "below 50-day average"


def outlook_line(sym, t, analyst=None):
    parts = [trend_label(t)]
    if ok(t["rsi"]):
        r = t["rsi"]
        parts.append(f"RSI {r:.0f}" + (" (overbought)" if r >= 70 else " (oversold)" if r <= 30 else ""))
    if ok(t["low20_prior"], t["high20"]):
        parts.append(f"support ${t['low20_prior']:.2f} / resistance ${t['high20']:.2f}")
    if analyst and analyst.get("target"):
        up = (analyst["target"] / t["Close"] - 1) * 100
        parts.append(f"analyst target ${analyst['target']:.0f} ({up:+.0f}%)")
    return f"{sym}: " + ", ".join(parts)


def setting_up(sym, t, rules):
    """Stocks close to a trigger — what to watch next session."""
    notes = []
    if ok(t["rsi"]) and rules["rsi_oversold"] < t["rsi"] <= rules["rsi_oversold"] + 6:
        notes.append(f"nearing oversold (RSI {t['rsi']:.0f})")
    if ok(t["rsi"]) and rules["rsi_overbought"] - 6 <= t["rsi"] < rules["rsi_overbought"]:
        notes.append(f"nearing overbought (RSI {t['rsi']:.0f})")
    if ok(t["high20"]) and 0 < (t["high20"] / t["Close"] - 1) <= 0.02:
        notes.append(f"within 2% of a breakout (${t['high20']:.2f})")
    if ok(t["macd"], t["macd_signal"], t["atr"]) and abs(t["macd"] - t["macd_signal"]) < 0.05 * t["atr"]:
        notes.append("MACD about to cross")
    return f"{sym}: " + ", ".join(notes) if notes else None


def verdict_block(v):
    head = f"{ICON[v.action]} {v.symbol} {v.detail} — ${v.price:,.2f} ({v.chg_pct:+.1f}%)"
    return "\n".join([head] + [f"  • {s.text}" for s in v.signals])


def build(slot, alerts, portfolio, market, movers, outlook, ahead, watch):
    """Returns (title, short_body, full_markdown)."""
    names = {"open": "Morning check", "midday": "Midday check", "close": "Market recap", "urgent": "⚠️ Urgent"}
    counts = {}
    for v in alerts:
        counts[v.action] = counts.get(v.action, 0) + 1
    title = names[slot] + (" · " + " · ".join(f"{n} {a}" for a, n in counts.items()) if counts else "")

    sections = []
    sections.append(("Your portfolio", [portfolio]))
    if alerts:
        sections.append(("Signals", [verdict_block(v) for v in alerts]))
    if market:
        sections.append(("Market", [market]))
    if movers:
        sections.append(("Biggest movers you follow", [movers]))
    if outlook:
        sections.append(("Outlook for what you own", outlook))
    if ahead:
        sections.append(("Coming up", ahead))
    if watch:
        sections.append(("Setting up (watch next session)", watch))

    full = f"# {title}\n\n" + "\n\n".join(f"## {h}\n" + "\n".join(lines) for h, lines in sections)
    full += "\n\n_Rule-based signals from technical indicators, not predictions or financial advice._\n"

    short = "\n\n".join((f"— {h} —\n" if i else "") + "\n".join(lines) for i, (h, lines) in enumerate(sections))
    if len(short.encode()) > 3800:            # ntfy's limit is 4096 bytes
        short = short.encode()[:3700].decode(errors="ignore").rsplit("\n", 1)[0] + "\n… tap for the full report"
    return title, short, full
