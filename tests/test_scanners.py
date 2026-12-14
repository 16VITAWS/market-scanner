import os, re
import numpy as np, pandas as pd
from engine import scanners as S

ROOT = os.path.dirname(os.path.dirname(__file__))


def frame(n=300, seed=1, spike=False, gap=False):
    r = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(r.normal(0, .01, n)))
    o = c.copy(); o[1:] = c[:-1]
    v = np.full(n, 2e6)
    if spike:
        v[-1] = 8e6
    if gap:
        o[-1] = c[-2] * 1.05; c[-1] = o[-1] * 1.01
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.002, "Low": np.minimum(o, c) * .998, "Close": c, "Volume": v}, index=pd.bdate_range("2025-01-01", periods=n))


def test_unusual_volume_flags_injected_spike():
    s, _ = S.signals(frame(spike=True))
    assert bool(s["unusual_volume"].iloc[-1]) and abs(s["_rel"].iloc[-1] - 4) < 0.2
    assert not s["unusual_volume"].iloc[-2]


def test_gap_up_flagged_and_formula():
    d = frame(gap=True)
    s, _ = S.signals(d)
    assert bool(s["gap_up"].iloc[-1])
    assert abs(s["_gap"].iloc[-1] - 5.0) < 0.01


def test_no_lookahead_signal_ignores_future_bars():
    d = frame(spike=True)
    s_full, _ = S.signals(d)
    s_cut, _ = S.signals(d.iloc[:-30])
    cols = [c for c in S.DEFS]
    assert (s_full[cols].iloc[:-30].values == s_cut[cols].values).all()


def test_wilson_interval():
    lo, hi = S.wilson(60, 100)
    assert 0.50 < lo < 0.60 < hi < 0.70
    assert S.wilson(0, 0) == (None, None)


def test_build_shape_and_honest_small_sample():
    fr = {f"S{i}": frame(seed=i) for i in range(5)}
    out = S.build(fr, as_of="2026-12-11", min_value_cr=0)
    assert out["available"] and out["stocks_scanned"] == 5
    assert {x["id"] for x in out["scanners"]} == set(S.DEFS)
    for x in out["scanners"]:
        t = x["track_record"]
        if t["cases"] < S.MIN_CASES:
            assert t.get("win_rate") is None
        for r in x["rows"]:
            if r["plan"]:
                assert r["plan"]["risk_per_share"] > 0
    b = out["breadth"]
    assert b["advances"] + b["declines"] + b["unchanged"] == 5


def test_short_history_and_illiquid_skipped():
    out = S.build({"A": frame(n=30), "B": frame(n=300)}, min_value_cr=1e9)
    assert out["stocks_scanned"] == 0 and out["available"] is False


def test_scanner_screen_places_no_orders():
    js = open(os.path.join(ROOT, "docs", "scanners.js"), encoding="utf-8").read()
    for bad in ("/live/enable", "/order", "laptopCmd", "fetch(", "LIVE_URL", "XMLHttpRequest"):
        assert bad not in js
    assert "scanners.js" in open(os.path.join(ROOT, "docs", "index.html"), encoding="utf-8").read()
    assert "scanners.js" in open(os.path.join(ROOT, "docs", "sw.js"), encoding="utf-8").read()
