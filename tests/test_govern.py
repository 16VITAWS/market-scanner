import json, os, re, shutil, subprocess
import pytest
ROOT = os.path.dirname(os.path.dirname(__file__))
rd = lambda *p: open(os.path.join(ROOT, *p), encoding="utf-8").read()
node = shutil.which("node")


@pytest.mark.skipif(not node, reason="node not installed")
def test_govern_maths():
    o = json.loads(subprocess.run([node, os.path.join(ROOT, "tests", "govern_check.js")], capture_output=True, text=True, check=True).stdout)
    assert o["intact"] is True and o["tamper"] is False and o["deleted"] is False        # tamper-evident audit chain
    assert o["fresh"] == ["LIVE", "DELAYED", "STALE", "DATA UNAVAILABLE", "SIMULATED", "DELAYED ~15 MIN", "END-OF-DAY"]
    assert o["all"] == ["A"] and o["contains"] == ["A"] and o["none"] == 4
    assert o["h"] == [{"symbol": "RELIANCE", "qty": 10, "avg": 2450.5}, {"symbol": "TCS", "qty": 10, "avg": 4000}]   # duplicate lines merge at weighted average
    assert o["herr"] == 1 and o["h3"] == 1


def test_govern_loaded_cached_and_cannot_trade():
    h, sw, js = rd("docs", "index.html"), rd("docs", "sw.js"), rd("docs", "govern.js")
    assert h.index("chartlab.js") < h.index("govern.js") < h.index("layout.js") and "govern.js" in sw
    for bad in ("/live/enable", "/order", "placeOrder", "api_key", "SHOONYA_SECRET"):
        assert bad not in js, bad


def test_accounts_lockout_idle_and_approval_wired_and_rules_safe():
    a, r, c = rd("docs", "accounts.js"), rd("firestore.rules"), rd("docs", "firebase-config.js")
    assert "lockLeft" in a and "idle_min" in a and "requireApproval" in a and "AD.getReg" in a
    assert re.search(r"requireApproval\s*=\s*false", c) and re.search(r'adminEmail\s*=\s*""', c)            # off by default
    assert "approved == false" in r and "ADMIN_EMAIL" in r and "if true" not in r
    assert re.search(r"match /\{document=\*\*\}\s*\{\s*allow read, write: if false", r)
