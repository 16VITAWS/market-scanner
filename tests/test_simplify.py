import json, os, re, shutil, subprocess
import pytest
ROOT = os.path.dirname(os.path.dirname(__file__))
rd = lambda *p: open(os.path.join(ROOT, *p), encoding="utf-8").read()
node = shutil.which("node")


@pytest.mark.skipif(not node, reason="node not installed")
def test_workspace_and_screener_helpers():
    o = json.loads(subprocess.run([node, os.path.join(ROOT, "tests", "workspace_check.js")], capture_output=True, text=True, check=True).stdout)
    assert o["ha_close"] == 10.5 and o["ha_open1"] == 10.5 and o["ha_high_ge"] is True          # Heikin-Ashi maths
    assert o["idx"] == [2, 2, 0, 3] and o["seg"] == [5, 0, 5]                                    # time->bar lookup, hit-test distance
    assert o["snap"] == [13, 11.5]                                                               # magnet snaps only when close
    assert o["zoomIn"]["nv"] == 88 and o["zoomOut"]["nv"] == 250 and o["zoomMin"]["nv"] == 10
    assert o["need"]["ch"] == 3 and o["need"]["t"] == 2 and o["need"]["h"] == 1
    assert o["n"] == 4 and o["aaa"] == {"price": 100, "chg": 2.6, "fno": True, "lot": 500, "ai": 60}  # three sources merge by symbol
    assert o["ddd"]["rsi"] is None                                                               # a missing value stays missing, never guessed
    assert o["f_rsi_max"] == "AAA" and o["f_fno"] == "AAA,EEE" and o["f_sector"] == "AAA,DDD" and o["f_search"] == "BBB" and o["f_chg"] == "AAA"
    assert o["sort"] == "AAA,EEE,DDD,BBB"


def test_menu_has_ten_groups_every_screen_once_and_ids_are_unique():
    js = rd("docs", "simplify.js")
    groups = re.search(r"const GROUPS=\[(.*?)\];", js, re.S).group(1)
    ids = re.findall(r"'([a-z0-9]+)'", " ".join(re.findall(r"\[([^\[\]]*)\]\]", groups)))
    ids = [i for i in re.findall(r"\['[a-z]+','[A-Za-z ]+','[^']+',\[(.*?)\]\]", groups) for i in re.findall(r"'([a-z0-9]+)'", i)]
    assert len(re.findall(r"\['[a-z]+','[A-Za-z ]+','[^']+',\[", groups)) == 10
    assert len(ids) == len(set(ids)), "a screen is listed in two menu groups"
    alias = dict(re.findall(r"(\w+):'(\w+)'", re.search(r"const ALIAS=\{(.*?)\}", js).group(1)))
    for old, new in alias.items():
        assert new in ids and old not in ids                                                    # duplicates leave the menu, replacement stays
    for must in ("livectl", "govern", "charts", "screener", "chartlab", "lab"):
        assert must in ids
    cl = rd("docs", "chartlab.js")
    assert "['chartlab','Chart Lab'" in cl and "R.chartlab=" in cl and "'lab'" not in cl       # no more clash with the Strategy Lab screen


def test_new_files_loaded_cached_and_cannot_trade():
    h, sw = rd("docs", "index.html"), rd("docs", "sw.js")
    assert h.index("govern.js") < h.index("workspace.js") < h.index("simplify.js") < h.index("layout.js")
    assert "workspace.js" in sw and "simplify.js" in sw
    for f in ("workspace.js", "simplify.js"):
        js = rd("docs", f)
        for bad in ("/live/enable", "placeOrder", "laptopCmd", "api_key", "SHOONYA_SECRET", "/order"):
            assert bad not in js, (f, bad)
