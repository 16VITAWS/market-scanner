"""Per-segment real-trading authorisation: default DISABLED, EQUITY and OPTIONS independent, limits re-checked on every order."""
import os, sys, datetime as dt, importlib
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "runner"))


@pytest.fixture()
def VL(tmp_path, monkeypatch):
    import vision_live as m
    importlib.reload(m)
    for k, v in {"HOME": str(tmp_path), "AUDIT": str(tmp_path / "a.jsonl"), "KILL_FILE": str(tmp_path / "KILL")}.items():
        monkeypatch.setattr(m, k, v)
    return m


class Clock:
    def __init__(self, m):
        self.t = dt.datetime(2026, 10, 1, 10, 30, tzinfo=m.IST)

    def __call__(self):
        return self.t


def grant(A, seg="EQUITY", **kw):
    a = dict(segment=seg, strategy="s1", max_risk=1000, max_daily_loss=3000, max_qty=50,
             confirm={"EQUITY": "ENABLE REAL EQUITY TRADING", "OPTIONS": "ENABLE REAL OPTIONS TRADING"}[seg], ack=True)
    a.update(kw)
    return A.grant(**a)


def test_default_everything_disabled(VL):
    A = VL.LiveAuth()
    for s in ("EQUITY", "OPTIONS"):
        assert A.status()[s]["enabled"] is False
        assert "DISABLED" in A.check(s, "s1", 1)


def test_segments_independent(VL):
    A = VL.LiveAuth()
    assert grant(A, "EQUITY")[0]
    assert A.check("EQUITY", "s1", 10) is None
    assert "DISABLED" in A.check("OPTIONS", "s1", 10)
    assert A.blocker("OPTIONS")
    A.revoke("EQUITY")
    assert A.blocker("EQUITY") and A.blocker("OPTIONS")
    assert grant(A, "OPTIONS")[0]
    assert A.blocker("EQUITY") and A.blocker("OPTIONS") is None


def test_grant_needs_exact_confirmation_ack_and_sane_limits(VL):
    A = VL.LiveAuth()
    assert not grant(A, confirm="yes")[0]
    assert not grant(A, confirm="ENABLE REAL OPTIONS TRADING")[0]          # other segment's sentence does not work
    assert not grant(A, ack=False)[0]
    assert not grant(A, strategy="")[0]
    assert not grant(A, max_qty=0)[0]
    assert not grant(A, max_risk=5000, max_daily_loss=1000)[0]
    assert not grant(A, max_risk="abc")[0]
    assert not grant(A, blocker="2-step not unlocked")[0]
    assert A.status()["EQUITY"]["enabled"] is False


def test_limits_enforced_on_every_order(VL):
    A = VL.LiveAuth()
    grant(A)
    assert "not the one authorised" in A.check("EQUITY", "other", 1)
    assert "maximum" in A.check("EQUITY", "s1", 51)
    assert "risk" in A.check("EQUITY", "s1", 5, risk=1500)
    assert "positive whole" in A.check("EQUITY", "s1", 2.5)
    assert "daily loss" in A.check("EQUITY", "s1", 5, realized_today=-3000)
    assert A.check("EQUITY", "s1", 5, risk=900, realized_today=-1000) is None


def test_expires_at_midnight(VL):
    c = Clock(VL)
    A = VL.LiveAuth(clock=c)
    grant(A)
    assert A.check("EQUITY", "s1", 1) is None
    c.t = dt.datetime(2026, 10, 1, 23, 59, tzinfo=VL.IST)
    assert A.check("EQUITY", "s1", 1) is None
    c.t = dt.datetime(2026, 10, 2, 0, 1, tzinfo=VL.IST)
    assert "DISABLED" in A.check("EQUITY", "s1", 1)
    assert A.status()["EQUITY"]["enabled"] is False


def test_revoke_all(VL):
    A = VL.LiveAuth()
    grant(A, "EQUITY"); grant(A, "OPTIONS")
    A.revoke()
    assert A.blocker("EQUITY") and A.blocker("OPTIONS")


def test_kill_actions_revokes_and_reports_open_positions(VL):
    class J:
        def __init__(s): s.rows = []
        def add(s, *a, **k): s.rows.append(a)

    class Auth(VL.LiveAuth): pass

    class App:
        pass
    app = App()
    app.safety = type("S", (), {})()
    app.safety.auth = VL.LiveAuth()
    grant(app.safety.auth, "EQUITY"); grant(app.safety.auth, "OPTIONS")
    app.journal = J(); app.feed = None
    app.trader = type("T", (), {"real": {"TCS": {}}})()
    app.opt = type("O", (), {"s": {"open": {"name": "NIFTY 24000 spread"}}, "mode": lambda self: "REAL"})()
    notes = []
    app.notify = lambda t, m: notes.append((t, m))
    VL.load_real = lambda: []
    r = VL.kill_actions(app)
    assert app.safety.auth.blocker("EQUITY") and app.safety.auth.blocker("OPTIONS")
    assert r["open_positions"] == ["TCS", "NIFTY 24000 spread"]
    assert "STILL OPEN" in notes[0][1] and "not closed automatically" in notes[0][1]


def test_options_guard_rejects_partial_lots_and_unauthorised(VL):
    O = VL.OptionsTrader.__new__(VL.OptionsTrader)
    O.safety = type("S", (), {})()
    O.safety.auth = VL.LiveAuth()
    O.sig = {"lot": 75}
    O.s = {"trades": []}
    assert "whole number of lots" in O.options_guard(100, True, 5000)
    assert "DISABLED" in O.options_guard(75, True, 5000)
    grant(O.safety.auth, "OPTIONS", strategy="index_options_regime", max_qty=150, max_risk=6000, max_daily_loss=9000)
    assert O.options_guard(75, True, 5000) is None
    assert "missing" in O.options_guard(75, True, 0)
    assert "maximum" in O.options_guard(225, True, 5000)
    O._real_sent = VL.time.time()
    assert "duplicate" in O.options_guard(75, True, 5000)
    assert O.options_guard(75, False, None) is None            # a protective exit is never blocked by the duplicate window


def test_stale_calendar_snapshot_does_not_block_market_hours(monkeypatch):
    import datetime as dt, sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "runner"))
    import vision_live as V
    cal = {"state": "CLOSED", "local_time": "2026-12-17 03:22"}
    monkeypatch.setattr(V, "now", lambda: dt.datetime(2026, 12, 17, 10, 15, tzinfo=V.IST))
    assert V.market_state(cal) == "OPEN"            # snapshot is 7 hours old -> follow the clock
    monkeypatch.setattr(V, "now", lambda: dt.datetime(2026, 12, 17, 3, 25, tzinfo=V.IST))
    assert V.market_state(cal) == "CLOSED"          # fresh snapshot is trusted
