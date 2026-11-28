"""Calibrate wedge-signal confidence from history.

Runs the exact live detector (agent/patterns.py) over ~10 years of daily bars for every ticker in
config.yaml, records each breakout with its context, and measures what happened next.
Writes agent/data/wedge_calibration.json, which the daily report reads.

  python backtest_wedges.py            # ~2-5 minutes
"""
from __future__ import annotations

import datetime as dt
import json
import multiprocessing as mp
import pathlib
import sys

import numpy as np
import pandas as pd
import yaml
import yfinance as yf

from agent import patterns as P

ROOT = pathlib.Path(__file__).parent
HORIZON = 20        # trading days to judge the outcome
COOLDOWN = 10       # ignore repeat signals on the same ticker within this many bars


def _one(args):
    t, idx, o, h, l, c, v, spy_c, spy_fwd = args
    ph, pl = P._pivots(h, l)
    out, last = [], -10**9
    n = len(c)
    for i in range(260, n - HORIZON):
        if i - last < COOLDOWN:
            continue
        b = P.breakout_at(o, h, l, c, ph, pl, i)
        if not b:
            continue
        last = i
        f = P.features(o, h, l, c, v, i, b, spy_c)
        fwd = c[i + HORIZON] / c[i] - 1
        buy = b["signal"] == "buy"
        target = c[i] + b["height"] if buy else c[i] - b["height"]
        stop = P.lower_at(b, i) if buy else P.upper_at(b, i)
        res = None  # target before stop within 2x horizon?
        for j in range(i + 1, min(n, i + 2 * HORIZON + 1)):
            hit_t = h[j] >= target if buy else l[j] <= target
            hit_s = l[j] <= stop if buy else h[j] >= stop
            if hit_s:
                res = False
                break
            if hit_t:
                res = True
                break
        out.append({"ticker": t, "date": str(idx[i].date()), "signal": b["signal"], "kind": b["kind"],
                    "fwd": float(fwd), "excess": float(fwd - spy_fwd[i]) if not np.isnan(spy_fwd[i]) else None,
                    "win": bool(fwd > 0) if buy else bool(fwd < 0), "target_first": res,
                    **{k: f[k] for k in ("vol_confirm", "vol_declined", "vwap_aligned", "trend_aligned", "market_aligned", "score", "rvol")}})
    base_up = float(np.mean(c[HORIZON:] > c[:-HORIZON])) if n > HORIZON else np.nan
    return out, (base_up, n - HORIZON)


def group(score: int) -> str:
    return "0-2" if score <= 2 else "3" if score == 3 else "4-5"


def stats(rows: list[dict]) -> dict:
    if not rows:
        return {"n": 0}
    tf = [r["target_first"] for r in rows if r["target_first"] is not None]
    ex = [r["excess"] for r in rows if r["excess"] is not None]
    return {"n": len(rows), "win_rate": float(np.mean([r["win"] for r in rows]) * 100),
            "avg_fwd": float(np.mean([r["fwd"] for r in rows]) * 100),
            "median_fwd": float(np.median([r["fwd"] for r in rows]) * 100),
            "avg_excess_vs_spy": float(np.mean(ex) * 100) if ex else None,
            "target_before_stop": float(np.mean(tf) * 100) if tf else None}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cfg = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
    tickers = sorted({str(h["ticker"]) for h in cfg["holdings"]} | {str(t) for b in cfg["baskets"].values() for t in b}
                     | {str(t) for t in cfg["breadth_universe"]})
    print(f"Downloading 10y daily bars for {len(tickers)} tickers + SPY...", flush=True)
    raw = yf.download(sorted(set(tickers) | {"SPY"}), period="10y", auto_adjust=True, progress=False, threads=True)
    spy = raw["Close"]["SPY"].dropna()
    jobs = []
    for t in tickers:
        try:
            idx, o, h, l, c, v = P.arrays(raw, t)
        except KeyError:
            continue
        if len(c) < 400:
            continue
        s = spy.reindex(idx).ffill()
        spy_fwd = (s.shift(-HORIZON) / s - 1).to_numpy(float)
        jobs.append((t, idx, o, h, l, c, v, s.to_numpy(float), spy_fwd))
    print(f"Scanning {len(jobs)} tickers for wedge breakouts...", flush=True)
    with mp.Pool() as pool:
        res = pool.map(_one, jobs)
    rows = [r for out, _ in res for r in out]
    tot = sum(n for _, (_, n) in res)
    base_up = sum(b * n for _, (b, n) in res if not np.isnan(b)) / tot * 100

    cal = {"generated": dt.date.today().isoformat(), "horizon_days": HORIZON, "tickers": len(jobs),
           "period": f"{raw.index[0].date()} to {raw.index[-1].date()}", "signals": len(rows),
           "baseline": {"buy": base_up, "sell": 100 - base_up},
           "by_signal": {}, "by_score": {}, "by_feature": {}}
    for sig in ("buy", "sell"):
        rs = [r for r in rows if r["signal"] == sig]
        cal["by_signal"][sig] = stats(rs)
        cal["by_score"][sig] = {g: stats([r for r in rs if group(r["score"]) == g]) for g in ("0-2", "3", "4-5")}
        cal["by_feature"][sig] = {}
        for k in ("vol_confirm", "vol_declined", "vwap_aligned", "trend_aligned", "market_aligned"):
            cal["by_feature"][sig][k] = {"yes": stats([r for r in rs if r[k] is True]), "no": stats([r for r in rs if r[k] is False])}
    out = ROOT / "agent" / "data"
    out.mkdir(exist_ok=True)
    (out / "wedge_calibration.json").write_text(json.dumps(cal, indent=1), encoding="utf-8")
    pd.DataFrame(rows).to_csv(ROOT / "reports" / "wedge_signals_history.csv", index=False)
    print(json.dumps({k: cal[k] for k in ("period", "tickers", "signals", "baseline", "by_signal", "by_score")}, indent=1))
    for sig in ("buy", "sell"):
        print(f"\n{sig} — win rate with / without each confirmation:")
        for k, d in cal["by_feature"][sig].items():
            print(f"  {k:15} yes {d['yes'].get('win_rate', 0):5.1f}% (n={d['yes']['n']:4})   no {d['no'].get('win_rate', 0):5.1f}% (n={d['no']['n']:4})")


if __name__ == "__main__":
    main()
