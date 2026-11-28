"""Pattern signals: wedge state + volume/VWAP/trend context + event timing + backtested confidence.

Confidence is never hand-picked: it is the historical win rate of the same kind of setup from
backtest_wedges.py (agent/data/wedge_calibration.json), compared with the base rate of simply holding
a stock for the same 20 trading days. The grade only rises above Low when that edge is larger than
the statistical noise for its sample size.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import pathlib

import pandas as pd

from . import patterns as P

CAL_PATH = pathlib.Path(__file__).parent / "data" / "wedge_calibration.json"
WINDOW_CAL_DAYS = 28  # ~20 trading days, the horizon the backtest measures


def load_calibration() -> dict | None:
    try:
        return json.loads(CAL_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _group(score: int) -> str:
    return "0-2" if score <= 2 else "3" if score == 3 else "4-5"


def confidence(cal: dict | None, signal: str, score: int | None = None) -> dict | None:
    if not cal:
        return None
    b = cal["by_score"][signal][_group(score)] if score is not None else cal["by_signal"][signal]
    if not b.get("n"):
        return None
    base = cal["baseline"][signal]
    p = base / 100
    margin = 1.96 * math.sqrt(p * (1 - p) / b["n"]) * 100
    edge = b["win_rate"] - base
    grade = ("High" if edge > margin and b["win_rate"] >= 65 else
             "Medium" if edge > margin and b["win_rate"] >= 55 else "Low")
    return {"grade": grade, "win_rate": b["win_rate"], "n": b["n"], "baseline": base, "edge": edge, "margin": margin,
            "avg_fwd": b.get("avg_fwd"), "target_before_stop": b.get("target_before_stop"),
            "bucket": f"{signal} signals with {_group(score)} confirmations" if score is not None else f"all {signal} signals"}


def _events(ticker: str, er: dict, fomc: list[str], as_of: str) -> list[str]:
    out = []
    today = dt.date.fromisoformat(as_of)
    d = (er or {}).get("next_date")
    if d:
        days = (dt.date.fromisoformat(d) - today).days
        if 0 <= days <= WINDOW_CAL_DAYS:
            out.append(f"Earnings {d} ({days} days) — inside the 20-day signal window")
    for f in fomc:
        days = (dt.date.fromisoformat(f) - today).days
        if 0 <= days <= WINDOW_CAL_DAYS:
            out.append(f"Fed rate decision {f} ({days} days)")
            break
    return out


def _earnings_context(row: dict, recent: list[dict]) -> str | None:
    rec = next((r for r in recent if r["ticker"] == row["ticker"]), None)
    if rec:
        rx = rec.get("reaction") or {}
        s = f"Reported {rec['date']}: EPS {rec.get('eps_actual')} vs {rec.get('eps_est')} est"
        if rx:
            s += f", stock {rx['move_pct']:+.1f}% on the report"
        return s
    er = row.get("earnings") or {}
    if er.get("beats_last4") is not None:
        hist = er.get("history") or []
        last = hist[0] if hist else {}
        s = f"Beat estimates {er['beats_last4']} of last 4 quarters"
        if last.get("surprise_pct") is not None:
            s += f"; last surprise {last['surprise_pct']:+.1f}%"
        return s
    return None


def build(ohlc: pd.DataFrame, rows: list[dict], cfg: dict, as_of: str, recent: list[dict]) -> dict:
    cal = load_calibration()
    spy = ohlc["Close"]["SPY"] if "SPY" in ohlc["Close"] else None
    fomc = sorted(str(x) for x in cfg.get("fomc_decisions") or [])
    next_fed = next((f for f in fomc if f >= as_of), None)
    out = []
    for r in rows:
        t = r["ticker"]
        try:
            w = P.live(ohlc, t, spy)
        except Exception as e:  # keep the report going if one ticker fails
            w = {"state": "none", "error": f"{type(e).__name__}"}
        vol = r.get("volume") or {}
        item = {"ticker": t, "planned": r.get("planned", False), "price": r["price"], "wedge": w,
                "vs_vwap20": vol.get("vs_vwap20"), "vs_200dma": r.get("vs_200dma"), "volume_verdict": vol.get("verdict"),
                "rvol": vol.get("rvol"), "events": _events(t, r.get("earnings"), fomc, as_of),
                "earnings_context": _earnings_context(r, recent)}
        st = w["state"]
        if st == "breakout":
            sig = w["signal"]
            item["signal"] = "Buy setup" if sig == "buy" else "Sell setup"
            item["direction"] = sig
            item["confidence"] = confidence(cal, sig, w["score"])
            line = "upper" if sig == "buy" else "lower"
            item["detail"] = (f"{w['kind'].capitalize()} wedge ({w['window']}-day, {w['touches']} touches) broke "
                              f"{'above' if sig == 'buy' else 'below'} its {line} line on {w['date']} at {w['breakout_price']:,.2f}. "
                              f"Pattern target {w['target']:,.2f}; the setup fails on a close back "
                              f"{'below' if sig == 'buy' else 'above'} {w['stop']:,.2f}.")
            item["checks"] = [("Breakout volume ≥1.5× normal", w["vol_confirm"], f"{w['rvol']:.1f}×"),
                              ("Volume declined while the wedge formed", w["vol_declined"], None),
                              (f"Price {'above' if sig == 'buy' else 'below'} 20-day VWAP", w["vwap_aligned"], f"{w['vwap20']:,.2f}"),
                              (f"Price {'above' if sig == 'buy' else 'below'} 200-day average", w["trend_aligned"], None),
                              (f"S&P 500 {'above' if sig == 'buy' else 'below'} its 200-day", w["market_aligned"], None)]
        elif st == "failed":
            item["signal"] = "Failed breakout"
            item["direction"] = None
            item["detail"] = (f"A {w['kind']} wedge broke {'up' if w['signal'] == 'buy' else 'down'} on {w['date']} "
                              f"but price is back inside the pattern — no active signal.")
        elif st == "forming":
            buy = w["kind"] == "falling"
            item["signal"] = "Watch — falling wedge forming" if buy else "Watch — rising wedge forming"
            item["direction"] = None
            trig = w["upper_next"] if buy else w["lower_next"]
            other = w["lower_next"] if buy else w["upper_next"]
            item["detail"] = (f"{w['kind'].capitalize()} wedge since {w['start_date']} ({w['window']}-day window, {w['touches']} touches"
                              f"{', volume declining as expected' if w['vol_declined'] else ', but volume has not declined'}). "
                              f"A {'buy' if buy else 'sell'} setup triggers on a close {'above' if buy else 'below'} about {trig:,.2f} "
                              f"({(trig / w['price'] - 1) * 100:+.1f}%); a close {'below' if buy else 'above'} about {other:,.2f} "
                              f"would break the pattern the other way.")
            item["confidence_if_triggered"] = confidence(cal, "buy" if buy else "sell")
        else:
            item["signal"] = "No wedge"
            item["direction"] = None
        out.append(item)
    return {"items": out, "calibration": {k: cal[k] for k in ("generated", "period", "tickers", "signals", "horizon_days", "baseline", "by_signal")} if cal else None,
            "next_fed": next_fed}
