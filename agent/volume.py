"""Volume-price indicators per ticker: who is in control — buyers (accumulation) or sellers (distribution)."""
from __future__ import annotations

import math

import pandas as pd


def _series(ohlc: pd.DataFrame, field: str, t: str) -> pd.Series:
    return ohlc[field][t].dropna()


def analyze(ohlc: pd.DataFrame, t: str) -> dict:
    try:
        h, l, c, v = (_series(ohlc, f, t) for f in ("High", "Low", "Close", "Volume"))
    except KeyError:
        return {}
    df = pd.concat({"h": h, "l": l, "c": c, "v": v}, axis=1).dropna()
    df = df[df["v"] > 0]
    if len(df) < 60:
        return {}
    h, l, c, v = df["h"], df["l"], df["c"], df["v"]
    chg = c.pct_change(fill_method=None)

    # Relative volume: today vs 50-day average
    avg50 = v.iloc[-51:-1].mean()
    rvol = float(v.iloc[-1] / avg50)

    # Up/down volume ratio (50d): volume on up days / volume on down days
    last50 = df.iloc[-50:]
    ch50 = chg.iloc[-50:]
    up_v, dn_v = last50["v"][ch50 > 0].sum(), last50["v"][ch50 < 0].sum()
    ud_ratio = float(up_v / dn_v) if dn_v else math.inf

    # On-Balance Volume and its trend/divergence vs price over 20 days
    obv = (v * chg.apply(lambda x: 1 if x > 0 else -1 if x < 0 else 0)).cumsum()
    obv_slope = float((obv.iloc[-1] - obv.iloc[-21]) / v.iloc[-21:].sum())  # normalized: -1..+1
    price_20d = float(c.iloc[-1] / c.iloc[-21] - 1) * 100
    if price_20d > 0 and obv_slope < -0.1:
        obv_div = "bearish"   # price up, volume flow down
    elif price_20d < 0 and obv_slope > 0.1:
        obv_div = "bullish"   # price down, volume flow up
    else:
        obv_div = None

    # Chaikin Money Flow (20)
    rng = (h - l).replace(0, float("nan"))
    mfm = ((c - l) - (h - c)) / rng
    cmf = float((mfm * v).iloc[-20:].sum() / v.iloc[-20:].sum())

    # Money Flow Index (14) — volume-weighted RSI
    tp = (h + l + c) / 3
    rmf = tp * v
    pos = rmf.where(tp > tp.shift(), 0).iloc[-14:].sum()
    neg = rmf.where(tp < tp.shift(), 0).iloc[-14:].sum()
    mfi = float(100 - 100 / (1 + pos / neg)) if neg else 100.0

    # 20-day VWAP and VWAP anchored at the 52-week high
    vwap20 = float((tp * v).iloc[-20:].sum() / v.iloc[-20:].sum())
    yr = df.iloc[-252:]
    hi_date = yr["c"].idxmax()
    seg = df.loc[hi_date:]
    tps = (seg["h"] + seg["l"] + seg["c"]) / 3
    avwap_high = float((tps * seg["v"]).sum() / seg["v"].sum())

    # Distribution / accumulation days (IBD-style) over last 25 sessions
    prev_v = v.shift()
    dist = int(((chg <= -0.002) & (v > prev_v)).iloc[-25:].sum())
    accu = int(((chg >= 0.002) & (v > prev_v)).iloc[-25:].sum())

    # Biggest-volume day of the last 20 sessions: was it up or down?
    big_day = v.iloc[-20:].idxmax()
    big_move = float(chg.loc[big_day] * 100)

    last = float(c.iloc[-1])
    score = 0
    score += 1 if ud_ratio > 1.2 else -1 if ud_ratio < 0.8 else 0
    score += 1 if cmf > 0.05 else -1 if cmf < -0.05 else 0
    score += 1 if obv_slope > 0.1 else -1 if obv_slope < -0.1 else 0
    score += 1 if accu - dist >= 3 else -1 if dist - accu >= 3 else 0
    score += 1 if last > vwap20 else -1
    verdict = "Accumulation" if score >= 2 else "Distribution" if score <= -2 else "Mixed"

    return {
        "rvol": rvol, "volume_last": float(v.iloc[-1]), "volume_avg50": float(avg50),
        "updown_vol_ratio_50d": ud_ratio, "obv_slope_20d": obv_slope, "obv_divergence": obv_div,
        "cmf20": cmf, "mfi14": mfi,
        "vwap20": vwap20, "vs_vwap20": (last / vwap20 - 1) * 100,
        "avwap_from_52w_high": avwap_high, "vs_avwap_high": (last / avwap_high - 1) * 100,
        "high_date": hi_date.date().isoformat(),
        "distribution_days_25": dist, "accumulation_days_25": accu,
        "biggest_vol_day": big_day.date().isoformat(), "biggest_vol_day_move": big_move,
        "score": score, "verdict": verdict,
        "obv_spark": [float(x) for x in obv.iloc[-60:]], "price_spark": [float(x) for x in c.iloc[-60:]],
    }


def flags(vol: dict, chg_1d: float) -> list[tuple[str, str]]:
    if not vol:
        return []
    f = []
    if vol["rvol"] >= 1.5 and chg_1d <= -2:
        f.append(("warn", f"High-volume selloff: {vol['rvol']:.1f}x normal volume on a {chg_1d:+.1f}% day"))
    elif vol["rvol"] >= 1.5 and chg_1d >= 2:
        f.append(("info", f"High-volume rally: {vol['rvol']:.1f}x normal volume on a {chg_1d:+.1f}% day"))
    if vol["distribution_days_25"] >= 5:
        f.append(("warn", f"{vol['distribution_days_25']} distribution days in 25 sessions — institutional selling"))
    if vol["obv_divergence"] == "bearish":
        f.append(("warn", "Bearish OBV divergence — price rising on weakening volume flow"))
    elif vol["obv_divergence"] == "bullish":
        f.append(("info", "Bullish OBV divergence — volume flow improving while price falls"))
    if vol["mfi14"] >= 80:
        f.append(("warn", f"Money Flow Index {vol['mfi14']:.0f} — overbought on volume"))
    elif vol["mfi14"] <= 20:
        f.append(("info", f"Money Flow Index {vol['mfi14']:.0f} — oversold on volume"))
    return f
