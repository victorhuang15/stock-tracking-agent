"""AI-financing stress basket.

Tracks the companies most dependent on financed GPU purchases (neoclouds and the most leveraged
AI-infrastructure buyers). If vendor/circular financing tightens, these tend to crack before the chip makers.
"""
from __future__ import annotations

import math

import pandas as pd

from . import volume
from .prices import max_drawdown_from_high, pct_change, sma

ROLE = {
    "CRWV": "Neocloud (GPU cloud); Nvidia-backed customer",
    "NBIS": "Neocloud (GPU cloud)",
    "IREN": "Neocloud / ex-bitcoin miner turned AI data centers",
    "ORCL": "AI data-center builder; large OpenAI contract, heavy debt-funded capex",
}


def analyze(closes: pd.DataFrame, ohlc: pd.DataFrame, tickers: list[str], bench: str = "SMH") -> dict:
    rows = []
    for t in tickers:
        if t not in closes or closes[t].notna().sum() < 60:
            continue
        s = closes[t].dropna()
        last = float(s.iloc[-1])
        vol = volume.analyze(ohlc, t)
        rows.append({
            "ticker": t, "role": ROLE.get(t, ""), "price": last,
            "chg_1d": pct_change(s, 1), "chg_1w": pct_change(s, 5), "chg_1m": pct_change(s, 21),
            "vs_50dma": (last / sma(s, 50) - 1) * 100,
            "vs_200dma": (last / sma(s, 200) - 1) * 100 if len(s) >= 200 else float("nan"),
            "off_high": max_drawdown_from_high(s),
            "rs_vs_bench_20d": pct_change(s, 20) - pct_change(closes[bench], 20),
            "volume_verdict": vol.get("verdict"), "rvol": vol.get("rvol"),
            "distribution_days_25": vol.get("distribution_days_25"),
        })
    if not rows:
        return {}

    n = len(rows)
    avg = lambda k: sum(r[k] for r in rows if not math.isnan(r[k])) / n
    # equal-weight basket vs benchmark over 20 days
    basket = closes[[r["ticker"] for r in rows]].dropna().pct_change(fill_method=None).mean(axis=1).add(1).cumprod()
    rel_20d = float((basket.iloc[-1] / basket.iloc[-21] - 1) * 100) - pct_change(closes[bench], 20)

    checks = [
        ("Basket average down 15%+ over 1 month", avg("chg_1m") <= -15, f"avg 1m {avg('chg_1m'):+.1f}%"),
        ("Most names below their 50-day", sum(r["vs_50dma"] < 0 for r in rows) > n / 2,
         f"{sum(r['vs_50dma'] < 0 for r in rows)}/{n} below 50-day"),
        (f"Basket lagging {bench} by 5+ pts (20d)", rel_20d <= -5, f"{rel_20d:+.1f} pts vs {bench}"),
        ("Most names in volume Distribution", sum(r["volume_verdict"] == "Distribution" for r in rows) > n / 2,
         f"{sum(r['volume_verdict'] == 'Distribution' for r in rows)}/{n} in Distribution"),
        ("A name down 30%+ in 1 month", any(r["chg_1m"] <= -30 for r in rows),
         ", ".join(f"{r['ticker']} {r['chg_1m']:+.0f}%" for r in rows if r["chg_1m"] <= -30) or "none"),
    ]
    score = sum(1 for _, on, _ in checks if on)
    level = "HIGH" if score >= 4 else "ELEVATED" if score >= 2 else "LOW"
    return {
        "benchmark": bench, "rows": rows, "score": score, "level": level,
        "basket_avg_1m": avg("chg_1m"), "basket_avg_off_high": avg("off_high"), "basket_vs_bench_20d": rel_20d,
        "checks": [{"name": c, "on": bool(on), "detail": d} for c, on, d in checks],
    }
