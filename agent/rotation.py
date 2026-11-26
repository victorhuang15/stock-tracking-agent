"""Sector rotation: Relative Rotation Graph (RRG-style) positions and key ratio signals."""
from __future__ import annotations

import pandas as pd

SECTORS = {
    "XLK": "Technology", "SMH": "Semiconductors", "IGV": "Software", "XLC": "Communication",
    "XLY": "Cons. Discretionary", "XRT": "Retail", "XLP": "Cons. Staples", "XLV": "Health Care",
    "XLF": "Financials", "XLI": "Industrials", "XLE": "Energy", "XLB": "Materials",
    "XLU": "Utilities", "XLRE": "Real Estate", "UFO": "Space",
}

# (numerator, denominator, label, what "rising" means)
RATIOS = [
    ("XLY", "XLK", "Discretionary vs Tech", "money moving from tech into consumer"),
    ("XLP", "XLK", "Staples vs Tech", "defensive rotation out of tech"),
    ("XRT", "SMH", "Retail vs Semis", "consumer cyclicals beating AI hardware"),
    ("XLY", "XLP", "Discretionary vs Staples", "risk-on consumer (falling = defensive)"),
    ("RSP", "SPY", "Equal vs Cap weight", "broadening beyond mega-caps"),
    ("SMH", "SPY", "Semis vs Market", "AI hardware leadership"),
]

DEFENSIVE = {"XLP", "XLV", "XLU", "XLRE"}
OFFENSIVE = {"XLK", "SMH", "IGV", "XLY", "XRT", "XLC", "XLF", "XLI"}


def _rrg_series(s: pd.Series, bench: pd.Series, n: int = 63, m: int = 10) -> tuple[pd.Series, pd.Series]:
    """JdK-style approximation: RS-Ratio = RS normalized to its n-day mean; RS-Momentum = m-day rate of change of that."""
    rs = (s / bench).dropna().ewm(span=10, adjust=False).mean()  # smooth daily noise
    ratio = 100 * rs / rs.rolling(n).mean()
    mom = 100 * ratio / ratio.shift(m)
    return ratio, mom


def _quadrant(r: float, m: float) -> str:
    if r >= 100 and m >= 100: return "Leading"
    if r >= 100: return "Weakening"
    if m >= 100: return "Improving"
    return "Lagging"


def analyze(df: pd.DataFrame, bench: str = "SPY", tail: int = 5, tail_step: int = 5) -> dict:
    sectors = []
    for t, name in SECTORS.items():
        if t not in df or df[t].notna().sum() < 120:
            continue
        ratio, mom = _rrg_series(df[t], df[bench])
        ratio, mom = ratio.dropna(), mom.dropna()
        if mom.empty:
            continue
        r, mo = float(ratio.iloc[-1]), float(mom.iloc[-1])
        # weekly-spaced trail so you can see direction of travel
        trail = [(round(float(ratio.iloc[-1 - i * tail_step]), 2), round(float(mom.iloc[-1 - i * tail_step]), 2))
                 for i in range(tail - 1, -1, -1) if len(mom) > i * tail_step]
        prev_q = _quadrant(*trail[-2]) if len(trail) >= 2 else None
        sectors.append({
            "etf": t, "name": name, "rs_ratio": round(r, 2), "rs_momentum": round(mo, 2),
            "quadrant": _quadrant(r, mo), "prev_quadrant_1w": prev_q, "trail": trail,
        })

    ratios = []
    for a, b, label, meaning in RATIOS:
        if a not in df or b not in df:
            continue
        s = (df[a] / df[b]).dropna()
        ma50 = s.iloc[-50:].mean()
        last = s.iloc[-1]
        prev_above = s.iloc[-6] > s.iloc[-55:-5].mean()
        above = last > ma50
        ratios.append({
            "pair": f"{a}/{b}", "label": label, "meaning": meaning,
            "vs_own_50dma": float((last / ma50 - 1) * 100),
            "chg_20d": float((last / s.iloc[-21] - 1) * 100),
            "chg_60d": float((last / s.iloc[-61] - 1) * 100),
            "pctile_3y": float((s.iloc[-756:] < last).mean() * 100),
            "trend": "rising" if above else "falling",
            "crossed_1w": None if above == prev_above else ("crossed above 50d" if above else "crossed below 50d"),
        })

    lead = [s for s in sectors if s["quadrant"] == "Leading"]
    d_lead = sum(s["etf"] in DEFENSIVE for s in lead)
    o_lead = sum(s["etf"] in OFFENSIVE for s in lead)
    tech = {s["etf"]: s["quadrant"] for s in sectors if s["etf"] in ("XLK", "SMH", "IGV")}
    r_map = {x["pair"]: x for x in ratios}
    notes = []
    if all(q in ("Lagging", "Weakening") for q in tech.values()) and tech:
        notes.append("Tech/semis/software all Lagging or Weakening vs SPY — leadership has rotated away from AI.")
    elif any(q == "Improving" for q in tech.values()):
        notes.append("Part of tech is in Improving — watch for a return of AI leadership.")
    yp = r_map.get("XLY/XLP")
    if yp and yp["trend"] == "falling" and d_lead >= 2:
        notes.append(f"Defensive tilt: staples beating discretionary and {d_lead} defensive sectors Leading.")
    elif yp and yp["trend"] == "rising":
        notes.append("Risk-on consumer: discretionary beating staples.")
    for x in ratios:
        if x["crossed_1w"]:
            notes.append(f"{x['pair']} {x['crossed_1w']} this week ({x['label']}).")
        if x["pctile_3y"] <= 10 or x["pctile_3y"] >= 90:
            notes.append(f"{x['pair']} at {x['pctile_3y']:.0f}th percentile of 3 years — stretched.")

    return {
        "benchmark": bench, "sectors": sectors, "ratios": ratios,
        "leading_defensive": d_lead, "leading_offensive": o_lead, "notes": notes,
    }
