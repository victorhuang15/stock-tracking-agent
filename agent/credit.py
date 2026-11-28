"""Credit turning-point monitor.

Main gauge: high-yield bonds vs Treasuries (HYG/IEF). When it falls, investors are demanding more to lend to
risky companies. The stabilization rule comes from a 2007-2026 check of every S&P 500 decline of 15%+ and
SMH decline of 25%+: credit "stabilized" = HYG/IEF closes at least 2% above its selloff low AND above its
20-day average. Historically that fired 1-3 weeks after the stock bottom in 4 of 5 S&P 500 cases (a
confirmation, not an early warning); in 2022 it fired in July and stocks still made a lower low in October.
"""
from __future__ import annotations

import math

import pandas as pd

LOOKBACK = 126       # trading days (~6 months) used to find the selloff low
TRIGGER = 0.02       # 2% above the low
MA = 20

LENDERS = {"BIZD": "BDC ETF (private-credit lenders)", "OWL": "Blue Owl — large AI data-center lender",
           "ARCC": "Ares Capital — largest BDC"}
RATIOS = [("HYG", "IEF", "High-yield bonds vs Treasuries"), ("JNK", "IEF", "High-yield (JNK) vs Treasuries"),
          ("LQD", "IEF", "Investment-grade bonds vs Treasuries")]

HISTORY = [  # stock bottom, credit low vs bottom, stabilization signal vs bottom, rise missed, next 60 days
    ("S&P 500", "Mar 2009", "same day", "+7 days", "+11%", "+25%"),
    ("S&P 500", "Dec 2018", "same day", "+14 days", "+8%", "+13%"),
    ("S&P 500", "Mar 2020", "same day", "+16 days", "+23%", "+16%"),
    ("S&P 500", "Apr 2025", "4 days before", "+9 days", "+6%", "+19%"),
    ("S&P 500", "Oct 2022", "99 days before", "96 days before", "—", "−6% (false signal)"),
    ("SMH", "Nov 2008", "109 days after", "+116 days", "+21%", "+24%"),
]


def _pct(a, b):
    return (a / b - 1) * 100 if b else float("nan")


def analyze(closes: pd.DataFrame, fin: dict | None = None) -> dict:
    if "HYG" not in closes or "IEF" not in closes:
        return {}
    r = (closes["HYG"] / closes["IEF"]).dropna()
    win = r.iloc[-LOOKBACK:]
    low, low_d = float(win.min()), win.idxmin()
    now, ma = float(r.iloc[-1]), float(r.iloc[-MA:].mean())
    trigger = low * (1 + TRIGGER)
    days_since_low = int(len(r) - 1 - r.index.get_loc(low_d))
    above_low = _pct(now, low)
    if days_since_low == 0:
        status, tone = "New low", "bad"
        why = "High-yield bonds vs Treasuries closed at the lowest level of this selloff — credit stress is still building."
    elif now >= trigger and now > ma:
        status, tone = "Stabilizing", "good"
        why = (f"HYG/IEF is {above_low:.1f}% above its {low_d.date()} low and above its 20-day average — the historical "
               "confirmation that credit has turned.")
    else:
        status, tone = "Not stabilized", "warn"
        need = []
        if now < trigger:
            need.append(f"a close above {trigger:.4f} (+{_pct(trigger, now):.1f}% from here)")
        if now <= ma:
            need.append(f"a close above its 20-day average ({ma:.4f})")
        why = (f"HYG/IEF is {above_low:+.1f}% vs its {low_d.date()} low ({days_since_low} sessions ago). "
               f"Stabilizing needs {' and '.join(need)}.")

    ratios = []
    for a, b, label in RATIOS:
        if a in closes and b in closes:
            x = (closes[a] / closes[b]).dropna()
            if len(x) > 63:
                ratios.append({"label": label, "pair": f"{a}/{b}", "d5": _pct(x.iloc[-1], x.iloc[-6]),
                               "d20": _pct(x.iloc[-1], x.iloc[-21]), "off_high_1y": _pct(x.iloc[-1], x.iloc[-252:].max())})
    lenders = []
    for t, role in LENDERS.items():
        if t in closes:
            s = closes[t].dropna()
            if len(s) > 63:
                rel = (s / closes["SPY"]).dropna() if "SPY" in closes else None
                lenders.append({"ticker": t, "role": role, "price": float(s.iloc[-1]), "d5": _pct(s.iloc[-1], s.iloc[-6]),
                                "m1": _pct(s.iloc[-1], s.iloc[-22]), "off_high_1y": _pct(s.iloc[-1], s.iloc[-252:].max()),
                                "vs_spy_20d": _pct(rel.iloc[-1], rel.iloc[-21]) if rel is not None else None})
    borrowers = [{"ticker": x["ticker"], "role": x.get("role"), "m1": x.get("chg_1m"), "w1": x.get("chg_1w"),
                  "off_high": x.get("off_high")} for x in (fin or {}).get("rows", [])]
    spark = [float(v) for v in r.iloc[-LOOKBACK:].tolist()]
    spark_ma = [None if pd.isna(v) else float(v) for v in r.rolling(MA).mean().iloc[-LOOKBACK:].tolist()]
    spark_dates = [d.date().isoformat() for d in r.index[-LOOKBACK:]]
    return {"status": status, "tone": tone, "why": why, "ratio": now, "low": low, "low_date": low_d.date().isoformat(),
            "days_since_low": days_since_low, "pct_above_low": above_low, "ma20": ma, "trigger": trigger,
            "ratios": ratios, "lenders": lenders, "borrowers": borrowers, "spark": spark, "spark_ma": spark_ma, "spark_dates": spark_dates,
            "history": HISTORY}
