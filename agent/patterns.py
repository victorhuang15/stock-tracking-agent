"""Wedge pattern detection (rising / falling) with volume, VWAP and trend context.

Rules follow the standard definition (e.g. Investopedia, "Wedge"): two converging trend lines through
swing highs and swing lows that slope the same way, volume that tends to decline while the pattern forms,
and a breakout through one line.
  - Falling wedge (both lines down, upper falling faster) -> close above the upper line = bullish (buy) setup
  - Rising wedge (both lines up, lower rising faster)     -> close below the lower line = bearish (sell) setup

Everything is causal: a swing point only counts once K bars have passed after it, so the same code can be
backtested without look-ahead (see backtest_wedges.py), and the live read uses exactly the same rules.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

K = 3                      # bars on each side that make a swing high/low
WINDOWS = (20, 30, 40, 60)  # formation lengths tried, in trading days
MIN_SLOPE = 0.0004          # per-bar slope as a fraction of price (~1% per 25 bars) — flatter = not a wedge
MAX_END_WIDTH = 0.65        # width at the end must be <= 65% of the width at the start (converging)
MIN_INSIDE = 0.90           # share of closes inside the lines during formation
TOL = 0.015                 # 1.5% tolerance when testing "inside the lines"


def _pivots(h: np.ndarray, l: np.ndarray, k: int = K) -> tuple[np.ndarray, np.ndarray]:
    n = len(h)
    ph, pl = np.zeros(n, bool), np.zeros(n, bool)
    for i in range(k, n - k):
        hw, lw = h[i - k:i + k + 1], l[i - k:i + k + 1]
        ph[i] = h[i] == hw.max()
        pl[i] = l[i] == lw.min()
    return ph, pl


def _fit(x: np.ndarray, y: np.ndarray):
    if len(x) < 2 or x.max() == x.min():
        return None
    a, b = np.polyfit(x, y, 1)
    return a, b  # y = a*x + b


def wedge_at(o, h, l, c, ph, pl, t: int, w: int) -> dict | None:
    """Wedge formed over bars [t-w, t-1] (pivots confirmed by t-1). Returns lines and type, or None."""
    s, e = t - w, t - 1
    if s < 0:
        return None
    last_ok = e - K  # a pivot at i is only known K bars later
    hi = np.where(ph[s:last_ok + 1])[0] + s
    lo = np.where(pl[s:last_ok + 1])[0] + s
    if len(hi) < 2 or len(lo) < 2 or len(hi) + len(lo) < 5:
        return None
    up, dn = _fit(hi.astype(float), h[hi]), _fit(lo.astype(float), l[lo])
    if not up or not dn:
        return None
    su, bu = up
    sl, bl = dn
    px = c[s:e + 1].mean()
    w0, w1 = (su * s + bu) - (sl * s + bl), (su * e + bu) - (sl * e + bl)
    if w0 <= 0 or w1 <= 0 or w1 > MAX_END_WIDTH * w0:
        return None
    if su > 0 and sl > 0 and sl > su and su / px >= MIN_SLOPE:
        kind = "rising"
    elif su < 0 and sl < 0 and su < sl and -sl / px >= MIN_SLOPE:
        kind = "falling"
    else:
        return None
    xs = np.arange(s, e + 1)
    upper, lower = su * xs + bu, sl * xs + bl
    inside = np.mean((c[s:e + 1] <= upper * (1 + TOL)) & (c[s:e + 1] >= lower * (1 - TOL)))
    if inside < MIN_INSIDE:
        return None
    return {"kind": kind, "start": s, "end": e, "w": w, "su": su, "bu": bu, "sl": sl, "bl": bl,
            "height": w0, "inside": float(inside), "touches": int(len(hi) + len(lo))}


def upper_at(wd, x):
    return wd["su"] * x + wd["bu"]


def lower_at(wd, x):
    return wd["sl"] * x + wd["bl"]


def breakout_at(o, h, l, c, ph, pl, t: int) -> dict | None:
    """Did bar t close through a wedge line (first close beyond it)?"""
    best = None
    for w in WINDOWS:
        wd = wedge_at(o, h, l, c, ph, pl, t, w)
        if not wd:
            continue
        if wd["kind"] == "falling" and c[t] > upper_at(wd, t) and c[t - 1] <= upper_at(wd, t - 1):
            sig = "buy"
        elif wd["kind"] == "rising" and c[t] < lower_at(wd, t) and c[t - 1] >= lower_at(wd, t - 1):
            sig = "sell"
        else:
            continue
        if best is None or wd["inside"] > best["inside"]:
            best = wd | {"signal": sig, "t": t}
    return best


def features(o, h, l, c, v, t: int, wd: dict, spy_c: np.ndarray | None) -> dict:
    """Context at the breakout bar, each oriented so True = supports the signal direction."""
    buy = wd["signal"] == "buy"
    s, e = wd["start"], wd["end"]
    avg50 = v[max(0, t - 50):t].mean() if t > 5 else np.nan
    rvol = v[t] / avg50 if avg50 else np.nan
    x = np.arange(s, e + 1)
    lv = np.log(np.maximum(v[s:e + 1], 1))
    vol_slope = np.polyfit(x, lv, 1)[0] if len(x) > 2 else 0.0
    tp = (h + l + c) / 3
    lo20 = max(0, t - 19)
    vwap20 = (tp[lo20:t + 1] * v[lo20:t + 1]).sum() / max(v[lo20:t + 1].sum(), 1)
    ma200 = c[max(0, t - 199):t + 1].mean() if t >= 199 else np.nan
    spy_ok = None
    if spy_c is not None and t < len(spy_c) and t >= 199 and not np.isnan(spy_c[t]):
        spy_ma = np.nanmean(spy_c[t - 199:t + 1])
        spy_ok = (spy_c[t] > spy_ma) if buy else (spy_c[t] < spy_ma)
    f = {
        "rvol": float(rvol),
        "vol_confirm": bool(rvol >= 1.5),
        "vol_declined": bool(vol_slope < 0),
        "vwap_aligned": bool(c[t] > vwap20) if buy else bool(c[t] < vwap20),
        "trend_aligned": (bool(c[t] > ma200) if buy else bool(c[t] < ma200)) if not np.isnan(ma200) else None,
        "market_aligned": None if spy_ok is None else bool(spy_ok),
        "vwap20": float(vwap20), "ma200": None if np.isnan(ma200) else float(ma200),
    }
    f["score"] = sum(bool(f[k]) for k in ("vol_confirm", "vol_declined", "vwap_aligned", "trend_aligned", "market_aligned"))
    return f


def arrays(ohlc: pd.DataFrame, t: str):
    df = pd.DataFrame({k: ohlc[k][t] for k in ("Open", "High", "Low", "Close", "Volume")}).dropna()
    return df.index, *(df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close", "Volume"))


def live(ohlc: pd.DataFrame, t: str, spy: pd.Series | None, recent: int = 5) -> dict:
    """Current wedge state for one ticker: recent breakout, forming pattern, or none."""
    idx, o, h, l, c, v = arrays(ohlc, t)
    if len(c) < 80:
        return {"state": "none"}
    ph, pl = _pivots(h, l)
    spy_c = spy.reindex(idx).ffill().to_numpy(float) if spy is not None else None
    T = len(c) - 1
    # 1) breakout in the last `recent` sessions
    for tb in range(T, T - recent, -1):
        b = breakout_at(o, h, l, c, ph, pl, tb)
        if not b:
            continue
        f = features(o, h, l, c, v, tb, b, spy_c)
        line_now = upper_at(b, T) if b["signal"] == "buy" else lower_at(b, T)
        holding = c[T] > line_now if b["signal"] == "buy" else c[T] < line_now
        brk_px = c[tb]
        target = brk_px + b["height"] if b["signal"] == "buy" else brk_px - b["height"]
        stop = lower_at(b, T) if b["signal"] == "buy" else upper_at(b, T)
        return {"state": "breakout" if holding else "failed", "signal": b["signal"], "kind": b["kind"],
                "date": idx[tb].date().isoformat(), "days_ago": int(T - tb), "window": b["w"],
                "touches": b["touches"], "breakout_price": float(brk_px), "price": float(c[T]),
                "line_now": float(line_now), "target": float(target), "stop": float(stop),
                "height_pct": float(b["height"] / brk_px * 100), **f}
    # 2) wedge still forming (as if tomorrow were the breakout bar)
    best = None
    for w in WINDOWS:
        wd = wedge_at(o, h, l, c, ph, pl, T + 1, w)
        # still forming = today's close is inside the lines (a close beyond a line is a breakout, not "forming")
        if wd and lower_at(wd, T) <= c[T] <= upper_at(wd, T):
            if best is None or wd["inside"] > best["inside"]:
                best = wd
    if best:
        x = np.arange(best["start"], best["end"] + 1)
        vol_slope = np.polyfit(x, np.log(np.maximum(v[best["start"]:best["end"] + 1], 1)), 1)[0]
        return {"state": "forming", "kind": best["kind"], "window": best["w"], "touches": best["touches"],
                "price": float(c[T]), "upper_next": float(upper_at(best, T + 1)), "lower_next": float(lower_at(best, T + 1)),
                "vol_declined": bool(vol_slope < 0), "height_pct": float(best["height"] / c[T] * 100),
                "start_date": idx[best["start"]].date().isoformat()}
    return {"state": "none", "price": float(c[T])}
