"""Market-wide indicators: volatility, breadth, trend, credit, rates, rotation."""
from __future__ import annotations

import math

import pandas as pd

from . import rotation
from .prices import pct_change, rsi, sma

VOL_TICKERS = ["^VIX", "^VIX9D", "^VIX3M", "^VVIX", "^MOVE"]
MACRO_TICKERS = ["SPY", "QQQ", "IWM", "RSP", "SMH", "HYG", "IEF", "TLT", "^TNX", "^IRX", "DX-Y.NYB",
                 "GLD", "USO", "BTC-USD", "UFO", "ITA", "XRT", "IGV"]


def _last(df: pd.DataFrame, t: str) -> float:
    return float(df[t].dropna().iloc[-1]) if t in df and df[t].notna().any() else float("nan")


def _streak(cond: pd.Series) -> int:
    """Number of consecutive most-recent sessions where cond is True."""
    n = 0
    for v in reversed(cond.dropna().tolist()):
        if not v:
            break
        n += 1
    return n


def _ratio_trend(df: pd.DataFrame, a: str, b: str, days: int = 20) -> float:
    """% change of the a/b ratio over `days` — positive means a is outperforming b."""
    if a not in df or b not in df:
        return float("nan")
    return pct_change(df[a] / df[b], days)


def breadth(df: pd.DataFrame, universe: list[str]) -> dict:
    cols = [t for t in universe if t in df and df[t].notna().sum() > 200]
    above50 = above200 = highs = lows = 0
    for t in cols:
        s = df[t].dropna()
        last = s.iloc[-1]
        above50 += last > s.iloc[-50:].mean()
        above200 += last > s.iloc[-200:].mean()
        yr = s.iloc[-252:]
        highs += last >= yr.max() * 0.98
        lows += last <= yr.min() * 1.02
    n = max(len(cols), 1)
    # McClellan-style breadth thrust proxy: % of names up over the last 10 days
    up10 = sum(pct_change(df[t], 10) > 0 for t in cols)
    return {
        "n": len(cols),
        "pct_above_50dma": 100 * above50 / n,
        "pct_above_200dma": 100 * above200 / n,
        "near_52w_highs": highs,
        "near_52w_lows": lows,
        "pct_up_10d": 100 * up10 / n,
    }


def compute_market(df: pd.DataFrame, cfg: dict) -> dict:
    vix, vix3m, vix9d = _last(df, "^VIX"), _last(df, "^VIX3M"), _last(df, "^VIX9D")
    spy = df["SPY"].dropna()
    vix_series = df["^VIX"].dropna()
    m = {
        "vol": {
            "vix": vix,
            "vix_1w_chg": pct_change(vix_series, 5),
            "vix_pctile_1y": float((vix_series.iloc[-252:] < vix).mean() * 100),
            "vix9d": vix9d,
            "vix3m": vix3m,
            "term_ratio": vix / vix3m if vix3m else float("nan"),  # >1 = backwardation (stress)
            # drop rows where VIX didn't trade (e.g. crypto-only weekend rows) before comparing
            "backwardation_streak": _streak((df["^VIX"] / df["^VIX3M"]).dropna() >= 1) if "^VIX3M" in df else 0,
            "vvix": _last(df, "^VVIX"),
            "move": _last(df, "^MOVE"),
        },
        "trend": {
            "spy": float(spy.iloc[-1]),
            "spy_vs_50dma": (spy.iloc[-1] / sma(spy, 50) - 1) * 100,
            "spy_vs_200dma": (spy.iloc[-1] / sma(spy, 200) - 1) * 100,
            "spy_rsi": rsi(spy),
            "spy_1m": pct_change(spy, 21),
            "qqq_1m": pct_change(df["QQQ"], 21),
            "iwm_1m": pct_change(df["IWM"], 21),
            "smh_vs_200dma": (_last(df, "SMH") / sma(df["SMH"], 200) - 1) * 100,
            "smh_rsi": rsi(df["SMH"]),
        },
        "rotation": {
            "equal_vs_cap_weight_20d": _ratio_trend(df, "RSP", "SPY"),   # + = broadening participation
            "small_vs_large_20d": _ratio_trend(df, "IWM", "SPY"),
            "semis_vs_spy_20d": _ratio_trend(df, "SMH", "SPY"),
            "space_vs_spy_20d": _ratio_trend(df, "UFO", "SPY"),
            "credit_hyg_vs_ief_20d": _ratio_trend(df, "HYG", "IEF"),     # + = risk appetite in credit
        },
        "macro": {
            "us10y": _last(df, "^TNX"),
            "us10y_20d_chg_bp": (_last(df, "^TNX") - float(df["^TNX"].dropna().iloc[-21])) * 100 if "^TNX" in df else float("nan"),
            "us3m": _last(df, "^IRX"),
            "dxy": _last(df, "DX-Y.NYB"),
            "dxy_20d": pct_change(df["DX-Y.NYB"], 20) if "DX-Y.NYB" in df else float("nan"),
            "gold_20d": pct_change(df["GLD"], 20),
            "oil_20d": pct_change(df["USO"], 20),
            "btc_20d": pct_change(df["BTC-USD"], 20),
        },
        "breadth": breadth(df, cfg["breadth_universe"]),
        "semis_breadth": breadth(df, cfg["baskets"]["semis"]),
        "space_breadth": breadth(df, cfg["baskets"]["space"]),
        "sectors": sorted(
            ({"etf": e, "1m": pct_change(df[e], 21), "1w": pct_change(df[e], 5)} for e in cfg["sector_etfs"] if e in df),
            key=lambda x: -x["1m"] if not math.isnan(x["1m"]) else 0,
        ),
    }
    m["sector_rotation"] = rotation.analyze(df)
    m["regime"] = score_regime(m)
    return m


def score_regime(m: dict) -> dict:
    """Rule-based risk regime. Each signal contributes points; total maps to a posture."""
    v, t, r, b = m["vol"], m["trend"], m["rotation"], m["breadth"]
    signals: list[tuple[str, int, str]] = []

    def add(name, pts, why):
        signals.append((name, pts, why))

    # Volatility
    if v["vix"] < 15: add("VIX", 1, f"VIX {v['vix']:.1f} — calm")
    elif v["vix"] < 20: add("VIX", 0, f"VIX {v['vix']:.1f} — normal")
    elif v["vix"] < 28: add("VIX", -1, f"VIX {v['vix']:.1f} — elevated")
    else: add("VIX", -2, f"VIX {v['vix']:.1f} — stressed")
    if v["term_ratio"] >= 1.0: add("VIX term", -2, f"VIX/VIX3M {v['term_ratio']:.2f} — backwardation (near-term fear)")
    elif v["term_ratio"] >= 0.92: add("VIX term", -1, f"VIX/VIX3M {v['term_ratio']:.2f} — flattening")
    else: add("VIX term", 1, f"VIX/VIX3M {v['term_ratio']:.2f} — healthy contango")
    if not math.isnan(v["vvix"]) and v["vvix"] > 110: add("VVIX", -1, f"VVIX {v['vvix']:.0f} — vol-of-vol high")

    # Trend
    if t["spy_vs_200dma"] > 0 and t["spy_vs_50dma"] > 0: add("SPY trend", 1, "SPY above 50 & 200 DMA")
    elif t["spy_vs_200dma"] > 0: add("SPY trend", 0, "SPY above 200 DMA but below 50 DMA")
    else: add("SPY trend", -2, "SPY below 200 DMA")
    if t["spy_rsi"] > 75: add("SPY RSI", -1, f"SPY RSI {t['spy_rsi']:.0f} — overbought")

    # Breadth
    p50 = b["pct_above_50dma"]
    if p50 >= 60: add("Breadth", 1, f"{p50:.0f}% of large caps above 50 DMA — broad")
    elif p50 >= 40: add("Breadth", 0, f"{p50:.0f}% above 50 DMA — mixed")
    else: add("Breadth", -1, f"{p50:.0f}% above 50 DMA — narrow/weak")
    if t["spy_vs_50dma"] > 0 and p50 < 45: add("Divergence", -1, "Index up but breadth weak — narrow leadership")
    if b["near_52w_lows"] > b["near_52w_highs"]: add("Highs/Lows", -1, f"{b['near_52w_lows']} near lows vs {b['near_52w_highs']} near highs")

    # Credit
    c = r["credit_hyg_vs_ief_20d"]
    if c < -1.0: add("Credit", -1, f"HYG/IEF {c:+.1f}% 20d — credit risk-off")
    elif c > 0.5: add("Credit", 1, f"HYG/IEF {c:+.1f}% 20d — credit risk-on")

    score = sum(p for _, p, _ in signals)
    if score >= 3: posture = "RISK-ON"
    elif score >= 0: posture = "NEUTRAL / SELECTIVE"
    elif score >= -3: posture = "CAUTION"
    else: posture = "RISK-OFF"
    return {"score": score, "posture": posture, "signals": [{"name": n, "points": p, "why": w} for n, p, w in signals]}
