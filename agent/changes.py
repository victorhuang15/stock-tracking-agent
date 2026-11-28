"""Day-over-day changes: compare this run's snapshot with the previous one."""
from __future__ import annotations

import re


def _g(d, *keys):
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


# (group, label, path, kind, higher_is) — kind: num / pct / ratio / int / bp
MARKET_ROWS = [
    ("Regime", "Regime score", ("market", "regime", "score"), "int", "good"),
    ("Volatility", "VIX", ("market", "vol", "vix"), "num", "bad"),
    ("Volatility", "VIX / VIX3M", ("market", "vol", "term_ratio"), "ratio", "bad"),
    ("Volatility", "VVIX (vol of vol)", ("market", "vol", "vvix"), "num", "bad"),
    ("Volatility", "MOVE (bond vol)", ("market", "vol", "move"), "num", "bad"),
    ("Trend", "S&P 500 (SPY)", ("market", "trend", "spy"), "num", "good"),
    ("Trend", "SPY vs 50-day", ("market", "trend", "spy_vs_50dma"), "pct", "good"),
    ("Trend", "SPY vs 200-day", ("market", "trend", "spy_vs_200dma"), "pct", "good"),
    ("Breadth", "Large caps above 50-day", ("market", "breadth", "pct_above_50dma"), "pctlvl", "good"),
    ("Breadth", "Large caps above 200-day", ("market", "breadth", "pct_above_200dma"), "pctlvl", "good"),
    ("Breadth", "Near 52-week highs", ("market", "breadth", "near_52w_highs"), "int", "good"),
    ("Breadth", "Near 52-week lows", ("market", "breadth", "near_52w_lows"), "int", "bad"),
    ("Breadth", "Semis above 50-day", ("market", "semis_breadth", "pct_above_50dma"), "pctlvl", "good"),
    ("Credit & rates", "Credit appetite (HYG/IEF, 20d)", ("market", "rotation", "credit_hyg_vs_ief_20d"), "pct", "good"),
    ("Credit & rates", "US 10-year yield", ("market", "macro", "us10y"), "yield", "bad"),
    ("Credit & rates", "Dollar index (DXY)", ("market", "macro", "dxy"), "num", None),
    ("AI theme", "Semis vs market (SMH/SPY, 20d)", ("market", "rotation", "semis_vs_spy_20d"), "pct", "good"),
    ("AI theme", "AI financing stress score", ("ai_financing", "score"), "int", "bad"),
]


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def compare(prev: dict, cur: dict) -> dict:
    rows = []
    for group, label, path, kind, higher in MARKET_ROWS:
        a, b = _num(_g(prev, *path)), _num(_g(cur, *path))
        if b is None:
            continue
        d = None if a is None else b - a
        tone = None
        if d and higher:
            tone = "good" if (d > 0) == (higher == "good") else "bad"
        rows.append({"group": group, "label": label, "prev": a, "now": b, "delta": d, "kind": kind, "tone": tone})

    notes = []
    pa, pb = _g(prev, "market", "regime", "posture"), _g(cur, "market", "regime", "posture")
    sa, sb = _g(prev, "market", "regime", "score"), _g(cur, "market", "regime", "score")
    if pa and pb and pa != pb:
        notes.append(("bad" if (sb or 0) < (sa or 0) else "good", f"Regime moved from {pa} to {pb} (score {sa:+d} → {sb:+d})."))
    elif sa is not None and sb is not None and sa != sb:
        notes.append(("bad" if sb < sa else "good", f"Regime still {pb}, score {sa:+d} → {sb:+d}."))

    def crossed(path, level, up_text, down_text):
        a, b = _num(_g(prev, *path)), _num(_g(cur, *path))
        if a is None or b is None:
            return
        if a < level <= b:
            notes.append(up_text)
        elif b < level <= a:
            notes.append(down_text)

    crossed(("market", "trend", "spy_vs_200dma"), 0, ("good", "S&P 500 closed back above its 200-day average."),
            ("bad", "S&P 500 closed below its 200-day average."))
    crossed(("market", "trend", "spy_vs_50dma"), 0, ("good", "S&P 500 reclaimed its 50-day average."),
            ("bad", "S&P 500 fell below its 50-day average."))
    for lvl in (20, 25, 30):
        crossed(("market", "vol", "vix"), lvl, ("bad", f"VIX rose above {lvl}."), ("good", f"VIX fell back below {lvl}."))
    crossed(("market", "vol", "term_ratio"), 1.0, ("bad", "VIX term structure flipped into backwardation (near-term fear)."),
            ("good", "VIX backwardation cleared — near-term fear eased."))
    streak = _g(cur, "market", "vol", "backwardation_streak")
    if streak and streak >= 2:
        notes.append(("bad", f"Backwardation has lasted {streak} sessions in a row "
                             f"(1–3 days is typical of a short spike; longer runs were the riskier pattern historically)."))
    crossed(("market", "breadth", "pct_above_200dma"), 50, ("good", "Half or more of large caps are back above their 200-day."),
            ("bad", "Fewer than half of large caps are now above their 200-day."))
    crossed(("market", "breadth", "pct_above_50dma"), 50, ("good", "Half or more of large caps are back above their 50-day."),
            ("bad", "Fewer than half of large caps are now above their 50-day."))
    ha, la = _num(_g(prev, "market", "breadth", "near_52w_highs")), _num(_g(prev, "market", "breadth", "near_52w_lows"))
    hb, lb = _num(_g(cur, "market", "breadth", "near_52w_highs")), _num(_g(cur, "market", "breadth", "near_52w_lows"))
    if None not in (ha, la, hb, lb):
        if la <= ha and lb > hb:
            notes.append(("bad", f"Names near 52-week lows now outnumber those near highs ({lb:.0f} vs {hb:.0f})."))
        elif la > ha and lb <= hb:
            notes.append(("good", f"Names near 52-week highs are back ahead of lows ({hb:.0f} vs {lb:.0f})."))
    crossed(("market", "rotation", "credit_hyg_vs_ief_20d"), -1.0, ("good", "Credit stress eased back above −1% (HYG/IEF, 20d)."),
            ("bad", "Credit weakened past −1% (HYG/IEF, 20d) — bond market joining the stress."))
    ca, cb = _g(prev, "credit", "status"), _g(cur, "credit", "status")
    if ca and cb and ca != cb:
        notes.append(("good" if cb == "Stabilizing" else "bad" if cb == "New low" else None,
                      f"Credit monitor moved from {ca} to {cb}."))
    elif cb == "New low":
        notes.append(("bad", "High-yield bonds vs Treasuries made another new low for this selloff."))
    fa, fb = _g(prev, "ai_financing", "level"), _g(cur, "ai_financing", "level")
    if fa and fb and fa != fb:
        notes.append(("bad" if ["LOW", "ELEVATED", "HIGH"].index(fb) > ["LOW", "ELEVATED", "HIGH"].index(fa) else "good",
                      f"AI financing stress moved from {fa} to {fb}."))

    secs = _g(cur, "market", "sectors") or []
    wk = [s for s in secs if s.get("1w") is not None]
    if wk:
        best, worst = max(wk, key=lambda s: s["1w"]), min(wk, key=lambda s: s["1w"])
        if all(s["1w"] < 0 for s in wk):
            notes.append(("bad", f"Every sector fell over the past week; {worst['etf']} worst ({worst['1w']:+.1f}%), "
                                 f"{best['etf']} held up best ({best['1w']:+.1f}%)."))
        elif all(s["1w"] > 0 for s in wk):
            notes.append(("good", f"Every sector rose over the past week; {best['etf']} led ({best['1w']:+.1f}%)."))
        else:
            notes.append((None, f"Past week: {best['etf']} best ({best['1w']:+.1f}%), {worst['etf']} worst ({worst['1w']:+.1f}%)."))

    # Holdings
    prev_h = {h["ticker"]: h for h in prev.get("holdings", [])}
    hold = []
    for h in cur.get("holdings", []):
        p = prev_h.get(h["ticker"])
        v, pv = h.get("volume") or {}, (p or {}).get("volume") or {}
        events = []
        if p:
            if (p.get("vs_200dma") or 0) >= 0 > (h.get("vs_200dma") or 0):
                events.append(("bad", "fell below 200-day"))
            elif (p.get("vs_200dma") or 0) < 0 <= (h.get("vs_200dma") or 0):
                events.append(("good", "reclaimed 200-day"))
            if pv.get("vs_vwap20") is not None and v.get("vs_vwap20") is not None:
                if pv["vs_vwap20"] >= 0 > v["vs_vwap20"]:
                    events.append(("bad", "fell below 20-day VWAP"))
                elif pv["vs_vwap20"] < 0 <= v["vs_vwap20"]:
                    events.append(("good", "reclaimed 20-day VWAP"))
            if pv.get("verdict") and v.get("verdict") and pv["verdict"] != v["verdict"]:
                order = ["Distribution", "Mixed", "Accumulation"]
                events.append(("good" if order.index(v["verdict"]) > order.index(pv["verdict"]) else "bad",
                               f"volume read {pv['verdict']} → {v['verdict']}"))
            # compare flags by kind, ignoring the numbers in them ("Oversold (RSI 26)" == "Oversold (RSI 25)")
            kind = lambda t: re.sub(r"[-+]?\d[\d.,]*", "#", t)
            old_kinds = {kind(f["text"]) for f in p.get("flags", [])}
            new_flags = [f["text"] for f in h.get("flags", []) if kind(f["text"]) not in old_kinds]
            for t in sorted(new_flags):
                # the 200-day cross is already reported above
                if any(k in t for k in ("High-volume", "divergence", "Oversold", "Overbought")):
                    events.append(("info", t))
        hold.append({
            "ticker": h["ticker"], "planned": bool(h.get("planned")), "prev_price": (p or {}).get("price"), "price": h["price"],
            "chg": (h["price"] / p["price"] - 1) * 100 if p and p.get("price") else None,
            "prev_verdict": pv.get("verdict"), "verdict": v.get("verdict"),
            "prev_score": pv.get("score"), "score": v.get("score"),
            "vs_vwap20": v.get("vs_vwap20"), "rvol": v.get("rvol"), "events": events,
        })
    return {"prev_generated": prev.get("generated"), "rows": rows, "notes": notes, "holdings": hold}
