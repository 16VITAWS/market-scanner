"""
ALL SECTORS dashboard.  Pure functions: price/volume frames in -> sector statistics out. No network, no hard-coded stocks.

Definitions (also written into the output so the screen can show them):
  change %            last close vs previous close
  relative volume     last session volume / average volume of the 20 sessions BEFORE it
  bullish             close > 20-day average AND 20-day average > 50-day average
  bearish             close < 20-day average AND 20-day average < 50-day average
  volume expansion    relative volume >= 1.5
  low-volume contraction   relative volume <= 0.7 AND today's high-low range <= 80% of the 14-day average true range
  breakout            close above the highest high of the previous 20 sessions
  breakdown           close below the lowest low of the previous 20 sessions
  strongest / weakest the 5 best / worst by change % (20-day return shown beside it)
"""
import math
import numpy as np
import pandas as pd

DEFS = {
    "change_pct": "Last close vs previous close.",
    "relative_volume": "Last session volume divided by the average of the 20 sessions before it.",
    "bullish": "Close above the 20-day average and the 20-day average above the 50-day average.",
    "bearish": "Close below the 20-day average and the 20-day average below the 50-day average.",
    "volume_expansion": "Relative volume of 1.5 or more.",
    "low_volume_contraction": "Relative volume of 0.7 or less and today's range at most 80% of the 14-day average true range.",
    "breakout": "Close above the highest high of the previous 20 sessions.",
    "breakdown": "Close below the lowest low of the previous 20 sessions.",
    "strongest_weakest": "Top and bottom 5 by change %, with the 20-day return alongside.",
    "index_value": "Official index level when the data feed has it; otherwise not shown. The average of constituent changes is shown separately and is not an index.",
}


def _f(x, nd=2):
    try:
        v = float(x)
        return None if (math.isnan(v) or math.isinf(v)) else round(v, nd)
    except Exception:
        return None


def rsi14(c):
    d = c.diff()
    up, dn = d.clip(lower=0).rolling(14).mean(), (-d.clip(upper=0)).rolling(14).mean()
    r = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    return float(r.iloc[-1]) if len(r) and not math.isnan(r.iloc[-1]) else None


def stock_metrics(df):
    """One stock's metrics from its daily OHLCV frame, or None if there is not enough history."""
    if df is None or len(df) < 25:
        return None
    c, h, l, v = df["Close"].astype(float), df["High"].astype(float), df["Low"].astype(float), df["Volume"].astype(float).fillna(0)
    last, prev = float(c.iloc[-1]), float(c.iloc[-2])
    if prev <= 0 or last <= 0:
        return None
    sma20 = float(c.tail(20).mean())
    sma50 = float(c.tail(50).mean()) if len(c) >= 50 else None
    avgv = float(v.iloc[-21:-1].mean())
    rel = float(v.iloc[-1]) / avgv if avgv > 0 else None
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = float(tr.tail(14).mean())
    rng = float(h.iloc[-1] - l.iloc[-1])
    hi20, lo20 = float(h.iloc[-21:-1].max()), float(l.iloc[-21:-1].min())
    hv20 = float(c.pct_change().tail(20).std() * math.sqrt(252))
    bull = last > sma20 and (sma50 is None or sma20 > sma50)
    bear = last < sma20 and (sma50 is None or sma20 < sma50)
    exp = rel is not None and rel >= 1.5
    flags = []
    if bull: flags.append("bullish")
    if bear: flags.append("bearish")
    if exp: flags.append("volume_expansion")
    if rel is not None and rel <= 0.7 and atr > 0 and rng <= 0.8 * atr: flags.append("low_volume_contraction")
    if last > hi20: flags.append("breakout")
    if last < lo20: flags.append("breakdown")
    return {"close": _f(last), "prev": _f(prev), "chg": _f((last / prev - 1) * 100), "ret5": _f((last / float(c.iloc[-6]) - 1) * 100) if len(c) > 6 else None,
            "ret20": _f((last / float(c.iloc[-21]) - 1) * 100) if len(c) > 21 else None, "vol": int(v.iloc[-1]), "avgvol20": int(avgv) if avgv else None,
            "relvol": _f(rel), "value_cr": _f(last * float(v.iloc[-1]) / 1e7), "sma20": _f(sma20), "sma50": _f(sma50), "rsi": _f(rsi14(c), 1), "atr": _f(atr),
            "hi20": _f(hi20), "lo20": _f(lo20), "hv20": _f(hv20, 4), "flags": flags, "asof": str(df.index[-1].date())}


def build(frames, members, names=None, quotes=None):
    """frames {symbol: df}; members {sector_id: {name, members, source, status, index_id}}; quotes {id: quote} for official index values."""
    names, quotes = names or {}, quotes or {}
    mets = {}
    for s, df in frames.items():
        m = stock_metrics(df)
        if m:
            mets[s] = m
    out, asofs = [], []
    for sid, rec in members.items():
        rows = [{"symbol": s, "name": names.get(s, s), **mets[s]} for s in rec["members"] if s in mets]
        n_all = len(rec["members"])
        s = {"id": sid, "name": rec["name"], "members_source": rec["source"], "members_status": rec["status"], "constituents_total": n_all,
             "constituents_with_data": len(rows), "other": bool(rec.get("other"))}
        if not rows:
            s.update(available=False, reason="no constituent list could be built this run" if not n_all else "constituents have no price history in this run", stocks=[])
            out.append(s)
            continue
        asofs += [r["asof"] for r in rows]
        adv = sum(1 for r in rows if r["chg"] > 0)
        dec = sum(1 for r in rows if r["chg"] < 0)
        vol = sum(r["vol"] for r in rows)
        avg = sum(r["avgvol20"] or 0 for r in rows)
        by_chg = sorted(rows, key=lambda r: r["chg"], reverse=True)
        pick = lambda f: [r["symbol"] for r in rows if f in r["flags"]]
        q = quotes.get(rec.get("index_id")) if rec.get("index_id") else None
        s.update(available=True, as_of=max(r["asof"] for r in rows),
                 index_value=q["p"] if q else None, index_change_pct=q["chg_pct"] if q else None, index_date=q["d"] if q else None,
                 index_source="official index (Yahoo, delayed)" if q else "no official index value in the feed",
                 avg_change_pct=_f(sum(r["chg"] for r in rows) / len(rows)), advances=adv, declines=dec, unchanged=len(rows) - adv - dec,
                 volume=vol, value_cr=_f(sum(r["value_cr"] or 0 for r in rows)), relative_volume=_f(vol / avg) if avg else None,
                 strongest=[{"symbol": r["symbol"], "chg": r["chg"], "ret20": r["ret20"]} for r in by_chg[:5]],
                 weakest=[{"symbol": r["symbol"], "chg": r["chg"], "ret20": r["ret20"]} for r in by_chg[::-1][:5]],
                 bullish=pick("bullish"), bearish=pick("bearish"), low_volume_contraction=pick("low_volume_contraction"),
                 volume_expansion=pick("volume_expansion"), breakout=pick("breakout"), breakdown=pick("breakdown"),
                 counts={k: len(pick(k)) for k in ("bullish", "bearish", "low_volume_contraction", "volume_expansion", "breakout", "breakdown")},
                 stocks=by_chg)
        out.append(s)
    avail = [s for s in out if s.get("available")]
    for i, s in enumerate(sorted(avail, key=lambda x: x["avg_change_pct"], reverse=True), 1):
        s["rank_today"] = i
    return {"as_of": max(asofs) if asofs else None, "definitions": DEFS, "sectors": out, "sector_count": len(out), "available_count": len(avail),
            "stocks_with_data": len(mets), "note": "Rules-based classification of end-of-day data. Not a prediction and not advice."}, mets
