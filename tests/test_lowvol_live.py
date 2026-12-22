"""Opening low-volume strategy inside the live runner (paper): reference candle, breakout rules, rejections, stops, targets, no look-ahead."""
import datetime as dt
import pathlib
import sys
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "runner"))
import vision_live as V  # noqa: E402

DAY = "2026-12-17"


def ts(h, m):
    return dt.datetime(2026, 12, 17, h, m, tzinfo=V.IST).timestamp()


class FakeBook:
    def __init__(self):
        self.bars, self.q = {}, {}

    def candles(self, sym):
        return list(self.bars.get(sym, []))

    def get(self, sym):
        return dict(self.q.get(sym, {}))

    def snapshot(self):
        return dict(self.q)


def minute_bars(h, m, o, hi, lo, c, vol):
    """one 5-minute candle expressed as five 1-minute bars (volume split evenly, high/low on the 2nd/3rd minute)."""
    t0 = ts(h, m)
    px = [o, hi, lo, c, c]
    out = []
    for i in range(5):
        out.append([t0 + i * 60, px[i] if i else o, max(px[i], o if i == 0 else px[i]), min(px[i], o if i == 0 else px[i]), px[i] if i < 4 else c, vol // 5])
    # make the 5-minute high/low exact
    out[1][2], out[2][3] = hi, lo
    out[0][1], out[4][4] = o, c
    return out


@pytest.fixture
def lv(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "HOME", str(tmp_path))
    monkeypatch.setattr(V, "now", lambda: dt.datetime(2026, 12, 17, 9, 50, tzinfo=V.IST))
    b = FakeBook()
    o = V.OpeningLowVol({}, b, V.load_charges() if hasattr(V, "load_charges") else {}, "SHOONYA")
    o.day = DAY
    b.q["NIFTY"] = {"p": 25100.0, "pc": 25000.0, "src": "shoonya-ws", "recv": time.time()}
    return o, b


def opening(b, sym, vols=(5000, 2000, 4000)):
    bars = []
    bars += minute_bars(9, 15, 100.0, 101.0, 99.5, 100.6, vols[0])
    bars += minute_bars(9, 20, 100.6, 100.9, 100.0, 100.4, vols[1])      # lowest volume -> reference: high 100.9, low 100.0
    bars += minute_bars(9, 25, 100.4, 101.2, 100.2, 101.0, vols[2])
    b.bars[sym] = bars


def live(b, sym, p, bid=None, ask=None, pc=100.0):
    b.q[sym] = {"p": p, "bid": bid or p - 0.05, "ask": ask or p + 0.05, "pc": pc, "src": "shoonya-ws", "recv": time.time()}


def test_reference_is_lowest_volume_of_first_three(lv):
    o, b = lv
    opening(b, "ABC")
    live(b, "ABC", 100.5)
    S = o.scan_symbol("ABC", 1, 0.4, ts(9, 31))
    assert S["ref"]["v"] == 2000 and S["ref"]["h"] == 100.9 and S["ref"]["l"] == 100.0
    assert S["state"] == "WATCHING"


def test_no_trading_before_0930_and_incomplete_opening_is_reported(lv):
    o, b = lv
    opening(b, "ABC")
    assert o.scan_symbol("ABC", 1, 0.4, ts(9, 27))["state"] == "OBSERVING"
    b.bars["LATE"] = minute_bars(9, 40, 100, 101, 99, 100, 5000)            # runner started late, no history
    S = o.scan_symbol("LATE", 1, 0.4, ts(9, 50))
    assert S["state"] == "NO SETUP" and "incomplete" in S["reason"]


def test_valid_bullish_breakout_enters_with_stop_at_reference_low_and_1_2_target(lv):
    o, b = lv
    opening(b, "ABC")
    b.bars["ABC"] += minute_bars(9, 30, 101.0, 101.3, 100.9, 101.2, 7000)   # closes above 100.9 on volume 7000 >= mean 3667
    live(b, "ABC", 101.2)
    S = o.scan_symbol("ABC", 1, 0.4, ts(9, 36))
    assert S["state"] == "SETUP" and S["setup"]["side"] == "CALL" and S["setup"]["stop"] == 100.0
    o.enter("ABC", S)
    pos = o.acct["open"]["ABC"]
    assert pos["dir"] == "LONG" and pos["stop"] == 100.0 and pos["qty"] >= 1
    risk = pos["entry"] - pos["stop"]
    assert abs(pos["target"] - (pos["entry"] + 2 * risk)) < 0.02
    assert set(pos["targets"]) == {"1:2", "1:3", "1:4"}
    o.manage("ABC", pos["target"] + 0.1)
    assert "ABC" not in o.acct["open"] and o.acct["closed"][0]["exit_reason"] == "TARGET" and o.acct["closed"][0]["net"] > 0


def test_stop_hit_is_a_loss_and_checked(lv):
    o, b = lv
    opening(b, "ABC")
    b.bars["ABC"] += minute_bars(9, 30, 101.0, 101.3, 100.9, 101.2, 7000)
    live(b, "ABC", 101.2)
    S = o.scan_symbol("ABC", 1, 0.4, ts(9, 36))
    o.enter("ABC", S)
    o.manage("ABC", 99.9)
    t = o.acct["closed"][0]
    assert t["exit_reason"] == "STOP" and t["net"] < 0
    assert o.stats()["trades"] == 1 and o.stats()["win_rate"] == 0.0


def test_weak_volume_false_breakout_and_wrong_direction_are_rejected(lv):
    o, b = lv
    opening(b, "ABC")
    b.bars["ABC"] += minute_bars(9, 30, 101.0, 101.3, 100.9, 101.2, 1000)   # breakout on weak volume
    live(b, "ABC", 101.2)
    S = o.scan_symbol("ABC", 1, 0.4, ts(9, 36))
    assert S["state"] == "WATCHING" and any("weak volume" in r for r in S["rejected"])
    opening(b, "DEF")
    b.bars["DEF"] += minute_bars(9, 30, 100.5, 101.4, 100.3, 100.6, 9000)  # pierces high, closes inside = false breakout
    live(b, "DEF", 100.6)
    assert any("false breakout" in r for r in o.scan_symbol("DEF", 1, 0.4, ts(9, 36))["rejected"])
    opening(b, "GHI")
    b.bars["GHI"] += minute_bars(9, 30, 101.0, 101.3, 100.9, 101.2, 9000)
    live(b, "GHI", 101.2)
    assert any("against the market direction" in r for r in o.scan_symbol("GHI", -1, -0.4, ts(9, 36))["rejected"])
    assert any("neutral" in r for r in o.scan_symbol("GHI", 0, 0.0, ts(9, 36))["rejected"])


def test_poor_risk_reward_and_cutoff(lv):
    o, b = lv
    wide = minute_bars(9, 15, 100, 101, 99, 100, 5000) + minute_bars(9, 20, 100, 103.5, 96.0, 100, 2000) + minute_bars(9, 25, 100, 101, 99, 100, 4000)
    b.bars["WIDE"] = wide                                                # reference range 96-103.5: stop ~4% away
    b.bars["WIDE"] += minute_bars(9, 30, 103.0, 104.5, 102.9, 104.4, 8000)
    live(b, "WIDE", 104.4)
    S = o.scan_symbol("WIDE", 1, 0.4, ts(9, 36))
    assert S["state"] == "REJECTED" and "poor risk-reward" in S["reason"]
    opening(b, "LATE2")
    b.bars["LATE2"] += minute_bars(11, 5, 101.0, 101.6, 100.9, 101.5, 7000)  # breakout only after 11:00
    live(b, "LATE2", 101.5)
    S = o.scan_symbol("LATE2", 1, 0.4, ts(11, 12))
    assert S["state"] == "NO SETUP" and "cutoff" in S["reason"]


def test_uncompleted_candle_is_not_used(lv):
    o, b = lv
    opening(b, "ABC")
    b.bars["ABC"] += minute_bars(9, 30, 101.0, 101.3, 100.9, 101.2, 7000)
    live(b, "ABC", 101.2)
    S = o.scan_symbol("ABC", 1, 0.4, ts(9, 33))                          # 09:30 candle still forming at 09:33
    assert S["state"] == "WATCHING"


def test_merge_prefers_exchange_history_and_aggregates_5m():
    hist = [[ts(9, 15), 100, 101, 99, 100.5, 1000], [ts(9, 16), 100.5, 102, 100, 101, 2000]]
    live_ = [[ts(9, 16), 1, 1, 1, 1, 5], [ts(9, 17), 101, 103, 100.5, 102, 3000]]
    m = V.lv_merge_minutes(hist, live_)
    c = V.lv_agg5(m)
    assert len(c) == 1 and c[0]["v"] == 6000 and c[0]["h"] == 103 and c[0]["l"] == 99 and not c[0]["vmiss"]
    assert V.lv_agg5([[ts(9, 15), 1, 1, 1, 1, None]])[0]["vmiss"] is True


def test_low_volume_strategy_is_default_and_has_priority(lv):
    o, b = lv
    assert V.lv_primary({}) is True and V.lv_primary({"INTRADAY_PRIMARY": "off"}) is False
    # a valid setup on a stock: the other algorithm must wait on it
    o.sym["TCS"] = {"state": "SETUP"}
    assert "default intraday strategy" in o.priority_for("TCS")
    o.sym["TCS"] = {"state": "WATCHING"}
    assert o.priority_for("TCS") is None           # watching only: the other algorithm is not blocked
    assert o.priority_for("TCS") is None
    # an open paper position here always has priority
    o.acct["open"]["INFY"] = {"qty": 1}
    assert "open paper position" in o.priority_for("INFY")
    # switched off in settings -> no priority
    o.cfg = {"INTRADAY_PRIMARY": "OFF"}
    assert o.priority_for("INFY") is None
    assert o.view()["default_intraday"] is False


def test_streamed_contracts_and_futures_are_listed_for_charts(monkeypatch):
    import io, zipfile
    csv = ("Exchange,Token,LotSize,Symbol,TradingSymbol,Expiry,Instrument,OptionType,StrikePrice,TickSize\n"
           "NFO,111,75,NIFTY,NIFTY29DEC26F,29-DEC-2026,FUTIDX,XX,0,0.05\n"
           "NFO,222,75,NIFTY,NIFTY29DEC2625000CE,29-DEC-2026,OPTIDX,CE,25000,0.05\n"
           "NFO,223,75,NIFTY,NIFTY29DEC2625000PE,29-DEC-2026,OPTIDX,PE,25000,0.05\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("NFO_symbols.txt", csv)

    class R:
        content = buf.getvalue()
        def raise_for_status(self): pass

    class H:
        def get(self, *a, **k): return R()

    out = V.nfo_index_options(H(), ["NIFTY"])
    fut = V.nfo_index_options.futures["NIFTY"]
    assert len(fut) == 1 and fut[0]["token"] == "111" and V.fut_sym("NIFTY", "2026-12-29") == "FUT NIFTY 2026-12-29"
    assert list(out["NIFTY"].values())[0][25000.0]["CE"]["token"] == "222"      # options still parsed

    class B:
        def snapshot(self): return {"FUT NIFTY 2026-12-29": {"p": 25010.5}, "OPT NIFTY 2026-12-29 25000 CE": {"p": 101.25}}

    class A: pass
    a = A(); a.book = B(); a.futs = {"NFO|111": "FUT NIFTY 2026-12-29"}
    a.chains = {"NIFTY": {"expiry": "2026-12-29", "atm": 25000.0, "rows": [{"strike": 25000.0}]}}
    c = V.contracts_view(a)
    assert c["futures"][0]["ltp"] == 25010.5
    row = c["options"]["NIFTY"]["rows"][0]
    assert row["ce_ltp"] == 101.25 and row["pe_ltp"] is None            # a price that has not arrived is None, never 0 or a guess


def test_feed_trouble_separates_weak_network_from_login():
    assert V.feed_trouble("NEEDS LOGIN", "", None) == (True, None)
    assert V.feed_trouble("RECONNECTING", "HTTPSConnectionPool: Read timed out", {"uid": "x"}) == (False, "SLOW")   # weak network alone: no needless re-login
    assert V.feed_trouble("DISCONNECTED", "Session Expired : Invalid Session Key", {"uid": "x"})[0] is True          # session/token error: ask for the login
    assert V.feed_trouble("LIVE", "", {"uid": "x"}) == (False, "OK")
    assert V.feed_trouble("RECONNECTING", "", None)[0] is True                                                      # no session at all


def _mini_app(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "HOME", str(tmp_path))
    monkeypatch.setattr(V, "PAPER_FILE", str(tmp_path / "live_paper.json"))
    monkeypatch.setattr(V, "OPT_FILE", str(tmp_path / "options_paper.json"))
    book = FakeBook()
    book.q["TCS"] = {"p": 110.0}
    cfg = {"PAPER_CAPITAL": "100000"}
    paper = V.Paper(100000, path=str(tmp_path / "live_paper.json"))
    paper.s["pos"]["TCS"] = {"qty": 10, "avg": 100.0, "at": "2026-12-17T10:00:00"}
    paper.s["trades"].append({"sym": "INFY", "qty": 1, "entry": 1, "exit": 2, "pnl": 50.0, "closed": "2026-12-17T11:00:00"})
    paper.s["trades"].append({"sym": "SBIN", "qty": 1, "entry": 2, "exit": 1, "pnl": -20.0, "closed": "2026-12-17T12:00:00"})
    paper.save()
    app = type("A", (), {})()
    app.cfg, app.book, app.paper, app.curve = cfg, book, paper, [1, 2]
    app.trader = type("T", (), {"strat": lambda self: {"name": "Daily signal algo"}})()
    app.opt = V.OptionsTrader(cfg, book, None, lambda *a, **k: None, path=str(tmp_path / "options_paper.json"))
    app.opt.s["trades"].append({"name": "x", "pnl": 300.0})
    app.chain_tr = V.ChainTrader(cfg, book, lambda *a, **k: None, path=str(tmp_path / "options_chain_paper.json"), journal=V.Journal(str(tmp_path / "journal.jsonl")))
    app.journal = app.chain_tr.journal
    app.lv = V.OpeningLowVol({"LV_CAPITAL": "100000"}, book, V.load_charges(), "SHOONYA", app=None)
    app.lv.acct["closed"].append({"net": 200.0})
    app.lv.acct["open"]["TCS"] = {"sym": "TCS", "dir": "SHORT", "qty": 5, "entry": 120.0}
    return app


def test_portfolio_view_adds_up_every_paper_account(tmp_path, monkeypatch):
    app = _mini_app(tmp_path, monkeypatch)
    pv = V.portfolio_view(app)
    by = {a["key"]: a for a in pv["accounts"]}
    assert by["stocks"]["realized"] == 30.0 and by["stocks"]["unrealized"] == 100.0 and by["stocks"]["open"] == 1
    assert by["lowvol"]["realized"] == 200.0 and by["lowvol"]["unrealized"] == 50.0        # short 5 @120, now 110 -> +50
    assert by["spread"]["realized"] == 300.0 and by["chain"]["trades"] == 0
    assert pv["total"]["realized"] == 530.0 and pv["total"]["unrealized"] == 150.0 and pv["total"]["net"] == 680.0
    assert pv["total"]["open"] == 2 and pv["total"]["trades"] == 4


def test_reset_paper_zeroes_everything_and_keeps_an_archive(tmp_path, monkeypatch):
    app = _mini_app(tmp_path, monkeypatch)
    app.lv.save()
    res = V.reset_paper(app)
    assert res["ok"] and "live_paper.json" in res["moved"]
    assert (tmp_path / "archive").is_dir() and any(True for _ in (tmp_path / "archive").rglob("live_paper.json"))   # old books are kept, not deleted
    pv = V.portfolio_view(app)
    assert pv["total"]["trades"] == 0 and pv["total"]["open"] == 0 and pv["total"]["net"] == 0
    assert app.paper.s["cash"] == 100000.0 and app.paper.s["trades"] == [] and app.lv.acct["closed"] == []
    assert not (tmp_path / "real_orders.json").exists()                                    # real-order history is never touched
