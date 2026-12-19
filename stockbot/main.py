"""Entry point.

  python -m stockbot.main              # what GitHub Actions runs: decides the slot from the clock
  python -m stockbot.main --slot close --dry-run   # print a recap instead of pushing
  python -m stockbot.main --demo --slot close --dry-run   # simulated prices (no internet needed)
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import sys
from zoneinfo import ZoneInfo

import requests
import yaml

from . import data, report
from .indicators import add_indicators
from .signals import decide, evaluate

ROOT = pathlib.Path(__file__).resolve().parent.parent
ET = ZoneInfo("America/New_York")


def load_state(path):
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


def pick_slot(now, cfg, state):
    """The scheduled slot that is due now and hasn't been sent today, else 'urgent'."""
    if now.weekday() >= 5:
        return None
    sched, today = cfg["schedule"], now.date().isoformat()
    sent = state.get("sent", {}).get(today, [])
    for slot in ("open", "midday", "close"):
        h, m = map(int, sched[slot].split(":"))
        start = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if start <= now <= start + dt.timedelta(minutes=sched["slot_window_minutes"]) and slot not in sent:
            return slot
    if dt.time(9, 30) <= now.time() <= dt.time(16, 0):
        return "urgent"
    return None


def push(title, body, priority, tags, click=None):
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        sys.exit("NTFY_TOPIC is not set — add it as a GitHub secret (see README).")
    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh")
    msg = {"topic": topic, "title": title, "message": body, "priority": priority, "tags": [tags]}
    if click:
        msg["click"] = click
    r = requests.post(server, json=msg, timeout=30)
    r.raise_for_status()


def run(args):
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    rules, sizing = cfg["rules"], cfg["buy_sizing"]
    state_path = ROOT / "state" / "state.json"
    state = load_state(state_path)
    now = dt.datetime.now(ET) if not args.now else dt.datetime.fromisoformat(args.now).replace(tzinfo=ET)
    today = now.date()

    slot = args.slot or pick_slot(now, cfg, state)
    if not slot:
        print("Nothing due now.")
        return
    print(f"Slot: {slot}  ({now:%Y-%m-%d %H:%M} ET)")

    holdings, watch = cfg["holdings"], cfg["watchlist"]
    names = {s: h["name"] for s, h in holdings.items()} | watch
    stocks = list(holdings) + [s for s in watch if s not in holdings]
    indexes = cfg["market_indexes"]

    if args.demo:
        from .demo import fake_history
        hist = fake_history(stocks + list(indexes), today)
    else:
        hist = data.fetch_history(stocks + list(indexes))
    if not hist:
        sys.exit("No price data returned (Yahoo may be rate-limiting). Will try again next run.")

    last_bar = max(df.index[-1] for df in hist.values()).date()
    if last_bar != today and not args.slot:
        print(f"Market closed today (last data {last_bar}). Nothing sent.")
        return

    # Earnings dates are looked up once a day
    ecache = state.setdefault("earnings", {})
    if ecache.get("date") != today.isoformat():
        ecache.clear()
        ecache["date"] = today.isoformat()
        ecache["days"] = {} if args.demo else {s: data.earnings_in_days(s, today) for s in stocks}
    edays = ecache["days"]

    tiers = state.setdefault("tiers_hit", {})
    recent = state.setdefault("recent", {})     # "SYM:signal" -> date last alerted
    cutoff = (today - dt.timedelta(days=rules["cooldown_days"])).isoformat()
    for k in [k for k, d in recent.items() if d < cutoff]:
        del recent[k]

    frames, verdicts = {}, []
    port_val = port_prev = 0.0
    for s in stocks:
        if s not in hist:
            print(f"  no data for {s}")
            continue
        df = add_indicators(hist[s])
        frames[s] = df
        h = holdings.get(s)
        v = evaluate(s, names[s], df, rules, h, edays.get(s), tiers.get(s, []))
        pos = h["shares"] * v.price if h else 0.0
        decide(v, rules, sizing, pos, h["shares"] if h else 0.0)
        if h:
            port_val += pos
            port_prev += pos / (1 + v.chg_pct / 100)
        verdicts.append(v)

    # Keep only alerts with at least one signal that's new (not alerted in the cooldown window)
    def fresh(v):
        return any(f"{v.symbol}:{sig.id}" not in recent for sig in v.signals if sig.points or sig.urgent)

    if slot == "urgent":
        used = state.setdefault("urgent_used", {})
        if used.get(today.isoformat(), 0) >= cfg["schedule"]["urgent_alerts_per_day"]:
            print("Urgent limit reached for today.")
            return
        alerts = [v for v in verdicts if v.owned and v.urgent and fresh(v)]
        if not alerts:
            print("No urgent alerts.")
            return
    else:
        alerts = [v for v in verdicts if (v.action != "HOLD" or v.urgent) and fresh(v)]
    alerts.sort(key=lambda v: (not v.owned, -abs(v.score)))

    # ── Sections ────────────────────────────────────────────────
    cost = sum(h["shares"] * h["avg_cost"] for h in holdings.values())
    day = port_val - port_prev
    portfolio = (f"${port_val:,.2f} ({day:+,.2f} today, {(port_val / cost - 1) * 100:+.1f}% total)\n" +
                 "\n".join(f"{v.symbol} ${v.price:,.2f} ({v.chg_pct:+.1f}% today, "
                           f"{(v.price / holdings[v.symbol]['avg_cost'] - 1) * 100:+.0f}% on cost)"
                           for v in verdicts if v.owned))

    market = movers = None
    outlook, ahead, watchlist_notes = [], [], []
    if slot == "close":
        market = " · ".join(f"{label} {hist[i]['Close'].pct_change().iloc[-1] * 100:+.1f}%"
                            if i != "^VIX" else f"VIX {hist[i]['Close'].iloc[-1]:.1f}"
                            for i, label in indexes.items() if i in hist)
        top = sorted(verdicts, key=lambda v: -abs(v.chg_pct))[:5]
        movers = " · ".join(f"{v.symbol} {v.chg_pct:+.1f}%" for v in top)
        for v in top[:2]:
            if abs(v.chg_pct) >= 4 and not args.demo:
                for title in data.headlines(v.symbol, 1):
                    movers += f"\n  {v.symbol}: {title}"
        for s in holdings:
            if s in frames:
                outlook.append(report.outlook_line(s, frames[s].iloc[-1],
                                                   None if args.demo else data.analyst_view(s)))
        for s, d in sorted(((s, d) for s, d in edays.items() if d is not None and d <= 7), key=lambda x: x[1]):
            ahead.append(f"{s} earnings {'today' if d == 0 else 'tomorrow' if d == 1 else f'in {d} days'}")
        watchlist_notes = [n for s in stocks if s in frames and (n := report.setting_up(s, frames[s].iloc[-1], rules))]
    elif slot == "open":
        ahead = [f"{s} reports earnings {'today' if d == 0 else 'tomorrow'}"
                 for s, d in edays.items() if d is not None and d <= 1]

    if slot in ("open", "midday") and not alerts and not ahead:
        print("No new signals — staying quiet.")
        state.setdefault("sent", {}).setdefault(today.isoformat(), []).append(slot)
        save(state_path, state, today, args)
        return

    title, body, full = report.build(slot, alerts, portfolio, market, movers, outlook, ahead, watchlist_notes)

    rpath = ROOT / "reports" / f"{today}-{slot}.md"
    if not args.dry_run:
        rpath.write_text(full)
    repo = os.environ.get("GITHUB_REPOSITORY")
    click = f"https://github.com/{repo}/blob/main/reports/{rpath.name}" if repo else None

    print("\n" + title + "\n" + "-" * len(title) + "\n" + body)
    if args.dry_run:
        print("\n(dry run — nothing pushed)")
    else:
        urgent = slot == "urgent" or any(v.action == "SELL" for v in alerts)
        push(title, body, 5 if urgent else 4 if alerts else 3,
             "rotating_light" if urgent else "chart_with_upwards_trend", click)
        print("\nPushed.")

    # Record what was alerted
    for v in alerts:
        for sig in v.signals:
            recent[f"{v.symbol}:{sig.id}"] = today.isoformat()
            if sig.id.startswith("tp_"):
                hit = tiers.setdefault(v.symbol, [])
                hit += [x for x in rules["take_profit_tiers"] if x <= int(sig.id[3:]) and x not in hit]
    if args.slot:
        pass  # manual/test runs don't use up the day's scheduled slot
    elif slot == "urgent":
        state["urgent_used"] = {today.isoformat(): state["urgent_used"].get(today.isoformat(), 0) + 1}
    else:
        state.setdefault("sent", {}).setdefault(today.isoformat(), []).append(slot)
    save(state_path, state, today, args)


def save(path, state, today, args):
    if args.dry_run:
        return
    keep = {today.isoformat()}
    state["sent"] = {d: v for d, v in state.get("sent", {}).items() if d in keep}
    path.write_text(json.dumps(state, indent=1, sort_keys=True, default=str))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slot", choices=["open", "midday", "close", "urgent"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--demo", action="store_true", help="use simulated prices")
    ap.add_argument("--now", help="pretend it's this ET time, e.g. 2026-12-18T16:15")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
