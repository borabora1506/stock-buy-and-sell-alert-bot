"""Simulated prices for testing without internet."""
import numpy as np
import pandas as pd


def fake_history(symbols, today, days=260):
    out = {}
    for i, s in enumerate(symbols):
        rng = np.random.default_rng(i + 7)
        n = 22 if s == "ANT" else days          # ANT listed in Nov 2026
        idx = pd.bdate_range(end=pd.Timestamp(today), periods=n)
        drift, vol = rng.normal(0.0008, 0.001), rng.uniform(0.01, 0.05)
        close = 50 * np.exp(np.cumsum(rng.normal(drift, vol, n)))
        if s == "ANT":
            close = close / close[-1] * 155.07
        if s == "AMD":
            close = close / close[-1] * 512.84
        hi = close * (1 + rng.uniform(0, vol, n))
        lo = close * (1 - rng.uniform(0, vol, n))
        vlm = rng.integers(1_000_000, 5_000_000, n).astype(float)
        out[s] = pd.DataFrame({"Open": close, "High": hi, "Low": lo, "Close": close, "Volume": vlm}, idx)
    return out
