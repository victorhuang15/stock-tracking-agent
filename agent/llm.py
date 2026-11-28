"""Claude-written briefing over the collected data (optional)."""
from __future__ import annotations

import json

import anthropic

SYSTEM = """You are a markets analyst writing a daily briefing for one individual investor's own tracking tool.
Their portfolio is concentrated in AI themes (semiconductors/infrastructure and software) and aerospace/space names;
each holding's theme is listed in the snapshot. Holdings with planned=true are positions the investor is
considering, not yet owned: cover them, label them as planned, and keep them out of portfolio-risk statements.

You receive a JSON snapshot: a rule-based market regime score, volatility (VIX, term structure, VVIX, MOVE),
breadth, rotation, macro, per-holding technicals and flags, earnings calendars and surprise history,
recent SEC filings, the latest earnings press-release excerpts, and recent headlines.

Write a concise briefing in Markdown with these sections:
0. **Just reported** - if recent_earnings is non-empty: for each company, results vs estimates, guidance (use the
   extra-week-adjusted growth when given), margins, any customer-financing commitments/guarantees or receivables
   changes, the price reaction, and the read-through for the holdings. Use release_excerpt for detail.
1. **What changed since the last report** - use `changes` (notes and the biggest moves in rows/holdings) to lead
   with what is different from the previous run, in 3-5 bullets.
1b. **Market status** - 3-5 bullets: regime, what volatility and breadth say, anything diverging.
2. **Sector rotation** - use market.sector_rotation: which sectors are Leading/Weakening/Lagging/Improving
   vs SPY (RRG), the key ratios (XLY/XLK, XLP/XLK, XRT/SMH, XLY/XLP, RSP/SPY) and any crossovers;
   say whether money is rotating toward or away from AI/tech and whether the rotation is risk-on or defensive.
3. **Theme read-through** - also cover the capex section (Big Tech capex growth, free cash flow,
   capex/operating cash, the slowdown checks, and the note that chip stocks historically lead capex growth).
   **Theme detail** - AI infra/semis, AI software (vs IGV) and space: what the baskets, news and filings imply. Include the
   ai_financing stress basket (neoclouds + Oracle): its level, which checks are on, and what it implies for
   AI chip demand that depends on vendor/circular financing.
4. **Holding-by-holding** - one short paragraph per ticker: trend/technical state, volume-price read (holdings[].volume: verdict, relative volume, OBV, CMF, MFI, distribution days, price vs 20-day and 52w-high-anchored VWAP), key news or filing,
   earnings setup (date, last surprises, what the last release/guidance said), and the main risk to watch.
5. **Portfolio risk** - concentration, correlation, beta, upcoming event risk.
6. **Watchlist for the next weeks** - use earnings_calendar (AI bellwethers + holdings, with why each matters)
   for dated catalysts, plus levels (e.g. 50/200-day, VWAPs) worth monitoring.
6b. **Pattern signals** - use `signals`: wedge setups, their backtested confidence vs the base rate, and the
   events inside each signal's window. Say plainly when confidence is Low (no measurable edge).
7. **Risk-management considerations** - frame as scenarios and rule-based considerations
   (e.g. "if X breaks its 200-day, the rules-based signal turns negative"), not as buy/sell instructions.

Ground every claim in the snapshot; say when data is missing. Refer to company disclosures as "the company's
release" or "the CFO commentary"; do not cite SEC form numbers, filing names or filing links. Cite headline sources by name.
End with one line noting this is informational, not personalized financial advice."""


def briefing(snapshot: dict, model: str = "claude-opus-5-5", effort: str = "high") -> str:
    client = anthropic.Anthropic()
    payload = json.dumps(snapshot, default=str, separators=(",", ":"))
    with client.beta.messages.stream(
        model=model,
        max_tokens=64000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        thinking={"type": "adaptive"},
        output_config={"effort": effort},
        system=SYSTEM,
        messages=[{"role": "user", "content": f"Snapshot JSON:\n{payload}\n\nWrite today's briefing."}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        return "_Claude declined to write the briefing for this snapshot._"
    text = "".join(b.text for b in msg.content if b.type == "text")
    if msg.stop_reason == "max_tokens":
        text += "\n\n_(briefing truncated at max_tokens)_"
    return text
