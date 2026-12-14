"""
LOW-VOLUME CANDLE STRATEGY (5-minute candles, NSE cash stocks).  Pure functions - candles in, setups out. No network, no stored state.

Rule, in order, on COMPLETED candles only (a candle is used only after its 5 minutes have ended):
  1. LOW-VOLUME candle: time-of-day relative volume <= cfg.low_rv  (volume / mean volume of the SAME 5-minute slot on the previous
     sessions) and its range <= cfg.narrow_range x the average range of the candles so far today. Any candle from 9:15 to the cutoff
     can be the low-volume candle, not only the first three.
  2. The NEXT completed candle is the CONFIRMATION candle.
        bullish: closes above its open, volume >= cfg.expand x low-volume candle volume, (optionally) close above VWAP
        bearish: closes below its open, same volume rule, (optionally) close below VWAP
     Otherwise the candidate is REJECTED and scanning goes on with the following candles.
  3. TRIGGER: after the confirmation candle has closed, BUY CALL when price trades above its high; BUY PUT when below its low.
        stop-loss = other end of the confirmation candle.  If a candle opens beyond the trigger (a gap) the entry is that open price.
        If the stop is touched before the trigger, or no trigger by the cutoff (11:00), the setup is REJECTED / EXPIRED.
  4. After the cutoff no NEW low-volume candidate, confirmation or entry is accepted. Open trades are managed to the end of the data.

Nothing is invented: if candles or history are missing the function says why and returns no setups.
Market and sector filters are passed in as +1 / -1 / None. None means "not known" and is shown as not checked, never as a pass.
"""
import datetime as dt
import math
import numpy as np
import pandas as pd

TARGET_RR = [1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0]
DEFAULTS = {"low_rv": 0.6, "narrow_range": 0.9, "expand": 1.2, "require_vwap": False, "cutoff": "11:00", "rr": 2.0, "min_history_sessions": 5,
            "slippage_bps": 5.0, "min_body_pct": 0.3}
SLOT = "5min"


def cfg_with(**kw):
    c = dict(DEFAULTS)
    c.update({k: v for k, v in kw.items() if v is not None})
    return c


def levels(entry, stop, side, rr):
    """Entry/stop/risk/targets 1-4. side 'CALL' (long) or 'PUT' (short). Raises ValueError on a zero or wrong-side stop."""
    entry, stop, rr = float(entry), float(stop), float(rr)
    if not (entry > 0 and stop > 0) or not rr > 0:
        raise ValueError("entry, stop and RR must be positive")
    risk = entry - stop if side == "CALL" else stop - entry
    if not risk > 0:
        raise ValueError("stop-loss must be on the losing side of the entry (risk would be zero or negative)")
    d = 1 if side == "CALL" else -1
    # Target 1..4 = the selected RR, then 1.5x, 2x and 3x that distance (all shown on the chart)
    mult = [1.0, 1.5, 2.0, 3.0]
    ts = [round(entry + d * risk * rr * m, 2) for m in mult]
    return {"entry": round(entry, 2), "stop": round(stop, 2), "risk": round(risk, 2), "rr": rr, "reward": round(risk * rr, 2),
            "targets": ts, "target": ts[0]}


def _prep(day):
    d = day.copy()
    for c in ("Open", "High", "Low", "Close", "Volume"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna(subset=["Open", "High", "Low", "Close"])
    d["Volume"] = d["Volume"].fillna(0)
    return d


def slot_key(ts):
    return ts.strftime("%H:%M")


def slot_means(hist_days):
    """{ 'HH:MM': mean volume } over previous sessions (list of day frames)."""
    acc = {}
    for h in hist_days:
        for ts, v in h["Volume"].items():
            acc.setdefault(slot_key(ts), []).append(float(v))
    return {k: float(np.mean(v)) for k, v in acc.items() if len(v) >= 1}, {k: len(v) for k, v in acc.items()}


def vwap_series(d):
    tp = (d["High"] + d["Low"] + d["Close"]) / 3
    pv = (tp * d["Volume"]).cumsum()
    cv = d["Volume"].cumsum().replace(0, np.nan)
    return pv / cv


def candle_stats(d, means):
    """Per-candle numbers for the screen (volume, previous volume, avg volume, relative volume, body %, wicks, range, VWAP position)."""
    d = _prep(d)
    vw = vwap_series(d)
    rows, ranges = [], []
    prev_v = None
    for i, (ts, r) in enumerate(d.iterrows()):
        rng = float(r.High - r.Low)
        body = abs(float(r.Close - r.Open))
        avgv = means.get(slot_key(ts))
        ranges.append(rng)
        rows.append({"time": ts.isoformat(), "o": float(r.Open), "h": float(r.High), "l": float(r.Low), "c": float(r.Close), "volume": float(r.Volume),
                     "prev_volume": prev_v, "avg_volume_same_slot": avgv, "rel_volume": (float(r.Volume) / avgv) if avgv else None,
                     "body_pct": (body / rng * 100) if rng > 0 else 0.0, "upper_wick": float(r.High - max(r.Open, r.Close)),
                     "lower_wick": float(min(r.Open, r.Close) - r.Low), "range": rng, "avg_range_so_far": float(np.mean(ranges)),
                     "vwap": None if math.isnan(vw.iloc[i]) else float(vw.iloc[i]),
                     "vs_vwap": None if math.isnan(vw.iloc[i]) else ("above" if r.Close > vw.iloc[i] else "below" if r.Close < vw.iloc[i] else "at")})
        prev_v = float(r.Volume)
    return rows


def scan_day(day, hist_days, cfg=None, market=None, sector=None):
    """Walk the day candle by candle (no look-ahead). Returns {'ok', 'reason', 'setups': [...], 'candles': [...] }.
    day: 5-minute OHLCV of ONE session (tz-aware index), hist_days: list of earlier sessions, oldest first."""
    cfg = cfg_with(**(cfg or {}))
    if day is None or len(day) == 0:
        return {"ok": False, "reason": "DATA UNAVAILABLE: no candles for this session", "setups": [], "candles": []}
    hist_days = [h for h in (hist_days or []) if h is not None and len(h)]
    if len(hist_days) < cfg["min_history_sessions"]:
        return {"ok": False, "reason": f"DATA UNAVAILABLE: only {len(hist_days)} earlier sessions of 5-minute candles (need {cfg['min_history_sessions']}) for time-of-day relative volume",
                "setups": [], "candles": []}
    d = _prep(day)
    means, counts = slot_means([_prep(h) for h in hist_days])
    stats = candle_stats(d, means)
    cut = dt.time.fromisoformat(cfg["cutoff"])
    idx = list(d.index)
    setups = []
    i = 0
    n = len(d)
    used = set()                     # a confirmation candle is used once
    while i < n - 1:
        t = idx[i]
        s = stats[i]
        if t.time() >= cut or i in used:
            i += 1
            continue
        rv = s["rel_volume"]
        narrow = s["range"] <= cfg["narrow_range"] * s["avg_range_so_far"] if s["range"] is not None else False
        if rv is None or counts.get(slot_key(t), 0) < cfg["min_history_sessions"] or rv > cfg["low_rv"] or not narrow:
            i += 1
            continue
        # candidate low-volume candle at i; confirmation candle is i+1 (must be completed and before the cutoff)
        c = stats[i + 1]
        tc = idx[i + 1]
        base = {"low_volume_time": t.isoformat(), "low_volume_rel_volume": round(rv, 2), "low_volume_volume": s["volume"], "confirmation_time": tc.isoformat(),
                "sector_view": sector, "market_view": market}
        if tc.time() >= cut:
            setups.append({**base, "status": "REJECTED", "reason": "confirmation candle would complete after the 11:00 cutoff"})
            i += 1
            continue
        up = c["c"] > c["o"]
        dn = c["c"] < c["o"]
        exp = c["volume"] >= cfg["expand"] * s["volume"] if s["volume"] > 0 else c["volume"] > 0
        body_ok = c["body_pct"] >= cfg["min_body_pct"] * 100
        side = "CALL" if up else "PUT" if dn else None
        why = None
        if side is None:
            why = "confirmation candle closed flat"
        elif not exp:
            why = f"no volume expansion (needs {cfg['expand']}x the low-volume candle)"
        elif not body_ok:
            why = "confirmation candle body too small"
        elif cfg["require_vwap"] and c["vwap"] is not None and ((side == "CALL" and c["c"] <= c["vwap"]) or (side == "PUT" and c["c"] >= c["vwap"])):
            why = "close is on the wrong side of VWAP"
        elif (market == -1 and side == "CALL") or (market == 1 and side == "PUT"):
            why = "overall market strongly against this direction"
        elif (sector == -1 and side == "CALL") or (sector == 1 and side == "PUT"):
            why = "sector strongly against this direction"
        if why:
            setups.append({**base, "side": side, "status": "REJECTED", "reason": why})
            i += 1
            continue
        used.add(i + 1)
        hi, lo = c["h"], c["l"]
        trig = hi if side == "CALL" else lo
        stop = lo if side == "CALL" else hi
        try:
            lv = levels(trig, stop, side, cfg["rr"])
        except ValueError as e:
            setups.append({**base, "side": side, "status": "REJECTED", "reason": str(e)})
            i += 1
            continue
        st = {**base, "side": side, "confirmation_high": hi, "confirmation_low": lo, "trigger": trig, "stop": stop, "status": "WAITING FOR ENTRY",
              "vwap_position": c["vs_vwap"], "checks": {"market": "not checked" if market is None else ("supports" if market == (1 if side == "CALL" else -1) else "neutral"),
                                                         "sector": "not checked" if sector is None else ("supports" if sector == (1 if side == "CALL" else -1) else "neutral")}}
        # look for the breakout in candles AFTER the confirmation candle, before the cutoff
        j = i + 2
        outcome = None
        while j < n:
            tj = idx[j]
            r = d.iloc[j]
            if tj.time() >= cut:
                outcome = ("EXPIRED", "no breakout before 11:00")
                break
            hit_stop = (r.Low <= stop) if side == "CALL" else (r.High >= stop)
            gap_entry = (r.Open > trig) if side == "CALL" else (r.Open < trig)
            hit_trig = (r.High > trig) if side == "CALL" else (r.Low < trig)
            if hit_trig:
                entry = float(r.Open) if gap_entry else float(trig)
                if (side == "CALL" and entry <= stop) or (side == "PUT" and entry >= stop):
                    outcome = ("REJECTED", "price gapped through the stop-loss")
                    break
                lv = levels(entry, stop, side, cfg["rr"])
                st.update(status="TRIGGERED", entry_time=tj.isoformat(), entry_price=lv["entry"], gap_entry=bool(gap_entry), levels=lv, entry_index=j)
                outcome = ("TRIGGERED", None)
                break
            if hit_stop:
                outcome = ("REJECTED", "stop-loss level touched before the entry trigger")
                break
            j += 1
        if outcome is None:
            outcome = ("WAITING FOR ENTRY", "confirmation done, trigger not reached yet (day data ends)")
        if outcome[0] != "TRIGGERED":
            st["status"], st["reason"] = outcome[0], outcome[1]
            if outcome[0] == "WAITING FOR ENTRY":
                st["levels"] = lv
        setups.append(st)
        i = (j if outcome[0] == "TRIGGERED" else i + 1)
        if outcome[0] == "TRIGGERED":
            i = max(i, st["entry_index"] + 1)
    return {"ok": True, "reason": None if setups else "NO VALID SETUP FOUND", "config": cfg, "setups": setups, "candles": stats[:], "no_valid_setup": not any(s["status"] in ("TRIGGERED", "WAITING FOR ENTRY") for s in setups)}


def simulate(day, setup, cfg=None, qty=1):
    """Manage one TRIGGERED setup to the end of the data (also after 11:00). Stop checked before target inside the same candle (conservative).
    Slippage applied against us on entry and on stop exits; target exits fill at the target. Returns the closed trade (gross, before charges)."""
    cfg = cfg_with(**(cfg or {}))
    d = _prep(day)
    if setup.get("status") != "TRIGGERED":
        raise ValueError("only a triggered setup can be simulated")
    side, lv = setup["side"], setup["levels"]
    sl = cfg["slippage_bps"] / 1e4
    sgn = 1 if side == "CALL" else -1
    entry = lv["entry"] * (1 + sgn * sl)
    stop, tgt = lv["stop"], lv["target"]
    start = setup["entry_index"]
    exit_p, exit_t, why = None, None, None
    for k in range(start, len(d)):
        r = d.iloc[k]
        if k == start:
            # entry candle: only the part after the trigger counts; be conservative - a stop touch on this candle exits at stop
            pass
        s_hit = (r.Low <= stop) if side == "CALL" else (r.High >= stop)
        t_hit = (r.High >= tgt) if side == "CALL" else (r.Low <= tgt)
        if s_hit:
            exit_p, exit_t, why = stop * (1 - sgn * sl), d.index[k], "stop-loss"
            break
        if t_hit:
            exit_p, exit_t, why = tgt, d.index[k], "target"
            break
    if exit_p is None:
        r = d.iloc[-1]
        exit_p, exit_t, why = float(r.Close), d.index[-1], "end of data (still open at last close)"
    pnl = (exit_p - entry) * sgn * qty
    return {"side": side, "entry_time": setup["entry_time"], "entry_price": round(entry, 2), "stop": stop, "target": tgt, "rr": lv["rr"],
            "exit_time": exit_t.isoformat(), "exit_price": round(exit_p, 2), "exit_reason": why, "quantity": qty, "gross_pnl": round(pnl, 2),
            "outcome": "WIN" if pnl > 0 else "LOSS" if pnl < 0 else "FLAT", "closed": why != "end of data (still open at last close)"}
