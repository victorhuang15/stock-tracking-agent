"""Hyperscaler capex and free cash flow from SEC XBRL filings, plus slowdown signals.

Companies don't break out "AI hardware" spend; total capital expenditure (purchases of property & equipment)
is the standard proxy because data centers, GPUs and networking are now the bulk of it.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import pathlib

import yfinance as yf

COMPANIES = {"MSFT": "Microsoft", "GOOGL": "Alphabet", "AMZN": "Amazon", "META": "Meta", "ORCL": "Oracle"}
CAPEX_TAGS = ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"]
OCF_TAG = "NetCashProvidedByUsedInOperatingActivities"
START_Q = "2019Q1"


def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def _cal_q(end: dt.date) -> str:
    """Map a fiscal quarter end to the calendar quarter it mostly covers (handles Oracle's May FY, Microsoft's June FY)."""
    d = end - dt.timedelta(days=45)
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"


def _quarterly(facts: list[dict]) -> dict[str, float]:
    """Cash-flow facts are mostly year-to-date; turn them into discrete quarters."""
    by: dict[tuple[dt.date, dt.date], float] = {}
    for f in sorted(facts, key=lambda x: x.get("filed", "")):  # later filings (restatements) win
        if "start" in f and f.get("form", "").startswith(("10-Q", "10-K")):
            by[(_d(f["start"]), _d(f["end"]))] = f["val"]
    q: dict[dt.date, float] = {}
    for (s, e), v in by.items():
        if 80 <= (e - s).days <= 100:
            q[e] = v
    starts: dict[dt.date, list[dt.date]] = {}
    for s, e in by:
        starts.setdefault(s, []).append(e)
    for s, ends in starts.items():
        ends.sort()
        for e1, e2 in zip(ends, ends[1:]):
            if e2 not in q and 80 <= (e2 - e1).days <= 100:
                q[e2] = by[(s, e2)] - by[(s, e1)]
    return {_cal_q(e): v / 1e9 for e, v in q.items()}


def fetch(sec, cache_dir: pathlib.Path, max_age_days: int = 3) -> dict:
    cache = cache_dir / "capex_cache.json"
    if cache.exists():
        data = json.loads(cache.read_text(encoding="utf-8"))
        if (dt.date.today() - _d(data["fetched"])).days <= max_age_days:
            return data
    out = {"fetched": dt.date.today().isoformat(), "companies": {}}
    for t in COMPANIES:
        cik = sec.ticker_map[t]
        facts = sec._get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json").json()["facts"]["us-gaap"]
        capex: dict[str, float] = {}
        for tag in reversed(CAPEX_TAGS):  # first tag in the list wins where both exist
            if tag in facts:
                capex.update(_quarterly(facts[tag]["units"]["USD"]))
        ocf = _quarterly(facts[OCF_TAG]["units"]["USD"])
        out["companies"][t] = {"capex": capex, "ocf": ocf}
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out), encoding="utf-8")
    return out


def _qrange(a: str, b: str) -> list[str]:
    y, q = int(a[:4]), int(a[-1])
    out = []
    while f"{y}Q{q}" <= b:
        out.append(f"{y}Q{q}")
        q += 1
        if q == 5:
            y, q = y + 1, 1
    return out


def _smh_yoy(quarters: list[str]) -> dict[str, float]:
    try:
        s = yf.download("SMH", start="2017-01-01", interval="1mo", progress=False, auto_adjust=True)["Close"].squeeze().dropna()
    except Exception:
        return {}
    out = {}
    for q in quarters:
        y, n = int(q[:4]), int(q[-1])
        end = s[(s.index.year == y) & (s.index.month <= n * 3)]
        prev = s[(s.index.year == y - 1) & (s.index.month <= n * 3)]
        if len(end) and len(prev):
            out[q] = float(end.iloc[-1] / prev.iloc[-1] - 1) * 100
    return out


def analyze(data: dict) -> dict:
    comps = data["companies"]
    # last quarter every company has reported
    last_common = min(max(c["capex"]) for c in comps.values())
    quarters = _qrange(START_Q, last_common)
    hist_q = _qrange("2017Q1", last_common)

    def series(t, key):
        return [comps[t][key].get(q) for q in hist_q]

    def ttm(vals, i):
        w = vals[i - 3:i + 1]
        return sum(w) if i >= 3 and all(v is not None for v in w) else None

    per = {}
    agg_capex_q, agg_ocf_q = [], []
    for i, q in enumerate(hist_q):
        cs = [comps[t]["capex"].get(q) for t in COMPANIES]
        os_ = [comps[t]["ocf"].get(q) for t in COMPANIES]
        agg_capex_q.append(sum(cs) if all(v is not None for v in cs) else None)
        agg_ocf_q.append(sum(os_) if all(v is not None for v in os_) else None)

    ttm_capex = [ttm(agg_capex_q, i) for i in range(len(hist_q))]
    ttm_ocf = [ttm(agg_ocf_q, i) for i in range(len(hist_q))]
    ttm_fcf = [o - c if o is not None and c is not None else None for o, c in zip(ttm_ocf, ttm_capex)]
    growth = [((ttm_capex[i] / ttm_capex[i - 4] - 1) * 100) if i >= 4 and ttm_capex[i] and ttm_capex[i - 4] else None
              for i in range(len(hist_q))]
    smh = _smh_yoy(hist_q)

    for t, name in COMPANIES.items():
        cx, oc = series(t, "capex"), series(t, "ocf")
        last = len(hist_q) - 1
        tc, to = ttm(cx, last), ttm(oc, last)
        per[t] = {
            "name": name,
            "capex_q": cx[last], "capex_q_prev": cx[last - 1],
            "capex_q_yoy": (cx[last] / cx[last - 4] - 1) * 100 if cx[last] and cx[last - 4] else None,
            "capex_ttm": tc, "fcf_ttm": (to - tc) if tc is not None and to is not None else None,
            "capex_to_ocf": tc / to * 100 if tc and to else None,
            "fcf_ttm_prev": (ttm(oc, last - 4) - ttm(cx, last - 4)) if ttm(oc, last - 4) and ttm(cx, last - 4) else None,
        }

    # --- slowdown signals ---------------------------------------------------
    gi = [(q, g) for q, g in zip(hist_q, growth) if g is not None and q >= "2021Q1"]
    peak_q, peak_g = max(gi, key=lambda x: x[1])
    latest_g = gi[-1][1]
    decel = 0
    for (_, a), (_, b) in zip(reversed(gi[:-1]), reversed(gi)):
        if b < a:
            decel += 1
        else:
            break
    last = len(hist_q) - 1
    qoq_total = (agg_capex_q[last] / agg_capex_q[last - 1] - 1) * 100
    n_down_qoq = sum(1 for p in per.values() if p["capex_q"] is not None and p["capex_q_prev"] and p["capex_q"] < p["capex_q_prev"])
    capex_to_ocf = ttm_capex[last] / ttm_ocf[last] * 100
    fcf_yoy = (ttm_fcf[last] / ttm_fcf[last - 4] - 1) * 100 if ttm_fcf[last - 4] and ttm_fcf[last - 4] > 0 else None

    checks = [
        ("Capex growth decelerating 2+ quarters in a row", decel >= 2, f"{decel} straight quarter(s) of slower TTM growth"),
        ("Capex growth 15+ pts below its peak", peak_g - latest_g >= 15,
         f"{latest_g:.0f}% now vs {peak_g:.0f}% peak in {peak_q}"),
        ("Total quarterly capex fell vs prior quarter", qoq_total < 0, f"{qoq_total:+.1f}% QoQ"),
        ("2+ companies cut quarterly capex", n_down_qoq >= 2, f"{n_down_qoq} of {len(per)} lower QoQ"),
        ("FCF shrinking while capex eats 70%+ of operating cash", (fcf_yoy is not None and fcf_yoy < 0) and capex_to_ocf >= 70,
         f"capex = {capex_to_ocf:.0f}% of OCF; FCF {'n/a' if fcf_yoy is None else f'{fcf_yoy:+.0f}%'} YoY"),
    ]
    score = sum(1 for _, on, _ in checks if on)
    status = "CAPEX ROLLING OVER" if score >= 4 else "GROWTH SLOWING" if score >= 2 else "STILL ACCELERATING / STRONG"

    # Historical lead/lag: does SMH's YoY return line up with capex growth k quarters later?
    lag_corr = {}
    for k in range(-2, 9):
        pairs = [(smh[hist_q[i]], growth[i + k]) for i in range(len(hist_q))
                 if 0 <= i + k < len(hist_q) and hist_q[i] in smh and growth[i + k] is not None]
        if len(pairs) >= 12:
            xs, ys = zip(*pairs)
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            cov = sum((x - mx) * (y - my) for x, y in pairs)
            vx = math.sqrt(sum((x - mx) ** 2 for x in xs)); vy = math.sqrt(sum((y - my) ** 2 for y in ys))
            lag_corr[k] = cov / (vx * vy) if vx and vy else None
    best_lag = max((k for k in lag_corr if lag_corr[k] is not None), key=lambda k: lag_corr[k], default=None)

    keep = [i for i, q in enumerate(hist_q) if q >= START_Q]
    return {
        "fetched": data["fetched"], "latest_quarter": last_common,
        "quarters": [hist_q[i] for i in keep],
        "capex_q_by_company": {t: [comps[t]["capex"].get(hist_q[i]) for i in keep] for t in COMPANIES},
        "ttm_capex": [ttm_capex[i] for i in keep], "ttm_fcf": [ttm_fcf[i] for i in keep],
        "ttm_ocf": [ttm_ocf[i] for i in keep],
        "capex_growth_yoy": [growth[i] for i in keep],
        "smh_yoy": [smh.get(hist_q[i]) for i in keep],
        "per_company": per,
        "summary": {
            "latest_total_capex_q": agg_capex_q[last], "total_capex_qoq": qoq_total,
            "ttm_capex": ttm_capex[last], "ttm_fcf": ttm_fcf[last], "fcf_yoy": fcf_yoy,
            "capex_to_ocf": capex_to_ocf, "growth_latest": latest_g, "growth_peak": peak_g, "growth_peak_q": peak_q,
            "decel_quarters": decel,
        },
        "checks": [{"name": c, "on": bool(on), "detail": d} for c, on, d in checks],
        "score": score, "status": status,
        "lead_lag": {"corr_by_lag": lag_corr, "best_lag": best_lag},
    }
