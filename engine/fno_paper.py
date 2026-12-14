"""
AUTOMATIC options PAPER trading on eligible F&O stocks (long CALL on BULLISH setups, long PUT on BEARISH setups).

  * Own paper account (IN-FNO-OPT). It never shares cash, positions or records with the equity account, the index-options
    account, the manual accounts - or with any real brokerage account (this module contains no broker code at all).
  * Contracts, strikes, lot sizes and premiums come from NSE's end-of-day F&O file. If that file is unavailable the engine
    does NOT open trades (no invented contracts or premiums); open positions are then marked with a Black-Scholes value, labelled MODELED.
  * Entry = the contract's EOD close plus slippage. Stop and target are checked against EOD closes only (intraday path unknown).
    Decision and fill share the same close, which is optimistic - the fill note says so.
  * Brokerage, statutory charges (STT, exchange, SEBI, GST, stamp duty) and slippage are all deducted from P&L.
"""
import datetime as dt
from decimal import Decimal as D

from . import costs, fno, options as OPT

STRATEGY_ID = "fno_stock_options"
PARAMS = {"risk_pct": 0.02,        # max loss at the stop, as a share of account equity, per trade
          "stop_pct": 0.35,        # stop-loss: premium falls 35% from entry
          "rr": 2.0,               # target = entry + 2 x the risk (1:2)
          "min_score": 5,          # only the strongest setups (|score| >= 5 of 9)
          "max_open": 4, "max_new_per_run": 2,
          "min_dte": 7, "exit_dte": 2,
          "max_outlay_pct": 0.15,  # premium paid for one position <= 15% of equity
          "min_volume": 50, "min_oi": 500,
          "cooldown_days": 3,      # no re-entry on a stock for 3 calendar days after any exit on it
          "slippage_pct": 0.01,    # 1% against you on every option fill
          "broker": "shoonya"}


def contract_name(sym, expiry, strike, opt):
    return f"{sym} {expiry:%d%b%y}".upper() + f" {strike:g} {opt}"


def _fee(value, side):
    return D(costs.india_charges(value, side, "options", PARAMS["broker"])["total"])


def _price_today(bhav, o, spot, hv, today):
    """(price, source). Real EOD close if the contract traded today; otherwise a labelled Black-Scholes value."""
    if bhav is not None:
        r = bhav[(bhav.sym == o["symbol"]) & (bhav.kind == "OPT") & (bhav.expiry == dt.date.fromisoformat(o["expiry"])) &
                 (bhav.strike == float(o["strike"])) & (bhav.opt == o["opt"])]
        if len(r) and r.iloc[0].close and r.iloc[0].close > 0:
            return float(r.iloc[0].close), "NSE EOD close"
    if spot:
        T = max((dt.date.fromisoformat(o["expiry"]) - today).days, 0.5) / 365
        sigma = max(0.15, (hv or 0.25) * 1.15)
        return float(OPT.bs(spot, float(o["strike"]), T, OPT.PARAMS["r"], sigma, "C" if o["opt"] == "CE" else "P")["price"]), "MODELED (Black-Scholes)"
    return None, "no price"


def _pick_contract(bhav, rec, today):
    """Nearest expiry with enough days left, near-ATM strike that is liquid. -> (dict, None) or (None, reason)."""
    sym, spot, bull = rec["symbol"], rec["price"], rec["setup"] == "BULLISH"
    side = "ce" if bull else "pe"
    exps = [dt.date.fromisoformat(e) for e in (rec.get("option_expiries") or [])]
    exps = [e for e in exps if (e - today).days >= PARAMS["min_dte"]]
    if not exps:
        return None, f"no expiry with {PARAMS['min_dte']}+ days left"
    e = exps[0]
    ch = fno.chain_for(bhav, sym, e)
    cands = sorted([x for x in ch if x.get(side)], key=lambda x: abs(x["k"] - spot))[:3]
    for x in cands:
        c = x[side]
        if (c["close"] or 0) > 0 and (c["volume"] or 0) >= PARAMS["min_volume"] and (c["oi"] or 0) >= PARAMS["min_oi"]:
            return {"symbol": sym, "expiry": str(e), "strike": x["k"], "opt": side.upper(), "close": c["close"], "volume": c["volume"], "oi": c["oi"]}, None
    return None, f"no liquid near-ATM {side.upper()} (need >= {PARAMS['min_volume']} contracts traded and >= {PARAMS['min_oi']} OI)"


def run(ledger, account_id, master, bhav, asof, bar_date, holidays=()):
    """Daily step. master: fno.build_master output. Returns human-readable action lines."""
    acts = []
    a = ledger.account(account_id)
    today = asof
    by_sym = {r["symbol"]: r for r in master}
    # ---------------- 1. manage open positions
    marks = {}
    for name, pos in list(a["positions"].items()):
        o = pos.get("option")
        if not o:
            continue
        rec = by_sym.get(o["symbol"]) or {}
        px, src = _price_today(bhav, o, rec.get("price"), rec.get("hv20"), today)
        if px is None:
            acts.append(f"HOLD {name}: no price today - not marked")
            continue
        marks[name] = px
        entry = float(pos["avg_price"])
        dte = (dt.date.fromisoformat(o["expiry"]) - today).days
        why = None
        if dte <= PARAMS["exit_dte"]:
            why = f"time exit: {dte} days to expiry"
        elif px <= entry * (1 - PARAMS["stop_pct"]):
            why = f"stop-loss: {px:.2f} <= {entry * (1 - PARAMS['stop_pct']):.2f} (-{PARAMS['stop_pct'] * 100:.0f}% of entry)"
        elif px >= entry * (1 + PARAMS["stop_pct"] * PARAMS["rr"]):
            why = f"target 1:{PARAMS['rr']:g}: {px:.2f} >= {entry * (1 + PARAMS['stop_pct'] * PARAMS['rr']):.2f}"
        elif rec.get("setup") in ("BULLISH", "BEARISH") and ((rec["setup"] == "BEARISH") == (o["opt"] == "CE")):
            why = f"setup reversed to {rec['setup']}"
        if why:
            fillpx = round(px * (1 - PARAMS["slippage_pct"]), 2)
            qty = D(pos["qty"])
            fee = _fee(D(str(fillpx)) * qty, "sell")
            od, st = ledger.submit(account_id, name, "sell", qty, "MARKET", bar_date=None, strategy=STRATEGY_ID, reason=why,
                                   dedupe_key=f"{account_id}|{name}|exit|{bar_date}", segment="options")
            if st == "ok":
                f = ledger.fill(od, D(str(fillpx)), qty, bar_date, note=f"{why} ({src}, 1% slippage)", fill_rule="eod_close_options", fee_override=fee)
                if f:
                    acts.append(f"EXIT {name} x{int(qty)} @ {fillpx:.2f} - {why}")
                    marks.pop(name, None)
        else:
            acts.append(f"HOLD {name}: {px:.2f} vs entry {entry:.2f} ({src}), {dte} days to expiry")
    if marks:
        ledger.mark(account_id, marks, bar_date)
    # ---------------- 2. new entries
    if bhav is None:
        acts.append("No new stock-options paper trades: NSE F&O end-of-day file not available for today (contracts and premiums are never modelled for entries).")
        return acts
    held = {p["option"]["symbol"] for p in a["positions"].values() if p.get("option")}
    open_n = len(held)
    cutoff = str(today - dt.timedelta(days=PARAMS["cooldown_days"]))
    cooling = {t["symbol"].split(" ")[0] for t in ledger.state["trades"] if t["account"] == account_id and str(t["exit_date"]) >= cutoff}
    cands = [r for r in master if r.get("rank") and r["setup"] in ("BULLISH", "BEARISH") and abs(r["score"] or 0) >= PARAMS["min_score"]
             and r.get("price") and r.get("option_expiries") and r["symbol"] not in held and r["symbol"] not in cooling and not r.get("in_fo_ban")]
    if not cands:
        acts.append(f"No stock setup scored {PARAMS['min_score']}+ of 9 today - no new options trades.")
    new = 0
    for rec in cands:
        if open_n >= PARAMS["max_open"]:
            acts.append(f"Skipped {rec['symbol']} ({rec['setup']}): {PARAMS['max_open']} positions already open"); break
        if new >= PARAMS["max_new_per_run"]:
            break
        c, why = _pick_contract(bhav, rec, today)
        if not c:
            acts.append(f"Skipped {rec['symbol']} ({rec['setup']} {rec['score']:+d}): {why}"); continue
        lot = int(rec["lot_size"] or 0)
        if lot <= 0:
            acts.append(f"Skipped {rec['symbol']}: lot size unknown"); continue
        prem = round(c["close"] * (1 + PARAMS["slippage_pct"]), 2)
        eq = ledger.equity(account_id)
        per_lot = D(str(prem)) * lot
        fee_in, fee_out = _fee(per_lot, "buy"), _fee(per_lot, "sell")
        risk_lot = per_lot * D(str(PARAMS["stop_pct"])) + fee_in + fee_out
        lots = int((eq * D(str(PARAMS["risk_pct"]))) // risk_lot) if risk_lot > 0 else 0
        lots = min(lots, int((eq * D(str(PARAMS["max_outlay_pct"]))) // per_lot) if per_lot > 0 else 0)
        name = contract_name(rec["symbol"], dt.date.fromisoformat(c["expiry"]), c["strike"], c["opt"])
        if lots < 1:
            acts.append(f"Skipped {name}: one lot risks Rs {float(risk_lot):,.0f} (premium Rs {float(per_lot):,.0f}) - over the {PARAMS['risk_pct'] * 100:.0f}% risk / "
                        f"{PARAMS['max_outlay_pct'] * 100:.0f}% outlay budget of Rs {float(eq):,.0f}"); continue
        qty = lots * lot
        stop = round(prem * (1 - PARAMS["stop_pct"]), 2)
        tgt = round(prem * (1 + PARAMS["stop_pct"] * PARAMS["rr"]), 2)
        reason = "; ".join(rec["reasons"][:4])
        od, st = ledger.submit(account_id, name, "buy", qty, "MARKET", bar_date=None, strategy=STRATEGY_ID, reason=f"{rec['setup']} {rec['score']:+d}: {reason}",
                               stop=stop, target=tgt, dedupe_key=f"{account_id}|{name}|{bar_date}", segment="options",
                               meta={"option": c, "lots": lots, "lot": lot})
        if st != "ok":
            acts.append(f"Skipped {name}: {st}"); continue
        f = ledger.fill(od, D(str(prem)), qty, bar_date, note="NSE EOD close + 1% slippage (decision and fill on the same close - optimistic)",
                        fill_rule="eod_close_options", fee_override=fee_in)
        if f and name in a["positions"]:
            pos = a["positions"][name]
            pos["option"] = {k: c[k] for k in ("symbol", "expiry", "strike", "opt")}
            pos["option"].update(lot=lot, lots=lots, setup=rec["setup"], score=rec["score"], price_source="NSE EOD close")
            pos["max_loss"] = str(round(float(per_lot * lots) * PARAMS["stop_pct"], 2))
            open_n += 1; new += 1
            acts.append(f"BUY {name} x{qty} ({lots} lot) @ {prem:.2f}  stop {stop:.2f}  target {tgt:.2f} (1:{PARAMS['rr']:g})  - {rec['setup']} {rec['score']:+d}")
        elif not f:
            acts.append(f"{name}: order not filled ({od.get('reason') or od.get('status')})")
    return acts
