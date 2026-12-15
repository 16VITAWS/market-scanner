"""The website can never enable or place real orders: the portal add-on only reads, revokes or kills."""
import os, re

ROOT = os.path.join(os.path.dirname(__file__), "..")


def test_portal_addon_cannot_enable_or_order():
    js = open(os.path.join(ROOT, "docs", "universe.js"), encoding="utf-8").read()
    assert "/live/enable" not in js
    for bad in ("place_order", "place_limit", "/order", "/orders/place", "/enable"):
        assert bad not in js, bad
    posts = set(re.findall(r"laptopCmd\('([^']+)'", js))
    assert posts <= {"/live/revoke", "/kill"}


def test_runner_enable_is_local_only():
    src = open(os.path.join(ROOT, "runner", "vision_live.py"), encoding="utf-8").read()
    assert '"/live/revoke")' in src and "PORTAL_POSTS" in src
    posts = re.search(r"PORTAL_POSTS = \(([^)]*)\)", src).group(1)
    assert "/live/enable" not in posts


def test_global_markets_has_no_enable_live_control():
    import pathlib
    js = (pathlib.Path(__file__).resolve().parent.parent / "docs" / "global.js").read_text()
    assert "DISABLED" in js and "cannot be switched on" in js
    for bad in ("placeOrder", "fetch(", "XMLHttpRequest", "api/order"):
        assert bad not in js
