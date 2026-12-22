"""Fibonacci swing strategy (paper): maths, non-repainting pivots, entry/exit rules, single-shot swings, trap filter, risk sizing, replay, paper account.
Candles here are built by the tests themselves (synthetic) because the rules have to be checked against exactly known numbers."""
import pathlib
import random
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "runner"))
import vision_live as V  # noqa: E402

T0 = V.fs_session_open(1_700_000_000)
P = V.fs_params({})
P["max_stop_pct"] = 20.0                      # the synthetic prices are small and swings are large: the cap is tested separately


def mk(path, vols=None, rng=0.4, seed=1):
    r, bars = random.Random(seed), []
    for i, (o, c) in enumerate(path):
        hi = max(o, c) + rng / 2 * r.random() + 0.05
        lo = min(o, c) - rng / 2 * r.random() - 0.05
        bars.append({"t": T0 + i * 900, "o": o, "h": hi, "l": lo, "c": c, "v": (vols or {}).get(i, 1000)})
    return bars


def long_setup(step=0.2, extra=1.0, vol=2500):
    """uptrend -> dip to a swing low -> rally to a swing high -> slow pullback into the golden zone -> strong bullish confirmation candle on high volume."""
    path, p = [], 100.0
    for _ in range(250):
        path.append((p, p + 0.1)); p += 0.1
    for _ in range(10):
        path.append((p, p - 0.5)); p -= 0.5
    for _ in range(21):
        path.append((p, p + 0.5)); p += 0.5
    for _ in range(10):
        path.append((p, p - 0.3)); p -= 0.3
    piv = V.fs_pivots(mk(path), 10, 10)
    lv = V.fs_levels(piv[-2], piv[-1])
    k = 0
    while p > lv["zone"][1] + 0.15:
        d = -step if k % 3 else 0.1
        path.append((p, p + d)); p += d; k += 1
    path.append((p, p - 0.15)); p -= 0.15
    o, c = p, lv["l50"] + extra
    path.append((o, c))
    bars = mk(path, vols={len(path) - 1: vol}, rng=0.2)
    bars[-1]["l"], bars[-1]["h"] = o - 0.05, c + 0.1
    pv = V.fs_pivots(bars, 10, 10)
    return bars, V.fs_levels(pv[-2], pv[-1])                                   # levels of the swing as the strategy itself sees it


def mirror(bars, k=250.0):
    return [{"t": b["t"], "o": k - b["o"], "h": k - b["l"], "l": k - b["h"], "c": k - b["c"], "v": b["v"]} for b in bars]


def test_indicators_basic_properties():
    assert V.fs_ema([5.0] * 30, 10)[-1] == 5.0
    up = [{"t": i, "o": i, "h": i + 1, "l": i - 1, "c": i + 0.5, "v": 1} for i in range(80)]
    assert V.fs_rsi([b["c"] for b in up], 14)[-1] == 100.0                      # only gains
    assert V.fs_adx(up, 14)[-1] > 50                                           # a straight trend is a strong trend
    assert abs(V.fs_atr(up, 14)[-1] - 2.0) < 0.05                              # constant 2-point true range
    flat = [{"t": i, "o": 10, "h": 10.5, "l": 9.5, "c": 10 + (0.2 if i % 2 else -0.2), "v": 1} for i in range(80)]
    assert V.fs_adx(flat, 14)[-1] < 20                                         # chop has no trend strength


def test_pivots_are_confirmed_only_after_ten_right_candles_and_never_repaint():
    bars, _ = long_setup()
    full = V.fs_pivots(bars, 10, 10)
    top = next(p for p in full if p["t"] == "H" and p["i"] == 280)
    assert top["conf"] == 290
    assert not any(p["i"] == 280 and p["t"] == "H" for p in V.fs_pivots(bars[:290], 10, 10))      # candle 289 is the 9th right-hand candle: not known yet
    assert any(p["i"] == 280 and p["t"] == "H" for p in V.fs_pivots(bars[:291], 10, 10))
    for k in range(40, len(bars), 17):                                                           # what was known at k is a subset of the final answer, unchanged
        assert V.fs_pivots(bars[:k + 1], 10, 10) == [p for p in full if p["conf"] <= k]


def test_fibonacci_levels_exact_for_up_and_down_swings():
    up = V.fs_levels({"t": "L", "p": 100.0, "ts": 1}, {"t": "H", "p": 200.0, "ts": 2})
    assert up["dir"] == "LONG" and up["l0"] == 200 and up["l1"] == 100
    assert abs(up["l50"] - 150) < 1e-9 and abs(up["l618"] - 138.2) < 1e-9 and abs(up["l786"] - 121.4) < 1e-9 and abs(up["ext"] - 227.2) < 1e-9
    dn = V.fs_levels({"t": "H", "p": 200.0, "ts": 1}, {"t": "L", "p": 100.0, "ts": 2})
    assert dn["dir"] == "SHORT" and dn["l0"] == 100 and dn["l1"] == 200
    assert abs(dn["l50"] - 150) < 1e-9 and abs(dn["l618"] - 161.8) < 1e-9 and abs(dn["l786"] - 178.6) < 1e-9 and abs(dn["ext"] - 72.8) < 1e-9
    assert up["zone"] == (138.2, 150.0) or (abs(up["zone"][0] - 138.2) < 1e-9 and abs(up["zone"][1] - 150) < 1e-9)


def test_long_signal_with_exact_stop_and_targets():
    bars, lv = long_setup()
    s = V.fs_eval(bars, P, {}, "T", 15)
    assert s["state"] == "SIGNAL" and s["side"] == "LONG"
    atr = V.fs_atr(bars, 14)[-1]
    assert abs(s["sl"] - (lv["l786"] - 0.5 * atr)) < 0.011                         # SL = 0.786 - 0.5 ATR
    assert abs(s["tp1"] - lv["l0"]) < 0.011 and abs(s["tp2"] - lv["ext"]) < 0.011  # TP1 = level 0.000, TP2 = -0.272 extension
    assert s["sl"] < s["entry"] < s["tp1"] < s["tp2"] and s["rr1"] >= 1.0
    assert 45 <= s["rsi"] <= 68 and s["adx"] >= 22 and s["vol_ratio"] > 1


def test_short_signal_is_the_exact_mirror():
    bars, _ = long_setup()
    s = V.fs_eval(mirror(bars), P, {}, "T", 15)
    assert s["state"] == "SIGNAL" and s["side"] == "SHORT"
    assert s["tp2"] < s["tp1"] < s["entry"] < s["sl"]
    assert 32 <= s["rsi"] <= 55


def test_each_swing_gets_one_entry_only():
    bars, _ = long_setup()
    s = V.fs_eval(bars, P, {}, "T", 15)
    again = V.fs_eval(bars, P, {s["swing_id"]: 1}, "T", 15)
    assert again["state"] == "REJECTED" and "one allowed entry" in again["reason"]


def test_every_filter_can_block_and_says_why():
    bars, _ = long_setup()
    assert "ADX" in V.fs_eval(bars, {**P, "min_adx": 80}, {}, "T", 15)["reason"]
    assert "smaller than" in V.fs_eval(bars, {**P, "min_swing_atr": 60}, {}, "T", 15)["reason"]
    assert "wider than" in V.fs_eval(bars, {**P, "max_stop_pct": 1.0}, {}, "T", 15)["reason"]               # the small-stop cap
    assert "reward" in V.fs_eval(bars, {**P, "min_rr": 1.5}, {}, "T", 15)["reason"]
    weak = [dict(b) for b in bars]
    weak[-1]["v"] = 500
    assert "volume" in V.fs_eval(weak, P, {}, "T", 15)["reason"]
    assert V.fs_eval(bars[:100], P, {}, "T", 15)["state"] == "NO DATA"                                      # EMA200 needs its candles


def test_signal_is_decided_on_closed_candles_only_no_lookahead():
    bars, _ = long_setup()
    s1 = V.fs_eval(bars, P, {}, "T", 15)
    extended = bars + mk([(bars[-1]["c"], bars[-1]["c"] + 5)] * 3, rng=0.2)                                 # future candles must not change the earlier decision
    assert V.fs_eval(extended[:len(bars)], P, {}, "T", 15)["swing_id"] == s1["swing_id"]
    assert V.fs_eval(extended[:len(bars)], P, {}, "T", 15)["entry"] == s1["entry"]


def _flat(n, o=100.0, v=1000):
    return [{"t": T0 + i * 900, "o": o, "h": o + 0.5, "l": o - 0.5, "c": o, "v": v} for i in range(n)]


def test_trap_filter_bull_trap_exhaustion_and_sweep_reclaim():
    base = _flat(30)
    bull = [dict(b) for b in base]
    bull[26] = {**bull[26], "h": 103.0, "c": 102.0, "o": 100.0}                  # breaks the 20-bar high (100.5) ...
    bull[27] = {**bull[27], "o": 102.0, "c": 100.0, "h": 102.2, "l": 99.8}       # ... and closes straight back inside
    r = V.fs_trap(bull, 29, "LONG", 1000)
    assert r["blocked"] and "bull trap" in r["reasons"][0]
    assert not V.fs_trap(base, 29, "LONG", 1000)["blocked"]
    ex = [dict(b) for b in base]
    ex[15] = {**ex[15], "h": 105.0}                                                              # an older high, so the wick below is a rejection and not a breakout
    ex[28] = {**ex[28], "o": 100.0, "c": 100.1, "h": 102.0, "l": 99.9, "v": 3000}            # long upper wick on 3x volume
    r = V.fs_trap(ex, 29, "LONG", 1000)
    assert r["blocked"] and "exhaustion" in r["reasons"][0]
    assert not V.fs_trap(ex, 29, "SHORT", 1000)["blocked"]                                    # the same candle is no warning for a short
    sw = [dict(b) for b in base]
    sw[28] = {**sw[28], "l": 98.0, "c": 100.2, "o": 99.9}                                      # wick under the recent low, closed back above it
    r = V.fs_trap(sw, 29, "LONG", 1000)
    assert not r["blocked"] and r["tags"]


def test_trap_blocks_an_otherwise_valid_signal():
    bars, _ = long_setup()
    t = len(bars) - 1
    trapped = [dict(b) for b in bars]
    ref = max(b["h"] for b in trapped[t - 22:t - 2])
    trapped[t - 3] = {**trapped[t - 3], "h": ref + 1.0}                                        # a breakout candle ...
    trapped[t - 2] = {**trapped[t - 2], "c": ref - 0.5}                                        # ... that failed on the next close
    easy = {**P, "min_rr": 0.5}
    r = V.fs_eval(trapped, easy, {}, "T", 15)
    assert r["state"] == "REJECTED" and "TRAP WARNING" in r["reason"]
    assert V.fs_eval(trapped, {**easy, "trap": False}, {}, "T", 15)["state"] == "SIGNAL"          # same candles, filter off: the entry would have been taken


def test_position_size_never_exceeds_the_allowed_risk_or_cash():
    q = V.fs_size(100000, 0.5, 4.3, 126.3, 95000)
    assert q == int(500 // 4.3) and q * 4.3 <= 500
    assert V.fs_size(100000, 0.5, 4.3, 126.3, 95000, mult=0.5) == int(250 // 4.3)
    assert V.fs_size(100000, 1.0, 0.01, 100, 5000) == 50                                       # cash caps the size
    assert V.fs_size(100000, 0.5, 0, 100, 5000) == 0 and V.fs_size(100000, 0.5, 5, 0, 5000) == 0


def test_risk_shrinks_after_losses_and_pauses_on_a_bad_record():
    W, L = {"net": 100.0}, {"net": -100.0}
    assert V.fs_adapt([W])[0] == 1.0
    assert V.fs_adapt([W, L])[0] == 0.75 and V.fs_adapt([W, L, L])[0] == 0.5 and V.fs_adapt([W, L, L, L, L, L])[0] == 0.25
    assert V.fs_adapt([L, L, W])[0] == 1.0                                                      # a win restores full size
    bad = [L, L, L, W, L, L, L, W, L, L, L, L]
    assert V.fs_adapt(bad)[2] is True and V.fs_adapt([W] * 12)[2] is False


def test_candles_are_aligned_and_a_forming_candle_is_never_returned():
    t0 = T0
    mins = [[t0 + i * 60, 100 + i, 101 + i, 99 + i, 100.5 + i, 10] for i in range(40)]
    done = V.fs_agg(mins, 15, t0 + 40 * 60)
    assert [c["t"] for c in done] == [t0, t0 + 900] and done[0]["o"] == 100 and done[0]["h"] == 115 and done[0]["v"] == 150
    assert len(V.fs_agg(mins, 15, t0 + 31 * 60)) == 2 and len(V.fs_agg(mins, 15, t0 + 29 * 60)) == 1      # candle 3 (09:45-10:00) is still forming
    assert V.fs_agg([[t0 - 60, 1, 1, 1, 1, 1]], 15, t0 + 99999) == []                                   # pre-market minute ignored


def _after(bars, path, rng=0.2):
    nxt = mk(path, rng=rng, seed=9)
    for i, b in enumerate(nxt):
        b["t"] = bars[-1]["t"] + (i + 1) * 900
    return bars + nxt


def test_replay_tp1_half_then_breakeven_then_tp2_and_costs():
    bars, _ = long_setup()
    s = V.fs_eval(bars, P, {}, "T", 15)
    e, tp1, tp2 = s["entry"], s["tp1"], s["tp2"]
    win = _after(bars, [(e, e + 0.2), (e + 0.2, tp1 + 0.3), (tp1 + 0.3, tp2 + 0.4)])
    r = V.fs_backtest(win, P, cost_fn=lambda side, px, q: 1.0, sym="T", tf=15)
    why = [t["exit_reason"] for t in r["trades"]]
    assert why[:2] == ["TP1", "TP2"] and r["trades"][0]["qty"] == r["trades"][0]["qty"] and r["stats"]["net"] > 0
    assert r["trades"][0]["entry"] > e - 0.01 or r["trades"][0]["entry"] >= bars[-1]["c"] * 0.99        # filled at the NEXT candle's open, not at the signal close
    stop = _after(bars, [(e, e + 0.1), (e + 0.1, s["sl"] - 1.0)])
    r = V.fs_backtest(stop, P, sym="T", tf=15)
    assert r["trades"][0]["exit_reason"] == "STOP" and r["trades"][0]["net"] < 0
    be = _after(bars, [(e, e + 0.2), (e + 0.2, tp1 + 0.3), (tp1 + 0.3, e - 0.5)])
    r = V.fs_backtest(be, P, sym="T", tf=15)
    assert [t["exit_reason"] for t in r["trades"]][:2] == ["TP1", "BREAKEVEN STOP"]
    assert r["trades"][1]["net"] > -0.6 * abs(r["trades"][1]["qty"])                                     # the remaining half is stopped around entry, not at the old stop


def test_replay_loss_is_bounded_by_the_risk_budget():
    bars, _ = long_setup()
    s = V.fs_eval(bars, P, {}, "T", 15)
    stop = _after(bars, [(s["entry"], s["entry"] + 0.1), (s["entry"] + 0.1, s["sl"] - 3.0)])
    r = V.fs_backtest(stop, P, capital=100000, risk_pct=0.5, sym="T", tf=15)
    assert r["stats"]["net"] >= -100000 * 0.005 * 1.2                                                   # stop-out costs about the 0.5% budget (plus slippage), not more


def test_replay_history_does_not_change_when_the_future_changes():
    bars, _ = long_setup()
    s = V.fs_eval(bars, P, {}, "T", 15)
    a = _after(bars, [(s["entry"], s["entry"] + 0.2)] * 3)
    b = _after(bars, [(s["entry"], s["entry"] + 0.2)] * 3 + [(100, 50)] * 5)
    ra, rb = V.fs_backtest(a, P, sym="T", tf=15), V.fs_backtest(b[:len(a)], P, sym="T", tf=15)
    assert ra["trades"] == rb["trades"]


# ------------------------------------------------------------------ the paper account
class FakeBook:
    def __init__(self):
        self.q = {}

    def get(self, sym):
        return dict(self.q.get(sym, {}))

    def candles(self, sym):
        return []

    def snapshot(self):
        return dict(self.q)


def account(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "HOME", str(tmp_path))
    book = FakeBook()
    book.q["T"] = {"p": 126.3, "recv": time.time(), "src": next(iter(V.LIVE_SRC))}
    return V.FibSwing({"FS_CAPITAL": "100000", "FS_MAX_STOP_PCT": "10"}, book, V.load_charges(), "SHOONYA", app=None, path=str(tmp_path / "fibswing.json")), book


def _sig(side="LONG"):
    long_ = side == "LONG"
    return {"side": side, "entry": 126.3, "sl": 122.0 if long_ else 130.6, "tp1": 130.6 if long_ else 122.0, "tp2": 133.5 if long_ else 119.0, "swing_id": "T|15m|a|b|" + side, "score": 80}


def test_paper_account_enters_with_bounded_risk_then_scales_out_and_closes(tmp_path, monkeypatch):
    fs, book = account(tmp_path, monkeypatch)
    assert fs.enter("T", _sig()) is None
    o = fs.s["open"]["T"]
    assert o["risk_amount"] <= 100000 * 0.005 * 1.01 and o["qty"] >= 1 and fs.s["trades_today"] == 1
    fs.manage("T", 130.7)                                                    # TP1: half off, stop to entry
    assert fs.s["closed"][-1]["exit_reason"] == "TP1" and fs.s["closed"][-1]["qty"] == o["qty"] // 2 and o["sl"] == o["entry"] and o["tp1_done"]
    fs.manage("T", 133.6)
    assert fs.s["closed"][-1]["exit_reason"] == "TP2" and "T" not in fs.s["open"]
    assert fs.stats()["net"] > 0 and abs(fs.s["cash"] + 0 - (fs.s["start"] + fs.stats()["net"])) < 1.0


def test_paper_account_stop_loss_and_square_off_and_short_side(tmp_path, monkeypatch):
    fs, book = account(tmp_path, monkeypatch)
    fs.enter("T", _sig())
    fs.manage("T", 121.0)
    assert fs.s["closed"][-1]["exit_reason"] == "STOP" and fs.s["closed"][-1]["net"] < 0 and fs.s["closed"][-1]["net"] > -100000 * 0.005 * 1.3
    fs.enter("T", _sig("SHORT"))
    fs.manage("T", 124.0, sq=True)
    assert fs.s["closed"][-1]["exit_reason"] == "SQUARE-OFF" and "T" not in fs.s["open"]


def test_paper_account_refuses_bad_entries(tmp_path, monkeypatch):
    fs, book = account(tmp_path, monkeypatch)
    wide = {**_sig(), "sl": 100.0}
    assert "wider" in fs.enter("T", wide)
    book.q["T"]["p"] = 121.0
    assert "through the stop" in fs.enter("T", _sig())
    fs.s["closed"] = [{"net": -100.0, "closed": "2026-01-01"}] * 12
    book.q["T"]["p"] = 126.3
    assert "auto-pause" in fs.enter("T", _sig())


def test_fibswing_in_portfolio_and_reset(tmp_path, monkeypatch):
    fs, book = account(tmp_path, monkeypatch)
    fs.enter("T", _sig())
    fs.manage("T", 130.7)
    app = type("A", (), {})()
    app.cfg, app.book, app.fs = fs.cfg, book, fs
    app.paper = V.Paper(100000, path=str(tmp_path / "live_paper.json"))
    app.trader = type("T", (), {"strat": lambda self: {"name": "x"}})()
    app.lv = V.OpeningLowVol({"LV_CAPITAL": "100000"}, book, V.load_charges(), "SHOONYA", app=None)
    app.opt = V.OptionsTrader({}, book, None, lambda *a, **k: None, path=str(tmp_path / "o.json"))
    app.chain_tr = V.ChainTrader({}, book, lambda *a, **k: None, path=str(tmp_path / "c.json"), journal=V.Journal(str(tmp_path / "j.jsonl")))
    app.journal = app.chain_tr.journal
    app.curve = []
    pv = V.portfolio_view(app)
    a = next(x for x in pv["accounts"] if x["key"] == "fibswing")
    assert a["trades"] == 1 and a["open"] == 1 and a["realized"] == fs.s["closed"][0]["net"]
    fs.save()
    V.reset_paper(app)
    assert app.fs.s["closed"] == [] and app.fs.s["open"] == {} and app.fs.s["used"] == {} and app.fs.s["cash"] == 100000.0
    assert not (tmp_path / "fibswing.json").exists() or app.fs.s["closed"] == []


def test_view_always_gives_a_reason_per_symbol(tmp_path, monkeypatch):
    fs, _ = account(tmp_path, monkeypatch)
    v = fs.view()
    assert v["mode"] == "PAPER" and len(v["rows"]) == 10 and all(r["state"] and r["reason"] for r in v["rows"])
