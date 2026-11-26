# Portfolio Market Agent

A daily market and portfolio brief for an AI-infrastructure + aerospace portfolio (MU, AMD, MRVL, RKLB, RDW, SMH).

## What it collects

| Area | Source | What you get |
|---|---|---|
| Volatility | Yahoo Finance | VIX, VIX9D, VIX3M, term structure (VIX/VIX3M), VVIX, MOVE, 1-year VIX percentile |
| Breadth | computed from a 60-stock large-cap universe | % above 50/200-day, names near 52-week highs vs lows, % up over 10 days |
| Theme breadth | semis basket (18) and space basket (10) | % above 50-day for each theme |
| Rotation | ratio trends | RSP/SPY (participation), IWM/SPY, SMH/SPY, UFO/SPY, HYG/IEF (credit) |
| Macro | Yahoo Finance | US 10Y and 3M yields, DXY, gold, oil, BTC |
| Holdings | Yahoo Finance | 1d/1w/1m/3m/YTD, vs 50/200-day, RSI, ATR, drawdown, relative strength |
| Earnings | Yahoo + SEC 8-K Item 2.02 | next date, EPS estimate, last 4 surprises, latest press-release text |
| SEC | EDGAR API | 8-K (labeled by item), 10-Q/10-K, Form 4/144 insider activity, S-3/424B5 dilution filings |
| News | Google News RSS | per-holding headlines, earnings-call/guidance coverage, market headlines |
| Briefing | Claude (`claude-opus-5-5`) | written synthesis of everything above (optional) |

A rule-based **regime score** (VIX level, term structure, VVIX, SPY trend, breadth, divergence, highs/lows, credit)
maps to RISK-ON / NEUTRAL / CAUTION / RISK-OFF. Each holding also gets flags (overbought, extended, below 200-day,
earnings within 14 days, outsized move, lagging SPY).

## Setup

```bash
pip install -r requirements.txt
```

1. In `config.yaml`, set `sec_user_agent` to your name and email (SEC requires contact info; it is only sent to sec.gov).
2. Optional: add `shares` and `cost_basis` per holding to get real weights and P/L (equal weights are assumed otherwise).
3. For the Claude briefing, set `ANTHROPIC_API_KEY` (or log in with `ant auth login`).

## Run

```bash
python run.py            # full run with the Claude briefing
python run.py --no-llm   # data + rules only
python run.py --open     # open the report in your browser when done
```

Output goes to `reports/brief-YYYY-MM-DD.html` (the report) and `reports/snapshot-YYYY-MM-DD.json` (the raw data).

## Run in the cloud (GitHub Actions)

`.github/workflows/daily-brief.yml` runs the agent Monday–Friday at 21:45 UTC (4:45 PM EST / 5:45 PM EDT).
Each run commits `reports/brief-*.html` and `reports/snapshot-*.json` to the repo, uploads them as a run
artifact, and prints the summary on the run page.

1. Create a **private** repo on GitHub and push this folder to it.
2. Repo → Settings → Secrets and variables → Actions → add:
   - `SEC_USER_AGENT`: e.g. `your-name you@example.com` (overrides `sec_user_agent` in config.yaml)
   - `ANTHROPIC_API_KEY`: for the Claude briefing (optional; skipped if missing)
3. Actions tab → "Daily market brief" → **Run workflow** to test it.

Informational tool output only, not personalized financial advice.
