"""Earnings calendar + surprise history (yfinance)."""
from __future__ import annotations

import datetime as dt
import math
import time

import yfinance as yf


def earnings_info(ticker: str, retries: int = 2) -> dict:
    """Yahoo intermittently returns 401 "Invalid Crumb" under parallel load; retry when nothing came back."""
    out: dict = {}
    for attempt in range(retries + 1):
        out = _earnings_info_once(ticker)
        if out.get("next_date") or out.get("history"):
            return out
        time.sleep(1.5 * (attempt + 1))
    return out


def _earnings_info_once(ticker: str) -> dict:
    t = yf.Ticker(ticker)
    out: dict = {}
    try:
        cal = t.calendar or {}
        dates = cal.get("Earnings Date") or []
        if dates:
            nd = dates[0]
            out["next_date"] = nd.isoformat()
            out["days_until"] = (nd - dt.date.today()).days
        if cal.get("Earnings Average") is not None:
            out["eps_est"] = cal.get("Earnings Average")
        if cal.get("Revenue Average") is not None:
            out["rev_est_b"] = round(cal["Revenue Average"] / 1e9, 2)
    except Exception:
        pass
    try:
        ed = t.earnings_dates
        if ed is not None:
            hist = ed.dropna(subset=["Reported EPS"]).head(4)
            out["history"] = [
                {"date": idx.date().isoformat(), "hour": idx.hour,
                 "est": _f(r["EPS Estimate"]), "actual": _f(r["Reported EPS"]),
                 "surprise_pct": _f(r["Surprise(%)"])}
                for idx, r in hist.iterrows()
            ]
            if out["history"]:
                out["beats_last4"] = sum(1 for h in out["history"] if (h["surprise_pct"] or 0) > 0)
                out["last_date"] = out["history"][0]["date"]
            # yfinance's calendar can lag right after a report; prefer the soonest future date
            if out.get("days_until") is None or out["days_until"] < 0:
                today = dt.date.today()
                future = sorted(d.date() for d in ed.index if d.date() >= today)
                out.pop("next_date", None); out.pop("days_until", None)
                if future:
                    out["next_date"] = future[0].isoformat()
                    out["days_until"] = (future[0] - today).days
                    est = ed.loc[ed.index.date == future[0], "EPS Estimate"]
                    out["eps_est"] = _f(est.iloc[0]) if len(est) else None
    except Exception:
        pass
    return out


def _f(x):
    try:
        x = float(x)
        return None if math.isnan(x) else round(x, 2)
    except (TypeError, ValueError):
        return None
