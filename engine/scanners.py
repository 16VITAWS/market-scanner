"""
MARKET SCANNERS (end-of-day, free data). Pure functions: daily OHLCV frames in -> scanner lists out. No network.

Every rule is evaluated on the SAME frames for today's list and for its own history, so each scanner carries an honest
track record: how often the signal was followed by a 5-session move in its direction, with a 95% Wilson interval and the
number of cases. Limits written into the output: current stock list (survivorship bias), close-to-close, before costs
and slippage, signals overlap in time. Where there are too few cases the screen says so instead of showing a number.

Rules (all use only data up to and including the signal day):
  unusual_volume   relative volume (today / mean of previous 20) >= 2
  gap_up/gap_down  open vs previous close >= 2% (or >= 1% and >= 1x ATR14)
  breakout/breakdown  close beyond the previous 20-session high/low, relative volume >= 1
  new_high/new_low close beyond the previous 250-session (at least 120) high/low
  rsi_oversold/rsi_overbought  RSI14 crosses back above 30 / below 70
  trend_strong     ADX14 >= 25 with price above the 50-day average and +DI > -DI
  atr_expansion    ATR14 as % of price >= 1.5x its own 120-session median
  ma50_up/ma50_down  close crosses the 50-day average
  hammer/engulf_bull/engulf_bear  candle rules (written in DEFS)
"""
import math
import numpy as np
import pandas as pd
from . import indicators as I

DEFS = {
    "unusual_volume": ("Unusual volume", 0, "Relative volume (today / average of the previous 20 sessions) of 2 or more."),
    "gap_up": ("Gap up", 1, "Open at least 2% above the previous close (or at least 1% and at least 1x the 14-day ATR)."),
    "gap_down": ("Gap down", -1, "Open at least 2% below the previous close (or at least 1% and at least 1x the 14-day ATR)."),
    "breakout": ("Breakout (20-day)", 1, "Close above the highest high of the previous 20 sessions, relative volume 1 or more."),
    "breakdown": ("Breakdown (20-day)", -1, "Close below the lowest low of the previous 20 sessions, relative volume 1 or more."),
    "new_high": ("New 52-week high", 1, "Close above the highest high of the previous 250 sessions (at least 120 available)."),
    "new_low": ("New 52-week low", -1, "Close below the lowest low of the previous 250 sessions (at least 120 available)."),
    "rsi_oversold": ("RSI back above 30", 1, "RSI(14) was below 30 yesterday and is above 30 today."),
    "rsi_overbought": ("RSI back below 70", -1, "RSI(14) was above 70 yesterday and is below 70 today."),
    "trend_strong": ("Strong uptrend (ADX)", 1, "ADX(14) of 25 or more, close above the 50-day average, +DI above -DI."),
    "atr_expansion": ("Volatility expansion", 0, "ATR(14) as % of price at least 1.5x its 120-session median. Direction-neutral."),
    "ma50_up": ("Crossed above 50-day", 1, "Close crossed above the 50-day average today."),
    "ma50_down": ("Crossed below 50-day", -1, "Close crossed below the 50-day average today."),
    "hammer": ("Hammer candle", 1, "Body at most 35% of the range, lower wick at least 2x the body, upper wick at most the body, after a 5-session decline."),
    "engulf_bull": ("Bullish engulfing", 1, "Red candle followed by a green candle whose body covers the whole previous body."),
    "engulf_bear": ("Bearish engulfing", -1, "Green candle followed by a red candle whose body covers the whole previous body."),
}
LIMITS = ["Daily data only: sub-minute spikes are not seen.",
          "Track record uses today's stock list (stocks that dropped out are missing: survivorship bias), close-to-close, before brokerage, taxes and slippage.",
          "Repeated signals on the same stock overlap in time, so the real confidence is lower than the interval shown.",
          "Past hit-rates describe the last year only and can fail to repeat. A signal is a prompt to look, not advice."]
MIN_CASES = 30
HOLD = 5


def _f(x, nd=2):
    try:
        v = float(x)
        return None if (math.isnan(v) or math.isinf(v)) else round(v, nd)
    except Exception:
        return None


def wilson(k, n, z=1.96):
    if n <= 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def signals(df):
    """DataFrame of boolean signal columns + helper columns, aligned to df. Needs >= 60 rows."""
    o, h, l, c, v = (df["Open"].astype(float), df["High"].astype(float), df["Low"].astype(float), df["Close"].astype(float), df["Volume"].astype(float).fillna(0))
    prev = c.shift()
    avgv = v.shift().rolling(20).mean()
    rel = v / avgv.replace(0, np.nan)
    atr = I.atr(df, 14)
    atr_prev = atr.shift()
    gap = (o - prev) / prev * 100
    hi20, lo20 = h.shift().rolling(20).max(), l.shift().rolling(20).min()
    hi250, lo250 = h.shift().rolling(250, min_periods=120).max(), l.shift().rolling(250, min_periods=120).min()
    rsi = I.rsi(c, 14)
    ad = I.adx(df, 14)
    sma50 = c.rolling(50).mean()
    atrp = atr / c * 100
    body, rng = (c - o).abs(), (h - l)
    lowick, upwick = np.minimum(o, c) - l, h - np.maximum(o, c)
    s = pd.DataFrame(index=df.index)
    s["unusual_volume"] = rel >= 2
    big = (gap.abs() >= 2) | ((gap.abs() >= 1) & ((o - prev).abs() >= atr_prev))
    s["gap_up"] = big & (gap > 0)
    s["gap_down"] = big & (gap < 0)
    s["breakout"] = (c > hi20) & (rel >= 1)
    s["breakdown"] = (c < lo20) & (rel >= 1)
    s["new_high"] = c > hi250
    s["new_low"] = c < lo250
    s["rsi_oversold"] = (rsi.shift() < 30) & (rsi >= 30)
    s["rsi_overbought"] = (rsi.shift() > 70) & (rsi <= 70)
    s["trend_strong"] = (ad["adx"] >= 25) & (c > sma50) & (ad["pdi"] > ad["mdi"])
    s["atr_expansion"] = atrp >= 1.5 * atrp.rolling(120, min_periods=60).median()
    s["ma50_up"] = (c > sma50) & (prev <= sma50.shift())
    s["ma50_down"] = (c < sma50) & (prev >= sma50.shift())
    s["hammer"] = (rng > 0) & (body <= 0.35 * rng) & (lowick >= 2 * body) & (upwick <= body.where(body > 0, rng * 0.1)) & (c < c.shift(5))
    s["engulf_bull"] = (c.shift() < o.shift()) & (c > o) & (c >= o.shift()) & (o <= c.shift())
    s["engulf_bear"] = (c.shift() > o.shift()) & (c < o) & (c <= o.shift()) & (o >= c.shift())
    s = s.fillna(False).astype(bool)
    s["_rel"], s["_gap"], s["_rsi"], s["_atrp"], s["_adx"] = rel, gap, rsi, atrp, ad["adx"]
    s["_fwd"] = c.shift(-HOLD) / c - 1
    return s, atr


def build(frames, names=None, sector_of=None, min_value_cr=5.0, top=25, as_of=None):
    names, sector_of = names or {}, sector_of or {}
    per = {k: [] for k in DEFS}
    stats_k = {k: 0 for k in DEFS}
    stats_n = {k: 0 for k in DEFS}
    stats_sum = {k: 0.0 for k in DEFS}
    adv = dec = unch = hi = lo = 0
    used, skipped = 0, 0
    movers = []
    for sym, df in frames.items():
        if df is None or len(df) < 60:
            skipped += 1
            continue
        try:
            s, atr = signals(df)
        except Exception:
            skipped += 1
            continue
        c, v = df["Close"].astype(float), df["Volume"].astype(float).fillna(0)
        last = float(c.iloc[-1])
        val_cr = float((c * v).tail(20).mean()) / 1e7
        if last <= 0 or val_cr < min_value_cr:
            skipped += 1
            continue
        used += 1
        chg = (last / float(c.iloc[-2]) - 1) * 100
        adv, dec = adv + (chg > 0), dec + (chg < 0)
        unch += chg == 0
        a = float(atr.iloc[-1]) if not math.isnan(atr.iloc[-1]) else None
        row0 = {"symbol": sym, "name": names.get(sym, sym), "sector": sector_of.get(sym), "close": _f(last), "chg": _f(chg), "relvol": _f(s["_rel"].iloc[-1]),
                "rsi": _f(s["_rsi"].iloc[-1], 0), "atr_pct": _f(s["_atrp"].iloc[-1]), "gap": _f(s["_gap"].iloc[-1]), "value_cr": _f(val_cr, 1)}
        movers.append(row0)
        hi += bool(s["new_high"].iloc[-1])
        lo += bool(s["new_low"].iloc[-1])
        fwd_ok = s["_fwd"].notna()
        for k, (_n, d, _t) in DEFS.items():
            col = s[k]
            m = col & fwd_ok
            if m.any():
                f = s.loc[m, "_fwd"]
                win = (f > 0) if d >= 0 else (f < 0)
                if d == 0:                       # neutral rule: judge on size of move, not direction
                    win = f.abs() > 0
                stats_k[k] += int(win.sum())
                stats_n[k] += int(m.sum())
                stats_sum[k] += float((f * (1 if d >= 0 else -1)).sum()) if d != 0 else float(f.abs().sum())
            if bool(col.iloc[-1]):
                d_ = d if d != 0 else (1 if chg >= 0 else -1)
                stop = last - 1.5 * a if (a and d_ > 0) else (last + 1.5 * a if a else None)
                risk = abs(last - stop) if stop else None
                plan = None
                if stop and risk and risk > 0:
                    plan = {"side": "BUY" if d_ > 0 else "SELL", "entry": _f(last), "stop": _f(stop), "risk_per_share": _f(risk),
                            "target_1_2": _f(last + 2 * risk * d_), "target_1_3": _f(last + 3 * risk * d_)}
                per[k].append({**row0, "plan": plan, "_rank": float(s["_rel"].iloc[-1]) if k in ("unusual_volume", "breakout", "breakdown") and not math.isnan(s["_rel"].iloc[-1])
                               else abs(chg) + (abs(row0["gap"] or 0) if k.startswith("gap") else 0)})
    out = []
    for k, (name, d, text) in DEFS.items():
        n, w = stats_n[k], stats_k[k]
        lo_, hi_ = wilson(w, n)
        rows = sorted(per[k], key=lambda r: -r["_rank"])
        for r in rows:
            r.pop("_rank", None)
        enough = n >= MIN_CASES
        if d == 0:
            tr = {"cases": n, "note": "Direction-neutral rule: no win rate is shown.", "avg_abs_move_5d_pct": _f(stats_sum[k] / n * 100) if enough else None}
        else:
            tr = {"cases": n, "win_rate": _f(w / n * 100, 1) if enough else None, "ci_low": _f(lo_ * 100, 1) if enough and lo_ is not None else None,
                  "ci_high": _f(hi_ * 100, 1) if enough and hi_ is not None else None, "avg_5d_move_in_direction_pct": _f(stats_sum[k] / n * 100) if enough else None,
                  "note": None if enough else f"Not enough past cases ({n}; at least {MIN_CASES} needed) - no win rate shown."}
        out.append({"id": k, "name": name, "direction": d, "definition": text, "count": len(rows), "track_record": tr, "rows": rows[:top]})
    movers.sort(key=lambda r: -(r["chg"] or 0))
    tot = adv + dec + unch
    breadth = {"advances": int(adv), "declines": int(dec), "unchanged": int(unch), "ad_ratio": _f(adv / dec) if dec else None,
               "pct_advancing": _f(adv / tot * 100, 1) if tot else None, "new_52w_highs": int(hi), "new_52w_lows": int(lo),
               "reading": None if not tot else ("broad buying" if adv / tot >= 0.65 else "broad selling" if adv / tot <= 0.35 else "mixed")}
    return {"available": used > 0, "as_of": as_of, "stocks_scanned": used, "stocks_skipped": skipped, "min_traded_value_cr": min_value_cr,
            "breadth": breadth, "gainers": movers[:top], "losers": movers[::-1][:top], "scanners": out,
            "limits": LIMITS, "hold_sessions": HOLD,
            "note": "Rule-based end-of-day scans on free data. Paper-trading research only; nothing here places an order."}
