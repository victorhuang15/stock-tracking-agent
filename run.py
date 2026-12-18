"""Portfolio market agent.

Usage:
  python run.py                 # full run: data + Claude briefing -> reports/brief-YYYY-MM-DD.html
  python run.py --no-llm        # data + rule-based signals only (no API key needed)
  python run.py --open          # open the HTML report when done
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import math
import os
import pathlib
import re
import sys
import webbrowser

import yaml

from agent import ai_financing, capex, catalysts, changes, credit, earnings, news, power, recent_earnings, signals, summary
from agent.holdings import analyze_holding, portfolio_summary
from agent.market import MACRO_TICKERS, VOL_TICKERS, compute_market
from agent.prices import download_closes, download_ohlc, repair_latest
from agent.report import render_html
from agent.sec import SEC

ROOT = pathlib.Path(__file__).parent
SHARE_CLASS = {"GOOGL": "GOOG", "GOOG": "GOOGL"}  # same company, different share class


def log(msg: str):
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", file=sys.stderr, flush=True)


def clean(o):
    """Make the snapshot JSON-safe (NaN -> None)."""
    if isinstance(o, float):
        return None if math.isnan(o) or math.isinf(o) else round(o, 3)
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(x) for x in o]
    return o


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--open", action="store_true")
    args = ap.parse_args()
    cfg = yaml.safe_load(open(args.config, encoding="utf-8"))
    # Environment overrides (used by the cloud workflow so personal details stay out of the repo)
    if os.environ.get("SEC_USER_AGENT"):
        cfg["sec_user_agent"] = os.environ["SEC_USER_AGENT"]
    holdings = cfg["holdings"]
    tickers = [h["ticker"] for h in holdings]

    universe = set(tickers) | set(cfg["benchmarks"]) | set(VOL_TICKERS) | set(MACRO_TICKERS) | set(cfg["breadth_universe"]) \
        | set(cfg["sector_etfs"]) | {t for b in cfg["baskets"].values() for t in b} \
        | {str(t) for t in (cfg.get("credit") or {}).get("tickers", [])} \
        | {str(t) for t in (cfg.get("power") or {}).get("tickers", [])}
    log(f"Downloading prices for {len(universe)} symbols...")
    closes = download_closes(list(universe), "2y")
    fin_tickers = [str(t) for t in cfg["baskets"].get("ai_financing", [])]
    ohlc = download_ohlc(tickers + fin_tickers + ["SPY", "QQQ"], "1y")  # 1y needed for VWAP anchored at the 52-week high

    # Fill bars Yahoo's daily history hasn't posted yet, so no symbol shows the previous day's price.
    try:
        data_fix = repair_latest(closes, ohlc)
    except Exception as e:
        log(f"  price check skipped: {type(e).__name__}: {e}")
        data_fix = {}
    if data_fix.get("repaired"):
        log(f"  filled {len(data_fix['repaired'])} late daily bars from intraday data: {', '.join(data_fix['repaired'])}")
    if data_fix.get("missing"):
        log(f"  WARNING no price for {data_fix.get('date')}: {', '.join(data_fix['missing'])}")

    # The market day this data covers, and whether that session is still trading.
    as_of = data_fix.get("date") or closes["SPY"].dropna().index[-1].date().isoformat()
    try:
        from zoneinfo import ZoneInfo
        now_et = dt.datetime.now(ZoneInfo("America/New_York"))
    except Exception:  # Windows without tzdata: assume standard time
        now_et = dt.datetime.now(dt.timezone(dt.timedelta(hours=-5)))
    market_open = as_of == now_et.date().isoformat() and now_et.weekday() < 5 and (
        dt.time(9, 30) <= now_et.time() < dt.time(16, 0))

    log("Computing market indicators...")
    market = compute_market(closes, cfg)
    fin = ai_financing.analyze(closes, ohlc, fin_tickers) if fin_tickers else {}
    try:
        cred = credit.analyze(closes, fin)
    except Exception as e:
        log(f"  credit monitor skipped: {type(e).__name__}: {e}")
        cred = {}
    try:
        pwr = power.analyze(closes, [str(t) for t in (cfg.get("power") or {}).get("tickers", [])])
    except Exception as e:
        log(f"  power tracker skipped: {type(e).__name__}: {e}")
        pwr = {}

    log("Fetching earnings calendars, SEC filings and news...")
    sec = SEC(cfg["sec_user_agent"])
    ncfg, scfg = cfg["news"], cfg["sec"]
    stocks = [h for h in holdings if not h.get("etf")]
    with cf.ThreadPoolExecutor(8) as ex:
        cal_cfg = cfg.get("calendar", {})
        bell = {str(k): v for k, v in (cal_cfg.get("bellwethers") or {}).items()}
        # Another share class of a holding (GOOGL when GOOG is held) is the same company: track it once, under the held ticker
        for alt, main in SHARE_CLASS.items():
            if alt in bell and main in tickers:
                bell.setdefault(main, bell.pop(alt))
        er_tickers = [h["ticker"] for h in stocks] + [t for t in bell if t not in tickers]
        er_f = {t: ex.submit(earnings.earnings_info, t) for t in er_tickers}
        news_f = {h["ticker"]: ex.submit(news.holding_news, h["ticker"], h["name"], ncfg["per_ticker"], ncfg["lookback_days"]) for h in holdings}
        call_f = {h["ticker"]: ex.submit(news.earnings_call_news, h["ticker"], h["name"]) for h in stocks}
        mkt_f = [ex.submit(news.search, q, 4, 2) for q in ncfg["market_queries"]]
        cred_f = [ex.submit(news.search, q, 4, 3) for q in (cfg.get("credit") or {}).get("news_queries", [])]
        pow_f = [ex.submit(news.search, q, 8, 14) for q in (cfg.get("power") or {}).get("news_queries", [])]
        er = {t: _safe(f) or {} for t, f in er_f.items()}
        headlines = {t: _safe(f) or [] for t, f in news_f.items()}
        call_news = {t: _safe(f) or [] for t, f in call_f.items()}
        headlines["_market"] = [n for f in mkt_f for n in (_safe(f) or [])]
        if pwr:
            pwr.update(power.classify([n for f in pow_f for n in (_safe(f) or [])]))
        if cred:
            seen = set()
            debt = re.compile(r"\b(bonds?|credit|debt|loans?|yields?|spreads?|lend\w*|default|refinanc\w*|private credit)\b", re.I)
            cred["headlines"] = sorted((n for f in cred_f for n in (_safe(f) or [])
                                        if debt.search(n["title"]) and not (n["title"] in seen or seen.add(n["title"]))),
                                       key=lambda n: n.get("published") or "", reverse=True)[:8]

    filings, releases = {}, {}
    for h in stocks:  # sequential to respect SEC rate limits
        t = h["ticker"]
        try:
            filings[t] = sec.recent_filings(t, scfg["forms"], scfg["lookback_days"])
            rel = sec.latest_earnings_release(t)
            if rel:
                releases[t] = rel
        except Exception as e:
            log(f"  SEC fetch failed for {t}: {e}")
            filings[t] = []

    calendar = catalysts.build(er, bell, holdings, cal_cfg.get("horizon_days", 60))

    log("Checking earnings released in the last week...")
    watch = bell | {h["ticker"]: f"{'Planned position' if h.get('planned') else 'Your holding'} — {h.get('theme', '')}" for h in stocks}
    try:
        recent = recent_earnings.analyze(sec, watch, er, lookback_days=7)
    except Exception as e:
        log(f"  recent earnings failed: {type(e).__name__}: {e}")
        recent = []

    log("Fetching Big Tech capex and cash flow from SEC filings...")
    try:
        capex_data = capex.analyze(capex.fetch(sec, ROOT / "reports" / "cache"))
    except Exception as e:
        log(f"  capex fetch failed: {type(e).__name__}: {e}")
        capex_data = {}

    log("Analyzing holdings...")
    rows = [analyze_holding(h, closes, ohlc, er.get(h["ticker"])) for h in holdings]
    for row, h in zip(rows, holdings):
        row["planned"] = bool(h.get("planned"))
        row["insider_activity_30d"] = sec.insider_summary(filings.get(row["ticker"], []))
    port = portfolio_summary([r for r in rows if not r["planned"]], closes)

    log("Scanning for wedge patterns...")
    try:
        sigs = signals.build(ohlc, rows, cfg, as_of, recent)
    except Exception as e:
        log(f"  pattern signals skipped: {type(e).__name__}: {e}")
        sigs = {}

    snap = clean({
        "generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "as_of": as_of, "market_open": market_open, "data_check": data_fix,
        "market": market, "ai_financing": fin, "earnings_calendar": calendar, "recent_earnings": recent, "capex": capex_data, "holdings": rows, "portfolio": port, "signals": sigs, "credit": cred, "power": pwr,
        "filings": filings, "earnings_releases": releases,
        "earnings_call_news": call_news, "news": headlines,
    })

    # Day-over-day changes vs the most recent earlier snapshot
    out = ROOT / "reports"
    stamp = as_of  # files are named by the market day they cover, not the day the script ran
    prev_files = sorted(f for f in out.glob("snapshot-*.json") if f.stem.removeprefix("snapshot-") < stamp)
    prev = None
    if prev_files:
        try:
            prev = json.loads(prev_files[-1].read_text(encoding="utf-8"))
            snap["changes"] = clean(changes.compare(prev, snap))
        except Exception as e:
            log(f"  change comparison skipped: {type(e).__name__}: {e}")
    try:
        snap["summary"] = clean(summary.build(snap, prev, closes, ohlc))
    except Exception as e:
        log(f"  summary skipped: {type(e).__name__}: {e}")

    if cfg.get("llm", {}).get("enabled", True) and not args.no_llm:
        log("Asking Claude for the briefing...")
        try:
            from agent.llm import briefing
            llm_input = {k: v for k, v in snap.items() if k != "portfolio"} | {"portfolio": {k: v for k, v in port.items() if k != "corr_matrix"}}
            snap["briefing"] = briefing(clean(llm_input), cfg["llm"]["model"], cfg["llm"]["effort"])
        except Exception as e:
            log(f"  Claude briefing skipped: {type(e).__name__}: {e}")

    out.mkdir(exist_ok=True)
    (out / f"snapshot-{stamp}.json").write_text(json.dumps(snap, indent=1, default=str), encoding="utf-8")
    html_path = out / f"brief-{stamp}.html"
    html_path.write_text(render_html(snap), encoding="utf-8")

    reg = market["regime"]
    print(f"\nRegime: {reg['posture']} (score {reg['score']:+d}) | VIX {market['vol']['vix']:.1f} | "
          f"VIX/VIX3M {market['vol']['term_ratio']:.2f} | %>50DMA {market['breadth']['pct_above_50dma']:.0f}%")
    for r in rows:
        flags = "; ".join(f["text"] for f in r["flags"]) or "—"
        print(f"  {r['ticker'] + ('*' if r.get('planned') else ''):5} {r['price']:>9.2f}  1m {r['chg_1m']:+6.1f}%  vs200D {r['vs_200dma']:+6.1f}%  RSI {r['rsi14']:4.0f}  Vol {(r.get('volume') or {}).get('verdict', '-'):12} | {flags}")
    if any(r.get("planned") for r in rows):
        print("  * planned position (not in portfolio totals)")
    if fin:
        print(f"\nAI-financing stress: {fin['level']} ({fin['score']}/5) | basket 1m {fin['basket_avg_1m']:+.1f}% | vs SMH 20d {fin['basket_vs_bench_20d']:+.1f} pts")
        for r in fin["rows"]:
            print(f"  {r['ticker']:5} {r['price']:>9.2f}  1m {r['chg_1m']:+6.1f}%  off high {r['off_high']:+6.1f}%  Vol {r['volume_verdict'] or '-'}")
    if capex_data:
        cs = capex_data["summary"]
        print(f"\nBig Tech capex ({capex_data['latest_quarter']}): {capex_data['status']} ({capex_data['score']}/5) | "
              f"12m capex ${cs['ttm_capex']:,.0f}B ({cs['growth_latest']:+.0f}% YoY) | 12m FCF ${cs['ttm_fcf']:,.0f}B | "
              f"capex = {cs['capex_to_ocf']:.0f}% of op. cash")
    for r in recent:
        rx = r.get("reaction") or {}
        move = f" | {rx['move_pct']:+.1f}% ({rx.get('label', rx['session'])})" if rx else ""
        if rx.get("session") == "first session":
            move += f", {rx['since_pct']:+.1f}% since"
        print(f"\nJust reported: {r['ticker']} {r['date']} EPS {r['eps_actual']} vs {r['eps_est']} est "
              f"({(r['eps_surprise_pct'] or 0):+.1f}%){move}")
        for n in r.get("notes", []):
            print(f"  - {n}")
    for it in (sigs or {}).get("items", []):
        if it["signal"] != "No wedge":
            conf = it.get("confidence") or it.get("confidence_if_triggered") or {}
            print(f"\nPattern: {it['ticker']} {it['signal']}" + (f" | confidence {conf['grade']} ({conf['win_rate']:.0f}% vs {conf['baseline']:.0f}% base, n={conf['n']})" if conf else ""))
    soon = [c for c in calendar if c["days_until"] <= 14]
    if soon:
        print("\nEarnings next 14 days: " + " | ".join(f"{c['date']} {c['ticker']}{' (held)' if c['holding'] else ''}" for c in soon))
    rot = market.get("sector_rotation", {})
    if rot:
        quads = {}
        for s in rot["sectors"]:
            quads.setdefault(s["quadrant"], []).append(s["etf"])
        print("\nSector rotation (vs SPY): " + " | ".join(f"{q}: {', '.join(v)}" for q, v in quads.items()))
        for n in rot["notes"]:
            print(f"  - {n}")
    print(f"\nReport: {html_path}")
    if args.open:
        webbrowser.open(html_path.as_uri())


def _safe(fut):
    try:
        return fut.result()
    except Exception as e:
        log(f"  fetch failed: {e}")
        return None


if __name__ == "__main__":
    main()
