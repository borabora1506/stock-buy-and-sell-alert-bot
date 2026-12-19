"""Technical indicators computed from daily OHLCV data (pandas DataFrame
with columns Open, High, Low, Close, Volume, oldest row first)."""
import numpy as np
import pandas as pd


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gain / loss.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(100)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"],
                    (df["High"] - prev).abs(),
                    (df["Low"] - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    c = df["Close"]
    for n in (20, 50, 200):
        df[f"sma{n}"] = c.rolling(n).mean()
    ema12, ema26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    df["macd"] = ema12 - ema26
    df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
    df["rsi"] = rsi(c)
    df["atr"] = atr(df)
    sd = c.rolling(20).std()
    df["bb_upper"] = df["sma20"] + 2 * sd
    df["bb_lower"] = df["sma20"] - 2 * sd
    df["vol_ratio"] = df["Volume"] / df["Volume"].rolling(20).mean().shift()
    df["high20_prior"] = df["High"].rolling(20).max().shift()
    df["low20_prior"] = df["Low"].rolling(20).min().shift()
    df["high20"] = df["High"].rolling(20).max()
    df["high52w"] = df["High"].rolling(252, min_periods=20).max()
    df["chg_pct"] = c.pct_change() * 100
    df["chg5_pct"] = c.pct_change(5) * 100
    return df
