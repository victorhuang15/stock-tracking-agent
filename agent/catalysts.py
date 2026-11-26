"""Upcoming earnings calendar: AI bellwethers + your holdings."""
from __future__ import annotations


def build(earnings_by_ticker: dict[str, dict], bellwethers: dict[str, str], holdings: list[dict],
          horizon_days: int = 60) -> list[dict]:
    held = {h["ticker"]: h for h in holdings}
    out = []
    for t, e in earnings_by_ticker.items():
        d = (e or {}).get("days_until")
        if d is None or d < 0 or d > horizon_days:
            continue
        last = (e.get("history") or [{}])[0]
        if last.get("date") == e["next_date"]:
            continue  # already reported; shown under "Just reported"
        out.append({
            "ticker": t,
            "date": e["next_date"],
            "days_until": d,
            "holding": t in held and not held[t].get("planned"),
            "planned": bool(t in held and held[t].get("planned")),
            "why": bellwethers.get(t) or (f"Your holding — {held[t].get('theme', '')}" if t in held else ""),
            "eps_est": e.get("eps_est"),
            "last_surprise_pct": last.get("surprise_pct"),
            "beats_last4": e.get("beats_last4"),
        })
    out.sort(key=lambda x: (x["days_until"], not x["holding"], x["ticker"]))
    return out
