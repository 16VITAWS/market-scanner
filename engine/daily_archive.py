"""
DAILY ACCOUNTING + ARCHIVE.

One immutable report per exchange trading date, written the first time that date's performance is known, never overwritten
(re-running the engine, a restart or a retry cannot change or duplicate a past day). The "today" counters in performance.json
are always keyed to the current exchange date, so the next trading date starts at zero by construction; yesterday's result
lives only in its archived file. Open positions are never closed or erased by the archive - their count and unrealised P&L are
recorded as carried forward.

Files (under <site>/api/):
  daily/<YYYY-MM-DD>.json   the archived day (per category: net P&L, charges already deducted, trades, accounts, open positions)
  daily_index.json          every archived day + weekly / monthly / yearly totals (rebuilt from the day files)
"""
import datetime as dt
import glob
import hashlib
import json
import os

from . import api


def _f(x):
    try:
        return float(x)
    except Exception:
        return 0.0


def day_record(perf, asof):
    cats = {}
    for cid, c in (perf.get("categories") or {}).items():
        t = c.get("today") or {}
        accts = c.get("accounts") or []
        cats[cid] = {
            "title": c.get("title"),
            "date": t.get("date"),
            "net_pnl": _f(t.get("net_pnl")),
            "closed_trades": int(t.get("closed_trades") or 0),
            "trades": t.get("trades") or [],
            "accounts": accts,
            "open_positions_carried": sum(int(a.get("open_positions") or 0) for a in accts),
            "unrealized_pnl_carried": round(sum(_f(a.get("unrealized_pnl")) for a in accts), 2),
            "fees_paid_to_date": round(sum(_f(a.get("fees_paid")) for a in accts), 2),
            "strategy_ranking": c.get("strategy_ranking") or [],
        }
    return {"date": str(asof), "kind": "PAPER (simulated money)", "categories": cats,
            "note": "Archived once for this exchange date and never edited. Net P&L is after brokerage, taxes and slippage."}


def archive_day(site, perf, asof, backfilled=False):
    """Write-once. Returns 'archived' or 'exists'. backfilled=True: rebuilt later from the trade ledger (trades and net P&L are exact;
    the account / open-position snapshot of that past date is not known, so it is left out and flagged)."""
    d = os.path.join(site, "api", "daily")
    os.makedirs(d, exist_ok=True)
    fn = os.path.join(d, f"{asof}.json")
    if os.path.exists(fn):
        return "exists"
    rec = day_record(perf, asof)
    if backfilled:
        rec["backfilled"] = True
        rec["note"] = "Rebuilt from the trade ledger after the fact: trades and net P&L are exact; open-position snapshot for that date is not available."
        for c in rec["categories"].values():
            c["accounts"], c["open_positions_carried"], c["unrealized_pnl_carried"] = [], 0, 0.0
    body = json.dumps(rec, sort_keys=True, separators=(",", ":"))
    rec["sha256"] = hashlib.sha256(body.encode()).hexdigest()
    rec["archived_at"] = api.now()
    api.write(site, f"daily/{asof}.json", rec)
    return "archived"


def _period_keys(date_str):
    d = dt.date.fromisoformat(date_str)
    y, w, _ = d.isocalendar()
    return {"week": f"{y}-W{w:02d}", "month": date_str[:7], "year": date_str[:4]}


def build_index(site, asof=None):
    days = []
    for fn in sorted(glob.glob(os.path.join(site, "api", "daily", "*.json"))):
        try:
            r = json.load(open(fn))
        except Exception:
            continue
        if not r.get("date"):
            continue
        days.append(r)
    days.sort(key=lambda r: r["date"])
    cats = sorted({c for r in days for c in (r.get("categories") or {})})
    rows, agg = [], {k: {} for k in ("week", "month", "year")}
    for r in days:
        row = {"date": r["date"], "categories": {c: {"net_pnl": v["net_pnl"], "closed_trades": v["closed_trades"],
                                                      "open_carried": v.get("open_positions_carried", 0),
                                                      "unrealized_carried": v.get("unrealized_pnl_carried", 0)} for c, v in (r.get("categories") or {}).items()}}
        rows.append(row)
        for kind, key in _period_keys(r["date"]).items():
            for c, v in (r.get("categories") or {}).items():
                a = agg[kind].setdefault(key, {}).setdefault(c, {"net_pnl": 0.0, "closed_trades": 0, "days": 0, "winning_days": 0})
                a["net_pnl"] = round(a["net_pnl"] + v["net_pnl"], 2)
                a["closed_trades"] += v["closed_trades"]
                a["days"] += 1
                a["winning_days"] += 1 if v["net_pnl"] > 0 else 0
    out = {"days": rows, "categories": cats,
           "weekly": [{"period": k, "categories": v} for k, v in sorted(agg["week"].items())],
           "monthly": [{"period": k, "categories": v} for k, v in sorted(agg["month"].items())],
           "yearly": [{"period": k, "categories": v} for k, v in sorted(agg["year"].items())],
           "latest_archived": days[-1]["date"] if days else None, "current_trading_date": str(asof) if asof else None,
           "current_day_rule": "A new exchange trading date starts every counter at 0; the completed date is kept above, unchanged."}
    api.write(site, "daily_index.json", out)
    return out


def run(site, perf, asof, past=None):
    """past: optional {date: perf_for_that_date} for earlier traded dates that were never archived."""
    for d, p in sorted((past or {}).items()):
        if str(d) < str(asof):
            archive_day(site, p, d, backfilled=True)
    status = archive_day(site, perf, asof)
    build_index(site, asof)
    return status
