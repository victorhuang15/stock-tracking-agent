"""Power & permitting tracker for the AI data-center buildout.

Two things can slow the buildout even when money is available: local pushback (moratoriums, lawsuits,
zoning fights over power, water and noise) and power supply (grid connections, on-site generation).
This tracks a basket of power stocks that benefit from the buildout and the flow of related headlines.
Slower builds mainly shift the timing of AI chip demand rather than cancel it.
"""
from __future__ import annotations

import re

import pandas as pd

ROLES = {"BE": "Bloom Energy — on-site fuel cells", "VST": "Vistra — power generation",
         "CEG": "Constellation — nuclear power", "GEV": "GE Vernova — gas turbines & grid equipment"}

PUSHBACK = re.compile(r"\b(moratori\w*|lawsuits?|sues?|sued|suing|zoning|ban(s|ned)?|pause[sd]?|halt\w*|opposition|oppose\w*|"
                      r"residents|ordinance|rezon\w*|referendum|water rights?|noise|deny|denied|reject\w*)\b", re.I)
POWER = re.compile(r"\b(grid|power|electric\w*|utilit\w*|fuel cells?|nuclear|turbines?|gigawatts?|megawatts?|GW|MW|"
                   r"energy|interconnect\w*|substation|ppa)\b", re.I)


def _pct(a, b):
    return (a / b - 1) * 100 if b else float("nan")


def analyze(closes: pd.DataFrame, tickers: list[str]) -> dict:
    rows = []
    for t in tickers:
        if t not in closes:
            continue
        s = closes[t].dropna()
        if len(s) < 63:
            continue
        rel = (s / closes["SPY"]).dropna() if "SPY" in closes else None
        rows.append({"ticker": t, "role": ROLES.get(t, ""), "price": float(s.iloc[-1]),
                     "d1": _pct(s.iloc[-1], s.iloc[-2]), "w1": _pct(s.iloc[-1], s.iloc[-6]),
                     "m1": _pct(s.iloc[-1], s.iloc[-22]), "off_high": _pct(s.iloc[-1], s.iloc[-252:].max()),
                     "vs_spy_20d": _pct(rel.iloc[-1], rel.iloc[-21]) if rel is not None and len(rel) > 21 else None})
    avg = lambda k: sum(r[k] for r in rows) / len(rows) if rows else None
    return {"rows": rows, "basket_w1": avg("w1"), "basket_m1": avg("m1"), "basket_vs_spy_20d": avg("vs_spy_20d")}


def classify(headlines: list[dict]) -> dict:
    """Split data-center headlines into local pushback vs power supply (a headline can't be both)."""
    seen, push, power = set(), [], []
    for n in sorted(headlines, key=lambda n: n.get("published") or "", reverse=True):
        t = n["title"]
        if t in seen or "data center" not in t.lower().replace("data-center", "data center").replace("datacenter", "data center") \
                and "data centre" not in t.lower():
            continue
        seen.add(t)
        if PUSHBACK.search(t):
            push.append(n)
        elif POWER.search(t):
            power.append(n)
    return {"pushback": push, "power": power, "pushback_count": len(push)}
