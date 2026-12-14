import pandas as pd, pytest
from engine import lowvol as LV

TZ = "Asia/Kolkata"


def day(date, rows, start="09:15"):
    idx = pd.date_range(f"{date} {start}", periods=len(rows), freq="5min", tz=TZ)
    return pd.DataFrame(rows, index=idx, columns=["Open", "High", "Low", "Close", "Volume"])


def flat(n, price=100.0, vol=1000, rng=1.0):
    return [[price, price + rng / 2, price - rng / 2, price, vol] for _ in range(n)]


HIST = [day(f"2026-12-0{d}", flat(75)) for d in range(1, 8) if d != 6][:6]


def bull_day(extra=None, conf_vol=2000, conf_close_up=True, breakout=True, n=75):
    rows = flat(n)
    for k in range(8, n):                       # quiet filler inside the confirmation candle's range (no accidental stop/trigger touches)
        rows[k] = [100.5, 100.7, 100.3, 100.5, 1000]
    rows[6] = [100, 100.25, 99.85, 100.0, 300]                         # low-volume narrow candle at 9:45
    rows[7] = [100.0, 101.0, 100.0, 100.9, conf_vol] if conf_close_up else [100.9, 101.0, 100.0, 100.1, conf_vol]
    if breakout:
        rows[8] = [100.9, 101.6, 100.8, 101.4, 1500]                   # trades above 101.0
    if extra:
        extra(rows)
    return day("2026-12-14", rows)


def test_levels_math_and_guards():
    lv = LV.levels(101, 100, "CALL", 2)
    assert lv["risk"] == 1 and lv["target"] == 103 and lv["targets"] == [103, 104, 105, 107]
    lp = LV.levels(100, 101, "PUT", 3)
    assert lp["risk"] == 1 and lp["target"] == 97
    for a in [(100, 100, "CALL", 2), (100, 101, "CALL", 2), (100, 99, "PUT", 2), (100, 99, "CALL", 0)]:
        with pytest.raises(ValueError):
            LV.levels(*a)


def test_bullish_call_setup_triggers_after_confirmation():
    r = LV.scan_day(bull_day(), HIST)
    assert r["ok"]
    t = [s for s in r["setups"] if s["status"] == "TRIGGERED"]
    assert len(t) == 1 and t[0]["side"] == "CALL"
    assert t[0]["trigger"] == 101.0 and t[0]["stop"] == 100.0
    assert t[0]["entry_time"].startswith("2026-12-14T09:55") and t[0]["entry_price"] == 101.0
    assert t[0]["levels"]["target"] == 103.0
    assert not r["no_valid_setup"]


def test_low_volume_candle_after_first_three_is_found():
    r = LV.scan_day(bull_day(), HIST)
    assert r["setups"][0]["low_volume_time"].startswith("2026-12-14T09:45")   # candle 7, not one of the first three


def test_confirmation_failures_reject_and_scanning_continues():
    r = LV.scan_day(bull_day(conf_vol=310), HIST)
    assert r["setups"][0]["status"] == "REJECTED" and "volume expansion" in r["setups"][0]["reason"]
    r2 = LV.scan_day(bull_day(), HIST)
    assert r2["setups"][0]["status"] == "TRIGGERED"
    # a later low-volume candle is still examined after an earlier rejection
    def later(rows):
        rows[14] = [100, 100.25, 99.85, 100.0, 300]
        rows[15] = [100.0, 101.0, 100.0, 100.9, 2000]
        rows[16] = [100.9, 101.6, 100.8, 101.4, 1500]
    r3 = LV.scan_day(bull_day(conf_vol=310, extra=later), HIST)
    assert [s["status"] for s in r3["setups"]] == ["REJECTED", "TRIGGERED"]


def test_bearish_put_setup_and_reverse_levels():
    def bear(rows):
        rows[6] = [100, 100.25, 99.85, 100.0, 300]
        rows[7] = [100.0, 100.0, 99.0, 99.1, 2000]
        rows[8] = [99.1, 99.2, 98.4, 98.6, 1500]
    r = LV.scan_day(day("2026-12-14", flat(75)[:6] + [[0, 0, 0, 0, 0]] * 0 + flat(69)), HIST)  # baseline: nothing
    assert r["no_valid_setup"]
    rows = flat(75)
    for k in range(9, 75):
        rows[k] = [99.6, 99.8, 99.4, 99.6, 1000]
    bear(rows)
    r = LV.scan_day(day("2026-12-14", rows), HIST)
    s = [x for x in r["setups"] if x["status"] == "TRIGGERED"][0]
    assert s["side"] == "PUT" and s["trigger"] == 99.0 and s["stop"] == 100.0 and s["levels"]["target"] == 97.0


def quiet(rows, frm=8):
    for k in range(frm, len(rows)):
        rows[k] = [100.5, 100.7, 100.3, 100.5, 1000]
    return rows


def test_no_retroactive_entry_before_confirmation():
    def pre(rows):
        rows[6] = [100, 101.9, 99.85, 100.0, 300]         # wide candle: breakout-like move on the low-volume candle itself
    rows = flat(75)
    rows[6] = [100, 100.25, 99.85, 100.0, 300]
    rows[7] = [100.0, 101.0, 100.0, 100.9, 2000]          # confirmation
    quiet(rows)
    r = LV.scan_day(day("2026-12-14", rows), HIST)         # nothing after confirmation breaks 101.0
    s = r["setups"][0]
    assert s["status"] == "WAITING FOR ENTRY" or s["status"] == "EXPIRED"
    assert "entry_time" not in s


def test_cutoff_1100_expires_and_blocks_new_entries():
    rows = flat(75)
    rows[6] = [100, 100.25, 99.85, 100.0, 300]
    rows[7] = [100.0, 101.0, 100.0, 100.9, 2000]
    quiet(rows)
    rows[30] = [100.9, 101.6, 100.8, 101.4, 1500]          # breakout at 11:45, after cutoff
    r = LV.scan_day(day("2026-12-14", rows), HIST)
    assert r["setups"][0]["status"] == "EXPIRED" and "11:00" in r["setups"][0]["reason"]
    # low-volume candle at 11:00 or later is never examined
    rows = flat(75)
    rows[28] = [100, 100.25, 99.85, 100.0, 300]
    rows[29] = [100.0, 101.0, 100.0, 100.9, 2000]
    rows[30] = [100.9, 101.6, 100.8, 101.4, 1500]
    r = LV.scan_day(day("2026-12-14", rows), HIST)
    assert r["no_valid_setup"] and r["setups"] == []


def test_gap_open_beyond_trigger_enters_at_open():
    rows = flat(75)
    rows[6] = [100, 100.25, 99.85, 100.0, 300]
    rows[7] = [100.0, 101.0, 100.0, 100.9, 2000]
    quiet(rows)
    rows[8] = [101.5, 102.0, 101.4, 101.9, 1500]
    r = LV.scan_day(day("2026-12-14", rows), HIST)
    s = r["setups"][0]
    assert s["status"] == "TRIGGERED" and s["gap_entry"] and s["entry_price"] == 101.5 and s["levels"]["risk"] == 1.5


def test_stop_before_trigger_rejects():
    rows = flat(75)
    rows[6] = [100, 100.25, 99.85, 100.0, 300]
    rows[7] = [100.0, 101.0, 100.0, 100.9, 2000]
    quiet(rows)
    rows[8] = [100.5, 100.8, 99.5, 99.8, 1500]
    r = LV.scan_day(day("2026-12-14", rows), HIST)
    assert r["setups"][0]["status"] == "REJECTED" and "stop-loss" in r["setups"][0]["reason"]


def test_missing_history_says_data_unavailable_not_guess():
    r = LV.scan_day(bull_day(), HIST[:2])
    assert not r["ok"] and r["reason"].startswith("DATA UNAVAILABLE") and r["setups"] == []
    r = LV.scan_day(None, HIST)
    assert not r["ok"]


def test_no_lookahead_same_result_when_future_removed():
    full = bull_day()
    cut = full.iloc[:9]                                   # data up to and including the breakout candle
    a = LV.scan_day(full, HIST)["setups"][0]
    b = LV.scan_day(cut, HIST)["setups"][0]
    for k in ("status", "entry_time", "entry_price", "trigger", "stop"):
        assert a[k] == b[k]


def test_simulate_target_stop_and_still_open():
    def after(rows):
        rows[9] = [101.4, 103.5, 101.3, 103.2, 1200]      # reaches target 103
    r = LV.scan_day(bull_day(extra=after), HIST)
    s = [x for x in r["setups"] if x["status"] == "TRIGGERED"][0]
    t = LV.simulate(bull_day(extra=after), s, {"slippage_bps": 0}, qty=10)
    assert t["exit_reason"] == "target" and t["outcome"] == "WIN" and t["gross_pnl"] == 20.0 and t["closed"]
    def stop(rows):
        rows[9] = [101.4, 101.5, 99.5, 99.8, 1200]
    s2 = [x for x in LV.scan_day(bull_day(extra=stop), HIST)["setups"] if x["status"] == "TRIGGERED"][0]
    t2 = LV.simulate(bull_day(extra=stop), s2, {"slippage_bps": 0}, qty=10)
    assert t2["exit_reason"] == "stop-loss" and t2["gross_pnl"] == -10.0
    t3 = LV.simulate(bull_day().iloc[:9], s, {"slippage_bps": 0}, qty=1)
    assert not t3["closed"]


def test_both_stop_and_target_in_one_candle_counts_as_stop():
    def wide(rows):
        rows[9] = [101.4, 104, 99.5, 101, 1200]
    s = [x for x in LV.scan_day(bull_day(extra=wide), HIST)["setups"] if x["status"] == "TRIGGERED"][0]
    assert LV.simulate(bull_day(extra=wide), s, {"slippage_bps": 0})["exit_reason"] == "stop-loss"
