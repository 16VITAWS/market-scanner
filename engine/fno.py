"""
F&O STOCK MASTER.

The eligible-stock list is whatever NSE's current lot list says (engine/nse_lists.load_lots) - never a hard-coded list.
Each run it is compared with the previous run's list, so additions / removals / lot-size revisions are recorded automatically.

Futures OI, change in OI and option-chain statistics come from NSE's end-of-day F&O file (real contracts, real EOD prices).
If that file cannot be fetched the fields are empty and say so; they are never estimated.

Setup score (-9..+9, rule-based, NOT a prediction):
  trend      +2 bullish / -2 bearish (20/50-day averages)
  breakout   +2 / -2 (20-day high / low break)
  volume     +1 / -1 when relative volume >= 1.5 and the day closed up / down
  momentum   +1 when RSI 55-75, -1 when RSI 25-45
  OI build-up +2 long build-up, +1 short covering, -1 long unwinding, -2 short build-up  (price direction x futures OI direction)
  PCR        +1 when put/call OI >= 1.2, -1 when <= 0.7
BULLISH >= +4, BEARISH <= -4, otherwise NEUTRAL.
"""
import datetime as dt
import math
import numpy as np
import pandas as pd

SETUP_MIN = 4
STRATEGY_TEXT = {"BULLISH": "Long CALL (near-ATM, nearest monthly expiry) or equity long", "BEARISH": "Long PUT (near-ATM, nearest monthly expiry)",
                 "NEUTRAL": "No directional setup - no trade"}
EXPIRY_WEEKDAY = 1      # Tuesday. Used ONLY when no real expiry date is available; flagged COMPUTED on the output.


def _f(x, nd=2):
    try:
        v = float(x)
        return None if (math.isnan(v) or math.isinf(v)) else round(v, nd)
    except Exception:
        return None


def monthly_expiry(year, month, weekday=EXPIRY_WEEKDAY, holidays=()):
    d = dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)
    while d.weekday() != weekday:
        d -= dt.timedelta(days=1)
    while d.weekday() > 4 or str(d) in set(holidays):
        d -= dt.timedelta(days=1)
    return d


def universe(lots, prev=None):
    """lots: nse_lists.parse_lots output. prev: previous snapshot or None. -> (stocks list, changes)"""
    cur = {r["symbol"]: r for r in lots.get("stocks", [])}
    changes = {"added": [], "removed": [], "lot_changed": [], "compared_with": (prev or {}).get("as_of")}
    if prev and prev.get("symbols") and cur:
        old = prev["symbols"]
        changes["added"] = sorted(set(cur) - set(old))
        changes["removed"] = sorted(set(old) - set(cur))
        for s in sorted(set(cur) & set(old)):
            nl = cur[s]["lots"][sorted(cur[s]["lots"])[0]]
            if nl and old[s].get("lot") and nl != old[s]["lot"]:
                changes["lot_changed"].append({"symbol": s, "from": old[s]["lot"], "to": nl})
    return list(cur.values()), changes


def universe_snapshot(stocks, as_of):
    return {"as_of": as_of, "symbols": {r["symbol"]: {"lot": r["lots"][sorted(r["lots"])[0]], "name": r["name"]} for r in stocks}}


def _stock_rows(bhav, sym):
    return bhav[(bhav.sym == sym) & (bhav.stock)]


def futures_stats(bhav, sym, asof):
    r = _stock_rows(bhav, sym)
    r = r[r.kind == "FUT"].sort_values("expiry")
    if r.empty:
        return None
    near = r[r.expiry >= asof]
    n = (near if len(near) else r).iloc[0]
    oi, ch = _f(n.oi, 0), _f(n.chg_oi, 0)
    base = (oi - ch) if oi is not None and ch is not None else None
    return {"expiry": str(n.expiry), "expiries": [str(e) for e in r.expiry.tolist()], "close": _f(n.close), "settle": _f(n.settle),
            "oi": oi, "chg_oi": ch, "oi_chg_pct": _f(ch / base * 100) if base and base > 0 else None, "volume": _f(n.volume, 0), "lot_bhav": _f(n.lot, 0)}


def max_pain(strikes, ce_oi, pe_oi):
    K = np.array(strikes, dtype=float)
    c, p = np.array(ce_oi, dtype=float), np.array(pe_oi, dtype=float)
    pain = [float((c * np.maximum(0, S - K)).sum() + (p * np.maximum(0, K - S)).sum()) for S in K]
    return float(K[int(np.argmin(pain))]) if len(K) else None


def option_expiries(bhav, sym, asof):
    r = _stock_rows(bhav, sym)
    return sorted(e for e in r[r.kind == "OPT"].expiry.unique() if e >= asof)


def chain_for(bhav, sym, expiry):
    """Rows for one expiry: [{k, ce:{close,oi,chg_oi,volume}, pe:{...}}] sorted by strike."""
    r = _stock_rows(bhav, sym)
    r = r[(r.kind == "OPT") & (r.expiry == expiry)]
    rows = {}
    for _, x in r.iterrows():
        if pd.isna(x.strike) or x.opt not in ("CE", "PE"):
            continue
        rows.setdefault(float(x.strike), {})[x.opt.lower()] = {"close": _f(x.close), "oi": _f(x.oi, 0), "chg_oi": _f(x.chg_oi, 0), "volume": _f(x.volume, 0)}
    return [{"k": k, "ce": v.get("ce"), "pe": v.get("pe")} for k, v in sorted(rows.items())]


def chain_stats(bhav, sym, spot, asof):
    exps = option_expiries(bhav, sym, asof)
    if not exps:
        return None
    ch = ce = pe = None
    for e in exps:                                   # nearest expiry that actually has open interest
        ch = chain_for(bhav, sym, e)
        ce = [(x["k"], (x["ce"] or {}).get("oi") or 0) for x in ch]
        pe = [(x["k"], (x["pe"] or {}).get("oi") or 0) for x in ch]
        if sum(o for _, o in ce) + sum(o for _, o in pe) > 0:
            break
    else:
        return {"expiries": [str(e) for e in exps], "note": "no open interest in any listed expiry"}
    ks = [k for k, _ in ce]
    tc, tp = sum(o for _, o in ce), sum(o for _, o in pe)
    atm = min(ks, key=lambda k: abs(k - spot)) if spot else None
    atmrow = next((x for x in ch if x["k"] == atm), {})
    return {"expiry": str(e), "expiries": [str(x) for x in exps], "strikes": len(ks), "call_oi": tc, "put_oi": tp,
            "pcr": _f(tp / tc) if tc else None, "max_pain": max_pain(ks, [o for _, o in ce], [o for _, o in pe]),
            "max_call_oi_strike": max(ce, key=lambda t: t[1])[0], "max_put_oi_strike": max(pe, key=lambda t: t[1])[0],
            "atm_strike": atm, "atm_call_close": (atmrow.get("ce") or {}).get("close"), "atm_put_close": (atmrow.get("pe") or {}).get("close"),
            "atm_call_oi": (atmrow.get("ce") or {}).get("oi"), "atm_put_oi": (atmrow.get("pe") or {}).get("oi")}


def buildup(chg_pct, oi_chg_pct):
    if chg_pct is None or oi_chg_pct is None or chg_pct == 0 or oi_chg_pct == 0:
        return None
    if chg_pct > 0 and oi_chg_pct > 0: return "LONG_BUILDUP"
    if chg_pct < 0 and oi_chg_pct > 0: return "SHORT_BUILDUP"
    if chg_pct > 0 and oi_chg_pct < 0: return "SHORT_COVERING"
    return "LONG_UNWINDING"


def score(m, fut, ch):
    """m: sectors.stock_metrics output. Returns (score, setup, reasons, buildup)."""
    s, why = 0, []
    f = m["flags"]
    if "bullish" in f: s += 2; why.append("trend up: close > 20-day avg > 50-day avg")
    if "bearish" in f: s -= 2; why.append("trend down: close < 20-day avg < 50-day avg")
    if "breakout" in f: s += 2; why.append("closed above the previous 20-day high")
    if "breakdown" in f: s -= 2; why.append("closed below the previous 20-day low")
    if "volume_expansion" in f and m["chg"] > 0: s += 1; why.append(f"volume {m['relvol']}x normal on an up day")
    if "volume_expansion" in f and m["chg"] < 0: s -= 1; why.append(f"volume {m['relvol']}x normal on a down day")
    if m.get("rsi") is not None:
        if 55 <= m["rsi"] <= 75: s += 1; why.append(f"RSI {m['rsi']} (strong, not extreme)")
        elif 25 <= m["rsi"] <= 45: s -= 1; why.append(f"RSI {m['rsi']} (weak)")
    bu = buildup(m["chg"], (fut or {}).get("oi_chg_pct"))
    s += {"LONG_BUILDUP": 2, "SHORT_COVERING": 1, "LONG_UNWINDING": -1, "SHORT_BUILDUP": -2}.get(bu, 0)
    if bu: why.append(f"futures OI {(fut or {}).get('oi_chg_pct'):+.1f}% with price {m['chg']:+.1f}% = {bu.replace('_', ' ').lower()}")
    pcr = (ch or {}).get("pcr")
    if pcr is not None:
        if pcr >= 1.2: s += 1; why.append(f"put/call OI {pcr} (put-heavy)")
        elif pcr <= 0.7: s -= 1; why.append(f"put/call OI {pcr} (call-heavy)")
    setup = "BULLISH" if s >= SETUP_MIN else ("BEARISH" if s <= -SETUP_MIN else "NEUTRAL")
    return s, setup, why, bu


def build_master(lots_stocks, mets, names, sector_of, sectors_of_all, bhav, asof, ban=(), holidays=()):
    """-> list of stock records, ranked."""
    ban = set(ban or [])
    out = []
    for r in lots_stocks:
        sym = r["symbol"]
        m = mets.get(sym)
        months = sorted(r["lots"])
        lot = r["lots"][months[0]] if months else None
        fut = futures_stats(bhav, sym, asof) if bhav is not None else None
        spot = (m or {}).get("close")
        if bhav is not None and spot is None:
            sp = _stock_rows(bhav, sym).underlying_px.dropna()
            spot = float(sp.iloc[0]) if len(sp) else None
        ch = chain_stats(bhav, sym, spot, asof) if bhav is not None else None
        rec = {"symbol": sym, "name": r["name"] if r["name"] != sym else names.get(sym, sym), "sector": sector_of.get(sym, "Not in Nifty 500"),
               "sectors": sectors_of_all.get(sym, []), "lot_size": lot, "lot_by_month": r["lots"],
               "futures_available": True, "options_available": True,
               "availability_source": "NSE F&O lot list" + (" + contracts seen in the F&O end-of-day file" if fut else ""),
               "expiry": (fut or {}).get("expiry") or (str(monthly_expiry(int(months[0][:4]), int(months[0][5:]), holidays=holidays)) if months else None),
               "expiry_source": "NSE end-of-day contract file" if fut else "COMPUTED (last Tuesday of the month, holiday-adjusted) - confirm on nseindia.com",
               "futures_expiries": (fut or {}).get("expiries", []), "option_expiries": (ch or {}).get("expiries", []),
               "price": spot, "change_pct": (m or {}).get("chg"), "volume": (m or {}).get("vol"), "relative_volume": (m or {}).get("relvol"),
               "futures_oi": (fut or {}).get("oi"), "futures_chg_oi": (fut or {}).get("chg_oi"), "futures_oi_chg_pct": (fut or {}).get("oi_chg_pct"),
               "futures_volume": (fut or {}).get("volume"), "futures_close": (fut or {}).get("close"),
               "option_chain": ch if ch else None, "in_fo_ban": sym in ban}
        if not m:
            rec.update(setup="NO DATA", score=None, reasons=["no price history for this stock in this run"], buildup=None, strategy=None, flags=[])
        else:
            sc, setup, why, bu = score(m, fut, ch)
            if sym in ban:
                why.append("in NSE F&O ban period - no fresh positions")
            rec.update(setup=setup, score=sc, reasons=why, buildup=bu, strategy=STRATEGY_TEXT[setup] if sym not in ban else "In F&O ban - no trade",
                       flags=m["flags"], rsi=m.get("rsi"), ret20=m.get("ret20"), hv20=m.get("hv20"))
        out.append(rec)
    ranked = sorted([x for x in out if x["setup"] in ("BULLISH", "BEARISH") and not x["in_fo_ban"]],
                    key=lambda x: (-abs(x["score"]), -(x["relative_volume"] or 0), x["symbol"]))
    for i, x in enumerate(ranked, 1):
        x["rank"] = i
    for x in out:
        x.setdefault("rank", None)
    return sorted(out, key=lambda x: (x["rank"] is None, x["rank"] or 0, x["symbol"]))
