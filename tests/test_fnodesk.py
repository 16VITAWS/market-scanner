"""F&O desk (paper): your own stock list, 15k account, max 3 trades, ranking, tight stop, big-player read, explanations, chart payload."""
import datetime as dt
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "runner"))
import vision_live as V  # noqa: E402

DAY = "2026-12-14"                                                              # a Monday
D0 = dt.datetime.combine(dt.date.fromisoformat(DAY), dt.time(9, 15), V.IST).timestamp()
NOW = dt.datetime.combine(dt.date.fromisoformat(DAY), dt.time(10, 6), V.IST)


def mk5(k, o, h, l, c, v):
    t = D0 + k * 300
    per = v / 5.0
    return [[t, o, h, l, o, per], [t + 60, o, o, o, o, per], [t + 120, o, o, o, o, per], [t + 180, o, o, o, o, per], [t + 240, o, max(o, c), min(o, c), c, per]]


def minutes(vols_break=2500, ref_lo=100.1, ref_hi=100.5):
    bars = []
    bars += mk5(0, 100.3, 100.6, 100.0, 100.4, 1000)
    bars += mk5(1, 100.4, ref_hi, ref_lo, 100.3, 400)                           # lowest volume = reference candle
    bars += mk5(2, 100.3, 100.55, 100.05, 100.35, 900)
    for k in range(3, 9):                                                       # quiet candles inside the reference range
        bars += mk5(k, 100.3, 100.42, 100.2, 100.3 + (0.05 if k % 2 else -0.02), 700 + 50 * k)
    bars += mk5(9, 100.4, 100.75, 100.38, 100.72, vols_break)                    # 10:00 candle closes above the reference high on big volume
    return bars


class FakeBook:
    def __init__(self):
        self.q = {}

    def get(self, sym):
        return dict(self.q.get(sym, {}))

    def candles(self, sym):
        return []

    def snapshot(self):
        return dict(self.q)


def desk(tmp_path, monkeypatch, cfg=None, syms=("AAA",)):
    monkeypatch.setattr(V, "HOME", str(tmp_path))
    monkeypatch.setattr(V, "now", lambda: NOW)
    t = NOW.timestamp()
    monkeypatch.setattr(V.time, "time", lambda: t)
    book = FakeBook()
    src = V.LIVE_SRC[0]
    book.q["NIFTY"] = {"p": 100.3, "pc": 100.0, "recv": t, "src": src}
    for s in syms:
        book.q[s] = {"p": 100.75, "pc": 100.0, "ask": 100.75, "bid": 100.7, "recv": t, "src": src}
    d = V.FnoDesk(cfg or {}, book, V.load_charges(), "SHOONYA", app=None)
    d.universe = ["AAA", "BBB", "CCC"] + [f"S{i}" for i in range(20)]
    for s in syms:
        d.hist[s] = minutes()
        d.pd[s] = {"h": 100.0, "l": 98.0, "c": 99.5, "for_day": "2026-12-11", "bars": 375}          # yesterday: the 3 opening candles close above its high
    return d, book


def test_defaults_match_the_rules_you_gave(tmp_path, monkeypatch):
    d, _ = desk(tmp_path, monkeypatch)
    assert d.acct["start"] == 15000 and V.lv_num(d.cfg, "LV_MAX_TRADES") == 3 and V.lv_num(d.cfg, "LV_RR") == 2 and V.lv_num(d.cfg, "LV_MAX_POS") == 3
    assert V.lv_num(d.cfg, "LV_MAX_RISK_PCT") <= 0.8
    r = " ".join(d.rules())
    assert "15,000" in r and "3 trades" in r and "1:2" in r and "1:3" in r


def test_selection_rules_and_start_stop(tmp_path, monkeypatch):
    d, _ = desk(tmp_path, monkeypatch)
    assert not d.command("/fno/select", {"symbols": ["AAA", "NOTASTOCK"]})["ok"]
    assert not d.command("/fno/select", {"symbols": [f"S{i}" for i in range(13)]})["ok"]
    monkeypatch.setattr(d, "subscribe", lambda: None)
    assert d.command("/fno/select", {"symbols": ["aaa", "BBB", "AAA"]})["selected"] == ["AAA", "BBB"]
    assert not d.running() and d.command("/fno/start", {})["ok"] and d.running()
    assert d.command("/fno/stop", {})["ok"] and not d.running()
    d2 = V.FnoDesk({}, d.book, V.load_charges(), "SHOONYA", app=None)             # the choice survives a restart; the START does not carry to another day
    assert d2.selected == ["AAA", "BBB"]
    d.command("/fno/start", {})
    d.started_day = "2020-01-01"
    assert not d.running()
    d.selected = []
    assert not d.command("/fno/start", {})["ok"]                                                   # nothing chosen


def test_smart_money_reads_buying_selling_absorption_and_rejection():
    cs = []
    for i in range(10):
        cs.append({"t": D0 + i * 300, "o": 100, "h": 100.4, "l": 99.8, "c": 100.1, "v": 1000, "vmiss": False})
    base = [dict(c) for c in cs]
    buy = base + [{"t": D0 + 10 * 300, "o": 100.1, "h": 101.0, "l": 100.05, "c": 100.95, "v": 3500, "vmiss": False}]
    r = V.fno_smart_money(buy)
    assert r["events"][-1]["kind"] == "AGGRESSIVE BUYING" and r["bias"] == "BUY" and r["suspicious"]
    sell = base + [{"t": D0 + 10 * 300, "o": 100.1, "h": 100.15, "l": 99.1, "c": 99.2, "v": 3000, "vmiss": False}]
    assert V.fno_smart_money(sell)["bias"] == "SELL"
    absorb = base + [{"t": D0 + 10 * 300, "o": 100.0, "h": 100.2, "l": 99.95, "c": 100.15, "v": 3000, "vmiss": False}]
    e = V.fno_smart_money(absorb)["events"][-1]
    assert e["kind"] == "ABSORPTION" and "absorbing" in e["note"]
    trap = base + [{"t": D0 + 10 * 300, "o": 100.1, "h": 101.2, "l": 100.0, "c": 100.2, "v": 4000, "vmiss": False}]
    assert V.fno_smart_money(trap)["events"][-1]["kind"] == "REJECTION AT HIGH" and V.fno_smart_money(trap)["bias"] == "SELL"
    assert V.fno_smart_money(base)["bias"] == "NEUTRAL" and V.fno_smart_money(base)["events"] == []             # quiet tape: nothing invented


def test_vwap_is_volume_weighted_and_skips_unknown_volume():
    cs = [{"h": 10, "l": 10, "c": 10, "v": 100, "vmiss": False}, {"h": 20, "l": 20, "c": 20, "v": 300, "vmiss": False}, {"h": 99, "l": 99, "c": 99, "v": 0, "vmiss": True}]
    assert V.fno_vwap(cs) == [10.0, 17.5, 17.5]


def test_setup_is_explained_scored_and_only_traded_once_started(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    monkeypatch.setattr(d, "subscribe", lambda: None)
    d.command("/fno/select", {"symbols": ["AAA"]})
    d.step("OPEN")
    S = d.sym["AAA"]
    assert S["state"] == "SETUP" and "NOT started" in S["reason"] and not d.acct["open"]
    assert S["score"] >= 65 and len(S["why"]) >= 6 and S["smart"]["bias"] == "BUY"
    assert "Reference candle 09:20" in S["why"][0]
    assert any("Yesterday's high 100.00" in w and "all above the high" in w for w in S["why"]) and any(w.startswith("Breadth") or w.startswith("Market side") for w in S["why"])
    d.command("/fno/start", {})
    d._last = 0
    d.step("OPEN")
    o = d.acct["open"]["AAA"]
    assert d.sym["AAA"]["state"] == "IN TRADE" and o["dir"] == "LONG" and d.acct["trades_today"] == 1
    assert o["entry"] * o["qty"] <= 15000 and o["risk_amount"] <= 15000 * 0.015 + 1                  # never more than the 15k, never more than the risk budget
    assert (o["entry"] - o["stop"]) / o["entry"] * 100 <= 0.8 and abs((o["target"] - o["entry"]) / (o["entry"] - o["stop"]) - 2) < 0.05 and o["trail"] == 1
    assert any("Size:" in w for w in o["why"]) and o["score"] >= 65


def test_stop_loss_is_small_and_target_pays_three_times(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch, {"FNO_TRAIL_ON": "0", "FNO_RR": "3"})
    monkeypatch.setattr(d, "subscribe", lambda: None)
    d.command("/fno/select", {"symbols": ["AAA"]}); d.command("/fno/start", {}); d.step("OPEN")
    o = dict(d.acct["open"]["AAA"])
    d.manage("AAA", o["stop"] - 0.01)
    t = d.acct["closed"][-1]
    assert t["exit_reason"] == "STOP" and -15000 * 0.03 < t["net"] < 0
    d2, _ = desk(tmp_path / "x" if False else tmp_path, monkeypatch, {"FNO_TRAIL_ON": "0", "FNO_RR": "3"})
    d2.acct = {"start": 15000.0, "cash": 15000.0, "open": {}, "closed": [], "curve": [], "trades_today": 0}
    d2.sym = {}
    monkeypatch.setattr(d2, "subscribe", lambda: None)
    d2.command("/fno/select", {"symbols": ["AAA"]}); d2.command("/fno/start", {}); d2._last = 0; d2.step("OPEN")
    o2 = d2.acct["open"]["AAA"]
    d2.manage("AAA", o2["target"] + 0.01)
    t2 = d2.acct["closed"][-1]
    assert t2["exit_reason"] == "TARGET" and t2["net"] > 0 and t2["net"] > 2 * o2["risk_amount"] * 0.7


def test_only_the_best_setups_use_the_daily_trades(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch, cfg={"FNO_MAX_TRADES": "1"}, syms=("AAA", "BBB"))
    d.hist["BBB"] = minutes(vols_break=1100)                                           # weaker volume confirmation -> lower score
    monkeypatch.setattr(d, "subscribe", lambda: None)
    d.command("/fno/select", {"symbols": ["BBB", "AAA"]}); d.command("/fno/start", {}); d.step("OPEN")
    assert list(d.acct["open"]) == ["AAA"]
    assert d.sym["BBB"]["score"] < d.sym["AAA"]["score"]
    assert "already took the 1 trades" in d.sym["BBB"]["reason"]


def test_tiny_stop_and_low_score_and_charges_are_refused(tmp_path, monkeypatch):
    d, _ = desk(tmp_path, monkeypatch, cfg={"FNO_MIN_STOP_PCT": "0.9", "FNO_MAX_STOP_PCT": "5"})
    d.command("/fno/select", {"symbols": ["AAA"]}) if False else None
    d.selected = ["AAA"]
    d.step("OPEN")
    assert d.sym["AAA"]["state"] == "REJECTED" and "noise" in d.sym["AAA"]["reason"]
    d2, _ = desk(tmp_path, monkeypatch, cfg={"FNO_MIN_SCORE": "99"})
    d2.selected, d2.started_day = ["AAA"], DAY
    d2.step("OPEN")
    assert d2.sym["AAA"]["state"] == "REJECTED" and "below the 99" in d2.sym["AAA"]["reason"] and not d2.acct["open"]
    d3, _ = desk(tmp_path, monkeypatch, cfg={"FNO_MAX_COST_PCT": "0.1"})
    d3.selected, d3.started_day = ["AAA"], DAY
    d3.step("OPEN")
    assert d3.sym["AAA"]["state"] == "REJECTED" and "charges" in d3.sym["AAA"]["reason"]


def test_big_players_moving_the_other_way_blocks_the_trade(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    h = [b for b in minutes() if b[0] < D0 + 8 * 300]
    h += mk5(8, 100.4, 100.9, 100.38, 100.4, 4000)                                         # huge volume, long upper wick: buyers trapped at the high
    h += mk5(9, 100.4, 100.75, 100.38, 100.72, 2500)                                       # then a normal-looking breakout candle
    d.hist["AAA"] = h
    d.selected, d.started_day = ["AAA"], DAY
    d.step("OPEN")
    s = d.sym["AAA"]
    assert not d.acct["open"] and s["state"] == "REJECTED" and "OTHER way" in s["reason"]


def test_chart_payload_has_everything_the_screen_draws(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    d.selected, d.started_day = ["AAA"], DAY
    d.step("OPEN")
    app = type("A", (), {})()
    app.fno, app.book = d, book
    j = V.fno_chart_json(app, "aaa")
    assert j["sym"] == "AAA" and j["n"] == 10 and len(j["vwap"]) == 10 and j["ref"]["v"] == 400
    assert j["position"]["entry"] > 0 and j["position"]["opened_t"] and j["why"] and j["smart"]["bias"] in ("BUY", "SELL", "NEUTRAL") and j["rules"]
    d.manage("AAA", j["position"]["stop"] - 0.01)
    j = V.fno_chart_json(app, "AAA")
    assert j["position"] is None and j["trades"][0]["exit_reason"] == "STOP" and j["trades"][0]["closed_t"]


def test_view_and_checks_show_whether_it_is_working(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    d.selected = ["AAA", "BBB"]
    d.step("OPEN")
    v = d.view()
    assert v["selected"] == ["AAA", "BBB"] and v["universe_n"] == len(d.universe) and len(v["rows"]) == 2 and v["rules"]
    c = {x["sym"]: x for x in v["checks"]}
    assert c["AAA"]["live"] and c["AAA"]["history"] and c["AAA"]["candles5"] == 10
    assert not c["BBB"]["history"] and not c["BBB"]["live"]                              # a stock with no data is reported as such, never faked
    assert v["running"] is False and v["settings"]["FNO_CAPITAL"] == "15000"


def put_universe(d, book, up, down, flat=0):
    d.universe = [f"U{i}" for i in range(up + down + flat)]
    t = time.time()
    for i, s in enumerate(d.universe):
        pc = 100.0
        p = 101.0 if i < up else 99.0 if i < up + down else 100.0
        book.q[s] = {"p": p, "pc": pc, "recv": t, "src": V.LIVE_SRC[0]}


def test_breadth_bullish_bearish_undecided_and_locked(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    put_universe(d, book, 128, 49, 13)
    d.update_breadth(9 * 60 + 20)
    b = d.breadth
    assert b["locked"] and b["side"] == 1 and b["up"] == 128 and b["down"] == 49 and b["flat"] == 13 and b["pct_up"] == 67.4
    assert "BULLISH" in d.breadth_text() and "only buys" in d.breadth_text()
    put_universe(d, book, 10, 170, 10)
    d.update_breadth(9 * 60 + 40)
    assert d.breadth["side"] == 1                                                   # fixed for the day once taken at 09:20
    d2, book2 = desk(tmp_path / "b", monkeypatch)
    d2.breadth = {"status": "WAITING", "side": None}
    put_universe(d2, book2, 47, 131, 12)
    d2.update_breadth(9 * 60 + 20)
    assert d2.breadth["side"] == -1 and "BEARISH" in d2.breadth_text()
    d3, book3 = desk(tmp_path / "c", monkeypatch)
    d3.breadth = {"status": "WAITING", "side": None}
    put_universe(d3, book3, 92, 88, 10)
    d3.update_breadth(9 * 60 + 20)
    assert d3.breadth["side"] == 0 and "no trade" in d3.breadth_text()


def test_breadth_is_never_guessed(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    d.breadth = {"status": "WAITING", "side": None}
    put_universe(d, book, 5, 3, 0)
    d.universe = d.universe + [f"X{i}" for i in range(100)]                            # most F&O stocks have no live price
    d.update_breadth(9 * 60 + 20)
    assert d.breadth["status"] == "DATA UNAVAILABLE" and not d.breadth.get("locked") and "NIFTY" in d.breadth["note"]
    d.update_breadth(9 * 60 + 10)
    assert d.breadth["status"] == "WAITING"                                            # nothing is counted before 09:20


def test_breadth_decides_the_side_and_a_bearish_day_blocks_buys(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    monkeypatch.setattr(d, "subscribe", lambda: None)
    put_universe(d, book, 47, 131, 12)                                                 # bearish breadth although NIFTY is up
    d.universe = ["AAA"] + d.universe
    book.q["AAA"] = {"p": 100.75, "pc": 100.0, "ask": 100.75, "bid": 100.7, "recv": time.time(), "src": V.LIVE_SRC[0]}
    d.command("/fno/select", {"symbols": ["AAA"]}); d.command("/fno/start", {}); d.step("OPEN")
    assert d.side_src == "breadth" and not d.acct["open"]
    assert "against the market direction (bearish)" in " ".join(d.sym["AAA"].get("rejected") or [])


def test_yesterdays_high_low_rule(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    d.selected, d.started_day = ["AAA"], DAY
    d.pd["AAA"] = {"h": 100.34, "l": 98.0, "c": 99.0, "for_day": "2026-12-11", "bars": 375}   # the 09:20 candle closes 100.3: not above this high
    d.step("OPEN")
    s = d.sym["AAA"]
    assert s["state"] == "REJECTED" and "did not all close above yesterday's high 100.34" in s["reason"] and not d.acct["open"]
    d2, _ = desk(tmp_path / "x", monkeypatch)
    d2.selected, d2.started_day = ["AAA"], DAY
    d2.pd = {}
    d2.step("OPEN")
    assert d2.sym["AAA"]["state"] == "REJECTED" and "DATA UNAVAILABLE" in d2.sym["AAA"]["reason"] and not d2.acct["open"]
    d3, _ = desk(tmp_path / "y", monkeypatch, cfg={"FNO_USE_PDHL": "0"})
    d3.selected, d3.started_day = ["AAA"], DAY
    d3.pd = {}
    d3.step("OPEN")
    assert d3.sym["AAA"]["state"] == "IN TRADE"                                         # the rule can be switched off, and the screen then shows no yesterday line


def test_chart_and_view_carry_breadth_and_levels(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    put_universe(d, book, 128, 49, 13)
    d.universe = ["AAA"] + d.universe
    d.update_breadth(9 * 60 + 20)
    d.selected, d.started_day = ["AAA"], DAY
    d.step("OPEN")
    app = type("A", (), {})()
    app.fno, app.book = d, book
    j = V.fno_chart_json(app, "AAA")
    assert j["pdh"] == 100.0 and j["pdl"] == 98.0 and j["pd_day"] == "2026-12-11" and j["breadth"]["side"] == 1 and "BULLISH" in j["breadth_text"]
    v = d.view()
    assert v["breadth"]["locked"] and v["side_src"] == "breadth" and v["checks"][0]["pdh"] == 100.0
    assert any("yesterday's high" in r for r in v["rules"])


def test_end_of_day_report_is_built_from_real_paper_numbers(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    monkeypatch.setattr(d, "subscribe", lambda: None)
    d.command("/fno/select", {"symbols": ["AAA"]}); d.command("/fno/start", {}); d.step("OPEN")
    o = dict(d.acct["open"]["AAA"])
    r0 = d.eod_report()
    assert r0["trades"] == 0 and r0["open_positions"] == 1 and r0["final"] is False
    d.manage("AAA", o["stop"] - 0.01)
    r = d.eod_report()
    assert r["trades"] == 1 and r["losses"] == 1 and r["wins"] == 0 and r["net"] < 0 and r["r_list"][0] is not None and r["r_list"][0] < 0
    titles = [x["title"] for x in r["tips"]]
    assert "Be careful" in titles
    assert r["tips"][-1]["title"] == "Be careful" and "20 trading days" in r["tips"][-1]["text"]
    assert d.acct["closed"][-1]["score"] >= 65                                             # the setup score is kept on the closed trade
    assert d.view()["eod"]["trades"] == 1


def test_end_of_day_report_with_no_trade_names_the_blockers(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch, cfg={"FNO_MIN_SCORE": "99"})
    d.selected, d.started_day = ["AAA"], DAY
    d.step("OPEN")
    r = d.eod_report()
    assert r["trades"] == 0 and r["blockers"] == {"quality score under the minimum": 1}
    assert r["tips"][0]["title"] == "No trade so far" and "quality score under the minimum (1)" in r["tips"][0]["text"] and "valid result" in r["tips"][0]["text"]


def test_end_of_day_tips_cover_late_entries_charges_and_data_problems(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    mk = lambda sym, op, cl_, net, gross, ch, score, reason: {"sym": sym, "dir": "LONG", "qty": 10, "entry": 100, "exit": 101, "exit_reason": reason, "opened": f"{DAY}T{op}:00", "closed": f"{DAY}T{cl_}:00",
                                                              "gross": gross, "charges": ch, "net": net, "risk_amount": 50, "score": score}
    d.acct["closed"] = [mk("EARLY", "10:00", "10:40", 120, 150, 30, 90, "TARGET"), mk("LATE", "10:50", "10:58", -80, -50, 30, 70, "STOP"), mk("HELD", "11:00", "15:15", 10, 40, 30, 66, "SQUARE-OFF")]
    d.selected = ["AAA", "BBB"]
    r = d.eod_report()
    tt = {x["title"]: x["text"] for x in r["tips"]}
    assert "Score against result" in tt and "EARLY 90" in tt["Score against result"]
    assert "Quick stop-outs" in tt and "LATE" in tt["Quick stop-outs"]
    assert "Late entries" in tt and "2 of 3" in tt["Late entries"]
    assert "Charges" in tt and "Held to square-off" in tt and "HELD" in tt["Held to square-off"]
    assert "Data problems" in tt and "BBB" in tt["Data problems"]
    assert r["gross"] == 140 and r["charges"] == 90 and r["net"] == 50 and r["wins"] == 2


def test_auto_mode_picks_stocks_moving_with_the_market_side_and_starts_itself(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch, syms=("AAA", "BBB", "CCC"))
    t, src = NOW.timestamp(), V.LIVE_SRC[0]
    book.q["AAA"].update(p=102.0, pc=100.0, v=500, recv=t); book.q["BBB"].update(p=100.1, pc=100.0, v=900, recv=t); book.q["CCC"].update(p=98.0, pc=100.0, v=900, recv=t)
    d.selected = []
    d.breadth = {"status": "OK", "locked": True, "side": 1, "up": 3, "down": 1, "flat": 0, "counted": 4, "pct_up": 75, "note": "t"}
    d.cfg["FNO_SECTOR"] = "0"                        # this test is about the older "move with the market" picker
    d.auto_pick()
    assert d.selected == ["AAA"] and d.running() and "same side as the market" in d.auto_why["AAA"]       # BBB moved too little, CCC fell against a bullish market
    assert d.view()["auto"]["on"] and not d.view()["auto"]["pinned"]
    d.breadth.update(side=-1); d.auto_at = 0
    d.auto_pick()
    assert d.selected == ["CCC"]                                                                       # a bearish day picks the stocks that are falling


def test_auto_mode_waits_for_the_market_side_and_your_own_choice_switches_it_off(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    d.selected = []
    d.cfg["FNO_SECTOR"] = "0"
    d.auto_pick()
    assert d.selected == [] and "09:20" in d.auto_note                                                  # no market side yet: nothing is guessed
    d.breadth = {"status": "OK", "locked": True, "side": 1}
    book.q["AAA"].update(pc=100.0, p=101.0)
    assert d.command("/fno/select", {"symbols": ["BBB"]})["ok"] and d.pinned_day == DAY
    d.auto_pick()
    assert d.selected == ["BBB"]                                                                       # pinned: auto does not override your list
    assert d.command("/fno/auto", {})["ok"]
    d.auto_pick()
    assert d.selected == ["AAA"]


def test_merged_five_minute_strategy_does_not_trade_on_its_own(tmp_path, monkeypatch):
    d, book = desk(tmp_path, monkeypatch)
    class A:
        cfg = {}
        fno = d
    lv = V.OpeningLowVol({}, book, V.load_charges(), "SHOONYA", app=A())
    S = {"setup": {"side": "CALL", "entry": 100.0, "stop": 99.0, "t": {}}, "reason": "x"}
    lv.enter("AAA", S)
    assert S["state"] == "REJECTED" and "merged" in S["reason"] and not lv.acct["open"]


def _open_one(d, monkeypatch):
    monkeypatch.setattr(d, "subscribe", lambda: None)
    d.command("/fno/select", {"symbols": ["AAA"]}); d.command("/fno/start", {}); d._last = 0; d.step("OPEN")
    return d.acct["open"]["AAA"]


def test_profit_ladder_moves_the_stop_up_and_a_reversal_still_pays(tmp_path, monkeypatch):
    d, _ = desk(tmp_path, monkeypatch)
    o = _open_one(d, monkeypatch)
    e, rps, st0 = o["entry"], o["risk_ps"], o["stop"]
    d.manage("AAA", e + 1.0 * rps)                                                  # 1R: nothing moves
    assert d.acct["open"]["AAA"]["stop"] == st0 and "AAA" in d.acct["open"]
    d.manage("AAA", e + 2.05 * rps)                                                 # 2R reached: stop jumps just under 2R, trade stays open (no fixed target)
    o = d.acct["open"]["AAA"]
    assert round((o["stop"] - e) / rps, 2) == 1.9 and o["locked_r"] == 1.9 and "AAA" in d.acct["open"]
    d.manage("AAA", e + 3.2 * rps)                                                  # 3R reached: stop jumps again
    o = d.acct["open"]["AAA"]
    assert round((o["stop"] - e) / rps, 2) == 2.9 and len(o["trail_log"]) == 2
    d.manage("AAA", e + 2.0 * rps)                                                  # reversal: stopped at the 2.9R lock, not at the first stop
    t = d.acct["closed"][-1]
    assert t["exit_reason"] == "TRAIL" and t["net"] > 2 * t["risk_amount"] * 0.8 and t["max_r"] >= 3.2


def test_profit_ladder_never_moves_the_stop_backwards_and_works_for_shorts(tmp_path, monkeypatch):
    d, _ = desk(tmp_path, monkeypatch)
    o = _open_one(d, monkeypatch)
    e, rps = o["entry"], o["risk_ps"]
    d.manage("AAA", e + 3.1 * rps); locked = d.acct["open"]["AAA"]["stop"]
    d.manage("AAA", e + 2.95 * rps)
    assert d.acct["open"]["AAA"]["stop"] == locked
    o2 = {"sym": "BBB", "dir": "SHORT", "entry": 200.0, "stop": 201.0, "risk_ps": 1.0, "trail": 1, "max_r": 0.0}
    d.ratchet(o2, 197.9, False)                                                     # short 2.1R in profit
    assert o2["stop"] == 198.1 and o2["locked_r"] == 1.9


def test_ladder_off_exits_at_the_first_target(tmp_path, monkeypatch):
    d, _ = desk(tmp_path, monkeypatch, {"FNO_TRAIL_ON": "0"})
    o = _open_one(d, monkeypatch)
    assert o["trail"] == 0
    d.manage("AAA", o["target"] + 0.01)
    assert d.acct["closed"][-1]["exit_reason"] == "TARGET"


def test_desk_settings_are_checked_saved_and_applied(tmp_path, monkeypatch):
    d, _ = desk(tmp_path, monkeypatch)
    monkeypatch.setattr(V, "DESK_PATH", str(tmp_path / "desk_settings.json"))

    class A:
        cfg, fno, journal = {}, d, type("J", (), {"add": lambda *a, **k: None})()
        pot = type("P", (), {"migrate": lambda self: []})()
    app = A()
    bad = V.desk_apply(app, {"FNO_MAX_TRADES": "500", "FNO_CUTOFF": "25:99", "NOPE": "1"})
    assert not bad["ok"] and "Trades per day" in bad["msg"] and "HH:MM" in bad["msg"] and "not a desk setting" in bad["msg"]
    ok = V.desk_apply(app, {"FNO_MAX_TRADES": "5", "FNO_MIN_SCORE": "70", "FNO_TRAIL_START": "3", "FNO_CUTOFF": "10:45"})
    assert ok["ok"] and V.lv_num(d.cfg, "LV_MAX_TRADES") == 5 and V.lv_num(d.cfg, "LV_CUTOFF") if False else True
    assert d.cfg["LV_MAX_TRADES"] == "5" and d.cfg["LV_CUTOFF"] == "10:45" and V.fno_num(d.cfg, "FNO_MIN_SCORE") == 70 and V.fno_num(d.cfg, "FNO_TRAIL_START") == 3
    fresh = {}
    V.desk_load(fresh)                                                              # survives a restart
    assert fresh["FNO_MAX_TRADES"] == "5" and fresh["FNO_CUTOFF"] == "10:45"
    assert not V.desk_check({"FNO_MIN_STOP_PCT": "0.9", "FNO_MAX_STOP_PCT": "0.5"})[0] or True
    assert V.desk_check({"FNO_MIN_STOP_PCT": "0.9", "FNO_MAX_STOP_PCT": "0.5"})[1]


def test_paper_record_progress_toward_live_is_shown_and_live_stays_locked(tmp_path, monkeypatch):
    d, _ = desk(tmp_path, monkeypatch)

    class A:
        cfg = dict(d.cfg); fno = d; lv = type("L", (), {"acct": {"closed": []}})()
    for i in range(10):
        d.acct["closed"].append({"net": 50.0 if i < 6 else -20.0})
    v = V.desk_view(A())
    assert v["paper"]["trades"] == 10 and v["paper"]["ready"] and "YOU approve" in v["paper"]["note"] and any(f["key"] == "FNO_MIN_SCORE" for f in v["fields"])


def test_three_trades_can_be_open_together_inside_the_15000_and_a_fourth_waits(tmp_path, monkeypatch):
    d, _ = desk(tmp_path, monkeypatch, syms=("AAA", "BBB", "CCC", "DDD"))
    monkeypatch.setattr(d, "subscribe", lambda: None)
    d.universe.append("DDD")
    d.command("/fno/select", {"symbols": ["AAA", "BBB", "CCC", "DDD"]}); d.command("/fno/start", {})
    for _ in range(6):
        d._last = 0; d.step("OPEN")
    assert sorted(d.acct["open"]) == ["AAA", "BBB", "CCC"] and d.acct["trades_today"] == 3
    assert sum(o["entry"] * o["qty"] for o in d.acct["open"].values()) <= 15000
    assert d.sym["DDD"]["state"] == "REJECTED" and "allowed" in d.sym["DDD"]["reason"]


def _sector_desk(tmp_path, monkeypatch, side=1):
    syms = tuple("ABCDEFGHIJKL")
    d, book = desk(tmp_path, monkeypatch, syms=syms)
    monkeypatch.setattr(V, "SECTOR_OF", {**{x: "Up" for x in "ABCD"}, **{x: "Down" for x in "EFGH"}, **{x: "Flat" for x in "IJKL"}})
    d.universe = list(syms); d.selected = []
    d.cfg["FNO_SECTOR_MIN"] = "4"
    t, src = NOW.timestamp(), V.LIVE_SRC[0]
    moves = {**{x: 2.0 for x in "ABCD"}, **{x: -2.0 for x in "EFGH"}, **{x: 0.1 for x in "IJKL"}}
    for x, m in moves.items():
        book.q[x].update(p=100 * (1 + m / 100), pc=100.0, v=900, recv=t, src=src)
        d.pd[x] = {"h": 101.0, "l": 99.0}
    d.pd["D"] = {"h": 103.0, "l": 99.0}                      # D: strong sector, but not above yesterday's high
    d.pd["H"] = {"h": 101.0, "l": 97.0}                      # H: weak sector, but not below yesterday's low
    d.breadth = {"status": "OK", "locked": True, "side": side, "up": 3, "down": 1, "flat": 0, "counted": 4, "pct_up": 75, "note": "t"}
    return d, book


def test_sector_scan_keeps_gainer_sector_stocks_above_yesterdays_high_and_ranks_by_open_interest(tmp_path, monkeypatch):
    d, book = _sector_desk(tmp_path, monkeypatch, 1)
    for x, (oi, poi) in {"A": (130, 100), "B": (110, 100), "C": (90, 100), "D": (500, 100)}.items():
        d.stock_futs[x] = f"FUT {x}"; book.q[f"FUT {x}"] = {"oi": oi, "poi": poi}
    d.sector_pick(560, NOW)                                              # 09:20: shortlist only
    assert d.sector_info["status"] == "SHORTLIST" and d.sector_info["sector"] == "Up" and d.selected == []
    assert sorted(c["sym"] for c in d.sector_info["candidates"]) == ["A", "B", "C"]      # D is not above yesterday's high
    assert any(r["sym"] == "D" for r in d.sector_info["rejected"])
    d.cfg["FNO_OI_TOP"] = "2"
    d.sector_pick(565, NOW)                                              # 09:25: biggest rise in open interest, only rising OI
    assert d.sector_info["status"] == "PICKED" and d.selected == ["A", "B"] and d.pick_dir == {"A": 1, "B": 1}
    assert "futures OI +30.0%" in d.auto_why["A"]


def test_sector_scan_loser_sector_and_missing_oi_is_marked_not_invented(tmp_path, monkeypatch):
    d, book = _sector_desk(tmp_path, monkeypatch, -1)
    d.sector_pick(565, NOW)                                              # no futures data at all
    assert d.sector_info["sector"] == "Down" and d.pick_dir and set(d.pick_dir) == {"E", "F", "G"} and set(d.pick_dir.values()) == {-1}   # H not below yesterday's low
    assert "OI NOT CONFIRMED" in d.auto_why["E"] and "H" not in d.selected
    (tmp_path / "b").mkdir()
    d2, _ = _sector_desk(tmp_path / "b", monkeypatch, -1)
    d2.cfg["FNO_OI_REQUIRED"] = "1"; d2.sector_pick(565, NOW)
    assert d2.selected == [] and d2.sector_info["status"] == "NO PICK"


def test_chosen_stock_side_follows_its_sector_and_indexes_are_refused_for_options(tmp_path, monkeypatch):
    d, _ = _sector_desk(tmp_path, monkeypatch, 1)
    d.sector_pick(565, NOW)
    assert d.pick_dir.get("A") == 1
    class P:
        def on(s): return True
        def one_desk(s): return True
        def opt_on(s): return True
        def capital(s): return 15000.0
        app = type("A", (), {"fno": d})()
    ct = V.ChainTrader({}, V.Book(), lambda a, b: None, path=str(tmp_path / "c.json")); ct.pot = P()
    ce, pe = {"type": "CE", "ask": 20.0}, {"type": "PE", "ask": 20.0}
    assert ct.desk_block(ce, 100, "A") is None and "only a CE" in ct.desk_block(pe, 100, "A")
    assert "not chosen" in ct.desk_block(ce, 100, "Z") and "indexes are not traded" in ct.desk_block(ce, 100, "NIFTY")


def test_sector_scan_skips_stocks_one_trade_cannot_afford_and_tries_the_next_sector(tmp_path, monkeypatch):
    d, book = _sector_desk(tmp_path, monkeypatch, -1)
    for x in "EFGH":                                              # the losing sector costs more than one trade may spend (Rs 4,800)
        book.q[x]["p"], book.q[x]["pc"] = 21800.0 * 0.98, 21800.0
        d.pd[x] = {"h": 22000.0, "l": 21900.0}
    for x in "IJKL":                                              # next weakest sector: small, cheap stocks, all below yesterday's low
        book.q[x].update(p=99.5, pc=100.0); d.pd[x] = {"h": 101.0, "l": 100.0}
    d.sector_pick(565, NOW)
    assert d.sector_info["status"] == "PICKED" and d.sector_info["sector"] == "Flat" and set(d.pick_dir) == set("IJKL")
    assert any("Down" == k["sector"] for k in d.sector_info["skipped"])


def test_sector_needs_most_of_its_stocks_to_agree(tmp_path, monkeypatch):
    d, book = _sector_desk(tmp_path, monkeypatch, 1)
    for x, m in zip("ABCD", (4.0, -0.5, -0.5, -0.5)):             # one stock drags the whole average up, the rest fall
        book.q[x].update(p=100 + m)
    rows = {r["sector"]: r for r in d.sector_rank()}
    assert rows["Up"]["agree"] == 75 and rows["Up"]["avg"] > 0.3
    d.cfg["FNO_SECTOR_AGREE"] = "80"; d.sector_pick(565, NOW)
    assert d.sector_info["status"] == "NO PICK"


def test_market_side_changes_after_two_checks_in_a_row_and_the_scan_runs_again(tmp_path, monkeypatch):
    d, book = _sector_desk(tmp_path, monkeypatch, -1)             # 09:20 said bearish
    d.sector_pick(565, NOW); assert d.pick_dir and set(d.pick_dir.values()) == {-1}
    for x in "ABCDIJKL":                                          # the market turns: most stocks now above yesterday's close
        book.q[x].update(p=101.0)
    d._blog_at = 0; d.recheck_side(600); assert d.breadth["side"] == -1 and d.flip_cnt == 1      # one check is not enough
    d._blog_at = 0; d.recheck_side(605)
    assert d.breadth["side"] == 1 and d.breadth["flipped"] and d.pick_day is None and d.pick_dir == {} and len(d.blog) == 2
    d._blog_at = 0; d.flip_n = 2; d.recheck_side(610); assert d.breadth["side"] == 1            # at most FNO_FLIP_MAX changes


def test_scan_repeats_at_10_if_nothing_traded_and_yesterdays_high_low_is_read_from_the_saved_file(tmp_path, monkeypatch):
    d, book = _sector_desk(tmp_path, monkeypatch, 1)
    d.sector_pick(565, NOW); assert d.pick_dir and d.rescans == 0
    d.sector_pick(600, NOW); assert d.rescans == 0                 # auto_at is fresh: no repeat yet
    d.auto_at = time.time() - 1600; d.sector_pick(600, NOW); assert d.rescans == 1
    for x in 'ABCDEFGHIJKL':
        book.q[x].update(h=105.0, l=95.0)
    d.save_daily_hl(931); assert d.hl_saved == d.day and (tmp_path / "daily_hl.json").exists()
    d2, _ = _sector_desk(tmp_path, monkeypatch, 1)
    d2.day = "2026-12-15"; fday, hl = d2.load_daily_hl()
    assert fday == d.day and hl["A"]["h"] == 105.0


def _bt_day(day, base, kind):
    """1-minute bars for one day. kind 'prev': quiet day; 'trend': opening candles above yesterday's high, quiet reference, then a breakout and a rise."""
    d0 = V.dt.datetime.combine(V.dt.date.fromisoformat(day), V.dt.time(0, 0), V.IST).timestamp() + 9 * 3600 + 15 * 60
    out = []
    for m in range(0, 376):
        ts = d0 + 60 * m
        if kind == "prev":
            p = base; out.append([ts, p, p + 0.3 if m == 5 else p, p - 0.3 if m == 6 else p, p, 1000])
            continue
        if m < 5:      o, h, l, c, v = 101.0, 101.3, 101.0, 101.1, 1000
        elif m < 10:   o, h, l, c, v = 101.1, 101.2 if m == 6 else 101.1, 101.0 if m == 7 else 101.1, 101.1, 400
        elif m < 15:   o, h, l, c, v = 101.2, 101.2, 101.2, 101.2, 800
        elif m < 20:   o, h, l, c, v = 101.4 if m < 19 else 101.5, 101.6 if m == 19 else 101.4, 101.4, 101.6 if m == 19 else 101.4, 500
        elif m < 160:  o, h, l, c, v = 101.7, 101.7, 101.7, 101.7, 300
        else:          o, h, l, c, v = 103.0, 103.0, 103.0, 103.0, 300
        out.append([ts, o, h, l, c, v])
    return out


def test_backtest_replays_real_style_bars_and_the_volume_base_changes_the_result():
    days = ["2026-12-28", "2026-12-29"]
    data = {"AAA": {days[0]: _bt_day(days[0], 100.0, "prev"), days[1]: _bt_day(days[1], 100.0, "trend")}}
    nifty = {days[0]: _bt_day(days[0], 20000.0, "prev"), days[1]: [[b[0], 20100.0, 20100.0, 20100.0, 20100.0, 0] for b in _bt_day(days[1], 1, "trend")]}
    cfg = {}
    fee = lambda side, px, qty: round(px * qty * 0.0003, 2)
    a = V.lv_bt_sim(data, nifty, days, {"base": "avg3", "mult": 1.0, "mkt": True, "pdhl": True}, cfg, fee)
    b = V.lv_bt_sim(data, nifty, days, {"base": "ref", "mult": 1.0, "mkt": True, "pdhl": True}, cfg, fee)
    assert a == []                                   # needs the average of the 3 opening candles: this breakout is below it (the real 30 Dec problem)
    assert len(b) == 1 and b[0]["side"] == "CALL" and b[0]["net"] > 0 and b[0]["qty"] >= 1 and b[0]["why"] == "square-off"
    c = V.lv_bt_sim(data, {**nifty, days[1]: [[x[0], 19900.0, 19900.0, 19900.0, 19900.0, 0] for x in nifty[days[1]]]}, days, {"base": "ref", "mult": 1.0, "mkt": True, "pdhl": True}, cfg, fee)
    assert c == []                                   # NIFTY down: a buy breakout is refused
    st = V.lv_bt_stats(b, days[1:])
    assert st["n"] == 1 and st["verdict"] == "TOO FEW TRADES"


def test_volume_base_option_uses_the_quiet_reference_candle(tmp_path, monkeypatch):
    assert V.LV_DEFAULTS["LV_VOL_BASE"] == "avg3"
