import os, re
ROOT = os.path.dirname(os.path.dirname(__file__))
rd = lambda *p: open(os.path.join(ROOT, *p), encoding="utf-8").read()


def test_rules_allow_only_own_uid_and_deny_everything_else():
    r = rd("firestore.rules")
    assert "request.auth.uid == uid" in r and "match /users/{uid}/{document=**}" in r
    assert re.search(r"match /\{document=\*\*\}\s*\{\s*allow read, write: if false", r)
    assert "if true" not in r


def test_accounts_off_by_default_so_portal_still_opens():
    c = rd("docs", "firebase-config.js")
    assert re.search(r'apiKey:\s*""', c)
    js = rd("docs", "accounts.js")
    assert "if(!window.ACCOUNTS.on)return" in js


def test_accounts_script_loaded_before_modules_and_cached():
    h, sw = rd("docs", "index.html"), rd("docs", "sw.js")
    assert h.index("firebase-config.js") < h.index("accounts.js") < h.index("universe.js")
    assert "accounts.js" in sw and "firebase-config.js" in sw


def test_accounts_never_touch_orders_or_the_runner():
    js = rd("docs", "accounts.js")
    for bad in ("/live/enable", "/order", "laptopCmd", "LIVE_URL", "127.0.0.1", "api_key", "SHOONYA"):
        assert bad not in js
