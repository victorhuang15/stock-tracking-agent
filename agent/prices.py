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


def session_date(closes: pd.DataFrame) -> pd.Timestamp:
    """Latest market day that most symbols have a price for (guards against one odd extra row)."""
    filled = closes.notna().mean(axis=1)
    return filled[filled >= 0.5].index[-1]


def repair_latest(closes: pd.DataFrame, ohlc: pd.DataFrame) -> dict:
    """Yahoo's daily history sometimes posts a session's bar late for some symbols, so their latest
    price is the previous day's. Rebuild the missing bar from 5-minute data (which updates live).
    Edits closes/ohlc in place; returns {"date", "repaired": [...], "missing": [...]}."""
    day = session_date(closes)
    if day not in ohlc.index:
        ohlc.loc[day] = float("nan")
        ohlc.sort_index(inplace=True)
    need = set(closes.columns[closes.loc[day].isna()])
    if isinstance(ohlc.columns, pd.MultiIndex) and "Close" in ohlc.columns.get_level_values(0):
        oc = ohlc["Close"]
        need |= set(oc.columns[oc.loc[day].isna()])
    # Symbols that have never traded on/around this day (delisted, etc.) are not "late"
    need = sorted(t for t in need if t in closes.columns and closes[t].dropna().index.max() >= day - pd.Timedelta(days=10))
    repaired, missing = [], []
    if not need:
        return {"date": day.date().isoformat(), "repaired": repaired, "missing": missing}
    try:
        intr = yf.download(need, period="5d", interval="5m", progress=False, auto_adjust=True, threads=True, group_by="column")
    except Exception:
        intr = pd.DataFrame()
    if not intr.empty:
        idx = intr.index.tz_convert("America/New_York") if intr.index.tz is not None else intr.index
        intr = intr[idx.date == day.date()]
    for t in need:
        try:
            col = (lambda f: intr[f][t] if isinstance(intr.columns, pd.MultiIndex) else intr[f])
            c = col("Close").dropna()
            if c.empty:
                missing.append(t)
                continue
            bar = {"Open": float(col("Open").dropna().iloc[0]), "High": float(col("High").max()),
                   "Low": float(col("Low").min()), "Close": float(c.iloc[-1]), "Volume": float(col("Volume").sum())}
        except Exception:
            missing.append(t)
            continue
        # The last 5-minute bar misses the closing auction; prefer the quote's regular-session price
        try:
            q = float(yf.Ticker(t).fast_info.last_price)
            if q > 0 and abs(q / bar["Close"] - 1) < 0.03:
                bar["Close"] = q
                bar["High"], bar["Low"] = max(bar["High"], q), min(bar["Low"], q)
        except Exception:
            pass
        closes.loc[day, t] = bar["Close"]
        for f, v in bar.items():
            if (f, t) in ohlc.columns:
                ohlc.loc[day, (f, t)] = v
        repaired.append(t)
    return {"date": day.date().isoformat(), "repaired": repaired, "missing": missing}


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
