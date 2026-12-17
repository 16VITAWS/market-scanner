import json
import os

from engine import daily_archive as DA


def perf(day, net, trades=1, open_n=0, unreal=0.0):
    return {"categories": {"auto_equity": {"title": "Auto", "today": {"date": day, "closed_trades": trades, "net_pnl": net, "trades": []},
                                           "accounts": [{"open_positions": open_n, "unrealized_pnl": unreal, "fees_paid": 10}], "strategy_ranking": []}}}


def test_day_archived_once_and_never_overwritten(tmp_path):
    s = str(tmp_path)
    assert DA.run(s, perf("2026-12-15", 2500), "2026-12-15") == "archived"
    first = open(os.path.join(s, "api", "daily", "2026-12-15.json")).read()
    assert DA.run(s, perf("2026-12-15", 999999), "2026-12-15") == "exists"     # re-run / restart: untouched
    assert open(os.path.join(s, "api", "daily", "2026-12-15.json")).read() == first


def test_next_day_is_separate_and_not_mixed(tmp_path):
    s = str(tmp_path)
    DA.run(s, perf("2026-12-15", 2500), "2026-12-15")
    DA.run(s, perf("2026-12-16", -750), "2026-12-16")
    DA.run(s, perf("2026-12-17", 0, trades=0), "2026-12-17")                    # new day starts at 0
    idx = json.load(open(os.path.join(s, "api", "daily_index.json")))
    nets = {d["date"]: d["categories"]["auto_equity"]["net_pnl"] for d in idx["days"]}
    assert nets == {"2026-12-15": 2500.0, "2026-12-16": -750.0, "2026-12-17": 0.0}
    wk = [w for w in idx["weekly"] if w["period"] == "2026-W51"][0]["categories"]["auto_equity"]
    assert wk["net_pnl"] == 1750.0 and wk["days"] == 3
    assert idx["monthly"][0]["categories"]["auto_equity"]["net_pnl"] == 1750.0
    assert idx["yearly"][0]["period"] == "2026"


def test_open_positions_are_carried_not_erased(tmp_path):
    s = str(tmp_path)
    DA.run(s, perf("2026-12-15", 100, open_n=3, unreal=-420.5), "2026-12-15")
    r = json.load(open(os.path.join(s, "api", "daily", "2026-12-15.json")))["categories"]["auto_equity"]
    assert r["open_positions_carried"] == 3 and r["unrealized_pnl_carried"] == -420.5


def test_backfill_marks_past_days_and_skips_snapshots(tmp_path):
    s = str(tmp_path)
    DA.run(s, perf("2026-12-17", 5), "2026-12-17", {"2026-12-15": perf("2026-12-15", 100, open_n=4, unreal=9)})
    r = json.load(open(os.path.join(s, "api", "daily", "2026-12-15.json")))
    assert r["backfilled"] is True and r["categories"]["auto_equity"]["open_positions_carried"] == 0
    assert r["categories"]["auto_equity"]["net_pnl"] == 100.0
