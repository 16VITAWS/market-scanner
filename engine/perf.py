"""
DAILY PERFORMANCE - one report per category, never combined.

  auto_equity    automatic equity paper trades          (paper accounts whose strategy is the equity swing strategy)
  auto_options   automatic options paper trades         (index options + F&O stock CALL/PUT accounts)
  manual_equity / manual_options   live in YOUR browser on this device (the engine cannot see them) - the portal builds those two reports itself
  real_equity / real_options        reported only by the live runner on your own computer - the portal reads them from there

Paper figures and real figures are different files, different code paths and different screens. This module only ever reads the paper ledger.
"""
import collections

from . import analytics

CATEGORIES = [
    ("auto_equity", "Automatic equity paper trades", lambda a: "trend_breakout_swing" in a["strategies"] and a["currency"] == "INR"),
    ("auto_foreign_equity", "Automatic foreign (US) equity paper trades - in US dollars", lambda a: a["currency"] == "USD" and any(x in ("trend_breakout_swing_us", "trend_breakout_swing") for x in a["strategies"])),
    ("auto_options", "Automatic options paper trades", lambda a: any(s in ("index_options_regime", "fno_stock_options") for s in a["strategies"])),
]


def _f(x):
    try:
        return float(x)
    except Exception:
        return 0.0


def strategy_ranking(trades):
    by = collections.defaultdict(list)
    for t in trades:
        by[t.get("strategy") or "unknown"].append(t)
    rows = []
    for sid, ts in by.items():
        st = analytics.trade_stats(ts)
        rows.append({"strategy": sid, "trades": st["n"], "win_rate": st["win_rate"], "net": st["net"], "profit_factor": st["profit_factor"], "expectancy": st["expectancy"]})
    rows.sort(key=lambda r: (-(r["expectancy"] or 0), -r["net"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def build(ledger, asof):
    st = ledger.state
    out = {}
    for cid, title, pick in CATEGORIES:
        accts = [aid for aid, a in st["accounts"].items() if pick(a)]
        trades = [t for t in st["trades"] if t["account"] in accts]
        today = [t for t in trades if str(t["exit_date"]) == str(asof)]
        series = collections.OrderedDict()
        for t in sorted(trades, key=lambda t: str(t["exit_date"])):
            series[str(t["exit_date"])] = round(series.get(str(t["exit_date"]), 0) + _f(t["pnl"]), 2)
        summaries = []
        for aid in accts:
            s = ledger.summary(aid)
            row = {k: s[k] for k in ("account", "name", "equity", "start_cash", "return_pct", "realized_pnl", "unrealized_pnl", "fees_paid")}
            row["open_positions"] = len(st["accounts"][aid]["positions"])
            summaries.append(row)
        out[cid] = {"title": title, "kind": "PAPER (simulated money)", "accounts": summaries, "trade_stats": analytics.trade_stats(trades),
                    "today": {"date": str(asof), "closed_trades": len(today), "net_pnl": round(sum(_f(t["pnl"]) for t in today), 2),
                              "trades": [{k: t[k] for k in ("account", "symbol", "qty", "entry", "exit", "pnl", "fees", "reason")} for t in today]},
                    "daily_net_pnl": [{"date": d, "net": v} for d, v in list(series.items())[-60:]],
                    "strategy_ranking": strategy_ranking(trades),
                    "total_net_pnl": round(sum(_f(t["pnl"]) for t in trades), 2)}
    return {"as_of": str(asof), "categories": out,
            "not_here": {"manual_equity": "Your manual practice trades are stored in this browser only.", "manual_options": "Your manual practice trades are stored in this browser only.",
                         "real_equity": "Real trades are reported by the live runner on your own computer, never mixed with paper.",
                         "real_options": "Real trades are reported by the live runner on your own computer, never mixed with paper."},
            "note": "Paper figures are simulated. Costs (brokerage, STT, exchange, SEBI, GST, stamp duty) and slippage are already deducted from every P&L shown."}
