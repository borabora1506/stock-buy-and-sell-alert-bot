"""Market data from Yahoo Finance (via yfinance). Free, no API key.
Prices during market hours are a few minutes delayed."""
import datetime as dt
import time

import pandas as pd
import yfinance as yf


def fetch_history(symbols, period="1y", retries=3):
    """Returns {symbol: DataFrame of daily OHLCV}. Today's row is the live, partial day."""
    for attempt in range(retries):
        try:
            raw = yf.download(symbols, period=period, interval="1d", group_by="ticker",
                              auto_adjust=True, progress=False, threads=True)
            out = {}
            for s in symbols:
                try:
                    df = raw[s] if isinstance(raw.columns, pd.MultiIndex) else raw
                    df = df.dropna(subset=["Close"])
                    if len(df) >= 15:
                        out[s] = df
                except KeyError:
                    pass
            if out:
                return out
        except Exception as e:  # network / rate limit
            print(f"download failed ({e}); retrying")
        time.sleep(5 * (attempt + 1))
    return {}


def earnings_in_days(symbol, today):
    """Days until the next earnings date, or None if unknown."""
    try:
        cal = yf.Ticker(symbol).calendar or {}
        dates = cal.get("Earnings Date") or []
        future = [d for d in dates if isinstance(d, dt.date) and d >= today]
        return (min(future) - today).days if future else None
    except Exception:
        return None


def analyst_view(symbol):
    """Mean analyst price target and rating, if Yahoo has them."""
    try:
        info = yf.Ticker(symbol).info
        return {"target": info.get("targetMeanPrice"),
                "rating": info.get("recommendationKey"),
                "analysts": info.get("numberOfAnalystOpinions")}
    except Exception:
        return {}


def headlines(symbol, n=2):
    try:
        items = yf.Ticker(symbol).news or []
        titles = []
        for it in items[:n]:
            title = it.get("title") or (it.get("content") or {}).get("title")
            if title:
                titles.append(title)
        return titles
    except Exception:
        return []
