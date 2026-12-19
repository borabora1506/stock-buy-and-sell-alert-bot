# Stock Alert Bot

Sends push notifications to your phone with **buy / sell / trim signals** for the
stocks you own and follow, plus a **daily market recap and outlook**.
It only alerts you. It never trades.

> Signals come from fixed rules on technical indicators. They are not predictions
> or financial advice. Use them as a second opinion before you decide in your app.

## What you get (weekdays, US Eastern time)

| When | What | Sent if |
|---|---|---|
| ~9:50 am | **Morning check**: new signals, earnings today | there's something new |
| ~12:45 pm | **Midday check**: new signals | there's something new |
| ~4:10 pm | **Market recap**: portfolio, signals, indexes, top movers, outlook for what you own, upcoming earnings, stocks "setting up" | always |
| any time | **Urgent**: a holding hits its stop-loss or moves ±12% | at most once a day |

GitHub's scheduler can run up to ~30–60 min late, so times are approximate.
Tap a notification to open the full report saved in `reports/`.

## Setup (about 5 minutes)

1. **Phone:** install the free **ntfy** app (App Store / Google Play).
   Tap **+** and subscribe to a topic name only you know, for example
   `stocks-` followed by random letters and numbers, like `stocks-k8f2q9xw7m`.
   Anyone who knows the name can read your alerts, so make it hard to guess.
2. **GitHub:** in this repo, go to **Settings → Secrets and variables → Actions →
   New repository secret**. Name: `NTFY_TOPIC`. Value: your topic name.
3. **Test it:** **Actions → Stock alerts → Run workflow** (choose `close`).
   A recap should arrive on your phone within a minute or two.

That's it. From then on it runs by itself on weekdays.

## Keep it up to date

Edit `config.yaml` on GitHub (pencil icon) whenever you:
- **buy or sell:** update `shares` and `avg_cost` under `holdings`
  (or move a stock between `holdings` and `watchlist`)
- want to follow a new stock: add `TICKER: Name` under `watchlist`
- want different rules: e.g. `stop_loss_pct`, `buy_sizing`, push times

## How signals work

Each signal adds points (+ buy, − sell). A stock alerts when its total reaches ±2,
and the same signal won't repeat for 3 days.

**Sell / trim (stocks you own)**
- Stop-loss: 15% below your average cost (urgent)
- Trailing stop: price falls 3× ATR (its typical daily range) below its 20-day high
- Profit levels: +50%, +100%, +200%, +300% on cost. Suggests trimming 20%, once per level
- Overbought: RSI ≥ 75, stronger if above the upper Bollinger band
- Closes below its 50-day average, MACD turns bearish, death cross

**Buy (owned or followed)**
- Oversold (RSI ≤ 30), strongest when the long-term trend is still up
- Pullback to the 50-day average in an uptrend
- Breakout above the 20-day high on 1.5× normal volume
- MACD turns bullish, golden cross, big dip in an uptrend

**Suggested buy size:** score 2 → $25, 3 → $50, 4 → $75, 5–6 → $100, 7+ → $150.
No buy alerts once a position is worth $1,500 (`max_position_value`).
Sells suggest 20% (trim), 50% or 100% depending on how strong the signal is.

**Note on ANT:** Anthropic listed in November 2026, so 50- and 200-day averages
don't exist yet. Until they do, the bot uses only the short-term signals for it
(RSI, MACD, trailing stop, profit levels).

## Run it on a computer (optional)

```bash
pip install -r requirements.txt
python -m stockbot.main --slot close --dry-run          # real data, print instead of push
python -m stockbot.main --demo --slot close --dry-run   # simulated prices
python -m pytest tests
```

## Data and cost

Prices come from Yahoo Finance through `yfinance`. It's free, needs no key and is
a few minutes delayed. GitHub Actions is free for public repositories. A private
repository gets 2,000 free minutes a month, and this uses about 450.
