"""Binance link: only a verified READ-ONLY key is ever saved; withdraw/trade keys are refused; no order function exists."""
import pathlib, sys, json
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "runner"))
import vision_live as V

KEY, SEC = "K" * 40, "S" * 40


class R:
    def __init__(self, code, j): self.status_code, self._j = code, j
    def json(self): return self._j


class Sess:
    def __init__(self, resp): self.resp, self.urls = resp, []
    def get(self, url, **kw):
        self.urls.append(url); return self.resp


def mk(tmp, monkeypatch, resp):
    monkeypatch.setattr(V, "HOME", str(tmp))
    return V.BinanceLink(Sess(resp))


def test_read_only_key_saved_and_signed(tmp_path, monkeypatch):
    b = mk(tmp_path, monkeypatch, R(200, {"enableReading": True, "enableWithdrawals": False, "enableSpotAndMarginTrading": False, "ipRestrict": True}))
    r = b.connect(KEY, SEC)
    assert r["ok"] and (tmp_path / "binance.json").exists()
    assert "signature=" in b.req.urls[0] and SEC not in b.req.urls[0]
    st = b.status()
    assert st["connected"] and SEC not in json.dumps(st) and KEY not in json.dumps(st)


def test_withdraw_or_trade_keys_are_refused(tmp_path, monkeypatch):
    for extra in ({"enableWithdrawals": True}, {"enableSpotAndMarginTrading": True}, {"enableFutures": True}):
        b = mk(tmp_path, monkeypatch, R(200, {"enableReading": True, **extra}))
        r = b.connect(KEY, SEC)
        assert not r["ok"] and not (tmp_path / "binance.json").exists()


def test_bad_key_and_disconnect(tmp_path, monkeypatch):
    b = mk(tmp_path, monkeypatch, R(401, {"msg": "Invalid API-key"}))
    assert not b.connect(KEY, SEC)["ok"]
    b2 = mk(tmp_path, monkeypatch, R(200, {"enableReading": True}))
    assert b2.connect(KEY, SEC)["ok"] and b2.disconnect()["ok"] and not (tmp_path / "binance.json").exists()
    assert not b2.status()["connected"]


def test_no_order_function_in_binance_link():
    names = [n for n in dir(V.BinanceLink) if not n.startswith("__")]
    assert sorted(names) == ["balances", "connect", "disconnect", "status", "_signed"] or sorted(names) == sorted(["_signed", "balances", "connect", "disconnect", "status"])
    import inspect
    assert ".post(" not in inspect.getsource(V.BinanceLink) and "/order" not in inspect.getsource(V.BinanceLink)
