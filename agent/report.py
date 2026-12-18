"""Render the snapshot as a self-contained HTML report."""
from __future__ import annotations

import datetime as dt
import html
import re
import urllib.parse
import json
import math


def _n(x, fmt="{:.1f}", suffix=""):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    return fmt.format(x) + suffix


def _pct(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return '<span class="mut">—</span>'
    cls = "up" if x > 0 else "dn" if x < 0 else ""
    return f'<span class="{cls}">{x:+.1f}%</span>'


def _md(md: str) -> str:
    """Tiny Markdown -> HTML (headings, bold, bullets, paragraphs)."""
    import re
    out, in_list = [], False
    for line in md.splitlines():
        s = html.escape(line.rstrip())
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)|_(.+?)_", lambda m: f"<i>{m.group(1) or m.group(2)}</i>", s)
        if re.match(r"^\s*[-*] ", s):
            if not in_list:
                out.append("<ul>"); in_list = True
            out.append("<li>" + re.sub(r"^\s*[-*] ", "", s) + "</li>"); continue
        if in_list:
            out.append("</ul>"); in_list = False
        m = re.match(r"^(#{1,4}) (.*)", s)
        if m:
            out.append(f"<h{len(m.group(1)) + 2}>{m.group(2)}</h{len(m.group(1)) + 2}>")
        elif re.match(r"^\d+\. ", s):
            out.append(f"<h4>{s}</h4>")
        elif s.strip():
            out.append(f"<p>{s}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


CSS = """
:root{--bg:#f7f7f5;--card:#fff;--fg:#1d1d1f;--mut:#6e6e73;--line:#e5e5e0;--up:#0a7d3e;--dn:#c0262d;--warn:#b26a00;--accent:#2d5bd7}
@media (prefers-color-scheme:dark){:root{--bg:#121214;--card:#1c1c1f;--fg:#ececec;--mut:#9a9aa0;--line:#2c2c30;--up:#3ccf7a;--dn:#ff6b6b;--warn:#f0a83a;--accent:#7aa2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,Segoe UI,Inter,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 64px}h1{font-size:22px;margin:0}h2{font-size:16px;margin:28px 0 10px}
.mut{color:var(--mut)}.up{color:var(--up)}.dn{color:var(--dn)}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(160px,1fr))}
.kpi .v{font-size:22px;font-weight:600;font-variant-numeric:tabular-nums}.kpi .l{font-size:12px;color:var(--mut)}
.posture{font-size:26px;font-weight:700}.RISK-ON{color:var(--up)}.CAUTION{color:var(--warn)}.RISK-OFF{color:var(--dn)}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left}th{font-size:12px;color:var(--mut);font-weight:500}
.scroll{overflow-x:auto}.flag{display:inline-block;margin:2px 4px 2px 0;padding:1px 8px;border-radius:99px;font-size:12px;border:1px solid var(--line)}
.flag.alert{color:var(--dn);border-color:var(--dn)}.flag.warn{color:var(--warn);border-color:var(--warn)}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}ul{padding-left:18px;margin:6px 0}
.hold{margin-bottom:12px}.hold h3{margin:0 0 4px;font-size:15px}.two{display:grid;gap:12px;grid-template-columns:1fr 1fr}
@media (max-width:720px){.two{grid-template-columns:1fr}}
.brief h3,.brief h4{margin:16px 0 6px}.brief p{margin:6px 0}
.q-lead{color:var(--up);fill:var(--up);stroke:var(--up)}.q-weak{color:var(--warn);fill:var(--warn);stroke:var(--warn)}
.q-lag{color:var(--dn);fill:var(--dn);stroke:var(--dn)}.q-imp{color:var(--accent);fill:var(--accent);stroke:var(--accent)}
.rrg{width:100%;height:auto;display:block}.rrg text{stroke:none;font-size:11px}.rrg .ql{font-size:11px;font-weight:600;opacity:.8}
.rrg .al{fill:var(--mut);font-size:11px}.rrg .axis{stroke:var(--line);stroke-width:1}.rrg .pl{fill:var(--fg);font-weight:600}
.rrg .trail{fill:none;stroke-width:1.5;opacity:.6}.rrg .dim{opacity:.45}.rrg circle{stroke:none}
.spark{display:block}.spark polyline{fill:none;stroke-width:1.5}.sp-price{stroke:var(--fg);opacity:.55}.sp-obv{stroke:var(--accent)}
.sp-k-price{color:var(--fg);opacity:.55;font-weight:700}.sp-k-obv{color:var(--accent);font-weight:700}.warn-t{color:var(--warn);font-weight:600}
:root{--s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;--s4:#eda100;--s5:#e87ba4;--s-capex:#6250d6;--s-fcf:#008300;--s-smh:#e34948}
@media (prefers-color-scheme:dark){:root{--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;--s5:#d55181;--s-capex:#9085e9;--s-fcf:#0ca30c;--s-smh:#e66767}}
.lc-wrap{margin:8px 0 20px}.lc-wrap figcaption{font-weight:600;margin-bottom:4px}
.lc-legend{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:var(--mut);margin-bottom:4px}
.lc-legend i,.tip i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;vertical-align:-1px}
.lc-box{position:relative}.lc{width:100%;height:auto;display:block}
.lc .grid{stroke:var(--line);stroke-width:1}.lc .grid.zero{stroke:var(--mut);opacity:.6}
.lc .yt,.lc .xt{fill:var(--mut);font-size:11px}.lc .ln{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.lc .end{stroke:var(--card);stroke-width:2}.lc .el{fill:var(--fg);font-size:11px;font-weight:600}.lc .ev{fill:var(--mut);font-weight:400}
.lc .xh{stroke:var(--mut);stroke-width:1;stroke-dasharray:3 3}
.tip{position:absolute;pointer-events:none;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px 10px;font-size:12px;box-shadow:0 4px 14px rgba(0,0,0,.12);white-space:nowrap}
.lc-table summary{cursor:pointer;color:var(--mut);font-size:12px}.note{font-size:13px;margin:4px 0 0}
table.kl td{text-align:left;white-space:normal;vertical-align:top}table.kl td:first-child{width:110px;font-size:12px}
.strip{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;margin:14px 0 4px;padding:10px 14px;background:var(--card);border:1px solid var(--line);border-radius:10px;font-size:13px}
.strip .sep{color:var(--line)}.posture-sm{font-weight:700}.posture-sm.RISK-ON{color:var(--up)}.posture-sm.CAUTION{color:var(--warn)}.posture-sm.RISK-OFF{color:var(--dn)}
.tabs{position:sticky;top:0;z-index:5;display:flex;gap:4px;overflow-x:auto;margin:14px -16px 0;padding:8px 16px 0;background:var(--bg);border-bottom:1px solid var(--line)}
.tabs button{flex:none;font:inherit;font-weight:600;color:var(--mut);background:none;border:0;border-bottom:2px solid transparent;padding:8px 14px 10px;cursor:pointer;border-radius:6px 6px 0 0}
.tabs button:hover{color:var(--fg);background:var(--card)}
.tabs button[aria-selected=true]{color:var(--fg);border-bottom-color:var(--accent)}
.tabs button:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.badge{display:inline-block;margin-left:6px;padding:0 7px;border-radius:99px;font-size:11px;font-weight:600;background:var(--accent);color:var(--card);vertical-align:1px}
.cadence{margin:22px 0 -14px;font-size:12px;color:var(--mut)}
[role=tabpanel]>h2:first-child,[role=tabpanel]>.cadence:first-child{margin-top:18px}
tr.grp td{padding-top:12px;font-size:11px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--mut);text-align:left}
.chg-notes{list-style:none;padding-left:0}.chg-notes li{margin:4px 0}
.cal-soon td{background:color-mix(in srgb,var(--warn) 8%,transparent)}
.sum-hero p{margin:8px 0 0}.sum-state{font-size:13px;font-weight:700;text-transform:uppercase;letter-spacing:.05em}
.sum-head{font-size:20px;font-weight:700;margin:2px 0 4px}.sum-h{font-size:14px;margin:0 0 6px}
.q-lead-bg{fill:var(--up);opacity:.06}.q-weak-bg{fill:var(--warn);opacity:.06}.q-lag-bg{fill:var(--dn);opacity:.06}.q-imp-bg{fill:var(--accent);opacity:.06}
"""


QUAD_CLASS = {"Leading": "q-lead", "Weakening": "q-weak", "Lagging": "q-lag", "Improving": "q-imp"}
FOCUS = {"XLK", "SMH", "IGV", "XLY", "XLP", "XRT"}


def _rrg_svg(sectors: list[dict]) -> str:
    W, H, pad = 560, 420, 34
    xs = [x for s in sectors for x, _ in s["trail"]] + [100]
    ys = [y for s in sectors for _, y in s["trail"]] + [100]
    dx = max(abs(v - 100) for v in xs) * 1.15 or 1
    dy = max(abs(v - 100) for v in ys) * 1.15 or 1
    X = lambda v: pad + (v - (100 - dx)) / (2 * dx) * (W - 2 * pad)
    Y = lambda v: H - pad - (v - (100 - dy)) / (2 * dy) * (H - 2 * pad)
    cx, cy = X(100), Y(100)
    o = [f"<svg viewBox='0 0 {W} {H}' class='rrg' role='img' aria-label='Relative rotation graph vs SPY'>"]
    o.append(f"<rect class='q-lead-bg' x='{cx}' y='{pad}' width='{W - pad - cx}' height='{cy - pad}'/>"
             f"<rect class='q-weak-bg' x='{cx}' y='{cy}' width='{W - pad - cx}' height='{H - pad - cy}'/>"
             f"<rect class='q-lag-bg' x='{pad}' y='{cy}' width='{cx - pad}' height='{H - pad - cy}'/>"
             f"<rect class='q-imp-bg' x='{pad}' y='{pad}' width='{cx - pad}' height='{cy - pad}'/>")
    o.append(f"<line class='axis' x1='{cx}' y1='{pad}' x2='{cx}' y2='{H - pad}'/><line class='axis' x1='{pad}' y1='{cy}' x2='{W - pad}' y2='{cy}'/>")
    o.append(f"<text class='ql q-lead' x='{W - pad - 6}' y='{pad + 16}' text-anchor='end'>LEADING</text>"
             f"<text class='ql q-weak' x='{W - pad - 6}' y='{H - pad - 8}' text-anchor='end'>WEAKENING</text>"
             f"<text class='ql q-lag' x='{pad + 6}' y='{H - pad - 8}'>LAGGING</text>"
             f"<text class='ql q-imp' x='{pad + 6}' y='{pad + 16}'>IMPROVING</text>")
    o.append(f"<text class='al' x='{W / 2}' y='{H - 8}' text-anchor='middle'>Relative strength vs SPY →</text>"
             f"<text class='al' x='12' y='{H / 2}' text-anchor='middle' transform='rotate(-90 12 {H / 2})'>Momentum of relative strength →</text>")
    for s in sectors:
        pts = [(X(a), Y(b)) for a, b in s["trail"]]
        focus = s["etf"] in FOCUS
        cls = QUAD_CLASS[s["quadrant"]] + (" focus" if focus else " dim")
        o.append(f"<g class='{cls}'><title>{s['etf']} {s['name']}: {s['quadrant']} (RS {s['rs_ratio']:.1f}, mom {s['rs_momentum']:.1f})</title>")
        if len(pts) > 1 and focus:
            o.append("<polyline class='trail' points='" + " ".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "'/>")
        x, y = pts[-1]
        o.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='{5 if focus else 3.5}'/>"
                 f"<text class='pl' x='{x + 7:.1f}' y='{y + 4:.1f}'>{s['etf']}</text></g>")
    o.append("</svg>")
    return "".join(o)


def _rotation_html(rot: dict) -> str:
    p = ["<h2>Sector rotation</h2>"]
    if rot.get("notes"):
        p.append("<div class='card' style='margin-bottom:12px'><ul>" + "".join(f"<li>{html.escape(n)}</li>" for n in rot["notes"]) + "</ul></div>")
    p.append("<div class='card' style='margin-bottom:12px'><div style='max-width:760px;margin:0 auto'>" + _rrg_svg(rot["sectors"]) +
             "</div><div class='mut' style='font-size:12px'>Dot = today; line = path over the last 4 weeks (shown for tech, semis, software "
             "and consumer sectors). Sectors usually rotate clockwise: Improving → Leading → Weakening → Lagging.</div></div>")
    p.append("<div class='two'><div class='card scroll'><table><tr><th>Ratio</th><th>vs own 50D</th><th>20d</th><th>60d</th><th>3y pctile</th></tr>")
    for r in rot["ratios"]:
        cross = f" <span class='flag warn'>{r['crossed_1w']}</span>" if r["crossed_1w"] else ""
        p.append(f"<tr><td><b>{r['pair']}</b> <span class='mut'>{html.escape(r['label'])}</span>{cross}"
                 f"<div class='mut' style='font-size:11px'>rising = {html.escape(r['meaning'])}</div></td>"
                 f"<td>{_pct(r['vs_own_50dma'])}</td><td>{_pct(r['chg_20d'])}</td><td>{_pct(r['chg_60d'])}</td>"
                 f"<td>{_n(r['pctile_3y'], '{:.0f}')}</td></tr>")
    p.append("</table></div><div class='card scroll'><table><tr><th>Sector</th><th>Quadrant</th><th>1w ago</th></tr>")
    order = {"Leading": 0, "Improving": 1, "Weakening": 2, "Lagging": 3}
    for s in sorted(rot["sectors"], key=lambda s: (order[s["quadrant"]], -s["rs_momentum"])):
        moved = s["prev_quadrant_1w"] and s["prev_quadrant_1w"] != s["quadrant"]
        p.append(f"<tr><td>{s['etf']} <span class='mut'>{html.escape(s['name'])}</span></td>"
                 f"<td class='{QUAD_CLASS[s['quadrant']]}'>{s['quadrant']}</td>"
                 f"<td class='{'' if moved else 'mut'}'>{s['prev_quadrant_1w'] or '—'}{' →' if moved else ''}</td></tr>")
    p.append("</table></div></div>")
    return "".join(p)


def _spark(price: list, obv: list, W: int = 140, H: int = 34) -> str:
    def path(vals):
        lo, hi = min(vals), max(vals)
        span = (hi - lo) or 1
        return " ".join(f"{i / (len(vals) - 1) * W:.1f},{H - 2 - (x - lo) / span * (H - 4):.1f}" for i, x in enumerate(vals))
    if not price or not obv or len(price) < 2:
        return ""
    return (f"<svg viewBox='0 0 {W} {H}' width='{W}' height='{H}' class='spark' aria-label='60-day price vs OBV'>"
            f"<polyline class='sp-price' points='{path(price)}'/><polyline class='sp-obv' points='{path(obv)}'/></svg>")


def _volume_html(holdings: list[dict]) -> str:
    rows = [h for h in holdings if h.get("volume")]
    if not rows:
        return ""
    vc = {"Accumulation": "up", "Distribution": "dn", "Mixed": "mut"}
    p = ["<h2>Volume &amp; price</h2><div class='card scroll'><table>"
         "<tr><th>Ticker</th><th>Read</th><th>60d price <span class='sp-k-price'>—</span> vs OBV <span class='sp-k-obv'>—</span></th>"
         "<th>Rel. vol</th><th>Up/down vol 50d</th><th>OBV 20d</th><th>CMF 20</th><th>MFI 14</th>"
         "<th>Dist / Acc days (25)</th><th>Price</th><th>20-day VWAP</th><th>vs VWAP 20d</th><th>VWAP from 52w high</th>"
         "<th>Biggest-volume day (20d)</th></tr>"]
    for h in rows:
        v = h["volume"]
        obv_txt = f"{v['obv_slope_20d']:+.2f}" + (f" <span class='flag {'warn' if v['obv_divergence'] == 'bearish' else ''}'>{v['obv_divergence']} div.</span>" if v["obv_divergence"] else "")
        p.append(
            f"<tr><td><b>{h['ticker']}</b>{_ptag(h)}</td><td class='{vc[v['verdict']]}'><b>{v['verdict']}</b> <span class='mut'>({v['score']:+d})</span></td>"
            f"<td>{_spark(v.get('price_spark'), v.get('obv_spark'))}</td>"
            f"<td class='{'warn-t' if v['rvol'] >= 1.5 else ''}'>{v['rvol']:.2f}x</td>"
            f"<td class='{'up' if v['updown_vol_ratio_50d'] > 1.2 else 'dn' if v['updown_vol_ratio_50d'] < 0.8 else ''}'>{v['updown_vol_ratio_50d']:.2f}</td>"
            f"<td>{obv_txt}</td>"
            f"<td class='{'up' if v['cmf20'] > 0.05 else 'dn' if v['cmf20'] < -0.05 else ''}'>{v['cmf20']:+.2f}</td>"
            f"<td>{v['mfi14']:.0f}</td>"
            f"<td><span class='{'dn' if v['distribution_days_25'] >= 5 else ''}'>{v['distribution_days_25']}</span> / {v['accumulation_days_25']}</td>"
            f"<td>{h['price']:,.2f}</td>"
            f"<td><b>{v['vwap20']:,.2f}</b></td>"
            f"<td>{_pct(v['vs_vwap20'])}</td>"
            f"<td>{v['avwap_from_52w_high']:,.2f} {_pct(v['vs_avwap_high'])} <span class='mut'>since {v['high_date']}</span></td>"
            f"<td>{v['biggest_vol_day']} {_pct(v['biggest_vol_day_move'])}</td></tr>")
    p.append("</table><div class='mut' style='font-size:12px;margin-top:8px'>"
             "<b>Rel. vol</b>: last session's volume vs 50-day average. "
             "<b>Up/down vol</b>: volume on up days ÷ down days (&gt;1 = buyers heavier). "
             "<b>OBV 20d</b>: net on-balance volume flow, −1 to +1; a divergence is price and OBV moving opposite ways. "
             "<b>CMF</b>: Chaikin Money Flow, where closes land in the day's range weighted by volume (&gt;0 = accumulation). "
             "<b>MFI</b>: volume-weighted RSI (&gt;80 overbought, &lt;20 oversold). "
             "<b>Distribution day</b>: down ≥0.2% on higher volume than the prior day; 5+ in 25 sessions often signals institutional selling. "
             "<b>20-day VWAP</b>: the volume-weighted average price over the last 20 sessions, roughly the average cost of the past month's buyers; "
             "above it they are in profit (support), below it they are underwater (resistance). "
             "<b>VWAP from 52w high</b>: the average price paid by everyone who bought since the top; below it, those buyers are underwater (overhead supply). "
             "<b>Read</b> combines up/down volume, CMF, OBV, distribution vs accumulation days, and price vs 20-day VWAP.</div></div>")
    return "".join(p)


def _line_chart(cid: str, title: str, xs: list[str], series: list[dict], unit: str = "$B", zero: bool = False) -> str:
    """Single-axis SVG line chart with end labels, crosshair tooltip (via data attribute) and a table view.
    series: [{"name", "values", "var"}] where var is a CSS custom property holding the series color."""
    W, H, L, R, T, B = 760, 300, 52, 118, 14, 30
    vals = [v for s in series for v in s["values"] if v is not None]
    lo, hi = min(vals + ([0] if zero else [])), max(vals + ([0] if zero else []))
    span = hi - lo or 1
    step = 10 ** math.floor(math.log10(span / 4))
    tick = next(m * step for m in (1, 2, 2.5, 5, 10) if span / (m * step) <= 6)
    y0, y1 = math.floor(lo / tick) * tick, math.ceil(hi / tick) * tick
    X = lambda i: L + i / max(len(xs) - 1, 1) * (W - L - R)
    Y = lambda v: T + (y1 - v) / ((y1 - y0) or 1) * (H - T - B)
    fmt = ((lambda v: f"{v:,.0f}%") if unit == "%" else (lambda v: f"{v:.3f}") if unit == "ratio"
           else (lambda v: f"${v:,.0f}B"))
    o = [f"<figure class='lc-wrap'><figcaption>{html.escape(title)}</figcaption>"
         f"<div class='lc-legend'>" + "".join(f"<span><i style='background:var({s['var']})'></i>{html.escape(s['name'])}</span>" for s in series) + "</div>"
         f"<div class='lc-box'><svg viewBox='0 0 {W} {H}' class='lc' id='{cid}' role='img' aria-label='{html.escape(title)}'>"]
    v = y0
    while v <= y1 + 1e-9:
        o.append(f"<line class='grid{' zero' if abs(v) < 1e-9 else ''}' x1='{L}' x2='{W - R}' y1='{Y(v):.1f}' y2='{Y(v):.1f}'/>"
                 f"<text class='yt' x='{L - 6}' y='{Y(v) + 4:.1f}' text-anchor='end'>{fmt(v)}</text>")
        v += tick
    for i, q in enumerate(xs):
        if q.endswith("Q1"):
            o.append(f"<text class='xt' x='{X(i):.1f}' y='{H - 8}' text-anchor='middle'>{q[:4]}</text>")
        elif len(q) == 10 and q[4] == "-" and i > 0 and q[:7] != xs[i - 1][:7]:  # daily dates: label each new month
            o.append(f"<text class='xt' x='{X(i):.1f}' y='{H - 8}' text-anchor='middle'>"
                     f"{dt.date(int(q[:4]), int(q[5:7]), 1):%b}</text>")
    ends = []
    for s in series:
        pts = [(X(i), Y(v)) for i, v in enumerate(s["values"]) if v is not None]
        segs, cur = [], []
        for i, v in enumerate(s["values"]):
            if v is None:
                if cur: segs.append(cur); cur = []
            else:
                cur.append(f"{X(i):.1f},{Y(v):.1f}")
        if cur: segs.append(cur)
        for sg in segs:
            o.append(f"<polyline class='ln' style='stroke:var({s['var']})' points='{' '.join(sg)}'/>")
        if pts:
            x, y = pts[-1]
            o.append(f"<circle class='end' cx='{x:.1f}' cy='{y:.1f}' r='4' style='fill:var({s['var']})'/>")
            last = next(v for v in reversed(s["values"]) if v is not None)
            ends.append([y, s["name"], fmt(last)])
    ends.sort()
    for k in range(1, len(ends)):  # de-overlap end labels
        if ends[k][0] - ends[k - 1][0] < 14:
            ends[k][0] = ends[k - 1][0] + 14
    for y, name, val in ends:
        o.append(f"<text class='el' x='{W - R + 8}' y='{y + 4:.1f}'>{html.escape(name)} <tspan class='ev'>{val}</tspan></text>")
    o.append(f"<line class='xh' x1='0' x2='0' y1='{T}' y2='{H - B}' style='display:none'/>")
    o.append("</svg><div class='tip' hidden></div></div>")
    data = {"xs": xs, "unit": unit, "L": L, "R": R, "W": W,
            "series": [{"name": s["name"], "var": s["var"], "values": s["values"]} for s in series]}
    o.append(f"<script type='application/json' class='lc-data' data-for='{cid}'>{json.dumps(data)}</script>")
    rows = "".join(f"<tr><td>{q}</td>" + "".join(f"<td>{'—' if s['values'][i] is None else fmt(s['values'][i])}</td>" for s in series) + "</tr>"
                   for i, q in enumerate(xs))
    o.append("<details class='lc-table'><summary>Data table</summary><div class='scroll'><table><tr><th>{'Quarter' if 'Q' in xs[0] else 'Date'}</th>"
             + "".join(f"<th>{html.escape(s['name'])}</th>" for s in series) + f"</tr>{rows}</table></div></details></figure>")
    return "".join(o)


LC_SCRIPT = """<script>
document.querySelectorAll('script.lc-data').forEach(function(tag){
  var d=JSON.parse(tag.textContent), svg=document.getElementById(tag.dataset.for); if(!svg) return;
  var box=svg.parentElement, tip=box.querySelector('.tip'), xh=svg.querySelector('.xh'), n=d.xs.length;
  function fmt(v){ if(v===null) return '—'; return d.unit==='%' ? v.toFixed(0)+'%' : d.unit==='ratio' ? v.toFixed(4) : '$'+v.toFixed(1)+'B'; }
  svg.addEventListener('mousemove', function(e){
    var r=svg.getBoundingClientRect(), sx=(e.clientX-r.left)*d.W/r.width;
    var i=Math.round((sx-d.L)/((d.W-d.L-d.R)/(n-1))); i=Math.max(0,Math.min(n-1,i));
    var x=d.L+i*(d.W-d.L-d.R)/(n-1); xh.setAttribute('x1',x); xh.setAttribute('x2',x); xh.style.display='';
    tip.innerHTML='<b>'+d.xs[i]+'</b>'+d.series.map(function(s){return '<div><i style="background:var('+s.var+')"></i>'+s.name+' <b>'+fmt(s.values[i])+'</b></div>';}).join('');
    tip.hidden=false; var px=x/d.W*r.width; tip.style.left=Math.min(px+12, r.width-tip.offsetWidth-4)+'px'; tip.style.top='8px';
  });
  svg.addEventListener('mouseleave', function(){ tip.hidden=true; xh.style.display='none'; });
});
</script>"""


def _capex_html(c: dict) -> str:
    s = c["summary"]
    lvl = {"STILL ACCELERATING / STRONG": "up", "GROWTH SLOWING": "warn-t", "CAPEX ROLLING OVER": "dn"}[c["status"]]
    p = ["<h2>Big Tech AI capex &amp; free cash flow</h2>",
         "<div class='two'><div class='card'>"
         f"<div class='posture {lvl}'>{c['status']}</div><div class='mut'>{c['score']} of 5 slowdown checks on · "
         f"through {c['latest_quarter']} (Microsoft, Alphabet, Amazon, Meta, Oracle)</div><ul>"]
    for ch in c["checks"]:
        mark = "<span class='dn'>●</span>" if ch["on"] else "<span class='mut'>○</span>"
        p.append(f"<li>{mark} {html.escape(ch['name'])} <span class='mut'>— {html.escape(ch['detail'])}</span></li>")
    p.append("</ul></div><div class='grid'>")
    tiles = [("Capex, last 12 months", f"${s['ttm_capex']:,.0f}B", f"{s['growth_latest']:+.0f}% YoY (peak {s['growth_peak']:+.0f}% in {s['growth_peak_q']})"),
             ("Capex, latest quarter", f"${s['latest_total_capex_q']:,.0f}B", f"{s['total_capex_qoq']:+.1f}% vs prior quarter"),
             ("Free cash flow, last 12 months", f"${s['ttm_fcf']:,.0f}B", "n/a YoY" if s["fcf_yoy"] is None else f"{s['fcf_yoy']:+.0f}% YoY"),
             ("Capex ÷ operating cash flow", f"{s['capex_to_ocf']:.0f}%", "100% = all operating cash goes to capex")]
    for l, v, sub in tiles:
        p.append(f"<div class='card kpi'><div class='l'>{l}</div><div class='v'>{v}</div><div class='l'>{sub}</div></div>")
    p.append("</div></div>")

    names = {t: pc["name"] for t, pc in c["per_company"].items()}
    vars_ = ["--s1", "--s2", "--s3", "--s4", "--s5"]
    p.append("<div class='card' style='margin-top:12px'>")
    p.append(_line_chart("lc-capex-co", "Quarterly capex by company ($B)", c["quarters"],
                         [{"name": names[t], "values": c["capex_q_by_company"][t], "var": vars_[i]} for i, t in enumerate(names)]))
    p.append(_line_chart("lc-capex-fcf", "Combined, trailing 12 months: capex vs free cash flow ($B)", c["quarters"],
                         [{"name": "Capex", "values": c["ttm_capex"], "var": "--s-capex"},
                          {"name": "Free cash flow", "values": c["ttm_fcf"], "var": "--s-fcf"}], zero=True))
    p.append(_line_chart("lc-growth", "Capex growth vs SMH return, year over year (%)", c["quarters"],
                         [{"name": "Capex growth", "values": c["capex_growth_yoy"], "var": "--s-capex"},
                          {"name": "SMH return", "values": c["smh_yoy"], "var": "--s-smh"}], unit="%", zero=True))
    ll = c["lead_lag"]
    cbl = {int(k): v for k, v in (ll.get("corr_by_lag") or {}).items()}  # keys become strings after JSON cleaning
    if ll.get("best_lag") is not None and cbl.get(int(ll["best_lag"])) is not None:
        corr = cbl[int(ll["best_lag"])]
        p.append(f"<p class='note'><b>How to read this:</b> since 2017, SMH's 1-year return lined up best with capex growth "
                 f"<b>{ll['best_lag']} quarter(s) later</b> (correlation {corr:.2f}; same quarter {cbl.get(0) or float('nan'):.2f}). "
                 "Chip stocks tend to move ahead of the spending data: in the last cycle SMH's yearly return peaked in 2021 Q1, capex growth "
                 "peaked in 2021 Q2, and SMH fell through 2022 while capex was still growing 20–34%. So a capex slowdown is a "
                 "<i>confirming</i> signal, not an early one. The free-cash-flow squeeze is the pressure point to watch: when capex "
                 "consumes nearly all operating cash, further growth has to be funded with debt or slowed.</p>")
    p.append("</div>")

    p.append("<div class='card scroll' style='margin-top:12px'><table><tr><th>Company</th><th>Capex, latest Q</th><th>vs prior Q</th>"
             "<th>YoY</th><th>Capex, 12m</th><th>FCF, 12m</th><th>FCF a year ago</th><th>Capex ÷ op. cash</th></tr>")
    for t, pc in c["per_company"].items():
        qoq = (pc["capex_q"] / pc["capex_q_prev"] - 1) * 100 if pc["capex_q"] and pc["capex_q_prev"] else None
        p.append(f"<tr><td><b>{pc['name']}</b></td><td>{_n(pc['capex_q'], '${:,.1f}B')}</td><td>{_pct(qoq)}</td>"
                 f"<td>{_pct(pc['capex_q_yoy'])}</td><td>{_n(pc['capex_ttm'], '${:,.0f}B')}</td>"
                 f"<td class='{'dn' if (pc['fcf_ttm'] or 0) < 0 else ''}'>{_n(pc['fcf_ttm'], '${:,.1f}B')}</td>"
                 f"<td>{_n(pc['fcf_ttm_prev'], '${:,.1f}B')}</td><td>{_n(pc['capex_to_ocf'], '{:.0f}%')}</td></tr>")
    p.append("</table><div class='mut' style='font-size:12px;margin-top:8px'>Source: company quarterly reports (purchases of property &amp; equipment; "
             f"operating cash flow), updated {c['fetched']}. Companies don't break out AI hardware, so total capex is the proxy; it excludes "
             "finance leases (large at Microsoft and Meta), so true spend is higher. Fiscal quarters are aligned to calendar quarters "
             "(Microsoft's year ends in June, Oracle's in May). Updates as each company reports a new quarter.</div></div>")
    return "".join(p)


def _recent_html(items: list[dict]) -> str:
    p = ["<h2>Just reported</h2>"]
    for r in items:
        rx = r.get("reaction") or {}
        p.append(f"<div class='card' style='margin-bottom:12px'><h3 style='margin:0 0 2px'>{r['ticker']} "
                 f"<span class='mut' style='font-weight:400'>· reported {r['date']} · {html.escape(r.get('why', ''))}</span></h3>")
        p.append("<div class='grid' style='margin:10px 0'>")
        usd = lambda x: "—" if x is None else (f"-${abs(x):.2f}" if x < 0 else f"${x:.2f}")
        tiles = [("EPS vs estimate", usd(r["eps_actual"]), f"est {usd(r['eps_est'])} · {_n(r['eps_surprise_pct'], '{:+.1f}', '%')} surprise")]
        if r.get("rev_now_b"):
            tiles.append(("Revenue this quarter", f"${r['rev_now_b']:.1f}B", ""))
        if r.get("rev_guide_b"):
            adj = r.get("guide_qoq_adj_pct")
            sub = (f"{adj:+.1f}% QoQ adjusted for extra week ({r['guide_qoq_pct']:+.1f}% reported)" if adj is not None
                   else f"{r['guide_qoq_pct']:+.1f}% vs this quarter")
            tiles.append(("Next-quarter revenue guide", f"${r['rev_guide_b']:.1f}B", sub))
        if rx:
            tiles.append(("Price reaction", f"{rx['move_pct']:+.1f}%",
                          f"{rx.get('label', rx['session'])} vs ${rx['base_close']:.2f} close {rx['base_date']}"))
            if rx.get("session") == "first session":
                tiles.append(("Since the report", f"{rx['since_pct']:+.1f}%", f"now ${rx['last']:.2f} ({rx['last_time']} ET)"))
        for l, v, sub in tiles:
            p.append(f"<div class='card kpi'><div class='l'>{l}</div><div class='v'>{v}</div><div class='l'>{html.escape(sub)}</div></div>")
        p.append("</div>")
        for n in r.get("notes", []):
            p.append(f"<p class='note' style='margin:0 0 8px'><b>Note:</b> {html.escape(n)}</p>")
        if r.get("key_lines"):
            p.append("<table class='kl'>")
            last_label = None
            for k in r["key_lines"]:
                lab = k["label"] if k["label"] != last_label else ""
                last_label = k["label"]
                p.append(f"<tr><td class='mut'>{html.escape(lab)}</td><td>{html.escape(k['text'])}</td></tr>")
            p.append("</table><div class='mut' style='font-size:12px;margin-top:6px'>Key lines quoted from the company's "
                     "earnings release and CFO commentary.</div>")
        p.append("</div>")
    return "".join(p)


def _calendar_html(cal: list[dict]) -> str:
    p = ["<h2>Earnings calendar</h2><div class='card scroll'><table>"
         "<tr><th>Date</th><th>In</th><th>Ticker</th><th>Why it matters</th><th>EPS est.</th><th>Last surprise</th><th>Beats (last 4)</th></tr>"]
    for c in cal:
        soon = c["days_until"] <= 7
        days = "today" if c["days_until"] == 0 else f"{c['days_until']}d"
        tag = " <span class='flag warn'>your holding</span>" if c["holding"] else _ptag(c)
        p.append(f"<tr class='{'cal-soon' if soon else ''}'><td>{c['date']}</td><td class='{'warn-t' if soon else 'mut'}'>{days}</td>"
                 f"<td><b>{c['ticker']}</b>{tag}</td><td style='text-align:left;white-space:normal'>{html.escape(c['why'])}</td>"
                 f"<td>{_n(c['eps_est'], '{:.2f}')}</td><td>{_pct(c['last_surprise_pct'])}</td>"
                 f"<td>{c['beats_last4'] if c['beats_last4'] is not None else '—'}/4</td></tr>")
    p.append("</table><div class='mut' style='font-size:12px;margin-top:8px'>Dates come from Yahoo Finance and can be estimates "
             "until the company confirms them. Rows within 7 days are highlighted. Edit the bellwether list in config.yaml.</div></div>")
    return "".join(p)


def _financing_html(f: dict) -> str:
    lvl = {"LOW": "up", "ELEVATED": "warn-t", "HIGH": "dn"}[f["level"]]
    p = ["<h2>AI financing stress</h2><div class='two'><div class='card'>"
         f"<div class='posture {lvl}'>{f['level']}</div><div class='mut'>{f['score']} of 5 stress checks on</div><ul>"]
    for c in f["checks"]:
        mark = "<span class='dn'>●</span>" if c["on"] else "<span class='mut'>○</span>"
        p.append(f"<li>{mark} {html.escape(c['name'])} <span class='mut'>— {html.escape(c['detail'])}</span></li>")
    p.append("</ul><div class='mut' style='font-size:12px'>These companies depend most on financed GPU purchases "
             "(neoclouds and Oracle). If vendor or circular financing tightens, they tend to fall before the chip makers, "
             "so stress here is an early warning for Nvidia-linked demand in SMH, MU, AMD and MRVL.</div></div>")
    p.append(f"<div class='card scroll'><table><tr><th>Ticker</th><th>Price</th><th>1d</th><th>1w</th><th>1m</th>"
             f"<th>vs 50D</th><th>vs 200D</th><th>Off high</th><th>vs {f['benchmark']} 20d</th><th>Volume read</th></tr>")
    vc = {"Accumulation": "up", "Distribution": "dn", "Mixed": "mut"}
    for r in f["rows"]:
        rv = f" <span class='mut'>{r['rvol']:.1f}x</span>" if r.get("rvol") else ""
        p.append(f"<tr><td><b>{r['ticker']}</b><div class='mut' style='font-size:11px'>{html.escape(r['role'])}</div></td>"
                 f"<td>{r['price']:.2f}</td><td>{_pct(r['chg_1d'])}</td><td>{_pct(r['chg_1w'])}</td><td>{_pct(r['chg_1m'])}</td>"
                 f"<td>{_pct(r['vs_50dma'])}</td><td>{_pct(r['vs_200dma'])}</td><td>{_pct(r['off_high'])}</td>"
                 f"<td>{_pct(r['rs_vs_bench_20d'])}</td>"
                 f"<td class='{vc.get(r['volume_verdict'], 'mut')}'>{r['volume_verdict'] or '—'}{rv}</td></tr>")
    p.append(f"<tr><td><b>Basket</b></td><td></td><td></td><td></td><td>{_pct(f['basket_avg_1m'])}</td><td></td><td></td>"
             f"<td>{_pct(f['basket_avg_off_high'])}</td><td>{_pct(f['basket_vs_bench_20d'])}</td><td></td></tr></table></div></div>")
    return "".join(p)


def _fmt_change(kind: str, x, delta: bool = False) -> str:
    if x is None:
        return "—"
    if kind == "ratio":
        return f"{x:+.2f}" if delta else f"{x:.2f}"
    if kind == "pct":
        return f"{x:+.1f} pts" if delta else f"{x:+.1f}%"
    if kind == "pctlvl":
        return f"{x:+.0f} pts" if delta else f"{x:.0f}%"
    if kind == "int":
        return f"{x:+.0f}" if delta else f"{x:.0f}"
    if kind == "yield":
        return f"{x * 100:+.0f} bp" if delta else f"{x:.2f}%"
    return f"{x:+,.1f}" if delta else f"{x:,.1f}"


def _changes_html(ch: dict) -> str:
    tone = {"good": "up", "bad": "dn", "info": "mut", None: "mut"}
    p = [f"<h2>What changed since the last report <span class='mut' style='font-weight:400;font-size:13px'>vs {ch['prev_generated']}</span></h2>"]
    if ch.get("notes"):
        p.append("<div class='card' style='margin-bottom:12px'><ul class='chg-notes'>")
        for t, text in ch["notes"]:
            icon = {"good": "▲", "bad": "▼"}.get(t, "•")
            p.append(f"<li><span class='{tone[t]}' aria-hidden='true'>{icon}</span> {html.escape(text)}</li>")
        p.append("</ul></div>")
    p.append("<div class='card scroll'><table><tr><th>Indicator</th><th>Previous</th><th>Now</th><th>Change</th></tr>")
    last = None
    for r in ch["rows"]:
        if r["group"] != last:
            p.append(f"<tr class='grp'><td colspan='4'>{html.escape(r['group'])}</td></tr>")
            last = r["group"]
        p.append(f"<tr><td>{html.escape(r['label'])}</td><td class='mut'>{_fmt_change(r['kind'], r['prev'])}</td>"
                 f"<td><b>{_fmt_change(r['kind'], r['now'])}</b></td>"
                 f"<td class='{tone[r['tone']]}'>{'' if not r['delta'] else _fmt_change(r['kind'], r['delta'], True)}</td></tr>")
    p.append("</table><div class='mut' style='font-size:12px;margin-top:6px'>Green = change in a risk-on direction, "
             "red = risk-off direction (e.g. a higher VIX is red).</div></div>")
    return "".join(p)


def _hold_changes_html(ch: dict) -> str:
    tone = {"good": "up", "bad": "dn", "info": "mut"}
    vc = {"Accumulation": "up", "Distribution": "dn", "Mixed": "mut"}
    p = [f"<h2>Since the last report <span class='mut' style='font-weight:400;font-size:13px'>vs {ch['prev_generated']}</span></h2>"
         "<div class='card scroll'><table><tr><th>Ticker</th><th>Previous</th><th>Now</th><th>Change</th>"
         "<th>Volume read</th><th>Rel. vol</th><th>What changed</th></tr>"]
    for h in ch["holdings"]:
        if h["prev_verdict"] and h["prev_verdict"] != h["verdict"]:
            vr = (f"<span class='{vc.get(h['prev_verdict'], 'mut')}'>{h['prev_verdict']}</span> → "
                  f"<b class='{vc.get(h['verdict'], 'mut')}'>{h['verdict']}</b>")
        else:
            vr = f"<span class='{vc.get(h['verdict'], 'mut')}'>{h['verdict'] or '—'}</span>"
        if h["prev_score"] is not None and h["score"] is not None and h["prev_score"] != h["score"]:
            vr += f" <span class='mut'>({h['prev_score']:+d} → {h['score']:+d})</span>"
        ev = "; ".join(f"<span class='{tone.get(t, 'mut')}'>{html.escape(x)}</span>" for t, x in h["events"]) or "<span class='mut'>—</span>"
        p.append(f"<tr><td><b>{h['ticker']}</b>{_ptag(h)}</td><td class='mut'>{_n(h['prev_price'], '{:,.2f}')}</td>"
                 f"<td><b>{h['price']:,.2f}</b></td><td>{_pct(h['chg'])}</td><td>{vr}</td>"
                 f"<td class='{'warn-t' if (h['rvol'] or 0) >= 1.5 else ''}'>{_n(h['rvol'], '{:.2f}')}x</td>"
                 f"<td style='text-align:left;white-space:normal'>{ev}</td></tr>")
    p.append("</table></div>")
    return "".join(p)


_HOLD_PREFIX = re.compile(r'^(?:Your holding|Planned position)\s*\W\s*')


def _data_check_html(dc: dict) -> str:
    """Header note when Yahoo's daily history was late for some symbols."""
    out = []
    if dc.get("missing"):
        out.append(f"<p class='note'><span class='flag warn'>Price data incomplete</span> No {html.escape(str(dc.get('date')))} price yet for "
                   f"{html.escape(', '.join(dc['missing']))}; their figures are from the previous session.</p>")
    if dc.get("repaired"):
        out.append(f"<p class='note mut'>Yahoo's daily history was late for {html.escape(', '.join(dc['repaired']))}; "
                   "their latest bar was rebuilt from intraday prices.</p>")
    return "".join(out)


def _finviz(ticker: str) -> str:
    """Finviz daily chart page for a ticker."""
    return "https://finviz.com/stock?t=" + urllib.parse.quote(ticker) + "&amp;p=d"


def _ptag(h) -> str:
    return " <span class='flag'>planned</span>" if h.get("planned") else ""


def _tone_li(tone, text) -> str:
    icon, cls = {"good": ("▲", "up"), "bad": ("▼", "dn")}.get(tone, ("•", "mut"))
    return f"<li><span class='{cls}' aria-hidden='true'>{icon}</span> {html.escape(text)}</li>"


def _summary_tab(snap: dict) -> str:
    s = snap.get("summary")
    p = []
    if s:
        st = {"Stress": "dn", "Repairing": "warn-t", "Healthy": "up"}[s["state"]]
        delta = ""
        if s.get("prev_met") is not None and s["prev_met"] != s["met"]:
            delta = f" <span class='mut'>(was {s['prev_met']})</span>"
        reg = ""
        if s.get("posture"):
            reg = f"Regime <b class='posture-sm {s['posture'].split()[0]}'>{s['posture']}</b> score {s['score']:+d}"
            if s.get("prev_score") is not None and s["prev_score"] != s["score"]:
                reg += f" <span class='mut'>(was {s['prev_score']:+d})</span>"
        p.append(f"<h2>Summary</h2><div class='card sum-hero'><div class='sum-state {st}'>{s['state']}</div>"
                 f"<div class='sum-head'>{html.escape(s['headline'])}</div>"
                 f"<div class='mut'>{s['met']} of {s['n']} healthy-market conditions met{delta} · {reg}</div>"
                 f"<p>{html.escape(s['meaning'])}</p></div>")

        p.append("<div class='two' style='margin-top:12px'><div class='card'><h3 class='sum-h'>What changed</h3><ul class='chg-notes'>")
        p += [_tone_li(t, x) for t, x in s["changed"]] or ["<li class='mut'>No earlier report to compare with.</li>"]
        p.append("</ul>")
        if s.get("holdings_line"):
            p.append(f"<div class='note'><b>Your holdings since the last report:</b> {html.escape(s['holdings_line'])}</div>")
        p.append("</div><div class='card'><h3 class='sum-h'>How to read the session</h3><ul class='chg-notes'>")
        p += [_tone_li(t, x) for t, x in s["read"]]
        p.append("</ul></div></div>")

        p.append("<h2>Healthy-market checklist</h2><div class='card scroll'><table><tr><th>Condition</th><th>Previous</th>"
                 "<th>Now</th><th>Healthy when</th><th>Status</th></tr>")
        for c in s["checks"]:
            stt = "<span class='up'>✓ met</span>" if c["ok"] else "<span class='dn'>✗ not yet</span>"
            if c.get("prev_ok") is not None and c["prev_ok"] != c["ok"]:
                stt += " <span class='mut'>(changed)</span>"
            p.append(f"<tr><td>{html.escape(c['label'])}</td><td class='mut'>{html.escape(c['prev_txt'] or '—')}</td>"
                     f"<td><b>{html.escape(c['txt'])}</b></td><td class='mut'>{html.escape(c['target'])}</td><td>{stt}</td></tr>")
        p.append("</table><div class='mut' style='font-size:12px;margin-top:6px'>Stress = 40% or fewer conditions met, "
                 "Repairing = under 75%, Healthy = 75% or more.</div></div>")

        p.append("<h2>What to watch in the coming days</h2><div class='two'><div class='card'><h3 class='sum-h'>Scenarios</h3><ul class='chg-notes'>")
        p += [_tone_li(t, x) for t, x in s["scenarios"]]
        p.append("</ul><h3 class='sum-h' style='margin-top:12px'>Scheduled events (next 10 days)</h3><ul>")
        if s["events"]:
            for e in s["events"]:
                tag = " <span class='flag warn'>your holding</span>" if e["holding"] else _ptag(e)
                p.append(f"<li><b>{e['date']}</b> <span class='mut'>({e['days_until']}d)</span> {e['ticker']}{tag} "
                         f"<span class='mut'>— {html.escape(_HOLD_PREFIX.sub('', e['why']))}</span></li>")
        else:
            p.append("<li class='mut'>No tracked earnings in the next 10 days.</li>")
        p.append("</ul></div><div class='card scroll'><h3 class='sum-h'>Levels</h3><table><tr><th>Ticker</th><th>Price</th>"
                 "<th>20-day VWAP</th><th>200-day avg</th><th>10-day low</th></tr>")
        for l in s["levels"]:
            def cell(lv, pct):
                return "<td class='mut'>—</td>" if lv is None else f"<td>{lv:,.2f} <span class='{'up' if pct >= 0 else 'dn'}' style='font-size:11px'>{pct:+.1f}%</span></td>"
            p.append(f"<tr><td><a href='{_finviz(l['ticker'])}' target='_blank' rel='noopener' title='Open {l['ticker']} chart on Finviz'>"
                     f"<b>{l['ticker']}</b></a>{_ptag(l)}</td><td>{l['price']:,.2f}</td>{cell(l['vwap20'], l['vs_vwap20'])}"
                     f"{cell(l['ma200'], l['vs_ma200'])}{cell(l['low10'], l['vs_low10'])}</tr>")
        p.append("</table><div class='mut' style='font-size:12px;margin-top:6px'>Tickers link to their Finviz daily chart. Percent = price vs that level. "
                 "Closes above the 20-day VWAP and 200-day are signs of repair; a close below the 10-day low marks a failed bounce.</div></div></div>")

        if s["headlines"]:
            p.append("<h2>Headlines in today's feed</h2><div class='card'><ul>")
            for n in s["headlines"]:
                p.append(f"<li><a href='{html.escape(n['link'])}' target='_blank'>{html.escape(n['title'])}</a> "
                         f"<span class='mut'>{html.escape(n['source'])} · {n['published']}</span></li>")
            p.append("</ul></div>")
    if snap.get("briefing"):
        p.append(f"<h2>Claude briefing</h2><div class='card brief'>{_md(snap['briefing'])}</div>")
    if not p:
        return "<div class='card mut'>No summary in this run.</div>"
    p.append("<div class='mut' style='font-size:12px;margin-top:12px'>Rule-based summary of the data in this report. "
             "It describes conditions and levels; it is not a recommendation to buy or sell.</div>")
    return "".join(p)


def _conf_html(cf: dict | None, label: str = "Confidence") -> str:
    if not cf:
        return "<span class='mut'>No backtest calibration available (run backtest_wedges.py).</span>"
    cls = {"High": "up", "Medium": "warn-t", "Low": "mut"}[cf["grade"]]
    return (f"<b>{label}: <span class='{cls}'>{cf['grade']}</span></b> — historically {cf['win_rate']:.0f}% of {html.escape(cf['bucket'])} "
            f"moved the right way over 20 trading days (n={cf['n']:,}), vs {cf['baseline']:.0f}% for any random 20-day hold: "
            f"an edge of {cf['edge']:+.1f} pts, inside the ±{cf['margin']:.1f} pt noise band" if abs(cf['edge']) <= cf['margin'] else
            f"<b>{label}: <span class='{cls}'>{cf['grade']}</span></b> — historically {cf['win_rate']:.0f}% of {html.escape(cf['bucket'])} "
            f"moved the right way over 20 trading days (n={cf['n']:,}), vs {cf['baseline']:.0f}% for any random 20-day hold: "
            f"an edge of {cf['edge']:+.1f} pts (noise band ±{cf['margin']:.1f})") + "."


def _signals_tab(snap: dict) -> str:
    sg = snap.get("signals") or {}
    items = sg.get("items") or []
    if not items:
        return "<div class='card mut'>No pattern scan in this run.</div>"
    cal = sg.get("calibration")
    p = ["<h2>Wedge pattern signals</h2>"]
    p.append("<div class='card' style='margin-bottom:12px'><b>How to read this.</b> A <i>falling wedge</i> (two downward lines "
             "converging, upper falling faster) that closes above its upper line is a <b>buy setup</b>; a <i>rising wedge</i> that closes "
             "below its lower line is a <b>sell setup</b>. Supporting checks: volume shrinking while the wedge forms, heavy volume on the "
             "breakout, price on the right side of the 20-day VWAP and 200-day average, and the S&amp;P 500 trend. "
             "<b>Confidence is measured, not guessed:</b> it is how often the same kind of setup worked in the backtest, compared with the "
             "base rate of just holding a stock for 20 trading days.")
    if cal:
        b, s_ = cal["by_signal"]["buy"], cal["by_signal"]["sell"]
        p.append(f"<div class='note'><b>Backtest ({html.escape(cal['period'])}, {cal['tickers']} tickers, {cal['signals']:,} breakouts):</b> "
                 f"buy setups worked {b['win_rate']:.0f}% of the time vs a {cal['baseline']['buy']:.0f}% base rate; sell setups "
                 f"{s_['win_rate']:.0f}% vs {cal['baseline']['sell']:.0f}%. In other words, wedge breakouts alone have shown "
                 f"<b>little or no edge</b>, so most signals grade Low. Treat them as levels to watch, not as forecasts.</div>")
    if sg.get("next_fed"):
        p.append(f"<div class='note'>Next Fed rate decision: <b>{sg['next_fed']}</b>.</div>")
    p.append("</div>")

    order = {"Buy setup": 0, "Sell setup": 0, "Failed breakout": 1}
    for it in sorted(items, key=lambda x: (order.get(x["signal"], 2 if x["signal"].startswith("Watch") else 3), x["ticker"])):
        if it["signal"] == "No wedge":
            continue
        d = it.get("direction")
        cls = "up" if d == "buy" else "dn" if d == "sell" else "warn-t" if it["signal"].startswith("Watch") else "mut"
        p.append(f"<div class='card hold'><h3><a href='{_finviz(it['ticker'])}' target='_blank' rel='noopener'>{it['ticker']}</a>{_ptag(it)} "
                 f"<span class='{cls}'>· {html.escape(it['signal'])}</span> <span class='mut'>· {it['price']:,.2f}</span></h3>")
        if it.get("detail"):
            p.append(f"<p class='note'>{html.escape(it['detail'])}</p>")
        if it.get("checks"):
            p.append("<ul class='chg-notes'>")
            for name, ok, val in it["checks"]:
                mark = "<span class='mut'>–</span>" if ok is None else "<span class='up'>✓</span>" if ok else "<span class='dn'>✗</span>"
                p.append(f"<li>{mark} {html.escape(name)}{f' <span class=mut>({html.escape(val)})</span>' if val else ''}</li>")
            p.append("</ul>")
        if it.get("confidence"):
            p.append(f"<p class='note'>{_conf_html(it['confidence'])}</p>")
        elif it.get("confidence_if_triggered"):
            p.append(f"<p class='note'>{_conf_html(it['confidence_if_triggered'], 'Confidence if it triggers')}</p>")
        ctx = []
        if it.get("vs_vwap20") is not None:
            ctx.append(f"{it['vs_vwap20']:+.1f}% vs 20-day VWAP")
        if it.get("vs_200dma") is not None:
            ctx.append(f"{it['vs_200dma']:+.1f}% vs 200-day")
        if it.get("volume_verdict"):
            ctx.append(f"volume read {it['volume_verdict']}")
        if ctx:
            p.append(f"<div class='note mut'>Context: {html.escape(' · '.join(ctx))}</div>")
        if it.get("earnings_context"):
            p.append(f"<div class='note mut'>Earnings: {html.escape(it['earnings_context'])}</div>")
        if it.get("events"):
            p.append("<div class='note'><span class='warn-t'>Event risk:</span> " + html.escape("; ".join(it["events"]))
                     + " <span class='mut'>— the backtest does not adjust for events, so outcomes around them are less predictable.</span></div>")
        p.append("</div>")

    p.append("<h2>All tracked tickers</h2><div class='card scroll'><table><tr><th>Ticker</th><th>Price</th><th>Pattern</th>"
             "<th>vs 20-day VWAP</th><th>vs 200-day</th><th>Volume read</th><th>Events in next 20 trading days</th></tr>")
    vc = {"Accumulation": "up", "Distribution": "dn", "Mixed": "mut"}
    for it in items:
        p.append(f"<tr><td><a href='{_finviz(it['ticker'])}' target='_blank' rel='noopener'><b>{it['ticker']}</b></a>{_ptag(it)}</td>"
                 f"<td>{it['price']:,.2f}</td><td style='text-align:left'>{html.escape(it['signal'])}</td>"
                 f"<td>{_pct(it.get('vs_vwap20'))}</td><td>{_pct(it.get('vs_200dma'))}</td>"
                 f"<td class='{vc.get(it.get('volume_verdict'), 'mut')}'>{it.get('volume_verdict') or '—'}</td>"
                 f"<td style='text-align:left;white-space:normal'>{html.escape('; '.join(it['events'])) or '<span class=mut>—</span>'}</td></tr>")
    p.append("</table></div><div class='mut' style='font-size:12px;margin-top:12px'>Mechanical pattern rules and historical hit rates. "
             "Past patterns do not guarantee future results, and this is not a recommendation to buy or sell.</div>")
    return "".join(p)


def _credit_html(c: dict) -> str:
    tone = {"good": "up", "bad": "dn", "warn": "warn-t"}[c["tone"]]
    p = ["<h2>Credit turning-point monitor</h2><div class='two'><div class='card'>",
         f"<div class='posture {tone}'>{c['status']}</div><div class='mut'>High-yield bonds vs Treasuries (HYG/IEF) {c['ratio']:.4f} · "
         f"selloff low {c['low']:.4f} on {c['low_date']}</div><p class='note'>{html.escape(c['why'])}</p>",
         "<p class='note mut'>Why it matters: stocks rarely settle while lenders are still pulling back from risky borrowers. "
         "Historically this rule confirmed the turn rather than predicting it: credit bottomed the same week as the S&amp;P 500 in "
         "4 of 5 big declines since 2007, and the rule fired 1–3 weeks after the stock low. In 2022 it fired early and stocks fell "
         "further; in 2008 chips bottomed four months before credit.</p></div><div class='card scroll'>"
         "<table><tr><th>Credit gauge</th><th>5d</th><th>20d / 1m</th><th>Off 1y high</th></tr>"]
    for r in c["ratios"]:
        p.append(f"<tr><td>{html.escape(r['label'])} <span class='mut'>{r['pair']}</span></td><td>{_pct(r['d5'])}</td>"
                 f"<td>{_pct(r['d20'])}</td><td>{_pct(r['off_high_1y'])}</td></tr>")
    p.append("<tr class='grp'><td colspan='4'>AI lenders</td></tr>")
    for r in c["lenders"]:
        p.append(f"<tr><td><b>{r['ticker']}</b> <span class='mut' style='font-size:11px'>{html.escape(r['role'])}</span></td>"
                 f"<td>{_pct(r['d5'])}</td><td>{_pct(r['m1'])}</td><td>{_pct(r['off_high_1y'])}</td></tr>")
    if c.get("borrowers"):
        p.append("<tr class='grp'><td colspan='4'>AI borrowers (stocks)</td></tr>")
        for r in c["borrowers"]:
            p.append(f"<tr><td><b>{r['ticker']}</b></td><td class='mut'>1w {_pct(r['w1'])}</td>"
                     f"<td>{_pct(r['m1'])}</td><td>{_pct(r['off_high'])}</td></tr>")
    p.append("</table><div class='mut' style='font-size:12px;margin-top:6px'>Lender and borrower rows use stock prices as a stand-in "
             "for their credit. Direct bond yields (e.g. CoreWeave, Oracle) appear in the headlines below.</div></div></div>")
    if c.get("spark_dates"):
        n = len(c["spark"])
        p.append(_line_chart("lc-credit", "High-yield bonds vs Treasuries (HYG/IEF), last 6 months", c["spark_dates"], [
            {"name": "HYG/IEF", "values": c["spark"], "var": "--s1"},
            {"name": "20-day avg", "values": c["spark_ma"], "var": "--s4"},
            {"name": "Stabilizing above", "values": [c["trigger"]] * n, "var": "--s-fcf"},
            {"name": "Selloff low", "values": [c["low"]] * n, "var": "--s-smh"},
        ], unit="ratio"))
    p.append("<details class='card' style='margin-top:12px'><summary><b>History: credit vs stock bottoms since 2007</b></summary>"
             "<div class='scroll'><table><tr><th>Index</th><th>Stock bottom</th><th>Credit low</th><th>Credit stabilized</th>"
             "<th>Rise already missed</th><th>Next 60 days</th></tr>")
    for row in c["history"]:
        p.append("<tr>" + "".join(f"<td>{html.escape(x)}</td>" for x in row) + "</tr>")
    p.append("</table></div></details>")
    if c.get("headlines"):
        p.append("<div class='card' style='margin-top:12px'><b>AI debt &amp; credit headlines</b><ul>")
        for n in c["headlines"]:
            p.append(f"<li><a href='{html.escape(n['link'])}' target='_blank'>{html.escape(n['title'])}</a> "
                     f"<span class='mut'>{html.escape(n['source'])} · {n['published']}</span></li>")
        p.append("</ul></div>")
    return "".join(p)


def _market_tab(snap: dict) -> str:
    m, reg = snap["market"], snap["market"]["regime"]
    v, t, b, r, mac = m["vol"], m["trend"], m["breadth"], m["rotation"], m["macro"]
    p = []
    if snap.get("changes"):
        p.append(_changes_html(snap["changes"]))
    if snap.get("credit"):
        p.append(_credit_html(snap["credit"]))

    p.append("<h2>Market regime</h2><div class='two'><div class='card'>")
    p.append(f"<div class='posture {reg['posture'].split()[0]}'>{reg['posture']}</div><div class='mut'>Rule score {reg['score']:+d}</div><ul>")
    for s in reg["signals"]:
        cls = "up" if s["points"] > 0 else "dn" if s["points"] < 0 else "mut"
        p.append(f"<li><span class='{cls}'>{s['points']:+d}</span> {html.escape(s['why'])}</li>")
    p.append("</ul></div><div class='grid'>")
    kpis = [("VIX", _n(v["vix"]), f"1w {_n(v['vix_1w_chg'], '{:+.0f}', '%')} · {_n(v['vix_pctile_1y'], '{:.0f}')}th pctile"),
            ("VIX / VIX3M", _n(v["term_ratio"], "{:.2f}"), ">1.00 = backwardation"),
            ("VVIX", _n(v["vvix"], "{:.0f}"), "vol of vol"), ("MOVE", _n(v["move"], "{:.0f}"), "bond vol"),
            ("% > 50 DMA", _n(b["pct_above_50dma"], "{:.0f}", "%"), f"{b['n']} large caps"),
            ("% > 200 DMA", _n(b["pct_above_200dma"], "{:.0f}", "%"), f"highs {b['near_52w_highs']} / lows {b['near_52w_lows']}"),
            ("US 10Y", _n(mac["us10y"], "{:.2f}", "%"), f"20d {_n(mac['us10y_20d_chg_bp'], '{:+.0f}', 'bp')}"),
            ("DXY", _n(mac["dxy"], "{:.1f}"), f"20d {_n(mac['dxy_20d'], '{:+.1f}', '%')}")]
    for l, val, sub in kpis:
        p.append(f"<div class='card kpi'><div class='l'>{l}</div><div class='v'>{val}</div><div class='l'>{sub}</div></div>")
    p.append("</div></div>")

    p.append("<h2>Trend, breadth &amp; rotation</h2><div class='two'><div class='card'><table>")
    for l, x in [("SPY vs 50 DMA", t["spy_vs_50dma"]), ("SPY vs 200 DMA", t["spy_vs_200dma"]), ("SPY 1m", t["spy_1m"]),
                 ("QQQ 1m", t["qqq_1m"]), ("IWM 1m", t["iwm_1m"]), ("SMH vs 200 DMA", t["smh_vs_200dma"])]:
        p.append(f"<tr><td>{l}</td><td>{_pct(x)}</td></tr>")
    p.append(f"<tr><td>SPY RSI(14)</td><td>{_n(t['spy_rsi'], '{:.0f}')}</td></tr><tr><td>SMH RSI(14)</td><td>{_n(t['smh_rsi'], '{:.0f}')}</td></tr>")
    p.append("</table></div><div class='card'><table><tr><th>Ratio (20d change)</th><th></th></tr>")
    for l, k in [("Equal vs cap weight (RSP/SPY)", "equal_vs_cap_weight_20d"), ("Small vs large (IWM/SPY)", "small_vs_large_20d"),
                 ("Semis vs market (SMH/SPY)", "semis_vs_spy_20d"), ("Space vs market (UFO/SPY)", "space_vs_spy_20d"),
                 ("Credit appetite (HYG/IEF)", "credit_hyg_vs_ief_20d")]:
        p.append(f"<tr><td>{l}</td><td>{_pct(r[k])}</td></tr>")
    sb, xb = m["semis_breadth"], m["space_breadth"]
    p.append(f"<tr><td>Semis basket % > 50 DMA</td><td>{_n(sb['pct_above_50dma'], '{:.0f}', '%')}</td></tr>")
    p.append(f"<tr><td>Space basket % > 50 DMA</td><td>{_n(xb['pct_above_50dma'], '{:.0f}', '%')}</td></tr></table></div></div>")
    p.append("<div class='card' style='margin-top:12px'><div class='mut' style='margin-bottom:6px'>Sector ETFs (1m / 1w)</div>")
    p.append(" ".join(f"<span class='flag'>{s['etf']} {_pct(s['1m'])} / {_pct(s['1w'])}</span>" for s in m["sectors"]))
    p.append("</div>")

    if m.get("sector_rotation"):
        p.append(_rotation_html(m["sector_rotation"]))

    p.append("<h2>Market headlines</h2><div class='card'><ul>")
    for n in snap["news"].get("_market", []):
        p.append(f"<li><a href='{html.escape(n['link'])}' target='_blank'>{html.escape(n['title'])}</a> <span class='mut'>{html.escape(n['source'])} · {n['published']}</span></li>")
    p.append("</ul></div>")
    return "".join(p)


def _holdings_tab(snap: dict) -> str:
    p = [_hold_changes_html(snap["changes"])] if snap.get("changes") else []
    p += ["<h2>Holdings</h2><div class='card scroll'><table><tr><th>Ticker</th><th>Price</th><th>1d</th><th>1w</th><th>1m</th><th>3m</th><th>YTD</th>"
         "<th>vs 50D</th><th>vs 200D</th><th>RSI</th><th>ATR%</th><th>Off high</th><th>RS vs SPY 1m</th><th>Volume read</th><th>Next ER</th></tr>"]
    vc = {"Accumulation": "up", "Distribution": "dn", "Mixed": "mut"}
    for h in snap["holdings"]:
        er = h["earnings"]
        erc = f"{er.get('next_date', '—')}" + (f" <span class='mut'>({er['days_until']}d)</span>" if er.get("days_until") is not None else "")
        vr = (h.get("volume") or {}).get("verdict")
        p.append(f"<tr><td><a href='#h-{h['ticker']}'><b>{h['ticker']}</b></a>{_ptag(h)}</td><td>{h['price']:.2f}</td><td>{_pct(h['chg_1d'])}</td><td>{_pct(h['chg_1w'])}</td>"
                 f"<td>{_pct(h['chg_1m'])}</td><td>{_pct(h['chg_3m'])}</td><td>{_pct(h['chg_ytd'])}</td><td>{_pct(h['vs_50dma'])}</td>"
                 f"<td>{_pct(h['vs_200dma'])}</td><td>{_n(h['rsi14'], '{:.0f}')}</td><td>{_n(h['atr_pct'])}</td>"
                 f"<td>{_pct(h['drawdown_from_52w_high'])}</td><td>{_pct(h['rs_vs_spy_1m'])}</td>"
                 f"<td class='{vc.get(vr, 'mut')}'>{vr or '—'}</td><td>{erc}</td></tr>")
    p.append("</table></div>")
    ps = snap["portfolio"]
    p.append(f"<div class='card' style='margin-top:12px'>Theme exposure: {', '.join(f'{k} {v:.0f}%' for k, v in ps['theme_exposure_pct'].items())}"
             f"{' <span class=mut>(equal weights assumed — add shares in config.yaml)</span>' if ps['weights_assumed_equal'] else ''}"
             f" · Avg pairwise correlation (3m) <b>{ps['avg_pairwise_corr_3m']:.2f}</b> · Beta vs SPY <b>{ps['beta_vs_spy_3m']:.2f}</b>"
             f" · Portfolio realized vol (20d) <b>{ps['port_rvol_20d']:.0f}%</b></div>")

    p.append(_volume_html(snap["holdings"]))

    p.append("<h2>Holding detail: flags, earnings, news</h2>")
    for h in snap["holdings"]:
        tk = h["ticker"]
        p.append(f"<div class='card hold' id='h-{tk}'><h3>{tk}{_ptag(h)} <span class='mut'>· {html.escape(h['name'])} · {html.escape(h['theme'])}</span></h3>")
        p.append("".join(f"<span class='flag {f['level']}'>{html.escape(f['text'])}</span>" for f in h["flags"]) or "<span class='mut'>No flags</span>")
        er = h["earnings"]
        if er.get("history"):
            hist = ", ".join(f"{x['date']}: {_n(x['surprise_pct'], '{:+.1f}', '%')}" for x in er["history"])
            p.append(f"<div style='margin-top:6px'><b>Earnings</b> next {er.get('next_date', '—')} · EPS est {er.get('eps_est', '—')}"
                     f" · beats {er.get('beats_last4', '—')}/4 · surprises: {hist}</div>")
        news = snap["news"].get(tk, [])
        if news:
            p.append("<div><b>News</b><ul>")
            for n in news:
                p.append(f"<li><a href='{html.escape(n['link'])}' target='_blank'>{html.escape(n['title'])}</a> <span class='mut'>{html.escape(n['source'])} · {n['published']}</span></li>")
            p.append("</ul></div>")
        p.append("</div>")
    return "".join(p)


def _earnings_tab(snap: dict) -> str:
    p = []
    if snap.get("recent_earnings"):
        p.append(_recent_html(snap["recent_earnings"]))
    else:
        p.append("<h2>Just reported</h2><div class='card mut'>No holding or tracked bellwether reported in the last 7 days.</div>")
    if snap.get("earnings_calendar"):
        p.append(_calendar_html(snap["earnings_calendar"]))
    return "".join(p)


def _power_html(pw: dict) -> str:
    def heads(items, empty):
        if not items:
            return f"<li class='mut'>{empty}</li>"
        return "".join(f"<li><a href='{html.escape(n['link'])}' target='_blank'>{html.escape(n['title'])}</a> "
                       f"<span class='mut'>{html.escape(n['source'])} · {n['published'][:10]}</span></li>" for n in items[:6])
    n = pw.get("pushback_count", 0)
    lvl = "dn" if n >= 8 else "warn-t" if n >= 3 else "mut"
    p = ["<h2>Power &amp; permitting</h2><div class='two'><div class='card'>",
         f"<div class='posture {lvl}'>{n} pushback headline{'s' if n != 1 else ''}</div>"
         "<div class='mut'>Data-center moratoriums, lawsuits and zoning fights in the news, last 14 days</div>",
         "<p class='note'>Local pushback and power shortages slow how fast data centers get built, even when the money is there. "
         "That mainly shifts the <i>timing</i> of AI chip demand rather than cancelling it. Companies that supply power "
         "directly (on-site fuel cells, nuclear, gas turbines) tend to benefit from the same shortage.</p>"
         "<p class='note mut'>The headline count is a rough gauge of how much pushback is in the news, not a measured "
         "indicator; 3+ is shaded amber and 8+ red.</p></div>"]
    p.append("<div class='card scroll'><table><tr><th>Power stock</th><th>Price</th><th>1d</th><th>1w</th><th>1m</th>"
             "<th>vs SPY 20d</th><th>Off high</th></tr>")
    for r in pw.get("rows", []):
        p.append(f"<tr><td><a href='{_finviz(r['ticker'])}' target='_blank' rel='noopener'><b>{r['ticker']}</b></a>"
                 f"<div class='mut' style='font-size:11px'>{html.escape(r['role'])}</div></td><td>{r['price']:,.2f}</td>"
                 f"<td>{_pct(r['d1'])}</td><td>{_pct(r['w1'])}</td><td>{_pct(r['m1'])}</td>"
                 f"<td>{_pct(r['vs_spy_20d'])}</td><td>{_pct(r['off_high'])}</td></tr>")
    if pw.get("rows"):
        p.append(f"<tr><td><b>Basket</b></td><td></td><td></td><td>{_pct(pw['basket_w1'])}</td><td>{_pct(pw['basket_m1'])}</td>"
                 f"<td>{_pct(pw['basket_vs_spy_20d'])}</td><td></td></tr>")
    p.append("</table></div></div>")
    p.append("<div class='two' style='margin-top:12px'>"
             f"<div class='card'><b>Local pushback</b><ul>{heads(pw.get('pushback'), 'No pushback headlines found.')}</ul></div>"
             f"<div class='card'><b>Power supply</b><ul>{heads(pw.get('power'), 'No power-supply headlines found.')}</ul></div></div>")
    return "".join(p)


def _ai_tab(snap: dict) -> str:
    p = []
    if snap.get("ai_financing"):
        p.append("<div class='cadence'>Updates daily (prices &amp; volume)</div>")
        p.append(_financing_html(snap["ai_financing"]))
    if snap.get("power"):
        p.append("<div class='cadence'>Updates daily (prices &amp; news)</div>")
        p.append(_power_html(snap["power"]))
    if snap.get("capex"):
        c = snap["capex"]
        p.append(f"<div class='cadence'>Updates quarterly as each company reports · latest complete quarter {c['latest_quarter']}</div>")
        p.append(_capex_html(c))
    return "".join(p) or "<div class='card mut'>No AI-cycle data in this run.</div>"


TAB_SCRIPT = """<script>
(function(){
  var tabs=[].slice.call(document.querySelectorAll('[role=tab]'));
  function show(id, focus){
    tabs.forEach(function(t){
      var on=t.dataset.tab===id; t.setAttribute('aria-selected',on); t.tabIndex=on?0:-1;
      document.getElementById('panel-'+t.dataset.tab).hidden=!on; if(on&&focus) t.focus();
    });
    try{ localStorage.setItem('brief-tab-v2', id); }catch(e){}
    if(history.replaceState) history.replaceState(null,'','#'+id);
  }
  tabs.forEach(function(t,i){
    t.addEventListener('click',function(){ show(t.dataset.tab); window.scrollTo(0,0); });
    t.addEventListener('keydown',function(e){
      var k=e.key, j=k==='ArrowRight'?i+1:k==='ArrowLeft'?i-1:k==='Home'?0:k==='End'?tabs.length-1:null;
      if(j===null) return; e.preventDefault(); j=(j+tabs.length)%tabs.length; show(tabs[j].dataset.tab,true);
    });
  });
  // links like #h-MU jump to the holdings tab first
  document.addEventListener('click',function(e){
    var a=e.target.closest('a[href^="#h-"]'); if(!a) return;
    e.preventDefault(); show('holdings'); var el=document.getElementById(a.getAttribute('href').slice(1)); if(el) el.scrollIntoView({block:'start'});
  });
  var want=(location.hash||'').slice(1), saved=null;
  try{ saved=localStorage.getItem('brief-tab-v2'); }catch(e){}
  var ids=tabs.map(function(t){return t.dataset.tab;});
  show(ids.indexOf(want)>=0?want:(ids.indexOf(saved)>=0?saved:ids[0]));
})();
</script>"""


def _summary_strip(snap: dict) -> str:
    m = snap["market"]
    reg, v = m["regime"], m["vol"]
    smh = next((h for h in snap["holdings"] if h["ticker"] == "SMH"), None)
    items = [f"<span class='posture-sm {reg['posture'].split()[0]}'>{reg['posture']}</span>",
             f"VIX <b>{_n(v['vix'])}</b>", f"VIX/VIX3M <b>{_n(v['term_ratio'], '{:.2f}')}</b>"]
    if smh:
        items.append(f"SMH <b>{smh['price']:.2f}</b> {_pct(smh['chg_1d'])}")
    if snap.get("ai_financing"):
        items.append(f"AI financing stress <b>{snap['ai_financing']['level']}</b>")
    if snap.get("credit"):
        ct = {"good": "up", "bad": "dn", "warn": "warn-t"}[snap["credit"]["tone"]]
        items.append(f"Credit <b class='{ct}'>{snap['credit']['status']}</b>")
    soon = [c for c in snap.get("earnings_calendar") or [] if c["days_until"] <= 14]
    if soon:
        items.append("Next earnings: " + ", ".join(f"<b>{c['ticker']}</b> {c['date'][5:]}" for c in soon[:3]))
    return "<div class='strip'>" + "<span class='sep'>·</span>".join(items) + "</div>"


def render_html(snap: dict) -> str:
    recent = snap.get("recent_earnings") or []
    tabs = [
        ("summary", "Summary", _summary_tab(snap), ""),
        ("signals", "Signals", _signals_tab(snap), (lambda n: f"<span class='badge'>{n}</span>" if n else "")(
            sum(1 for i in (snap.get("signals") or {}).get("items", []) if i["signal"] != "No wedge"))),
        ("market", "Market", _market_tab(snap), ""),
        ("holdings", "My holdings", _holdings_tab(snap), ""),
        ("earnings", "Earnings", _earnings_tab(snap), f"<span class='badge'>{len(recent)} new</span>" if recent else ""),
        ("ai", "AI cycle", _ai_tab(snap), ""),
    ]
    p = [f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>Portfolio Market Brief</title><style>{CSS}</style></head><body><main>",
         f"<h1>Portfolio Market Brief</h1><div class='mut'>"
         + (f"Market data as of <b>{snap['as_of']}</b> " + ("<span class='flag warn'>intraday — market still open</span>" if snap.get("market_open") else "close") + " · "
            if snap.get("as_of") else "")
         + f"generated {snap['generated']} · data: Yahoo Finance, company reports, Google News</div>"
         + _data_check_html(snap.get("data_check") or {}),
         _summary_strip(snap),
         "<nav class='tabs' role='tablist' aria-label='Report sections'>"]
    for tid, label, _, badge in tabs:
        p.append(f"<button role='tab' id='tab-{tid}' data-tab='{tid}' aria-controls='panel-{tid}' aria-selected='false' tabindex='-1'>{label}{badge}</button>")
    p.append("</nav>")
    for tid, _, body, _ in tabs:
        p.append(f"<section role='tabpanel' id='panel-{tid}' aria-labelledby='tab-{tid}' hidden>{body}</section>")
    p.append("<p class='mut'>Informational tool output, not personalized financial advice.</p></main>" + LC_SCRIPT + TAB_SCRIPT + "</body></html>")
    return "\n".join(p)
