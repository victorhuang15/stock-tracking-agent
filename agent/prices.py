"""Price download + technical helpers (yfinance)."""
from __future__ import annotations

import math

import pandas as pd
import yfinance as yf


def download_closes(tickers: list[str], period: str = "2y") -> pd.DataFrame:
    tickers = sorted({str(t) for t in tickers})
    df = yf.download(tickers, period=period, progress=False, auto_adjust=True, threads=True)
    closes = df["Close"] if isinstance(df.columns, pd.MultiIndex) else df[["Close"]].rename(columns={"Close": tickers[0]})
    return closes.dropna(how="all")


def download_ohlc(tickers: list[str], period: str = "1y") -> pd.DataFrame:
    return yf.download(sorted(set(tickers)), period=period, progress=False, auto_adjust=True, threads=True)


def rsi(series: pd.Series, n: int = 14) -> float:
    s = series.dropna()
    if len(s) < n + 1:
        return float("nan")
    delta = s.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = gain.iloc[-1] / loss.iloc[-1] if loss.iloc[-1] else math.inf
    return float(100 - 100 / (1 + rs))


def pct_change(series: pd.Series, days: int) -> float:
    s = series.dropna()
    if len(s) <= days:
        return float("nan")
    return float(s.iloc[-1] / s.iloc[-1 - days] - 1) * 100


def sma(series: pd.Series, n: int) -> float:
    s = series.dropna()
    return float(s.iloc[-n:].mean()) if len(s) >= n else float("nan")


def atr_pct(ohlc: pd.DataFrame, ticker: str, n: int = 14) -> float:
    try:
        h, l, c = ohlc["High"][ticker], ohlc["Low"][ticker], ohlc["Close"][ticker]
    except KeyError:
        return float("nan")
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return float(tr.rolling(n).mean().iloc[-1] / c.iloc[-1] * 100)


def realized_vol(series: pd.Series, n: int = 20) -> float:
    r = series.dropna().pct_change(fill_method=None).iloc[-n:]
    return float(r.std() * math.sqrt(252) * 100)


def max_drawdown_from_high(series: pd.Series, lookback: int = 252) -> float:
    s = series.dropna().iloc[-lookback:]
    return float(s.iloc[-1] / s.max() - 1) * 100
