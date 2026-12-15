"""Sector dashboard, F&O master, NSE list parsers and stock-options paper trading. Fixtures are SYNTHETIC files in NSE's published layouts
(the test environment cannot reach NSE); they prove the parsing and the rules, not NSE's live content."""
import os, sys, io, json, zipfile, datetime as dt
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from engine import nse_lists as NL, sectors as SEC, fno as FNO, fno_paper as FP, config as C
from engine.ledger import Ledger

LOTS = """UNDERLYING,SYMBOL, DEC-2026, JAN-2027, FEB-2027,
Derivatives on Indices
Nifty 50,NIFTY, 65, 65, 65,
Derivatives on Individual Securities
RELIANCE INDUSTRIES LIMITED,RELIANCE, 500, 500, 500,
TATA CONSULTANCY SERVICES LTD,TCS, 175, 175, 175,
HDFC BANK LIMITED,HDFCBANK, 550, 550, 550,
"""
N500 = """Company Name,Industry,Symbol,Series,ISIN Code
Reliance Industries Ltd.,Oil Gas & Consumable Fuels,RELIANCE,EQ,X1
Tata Consultancy Services Ltd.,Information Technology,TCS,EQ,X2
HDFC Bank Ltd.,Financial Services,HDFCBANK,EQ,X3
UltraTech Cement Ltd.,Construction Materials,ULTRACEMCO,EQ,X4
Larsen & Toubro Ltd.,Construction,LT,EQ,X5
Page Industries Ltd.,Textiles,PAGEIND,EQ,X6
"""


def frame(n=80, drift=0.002, last_jump=0.0, last_vol_mult=1.0, seed=1, px=None):
    rng = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + rng.normal(drift, 0.004, n))
    c[-1] = c[-2] * (1 + last_jump)
    if px:
        c = c * (px / c[-1])
    o = np.r_[c[0], c[:-1]]
    h, l = np.maximum(o, c) * 1.003, np.minimum(o, c) * 0.997
    v = np.full(n, 1_000_000.0)
    v[-1] *= last_vol_mult
    idx = pd.bdate_range(end="2026-12-11", periods=n, tz="UTC")
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": v}, index=idx)


# ------------------------------------------------------------------ NSE list parsers
def test_parse_lots_splits_indices_and_stocks():
    p = NL.parse_lots(LOTS)
    assert p["months"] == ["2026-12", "2027-01", "2027-02"]
    assert [r["symbol"] for r in p["indices"]] == ["NIFTY"]
    assert {r["symbol"]: r["lots"]["2026-12"] for r in p["stocks"]} == {"RELIANCE": 500, "TCS": 175, "HDFCBANK": 550}
    assert p["stocks"][0]["name"] == "RELIANCE INDUSTRIES LIMITED"


def test_constituents_and_other_industries_are_discovered_not_hardcoded(tmp_path):
    def fetch(path):
        if path.endswith("ind_nifty500list.csv"):
            return N500, "u"
        if path.endswith("ind_niftyitlist.csv"):
            return "Company Name,Industry,Symbol,Series,ISIN Code\nTata Consultancy Services Ltd.,Information Technology,TCS,EQ,X2\n", "u"
        raise RuntimeError("HTTP 404")
    n500, st = NL.load_nifty500_table(str(tmp_path), fetch)
    assert st == "FETCHED" and len(n500) == 6
    mem, names = NL.load_sector_members(str(tmp_path), n500, fetch)
    assert mem["IT"]["source"] == "NSE official sector-index list" and mem["IT"]["members"] == ["TCS"]
    assert mem["CEMENT"]["members"] == ["ULTRACEMCO"] and mem["CEMENT"]["source"].startswith("Nifty 500")
    assert mem["INFRA"]["members"] == ["LT"]                                  # 'Construction' but not 'Construction Materials'
    assert mem["BANKING"]["members"] == [] and mem["BANKING"]["source"] == "UNAVAILABLE"      # no list and nothing derivable: says so
    assert any(v.get("other") and v["name"] == "Textiles" for v in mem.values())                # unclaimed industry becomes its own sector
    assert names["TCS"].startswith("Tata Consultancy")


def test_fetch_falls_back_to_cache_then_unavailable(tmp_path):
    t, st, _ = NL.fetch_text_cached("/x/y.csv", str(tmp_path), lambda p: ("hello world " * 10, "u"))
    assert st == "FETCHED"
    def bad(p): raise RuntimeError("down")
    t2, st2, _ = NL.fetch_text_cached("/x/y.csv", str(tmp_path), bad)
    assert t2 == t and st2.startswith("CACHED")
    t3, st3, _ = NL.fetch_text_cached("/x/other.csv", str(tmp_path), bad)
    assert t3 is None and st3.startswith("UNAVAILABLE")


# ------------------------------------------------------------------ sector dashboard
def test_stock_metrics_flags():
    up = SEC.stock_metrics(frame(drift=0.003, last_jump=0.04, last_vol_mult=3))
    assert "breakout" in up["flags"] and "volume_expansion" in up["flags"] and up["relvol"] == pytest.approx(3.0, rel=0.05)
    dn = SEC.stock_metrics(frame(drift=-0.003, last_jump=-0.04, last_vol_mult=2.5, seed=2))
    assert "breakdown" in dn["flags"] and "bearish" in dn["flags"]
    quiet = SEC.stock_metrics(frame(drift=0.0, last_jump=0.0, last_vol_mult=0.4, seed=3))
    assert quiet is not None and quiet["relvol"] == pytest.approx(0.4, rel=0.05)
    assert SEC.stock_metrics(frame(n=10)) is None


def test_sector_build_counts_and_click_through_list():
    frames = {"A": frame(last_jump=0.03, last_vol_mult=2, seed=1), "B": frame(last_jump=-0.02, seed=2), "C": frame(last_jump=0.01, seed=3)}
    members = {"IT": {"id": "IT", "name": "IT", "members": ["A", "B", "C", "ZZZ"], "source": "x", "status": "FETCHED", "index_id": "NIFTYIT"},
               "EMPTY": {"id": "EMPTY", "name": "Empty", "members": [], "source": "UNAVAILABLE", "status": "none", "index_id": None}}
    out, mets = SEC.build(frames, members, {"A": "Alpha Ltd"}, {"NIFTYIT": {"p": 35000.0, "chg_pct": 0.5, "d": "2026-12-11"}})
    s = out["sectors"][0]
    assert s["advances"] == 2 and s["declines"] == 1 and s["constituents_total"] == 4 and s["constituents_with_data"] == 3
    assert s["index_value"] == 35000.0 and s["strongest"][0]["symbol"] == "A" and s["weakest"][0]["symbol"] == "B"
    assert s["stocks"][0]["symbol"] == "A" and s["stocks"][0]["name"] == "Alpha Ltd"      # full constituent list is present
    e = out["sectors"][1]
    assert e["available"] is False and e["stocks"] == []                                   # no constituents -> says so, no zero-filled numbers


def test_sector_without_official_index_has_no_invented_index_value():
    frames = {"A": frame(seed=1), "B": frame(seed=2)}
    out, _ = SEC.build(frames, {"X": {"id": "X", "name": "X", "members": ["A", "B"], "source": "s", "status": "derived", "index_id": None}})
    assert out["sectors"][0]["index_value"] is None and "no official index" in out["sectors"][0]["index_source"]


# ------------------------------------------------------------------ bhavcopy + F&O master
def bhav_text():
    hdr = "TradDt,BizDt,Sgmt,FinInstrmTp,TckrSymb,XpryDt,StrkPric,OptnTp,ClsPric,SttlmPric,UndrlygPric,OpnIntrst,ChngInOpnIntrst,TtlTradgVol,TtlTrfVal,NewBrdLotQty"
    rows = []
    e1, e2 = "2026-12-29", "2027-01-27"
    for sym, spot, lot, foi, fchg in (("RELIANCE", 1500.0, 500, 8_000_000, 900_000), ("TCS", 4000.0, 175, 3_000_000, -300_000), ("HDFCBANK", 1700.0, 550, 5_000_000, 1000)):
        rows.append(f"2026-12-11,2026-12-11,FO,STF,{sym},{e1},,,{spot * 1.002},{spot},{spot},{foi},{fchg},50000,1,{lot}")
        for e in (e1, e2):
            for k in [spot * m for m in (0.96, 0.98, 1.0, 1.02, 1.04)]:
                k = round(k / 20) * 20
                dist = abs(k - spot) / spot
                rows.append(f"2026-12-11,2026-12-11,FO,STO,{sym},{e},{k},CE,{max(5, spot * 0.02 - (k - spot) * 0.4):.2f},0,{spot},{int(40000 * (1.2 - dist * 10))},500,{int(3000 * (1.2 - dist * 10))},1,{lot}")
                rows.append(f"2026-12-11,2026-12-11,FO,STO,{sym},{e},{k},PE,{max(5, spot * 0.02 + (k - spot) * 0.4):.2f},0,{spot},{int(60000 * (1.2 - dist * 10))},500,{int(3000 * (1.2 - dist * 10))},1,{lot}")
    rows.append("2026-12-11,2026-12-11,FO,IDF,NIFTY,2026-12-30,,,25000,25000,25000,100000,100,1000,1,65")
    return hdr + "\n" + "\n".join(rows) + "\n"


def test_bhav_parse_and_futures_oi_and_chain_stats():
    b = NL.parse_bhav(bhav_text())
    asof = dt.date(2026, 12, 11)
    f = FNO.futures_stats(b, "RELIANCE", asof)
    assert f["oi"] == 8_000_000 and f["chg_oi"] == 900_000 and f["expiry"] == "2026-12-29" and f["oi_chg_pct"] == pytest.approx(900000 / 7_100_000 * 100, abs=0.01)
    ch = FNO.chain_stats(b, "RELIANCE", 1500.0, asof)
    assert ch["expiry"] == "2026-12-29" and ch["strikes"] == 5 and ch["atm_strike"] == 1500 and ch["put_oi"] > ch["call_oi"] and ch["pcr"] > 1
    assert ch["max_pain"] in [1440, 1480, 1500, 1520, 1560] and ch["atm_call_close"] > 0
    assert FNO.futures_stats(b, "NIFTY", asof) is None                                  # index rows are excluded from the stock functions


def test_universe_changes_detected_between_runs():
    stocks, _ = FNO.universe(NL.parse_lots(LOTS), None)
    snap = FNO.universe_snapshot(stocks, "2026-12-01")
    nxt = LOTS.replace("TCS, 175, 175, 175", "TCS, 150, 150, 150").replace("HDFC BANK LIMITED,HDFCBANK, 550, 550, 550,\n", "INFOSYS LTD,INFY, 400, 400, 400,\n")
    _, ch = FNO.universe(NL.parse_lots(nxt), snap)
    assert ch["added"] == ["INFY"] and ch["removed"] == ["HDFCBANK"] and ch["lot_changed"] == [{"symbol": "TCS", "from": 175, "to": 150}]


def test_monthly_expiry_is_last_tuesday_and_holiday_adjusted():
    assert FNO.monthly_expiry(2026, 12) == dt.date(2026, 12, 29)
    assert FNO.monthly_expiry(2026, 12, holidays=["2026-12-29"]) == dt.date(2026, 12, 28)


def master_for(frames):
    b = NL.parse_bhav(bhav_text())
    mets = {s: SEC.stock_metrics(df) for s, df in frames.items()}
    return b, FNO.build_master(NL.parse_lots(LOTS)["stocks"], mets, {}, {"RELIANCE": "Oil Gas & Consumable Fuels"}, {}, b, dt.date(2026, 12, 11))


BULL = lambda: {"RELIANCE": frame(drift=0.003, last_jump=0.045, last_vol_mult=3, seed=1, px=1500.0)}
BEAR = lambda: {"TCS": frame(drift=-0.003, last_jump=-0.04, last_vol_mult=2.5, seed=2, px=4000.0)}


def test_master_scores_ranks_and_flags_missing_data():
    b, rec = master_for({**BULL(), **BEAR()})
    by = {r["symbol"]: r for r in rec}
    assert by["RELIANCE"]["setup"] == "BULLISH" and by["RELIANCE"]["buildup"] == "LONG_BUILDUP" and by["RELIANCE"]["rank"] == 1
    assert by["RELIANCE"]["lot_size"] == 500 and by["RELIANCE"]["futures_oi"] == 8_000_000 and by["RELIANCE"]["option_chain"]["pcr"] > 1
    assert by["RELIANCE"]["futures_available"] and by["RELIANCE"]["options_available"] and by["RELIANCE"]["expiry_source"].startswith("NSE")
    assert by["TCS"]["setup"] == "BEARISH"
    assert by["HDFCBANK"]["setup"] == "NO DATA" and by["HDFCBANK"]["score"] is None and by["HDFCBANK"]["rank"] is None   # never scored without prices


def test_master_without_bhavcopy_leaves_oi_fields_empty():
    mets = {"RELIANCE": SEC.stock_metrics(BULL()["RELIANCE"])}
    rec = FNO.build_master(NL.parse_lots(LOTS)["stocks"], mets, {}, {}, {}, None, dt.date(2026, 12, 11))
    r = [x for x in rec if x["symbol"] == "RELIANCE"][0]
    assert r["futures_oi"] is None and r["option_chain"] is None and r["expiry_source"].startswith("COMPUTED")


# ------------------------------------------------------------------ automatic stock-options paper trading
def new_ledger(path, cash="300000"):
    L = Ledger(str(path)).load([])
    L.create_account("IN-FNO-OPT", "F&O stock options (auto)", "INR", cash, [FP.STRATEGY_ID])
    return L


def force(rec, sym, sc):
    for r in rec:
        if r["symbol"] == sym:
            r["score"] = sc


def test_auto_options_buys_call_on_bullish_with_risk_sizing_and_costs(tmp_path):
    b, rec = master_for(BULL()); force(rec, "RELIANCE", 7)
    L = new_ledger(tmp_path / "l.json")
    acts = FP.run(L, "IN-FNO-OPT", rec, b, dt.date(2026, 12, 11), "2026-12-11")
    pos = L.account("IN-FNO-OPT")["positions"]
    assert len(pos) == 1, acts
    name, p = next(iter(pos.items()))
    assert name.startswith("RELIANCE 29DEC26") and name.endswith("CE") and p["option"]["opt"] == "CE"
    assert int(float(p["qty"])) % 500 == 0 and float(p["fees"]) > 0 and p["stop"] and p["target"]
    assert float(p["target"]) - float(p["avg_price"]) == pytest.approx(2 * (float(p["avg_price"]) - float(p["stop"])), rel=0.02)     # 1:2
    assert float(p["qty"]) * float(p["avg_price"]) * FP.PARAMS["stop_pct"] <= 300000 * FP.PARAMS["risk_pct"] * 1.05
    assert L.account("IN-FNO-OPT")["realized_pnl"] == "0"


def test_auto_options_buys_put_on_bearish_and_never_opens_without_bhavcopy(tmp_path):
    b, rec = master_for(BEAR()); force(rec, "TCS", -7)
    L = new_ledger(tmp_path / "l.json")
    FP.run(L, "IN-FNO-OPT", rec, b, dt.date(2026, 12, 11), "2026-12-11")
    assert next(iter(L.account("IN-FNO-OPT")["positions"])).endswith("PE")
    L2 = new_ledger(tmp_path / "l2.json")
    acts = FP.run(L2, "IN-FNO-OPT", rec, None, dt.date(2026, 12, 11), "2026-12-11")
    assert not L2.account("IN-FNO-OPT")["positions"] and "never modelled" in acts[-1]


def test_auto_options_exits_on_stop_and_does_not_rebuy_immediately(tmp_path):
    b, rec = master_for(BULL()); force(rec, "RELIANCE", 7)
    L = new_ledger(tmp_path / "l.json")
    FP.run(L, "IN-FNO-OPT", rec, b, dt.date(2026, 12, 11), "2026-12-11")
    name = next(iter(L.account("IN-FNO-OPT")["positions"]))
    entry = float(L.account("IN-FNO-OPT")["positions"][name]["avg_price"])
    b2 = b.copy()
    m = (b2.sym == "RELIANCE") & (b2.kind == "OPT") & (b2.opt == "CE") & (b2.strike == 1500.0) & (b2.expiry == dt.date(2026, 12, 29))
    b2.loc[m, "close"] = entry * 0.5
    FP.run(L, "IN-FNO-OPT", rec, b2, dt.date(2026, 12, 12), "2026-12-12")
    t = [x for x in L.state["trades"] if x["account"] == "IN-FNO-OPT"][-1]
    assert float(t["pnl"]) < 0 and "stop-loss" in t["reason"]
    assert not L.account("IN-FNO-OPT")["positions"]                      # cooldown: no immediate re-entry on the same stock


def test_new_accounts_exist_and_are_separate():
    ids = [a["id"] for a in C.DEFAULT_ACCOUNTS]
    assert {"IN-SWING", "IN-FNO-OPT", "IN-MANUAL", "IN-MANUAL-OPT", "IN-OPTIONS"} <= set(ids)
    assert len(ids) == len(set(ids))
    assert not any("LIVE" in i or "REAL" in i for i in ids)                  # no paper account can be mistaken for a real one


# ------------------------------------------------------------------ the whole daily step, NSE downloads replaced by synthetic files
def test_run_universe_end_to_end(tmp_path, monkeypatch):
    from engine import run as R, instruments as INS
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as z:
        z.writestr("BhavCopy_NSE_FO_0_0_0_20261211_F_0000.csv", bhav_text())

    def text(path):
        if path.endswith("fo_mktlots.csv"): return LOTS, "u"
        if path.endswith("ind_nifty500list.csv"): return N500, "u"
        raise RuntimeError("HTTP 404")
    def raw(path):
        if "20261211" in path: return zbuf.getvalue(), "u"
        raise RuntimeError("HTTP 404")
    monkeypatch.setattr(NL, "_get_text", text)
    monkeypatch.setattr(NL, "_get_bytes", raw)
    site = R.Site(str(tmp_path / "site"))
    L = site.ledger()
    assert "IN-FNO-OPT" in L.state["accounts"] and "IN-MANUAL-OPT" in L.state["accounts"]
    clean = {"RELIANCE": BULL()["RELIANCE"], "TCS": BEAR()["TCS"], "HDFCBANK": frame(seed=5, px=1700.0), "LT": frame(seed=6), "ULTRACEMCO": frame(seed=7), "PAGEIND": frame(seed=8)}
    master = INS.master(INS.nse_equity_rows(list(clean), {"RELIANCE": "Oil Gas & Consumable Fuels"}))
    M = {"master": master, "sectors": {}}
    acts = R.run_universe(site, L, M, clean, {"state": "BULL"}, "2026-12-11", "OK", False, {"ban": {"status": "FETCHED", "symbols": []}})
    api = lambda n: json.load(open(os.path.join(site.path, "api", n)))
    sec, fno, perf = api("sectors.json"), api("fno_master.json"), api("performance.json")
    assert {"IT", "Cement", "Infrastructure", "Textiles"} <= {s["name"] for s in sec["sectors"]} and sec["stocks_with_data"] == 6
    assert fno["available"] and fno["universe"]["count"] == 3 and fno["contracts_same_day_as_prices"] is True
    assert {r["symbol"] for r in fno["stocks"]} == {"RELIANCE", "TCS", "HDFCBANK"}                  # the list is NSE's, not ours
    top = fno["stocks"][0]
    assert top["rank"] == 1 and top["lot_size"] and top["futures_oi"] and top["option_chain"]["pcr"]
    assert os.path.exists(os.path.join(site.path, "api", "fno_chain", "RELIANCE.json")) and os.path.exists(os.path.join(site.data, "fno_universe.json"))
    assert isinstance(acts["IN-FNO-OPT"], list)
    assert set(perf["categories"]) == {"auto_equity", "auto_foreign_equity", "auto_options"} and "real_equity" in perf["not_here"]
    # second run with NSE unreachable: lists come from the cache and say so; no crash; no new options trades
    def down(p): raise RuntimeError("down")
    monkeypatch.setattr(NL, "_get_text", down)
    monkeypatch.setattr(NL, "_get_bytes", down)
    acts2 = R.run_universe(site, L, M, clean, {"state": "BULL"}, "2026-12-11", "OK", False, {"ban": {"status": "x", "symbols": []}})
    fno2 = api("fno_master.json")
    assert fno2["sources"]["lot_list"].startswith("CACHED") and fno2["contracts_date"] is None and fno2["stocks"][0]["futures_oi"] is None
    assert any("never modelled" in a for a in acts2["IN-FNO-OPT"])


def test_parse_lots_handles_bare_carriage_returns():
    from engine import nse_lists as N
    txt = "UNDERLYING,SYMBOL,DEC-2026,JAN-2027\r\rIndices\r\rNifty 50,NIFTY,75,75\rIndividual Securities\rRELIANCE,RELIANCE,500,500\r"
    out = N.parse_lots(txt)
    assert any(s["symbol"] == "RELIANCE" for s in out["stocks"])
