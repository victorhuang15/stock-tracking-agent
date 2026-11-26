"""Headline news via Google News RSS (no API key needed)."""
from __future__ import annotations

import datetime as dt
import time
import urllib.parse

import feedparser

BASE = "https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"


def search(query: str, limit: int = 8, lookback_days: int = 7) -> list[dict]:
    q = urllib.parse.quote(f"{query} when:{lookback_days}d")
    feed = feedparser.parse(BASE.format(q=q))
    out, seen = [], set()
    for e in feed.entries:
        title = e.get("title", "")
        src = e.get("source", {}).get("title", "")
        if src and title.endswith(f" - {src}"):
            title = title[: -len(src) - 3]
        key = title.lower()[:80]
        if key in seen:
            continue
        seen.add(key)
        published = e.get("published_parsed")
        out.append({
            "title": title,
            "source": src,
            "link": e.get("link", ""),
            "published": dt.datetime(*published[:6]).strftime("%Y-%m-%d %H:%M") if published else "",
            "_ts": time.mktime(published) if published else 0,
        })
    out.sort(key=lambda x: -x["_ts"])
    for o in out:
        o.pop("_ts")
    return out[:limit]


def holding_news(ticker: str, name: str, limit: int, lookback_days: int) -> list[dict]:
    return search(f'"{name}" OR "{ticker} stock"', limit, lookback_days)


def earnings_call_news(ticker: str, name: str, lookback_days: int = 120) -> list[dict]:
    return search(f'"{name}" earnings call guidance', 5, lookback_days)
