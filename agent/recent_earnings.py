"""Earnings released in the last few days by holdings and AI bellwethers: results, reaction, key disclosures."""
from __future__ import annotations

import datetime as dt
import re

import pandas as pd
import yfinance as yf

# Rest of a sentence: any text up to a period that is not a decimal point ("$115.8").
S = r"(?:[^.]|\.(?=\d))*\."

# Sentences worth surfacing from a press release / CFO commentary, in display order.
# (label, regex, optional formatter for the match)
PATTERNS = [
    ("Results", rf"reported revenue for the [a-z]+ quarter{S}|revenue (?:for|in) the [a-z]+ quarter was{S}", None),
    ("Results", rf"(?:GAAP and non-GAAP )?gross margins? (?:were|was){S}", None),
    ("Segment", rf"Data Center revenue for the [a-z]+ quarter was{S}", None),
    ("Outlook", rf"Revenue is expected to be{S}", None),
    ("Outlook", rf"(?:GAAP and non-GAAP )?gross margins? (?:are|is) expected to be{S}", None),
    ("Outlook", rf"not assuming any{S}", None),
    ("Balance sheet", rf"Accounts receivable was{S}", None),
    ("Balance sheet", rf"Inventory was{S}", None),
    ("Commitments", rf"(?:supply|purchase) commitments increased{S}", None),
    ("Commitments", rf"commitments take effect only if{S}", None),
    ("Guarantees", rf"Our exposure therefore builds{S}", None),
    ("Guarantees", r"To date, we have not made any payments related to our guarantees\.", None),
    ("Guarantees", r"maximum gross exposure related to our guarantees.{0,400}?Total \$ ?([\d.]+)",
     lambda m: f"Maximum gross exposure under customer-financing guarantees: ${m.group(1)} billion."),
]


def _clean(html_text: str) -> str:
    t = re.sub(r"<[^>]+>", " ", html_text)
    t = re.sub(r"&#\d+;|&nbsp;|&amp;", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _docs(sec, ticker: str, lookback_days: int) -> tuple[str, str] | None:
    """Return (date, combined text) of the latest earnings 8-K: press release plus any CFO commentary exhibit."""
    for f in sec.recent_filings(ticker, ["8-K"], lookback_days):
        if "Earnings" not in f["what"]:
            continue
        folder = f["url"].rsplit("/", 1)[0]
        items = [it["name"] for it in sec._get(folder + "/index.json").json()["directory"]["item"]]
        primary = f["url"].rsplit("/", 1)[1]
        picks = [n for n in items if n.lower().endswith((".htm", ".html")) and n != primary
                 and not re.match(r"(R\d+\.htm|.*-index(-headers)?\.html)$", n)
                 and not re.search(r"slide|supplement", n, re.I)]
        text = " ".join(_clean(sec._get(f"{folder}/{n}").text) for n in picks[:3])
        return f["date"], text
    return None


def _reaction(ticker: str, report_date: str, hour: int | None) -> dict:
    """Price move from the last close before the report to the latest price (incl. extended hours)."""
    try:
        daily = yf.download(ticker, period="15d", progress=False, auto_adjust=True)["Close"].squeeze().dropna()
        intr = yf.download(ticker, period="5d", interval="5m", prepost=True, progress=False)["Close"].squeeze().dropna()
    except Exception:
        return {}
    rd = pd.Timestamp(report_date)
    after_close = hour is None or hour >= 16
    base_s = daily[daily.index <= rd] if after_close else daily[daily.index < rd]
    if base_s.empty or intr.empty:
        return {}
    base, base_date = float(base_s.iloc[-1]), base_s.index[-1]
    last = float(intr.iloc[-1])
    ts = intr.index[-1]
    after = daily[daily.index > base_date]
    out = {"base_close": base, "base_date": base_date.date().isoformat(), "last": last,
           "last_time": ts.strftime("%Y-%m-%d %H:%M"), "since_pct": (last / base - 1) * 100}
    if after.empty:
        # No full session since the report yet: the reaction is the extended-hours move so far.
        session = "after hours" if ts.hour >= 16 or ts.hour < 9 or (ts.hour == 9 and ts.minute < 30) else "regular session"
        out.update({"move_pct": out["since_pct"], "session": session, "label": f"{session}, so far"})
    else:
        first = float(after.iloc[0])
        out.update({"move_pct": (first / base - 1) * 100, "session": "first session",
                    "label": f"first session ({after.index[0].date().isoformat()} close)"})
    return out


def _money(s: str) -> float | None:
    m = re.search(r"\$\s?([\d,.]+)\s*billion", s)
    return float(m.group(1).replace(",", "")) if m else None


def analyze(sec, tickers: dict[str, str], earnings_by_ticker: dict[str, dict], lookback_days: int = 7) -> list[dict]:
    """tickers: {ticker: why it matters}."""
    out = []
    today = dt.date.today()
    for t, why in tickers.items():
        e = earnings_by_ticker.get(t) or {}
        last = (e.get("history") or [{}])[0]
        if not last.get("date") or (today - dt.date.fromisoformat(last["date"])).days > lookback_days:
            continue
        row = {"ticker": t, "why": why, "date": last["date"], "eps_est": last.get("est"), "eps_actual": last.get("actual"),
               "eps_surprise_pct": last.get("surprise_pct"), "reaction": _reaction(t, last["date"], last.get("hour")),
               "key_lines": [], "notes": []}
        try:
            got = _docs(sec, t, lookback_days + 3)
        except Exception:
            got = None
        if got:
            _, text = got
            seen = set()
            for label, pat, fmt in PATTERNS:
                m = re.search(pat, text, re.I)
                if m and m.group(0) not in seen:
                    seen.add(m.group(0))
                    line = fmt(m) if fmt else m.group(0).strip()
                    row["key_lines"].append({"label": label, "text": line[0].upper() + line[1:]})
            # Revenue now vs outlook, normalizing for an extra (14th) week when the company says so
            rev_now = next((_money(k["text"]) for k in row["key_lines"] if k["label"] == "Results" and "revenue" in k["text"].lower()), None)
            rev_next = next((_money(k["text"]) for k in row["key_lines"] if k["text"].lower().startswith("revenue is expected")), None)
            if rev_now and rev_next:
                row["rev_now_b"], row["rev_guide_b"] = rev_now, rev_next
                row["guide_qoq_pct"] = (rev_next / rev_now - 1) * 100
                if re.search(r"additional week|extra week|14-week", text, re.I):
                    adj = rev_next * 13 / 14
                    row["guide_qoq_adj_pct"] = (adj / rev_now - 1) * 100
                    row["notes"].append(f"Next quarter includes an extra week. Adjusted to 13 weeks, the ${rev_next:.1f}B guide is "
                                        f"about ${adj:.1f}B, or {row['guide_qoq_adj_pct']:+.1f}% vs this quarter "
                                        f"(reported basis {row['guide_qoq_pct']:+.1f}%).")
            row["release_excerpt"] = text[:12000]  # for the Claude briefing; not shown in the report
        out.append(row)
    return out
