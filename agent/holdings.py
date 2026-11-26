"""Per-holding technicals, relative strength and risk flags."""
from __future__ import annotations

import math

import pandas as pd

from . import volume
from .prices import atr_pct, max_drawdown_from_high, pct_change, realized_vol, rsi, sma


def analyze_holding(h: dict, closes: pd.DataFrame, ohlc: pd.DataFrame, earnings: dict | None) -> dict:
    t = h["ticker"]
    s = closes[t].dropna()
    last = float(s.iloc[-1])
    d50, d200 = sma(s, 50), sma(s, 200)
    out = {
        "ticker": t, "name": h.get("name", t), "theme": h.get("theme", ""),
        "price": last,
        "chg_1d": pct_change(s, 1), "chg_1w": pct_change(s, 5),
        "chg_1m": pct_change(s, 21), "chg_3m": pct_change(s, 63), "chg_ytd": _ytd(s),
        "vs_50dma": (last / d50 - 1) * 100, "vs_200dma": (last / d200 - 1) * 100,
        "rsi14": rsi(s), "atr_pct": atr_pct(ohlc, t), "rvol20": realized_vol(s),
        "drawdown_from_52w_high": max_drawdown_from_high(s),
        "rs_vs_spy_1m": pct_change(s, 21) - pct_change(closes["SPY"], 21),
        "rs_vs_smh_1m": pct_change(s, 21) - pct_change(closes["SMH"], 21),
    }
    if h.get("shares"):
        out["market_value"] = last * h["shares"]
        if h.get("cost_basis"):
            out["unrealized_pl_pct"] = (last / h["cost_basis"] - 1) * 100
    out["earnings"] = earnings or {}
    out["volume"] = volume.analyze(ohlc, t)
    out["flags"] = _flags(out) + [{"level": lv, "text": tx} for lv, tx in volume.flags(out["volume"], out["chg_1d"])]
    return out


def _ytd(s: pd.Series) -> float:
    this_year = s[s.index.year == s.index[-1].year]
    prev = s[s.index.year < s.index[-1].year]
    base = prev.iloc[-1] if len(prev) else this_year.iloc[0]
    return float(s.iloc[-1] / base - 1) * 100


def _flags(x: dict) -> list[dict]:
    f = []

    def add(level, text):
        f.append({"level": level, "text": text})

    if x["rsi14"] >= 75: add("warn", f"Overbought (RSI {x['rsi14']:.0f})")
    elif x["rsi14"] <= 30: add("info", f"Oversold (RSI {x['rsi14']:.0f})")
    if x["vs_50dma"] >= 25: add("warn", f"Extended {x['vs_50dma']:.0f}% above 50 DMA — mean-reversion risk")
    if x["vs_50dma"] < 0 and x["vs_200dma"] > 0: add("info", "Below 50 DMA, still above 200 DMA — testing support")
    if x["vs_200dma"] < 0: add("alert", "Below 200 DMA — long-term trend broken")
    if x["drawdown_from_52w_high"] <= -25: add("alert", f"{x['drawdown_from_52w_high']:.0f}% off 52-week high")
    if not math.isnan(x["atr_pct"]) and x["atr_pct"] and abs(x["chg_1d"]) > x["atr_pct"] * 1.5:
        add("warn", f"Outsized 1-day move {x['chg_1d']:+.1f}% vs ATR {x['atr_pct']:.1f}%")
    d = x["earnings"].get("days_until")
    if d is not None and 0 <= d <= 14:
        add("warn", f"Earnings in {d} day(s) ({x['earnings'].get('next_date')}) — event risk; implied move typically ~{x['atr_pct']*2.5:.0f}%")
    if x["rs_vs_spy_1m"] <= -10: add("info", f"Lagging SPY by {abs(x['rs_vs_spy_1m']):.0f} pts over 1 month")
    return f


def portfolio_summary(rows: list[dict], closes: pd.DataFrame) -> dict:
    tickers = [r["ticker"] for r in rows]
    rets = closes[tickers].pct_change(fill_method=None).iloc[-63:]
    corr = rets.corr()
    avg_corr = float((corr.values.sum() - len(tickers)) / (len(tickers) ** 2 - len(tickers))) if len(tickers) > 1 else float("nan")
    # Equal-weight unless share counts are provided
    mv = {r["ticker"]: r.get("market_value") for r in rows}
    if all(mv.values()):
        total = sum(mv.values())
        w = {t: v / total for t, v in mv.items()}
    else:
        w = {t: 1 / len(tickers) for t in tickers}
    port = (rets * pd.Series(w)).sum(axis=1)
    beta = float(port.cov(closes["SPY"].pct_change(fill_method=None).iloc[-63:]) / closes["SPY"].pct_change(fill_method=None).iloc[-63:].var())
    themes: dict[str, float] = {}
    for r in rows:
        th = r["theme"].lower()
        key = ("Aerospace" if th.startswith("aero") else
               "AI infra / Semis" if th.startswith(("ai infra", "semis")) else
               r["theme"].split(" - ")[0])  # e.g. "AI software"
        themes[key] = themes.get(key, 0) + w[r["ticker"]] * 100
    return {
        "weights": {t: round(v * 100, 1) for t, v in w.items()},
        "weights_assumed_equal": not all(mv.values()),
        "theme_exposure_pct": {k: round(v, 1) for k, v in themes.items()},
        "avg_pairwise_corr_3m": avg_corr,
        "beta_vs_spy_3m": beta,
        "port_rvol_20d": float(port.iloc[-20:].std() * (252 ** 0.5) * 100),
        "corr_matrix": corr.round(2).to_dict(),
    }
