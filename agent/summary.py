"""Plain-language summary: a verdict, how to read the day, a health checklist, and what to watch next.

Rule-based, so it works without an API key. Everything here is derived from the snapshot plus
the day's OHLC bars; wording is descriptive (conditions and levels), not buy/sell guidance.
"""
from __future__ import annotations

import math

import pandas as pd


def _f(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


def _g(d, *keys):
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def _day(ohlc: pd.DataFrame, t: str) -> dict | None:
    """Gap, day change and where the close sat in the day's range for ticker t."""
    try:
        o, h, l, c = (ohlc[f][t].dropna() for f in ("Open", "High", "Low", "Close"))
    except KeyError:
        return None
    if len(c) < 2 or len(o) < 1:
        return None
    pc, O, H, L, C = c.iloc[-2], o.iloc[-1], h.iloc[-1], l.iloc[-1], c.iloc[-1]
    rng = H - L
    return {"gap": (O / pc - 1) * 100, "day": (C / pc - 1) * 100,
            "close_loc": (C - L) / rng * 100 if rng > 0 else None}


def _describe(name: str, d: dict) -> tuple[str | None, str]:
    gap, day, loc = d["gap"], d["day"], d["close_loc"]
    s = f"{name} {'rose' if day >= 0 else 'fell'} {abs(day):.1f}%"
    if abs(gap) >= 1 and gap * day > 0:
        if abs(day) < abs(gap) - 0.5:
            s += (f" after opening {gap:+.1f}%, so the rally faded during the session" if gap > 0 else
                  f" after opening {gap:+.1f}%, so buyers won back most of the early drop" if abs(day) < abs(gap) / 2 else
                  f" after opening {gap:+.1f}%, so buyers won back part of the early drop")
        elif abs(day) > abs(gap) + 0.5:
            s += f"; it opened {gap:+.1f}% and kept building during the session"
        else:
            s += f", nearly all of it from the {gap:+.1f}% opening gap"
    tone = None
    if loc is not None:
        where = "near the day's high" if loc >= 70 else "near the day's low" if loc <= 30 else "mid-range"
        s += f". Closed {where} ({loc:.0f}% of the range)"
        if day > 0 and loc <= 30:
            s += " — sellers used the rally to exit"
            tone = "bad"
        elif day < 0 and loc >= 70:
            s += " — buyers stepped in before the close"
            tone = "good"
        elif day < 0 and loc <= 30:
            tone = "bad"
        elif day > 0 and loc >= 70:
            tone = "good"
    return tone, s + "."


def _checks(snap: dict) -> list[dict]:
    """Conditions that describe a healthy market. Each returns value text and whether it is met."""
    if not snap:
        return []
    v, t, b = _g(snap, "market", "vol") or {}, _g(snap, "market", "trend") or {}, _g(snap, "market", "breadth") or {}
    sb, rot = _g(snap, "market", "semis_breadth") or {}, _g(snap, "market", "rotation") or {}
    out = []

    def add(key, label, val, ok, txt, target):
        if val is not None:
            out.append({"key": key, "label": label, "ok": bool(ok), "txt": txt, "target": target})

    tr = _f(v.get("term_ratio"))
    add("term", "VIX term structure (VIX/VIX3M)", tr, tr is not None and tr < 1.0, f"{tr:.2f}" if tr else "", "below 1.00 (no backwardation)")
    vix = _f(v.get("vix"))
    add("vix", "VIX", vix, vix is not None and vix < 20, f"{vix:.1f}" if vix else "", "below 20")
    s200, spy = _f(t.get("spy_vs_200dma")), _f(t.get("spy"))
    lvl = spy / (1 + s200 / 100) if None not in (s200, spy) else None
    add("spy200", "S&P 500 vs its 200-day", s200, s200 is not None and s200 > 0, f"{s200:+.1f}%" if s200 is not None else "",
        f"above (about {lvl:,.0f})" if lvl else "above")
    p50 = _f(b.get("pct_above_50dma"))
    add("breadth", "Large caps above their 50-day", p50, p50 is not None and p50 >= 50, f"{p50:.0f}%" if p50 is not None else "", "50% or more")
    s50 = _f(sb.get("pct_above_50dma"))
    add("semis", "Semis above their 50-day", s50, s50 is not None and s50 >= 50, f"{s50:.0f}%" if s50 is not None else "", "50% or more")
    cr = _f(rot.get("credit_hyg_vs_ief_20d"))
    add("credit", "Credit appetite (HYG/IEF, 20d)", cr, cr is not None and cr > -1.0, f"{cr:+.2f}%" if cr is not None else "", "above −1%")
    fl = _g(snap, "ai_financing", "level")
    add("aifin", "AI financing stress", fl, fl and fl != "HIGH", fl or "", "LOW or ELEVATED")
    hs = [h for h in snap.get("holdings", []) if not h.get("planned") and _f(_g(h, "volume", "vs_vwap20")) is not None]
    if hs:
        up = sum(_f(h["volume"]["vs_vwap20"]) >= 0 for h in hs)
        add("vwap", "Your holdings above their 20-day VWAP", up, up * 2 >= len(hs), f"{up} of {len(hs)}", "at least half")
    return out


def build(snap: dict, prev: dict | None, closes: pd.DataFrame, ohlc: pd.DataFrame) -> dict:
    checks = _checks(snap)
    prev_by = {c["key"]: c for c in _checks(prev or {})}
    for c in checks:
        p = prev_by.get(c["key"])
        c["prev_txt"], c["prev_ok"] = (p["txt"], p["ok"]) if p else (None, None)
    met, n = sum(c["ok"] for c in checks), len(checks)
    prev_met = sum(c["ok"] for c in prev_by.values()) if prev_by else None

    spy_d = _day(ohlc, "SPY")
    spy_move = spy_d["day"] if spy_d else 0.0
    up, down = spy_move >= 1.5, spy_move <= -1.5
    if met <= n * 0.4:
        state = "Stress"
        headline = ("Relief rally, but the stress signals haven't cleared" if up else
                    "Selling continues and stress signals dominate" if down else "Stress signals still dominate")
        meaning = ("Most conditions that mark a healthy market are not met. In this state moves are large in both "
                   "directions, and a rally is unconfirmed until volatility, credit and breadth improve together.")
    elif met < n * 0.75:
        state = "Repairing"
        headline = ("Repair under way, not yet confirmed" if up else "Partial repair being tested" if down
                    else "Mixed — partial repair")
        meaning = ("Some conditions have recovered and others have not. The useful question for the next sessions is "
                   "whether the improvement holds for several days rather than one.")
    else:
        state = "Healthy"
        headline = "Healthy backdrop, but a sharp down day to watch" if down else "Conditions broadly healthy"
        meaning = ("Most conditions are met. The main risks are scheduled events (earnings, the Fed) and any "
                   "condition on the checklist flipping back.")

    reg = _g(snap, "market", "regime") or {}
    prev_reg = _g(prev or {}, "market", "regime") or {}

    # What changed
    ch = snap.get("changes") or {}
    changed = [(t, x) for t, x in (ch.get("notes") or []) if not x.startswith(("Every sector", "Past week"))][:5]
    moves = sorted((h for h in ch.get("holdings", []) if h.get("chg") is not None), key=lambda h: -abs(h["chg"]))
    hold_line = ", ".join(f"{h['ticker']}{' (planned)' if h.get('planned') else ''} {h['chg']:+.1f}%" for h in moves)

    # How to read the session
    read = []
    for t, name in (("SPY", "The S&P 500 (SPY)"), ("QQQ", "The Nasdaq 100 (QQQ)"), ("SMH", "Semis (SMH)")):
        d = _day(ohlc, t)
        if d:
            read.append(_describe(name, d))
    hold = [h for h in snap.get("holdings", []) if not h.get("planned")]
    days = {h["ticker"]: _day(ohlc, h["ticker"]) for h in hold}
    big = [h for h in hold if abs(_f(h.get("chg_1d")) or 0) >= 2]
    if big:
        heavy = [h for h in big if (_f(_g(h, "volume", "rvol")) or 0) >= 1.5]
        light = [h for h in big if (_f(_g(h, "volume", "rvol")) or 0) < 1.1]
        direction = "rallied" if sum(_f(h["chg_1d"]) for h in big) > 0 else "fell"
        if heavy:
            names = ", ".join("{} {:.1f}×".format(h["ticker"], h["volume"]["rvol"]) for h in heavy)
            read.append(("info", f"{names} {direction} on heavy volume "
                                 "(1.5× normal or more), so there is more conviction behind those moves."))
        if light:
            read.append(("info", f"{', '.join(h['ticker'] for h in light)} moved on about normal or light volume, "
                                 "so there is less conviction behind those moves."))
    faded = [(t, d) for t, d in days.items() if d and abs(d["gap"]) >= 2 and d["gap"] * d["day"] > 0 and abs(d["gap"]) - abs(d["day"]) >= max(1.5, 0.1 * abs(d["gap"]))]
    fmt = lambda xs: ", ".join(f"{t} ({d['gap']:+.1f}% at the open, {d['day']:+.1f}% at the close)" for t, d in xs)
    gave_back = [(t, d) for t, d in faded if d["gap"] > 0]
    recovered = [(t, d) for t, d in faded if d["gap"] < 0]
    if gave_back:
        read.append(("bad", "Gave back part of an opening rally: " + fmt(gave_back) + "."))
    if recovered:
        read.append(("good", "Recovered from an opening drop: " + fmt(recovered) + "."))
    vw = [h for h in hold if _f(_g(h, "volume", "vs_vwap20")) is not None]
    below = [h["ticker"] for h in vw if h["volume"]["vs_vwap20"] < 0]
    if vw:
        if len(below) == len(vw):
            read.append(("bad", "Every holding is still below its 20-day VWAP: the average buyer of the past month is "
                                "underwater, which tends to bring selling into rallies."))
        elif not below:
            read.append(("good", "Every holding is above its 20-day VWAP: recent buyers are in profit, which tends to support dips."))
        else:
            read.append((None, f"{len(below)} of {len(vw)} holdings are below their 20-day VWAP ({', '.join(below)})."))
    dist = [h["ticker"] for h in hold if _g(h, "volume", "verdict") == "Distribution"]
    if dist:
        read.append((None, f"Volume read is Distribution for {', '.join(dist)}. These reads look back up to 25 sessions, so "
                           "they lag turning points; a move to Mixed would be the first change to look for."))
    streak = _f(_g(snap, "market", "vol", "backwardation_streak")) or 0
    if streak >= 1:
        read.append(("bad", f"VIX term structure has been in backwardation for {streak:.0f} session{'s' if streak > 1 else ''}; "
                            "a close below 1.00 would end it."))

    # What to watch next
    events = [c for c in snap.get("earnings_calendar") or [] if c["days_until"] <= 10]
    levels = []
    vw_by = {h["ticker"]: _f(_g(h, "volume", "vwap20")) for h in snap.get("holdings", [])}
    planned = [h["ticker"] for h in snap.get("holdings", []) if h.get("planned")]
    for t in ["SPY", "QQQ"] + [h["ticker"] for h in hold] + planned:
        if t not in closes:
            continue
        s = closes[t].dropna()
        if len(s) < 200:
            continue
        price, ma200, low10 = float(s.iloc[-1]), float(s.iloc[-200:].mean()), float(s.iloc[-10:].min())
        levels.append({"ticker": t, "planned": t in planned, "price": price, "vwap20": vw_by.get(t), "ma200": ma200, "low10": low10,
                       "vs_vwap20": (price / vw_by[t] - 1) * 100 if vw_by.get(t) else None,
                       "vs_ma200": (price / ma200 - 1) * 100, "vs_low10": (price / low10 - 1) * 100})

    unmet = [c for c in checks if not c["ok"]]
    scen = []
    spy_lv = next((l for l in levels if l["ticker"] == "SPY"), None)
    if unmet:
        scen.append(("good", "Confirmation of a healthier market would come from: "
                     + "; ".join(f"{c['label']}: {c['target']} (now {c['txt']})" for c in unmet[:4]) + "."))
    if spy_lv and spy_lv["vs_low10"] > 0.5:
        scen.append(("bad", f"A close back below the S&P 500's 10-day low (about {spy_lv['low10']:,.0f}) would mean the bounce "
                            "failed and the recent lows are being retested."))
    if state != "Healthy":
        scen.append((None, "One-day rebounds in a stressed market are common; the signal is whether gains hold for several "
                           "sessions while the checklist count rises."))
    else:
        flips = [c for c in checks if c["ok"]][:3]
        scen.append(("bad", "First warning signs would be any of these flipping: " + ", ".join(c["label"] for c in flips) + "."))

    seen, heads = set(), []
    for x in sorted(snap.get("news", {}).get("_market", []), key=lambda x: x.get("published") or "", reverse=True):
        if x["title"] not in seen:
            seen.add(x["title"])
            heads.append(x)
    return {
        "state": state, "headline": headline, "meaning": meaning, "met": met, "n": n, "prev_met": prev_met,
        "posture": reg.get("posture"), "score": reg.get("score"), "prev_score": prev_reg.get("score"),
        "changed": changed, "holdings_line": hold_line, "read": read, "checks": checks,
        "events": events, "levels": levels, "scenarios": scen, "headlines": heads[:5],
    }
