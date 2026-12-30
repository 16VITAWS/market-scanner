#!/usr/bin/env python3
"""
VISION LIVE - realtime NSE prices (every tick, from the exchange via your broker's free WebSocket: Shoonya/Finvasia or
Angel One SmartAPI) and the VISION AI algorithm acting on them second by second. Runs on YOUR laptop/PC while you trade. Open http://127.0.0.1:8765 to watch.

What it does, every tick:
  * updates the price, day OHLC, volume, VWAP of every watched symbol (exchange timestamp shown, age in seconds)
  * checks every open position's stop-loss and target against the LIVE price (not a 2-minute or 15-minute old one)
  * checks today's BUY signals from the portal: enters only when the live price is within 0.5% of the signal's entry price
  * exits positions the portal now marks SELL

Three modes (settings.env: MODE=...):
  PAPER  (default) simulated fills at the live price - no money moves. Builds the track record the REAL mode needs.
  ALERT  PAPER + a phone notification "BUY 12 TCS at 3,412" so you can place it yourself in your broker app.
  REAL   sends LIMIT orders to Angel One. Refuses to start trading unless ALL of these are true:
           - CONSENT=I ACCEPT REAL MONEY RISK
           - STATIC_IP_REGISTERED=yes   (SEBI rule from 1 Apr 2026: API orders only from your registered static IP)
           - the live-paper record passes the gate: >= 30 closed trades, profit factor >= 1.2, positive expectancy
           - kill switch off (button on the live screen, or the portal's kill switch)
         and every order passes the limits: orders/day, value/order, open positions, daily loss.
         LIMIT orders only (live price +/- 0.5%), delivery product, never market orders.

Secrets stay on this computer only (~/vision_live/settings.env), are never sent anywhere except Angel One, never logged.
The live screen listens on 127.0.0.1 only - nobody else on your network can open it.

Brokers (settings.env BROKER=...):
  SHOONYA  Finvasia Shoonya - free API. Login is OAuth: once a day you click "Login to Shoonya" on the live screen and log in on
           Shoonya's own page (password + authenticator code there). Shoonya returns a one-day access token to this program;
           your password is never stored here. Needs SHOONYA_UID, SHOONYA_CLIENT_ID, SHOONYA_SECRET (from Shoonya's API page).
           Endpoints and message formats follow the NorenRestApiOAuth SDK (by Kambala, the maker of Shoonya's Noren OMS).
  ANGEL    Angel One SmartAPI - free API; login with API key + client id + PIN + TOTP secret (fully automatic).
Status: written against the official SDKs. NOT YET TESTED against a live account. Start in PAPER mode; the screen shows exactly what is connected.
Nothing here is investment advice.
"""
import glob
import os, re, sys, json, time, math, threading, datetime as dt, traceback, hmac, base64, struct, hashlib, collections, statistics
import urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
HOME = os.path.join(os.path.expanduser("~"), "vision_live")
SETTINGS = os.path.join(HOME, "settings.env")
PAPER_FILE = os.path.join(HOME, "live_paper.json")
REAL_FILE = os.path.join(HOME, "real_orders.json")
OPT_FILE = os.path.join(HOME, "options_paper.json")
AUDIT = os.path.join(HOME, "audit.jsonl")
KILL_FILE = os.path.join(HOME, "KILL")
CONSENT_PHRASE = "I ACCEPT REAL MONEY RISK"
GATE = {"min_closed": 30, "min_pf": 1.2}
WS_URL = "wss://smartapisocket.angelone.in/smart-stream"
SCRIP_MASTER = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
INDEX_TOKENS = {"NIFTY": "99926000", "BANKNIFTY": "99926009", "FINNIFTY": "99926037", "INDIAVIX": "99926017"}
INDEX_NAMES = set(INDEX_TOKENS)
SH_HOST = "https://api.shoonya.com/NorenWClientAPI"
SH_WS = "wss://api.shoonya.com/NorenWSAPI/"
SH_OAUTH = "https://api.shoonya.com/OAuthlogin/authorize/oauth"
SH_SYMBOLS = "https://api.shoonya.com/NSE_symbols.txt.zip"
SH_NFO = "https://api.shoonya.com/NFO_symbols.txt.zip"
SH_INDEX_TOKENS = {"NIFTY": "26000", "BANKNIFTY": "26009", "FINNIFTY": "26037", "INDIAVIX": "26017"}
SH_SESSION = os.path.join(HOME, "shoonya_session.json")
BACKOFF = [1, 2, 5, 10, 30, 60]

TEMPLATE = """# VISION LIVE settings - this file stays on your computer. Never share it or upload it.
# Which broker streams your live prices and (later) takes orders: SHOONYA or ANGEL
BROKER=SHOONYA
# Shoonya / Finvasia (free API). From Shoonya's API key page: your user id, the API client id and the secret code.
# In that page set the Redirect URL to  http://127.0.0.1:8765/shoonya/callback
SHOONYA_UID=
SHOONYA_CLIENT_ID=
SHOONYA_SECRET=
# Optional: the Primary IP Address you saved on Shoonya's Api Key page (lets the screen say MATCH / MISMATCH).
# Leave empty: it is learned automatically after the first successful login.
SHOONYA_REGISTERED_IP=
SHOONYA_OAUTH_URL=https://api.shoonya.com/OAuthlogin/authorize/oauth
# Optional fixed internet address (needed on a phone hotspot / mobile data, whose address keeps changing).
# Buy a "static IP proxy" for algo trading, register ITS address on Shoonya's Api Key page, and paste it here as
#   STATIC_PROXY=http://USER:PASSWORD@HOST:PORT
# All of this program's internet traffic (Shoonya login, prices, orders) then leaves from that one fixed address.
STATIC_PROXY=
# Angel One SmartAPI (free) - only if BROKER=ANGEL: create an app at smartapi.angelone.in, enable TOTP
ANGEL_API_KEY=
ANGEL_CLIENT_ID=
ANGEL_PASSWORD=
ANGEL_TOTP_SECRET=
# PAPER (safe, default) | ALERT (paper + phone alerts to place yourself) | REAL (real orders - see rules in vision_live.py)
MODE=PAPER
PAPER_CAPITAL=15000
MAX_ORDERS_PER_DAY=3
MAX_ORDER_VALUE=25000
MAX_DAILY_LOSS=2000
MAX_OPEN_POSITIONS=3
# NIFTY options (debit spreads on LIVE Shoonya option prices): PAPER | ALERT | REAL
OPTIONS_MODE=PAPER
OPTIONS_LOTS=1
MAX_OPTION_RISK=6000
# REAL options also need OPTIONS_REAL=yes and 20+ closed options paper trades with profit factor >= 1.2
OPTIONS_REAL=no
# Only for MODE=REAL:
CONSENT=
STATIC_IP_REGISTERED=no
# Extra symbols to always watch (NSE, comma separated)
WATCH=RELIANCE,HDFCBANK,ICICIBANK,INFY,TCS,SBIN,ITC,LT
# Real-time data safety (milliseconds). No new automatic entry unless the feed is LIVE and the price is this fresh.
DATA_LIVE_MS=1500
DATA_STALE_MS=5000
ENTRY_MAX_AGE_MS=2000
MAX_SPREAD_PCT=0.5
MIN_RR=1.0
# Paper fills: REALISTIC (buy at ask / sell at bid + slippage) | INSTANT (at last price)
# Brokerage + STT + exchange + SEBI + GST + stamp duty come from charges.json in this folder (edit it if rates change).
# PAPER_COST_PCT is only the old flat fallback.
PAPER_FILL_MODEL=REALISTIC
PAPER_SLIPPAGE_BPS=5
PAPER_COST_PCT=0.12
# yes = allow PAPER entries on the portal's ~15-min DELAYED prices when Shoonya is down (not recommended)
PAPER_ON_DELAYED=no
VISION_SITE=https://16vitaws.github.io/market-scanner
NTFY_TOPIC=vision-ai-16vitaws-k7q2m9x4
PORT=8765
"""


# ------------------------------------------------------------------ helpers
def now():
    return dt.datetime.now(IST)


def load_settings(path=SETTINGS):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        open(path, "w").write(TEMPLATE)
    cfg = {}
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip()
    for k in list(cfg):
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    return cfg


SECRET_KEYS = ("ANGEL_API_KEY", "ANGEL_PASSWORD", "ANGEL_TOTP_SECRET", "SHOONYA_SECRET", "SHOONYA_ACCESS_TOKEN", "STATIC_PROXY")


def proxy_url(cfg):
    p = ((cfg or {}).get("STATIC_PROXY") or "").strip()
    if not p:
        return None
    return p if "://" in p else "http://" + p


def apply_proxy(cfg):
    """STATIC_PROXY set -> every outbound web request of this program goes through that fixed address (this laptop's own
    screen, 127.0.0.1, never does). Returns the proxy URL or None."""
    p = proxy_url(cfg)
    if not p:
        return None
    for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
        os.environ[k] = p
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
    return p


def ws_proxy_kwargs(cfg):
    """Same fixed address for the live-price WebSocket (websocket-client needs it passed explicitly)."""
    p = proxy_url(cfg)
    if not p:
        return {}
    import urllib.parse as up
    u = up.urlparse(p)
    kw = {"http_proxy_host": u.hostname, "http_proxy_port": u.port or 80, "proxy_type": "http"}
    if u.username:
        kw["http_proxy_auth"] = (up.unquote(u.username), up.unquote(u.password or ""))
    return kw


def scrub(text, cfg):
    s = str(text)[:400]
    for k in SECRET_KEYS:
        if cfg.get(k) and len(cfg[k]) >= 4:
            s = s.replace(cfg[k], "***")
    pu = proxy_url(cfg)
    if pu and "@" in pu:                                              # the proxy password on its own, too
        import urllib.parse as up
        pw = up.urlparse(pu).password
        if pw and len(pw) >= 4:
            s = s.replace(pw, "***").replace(up.unquote(pw), "***")
    return s


def audit(event, **kw):
    row = {"time": now().isoformat(timespec="seconds"), "event": event, **kw}
    try:
        with open(AUDIT, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, default=str) + "\n")
    except OSError:
        pass
    print(json.dumps(row, default=str), flush=True)
    return row


def totp(secret_b32, t=None, step=30, digits=6):
    s = secret_b32.replace(" ", "").upper()
    key = base64.b32decode(s + "=" * (-len(s) % 8))
    h = hmac.new(key, struct.pack(">Q", int((t if t is not None else time.time()) // step)), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return str((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** digits)).zfill(digits)


class TwoFA:
    """2-step verification for REAL money with an authenticator app (Google Authenticator, Microsoft Authenticator,
    Authy...): standard 6-digit time codes (RFC 6238), checked HERE on this laptop - nothing is sent anywhere.
    - Set up once on the local screen (QR code). The secret is kept in ~/vision_live/2fa.json (owner-only file).
    - REAL orders stay locked each day until you type a fresh code ("unlock for today"; ends at midnight IST or
      when the program restarts).
    - Switching the kill switch OFF also needs a code once 2-step is set up.
    - 5 wrong codes -> 5 minutes lock-out. A code can be used only once. Every attempt is written to audit.jsonl.
    Lost the phone? Close the program, delete ~/vision_live/2fa.json, start again and set it up anew (REAL stays
    locked until you do)."""
    MAX_FAILS, LOCK_S, STEP = 5, 300, 30

    def __init__(self, path=None, clock=None):
        self.path = path or os.path.join(HOME, "2fa.json")
        self.clock = clock or time.time
        self.pending, self.unlocked_until, self.fails, self.locked_until, self.last_step = None, None, 0, 0.0, -1
        try:
            self.data = json.load(open(self.path)) if os.path.exists(self.path) else {}
        except (OSError, ValueError):
            self.data = {}

    def enabled(self):
        return bool(self.data.get("secret"))

    def unlocked(self):
        return bool(self.unlocked_until and now() < self.unlocked_until)

    def status(self):
        left = max(0, int(self.locked_until - self.clock()))
        return {"enabled": self.enabled(), "unlocked": self.unlocked(), "since": self.data.get("created"),
                "unlocked_until": self.unlocked_until.isoformat(timespec="minutes") if self.unlocked() else None,
                "lockout_s": left, "setup_pending": bool(self.pending)}

    def _verify(self, secret, code, purpose):
        code = "".join(ch for ch in str(code or "") if ch.isdigit())
        t = self.clock()
        if t < self.locked_until:
            audit("2fa_refused", purpose=purpose, reason="locked out")
            return False, f"Too many wrong codes - wait {int(self.locked_until - t)} s."
        if len(code) != 6:
            return False, "Type the 6-digit code from your authenticator app."
        base = int(t // self.STEP)
        for d in (0, -1, 1):                                    # +/- 30 s for small clock differences
            st = base + d
            if hmac.compare_digest(totp(secret, st * self.STEP), code):
                if st <= self.last_step:
                    audit("2fa_refused", purpose=purpose, reason="code already used")
                    return False, "That code was already used - wait for the next one."
                self.last_step, self.fails = st, 0
                audit("2fa_ok", purpose=purpose)
                return True, "ok"
        self.fails += 1
        if self.fails >= self.MAX_FAILS:
            self.locked_until, self.fails = t + self.LOCK_S, 0
        audit("2fa_wrong", purpose=purpose, fails=self.fails)
        return False, "Wrong code. Check the time on this laptop and your phone are both correct."

    def setup_start(self):
        if self.enabled():
            return {"ok": False, "msg": "2-step is already set up. To start again, close the program and delete 2fa.json."}
        self.pending = base64.b32encode(os.urandom(20)).decode().rstrip("=")
        audit("2fa_setup_started")
        return {"ok": True, "secret": self.pending,
                "uri": f"otpauth://totp/16VITAWS:LIVE?secret={self.pending}&issuer=16VITAWS&algorithm=SHA1&digits=6&period=30"}

    def setup_confirm(self, code):
        if not self.pending:
            return {"ok": False, "msg": "Press 'Set up' first."}
        ok, msg = self._verify(self.pending, code, "setup")
        if not ok:
            return {"ok": False, "msg": msg}
        data = {"secret": self.pending, "created": now().isoformat(timespec="seconds")}
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, self.path)
        self.data, self.pending = data, None
        audit("2fa_enabled")
        return {"ok": True, "msg": "2-step verification is ON. Unlock REAL money each day with a fresh code."}

    def check(self, code, purpose):
        if not self.enabled():
            return False, "2-step verification is not set up."
        return self._verify(self.data["secret"], code, purpose)

    def unlock(self, code):
        ok, msg = self.check(code, "unlock_real")
        if ok:
            n = now()
            self.unlocked_until = n.replace(hour=23, minute=59, second=59, microsecond=0)
            audit("2fa_real_unlocked", until=self.unlocked_until.isoformat(timespec="minutes"))
            msg = "REAL money unlocked until midnight (other safety gates still apply)."
        return {"ok": ok, "msg": msg}

    def lock(self):
        self.unlocked_until = None
        audit("2fa_real_locked")

    def blocker(self):
        if not self.enabled():
            return "2-step verification not set up (authenticator app) - set it up on this laptop's screen"
        if not self.unlocked():
            return "2-step code not entered today - unlock REAL money on this laptop's screen"
        return None


SEGMENTS = ("EQUITY", "OPTIONS")
CONFIRM_TEXT = {"EQUITY": "ENABLE REAL EQUITY TRADING", "OPTIONS": "ENABLE REAL OPTIONS TRADING"}
RISK_DISCLOSURE = ("Real orders use your own money and can lose all of it. Options can expire worthless. The algorithm can be wrong, data can be late, "
                   "the broker or your internet can fail, and a stop-loss is not guaranteed to fill at its price. Nothing here is investment advice. "
                   "Turning this on lets the program send real orders for THIS segment only, today only, within the limits you typed.")


class LiveAuth:
    """Per-segment authorisation for REAL orders. EQUITY and OPTIONS are two separate switches that never grant each other anything.
    - Default for both: DISABLED. Nothing (login, viewing the portal, paper trading, the other segment) can switch one on.
    - A grant needs: the exact confirmation sentence for that segment, the risk acknowledgement, a strategy, and three limits
      (max risk per trade, max loss per day, max quantity). It is held in memory only: closing the program revokes it.
    - It ends at midnight IST (a new trading session needs a new confirmation) and is cancelled by revoke / kill switch.
    - Changing the strategy or the limits means granting again, with the confirmation typed again.
    Checked again on EVERY order in check()."""

    def __init__(self, clock=None):
        self.clock = clock or now
        self.g = {s: None for s in SEGMENTS}

    @staticmethod
    def _midnight(t):
        return (t + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

    def grant(self, segment, strategy, max_risk, max_daily_loss, max_qty, confirm, ack, blocker=None):
        segment = str(segment or "").upper()
        if segment not in SEGMENTS:
            return False, "unknown segment"
        if blocker:
            return False, blocker
        if confirm != CONFIRM_TEXT[segment]:
            return False, f"type exactly: {CONFIRM_TEXT[segment]}"
        if ack is not True:
            return False, "tick the risk disclosure first"
        if not strategy or not isinstance(strategy, str):
            return False, "choose the strategy this authorisation is for"
        try:
            mr, ml, mq = float(max_risk), float(max_daily_loss), int(max_qty)
        except (TypeError, ValueError):
            return False, "max risk per trade, max daily loss and max quantity must be numbers"
        if mr <= 0 or ml <= 0 or mq <= 0 or mr > ml:
            return False, "limits must be above zero and the risk per trade cannot exceed the daily loss limit"
        t = self.clock()
        self.g[segment] = {"segment": segment, "strategy": strategy, "max_risk": mr, "max_daily_loss": ml, "max_qty": mq,
                           "granted_at": t.isoformat(timespec="seconds"), "expires_at": self._midnight(t).isoformat(timespec="seconds")}
        audit("LIVE_AUTH_GRANTED", segment=segment, strategy=strategy, max_risk=mr, max_daily_loss=ml, max_qty=mq, expires=self.g[segment]["expires_at"])
        return True, f"REAL {segment} trading enabled until midnight IST - {segment} only"

    def revoke(self, segment=None, why="revoked by you"):
        for s in ([str(segment).upper()] if segment else SEGMENTS):
            if s in self.g and self.g[s]:
                self.g[s] = None
                audit("LIVE_AUTH_REVOKED", segment=s, why=why)

    def _live(self, segment):
        g = self.g.get(segment)
        if g and self.clock() >= dt.datetime.fromisoformat(g["expires_at"]):
            self.g[segment] = None
            audit("LIVE_AUTH_EXPIRED", segment=segment)
            return None
        return g

    def blocker(self, segment):
        return None if self._live(segment) else f"REAL {segment} trading is DISABLED (not authorised for this session)"

    def check(self, segment, strategy, qty, risk=None, realized_today=0.0):
        """None if this exact order is inside the authorisation, otherwise the reason it is refused."""
        g = self._live(segment)
        if not g:
            return f"REAL {segment} trading is DISABLED (not authorised for this session)"
        if strategy != g["strategy"]:
            return f"strategy {strategy} is not the one authorised ({g['strategy']}) - authorise again"
        if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
            return "order quantity is not a positive whole number"
        if qty > g["max_qty"]:
            return f"quantity {qty} is above the authorised maximum {g['max_qty']}"
        if risk is not None and risk > g["max_risk"]:
            return f"risk Rs {risk:,.0f} is above the authorised maximum per trade Rs {g['max_risk']:,.0f}"
        if -float(realized_today or 0) >= g["max_daily_loss"]:
            return f"daily loss limit Rs {g['max_daily_loss']:,.0f} reached - no more real orders today"
        return None

    def status(self):
        out = {}
        for s in SEGMENTS:
            g = self._live(s)
            out[s] = {"enabled": bool(g), **({k: g[k] for k in ("strategy", "max_risk", "max_daily_loss", "max_qty", "granted_at", "expires_at")} if g else {})}
        out["confirm_text"] = CONFIRM_TEXT
        out["disclosure"] = RISK_DISCLOSURE
        return out


def tick_round(x, up):
    """NSE equity tick size 0.05."""
    n = x / 0.05
    return round((math.ceil(n) if up else math.floor(n)) * 0.05, 2)


def market_state(cal=None):
    """Portal calendar is the authority (holidays); local clock is the fallback."""
    t = now()
    if cal and cal.get("state"):
        # The calendar file is a SNAPSHOT written by a scheduled job (often hours earlier, e.g. 03:22 = "CLOSED").
        # Trust it only while it is fresh; otherwise a night-time "CLOSED" would block every trade all day.
        try:
            snap = dt.datetime.strptime(str(cal.get("local_time"))[:16], "%Y-%m-%d %H:%M").replace(tzinfo=IST)
            if abs((t - snap).total_seconds()) <= 600:
                return cal["state"]
        except Exception:  # noqa
            pass
    if t.weekday() >= 5:
        return "CLOSED"
    if dt.time(9, 15) <= t.time() <= dt.time(15, 30):
        return "OPEN"
    return "CLOSED"


# ------------------------------------------------------------------ live prices
LIVE_SRC = ("shoonya-ws", "angelone-ws")                     # streaming exchange ticks (REST snapshots / portal copies are not "live")
DATA_DEFAULTS = {"DATA_LIVE_MS": "1500", "DATA_STALE_MS": "5000", "ENTRY_MAX_AGE_MS": "2000", "MAX_SPREAD_PCT": "0.5", "MIN_RR": "1.0",
                 "PAPER_FILL_MODEL": "REALISTIC", "PAPER_SLIPPAGE_BPS": "5", "PAPER_COST_PCT": "0.12", "PAPER_ON_DELAYED": "no",
                 "RECONCILE_S": "60", "CLOCK_MAX_OFFSET_MS": "2500"}


def cfgv(cfg, k):
    return (cfg or {}).get(k) or DATA_DEFAULTS[k]


def ist_ms(ts):
    """epoch seconds -> 'HH:MM:SS.mmm' in IST (all comparisons happen in epoch/UTC; IST only for display)."""
    return dt.datetime.fromtimestamp(ts, IST).strftime("%H:%M:%S.%f")[:-3] if ts else None


class Book:
    """THE single real-time market state. Every quote carries: exchange time (t), received time (recv), sequence (seq).
    Impossible ticks are rejected (previous kept), partial updates merge, duplicates are counted, latency is measured,
    1-minute candles are built from the same ticks the algorithm uses. Readers can wait for the next change (event-driven)."""

    def __init__(self):
        self.q, self.lock = {}, threading.Condition()
        self.ticks, self.version = 0, 0
        self.rejected = []
        self.stats = {"rejected": 0, "duplicates": 0, "out_of_order": 0, "future_ts": 0, "last_live_recv": None, "last_any_recv": None, "live_ticks": 0}
        self.lat = collections.deque(maxlen=600)                    # exchange -> this computer, ms (live stream only)
        self.offsets = collections.deque(maxlen=300)                # recv - exchange time, s (clock check)
        self.bars = {}                                              # sym -> {minute_epoch: [o, h, l, c, v_start, v_last]}

    def update(self, sym, d):
        p = d.get("p")
        recv = time.time()
        with self.lock:
            old = self.q.get(sym, {})
            if p is None and old.get("p") and any(d.get(k) is not None for k in ("bid", "ask", "v", "oi", "vwap")):
                p = old["p"]; d = {**d, "p": p}                         # partial tick (only bid/ask/volume/OI changed): merge
            reason = None
            if p is None or not isinstance(p, (int, float)) or not math.isfinite(p) or p <= 0:
                reason = "bad price"
            elif old.get("t") and d.get("t") and d["t"] < old["t"]:
                reason = "out of order"; self.stats["out_of_order"] += 1
            elif (d.get("pc") or old.get("pc")) and sym not in INDEX_NAMES and not sym.startswith("OPT ") and abs(p / (d.get("pc") or old.get("pc")) - 1) > 0.205:
                reason = "move beyond NSE price band"
            elif d.get("h") and d.get("l") and not (d["l"] * 0.9999 <= p <= d["h"] * 1.0001):
                reason = "outside day high/low"
            if reason:
                self.stats["rejected"] += 1
                self.rejected = (self.rejected + [{"sym": sym, "reason": reason, "at": now().strftime("%H:%M:%S")}])[-20:]
                return False
            src = d.get("src")
            if src in LIVE_SRC and old.get("src") == src and d.get("t") and d.get("t") == old.get("t") and all(
                    d.get(k) is None or d.get(k) == old.get(k) for k in ("p", "v", "bid", "ask", "oi")):
                self.stats["duplicates"] += 1                         # identical repeat of the last tick: counted, not re-processed
                return False
            if src in LIVE_SRC and d.get("t"):
                off = recv - d["t"]
                if off < -5:
                    self.stats["future_ts"] += 1                      # exchange time ahead of this clock: clock problem
                self.offsets.append(off)
                self.lat.append(max(0.0, off) * 1000)
            self.q[sym] = {**old, **{k: v for k, v in d.items() if v is not None}, "recv": recv, "seq": old.get("seq", 0) + 1}
            self.ticks += 1; self.version += 1
            self.stats["last_any_recv"] = recv
            if src in LIVE_SRC:
                self.stats["last_live_recv"] = recv; self.stats["live_ticks"] += 1
            if src != "portal-delayed":
                self._bar(sym, self.q[sym])
            self.lock.notify_all()
            return True

    def _bar(self, sym, q):
        ts = q.get("t") or q["recv"]
        m = int(ts // 60 * 60)
        B = self.bars.setdefault(sym, {})
        b = B.get(m)
        v = q.get("v")
        if b is None:
            prev = B[max(B)] if B else None
            B[m] = [q["p"], q["p"], q["p"], q["p"], prev[5] if prev and prev[5] is not None else v, v]
            if len(B) > 420:
                del B[min(B)]
        elif m >= max(B):
            b[1], b[2], b[3], b[5] = max(b[1], q["p"]), min(b[2], q["p"]), q["p"], v if v is not None else b[5]

    def candles(self, sym):
        with self.lock:
            B = dict(self.bars.get(sym) or {})
        return [[m, b[0], b[1], b[2], b[3], (b[5] - b[4]) if b[4] is not None and b[5] is not None and b[5] >= b[4] else None] for m, b in sorted(B.items())]

    def wait_change(self, version, timeout):
        """Block until a new tick arrives (or timeout) - the algorithm and the screen react to ticks, not to a timer."""
        with self.lock:
            if self.version == version:
                self.lock.wait(timeout)
            return self.version

    def get(self, sym):
        with self.lock:
            return dict(self.q.get(sym) or {})

    def snapshot(self):
        with self.lock:
            return {k: dict(v) for k, v in self.q.items()}


def parse_tick(m):
    """SmartWebSocketV2 parsed message -> portal fields. Prices arrive in paise."""
    p = lambda k: (m[k] / 100.0) if m.get(k) not in (None, 0) else None
    out = {"p": p("last_traded_price"), "t": (m.get("exchange_timestamp") or 0) / 1000.0 or None,
           "o": p("open_price_of_the_day"), "h": p("high_price_of_the_day"), "l": p("low_price_of_the_day"),
           "pc": p("closed_price"), "v": m.get("volume_trade_for_the_day"), "vwap": p("average_traded_price")}
    bb, bs = m.get("best_5_buy_data") or [], m.get("best_5_sell_data") or []
    if bb:
        out["bid"] = bb[0].get("price", 0) / 100.0
    if bs:
        out["ask"] = bs[0].get("price", 0) / 100.0
    return out


class Feed(threading.Thread):
    """Angel One login + WebSocket with auto-reconnect (exponential backoff, re-login, resubscribe, snapshot)."""
    daemon = True

    def __init__(self, cfg, book, tokens):
        super().__init__()
        self.cfg, self.book, self.tokens = cfg, book, tokens          # tokens: {token: sym}
        self.state, self.last_error, self.connected_at, self.reconnects = "CONNECTING", "", None, 0
        self.api = None
        self.stop_flag = False
        self.last_msg = None

    def login(self):
        from SmartApi import SmartConnect
        api = SmartConnect(api_key=self.cfg["ANGEL_API_KEY"])
        r = api.generateSession(self.cfg["ANGEL_CLIENT_ID"], self.cfg["ANGEL_PASSWORD"], totp(self.cfg["ANGEL_TOTP_SECRET"]))
        if not r or not r.get("status") or not (r.get("data") or {}).get("jwtToken"):
            raise RuntimeError(f"login failed: {(r or {}).get('errorcode', '')} {(r or {}).get('message', '')}")
        self.api, self.jwt, self.feed_token = api, r["data"]["jwtToken"], api.getfeedToken()
        audit("login_ok", client=self.cfg["ANGEL_CLIENT_ID"][:2] + "***")

    def snapshot_rest(self):
        """After (re)connect: one REST snapshot so prices missed while offline are filled at once."""
        toks = list(self.tokens)
        for i in range(0, len(toks), 50):
            try:
                r = self.api.getMarketData("FULL", {"NSE": toks[i:i + 50]})
                for row in ((r or {}).get("data") or {}).get("fetched") or []:
                    sym = self.tokens.get(str(row.get("symbolToken")))
                    if sym and row.get("ltp"):
                        self.book.update(sym, {"p": float(row["ltp"]), "pc": row.get("close"), "o": row.get("open"), "h": row.get("high"),
                                               "l": row.get("low"), "v": row.get("tradeVolume"), "t": None, "src": "angelone-rest"})
            except Exception as e:  # noqa
                self.last_error = scrub(e, self.cfg)
            time.sleep(1.1)                                            # stay under the documented rate limit

    def run(self):
        import websocket
        from SmartApi.smartWebSocketV2 import SmartWebSocketV2
        parser = SmartWebSocketV2.__new__(SmartWebSocketV2)          # only its binary parser is used
        attempt = 0
        while not self.stop_flag:
            try:
                self.state = "CONNECTING" if attempt == 0 else "RECONNECTING"
                self.login()
                self.snapshot_rest()

                def on_open(ws):
                    ws.send(json.dumps({"correlationID": "vision0001", "action": 1,
                                        "params": {"mode": 3, "tokenList": [{"exchangeType": 1, "tokens": list(self.tokens)}]}}))
                    self.state, self.connected_at = "RESYNCING", time.time()     # LIVE only after the first fresh tick
                    audit("stream_connected", symbols=len(self.tokens))

                def on_data(ws, data, dtype, cont):
                    if dtype != 2 or len(data) < 51:
                        return
                    m = SmartWebSocketV2._parse_binary_data(parser, data)
                    sym = self.tokens.get(str(m.get("token")))
                    if sym:
                        self.last_msg = time.time()
                        d = parse_tick(m); d["src"] = "angelone-ws"
                        self.book.update(sym, d)
                        if self.state == "RESYNCING":
                            self.state = "LIVE"

                def on_error(ws, err):
                    self.last_error = scrub(err, self.cfg)

                ws = websocket.WebSocketApp(WS_URL, on_open=on_open, on_data=on_data, on_error=on_error,
                                            header={"Authorization": self.jwt, "x-api-key": self.cfg["ANGEL_API_KEY"],
                                                    "x-client-code": self.cfg["ANGEL_CLIENT_ID"], "x-feed-token": self.feed_token})
                self.ws = ws
                hb = threading.Thread(target=self._heartbeat, args=(ws,), daemon=True); hb.start()
                ws.run_forever(ping_interval=25, ping_timeout=10)       # certificate verification stays ON
                self.state = "DISCONNECTED"
            except Exception as e:  # noqa
                self.state, self.last_error = "DISCONNECTED", scrub(e, self.cfg)
                audit("stream_error", error=self.last_error)
            if self.stop_flag:
                break
            delay = BACKOFF[min(attempt, len(BACKOFF) - 1)]
            attempt += 1; self.reconnects += 1; self.last_reconnect = now().strftime("%H:%M:%S")
            self.state = "RECONNECTING"
            time.sleep(delay)
            if self.connected_at and time.time() - self.connected_at > 300:
                attempt = 0                                             # it was stable for 5 min: restart the backoff ladder

    def _heartbeat(self, ws):
        while ws.keep_running:
            try:
                ws.send("ping")
            except Exception:  # noqa
                return
            time.sleep(10)

    def place_limit(self, sym, side, qty, limit):
        tok = {s: t for t, s in self.tokens.items()}.get(sym)
        return self.api.placeOrder({"variety": "NORMAL", "tradingsymbol": f"{sym}-EQ", "symboltoken": tok, "transactiontype": side,
                                    "exchange": "NSE", "ordertype": "LIMIT", "producttype": "DELIVERY", "duration": "DAY",
                                    "price": f"{limit:.2f}", "quantity": str(int(qty))})

    def health(self):
        age = (time.time() - self.last_msg) if self.last_msg else None
        st = self.state
        if st == "LIVE" and age is not None and age > 30 and market_state() == "OPEN":
            st = "DEGRADED"                                             # socket open but no ticks for 30 s in market hours
        return {"state": st, "last_tick_age_s": round(age, 1) if age is not None else None, "reconnects": self.reconnects,
                "last_error": self.last_error, "connected_since": dt.datetime.fromtimestamp(self.connected_at, IST).strftime("%H:%M:%S") if self.connected_at else None}


# ------------------------------------------------------------------ Shoonya (Finvasia) - free API, OAuth login once a day
def sh_checksum(client_id, secret, code):
    """GenAcsTok checksum = sha256(client_id + secret + auth_code), as in NorenRestApiOAuth.getAccessToken."""
    return hashlib.sha256((client_id + secret + code).encode("utf-8")).hexdigest()


def sh_code_from(text):
    """Accept the auth code itself or the whole redirect URL the browser landed on."""
    import urllib.parse as up
    t = (text or "").strip()
    if "code=" in t:
        q = up.parse_qs(up.urlparse(t).query) or up.parse_qs(t.split("?", 1)[-1])
        t = (q.get("code") or [""])[0]
    return t.strip()


class ShoonyaAuth:
    """Holds the one-day OAuth session. The password never touches this program - only Shoonya's own login page sees it."""

    def __init__(self, cfg, http=None, path=None):
        import requests
        self.cfg, self.http, self.path = cfg, http or requests, path or SH_SESSION
        self.session = None
        self.fail_reason, self.fail_msg, self.fail_at, self.fail_count = None, None, None, 0
        try:
            s = json.load(open(self.path))
            if s.get("day") == now().date().isoformat() and s.get("access_token"):
                self.session = s                                         # today's token survives a program restart
        except Exception:  # noqa
            pass

    def login_url(self):
        import urllib.parse as up
        base = self.cfg.get("SHOONYA_OAUTH_URL") or SH_OAUTH
        return f"{base}?client_id={up.quote(self.cfg.get('SHOONYA_CLIENT_ID', ''))}"

    def exchange(self, code):
        code = sh_code_from(code)
        if not code:
            raise RuntimeError("no auth code found")
        cid, sec, uid = self.cfg.get("SHOONYA_CLIENT_ID", ""), self.cfg.get("SHOONYA_SECRET", ""), self.cfg.get("SHOONYA_UID", "")
        try:
            r = self.http.post(f"{SH_HOST}/GenAcsTok", timeout=20,
                               data="jData=" + json.dumps({"code": code, "checksum": sh_checksum(cid, sec, code), "uid": uid}))
        except Exception as e:  # noqa - Shoonya drops connections from an IP that is not registered for the API key
            self._fail("NETWORK_OR_IP", "Shoonya refused the connection. Most likely your internet address changed: this computer is now "
                       f"{ip_text(self.http)}. Put that number in 'Primary IP Address' on Shoonya's Api Key Generation page, "
                       "click Update, then click Login to Shoonya again. (If the internet itself is down, wait and try again.)", e)
        try:
            j = r.json() if getattr(r, "content", b"x") else {}
        except ValueError:
            j = {}
        if "access_token" not in j:
            why = str(j.get('emsg') or j.get('stat') or getattr(r, "status_code", "?"))
            kind = classify_login_error(why)
            if kind == "INVALID_IP":
                self._fail(kind, "Shoonya says INVALID_IP: your internet address changed. This computer is now "
                           f"{ip_text(self.http)}. Put exactly that number in 'Primary IP Address' on Shoonya's "
                           "Api Key Generation page, click Update, then click Login to Shoonya again. Automatic retry: OFF.")
            if kind == "CONFIG":
                self._fail(kind, f"Shoonya rejected the API settings ({why}). Check SHOONYA_CLIENT_ID / SHOONYA_SECRET in settings.env "
                           "and the Redirect URL http://127.0.0.1:8765/shoonya/callback on Shoonya's Api Key page. Automatic retry: OFF.")
            if kind == "AUTH_CODE":
                self._fail(kind, f"Shoonya did not accept this login code ({why}). Codes work once and expire fast - click Login to Shoonya again.")
            self._fail(kind, f"Shoonya token exchange failed: {why}")
        self.session = {"day": now().date().isoformat(), "access_token": j["access_token"], "uid": j.get("USERID") or uid,
                        "actid": j.get("actid") or uid, "at": now().isoformat(timespec="seconds")}
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        json.dump(self.session, open(self.path, "w"))
        self.fail_reason, self.fail_msg, self.fail_count = None, None, 0
        ok_ip = check_public_ip(self.http, max_age=30).get("ip")
        if ok_ip:                                                       # remember the address Shoonya accepted
            try:
                json.dump({"ip": ok_ip, "at": now().isoformat(timespec="seconds")}, open(os.path.join(os.path.dirname(self.path), "shoonya_ip.json"), "w"))
            except OSError:
                pass
        try:
            os.chmod(self.path, 0o600)                                    # today's token: readable by this user only
        except OSError:
            pass
        audit("shoonya_login_ok", uid=self.session["uid"][:2] + "***")
        return self.session

    def _fail(self, reason, msg, cause=None):
        self.fail_count = self.fail_count + 1 if reason == self.fail_reason else 1
        self.fail_reason, self.fail_msg, self.fail_at = reason, msg, now().strftime("%H:%M:%S")
        audit("shoonya_login_failed", reason=reason, retryable=False, attempt=self.fail_count)
        if cause is not None:
            raise RuntimeError(msg) from cause
        raise RuntimeError(msg)

    def status(self):
        if self.session:
            return "LOGGED IN"
        return "FAILED" if self.fail_reason else "NOT LOGGED IN"

    def headers(self):
        return {"Authorization": f"Bearer {self.session['access_token']}", "Content-Type": "application/json; charset=utf-8"}

    def post(self, route, values):
        r = self.http.post(f"{SH_HOST}/{route}", data="jData=" + json.dumps(values), headers=self.headers(), timeout=15)
        j = r.json()
        if isinstance(j, dict) and j.get("stat") == "Not_Ok" and "session" in str(j.get("emsg", "")).lower():
            self.session = None                                            # expired: the screen asks for a new login
        return j


def sh_tick(m):
    """Shoonya touchline tick ('tk' full / 'tf' only-changed fields) -> portal fields. 'c' is the previous close."""
    f = lambda k: float(m[k]) if m.get(k) not in (None, "", "0", "0.00") else None
    out = {"p": f("lp"), "o": f("o"), "h": f("h"), "l": f("l"), "pc": f("c"), "vwap": f("ap"), "bid": f("bp1"), "ask": f("sp1")}
    if m.get("v") not in (None, ""):
        out["v"] = int(float(m["v"]))
    for k in ("oi", "poi"):                                    # open interest / previous OI (options)
        if m.get(k) not in (None, ""):
            out[k] = int(float(m[k]))
    if m.get("ft"):
        out["t"] = float(m["ft"])
    return out


def feed_trouble(state, last_error, session):
    """Why a feed is not LIVE, in two plain flags for the portal: does the user have to log in to Shoonya again, or is it just a weak network?
    A weak network alone never clears the session (no needless re-login), but a feed that keeps failing with a session / token error asks for the login."""
    err = (last_error or "").lower()
    net = any(k in err for k in ("timed out", "timeout", "connection", "resolve", "network", "unreachable", "reset", "ssl", "eof", "broken pipe", "temporary failure"))
    auth = any(k in err for k in ("session", "token", "expired", "unauthor", "invalid", "login", "not_ok", "not ok"))
    bad = state in ("DISCONNECTED", "RECONNECTING", "DEGRADED", "CONNECTING")
    need = state == "NEEDS LOGIN" or not session or (bad and auth and not net)
    network = "SLOW" if (bad and net) else ("OK" if state == "LIVE" else None)
    return bool(need), network


class ShoonyaFeed(threading.Thread):
    """Shoonya WebSocket: auth with the day's OAuth token, touchline subscription, reconnect with backoff + REST snapshot."""
    daemon = True

    def __init__(self, cfg, book, tokens, auth):
        super().__init__()
        self.cfg, self.book, self.tokens, self.auth = cfg, book, tokens, auth   # tokens: {token: sym}
        self.state, self.last_error, self.connected_at, self.reconnects = "NEEDS LOGIN", "", None, 0
        self.stop_flag, self.last_msg, self.login_event = False, None, threading.Event()
        if auth.session:
            self.login_event.set()

    def snapshot_rest(self, budget=40):
        """Fill prices missed while offline. Runs in the background with a time budget and stops after 3 failures in a row, so a weak network can never keep the feed stuck on CONNECTING."""
        t0, fails = time.time(), 0
        for tok, sym in list(self.tokens.items()):
            if time.time() - t0 > budget or fails >= 3 or self.stop_flag:
                break
            try:
                ex, tk = tok.split("|") if "|" in tok else ("NSE", tok)
                j = self.auth.post("GetQuotes", {"uid": self.auth.session["uid"], "exch": ex, "token": tk})
                if isinstance(j, dict) and j.get("stat") == "Ok" and j.get("lp"):
                    d = sh_tick(j); d.pop("t", None); d["src"] = "shoonya-rest"
                    self.book.update(sym, d)
                    fails = 0
            except Exception as e:  # noqa
                self.last_error = scrub(e, self.cfg)
                fails += 1
            time.sleep(0.25)

    def run(self):
        import websocket
        attempt = 0
        while not self.stop_flag:
            if not self.auth.session:
                self.state = "NEEDS LOGIN"
                self.login_event.clear(); self.login_event.wait(timeout=30)
                continue
            try:
                self.state = "CONNECTING" if attempt == 0 else "RECONNECTING"
                threading.Thread(target=self.snapshot_rest, daemon=True).start()          # in the background: the socket opens at once
                sess = self.auth.session

                def on_open(ws):
                    ws.send(json.dumps({"t": "a", "uid": sess["uid"], "actid": sess["uid"], "accesstoken": sess["access_token"], "source": "API"}))

                def on_message(ws, msg):
                    m = json.loads(msg)
                    t = m.get("t")
                    if t in ("ak", "ck"):
                        if m.get("s") == "OK":
                            ws.send(json.dumps({"t": "t", "k": "#".join(sh_key(tok) for tok in self.tokens)}))
                            # subscribed - but NOT live until fresh data actually arrives (an open socket is not proof)
                            self.state, self.connected_at, self.subscribed_at = "RESYNCING", time.time(), time.time()
                            audit("stream_connected", broker="shoonya", symbols=len(self.tokens))
                        else:
                            self.last_error = f"websocket auth refused: {m.get('s')}"
                            self.auth.session = None; ws.close()
                    elif t in ("tk", "tf"):
                        sym = self.tokens.get(f"{m.get('e')}|{m.get('tk')}") or self.tokens.get(str(m.get("tk")))
                        if sym:
                            self.last_msg = time.time()
                            d = sh_tick(m); d["src"] = "shoonya-ws"
                            self.book.update(sym, d)
                            if self.state == "RESYNCING":
                                self.state = "LIVE"                       # first fresh tick after (re)subscribe

                def on_error(ws, err):
                    self.last_error = scrub(err, self.cfg)

                ws = websocket.WebSocketApp(SH_WS, on_open=on_open, on_message=on_message, on_error=on_error)
                self.ws = ws
                ws.run_forever(ping_interval=3, ping_payload='{"t":"h"}', **ws_proxy_kwargs(self.cfg))   # certificate verification stays ON
                self.state = "DISCONNECTED"
            except Exception as e:  # noqa
                self.state, self.last_error = "DISCONNECTED", scrub(e, self.cfg)
                audit("stream_error", broker="shoonya", error=self.last_error)
            if self.stop_flag:
                break
            delay = BACKOFF[min(attempt, len(BACKOFF) - 1)]
            attempt += 1; self.reconnects += 1; self.last_reconnect = now().strftime("%H:%M:%S")
            self.state = "RECONNECTING"
            time.sleep(delay)
            if self.connected_at and time.time() - self.connected_at > 300:
                attempt = 0

    # ---- broker account (used for REAL-mode resync / reconciliation; read-only except cancel)
    def _acct(self):
        return {"uid": self.auth.session["uid"], "actid": self.auth.session["actid"]}

    def order_book(self):
        j = self.auth.post("OrderBook", {"uid": self.auth.session["uid"]})
        return j if isinstance(j, list) else []

    def positions(self):
        j = self.auth.post("PositionBook", self._acct())
        return j if isinstance(j, list) else []

    def limits(self):
        j = self.auth.post("Limits", self._acct())
        return j if isinstance(j, dict) and j.get("stat") == "Ok" else None

    def cancel_order(self, oid):
        j = self.auth.post("CancelOrder", {"uid": self.auth.session["uid"], "norenordno": str(oid)})
        return isinstance(j, dict) and j.get("stat") == "Ok"

    def tpseries(self, exch, token, st, et):
        """Today's real 1-minute candles from Shoonya (chart history before this program started)."""
        j = self.auth.post("TPSeries", {"uid": self.auth.session["uid"], "exch": exch, "token": str(token), "st": str(int(st)), "et": str(int(et)), "intrv": "1"})
        out = []
        for r in j if isinstance(j, list) else []:
            try:
                ts = int(r["ssboe"]) if r.get("ssboe") else int(dt.datetime.strptime(r["time"], "%d-%m-%Y %H:%M:%S").replace(tzinfo=IST).timestamp())
                out.append([ts, float(r["into"]), float(r["inth"]), float(r["intl"]), float(r["intc"]), int(float(r.get("intv") or 0))])
            except (KeyError, ValueError, TypeError):
                continue
        return sorted(out)

    def add_tokens(self, more):
        """Subscribe extra instruments (e.g. today's option legs) without reconnecting."""
        new = {k: v for k, v in more.items() if k not in self.tokens}
        self.tokens.update(new)
        ws = getattr(self, "ws", None)
        if new and ws is not None and self.state == "LIVE":
            try:
                ws.send(json.dumps({"t": "t", "k": "#".join(sh_key(k) for k in new)}))
            except Exception as e:  # noqa
                self.last_error = scrub(e, self.cfg)

    def place_limit(self, sym, side, qty, limit):
        return self.place_order("NSE", f"{sym}-EQ", side, qty, limit, "C")

    def place_order(self, exch, tsym, side, qty, limit, prd):
        import urllib.parse as up
        j = self.auth.post("PlaceOrder", {"ordersource": "API", "uid": self.auth.session["uid"], "actid": self.auth.session["actid"],
                                          "trantype": "B" if side == "BUY" else "S", "prd": prd, "exch": exch, "tsym": up.quote_plus(tsym),
                                          "qty": str(int(qty)), "dscqty": "0", "prctyp": "LMT", "prc": f"{limit:.2f}", "ret": "DAY",
                                          "remarks": "vision_live"})
        if isinstance(j, dict) and j.get("stat") == "Ok":
            return j.get("norenordno")
        raise RuntimeError(f"order rejected: {(j or {}).get('emsg') if isinstance(j, dict) else j}")

    def health(self):
        age = (time.time() - self.last_msg) if self.last_msg else None
        st = self.state
        if st == "LIVE" and age is not None and age > 30 and market_state() == "OPEN":
            st = "DEGRADED"
        login_needed, network = feed_trouble(st, self.last_error, self.auth.session)
        if st == "RESYNCING" and market_state() != "OPEN":
            st = "CONNECTED - MARKET CLOSED"                       # logged in and subscribed; prices start when NSE opens (not an error)
        return {"state": st, "last_tick_age_s": round(age, 1) if age is not None else None, "reconnects": self.reconnects,
                "last_reconnect": getattr(self, "last_reconnect", None), "method": "WebSocket (touchline)",
                "last_error": self.last_error, "broker": "shoonya", "login_url": "/shoonya/login" if (st == "NEEDS LOGIN" or login_needed) else None,
                "login_needed": login_needed, "network": network,
                "connected_since": dt.datetime.fromtimestamp(self.connected_at, IST).strftime("%H:%M:%S") if self.connected_at else None}


def sh_symbol_tokens(http, watch):
    """{sym: token} from Shoonya's public NSE symbol master (zip of a CSV: Exchange,Token,LotSize,Symbol,TradingSymbol,...)."""
    import io, zipfile, csv
    out = {s: SH_INDEX_TOKENS[s] for s in watch if s in SH_INDEX_TOKENS}
    z = zipfile.ZipFile(io.BytesIO(cached_get(http, SH_SYMBOLS, "nse")))
    rows = csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8"))
    want = {s for s in watch if s not in out}
    for row in rows:
        ts = (row.get("TradingSymbol") or "").strip()
        if ts.endswith("-EQ") and ts[:-3] in want:
            out[ts[:-3]] = (row.get("Token") or "").strip()
    return out


RAW_SITE = "https://raw.githubusercontent.com/16VITAWS/market-scanner/gh-pages/"
PORTAL_QUOTES = "https://raw.githubusercontent.com/16VITAWS/market-scanner/live-data/api/quotes.json"


class PortalDelayedFeed(threading.Thread):
    """No working broker login (e.g. INVALID_IP)? Keep the PAPER engine useful with the portal's free quotes:
    ~15 minutes behind the exchange, refreshed about every 2 minutes in market hours. Always labelled DELAYED,
    never called live, and never used for real orders."""
    daemon = True

    def __init__(self, http, book, syms, needed, url=PORTAL_QUOTES):
        super().__init__()
        self.http, self.book, self.syms, self.needed, self.url = http, book, syms, needed, url
        self.last_ok, self.last_error, self.count = None, "", 0

    def pull(self):
        j = self.http.get(f"{self.url}?t={int(time.time())}", timeout=20).json()
        n = 0
        for sym in list(self.syms()):
            q = (j.get("quotes") or {}).get(sym) or {}
            if not q.get("p") or not q.get("t"):
                continue
            try:
                t = dt.datetime.fromisoformat(str(q["t"]).replace("Z", "+00:00")).timestamp()
            except ValueError:
                continue
            if (self.book.get(sym).get("t") or 0) >= t:
                continue                                                  # nothing newer
            if self.book.update(sym, {"p": q["p"], "pc": q.get("pc"), "o": q.get("day_o"), "h": q.get("day_h"), "l": q.get("day_l"),
                                      "v": q.get("day_v"), "t": t, "src": "portal-delayed"}):
                n += 1
        self.last_ok, self.count = now().strftime("%H:%M:%S"), n
        return n

    def run(self):
        while True:
            if self.needed():
                try:
                    self.pull()
                except Exception as e:  # noqa
                    self.last_error = str(e)[:200]
            time.sleep(60)


IP_SOURCES = ("https://api.ipify.org", "https://checkip.amazonaws.com", "https://icanhazip.com", "https://ifconfig.me/ip")
_IP_CACHE = {"at": 0.0, "res": None}
SH_IP_FILE = os.path.join(HOME, "shoonya_ip.json")


def _public(s):
    """Only a real internet (public) address counts - never 127.0.0.1 / 192.168.x / 10.x / 172.16-31.x."""
    import ipaddress
    try:
        a = ipaddress.ip_address((s or "").strip())
    except ValueError:
        return None
    return str(a) if a.is_global else None


def check_public_ip(http, max_age=120, sources=IP_SOURCES):
    """This computer's outbound internet address, asked from several services. Cached; never polled continuously.
    status OK = services agree; UNCERTAIN = they disagree (we do not guess); LOOKUP_FAILED = none answered."""
    if max_age and _IP_CACHE["res"] and time.time() - _IP_CACHE["at"] < max_age:
        return _IP_CACHE["res"]
    v4, v6, asked = [], [], 0
    for u in sources:
        asked += 1
        try:
            ip = _public(http.get(u, timeout=6).text)
        except Exception:  # noqa
            ip = None
        if ip:
            (v6 if ":" in ip else v4).append(ip)
        if len(v4) >= 2 and len(set(v4)) == 1:
            break                                                     # two services agree - enough
    if len(set(v4)) == 1 or (not v4 and len(set(v6)) == 1):
        ip = (v4 or v6)[0]
        res = {"ip": ip, "status": "OK", "agree": len(v4 or v6), "asked": asked}
    elif v4 or v6:
        res = {"ip": None, "status": "UNCERTAIN", "seen": sorted(set(v4 + v6)), "asked": asked}
    else:
        res = {"ip": None, "status": "LOOKUP_FAILED", "asked": asked}
    res["checked"] = now().strftime("%H:%M:%S")
    _IP_CACHE.update(at=time.time(), res=res)
    return res


def public_ip(http):
    return check_public_ip(http, max_age=30)["ip"]


def ip_text(http):
    r = check_public_ip(http, max_age=30)
    if r["ip"]:
        return r["ip"]
    if r["status"] == "UNCERTAIN":
        return "not certain (services disagree: " + ", ".join(r.get("seen", [])) + ")"
    return "unknown - the address check did not answer (is the internet working?)"


def accepted_ip():
    """The last internet address Shoonya actually accepted a login from (saved after every successful login)."""
    try:
        return json.load(open(SH_IP_FILE)).get("ip")
    except Exception:  # noqa
        return None


def registered_ip(cfg):
    return (cfg.get("SHOONYA_REGISTERED_IP") or "").strip() or accepted_ip()


def classify_login_error(msg):
    """CONFIG/IP problems need YOU to change something - never retried automatically. Others: start a fresh login."""
    m = (msg or "").upper()
    if "INVALID_IP" in m or "IP_NOT" in m:
        return "INVALID_IP"
    if any(w in m for w in ("CLIENT", "SECRET", "CHECKSUM", "NOT ENABLED", "REDIRECT", "APP KEY", "APPKEY")):
        return "CONFIG"
    if any(w in m for w in ("CODE", "EXPIRED", "TOKEN", "SESSION")):
        return "AUTH_CODE"
    return "BROKER"


def sh_key(tok):
    return tok if "|" in tok else f"NSE|{tok}"


def _expiry_date(txt):
    txt = (txt or "").strip().upper()
    for f in ("%d-%b-%Y", "%d%b%Y", "%Y-%m-%d", "%d-%m-%Y", "%d%b%y", "%d-%b-%y"):
        try:
            return dt.datetime.strptime(txt, f).date()
        except ValueError:
            pass
    return None


def cached_get(http, url, name, tries=3, timeout=45):
    """Shoonya's public lists change once a day: keep today's copy on disk so a restart never waits on a big download again."""
    today = now().date().isoformat()
    path = os.path.join(HOME, f"cache_{name}_{today}.bin")
    try:
        if os.path.getsize(path) > 1000:
            return open(path, "rb").read()
    except OSError:
        pass
    last = None
    for i in range(tries):
        try:
            r = http.get(url, timeout=timeout)
            r.raise_for_status()
            try:
                os.makedirs(HOME, exist_ok=True)
                for old in glob.glob(os.path.join(HOME, f"cache_{name}_*.bin")):
                    os.remove(old)
                open(path, "wb").write(r.content)
            except OSError:
                pass
            return r.content
        except Exception as e:  # noqa
            last = e
            time.sleep(2 + i * 3)
    raise last


def sh_option_legs(http, sig):
    """Find today's two option contracts in Shoonya's public NFO symbol master.
    Returns {'long': {token, tsym, lot, strike}, 'short': {...}} or raises with the reason."""
    import io, zipfile, csv
    exp = dt.date.fromisoformat(sig["expiry"])
    ot = "PE" if sig["kind"] == "P" else "CE"
    want = {int(round(float(sig["k_long"]))): "long", int(round(float(sig["k_short"]))): "short"}
    z = zipfile.ZipFile(io.BytesIO(cached_get(http, SH_NFO, "nfo")))
    rows = csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8"))
    out = {}
    for row in rows:
        g = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        if g.get("symbol") != sig.get("underlying", "NIFTY") or g.get("optiontype") != ot or not g.get("instrument", "").startswith("OPTIDX"):
            continue
        if _expiry_date(g.get("expiry")) != exp:
            continue
        try:
            k = int(round(float(g.get("strikeprice") or 0)))
        except ValueError:
            continue
        if k in want:
            out[want[k]] = {"token": g["token"], "tsym": g.get("tradingsymbol"), "lot": int(float(g.get("lotsize") or sig.get("lot") or 0)), "strike": k}
    if len(out) != 2:
        raise RuntimeError(f"option contracts not found in Shoonya's list ({sig['name']})")
    return out


# ------------------------------------------------------------------ AI option chain (CE/PE auto-selection)
CHAIN_DEFAULTS = {"OPT_CHAIN_UNDERLYINGS": "", "OPT_CHAIN_STRIKES": "5", "OPT_MIN_DTE": "1", "OPT_MIN_SCORE": "75", "OPT_MONEY_PCT": "60", "OPT_MAX_LOSS_PCT": "5",
                  "OPT_MAX_SPREAD_PCT": "3", "OPT_SL_PCT": "25", "OPT_RR": "2", "OPT_MAX_TRADES_DAY": "3", "OPT_LOTS": "1",
                  "OPT_W_LIQ": "25", "OPT_W_SPREAD": "15", "OPT_W_MONEY": "30", "OPT_W_MOM": "20", "OPT_W_OI": "10",
                  "OPT_NO_ENTRY_BEFORE": "09:30", "OPT_NO_ENTRY_AFTER": "14:30", "OPT_FORCE_EXIT": "15:15", "OPT_STALE_S": "5"}


def nfo_index_options(http, underlyings):
    """All live index-option contracts for the given underlyings from Shoonya's NFO master (symbols, tokens, lot sizes
    come ONLY from this list - never guessed). -> {underlying: {expiry(date): {strike(float): {'CE': {...}, 'PE': {...}}}}}"""
    import io, zipfile, csv
    z = zipfile.ZipFile(io.BytesIO(cached_get(http, SH_NFO, "nfo")))
    out = {u: {} for u in underlyings}
    futs = {}
    for row in csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8")):
        g = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        u = g.get("symbol")
        if u in out and g.get("instrument") == "FUTIDX":                    # index futures: contract list comes only from the exchange master
            fe = _expiry_date(g.get("expiry"))
            if fe:
                futs.setdefault(u, []).append({"expiry": fe, "token": g["token"], "tsym": g.get("tradingsymbol"), "lot": int(float(g.get("lotsize") or 0))})
            continue
        if u not in out or not g.get("instrument", "").startswith("OPTIDX") or g.get("optiontype") not in ("CE", "PE"):
            continue
        e = _expiry_date(g.get("expiry"))
        try:
            k = float(g.get("strikeprice") or 0)
        except ValueError:
            continue
        if not e or k <= 0:
            continue
        out[u].setdefault(e, {}).setdefault(k, {})[g["optiontype"]] = {
            "token": g["token"], "tsym": g.get("tradingsymbol"), "lot": int(float(g.get("lotsize") or 0)), "tick": float(g.get("ticksize") or 0.05)}
    nfo_index_options.futures = futs
    return out


def nfo_stock_master(http):
    """Every F&O STOCK: its option contracts (nearest expiries) and its futures, straight from Shoonya's NFO list.
    -> (opts {sym: {expiry: {strike: {'CE': {...}, 'PE': {...}}}}}, futs {sym: [{expiry, token, tsym, lot}]})"""
    import io, zipfile, csv
    z = zipfile.ZipFile(io.BytesIO(cached_get(http, SH_NFO, "nfo")))
    opts, futs = {}, {}
    for row in csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8")):
        g = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        ins, u = g.get("instrument"), g.get("symbol")
        if not u or ins not in ("FUTSTK", "OPTSTK"):
            continue
        e = _expiry_date(g.get("expiry"))
        if not e:
            continue
        try:
            lot = int(float(g.get("lotsize") or 0))
        except ValueError:
            lot = 0
        if ins == "FUTSTK":
            futs.setdefault(u, []).append({"expiry": e, "token": g["token"], "tsym": g.get("tradingsymbol"), "lot": lot})
            continue
        if g.get("optiontype") not in ("CE", "PE"):
            continue
        try:
            k = float(g.get("strikeprice") or 0)
        except ValueError:
            continue
        if k > 0:
            opts.setdefault(u, {}).setdefault(e, {}).setdefault(k, {})[g["optiontype"]] = {"token": g["token"], "tsym": g.get("tradingsymbol"), "lot": lot, "tick": float(g.get("ticksize") or 0.05)}
    return opts, futs


SECTOR_MAP = {
    "Banks": "HDFCBANK ICICIBANK SBIN KOTAKBANK AXISBANK INDUSINDBK BANKBARODA PNB CANBK IDFCFIRSTB FEDERALBNK AUBANK BANDHANBNK RBLBANK UNIONBANK YESBANK INDIANB BANKINDIA",
    "Financial services": "BAJFINANCE BAJAJFINSV CHOLAFIN SHRIRAMFIN MUTHOOTFIN MANAPPURAM LICHSGFIN PFC RECLTD POONAWALLA JIOFIN SBICARD PNBHOUSING HDFCAMC CDSL BSE ANGELONE KFINTECH IIFL SBILIFE HDFCLIFE ICICIPRULI ICICIGI LICI PAYTM POLICYBZR",
    "IT": "TCS INFY WIPRO HCLTECH TECHM LTIM PERSISTENT COFORGE MPHASIS OFSS KPITTECH TATAELXSI TATATECH CYIENT",
    "Auto": "MARUTI M&M TATAMOTORS BAJAJ-AUTO EICHERMOT HEROMOTOCO TVSMOTOR ASHOKLEY BOSCHLTD MOTHERSON BHARATFORG EXIDEIND SONACOMS UNOMINDA APOLLOTYRE MRF BALKRISIND TIINDIA",
    "Pharma & healthcare": "SUNPHARMA DRREDDY CIPLA DIVISLAB LUPIN AUROPHARMA TORNTPHARM ZYDUSLIFE ALKEM GLENMARK BIOCON LAURUSLABS MANKIND APOLLOHOSP MAXHEALTH FORTIS SYNGENE GRANULES IPCALAB",
    "FMCG": "HINDUNILVR ITC NESTLEIND BRITANNIA DABUR GODREJCP MARICO COLPAL TATACONSUM UBL VBL PATANJALI RADICO UNITDSPR",
    "Metals & mining": "TATASTEEL JSWSTEEL HINDALCO VEDL JINDALSTEL SAIL NMDC NATIONALUM HINDZINC APLAPOLLO JSL",
    "Energy & power": "RELIANCE ONGC BPCL IOC GAIL OIL HINDPETRO PETRONET COALINDIA NTPC POWERGRID TATAPOWER ADANIGREEN ADANIENSOL JSWENERGY NHPC TORNTPOWER IGL MGL SUZLON",
    "Infra & capital goods": "LT SIEMENS ABB HAL BEL BHEL CGPOWER POLYCAB HAVELLS DIXON KEI CUMMINS RVNL IRFC IRCTC CONCOR ADANIPORTS ADANIENT GMRAIRPORT SUPREMEIND",
    "Cement & materials": "ULTRACEMCO AMBUJACEM SHREECEM GRASIM ACC DALBHARAT",
    "Chemicals": "PIDILITIND SRF UPL PIIND TATACHEM DEEPAKNTR NAVINFLUOR",
    "Consumer & retail": "TITAN TRENT DMART PAGEIND JUBLFOOD NYKAA ETERNAL ZOMATO PVRINOX KALYANKJIL VOLTAS BLUESTARCO CROMPTON ASIANPAINT BERGEPAINT",
    "Realty": "DLF GODREJPROP OBEROIRLTY PHOENIXLTD PRESTIGE LODHA",
    "Telecom & media": "BHARTIARTL IDEA INDUSTOWER TATACOMM ZEEL SUNTV",
}
SECTOR_OF = {sym: sec for sec, syms in SECTOR_MAP.items() for sym in syms.split()}


def fut_sym(u, expiry):
    return f"FUT {u} {expiry}"


def chain_window(master, underlying, spot, n=5, min_dte=1, today=None):
    """Nearest expiry at least `min_dte` days away; ATM = the listed strike nearest to spot (never an assumed interval);
    ATM +/- n listed strikes that have BOTH a CE and a PE."""
    today = today or now().date()
    exps = sorted(e for e in (master.get(underlying) or {}) if (e - today).days >= min_dte)
    if not exps or not spot:
        return None
    exp = exps[0]
    strikes = sorted(k for k, v in master[underlying][exp].items() if "CE" in v and "PE" in v)
    if not strikes:
        return None
    atm = min(strikes, key=lambda k: abs(k - spot))
    i = strikes.index(atm)
    win = strikes[max(0, i - n): i + n + 1]
    return {"underlying": underlying, "expiry": exp.isoformat(), "dte": (exp - today).days, "atm": atm, "spot_at_build": spot,
            "rows": [{"strike": k, "CE": master[underlying][exp][k]["CE"], "PE": master[underlying][exp][k]["PE"]} for k in win]}


def chain_sym(u, expiry, strike, ot):
    return f"OPT {u} {expiry} {strike:g} {ot}"


def _pct_rank(vals):
    xs = sorted(v for v in vals if v is not None)
    return (lambda v: None if v is None or not xs else 100.0 * sum(1 for x in xs if x <= v) / len(xs))


def rank_side(book, ch, side, cfg, now_ts=None, stale_s=30, fit=None):
    """Score every CE (or PE) in the window 0-100 with configurable weights. Hard filters: live two-sided quote, fresh, spread."""
    now_ts = now_ts or time.time()
    w = {k: float(cfg.get(f"OPT_W_{k}") or CHAIN_DEFAULTS[f"OPT_W_{k}"]) for k in ("LIQ", "SPREAD", "MONEY", "MOM", "OI")}
    max_sp = float(cfg.get("OPT_MAX_SPREAD_PCT") or CHAIN_DEFAULTS["OPT_MAX_SPREAD_PCT"]) / 100
    rows = ch["rows"]
    ks = [r["strike"] for r in rows]
    ai = ks.index(ch["atm"])
    c = []
    for j, r in enumerate(rows):
        q = book.get(chain_sym(ch["underlying"], ch["expiry"], r["strike"], side))
        d = {"strike": r["strike"], "type": side, "tsym": r[side]["tsym"], "token": r[side]["token"], "lot": r[side]["lot"],
             "ltp": q.get("p"), "bid": q.get("bid"), "ask": q.get("ask"), "volume": q.get("v"), "oi": q.get("oi"),
             "oi_chg": (q["oi"] - q["poi"]) if q.get("oi") is not None and q.get("poi") is not None else None,
             "prem_chg_pct": ((q["p"] / q["pc"] - 1) * 100) if q.get("p") and q.get("pc") else None,
             "age_s": round(now_ts - q["recv"], 1) if q.get("recv") else None}
        steps = j - ai                                         # + above ATM
        d["itm_steps"] = -steps if side == "CE" else steps     # >0 in the money, <0 out of the money
        d["moneyness"] = "ATM" if steps == 0 else ("ITM" if d["itm_steps"] > 0 else "OTM")
        why = None
        if not d["ltp"] or not d["bid"] or not d["ask"]:
            why = "no live two-sided quote"
        elif d["age_s"] is None or d["age_s"] > stale_s:
            why = f"quote older than {stale_s} s"
        else:
            mid = (d["bid"] + d["ask"]) / 2
            d["spread_pct"] = round((d["ask"] - d["bid"]) / mid * 100, 2) if mid else None
            if d["spread_pct"] is None or d["spread_pct"] / 100 > max_sp:
                why = f"spread {d['spread_pct']}% wider than {max_sp * 100:g}%"
        if not why and fit:
            why = fit(d)                                          # money rules: a contract the pot cannot take is not "the best" - the next one is tried
        d["rejected"] = why
        c.append(d)
    ok = [d for d in c if not d["rejected"]]
    rv, ro, rm, rc = (_pct_rank([d[k] for d in ok]) for k in ("volume", "oi", "prem_chg_pct", "oi_chg"))
    for d in ok:
        liq = [x for x in (rv(d["volume"]), ro(d["oi"])) if x is not None]
        s = {"liquidity": sum(liq) / len(liq) if liq else 0.0,
             "spread": max(0.0, 100 * (1 - d["spread_pct"] / (max_sp * 100))),
             "moneyness": {0: 100, 1: 100, -1: 80, 2: 70, -2: 50}.get(d["itm_steps"], 0),   # near-ATM / 1 ITM preferred (delta ~0.5-0.6)
             "momentum": rm(d["prem_chg_pct"]) if d["prem_chg_pct"] is not None else 50.0,
             "oi": rc(d["oi_chg"]) if d["oi_chg"] is not None else 50.0}
        d["scores"] = {k: round(v, 1) for k, v in s.items()}
        d["score"] = round((w["LIQ"] * s["liquidity"] + w["SPREAD"] * s["spread"] + w["MONEY"] * s["moneyness"] + w["MOM"] * s["momentum"]
                            + w["OI"] * s["oi"]) / sum(w.values()), 1)
    return sorted(c, key=lambda d: -(d.get("score") or -1))


def market_bias(q, regime):
    """Stage 1: direction of the UNDERLYING from live facts only. Each check is +1 bullish / -1 bearish."""
    pts, why = 0, []
    p, vw, pc, o = q.get("p"), q.get("vwap"), q.get("pc"), q.get("o")
    if p and vw:
        pts += (p > vw) - (p < vw); why.append(("above" if p > vw else "below" if p < vw else "at") + f" VWAP {vw:,.2f}")
    if p and pc:
        ch = (p / pc - 1) * 100
        if abs(ch) >= 0.3:
            pts += 1 if ch > 0 else -1
        why.append(f"day change {ch:+.2f}%")
    if p and o:
        pts += (p > o) - (p < o); why.append(("above" if p > o else "below" if p < o else "at") + f" today's open {o:,.2f}")
    if regime in ("BULL", "BEAR"):
        pts += 1 if regime == "BULL" else -1; why.append(f"portal market regime {regime}")
    bias = "BULLISH" if pts >= 2 else "BEARISH" if pts <= -2 else "SIDEWAYS"
    return {"bias": bias, "points": pts, "confidence": round(min(abs(pts), 4) / 4 * 100), "why": why}


def decide(book, ch, cfg, regime, market="OPEN", now_ts=None, fit=None):
    """Stage 2 + final decision. Returns BUY_CE / BUY_PE / WATCH_CE / WATCH_PE / NO_TRADE with every reason. Never forced."""
    now_ts = now_ts or time.time()
    stale = float(cfg.get("OPT_STALE_S") or CHAIN_DEFAULTS["OPT_STALE_S"])
    min_score = float(cfg.get("OPT_MIN_SCORE") or CHAIN_DEFAULTS["OPT_MIN_SCORE"])
    u = ch["underlying"]
    q = book.get(u)
    out = {"underlying": u, "spot": q.get("p"), "expiry": ch["expiry"], "dte": ch["dte"], "atm": ch["atm"], "min_score": min_score}
    ce, pe = rank_side(book, ch, "CE", cfg, now_ts, stale, fit), rank_side(book, ch, "PE", cfg, now_ts, stale, fit)
    out["ce"], out["pe"] = ce, pe
    out["best_ce"] = next((d for d in ce if not d["rejected"]), None)
    out["best_pe"] = next((d for d in pe if not d["rejected"]), None)
    # option-chain intelligence (from live OI/volume only)
    oi_ce = {d["strike"]: d["oi"] for d in ce if d.get("oi")}
    oi_pe = {d["strike"]: d["oi"] for d in pe if d.get("oi")}
    out["intel"] = {"pcr": round(sum(oi_pe.values()) / sum(oi_ce.values()), 2) if oi_ce and oi_pe and sum(oi_ce.values()) else None,
                    "resistance": max(oi_ce, key=oi_ce.get) if oi_ce else None, "support": max(oi_pe, key=oi_pe.get) if oi_pe else None,
                    "top_ce_volume": max(ce, key=lambda d: d.get("volume") or 0)["strike"] if any(d.get("volume") for d in ce) else None,
                    "top_pe_volume": max(pe, key=lambda d: d.get("volume") or 0)["strike"] if any(d.get("volume") for d in pe) else None}
    age = (now_ts - q["recv"]) if q.get("recv") else None
    if market != "OPEN":
        out.update(decision="NO_TRADE", reasons=[f"market is {market}"], action="WAIT"); return out
    if not q.get("p") or age is None or age > stale:
        out.update(decision="NO_TRADE", paused=True, reasons=[f"TRADING PAUSED - DATA SAFETY: {u} price is {'missing' if age is None else f'{age:.0f} s old'}"],
                   action="WAIT"); return out
    b = market_bias(q, regime)
    out["bias"] = b
    if b["bias"] == "SIDEWAYS":
        out.update(decision="NO_TRADE", action="WAIT", reasons=[f"market direction unclear ({'; '.join(b['why'])})",
                   f"best CE score {out['best_ce']['score'] if out['best_ce'] else '-'}, best PE score {out['best_pe']['score'] if out['best_pe'] else '-'}"]); return out
    side = "CE" if b["bias"] == "BULLISH" else "PE"
    best = out["best_" + side.lower()]
    if not best:
        out.update(decision="NO_TRADE", action="WAIT", reasons=[f"{b['bias']} but no {side} passes the liquidity/spread/freshness filters"]); return out
    score = round(0.5 * b["confidence"] + 0.5 * best["score"], 1)
    sl_pct = float(cfg.get("OPT_SL_PCT") or CHAIN_DEFAULTS["OPT_SL_PCT"]) / 100
    rr = float(cfg.get("OPT_RR") or CHAIN_DEFAULTS["OPT_RR"])
    entry = best["ask"]
    plan = {"entry": entry, "stop": round(entry * (1 - sl_pct), 2), "target": round(entry * (1 + sl_pct * rr), 2), "rr": f"1 : {rr:g}"}
    reasons = [f"underlying {b['bias'].lower()}: " + "; ".join(b["why"]),
               f"{best['tsym']}: {best['moneyness']}, spread {best['spread_pct']}%, liquidity {best['scores']['liquidity']:.0f}/100, "
               f"premium momentum {best['scores']['momentum']:.0f}/100, OI change {best['scores']['oi']:.0f}/100"]
    warn = []
    if ch["dte"] <= 1:
        warn.append("expiry is very close - premium decays fast")
    if best["spread_pct"] > 1.5:
        warn.append(f"spread {best['spread_pct']}% is on the wide side")
    if (out["intel"]["resistance"] and side == "CE" and q["p"] < out["intel"]["resistance"] <= q["p"] * 1.005):
        warn.append(f"big call OI just above at {out['intel']['resistance']:g} (possible resistance)")
    if (out["intel"]["support"] and side == "PE" and q["p"] > out["intel"]["support"] >= q["p"] * 0.995):
        warn.append(f"big put OI just below at {out['intel']['support']:g} (possible support)")
    dec = ("BUY_" if score >= min_score else "WATCH_" if score >= min_score - 15 else "NO_TRADE") + ("" if score < min_score - 15 else side)
    if dec == "NO_TRADE":
        reasons.append(f"combined score {score} is below the minimum {min_score:g}")
    out.update(decision=dec, side=side, contract=best, score=score, confidence="HIGH" if score >= 85 else "MEDIUM" if score >= min_score else "LOW",
               plan=plan, reasons=reasons, warnings=warn, action="BUY" if dec.startswith("BUY") else "WAIT",
               sell_open_note="Selling options to OPEN (short) is blocked: margin/SPAN cannot be verified from here.")
    return out


class ChainTrader:
    """PAPER-ONLY single-leg trades on the AI chain decision (BUY_OPEN at the ask, SELL_EXIT at the bid, configured slippage). Never sends a
    broker order: it has no feed/broker reference at all. One position at a time, stop + target + trailing stop, daily trade limit,
    time exits. Before every entry the LATEST quote is re-checked (age + price move) - an old decision is never executed blindly."""
    STRATEGY = "AI Option Chain (CE/PE selection)"

    def __init__(self, cfg, book, notify, path=None, journal=None):
        self.cfg, self.book, self.notify = cfg, book, notify
        self.path = path or os.path.join(HOME, "options_chain_paper.json")
        self.journal = journal or Journal(os.path.join(os.path.dirname(self.path) or ".", "journal.jsonl"))
        try:
            self.s = json.load(open(self.path))
        except Exception:  # noqa
            self.s = {"open": None, "trades": [], "signals": {}}
        self.events = []
        self.last_dec = {}
        self.rej = {}                                                  # signal id -> why the real paper trader did not take it

    def c(self, k):
        return self.cfg.get(k) or CHAIN_DEFAULTS[k]

    def save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"; json.dump(self.s, open(tmp, "w"), indent=1); os.replace(tmp, self.path)

    def log(self, msg, type_="OPTIONS", **kw):
        self.events = (self.events + [{"time": now().strftime("%H:%M:%S"), "msg": msg}])[-50:]
        self.journal.add(type_, msg, strategy=self.STRATEGY, **kw)
        audit("chain_paper", msg=msg)

    def today_trades(self):
        d = now().date().isoformat()
        return [t for t in self.s["trades"] if t["entry_time"][:10] == d]

    def on_decision(self, dec):
        """Called with each fresh decision. Entries only on BUY_CE / BUY_PE inside the entry window."""
        t = now().time()
        hm = lambda k: dt.time(*map(int, self.c(k).split(":")))
        o = self.s["open"]
        if o:
            return self.manage(dec)
        if not dec or not dec.get("decision", "").startswith("BUY_") or dec.get("paused"):
            return
        k = dec["contract"]
        sig_id = f"{now().date()}|{k['tsym']}|{dec['decision']}"
        if sig_id in self.s["signals"]:
            return                                                # duplicate protection: one entry per signal per day
        first = self.last_dec.get(sig_id) is None
        self.last_dec[sig_id] = time.time()
        sym = chain_sym(dec["underlying"], dec["expiry"], k["strike"], k["type"])
        if first:
            self.log(f"SIGNAL {dec['decision']} {k['tsym']} @ ask {k['ask']:.2f} - score {dec['score']}", "SIGNAL_GENERATED", symbol=sym,
                     signal_id=sig_id, price=k["ask"], contrib=k.get("scores"), why=dec.get("reasons"))
        why_not = None
        if not (hm("OPT_NO_ENTRY_BEFORE") <= t <= hm("OPT_NO_ENTRY_AFTER")):
            why_not = f"outside the entry window {self.c('OPT_NO_ENTRY_BEFORE')}-{self.c('OPT_NO_ENTRY_AFTER')}"
        elif len(self.today_trades()) >= int(self.c("OPT_MAX_TRADES_DAY")):
            why_not = f"daily limit of {self.c('OPT_MAX_TRADES_DAY')} option trades reached"
        qty = int(self.c("OPT_LOTS")) * int(k["lot"] or 0)
        if not why_not and qty <= 0:
            why_not = "lot size unknown"
        if not why_not and getattr(self, "pot", None) is not None:
            why_not = self.pot.entry_block("chain", k["ask"] * qty)
        if not why_not:
            why_not = self.desk_block(k, qty, (dec or {}).get("underlying"))
        if why_not:
            self.rej[sig_id] = why_not
            if first:
                self.log(f"{k['tsym']} NOT executed: {why_not}", "SIGNAL_REJECTED", symbol=sym, signal_id=sig_id)
            return
        T = {"signal": time.time(), "risk": time.time(), "order": time.time()}
        q = self.book.get(sym)                                    # LATEST quote, not the decision's copy
        stale = float(self.c("OPT_STALE_S"))
        age = time.time() - q["recv"] if q.get("recv") else None
        if age is None or age > stale or not q.get("ask"):
            self.log(f"{k['tsym']} signal invalidated: quote {'missing' if age is None else f'{age:.1f} s old'} (max {stale:g} s)", "SIGNAL_INVALIDATED", symbol=sym, signal_id=sig_id); return
        if abs(q["ask"] / k["ask"] - 1) > 0.02:
            self.log(f"{k['tsym']} signal invalidated: ask moved {k['ask']:.2f} -> {q['ask']:.2f} since the decision", "SIGNAL_INVALIDATED", symbol=sym, signal_id=sig_id); return
        T["submit"] = time.time()
        fill, model = fill_model(self.cfg, q, "BUY", q.get("p") or q["ask"])
        T["fill"] = time.time()
        sl_pct = float(self.c("OPT_SL_PCT")) / 100; rr = float(self.c("OPT_RR"))
        stop, target = round(fill * (1 - sl_pct), 2), round(fill * (1 + sl_pct * rr), 2)
        tid = f"O-{now().strftime('%Y%m%d-%H%M%S')}-{len(self.s['trades']) + 1:03d}"
        self.s["signals"][sig_id] = now().isoformat(timespec="seconds")
        sh = self.s.get("shadow")
        if sh:                                                          # the real paper trade took it: it is not also a test trade
            sh["open"] = [x for x in sh["open"] if x["id"] != sig_id]; sh["trades"] = [x for x in sh["trades"] if x["id"] != sig_id]
        self.s["open"] = {"id": sig_id, "trade_id": tid, "sym": sym, "tsym": k["tsym"],
                          "type": k["type"], "underlying": dec["underlying"], "qty": qty, "entry": fill, "stop": stop,
                          "target": target, "high": fill, "risk": round(fill - stop, 2), "score": dec["score"], "reasons": dec["reasons"],
                          "contrib": k.get("scores"), "bias": (dec.get("bias") or {}).get("bias"), "signal_price": k["ask"], "fill_model": model,
                          "slippage": round(fill - k["ask"], 2), "execution": "SIMULATED", "mode": "PAPER", "strategy": self.STRATEGY, "t": T,
                          "entry_time": now().isoformat(timespec="seconds")}
        self.save()
        J = lambda typ, msg, **kw: self.log(msg, typ, symbol=sym, trade_id=tid, signal_id=sig_id, **kw)
        J("RISK_APPROVED", f"{k['tsym']}: window, daily limit, fresh quote ({age * 1000:.0f} ms) - PASS")
        J("POSITION_SIZED", f"{qty} = {self.c('OPT_LOTS')} lot x {k['lot']}")
        J("ORDER_FILLED", f"SIMULATED fill BUY {qty} {k['tsym']} @ {fill:.2f} ({model})", price=fill, execution="SIMULATED", latency=timeline(T))
        J("POSITION_OPENED", f"PAPER BUY_OPEN {qty} {k['tsym']} @ {fill:.2f} - score {dec['score']}, SL {stop}, target {target}", price=fill, stop=stop, target=target)
        self.notify("16VITAWS paper option BUY", f"{dec['decision']} {k['tsym']} @ {fill:.2f}, SL {stop}, T {target} (paper)")

    def fit_fn(self):
        """The one-desk money rules as a filter for contract ranking (None when the one-desk pot is not in use)."""
        pot = getattr(self, "pot", None)
        if pot is None or not pot.on() or not pot.one_desk() or not pot.opt_on():
            return None
        cap, sl, lots = pot.capital(), float(self.c("OPT_SL_PCT")) / 100, int(self.c("OPT_LOTS"))
        mc, ml = cap * float(self.c("OPT_MONEY_PCT")) / 100, cap * float(self.c("OPT_MAX_LOSS_PCT")) / 100

        def fit(d):
            cost = d["ask"] * int(d.get("lot") or 0) * lots
            if cost > mc:
                return f"one lot costs Rs {cost:,.0f}, more than the Rs {mc:,.0f} one option trade may use"
            if cost * sl > ml:
                return f"the {self.c('OPT_SL_PCT')}% stop would lose Rs {cost * sl:,.0f}, more than the Rs {ml:,.0f} allowed on one option trade"
            return None
        return fit

    def desk_block(self, k, qty, und=None):
        """One-desk rules for options: the market side (advances vs declines, locked at 09:20) decides CE or PE; one lot must fit the money and loss limits."""
        pot = getattr(self, "pot", None)
        if pot is None or not pot.on() or not pot.one_desk() or not pot.opt_on():
            return None
        fn = getattr(pot.app, "fno", None)
        if fn is None:
            return None
        pdir = getattr(fn, "pick_dir", {}) or {}
        if und is not None and und in ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"):
            return "indexes are not traded - only the stocks chosen by the sector scan"
        if und is not None and und not in pdir:
            return f"{und} was not chosen by the 09:20 sector / 09:25 open-interest scan - no option trade"
        mdir = pdir.get(und) if und is not None else getattr(fn, "mdir", None)
        if mdir not in (1, -1):
            return "the market side is not decided yet (sector scan at 09:20, open interest at 09:25) - no option trade"
        want = "CE" if mdir == 1 else "PE"
        if k["type"] != want:
            return f"{und or 'market'} is in a {'gainer' if mdir == 1 else 'loser'} sector - only a {want} may be bought, not a {k['type']}"
        cap, cost, sl = pot.capital(), k["ask"] * qty, float(self.c("OPT_SL_PCT")) / 100
        mc = cap * float(self.c("OPT_MONEY_PCT")) / 100
        if cost > mc:
            return f"one lot costs Rs {cost:,.0f}, more than the Rs {mc:,.0f} one option trade may use ({self.c('OPT_MONEY_PCT')}% of the pot)"
        ml = cap * float(self.c("OPT_MAX_LOSS_PCT")) / 100
        if cost * sl > ml:
            return f"if the {self.c('OPT_SL_PCT')}% stop is hit this loses about Rs {cost * sl:,.0f}, more than the Rs {ml:,.0f} allowed on one option trade"
        return None

    def manage(self, dec=None):
        o = self.s["open"]
        q = self.book.get(o["sym"])
        bid, p = q.get("bid"), q.get("p")
        if not bid or not p:
            return
        o["high"] = max(o["high"], p)
        risk = o.get("risk") or (o["entry"] - min(o["stop"], o["entry"]))      # the ORIGINAL 1R, fixed at entry
        old = o["stop"]
        if risk > 0 and o["high"] >= o["entry"] + risk and o["stop"] < o["entry"]:
            o["stop"] = o["entry"]
            self.log(f"{o['tsym']}: +1R reached - stop moved to break-even {o['entry']:.2f} (was {old:.2f})", "SL_UPDATED", symbol=o["sym"],
                     trade_id=o.get("trade_id"), old=old, new=o["stop"]); old = o["stop"]
        ladder = fno_num(self.cfg, "FNO_TRAIL_ON") >= 0.5
        if ladder and risk > 0:                                   # profit ladder: at 2R the stop jumps just under 2R, at 3R just under 3R, ...
            mr = (o["high"] - o["entry"]) / risk
            st_, sp_, bf_ = fno_num(self.cfg, "FNO_TRAIL_START"), max(0.1, fno_num(self.cfg, "FNO_TRAIL_STEP")), fno_num(self.cfg, "FNO_TRAIL_BUFFER")
            if mr >= st_:
                lvl = st_ + math.floor((mr - st_) / sp_ + 1e-9) * sp_
                ns = round(o["entry"] + (lvl - bf_) * risk, 2)
                if ns > o["stop"]:
                    o["stop"], o["locked_r"] = ns, round(lvl - bf_, 2)
                    o["target"] = round(o["entry"] + (lvl + sp_) * risk, 2)
                    self.log(f"{o['tsym']}: reached {mr:.2f}R - stop moved {old:.2f} -> {ns:.2f} (locks {lvl - bf_:.2f}R)", "SL_UPDATED", symbol=o["sym"], trade_id=o.get("trade_id"), old=old, new=ns)
                    old = ns
        if (not ladder) and risk > 0 and o["high"] >= o["entry"] + 1.5 * risk:
            trail = round(o["high"] - risk, 2)
            if trail > o["stop"]:
                o["stop"] = trail                                 # stops only ever move up, never loosen
                self.log(f"{o['tsym']}: TRAILING SL {old:.2f} -> {trail:.2f} (1R below the high {o['high']:.2f})", "SL_UPDATED", symbol=o["sym"],
                         trade_id=o.get("trade_id"), old=old, new=trail)
        why = kind = None
        if bid <= o["stop"]:
            why, kind = f"stop {o['stop']:.2f} hit", ("TRAILING_STOP" if o["stop"] > o["entry"] - risk + 0.001 else "STOP_LOSS")
        elif (not ladder) and bid >= o["target"]:
            why, kind = f"target {o['target']:.2f} hit", "TARGET"
        elif now().time() >= dt.time(*map(int, self.c("OPT_FORCE_EXIT").split(":"))):
            why, kind = "end-of-day exit", "END_OF_DAY"
        elif dec and dec.get("decision", "").startswith("BUY_") and dec.get("side") and dec["side"] != o["type"]:
            why, kind = f"signal reversed to {dec['decision']}", "STRATEGY_REVERSAL"
        if why:
            self.exit(bid, why, kind, p)
        else:
            self.save()

    def exit(self, px, why, kind="SYSTEM_EXIT", signal_px=None):
        o = self.s.pop("open"); self.s["open"] = None
        q = self.book.get(o["sym"])
        fill = round(px * (1 - float(cfgv(self.cfg, "PAPER_SLIPPAGE_BPS")) / 1e4), 2) if cfgv(self.cfg, "PAPER_FILL_MODEL").upper() != "INSTANT" else (q.get("p") or px)
        tc = trade_costs(getattr(self, "rules", DEFAULT_CHARGES), getattr(self, "broker", "SHOONYA"), "OPT", o["entry"], fill, o["qty"])
        gross = tc["gross"]
        charges = tc["charges"] if tc["charges"] is not None else sum(v for v in tc["components"].values() if v)
        t = {**o, "costs": {"buy": tc["buy"], "sell": tc["sell"], "status": tc["status"]}, "t": {**(o.get("t") or {}), "exit": time.time()}, "exit": fill, "exit_time": now().isoformat(timespec="seconds"), "why": why, "exit_type": kind, "exit_signal_price": signal_px or px,
             "gross": round(gross, 2), "charges": round(charges, 2), "pnl": round(gross - charges, 2)}
        self.s["trades"].append(t); self.save()
        if kind in ("STOP_LOSS", "TRAILING_STOP", "TARGET"):
            self.log(f"{o['tsym']}: {why}", kind, symbol=o["sym"], trade_id=o.get("trade_id"), price=px)
        self.log(f"PAPER SELL_EXIT {o['qty']} {o['tsym']} @ {fill:.2f} (bid) - {why} - net P&L {t['pnl']:+.2f}", "POSITION_CLOSED",
                 symbol=o["sym"], trade_id=o.get("trade_id"), price=fill, pnl=t["pnl"], exit_type=kind)

    def close_all(self, why="closed by you (manual)"):
        o = self.s.get("open")
        if not o:
            return 0
        q = self.book.get(o["sym"])
        self.exit(q.get("bid") or q.get("p") or o["entry"], why, "MANUAL_EXIT"); return 1

    SHADOW_MAX_DAY = 12
    SCORE_MIN_TRADES = 30

    def shadow_step(self, decisions):
        """TEST BOOK (paper, nothing real). Every BUY signal on a scanned stock that the real paper trader did NOT take (not the top score, a position was open,
        the lot is too dear for the Rs 15,000 pot, daily limit...) is still followed with the same stop / ladder rules for ONE lot, so the strategy can be judged
        on many more trades than the pot allows. Costs and slippage are included. It never touches the pot and never places an order."""
        sh = self.s.setdefault("shadow", {"open": [], "trades": []})
        force = dt.time(*map(int, self.c("OPT_FORCE_EXIT").split(":")))
        today_s = now().date().isoformat()
        for o in list(sh["open"]):
            q = self.book.get(o["sym"])
            bid, p = q.get("bid"), q.get("p")
            if o["entry_time"][:10] != today_s:                       # left over from an earlier day: closed at the last price we have, never carried
                self._shadow_close(sh, o, bid or p or o["entry"], "closed at the last price (earlier day)")
                continue
            if not bid or not p:
                continue
            o["high"] = max(o["high"], p); risk = o["risk"]
            if risk > 0:
                if o["high"] >= o["entry"] + risk and o["stop"] < o["entry"]:
                    o["stop"] = o["entry"]
                if fno_num(self.cfg, "FNO_TRAIL_ON") >= 0.5:
                    mr = (o["high"] - o["entry"]) / risk
                    st_, sp_, bf_ = fno_num(self.cfg, "FNO_TRAIL_START"), max(0.1, fno_num(self.cfg, "FNO_TRAIL_STEP")), fno_num(self.cfg, "FNO_TRAIL_BUFFER")
                    if mr >= st_:
                        lvl = st_ + math.floor((mr - st_) / sp_ + 1e-9) * sp_
                        o["stop"] = max(o["stop"], round(o["entry"] + (lvl - bf_) * risk, 2))
            why = "stop hit" if bid <= o["stop"] else "end of day" if now().time() >= force else None
            if why:
                self._shadow_close(sh, o, bid, why)
        d0 = now().date().isoformat()
        n_today = sum(1 for x in sh["open"] + sh["trades"] if x["entry_time"][:10] == d0)
        t = now().time()
        if not (dt.time(*map(int, self.c("OPT_NO_ENTRY_BEFORE").split(":"))) <= t <= dt.time(*map(int, self.c("OPT_NO_ENTRY_AFTER").split(":")))):
            return
        for u, d in sorted((decisions or {}).items(), key=lambda kv: -(kv[1].get("score") or 0)):
            if not str(d.get("decision", "")).startswith("BUY_") or d.get("paused") or not d.get("contract") or n_today >= self.SHADOW_MAX_DAY:
                continue
            k = d["contract"]
            sig_id = f"{d0}|{k['tsym']}|{d['decision']}"
            if sig_id in self.s["signals"] or any(x["id"] == sig_id for x in sh["open"] + sh["trades"]):
                continue
            if any(x["underlying"] == u and x["type"] == k["type"] and x["entry_time"][:10] == d0 for x in sh["open"] + sh["trades"]):
                continue                                                # one test trade per stock and side per day: neighbouring strikes are the same bet
            sym = chain_sym(u, d["expiry"], k["strike"], k["type"])
            q = self.book.get(sym); lot = int(k.get("lot") or 0)
            if not lot or not q.get("ask") or not q.get("recv") or time.time() - q["recv"] > float(self.c("OPT_STALE_S")):
                continue
            real_open = self.s.get("open")
            why = self.rej.get(sig_id) or ("a position was already open" if real_open else "a higher-scoring signal was taken first")
            fill, _ = fill_model(self.cfg, q, "BUY", q.get("p") or q["ask"])
            sl = float(self.c("OPT_SL_PCT")) / 100
            sh["open"].append({"id": sig_id, "sym": sym, "tsym": k["tsym"], "underlying": u, "type": k["type"], "qty": lot * int(self.c("OPT_LOTS")), "entry": fill,
                               "stop": round(fill * (1 - sl), 2), "risk": round(fill * sl, 2), "high": fill, "score": d.get("score"), "not_taken_because": why,
                               "entry_time": now().isoformat(timespec="seconds")})
            n_today += 1
        self.save()

    def _shadow_close(self, sh, o, px, why):
        sh["open"] = [x for x in sh["open"] if x["id"] != o["id"]]
        fill = round(px * (1 - float(cfgv(self.cfg, "PAPER_SLIPPAGE_BPS")) / 1e4), 2)
        tc = trade_costs(getattr(self, "rules", DEFAULT_CHARGES), getattr(self, "broker", "SHOONYA"), "OPT", o["entry"], fill, o["qty"])
        charges = tc["charges"] if tc["charges"] is not None else sum(v for v in tc["components"].values() if v)
        sh["trades"].append({**o, "exit": fill, "exit_time": now().isoformat(timespec="seconds"), "why": why, "gross": round(tc["gross"], 2),
                             "charges": round(charges, 2), "pnl": round(tc["gross"] - charges, 2), "cost": round(o["entry"] * o["qty"], 2)})
        sh["trades"] = sh["trades"][-300:]

    def scorecard(self):
        """Is the strategy working? Real paper trades + test-book trades, after charges. Says TOO EARLY until there are enough closed trades."""
        real, shd = list(self.s["trades"]), list((self.s.get("shadow") or {}).get("trades") or [])
        def agg(tr):
            w = [t["pnl"] for t in tr if t["pnl"] > 0]; l = [-t["pnl"] for t in tr if t["pnl"] < 0]
            return {"n": len(tr), "wins": len(w), "net": round(sum(t["pnl"] for t in tr), 2), "win_rate": round(100 * len(w) / len(tr)) if tr else None,
                    "pf": round(sum(w) / sum(l), 2) if l else None, "avg": round(sum(t["pnl"] for t in tr) / len(tr), 2) if tr else None}
        allt = real + shd
        a = agg(allt); days = {}
        for t in allt:
            days.setdefault(t["entry_time"][:10], []).append(t["pnl"])
        need = self.SCORE_MIN_TRADES
        if a["n"] < need:
            verdict, note = "TOO EARLY", f"{a['n']} of {need} closed trades needed before anything can be said"
        elif a["net"] > 0 and a["pf"] is not None and a["pf"] >= 1.3:
            verdict, note = "WORKING ON PAPER", "profit factor 1.3 or more after charges. Still not a promise for real money"
        elif a["net"] <= 0 or (a["pf"] is not None and a["pf"] < 1.0):
            verdict, note = "NOT WORKING", "losing after charges - do not go live, change the rules first"
        else:
            verdict, note = "UNCLEAR", "small edge, keep testing"
        return {"verdict": verdict, "note": note, "need": need, "all": a, "real": agg(real), "test_book": agg(shd),
                "days": [{"day": k, "trades": len(v), "net": round(sum(v), 2)} for k, v in sorted(days.items())][-10:],
                "caveat": "Test-book trades use one lot each and ignore the Rs 15,000 pot limit, so they show whether the SIGNALS work, not what the pot would have earned."}

    def record(self):
        tr = self.s["trades"]
        wins = sum(t["pnl"] for t in tr if t["pnl"] > 0); losses = -sum(t["pnl"] for t in tr if t["pnl"] < 0)
        return {"closed": len(tr), "net": round(sum(t["pnl"] for t in tr), 2), "win_rate": round(100 * sum(1 for t in tr if t["pnl"] > 0) / len(tr)) if tr else None,
                "pf": round(wins / losses, 2) if losses else None, "max_loss": min((t["pnl"] for t in tr), default=None)}

    def state(self):
        o = self.s["open"]
        if o:
            q = self.book.get(o["sym"])
            o = {**o, "ltp": q.get("p"), "bid": q.get("bid"), "pnl": round(((q.get("bid") or o["entry"]) - o["entry"]) * o["qty"], 2),
                 "age_ms": round((time.time() - q["recv"]) * 1000) if q.get("recv") else None}
        return {"mode": "PAPER", "open": o, "trades": self.s["trades"][-20:], "record": self.record(), "events": self.events[-20:],
                "scorecard": self.scorecard(), "shadow_open": (self.s.get("shadow") or {}).get("open", []), "shadow_trades": ((self.s.get("shadow") or {}).get("trades") or [])[-20:],
                "live_note": "Single-leg LIVE option orders are not enabled. This engine is paper-only by design."}


class OptionsTrader:
    """Today's NIFTY debit spread from the portal, priced on LIVE Shoonya option quotes (not modeled).
    PAPER records it; ALERT also phones you both legs; REAL places both legs as LIMIT orders - only behind its own lock."""
    P = {"take_profit": 0.5, "stop_loss": 0.5, "exit_dte": 2}

    def __init__(self, cfg, book, safety, notify, path=None):
        self.cfg, self.book, self.safety, self.notify = cfg, book, safety, notify
        self.path = path or OPT_FILE
        self.sig, self.legs, self.active, self.feed, self.events = None, None, None, None, []
        try:
            self.s = json.load(open(self.path))
        except Exception:  # noqa
            self.s = {"open": None, "trades": [], "entered": {}}
        o = self.s.get("open")
        if o and o.get("legs_full"):                       # an open spread survives a restart: keep pricing its own legs
            self.sig = {k: o[k] for k in ("name", "expiry", "kind", "width")}
            self.legs = o["legs_full"]

    def save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"; json.dump(self.s, open(tmp, "w"), indent=1); os.replace(tmp, self.path)

    def log(self, kind, msg):
        self.events = (self.events + [{"time": now().strftime("%H:%M:%S"), "kind": kind, "msg": msg}])[-100:]
        audit("opt_" + kind, msg=msg)

    # names used in the Book for the two legs
    def leg_syms(self, legs=None, sig=None):
        legs, sig = legs or self.legs, sig or self.sig
        if not legs or not sig:
            return {}
        ot = "PE" if sig["kind"] == "P" else "CE"
        e = dt.date.fromisoformat(sig["expiry"]).strftime("%d%b%y").upper()
        return {r: f"OPT NIFTY {e} {legs[r]['strike']} {ot}" for r in ("long", "short")}

    def set_signal(self, sig, legs=None):
        """sig: the portal's options signal (may be 'no trade'). legs: its contracts when known.
        While a spread is open we keep pricing THAT spread, whatever the portal says now."""
        self.active = sig
        o = self.s.get("open")
        if legs and not (o and sig and o["name"] != sig.get("name")):
            self.sig, self.legs = sig, legs

    def mode(self):
        m = (self.cfg.get("OPTIONS_MODE") or self.cfg.get("MODE") or "PAPER").upper()
        if m == "REAL" and self.real_blockers():
            return "PAPER"
        return m if m in ("PAPER", "ALERT", "REAL") else "PAPER"

    extra_trades = None                                    # App: the AI option-chain paper trades also count toward the options test

    def record(self):
        tr = list(self.s["trades"]) + list(self.extra_trades() if self.extra_trades else [])
        wins = sum(t["pnl"] for t in tr if t["pnl"] > 0); losses = -sum(t["pnl"] for t in tr if t["pnl"] < 0)
        pf = (wins / losses) if losses else (None if not wins else float("inf"))
        n = int(self.cfg.get("OPTIONS_MIN_TRADES") or 20)
        ok = len(tr) >= n and pf is not None and pf >= GATE["min_pf"] and sum(t["pnl"] for t in tr) > 0
        return {"passed": ok, "closed": len(tr), "need": n, "pf": None if pf is None else (round(pf, 2) if pf != float("inf") else "no losses")}

    def real_blockers(self):
        b = list(self.safety.real_blockers_base())
        if not self.record()["passed"]:
            b.append("options live-paper record not passed yet")
        if (self.cfg.get("OPTIONS_REAL") or "no").lower() not in ("yes", "y", "true", "1"):
            b.append("OPTIONS_REAL is not set to yes")
        a = self.safety.auth.blocker("OPTIONS")
        if a:
            b.append(a)
        return b

    def _px(self, sym, side):
        """Executable price: ask to buy, bid to sell; last traded price only if no depth."""
        q = self.book.get(sym)
        v = q.get("ask" if side == "BUY" else "bid") or q.get("p")
        return v if v and v > 0 else None

    def values(self):
        L = self.leg_syms()
        if not L:
            return None
        lb, ss = self._px(L["long"], "BUY"), self._px(L["short"], "SELL")         # cost to open
        ls, sb = self._px(L["long"], "SELL"), self._px(L["short"], "BUY")         # value to close
        if None in (lb, ss, ls, sb):
            return None
        return {"open_debit": round(lb - ss, 2), "close_value": round(ls - sb, 2), "long": self.book.get(L["long"]).get("p"), "short": self.book.get(L["short"]).get("p")}

    def on_tick(self, state="OPEN"):
        if state != "OPEN" or not self.sig:
            return
        v = self.values()
        if not v:
            return
        today = now().date()
        o = self.s["open"]
        if o:
            exp = dt.date.fromisoformat(o["expiry"])
            width, debit, val = o["width"], o["debit"], v["close_value"]
            why = None
            if val - debit >= self.P["take_profit"] * (width - debit):
                why = f"take-profit: spread {val:.2f} >= debit {debit:.2f} + 50% of max profit"
            elif val <= debit * (1 - self.P["stop_loss"]):
                why = f"stop: spread {val:.2f} <= 50% of debit {debit:.2f}"
            elif (exp - today).days <= self.P["exit_dte"] and now().time() >= dt.time(9, 20):
                why = f"time exit: {(exp - today).days} days to expiry"
            elif not self.active or self.active.get("action") != "BUY" or self.active.get("name") != o["name"]:
                why = "portal signal no longer active (trend changed)"
            if why:
                self.exit(val, why)
            return
        if not self.active or self.active.get("action") != "BUY" or self.active.get("name") != self.sig.get("name"):
            return
        if self.s["entered"].get(self.sig["name"]) == today.isoformat():
            return
        if not (dt.time(9, 20) <= now().time() <= dt.time(15, 0)):
            return
        if (dt.date.fromisoformat(self.sig["expiry"]) - today).days <= self.P["exit_dte"]:
            return
        d, width = v["open_debit"], float(self.sig["width"])
        if not (0 < d < width):
            return
        lots = max(1, int(self.cfg.get("OPTIONS_LOTS") or 1))
        qty = lots * int(self.legs["long"]["lot"] or self.sig["lot"])
        risk = d * qty
        if risk > float(self.cfg.get("MAX_OPTION_RISK") or 6000):
            self.s["entered"][self.sig["name"]] = today.isoformat(); self.save()
            self.log("skip", f"{self.sig['name']}: max loss Rs {risk:,.0f} above MAX_OPTION_RISK"); return
        pb = self.pot.entry_block("spread", risk) if getattr(self, "pot", None) is not None else None
        if pb:
            if getattr(self, "_pot_said", None) != (today.isoformat(), pb[:40]):
                self._pot_said = (today.isoformat(), pb[:40]); self.log("skip", f"{self.sig['name']}: {pb}")
            return
        if self.safety.killed():
            self.log("blocked", "options entry blocked: kill switch ON"); self.s["entered"][self.sig["name"]] = today.isoformat(); self.save(); return
        self.enter(d, qty)

    def enter(self, debit, qty):
        sig = self.sig
        self.s["open"] = {"name": sig["name"], "expiry": sig["expiry"], "kind": sig["kind"], "width": float(sig["width"]), "debit": debit, "qty": qty,
                          "lot": sig.get("lot"), "legs": {r: self.legs[r]["tsym"] for r in ("long", "short")}, "legs_full": self.legs, "at": now().isoformat(timespec="seconds")}
        self.s["entered"][sig["name"]] = now().date().isoformat(); self.save()
        L = self.leg_syms()
        msg = (f"BUY {qty} {L['long']} + SELL {qty} {L['short']} - net debit {debit:.2f} (max loss Rs {debit*qty:,.0f}, "
               f"max profit Rs {(float(sig['width'])-debit)*qty:,.0f}) - {'; '.join(sig.get('why') or [])}")
        self.log("paper_entry", "PAPER " + msg)
        m = self.mode()
        if m == "ALERT":
            self.notify("Options: open spread now", msg + ". Place both legs in the Shoonya app (BUY leg first).")
        elif m == "REAL":
            self.real_legs([("BUY", "long"), ("SELL", "short")], qty, risk=debit * qty, lot=sig.get("lot"))

    def exit(self, value, why):
        o = self.s["open"]
        pnl = round((value - o["debit"]) * o["qty"] - 4 * 20, 2)          # ~Rs 20 per leg per side, both ways
        self.s["trades"].append({"name": o["name"], "qty": o["qty"], "debit": o["debit"], "exit": value, "pnl": pnl,
                                 "opened": o["at"], "closed": now().isoformat(timespec="seconds"), "why": why})
        self.s["open"] = None; self.save()
        self.log("paper_exit", f"PAPER EXIT {o['name']} at {value:.2f} (debit {o['debit']:.2f}) - P&L Rs {pnl:+,.0f} - {why}")
        m = self.mode()
        if m == "ALERT":
            self.notify("Options: close spread now", f"Close {o['name']}: BUY back the short leg, then SELL the long leg. {why}")
        elif m == "REAL":
            self.real_legs([("BUY", "short"), ("SELL", "long")], o["qty"], lot=o.get("lot"))    # buy back the short first: never left naked short

    def options_guard(self, qty, opening, risk, lot=None):
        """Protection before EVERY real options order set (both legs). Returns the reason to refuse, or None."""
        lot = int(lot or (self.sig or {}).get("lot") or 0)
        if lot <= 0 or not isinstance(qty, int) or qty <= 0 or qty % lot:
            return f"quantity {qty} is not a whole number of lots (lot size {lot or 'unknown'})"
        if opening and (not risk or risk <= 0):
            return "defined maximum loss (spread debit) is missing"
        recent = getattr(self, "_real_sent", 0)
        if opening and time.time() - recent < 60:
            return "duplicate: real options orders were already sent in the last 60 s"
        return self.safety.auth.check("OPTIONS", "index_options_regime", qty, risk if opening else None, sum(t["pnl"] for t in self.s["trades"] if str(t.get("closed", ""))[:10] == now().date().isoformat()) if opening else 0.0)

    def real_legs(self, steps, qty, risk=None, lot=None):
        if self.real_blockers() or not self.feed:
            self.log("real_blocked", "REAL options orders not sent: " + "; ".join(self.real_blockers() or ["no broker"])); return
        refuse = self.options_guard(qty, steps[0] == ("BUY", "long"), risk, lot)
        if refuse:
            self.log("real_blocked", f"REAL options orders not sent: {refuse}")
            if steps[0] != ("BUY", "long"):
                self.notify("REAL options position NOT managed", f"Not authorised, so no automatic exit was sent. Close the spread in your broker app yourself. ({refuse})")
            return
        self._real_sent = time.time()
        L = self.leg_syms()
        for side, role in steps:
            px = self._px(L[role], side)
            q = self.book.get(L[role])
            if not px or not q.get("recv") or time.time() - q["recv"] > 5:
                self.log("real_blocked", f"REAL {side} {role} leg not sent: live price older than 5 s - check the Shoonya app"); return
            limit = tick_round(px * (1.02 if side == "BUY" else 0.98), side == "BUY")
            try:
                oid = self.feed.place_order("NFO", self.legs[role]["tsym"], side, qty, limit, "M")
                self.log("real_order", f"REAL {side} {qty} {self.legs[role]['tsym']} LIMIT {limit:.2f} -> order {oid}")
                self.notify(f"REAL options {side}", f"{side} {qty} {self.legs[role]['tsym']} @ {limit:.2f}, order {oid}")
            except Exception as e:  # noqa
                self.log("real_error", f"REAL {side} {role} leg failed: {scrub(e, self.cfg)} - check positions in the Shoonya app now")
                self.notify("REAL options order FAILED", f"{side} {role} leg failed - open the Shoonya app and check positions")
                return

    def state(self):
        L, v, o = self.leg_syms(), self.values(), self.s["open"]
        return {"signal": self.active, "legs": {r: {"sym": L.get(r), "tsym": (self.legs or {}).get(r, {}).get("tsym"), "ltp": self.book.get(L[r]).get("p") if L else None} for r in ("long", "short")} if L else None,
                "live": v, "open": o, "open_pnl": round((v["close_value"] - o["debit"]) * o["qty"], 2) if (o and v) else None,
                "trades": self.s["trades"][-20:], "record": self.record(), "mode": self.mode(), "blockers": self.real_blockers(), "events": self.events[-30:]}


# ------------------------------------------------------------------ accounts
# ------------------------------------------------------------------ one event log for everything the algorithm does
KIND_MAP = {"paper_buy": "POSITION_OPENED", "paper_sell": "POSITION_CLOSED", "blocked": "RISK_REJECTED", "skip": "SIGNAL_REJECTED",
            "real_blocked": "RISK_REJECTED", "real_order": "ORDER_SUBMITTED", "real_error": "BROKER_ERROR", "kill": "KILL_SWITCH",
            "login": "BROKER", "warn": "WARNING", "error": "ERROR", "start": "SYSTEM", "setup": "SYSTEM", "ready": "READY"}


class Journal:
    """Append-only event log (signals, rejections, risk, orders, fills, positions, data problems). Every event: timestamp (epoch ms +
    IST text), type, mode PAPER/LIVE, symbol, strategy, trade id, message, source. Saved to disk, so a restart / browser refresh
    shows the same day. The screen only READS this - it can never place an order."""

    def __init__(self, path=None, keep=800):
        self.path = path or os.path.join(HOME, "journal.jsonl")
        self.keep, self.lock, self.ev = keep, threading.Lock(), []
        day = now().date().isoformat()
        try:
            with open(self.path, encoding="utf-8") as f:
                for line in f:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if e.get("date") == day:
                        self.ev.append(e)
        except OSError:
            pass
        self.ev = self.ev[-keep:]
        self.n = max([e.get("seq", 0) for e in self.ev] or [0])

    def add(self, type_, msg, mode="PAPER", symbol=None, strategy=None, trade_id=None, source="engine", **data):
        t, n = time.time(), now()
        with self.lock:
            self.n += 1
            e = {"seq": self.n, "ts": int(t * 1000), "date": n.date().isoformat(), "time": n.strftime("%H:%M:%S"),
                 "time_ms": n.strftime("%H:%M:%S") + f".{int(t * 1000) % 1000:03d}", "type": type_, "mode": mode, "symbol": symbol,
                 "strategy": strategy, "trade_id": trade_id, "msg": msg, "source": source, **data}
            self.ev.append(e)
            if len(self.ev) > self.keep:
                del self.ev[:len(self.ev) - self.keep]
            try:
                os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(e, default=str) + "\n")
            except OSError:
                pass
        return e

    def tail(self, n=200, mode=None):
        with self.lock:
            ev = [e for e in self.ev if mode is None or e.get("mode") == mode]
        return ev[-n:]


def ms_between(a, b):
    return round((b - a) * 1000, 1) if a and b else None


def timeline(t):
    """Actual timestamps of one trade -> the stage-to-stage latencies. Missing stage = None (shown as N/A), never invented."""
    keys = ["signal", "risk", "order", "submit", "ack", "fill"]
    out = {"at": {k: ist_ms(t.get(k)) for k in keys}}
    out["signal_to_risk_ms"] = ms_between(t.get("signal"), t.get("risk"))
    out["risk_to_order_ms"] = ms_between(t.get("risk"), t.get("order"))
    out["order_to_submit_ms"] = ms_between(t.get("order"), t.get("submit"))
    out["submit_to_ack_ms"] = ms_between(t.get("submit"), t.get("ack"))
    out["ack_to_fill_ms"] = ms_between(t.get("ack") or t.get("submit"), t.get("fill"))
    out["total_ms"] = ms_between(t.get("signal"), t.get("fill") or t.get("ack") or t.get("submit"))
    return out


def fill_model(cfg, q, side, last):
    """Paper execution model. REALISTIC: BUY pays the ask, SELL gets the bid (when a live two-sided quote exists), plus the
    configured slippage. INSTANT: the last price. Returns (price, description). Always SIMULATED - never a broker fill."""
    model = cfgv(cfg, "PAPER_FILL_MODEL").upper()
    if model == "INSTANT":
        return round(last, 2), "INSTANT (last traded price, no spread, no slippage)"
    bps = float(cfgv(cfg, "PAPER_SLIPPAGE_BPS"))
    base, what = last, "last price"
    if side == "BUY" and q.get("ask"):
        base, what = q["ask"], "ask"
    elif side == "SELL" and q.get("bid"):
        base, what = q["bid"], "bid"
    px = base * (1 + bps / 1e4) if side == "BUY" else base * (1 - bps / 1e4)
    return round(px, 2), f"REALISTIC ({what} {base:.2f} {'+' if side == 'BUY' else '-'} {bps:g} bps slippage)"


# ------------------------------------------------------------------ trade cost engine (brokerage + statutory charges)
# Rates are DATA, not code: written once to ~/vision_live/charges.json, which you can edit when a broker or the exchange changes
# its charges (each rule has an effective_from date). Results are labelled CALCULATED (from these rules) or ESTIMATED (open
# positions, exit not done yet) - never "ACTUAL": Shoonya's order API does not return the charges it debits; the contract note does.
DEFAULT_CHARGES = {
    "note": "Edit to match your contract note. Percentages are % of turnover. Statutory = same for every broker.",
    "checked": "2026-10-05",
    "sources": ["https://zerodha.com/charges/ (statutory rates list)", "https://cleartax.in/s/securities-transaction-tax-stt (STT from 1 Apr 2026)",
                "https://comparesharebrokers.com/review/finvasia (Shoonya brokerage since 2 Dec 2024)"],
    "statutory": [
        {"segment": "EQ_DELIVERY", "effective_from": "2026-04-01", "stt_buy_pct": 0.1, "stt_sell_pct": 0.1, "txn_pct": 0.00307,
         "sebi_per_crore": 10, "stamp_buy_pct": 0.015, "gst_pct": 18},
        {"segment": "EQ_INTRADAY", "effective_from": "2026-04-01", "stt_buy_pct": 0, "stt_sell_pct": 0.025, "txn_pct": 0.00307,
         "sebi_per_crore": 10, "stamp_buy_pct": 0.003, "gst_pct": 18},
        {"segment": "OPT", "effective_from": "2026-04-01", "stt_buy_pct": 0, "stt_sell_pct": 0.15, "txn_pct": 0.03553,
         "sebi_per_crore": 10, "stamp_buy_pct": 0.003, "gst_pct": 18, "basis": "premium"}],
    "brokers": {
        "SHOONYA": [
            {"segment": "EQ_DELIVERY", "effective_from": "2024-12-02", "per_order": 0, "dp_per_sell": 9},
            {"segment": "EQ_INTRADAY", "effective_from": "2024-12-02", "per_order": 5, "pct": 0.03, "rule": "lower"},
            {"segment": "OPT", "effective_from": "2024-12-02", "per_order": 5}],
        "ANGEL": []}}
CHARGES_FILE_NAME = "charges.json"


def load_charges(home=None):
    path = os.path.join(home or HOME, CHARGES_FILE_NAME)
    try:
        return json.load(open(path))
    except Exception:  # noqa
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            json.dump(DEFAULT_CHARGES, open(path, "w"), indent=1)
        except OSError:
            pass
        return DEFAULT_CHARGES


def _rule(rows, segment, day):
    ok = [r for r in rows or [] if r.get("segment") == segment and str(r.get("effective_from", "")) <= day
          and (not r.get("effective_to") or day <= str(r["effective_to"]))]
    return max(ok, key=lambda r: r["effective_from"]) if ok else None


def side_costs(rules, broker, segment, side, price, qty, day=None, orders=1):
    """Charges for ONE side of a trade. Missing broker rule -> brokerage None (DATA UNAVAILABLE), never a guess."""
    day = day or now().date().isoformat()
    st = _rule(rules.get("statutory"), segment, day)
    br = _rule((rules.get("brokers") or {}).get((broker or "").upper()), segment, day)
    turnover = round(price * qty, 2)
    if not st:
        return {"side": side, "price": price, "qty": qty, "turnover": turnover, "status": "DATA UNAVAILABLE", "total": None,
                "why": f"no statutory rule for {segment} on {day}"}
    if br is None:
        brokerage = None
    else:
        b = float(br.get("per_order") or 0) * orders
        if br.get("pct") is not None:
            p = turnover * float(br["pct"]) / 100
            b = min(b, p) if br.get("rule") == "lower" else max(b, p)
        brokerage = round(b, 2)
    stt = turnover * float(st.get("stt_buy_pct" if side == "BUY" else "stt_sell_pct") or 0) / 100
    txn = turnover * float(st.get("txn_pct") or 0) / 100
    sebi = turnover * float(st.get("sebi_per_crore") or 0) / 1e7
    stamp = turnover * float(st.get("stamp_buy_pct") or 0) / 100 if side == "BUY" else 0.0
    other = float((br or {}).get("dp_per_sell") or 0) * (1 + float(st.get("gst_pct") or 0) / 100) if side == "SELL" and br else 0.0
    gst = ((brokerage or 0) + txn + sebi) * float(st.get("gst_pct") or 0) / 100
    c = {"side": side, "price": price, "qty": qty, "turnover": turnover, "brokerage": brokerage, "stt": round(stt, 2), "exchange": round(txn, 2),
         "sebi": round(sebi, 2), "gst": round(gst, 2), "stamp": round(stamp, 2), "other": round(other, 2), "other_note": "DP charge (delivery sell) incl. GST" if other else ""}
    parts = [c[k] for k in ("brokerage", "stt", "exchange", "sebi", "gst", "stamp", "other")]
    c["total"] = round(sum(x for x in parts if x is not None), 2)
    c["status"] = "CALCULATED" if brokerage is not None else "INCOMPLETE - brokerage DATA UNAVAILABLE for this broker"
    c["rule_dates"] = {"statutory": st["effective_from"], "broker": (br or {}).get("effective_from")}
    return c


def trade_costs(rules, broker, segment, buy_px, sell_px, qty, day=None, estimated=False):
    """Complete long trade: buy side + sell side, gross, total charges, net. No double counting: gross uses fill prices
    (slippage is already inside them, shown separately for information only)."""
    b = side_costs(rules, broker, segment, "BUY", buy_px, qty, day)
    s = side_costs(rules, broker, segment, "SELL", sell_px, qty, day)
    gross = round((sell_px - buy_px) * qty, 2)
    tot = None if b["total"] is None or s["total"] is None else round(b["total"] + s["total"], 2)
    comp = {k: round((b.get(k) or 0) + (s.get(k) or 0), 2) if b.get(k) is not None and s.get(k) is not None else None
            for k in ("brokerage", "stt", "exchange", "sebi", "gst", "stamp", "other")}
    st = "ESTIMATED" if estimated else ("CALCULATED" if "CALCULATED" == b["status"] == s["status"] else "INCOMPLETE")
    return {"buy": b, "sell": s, "gross": gross, "charges": tot, "components": comp, "net": None if tot is None else round(gross - tot, 2),
            "status": st, "segment": segment, "broker": broker,
            "label": {"ESTIMATED": "ESTIMATED (exit not done yet)", "CALCULATED": "CALCULATED from configured rules (not broker-confirmed)"}.get(st, "INCOMPLETE")}


class Paper:
    def __init__(self, capital, path=None, cost_pct=0.12, costs=None):
        self.path = path or PAPER_FILE
        self.cost = float(cost_pct) / 100                                 # legacy flat estimate (only if no cost engine is given)
        # cost engine: (side, price, qty) -> itemised charges for ONE side (brokerage, STT, exchange, SEBI, GST, stamp, other)
        self.costs = costs or (lambda side, price, qty: side_costs(DEFAULT_CHARGES, "SHOONYA", "EQ_DELIVERY", side, price, qty))
        try:
            self.s = json.load(open(self.path))                        # the track record survives restarts
        except Exception:  # noqa
            self.s = {"cash": float(capital), "start": float(capital), "pos": {}, "trades": [], "fills": []}
        self.s.setdefault("done", {})

    def save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        json.dump(self.s, open(tmp, "w"), indent=1)
        os.replace(tmp, self.path)                      # atomic: a crash never leaves a half-written account

    def buy_cost(self, price, qty):
        c = self.costs("BUY", price, qty)
        return qty * price + (c.get("total") or 0), c

    def buy(self, sym, qty, price, stop, target, why, rec=None):
        cost, c = self.buy_cost(price, qty)
        if cost > self.s["cash"] or sym in self.s["pos"]:
            return None
        self.s["cash"] -= cost
        self.s["pos"][sym] = {"qty": qty, "avg": price, "stop": stop, "target": target, "at": now().isoformat(timespec="seconds"), "why": why,
                              "buy_costs": c, **({"rec": rec} if rec else {})}
        f = {"time": now().isoformat(timespec="seconds"), "side": "BUY", "sym": sym, "qty": qty, "price": price, "why": why,
             "trade_id": (rec or {}).get("trade_id"), "execution": "SIMULATED"}
        self.s["fills"].append(f); self.save()
        return f

    def sell(self, sym, price, why, exit_type=None, signal_price=None, t_fill=None):
        p = self.s["pos"].pop(sym, None)
        if not p:
            return None
        sc = self.costs("SELL", price, p["qty"])
        bc = p.get("buy_costs") or {"total": round(p["qty"] * p["avg"] * self.cost, 2), "status": "LEGACY flat estimate"}
        proceeds = p["qty"] * price - (sc.get("total") or 0)
        self.s["cash"] += proceeds
        gross = (price - p["avg"]) * p["qty"]
        charges = (bc.get("total") or 0) + (sc.get("total") or 0)
        pnl = gross - charges                                             # NET = GROSS - every charge, counted once
        rec = p.get("rec") or {}
        self.s["trades"].append({"sym": sym, "qty": p["qty"], "entry": p["avg"], "exit": price, "pnl": round(pnl, 2),
                                 "gross": round(gross, 2), "charges": round(charges, 2), "costs": {"buy": bc, "sell": sc},
                                 "opened": p["at"], "closed": now().isoformat(timespec="seconds"), "why": why,
                                 "exit_type": exit_type, "exit_signal_price": signal_price, "stop": p.get("stop"), "target": p.get("target"),
                                 **({"rec": {**rec, "t": {**rec.get("t", {}), "exit": t_fill}}} if rec else {})})
        f = {"time": now().isoformat(timespec="seconds"), "side": "SELL", "sym": sym, "qty": p["qty"], "price": price, "why": why, "pnl": round(pnl, 2),
             "trade_id": rec.get("trade_id"), "execution": "SIMULATED"}
        self.s["fills"].append(f); self.save()
        return f

    def equity(self, book):
        return self.s["cash"] + sum(p["qty"] * (book.get(s).get("p") or p["avg"]) for s, p in self.s["pos"].items())

    def realized_today(self):
        d = now().date().isoformat()
        return sum(t["pnl"] for t in self.s["trades"] if t["closed"][:10] == d)

    def record(self):
        tr = self.s["trades"]
        wins = sum(t["pnl"] for t in tr if t["pnl"] > 0); losses = -sum(t["pnl"] for t in tr if t["pnl"] < 0)
        pf = (wins / losses) if losses else (None if not wins else float("inf"))
        exp = (sum(t["pnl"] for t in tr) / len(tr)) if tr else None
        checks = [{"check": f">= {GATE['min_closed']} closed live-paper trades", "value": len(tr), "ok": len(tr) >= GATE["min_closed"]},
                  {"check": f"profit factor >= {GATE['min_pf']}", "value": None if pf is None else (round(pf, 2) if pf != float("inf") else "no losses"),
                   "ok": pf is not None and pf >= GATE["min_pf"]},
                  {"check": "positive expectancy after costs", "value": None if exp is None else round(exp, 2), "ok": exp is not None and exp > 0}]
        return {"passed": all(c["ok"] for c in checks), "checks": checks}


class Safety:
    def __init__(self, cfg, twofa=None):
        self.cfg = cfg
        self.site_kill = False
        self.orders_today, self.day = 0, now().date()
        self.twofa = twofa or TwoFA()
        self.auth = LiveAuth()

    def killed(self):
        return os.path.exists(KILL_FILE) or self.site_kill

    def paused(self):
        return os.path.exists(os.path.join(os.path.dirname(KILL_FILE), "PAUSED"))

    def real_blockers_base(self):
        b = []
        if self.cfg.get("CONSENT") != CONSENT_PHRASE:
            b.append("CONSENT phrase not set")
        if self.cfg.get("STATIC_IP_REGISTERED", "no").lower() not in ("yes", "y", "true", "1"):
            b.append("static IP not registered with your broker (SEBI rule)")
        if self.killed():
            b.append("kill switch ON")
        tf = self.twofa.blocker()
        if tf:
            b.append(tf)
        return b

    def real_blockers(self, paper):
        b = []
        if self.cfg.get("MODE", "PAPER").upper() != "REAL":
            b.append("MODE is not REAL")
        b += [x for x in self.real_blockers_base() if x != "kill switch ON"]   # kill is appended last (below)
        a = self.auth.blocker("EQUITY")
        if a:
            b.append(a)
        if not paper.record()["passed"]:
            b.append("live-paper track record gate not passed")
        if self.killed():
            b.append("kill switch ON")
        return b

    def check_order(self, side, value, open_positions, realized_today):
        if now().date() != self.day:
            self.day, self.orders_today = now().date(), 0
        lim = lambda k, d: float(self.cfg.get(k) or d)
        if self.killed():
            return "kill switch ON"
        if side == "BUY":
            if self.orders_today >= lim("MAX_ORDERS_PER_DAY", 3):
                return "daily order limit reached"
            if value > lim("MAX_ORDER_VALUE", 25000):
                return "order value above limit"
            if open_positions >= lim("MAX_OPEN_POSITIONS", 3):
                return "max open positions reached"
            if -realized_today >= lim("MAX_DAILY_LOSS", 2000):
                return "daily loss limit reached - no new buys today"
        return None


# ------------------------------------------------------------------ the algorithm, acting on live ticks
class Trader:
    """Stocks algorithm on live ticks. Pipeline per signal: MARKET DATA -> SIGNAL -> VALIDATION (data freshness, risk, sizing, price)
    -> ORDER -> latest-price RE-CHECK -> FILL -> POSITION -> management -> EXIT -> realized P&L. Every step is a Journal event.
    PAPER and REAL share this exact pipeline; only the destination differs (paper book vs Shoonya LIMIT order)."""

    def __init__(self, cfg, book, paper, safety, tokens_by_sym, feed=None, notify=None, journal=None):
        self.cfg, self.book, self.paper, self.safety, self.tokens, self.feed = cfg, book, paper, safety, tokens_by_sym, feed
        self.notify = notify or (lambda t, m: None)
        self.journal = journal or Journal()
        self.signals = {"buys": [], "sells": [], "regime": None, "data_status": None, "strategy": {}, "blocked": []}
        self.watching, self.rej, self.seen_sig = {}, {}, set()
        self.defer = None                                              # set by the app: returns a reason when the 5-min low-volume strategy has priority on this symbol
        self.data_check = lambda sym: []           # App: live-data checks (feed LIVE, quote age, resync, clock) - [{name, ok, detail}]
        self.real_check = lambda: []               # App: broker connected + positions reconciled (REAL only)
        self.last_scan = None
        self.real = {}

    @property
    def events(self):
        return self.journal.ev

    def strat(self):
        s = self.signals.get("strategy") or {}
        return {"id": s.get("id") or "portal_signals", "name": s.get("name") or "Portal BUY signals", "version": s.get("version") or "N/A"}

    def set_signals(self, sig):
        self.signals = {"buys": [b for b in sig.get("buys") or [] if b.get("symbol")], "sells": [s.get("symbol") for s in sig.get("sells") or []],
                        "regime": (sig.get("regime") or {}).get("state"), "data_status": sig.get("data_status"), "bar": sig.get("generated_at"),
                        "strategy": {k: (sig.get("strategy") or {}).get(k) for k in ("id", "name", "version", "timeframe")},
                        "blocked": [{k: b.get(k) for k in ("symbol", "score", "reason", "entry")} for b in sig.get("blocked") or []][:20]}

    def log(self, kind, msg, type_=None, **kw):
        kw.setdefault("mode", "LIVE" if kind.startswith("real") else "PAPER")
        e = self.journal.add(type_ or KIND_MAP.get(kind, kind.upper()), msg, kind=kind, **kw)
        audit(kind, msg=msg)
        return e

    def mode(self):
        m = self.cfg.get("MODE", "PAPER").upper()
        if m == "REAL" and self.safety.real_blockers(self.paper):
            return "PAPER"                                                # REAL requested but locked -> behave as PAPER
        return m if m in ("PAPER", "ALERT", "REAL") else "PAPER"

    def done(self):
        return self.paper.s.setdefault("done", {}).setdefault(now().date().isoformat(), {})

    def mark_done(self, sid, why):
        d = self.paper.s.setdefault("done", {})
        for k in [k for k in d if k != now().date().isoformat()]:
            d.pop(k)                                                      # keep only today
        self.done()[sid] = why; self.paper.save()

    def new_id(self, prefix):
        n = sum(1 for t in self.paper.s["trades"] if (t.get("rec") or {}).get("trade_id")) + len(self.paper.s["pos"]) + 1
        return f"{prefix}-{now().strftime('%Y%m%d-%H%M%S')}-{n:03d}"

    def on_tick(self, sym, state="OPEN"):
        q = self.book.get(sym)
        px = q.get("p")
        if not px:
            return
        self.last_scan = time.time()
        pos = self.paper.s["pos"].get(sym)
        if pos:
            if state != "OPEN" or (q.get("src") == "portal-delayed" and self.mode() == "REAL"):
                return                                                    # real money never acts on ~15-min-old prices
            return self.manage(sym, q, pos)
        b = next((b for b in self.signals["buys"] if b["symbol"] == sym and b.get("entry") and b.get("stop")), None)
        if b:
            self.consider(sym, q, b, state)

    # ---- entry
    def consider(self, sym, q, b, state):
        px, st = q["p"], self.strat()
        sid = b.get("signal_id") or f"{st['id']}|{sym}|{b.get('bar') or now().date().isoformat()}"
        age = round((time.time() - q["recv"]) * 1000) if q.get("recv") else None
        W = {"sym": sym, "signal_id": sid, "strategy": st["name"], "entry": b["entry"], "stop": b["stop"], "target": b.get("target"),
             "score": b.get("score"), "contrib": b.get("contrib"), "why": b.get("why"), "price": px, "src": q.get("src"), "age_ms": age,
             "checked": now().strftime("%H:%M:%S"), "indicators": {k: b.get(k) for k in ("rsi", "sma50", "sma200", "vol_ratio", "atr")}}
        W["indicators"].update(live_price=px, live_vwap=q.get("vwap"), bid=q.get("bid"), ask=q.get("ask"))
        self.watching[sym] = W
        wait = lambda *why: W.update(status="WAITING", why_not=list(why))
        if state != "OPEN":
            return wait(f"market is {state}")
        if sid in self.done():
            return W.update(status="DONE", why_not=[self.done()[sid]])
        try:
            why = self.defer(sym) if self.defer else None
        except Exception:  # noqa
            why = None
        if why:
            return wait(why)
        if not (dt.time(9, 20) <= now().time() <= dt.time(15, 0)):
            return wait("outside the entry window 09:20-15:00 IST")
        if self.signals.get("data_status") not in (None, "OK"):
            return wait(f"portal data status is {self.signals.get('data_status')} - no entries on doubtful data")
        if not (b["entry"] * 0.995 <= px <= b["entry"] * 1.005):
            return wait(f"live price {px:,.2f} is {(px / b['entry'] - 1) * 100:+.2f}% from the entry {b['entry']:,.2f}; buys only within ±0.5% (never chases)")
        t_sig = time.time()
        if sid not in self.seen_sig:
            self.seen_sig.add(sid)
            self.journal.add("SIGNAL_GENERATED", f"BUY signal {sym} @ {px:,.2f} - {st['name']} score {b.get('score')}", symbol=sym, strategy=st["name"],
                             signal_id=sid, price=px, contrib=b.get("contrib"), why=b.get("why"), kind="signal")
        checks, qty = self.entry_checks(sym, q, b, px)
        W["checks"], W["qty"] = checks, qty
        fails = [c for c in checks if not c["ok"]]
        if fails:
            key = "|".join(c["name"] for c in fails)
            if self.rej.get(sid) != key:
                self.rej[sid] = key
                self.log("skip", f"BUY {sym} NOT executed: " + "; ".join(f"{c['name']} - {c['detail']}" for c in fails),
                         type_="SIGNAL_REJECTED", symbol=sym, strategy=st["name"], signal_id=sid, checks=checks, price=px)
            if any(c.get("final") for c in fails):
                self.mark_done(sid, "rejected: " + "; ".join(f"{c['name']} - {c['detail']}" for c in fails if c.get("final")))
            return W.update(status="REJECTED", why_not=[f"{c['name']}: {c['detail']}" for c in fails])
        W.update(status="EXECUTING", why_not=[])
        self.execute(sym, b, sid, px, qty, checks, t_sig, W)

    def entry_checks(self, sym, q, b, px):
        """Every gate before a NEW entry. final=True: not retried today (risk limits); otherwise retried on the next tick."""
        C = []
        add = lambda name, ok, detail, final=False: C.append({"name": name, "ok": bool(ok), "detail": detail, "final": final})
        for c in self.data_check(sym) or []:
            add(c["name"], c["ok"], c["detail"])
        if q.get("src") == "portal-delayed":
            ok = self.mode() != "REAL" and cfgv(self.cfg, "PAPER_ON_DELAYED").lower() in ("yes", "y", "true", "1")
            add("Live price (not delayed)", ok, "price is the portal's ~15-min DELAYED copy - new entries need live exchange ticks")
        add("Kill switch", not self.safety.killed(), "kill switch ON - no new orders" if self.safety.killed() else "off")
        add("Algorithm running", not self.safety.paused(), "PAUSED by you" if self.safety.paused() else "running")
        risk_ps = px - b["stop"]
        max_val = float(self.cfg.get("MAX_ORDER_VALUE") or 25000)
        pot = getattr(self, "pot", None)
        if pot is not None and pot.on():
            g = pot.gate("stocks", sym, "LONG")
            add("Daily pot", not g, g or f"Rs {pot.room():,.0f} free of the Rs {pot.capital():,.0f} pot")
            max_val = min(max_val, pot.room())
        budget = float(self.cfg.get("MAX_DAILY_LOSS") or 2000) / 2
        qty = int(min(max_val // px, budget // risk_ps)) if risk_ps > 0 else 0
        add("Stop below price", risk_ps > 0, f"stop {b['stop']:,.2f} vs price {px:,.2f}", True)
        add("Position size", qty >= 1, f"{qty} shares = min(max order ₹{max_val:,.0f} / price, risk budget ₹{budget:,.0f} / risk per share ₹{max(risk_ps, 0):,.2f})", True)
        if b.get("target") and risk_ps > 0:
            rr = (b["target"] - px) / risk_ps
            add("Risk/reward", rr >= float(cfgv(self.cfg, "MIN_RR")), f"1 : {rr:.2f} (minimum 1 : {float(cfgv(self.cfg, 'MIN_RR')):g})")
        if q.get("bid") and q.get("ask"):
            sp = (q["ask"] - q["bid"]) / ((q["ask"] + q["bid"]) / 2) * 100
            add("Spread", sp <= float(cfgv(self.cfg, "MAX_SPREAD_PCT")), f"{sp:.2f}% (max {cfgv(self.cfg, 'MAX_SPREAD_PCT')}%)")
        block = self.safety.check_order("BUY", qty * px, len(self.paper.s["pos"]), self.paper.realized_today()) if qty >= 1 else None
        if block != "kill switch ON":
            add("Risk limits", not block, block or "orders/day, order value, open positions, daily loss: PASS", True)
        need = self.paper.buy_cost(px, qty)[0] if qty >= 1 else 0
        add("Paper cash", need <= self.paper.s["cash"], f"₹{self.paper.s['cash']:,.0f} available, need ₹{need:,.0f} incl. charges", True)
        if self.mode() == "REAL":
            for c in self.real_check() or []:
                add(c["name"], c["ok"], c["detail"])
        return C, qty

    def revalidate(self, sym, signal_px, side):
        """Right before the order: re-read the LATEST quote. Too old or moved too far -> the signal is invalidated, never sent blind."""
        q = self.book.get(sym)
        mx = float(cfgv(self.cfg, "ENTRY_MAX_AGE_MS"))
        age = (time.time() - q["recv"]) * 1000 if q.get("recv") else None
        bad = [c for c in self.data_check(sym) or [] if not c["ok"]]
        if bad:
            return False, q, "; ".join(f"{c['name']} - {c['detail']}" for c in bad)
        if age is not None and q.get("src") in LIVE_SRC and age > mx:
            return False, q, f"price is {age:.0f} ms old (max {mx:.0f} ms)"
        if q.get("p") and abs(q["p"] / signal_px - 1) > 0.003:
            return False, q, f"price moved {(q['p'] / signal_px - 1) * 100:+.2f}% since the signal ({signal_px:,.2f} -> {q['p']:,.2f})"
        return True, q, "latest price confirmed"

    def execute(self, sym, b, sid, px, qty, checks, t_sig, W):
        st, why = self.strat(), f"signal BUY (score {b.get('score')}) - live {px:.2f} near entry {b['entry']:.2f}"
        t = {"signal": t_sig, "risk": time.time()}
        tid = self.new_id("S")
        J = lambda typ, msg, **kw: self.journal.add(typ, msg, symbol=sym, strategy=st["name"], trade_id=tid, signal_id=sid, **kw)
        J("RISK_APPROVED", f"risk checks passed for BUY {qty} {sym}", checks=checks)
        J("POSITION_SIZED", next(c["detail"] for c in checks if c["name"] == "Position size"), qty=qty)
        t["order"] = time.time()
        J("ORDER_CREATED", f"BUY {qty} {sym} (paper, {cfgv(self.cfg, 'PAPER_FILL_MODEL')} fill) · stop {b['stop']:,.2f}" + (f" · target {b['target']:,.2f}" if b.get("target") else ""))
        ok, q2, note = self.revalidate(sym, px, "BUY")
        if not ok:
            J("SIGNAL_INVALIDATED", f"BUY {sym} cancelled before sending: {note}")
            return W.update(status="INVALIDATED", why_not=[note])
        t["submit"] = time.time()
        fill, model = fill_model(self.cfg, q2, "BUY", q2.get("p") or px)
        rec = {"trade_id": tid, "mode": "PAPER", "execution": "SIMULATED", "fill_model": model, "strategy": st["name"], "strategy_id": st["id"],
               "strategy_version": st["version"], "signal_id": sid, "signal_type": "BUY", "instrument": f"{sym} · NSE equity (delivery)",
               "timeframe": "daily signal · entry on live tick", "direction": "LONG", "confidence": b.get("score"),
               "confidence_note": "engine rule score (points), not a probability", "contrib": b.get("contrib"), "entry_reason": b.get("why"),
               "indicators": W["indicators"], "risk_checks": checks, "order_type": "LIMIT (simulated)", "signal_price": px, "order_price": q2.get("p") or px,
               "fill_price": fill, "slippage": round(fill - px, 2), "slippage_pct": round((fill / px - 1) * 100, 3), "broker": "paper (no broker)"}
        t["fill"] = time.time(); rec["t"] = t
        f = self.paper.buy(sym, qty, fill, b["stop"], b.get("target"), why, rec=rec)
        if not f:
            self.mark_done(sid, "not enough paper cash")
            J("SIGNAL_REJECTED", f"BUY {sym}: not enough paper cash"); return W.update(status="REJECTED", why_not=["not enough paper cash"])
        self.safety.orders_today += 1
        self.mark_done(sid, f"executed - trade {tid}")
        J("ORDER_SUBMITTED", f"BUY {qty} {sym} sent to the PAPER simulator", execution="SIMULATED")
        J("ORDER_FILLED", f"SIMULATED fill BUY {qty} {sym} @ {fill:,.2f} ({model})", price=fill, execution="SIMULATED", latency=timeline(t))
        self.log("paper_buy", f"PAPER BUY {qty} {sym} @ {fill:.2f} · stop {b['stop']:.2f}" + (f" · target {b['target']:.2f}" if b.get("target") else "") + f" · {why}",
                 symbol=sym, strategy=st["name"], trade_id=tid, price=fill, stop=b["stop"], target=b.get("target"))
        W.update(status="IN POSITION", trade_id=tid)
        m = self.mode()
        if m == "ALERT":
            self.notify(f"BUY {sym} now", f"BUY {qty} {sym} around {px:.2f}. Stop {b['stop']:.2f}. Place it in your app (VISION LIVE alert).")
        elif m == "REAL":
            self.place_real(sym, "BUY", qty, px, why, tid=tid)

    # ---- position management + exits
    def manage(self, sym, q, pos):
        px = q["p"]
        lv = "delayed" if q.get("src") == "portal-delayed" else "live"
        why = kind = None
        if px <= pos["stop"]:
            why, kind = f"stop-loss hit at {lv} {px:.2f} (stop {pos['stop']:.2f})", "STOP_LOSS"
        elif pos.get("target") and px >= pos["target"]:
            why, kind = f"target hit at {lv} {px:.2f} (target {pos['target']:.2f})", "TARGET"
        elif sym in self.signals["sells"]:
            why, kind = "portal signal turned SELL", "STRATEGY_REVERSAL"
        if why:
            self.exit(sym, px, why, kind)

    def exit(self, sym, px, why, kind="SYSTEM_EXIT"):
        pos = self.paper.s["pos"].get(sym)
        if not pos:
            return
        q = self.book.get(sym)
        fill, model = fill_model(self.cfg, q, "SELL", px)
        tid = (pos.get("rec") or {}).get("trade_id")
        f = self.paper.sell(sym, fill, why, exit_type=kind, signal_price=px, t_fill=time.time())
        if not f:
            return
        st = (pos.get("rec") or {}).get("strategy") or self.strat()["name"]
        self.journal.add("ORDER_FILLED", f"SIMULATED fill SELL {f['qty']} {sym} @ {fill:,.2f} ({model})", symbol=sym, strategy=st, trade_id=tid,
                         price=fill, execution="SIMULATED")
        self.log("paper_sell", f"PAPER SELL {f['qty']} {sym} @ {fill:.2f} · P&L {f['pnl']:+.2f} · {why}", symbol=sym, strategy=st,
                 trade_id=tid, price=fill, pnl=f["pnl"], exit_type=kind)
        if kind in ("STOP_LOSS", "TARGET"):
            self.journal.add(kind, f"{sym}: {why}", symbol=sym, strategy=st, trade_id=tid, price=px)
        m = self.mode()
        if m == "ALERT":
            self.notify(f"SELL {sym} now", f"SELL {f['qty']} {sym} around {px:.2f}: {why}. Do it in your app.")
        elif m == "REAL" and sym in self.real:
            self.place_real(sym, "SELL", self.real[sym]["qty"], px, why, tid=tid)

    def close_all_paper(self, why="closed by you (manual)"):
        n = 0
        for sym in list(self.paper.s["pos"]):
            px = self.book.get(sym).get("p") or self.paper.s["pos"][sym]["avg"]
            self.exit(sym, px, why, "MANUAL_EXIT"); n += 1
        return n

    # ---- real orders (REAL mode only, every lock checked again here)
    def real_guard(self, sym, side, qty, px):
        """Protection that runs before EVERY real equity order. Returns the reason to refuse, or None."""
        pos = self.paper.s["pos"].get(sym) or {}
        stop, target = pos.get("stop"), pos.get("target")
        risk = None
        if side == "BUY":
            if not stop or stop >= px:
                return "no valid stop-loss below the entry price"
            if not target or target <= px:
                return "no valid target above the entry price"
            risk = (px - stop) * qty
            if sym in self.real:
                return f"duplicate: a REAL position/order in {sym} is already open"
        recent = getattr(self, "_real_sent", None)
        if recent is None:
            recent = self._real_sent = {}
        if time.time() - recent.get((sym, side), 0) < 60:
            return f"duplicate: a REAL {side} {sym} was already sent in the last 60 s"
        if not isinstance(qty, int) or qty <= 0:
            return "order quantity is not a positive whole number"
        return self.safety.auth.check("EQUITY", self.strat()["id"], qty, risk, self.paper.realized_today() if side == "BUY" else 0.0)

    def place_real(self, sym, side, qty, px, why, tid=None):
        blockers = self.safety.real_blockers(self.paper)
        if blockers:
            self.log("real_blocked", f"REAL {side} {qty} {sym} not sent: {'; '.join(blockers)}", symbol=sym, trade_id=tid); return
        refuse = self.real_guard(sym, side, qty, px)
        if refuse:
            self.log("real_blocked", f"REAL {side} {qty} {sym} not sent: {refuse}", symbol=sym, trade_id=tid)
            self.journal.add("ORDER_REJECTED", f"REAL {side} {sym} refused by live protection: {refuse}", mode="LIVE", symbol=sym, trade_id=tid)
            if side == "SELL":
                self.notify(f"REAL position {sym} NOT managed", f"Live trading is not authorised, so no automatic exit was sent. Close {sym} in your broker app yourself. ({refuse})")
            return
        bad = [c for c in (self.real_check() or []) if not c["ok"]] if side == "BUY" else []
        if bad:
            self.log("real_blocked", f"REAL {side} {qty} {sym} not sent: " + "; ".join(f"{c['name']} - {c['detail']}" for c in bad), symbol=sym, trade_id=tid); return
        q = self.book.get(sym)
        if not q.get("recv") or time.time() - q["recv"] > 5:
            self.log("real_blocked", f"REAL {side} {sym} not sent: live price older than 5 s", symbol=sym, trade_id=tid); return
        limit = tick_round(px * 1.005, True) if side == "BUY" else tick_round(px * 0.995, False)
        t = {"signal": time.time(), "order": time.time()}
        try:
            t["submit"] = time.time()
            self._real_sent = getattr(self, "_real_sent", {}); self._real_sent[(sym, side)] = time.time()
            oid = self.feed.place_limit(sym, side, qty, limit)
            t["ack"] = time.time()
            rec = {"time": now().isoformat(timespec="seconds"), "side": side, "sym": sym, "qty": qty, "limit": limit, "order_id": oid, "why": why,
                   "mode": "LIVE", "trade_id": tid, "signal_price": px, "status": "SUBMITTED", "filled": 0, "avg": None, "t": t,
                   "broker": "Shoonya" if isinstance(self.feed, ShoonyaFeed) else type(self.feed).__name__}
            if oid and side == "BUY":
                self.real[sym] = rec
            elif side == "SELL":
                self.real.pop(sym, None)
            try:
                hist = json.load(open(REAL_FILE))
            except Exception:  # noqa
                hist = []
            json.dump(hist + [rec], open(REAL_FILE, "w"), indent=1)
            self.log("real_order", f"REAL {side} {qty} {sym} LIMIT {limit:.2f} -> order id {oid}", symbol=sym, trade_id=tid, order_id=oid)
            self.journal.add("ORDER_ACCEPTED", f"broker accepted {side} {sym}: order id {oid} (status follows from the broker)", mode="LIVE",
                             symbol=sym, trade_id=tid, order_id=oid, latency=timeline(t))
            self.notify(f"REAL {side} {sym}", f"Sent LIMIT {side} {qty} {sym} @ {limit:.2f}. Order id {oid}.")
        except Exception as e:  # noqa
            self.log("real_error", f"REAL {side} {sym} failed: {scrub(e, self.cfg)}", symbol=sym, trade_id=tid)
            self.journal.add("ORDER_REJECTED", f"REAL {side} {sym} rejected: {scrub(e, self.cfg)}", mode="LIVE", symbol=sym, trade_id=tid)


# ------------------------------------------------------------------ local live screen
PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>16VITAWS LIVE</title><style>
:root{--bg:#0B1220;--card:#121B2E;--ink:#E8EEF8;--mut:#8FA3BF;--up:#2FE39A;--dn:#FF5C7A;--line:#22304A;--warn:#FFC857}
body{margin:0;background:var(--bg);color:var(--ink);font:15px system-ui,Segoe UI,Roboto,sans-serif}
header{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:12px 16px;border-bottom:1px solid var(--line);position:sticky;top:0;background:var(--bg)}
b.brand{font-size:18px}.chip{padding:4px 10px;border-radius:999px;background:#1B2842;font-size:13px}.LIVE{background:#0F3D2C;color:var(--up)}
.RECONNECTING,.CONNECTING,.DEGRADED{background:#3A2E16;color:var(--warn)}.DISCONNECTED,.STALE{background:#4A1620;color:#FFB4B4}
main{padding:12px 16px;display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(340px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px;overflow:auto}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}td,th{padding:6px;border-bottom:1px solid var(--line);text-align:left;font-size:14px}
th{color:var(--mut);font-weight:500}.num{text-align:right}.up{color:var(--up)}.dn{color:var(--dn)}.mut{color:var(--mut)}
button{background:#8B1E2E;color:#fff;border:0;border-radius:8px;padding:8px 14px;font-weight:600;cursor:pointer}button.g{background:#1F3A6B}
.flash{animation:f .6s}@keyframes f{from{background:#23406b}to{background:transparent}}ul{margin:0;padding-left:18px}li{margin:3px 0;font-size:13px}
</style><script src="https://cdn.jsdelivr.net/npm/qrcodejs@1.0.0/qrcode.min.js"></script></head><body><header><b class="brand">16VITAWS LIVE</b><span id="feed" class="chip">…</span><span id="mode" class="chip">…</span><span id="mkt" class="chip">…</span>
<span id="clock" class="chip mut"></span><span style="flex:1"></span><a id="login" class="chip" href="/shoonya/login" target="_blank" style="display:none;background:#1F6A4A;color:#fff;text-decoration:none;font-weight:600">🔑 Login to Shoonya</a><button id="kill">■ KILL SWITCH</button></header>
<div id="codebox" style="display:none;padding:10px 16px;background:#1B2842"><b>After logging in:</b> if Shoonya's page did not come back here by itself, copy the full address from that tab and paste it: <input id="code" style="width:50%;padding:6px" placeholder="https://...?code=..."> <button class="g" id="codebtn">Use this login</button> <span id="codemsg" class="mut"></span></div>
<main><div class="card" style="grid-column:1/-1;border-color:#2A4A7A"><h3>Connection check</h3><div id="diag" class="mut">…</div></div><div class="card" style="grid-column:1/-1"><table id="q"></table><p class="mut" style="font-size:12px">Prices: your broker's exchange feed, updated on every trade (tick). "Age" = seconds since that symbol's last exchange tick. Nothing is estimated: a symbol without a tick shows "—".</p></div>
<div class="card"><h3>Positions (live P&amp;L)</h3><table id="pos"></table><p id="acct" class="mut"></p></div>
<div class="card"><h3>REAL trading lock</h3><div id="gate"></div></div>
<div class="card" style="border-color:#2A5A4A"><h3>&#128272; 2-step verification (REAL money)</h3><div id="tfa"></div></div>
<div class="card" style="grid-column:1/-1;border-color:#7A2A3A"><h3>&#9888; LIVE TRADING CONTROL PANEL</h3><div id="lc"></div></div>
<div class="card" style="grid-column:1/-1;border-color:#3E2A5C"><h3>&#127919; NIFTY options - live Shoonya prices</h3><div id="opt"></div></div>
<div class="card"><h3>Today's signals from the portal</h3><div id="sig"></div></div>
<div class="card"><h3>Activity</h3><ul id="ev"></ul></div></main>
<script>
const $=s=>document.querySelector(s),f2=x=>x==null?'—':Number(x).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}),e=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let last={};
function draw(S){const nl=S.feed.state==='NEEDS LOGIN';$('#login').style.display=nl?'':'none';$('#codebox').style.display=nl?'':'none';$('#feed').className='chip '+S.feed.state;$('#feed').textContent='● '+S.feed.state+(S.feed.last_tick_age_s!=null?' · last tick '+S.feed.last_tick_age_s+' s ago':'')+(S.feed.reconnects?' · reconnects '+S.feed.reconnects:'');
 $('#mode').textContent='MODE '+S.mode+(S.mode_requested!==S.mode?' (REAL locked → PAPER)':'');$('#mkt').textContent='NSE '+S.market;$('#clock').textContent=S.time+' IST';
 $('#kill').textContent=S.killed?'KILLED - click to resume':'■ KILL SWITCH';$('#kill').className=S.killed?'g':'';
 $('#q').innerHTML='<tr><th>Symbol</th><th class=num>LTP</th><th class=num>Chg %</th><th class=num>Open</th><th class=num>High</th><th class=num>Low</th><th class=num>VWAP</th><th class=num>Bid / Ask</th><th class=num>Volume</th><th>Exchange time</th><th class=num>Age</th></tr>'+
  S.quotes.map(q=>{const c=q.pc?(q.p/q.pc-1)*100:null,ch=last[q.sym]!==q.p;last[q.sym]=q.p;return `<tr class="${ch?'flash':''}"><td><b>${e(q.sym)}</b></td><td class=num><b>${f2(q.p)}</b></td><td class="num ${c>0?'up':c<0?'dn':''}">${c==null?'—':(c>0?'+':'')+c.toFixed(2)+'%'}</td><td class=num>${f2(q.o)}</td><td class=num>${f2(q.h)}</td><td class=num>${f2(q.l)}</td><td class=num>${f2(q.vwap)}</td><td class=num>${q.bid?f2(q.bid)+' / '+f2(q.ask):'—'}</td><td class=num>${q.v==null?'—':Number(q.v).toLocaleString('en-IN')}</td><td>${e(q.time||'—')}</td><td class=num>${q.age==null?'—':q.age+' s'}</td></tr>`}).join('');
 $('#pos').innerHTML='<tr><th>Symbol</th><th class=num>Qty</th><th class=num>Avg</th><th class=num>LTP</th><th class=num>Stop</th><th class=num>Target</th><th class=num>P&amp;L</th></tr>'+(S.positions.map(p=>`<tr><td><b>${e(p.sym)}</b></td><td class=num>${p.qty}</td><td class=num>${f2(p.avg)}</td><td class=num>${f2(p.ltp)}</td><td class=num>${f2(p.stop)}</td><td class=num>${f2(p.target)}</td><td class="num ${p.pnl>=0?'up':'dn'}">${f2(p.pnl)}</td></tr>`).join('')||'<tr><td colspan=7 class=mut>No open positions</td></tr>');
 $('#acct').textContent=`Paper equity ₹${f2(S.account.equity)} · cash ₹${f2(S.account.cash)} · closed trades ${S.account.closed} · realised today ₹${f2(S.account.today)}`;
 $('#gate').innerHTML=(S.real_blockers.length?'<p class=dn><b>REAL orders locked</b></p><ul>'+S.real_blockers.map(b=>`<li>${e(b)}</li>`).join('')+'</ul>':'<p class=up><b>REAL orders enabled (limits still apply)</b></p>')+'<ul>'+S.gate.checks.map(c=>`<li class="${c.ok?'up':'mut'}">${c.ok?'✓':'○'} ${e(c.check)}: ${e(c.value??'—')}</li>`).join('')+'</ul>';
 $('#sig').innerHTML=`<p class=mut>Regime ${e(S.signals.regime||'?')} · data ${e(S.signals.data_status||'?')}</p><p><b>BUY</b>: ${S.signals.buys.map(b=>e(b.symbol)+' near '+f2(b.entry)).join(', ')||'none today'}</p><p><b>SELL</b>: ${S.signals.sells.map(e).join(', ')||'none'}</p>`;
 $('#ev').innerHTML=S.events.slice().reverse().slice(0,40).map(x=>`<li><span class=mut>${e(x.time)}</span> ${e(x.msg)}</li>`).join('')||'<li class=mut>Nothing yet</li>';}
function connect(){const es=new EventSource('/stream');es.onmessage=m=>draw(JSON.parse(m.data));es.onerror=()=>{$('#feed').className='chip DISCONNECTED';$('#feed').textContent='● screen lost connection to VISION LIVE - retrying';}}
let TF={};
$('#kill').onclick=async()=>{const k=$('#kill').className!=='g';let body='{}';
 if(!k){if(TF.enabled){const c=prompt('Kill switch OFF needs your authenticator code (6 digits):');if(!c)return;body=JSON.stringify({code:c})}else if(prompt('Type RESUME to switch the kill switch off')!=='RESUME')return}
 const r=await fetch(k?'/kill':'/resume',{method:'POST',headers:{'X-Vision':'1','Content-Type':'application/json'},body});if(r.status===401){const j=await r.json();alert(j.msg)}};
async function tfPost(p,code){const r=await fetch('/2fa/'+p,{method:'POST',headers:{'X-Vision':'1','Content-Type':'application/json'},body:JSON.stringify({code})});return r.json()}
let tfSig='';
function drawTF(T){TF=T||{};const sig=JSON.stringify([TF.enabled,TF.unlocked,TF.setup_pending,TF.lockout_s>0]);if(sig===tfSig)return;tfSig=sig;const el=$('#tfa');
 if(!TF.enabled){el.innerHTML=`<p class=dn><b>Not set up.</b> REAL money stays locked until you set this up.</p><p class=mut>You need an authenticator app on your phone (Google Authenticator, Microsoft Authenticator or Authy).</p><button class=g id=tfs>Set up 2-step</button><div id=tfq></div>`;
  $('#tfs').onclick=async()=>{const j=await tfPost('setup');if(!j.ok){alert(j.msg);return}
   $('#tfq').innerHTML=`<p>1. In the app, add an account and scan this code:</p><div id=qr style="background:#fff;padding:8px;display:inline-block"></div><p class=mut style="font-size:12px">Cannot scan? Type this key: <b style="letter-spacing:.1em">${e(j.secret.replace(/(.{4})/g,'$1 '))}</b> (time-based)</p><p>2. Type the 6-digit code it shows:</p><input id=tfc inputmode=numeric maxlength=6 style="padding:8px;width:120px"> <button class=g id=tfok>Confirm</button> <span id=tfm class=mut></span><p class=mut style="font-size:12px">Write the key on paper and keep it safe - it is shown only now.</p>`;
   try{new QRCode($('#qr'),{text:j.uri,width:180,height:180})}catch(x){$('#qr').innerHTML='<a href="'+e(j.uri)+'">open in authenticator</a>'}
   $('#tfok').onclick=async()=>{const r=await tfPost('confirm',$('#tfc').value);$('#tfm').textContent=r.msg;if(r.ok)tfSig=''}};return}
 if(TF.unlocked){el.innerHTML=`<p class=up><b>REAL money unlocked</b> until ${e((TF.unlocked_until||'').slice(11,16))} today (the other safety gates still apply).</p><button id=tfl>Lock REAL money now</button>`;$('#tfl').onclick=async()=>{await tfPost('lock');tfSig=''};return}
 el.innerHTML=`<p><b>ON</b> since ${e((TF.since||'').slice(0,10))}. REAL orders are locked today until you type a fresh code.</p>${TF.lockout_s>0?'<p class=dn>Too many wrong codes - wait a few minutes.</p>':''}<input id=tfc inputmode=numeric maxlength=6 placeholder="6-digit code" style="padding:8px;width:140px"> <button class=g id=tfu>Unlock REAL money for today</button> <span id=tfm class=mut></span>`;
 $('#tfu').onclick=async()=>{const r=await tfPost('unlock',$('#tfc').value);$('#tfm').textContent=r.msg;if(r.ok)tfSig=''}}
$('#codebtn').onclick=async()=>{const r=await fetch('/shoonya/code',{method:'POST',headers:{'X-Vision':'1'},body:$('#code').value});const j=await r.json();$('#codemsg').textContent=j.msg};
function drawOpt(O){if(!O){$('#opt').innerHTML='<p class=mut>Not loaded yet.</p>';return}const s=O.signal||{},L=O.legs,v=O.live,o=O.open;
 $('#opt').innerHTML=`<p><b>${s.action==='BUY'?e(s.name):'No options trade today'}</b> ${s.action==='BUY'?`<span class=mut>(${e((s.why||[]).join(' · '))})</span>`:''} · mode <b>${e(O.mode)}</b></p>`+
 (L?`<table><tr><th>Leg</th><th>Contract</th><th class=num>Live price</th></tr><tr><td class=up>BUY</td><td>${e(L.long.tsym)}</td><td class=num>${f2(L.long.ltp)}</td></tr><tr><td class=dn>SELL</td><td>${e(L.short.tsym)}</td><td class=num>${f2(L.short.ltp)}</td></tr></table>
  <p>Spread cost now: <b>${v?f2(v.open_debit):'—'}</b> · value if closed now: <b>${v?f2(v.close_value):'—'}</b> · width ${e(s.width??'—')}</p>`:'<p class=mut>Waiting for the two contracts / live prices (login to Shoonya first).</p>')+
 (o?`<p>OPEN: ${e(o.name)} ×${o.qty} · paid ${f2(o.debit)} · P&L now <b class="${O.open_pnl>=0?'up':'dn'}">₹${f2(O.open_pnl)}</b></p>`:'')+
 `<p class=mut>Closed options trades: ${O.record.closed} (need ${O.record.need} with profit factor ≥ 1.2 before REAL) · ${(O.trades||[]).slice(-3).map(t=>e(t.name)+' ₹'+f2(t.pnl)).join(' · ')}</p>`+
 (O.events||[]).slice(-4).reverse().map(x=>`<div class=mut style="font-size:12px">${e(x.time)} ${e(x.msg)}</div>`).join('')}
function drawDiag(H){if(!H)return;const c=(ok,t)=>`<b class=${ok?'up':'dn'}>${e(t)}</b>`;
 $('#diag').innerHTML=`<table><tr><td>Shoonya login</td><td>${c(H.auth==='LOGGED IN',H.auth+(H.auth_reason?' - '+H.auth_reason:''))}${H.auth_attempts>1?' <span class=mut>('+H.auth_attempts+' tries, last '+e(H.auth_failed_at)+')</span>':''}</td></tr>
 <tr><td>This computer's internet address</td><td>${c(!!H.public_ip,H.public_ip||H.public_ip_status)} <span class=mut>checked ${e(H.public_ip_checked||'—')}</span></td></tr>
 <tr><td>Address Shoonya knows</td><td>${e(H.registered_ip||'unknown')} <span class=mut>${e(H.registered_ip_source||'')}</span> ${H.ip_status==='UNKNOWN'?'':c(H.ip_status==='MATCH',H.ip_status)}</td></tr>
 <tr><td>Live prices</td><td>${c(H.market_data==='LIVE',H.market_data)} <span class=mut>${H.symbols_live}/${H.symbols_requested} symbols ticking</span></td></tr>
 <tr><td>Paper engine · Real orders</td><td><b class=up>${e(H.paper_engine)}</b> · ${c(H.real_orders==='BLOCKED',H.real_orders)}</td></tr></table>${H.auth_detail?`<p class=dn style="font-size:13px">${e(H.auth_detail)}</p>`:''}`}

/* ---- LIVE TRADING CONTROL PANEL: two independent switches, both DISABLED until you enable each one here, on this laptop ---- */
let LC_OPEN=null,LC_SIG='';
async function lcPost(p,b){const r=await fetch(p,{method:'POST',headers:{'X-Vision':'1','Content-Type':'application/json'},body:JSON.stringify(b||{})});return r.json?r.json().catch(()=>({ok:true})):{ok:true}}
function drawLC(S){const A=S.live_auth;if(!A)return;const sig=JSON.stringify([A.EQUITY,A.OPTIONS,LC_OPEN,S.killed,S.twofa&&S.twofa.unlocked]);if(sig===LC_SIG)return;LC_SIG=sig;
 const seg=(k,label)=>{const g=A[k];return `<div style="flex:1;min-width:280px;border:1px solid ${g.enabled?'#7A5A1A':'#22304A'};border-radius:10px;padding:10px;margin:4px">
  <div style="font-size:16px"><b>${label}: <span class="${g.enabled?'dn':'mut'}">${g.enabled?'ENABLED':'DISABLED'}</span></b></div>
  ${g.enabled?`<div class=mut style="font-size:13px">strategy ${e(g.strategy)} &middot; max risk/trade &#8377;${f2(g.max_risk)} &middot; max loss/day &#8377;${f2(g.max_daily_loss)} &middot; max qty ${g.max_qty}<br>until ${e((g.expires_at||'').slice(0,16).replace('T',' '))} IST (new session = new confirmation)</div><button data-rv="${k}" style="margin-top:6px">Disable ${label}</button>`
  :`<button data-en="${k}" style="margin-top:6px">ENABLE REAL ${k} TRADING</button>`}</div>`};
 let h=`<p class=mut>Paper trading is separate and always on. <b>Each segment below is its own switch: enabling one never enables the other.</b> Logging in, viewing the portal or paper trading never enables anything.</p><div style="display:flex;flex-wrap:wrap">${seg('EQUITY','EQUITY LIVE TRADING')}${seg('OPTIONS','OPTIONS LIVE TRADING')}</div>`;
 if(LC_OPEN){const k=LC_OPEN,W=S.who||{},C=S.capital||{},R=S.risk||{};
  h+=`<div style="border:2px solid #FF5C7A;border-radius:10px;padding:12px;margin-top:8px"><h3>Enable REAL ${k} trading</h3>
  <table><tr><td>Account &amp; broker</td><td>${e(W.account||'?')} &middot; ${e(W.broker||'?')}</td></tr>
  <tr><td>Segment</td><td><b>${k==='EQUITY'?'Cash / equity (delivery)':'F&amp;O - index options spreads (NFO)'}</b> only</td></tr>
  <tr><td>Available capital</td><td>checked live at your broker before every order (the paper balance of &#8377;'+f2(C.available)+' is NOT real money)</td></tr>
  <tr><td>Strategy</td><td><input id=lcs value="${e((A.current_strategy||{})[k]||'')}" readonly style="width:260px;padding:6px"> <span class=mut>change of strategy = new confirmation</span></td></tr>
  <tr><td>Max risk per trade (&#8377;)</td><td><input id=lcr inputmode=decimal style="padding:6px;width:120px" placeholder="${f2(R.risk_per_trade)}"></td></tr>
  <tr><td>Max loss per day (&#8377;)</td><td><input id=lcd inputmode=decimal style="padding:6px;width:120px" placeholder="${f2(R.limit)}"></td></tr>
  <tr><td>Max quantity per order</td><td><input id=lcq inputmode=numeric style="padding:6px;width:120px" placeholder="${k==='EQUITY'?'shares':'units (whole lots)'}"></td></tr>
  <tr><td>Permissions granted</td><td>Send REAL ${k==='EQUITY'?'cash-segment':'options'} LIMIT orders for this strategy, inside the limits above, until midnight IST. <b>Nothing else</b> - the other segment stays as it is.</td></tr></table>
  <p style="font-size:13px;color:#FFB4B4">${e(A.disclosure)}</p>
  <label><input type=checkbox id=lca> I have read and accept this risk disclosure</label>
  <p>To confirm, type exactly: <b>${e(A.confirm_text[k])}</b></p><input id=lcc style="padding:8px;width:320px" autocomplete=off>
  <p><button id=lcgo>Confirm - enable ${k}</button> <button class=g id=lcno>Cancel</button> <span id=lcm class=mut></span></p>
  <p class=mut style="font-size:12px">Also required at order time: 2-step unlock, kill switch off, consent phrase, registered static IP, live data and broker connection. If any fails, the order is refused.</p></div>`}
 $('#lc').innerHTML=h;
 document.querySelectorAll('[data-en]').forEach(b=>b.onclick=()=>{LC_OPEN=b.dataset.en;LC_SIG='';drawLC(S)});
 document.querySelectorAll('[data-rv]').forEach(b=>b.onclick=async()=>{await lcPost('/live/revoke',{segment:b.dataset.rv});LC_SIG=''});
 if(LC_OPEN){$('#lcno').onclick=()=>{LC_OPEN=null;LC_SIG=''};
  $('#lcgo').onclick=async()=>{const r=await lcPost('/live/enable',{segment:LC_OPEN,strategy:$('#lcs').value,max_risk:$('#lcr').value,max_daily_loss:$('#lcd').value,max_qty:$('#lcq').value,confirm:$('#lcc').value,ack:$('#lca').checked});
   $('#lcm').textContent=r.msg||'';if(r.ok){LC_OPEN=null;LC_SIG=''}}}}
const _draw=draw;draw=S=>{_draw(S);drawOpt(S.options);drawDiag(S.broker_health);drawTF(S.twofa);drawLC(S)};
connect();
</script></body></html>"""


# ------------------------------------------------------------------ real-time data integrity, resync, reconciliation, unified ledger
def _stats(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return {"avg_ms": None, "max_ms": None, "p95_ms": None, "samples": 0}
    ys = sorted(xs)
    return {"avg_ms": round(sum(xs) / len(xs), 1), "max_ms": round(ys[-1], 1), "p95_ms": round(ys[int(0.95 * (len(ys) - 1))], 1), "samples": len(xs)}


def data_state(app):
    """Honest freshness of the live market data. LIVE only when ticks are really arriving now - an open socket is not enough."""
    cfg, st, nowt = app.cfg, app.book.stats, time.time()
    live_ms, stale_ms = float(cfgv(cfg, "DATA_LIVE_MS")), float(cfgv(cfg, "DATA_STALE_MS"))
    feed = app.feed.health() if app.feed else {"state": "NOT STARTED"}
    fs = feed.get("state")
    age = round((nowt - st["last_live_recv"]) * 1000) if st["last_live_recv"] else None
    if not app.feed or fs in ("NEEDS LOGIN", "NOT STARTED"):
        status, label = "UNAVAILABLE", "LIVE DATA UNAVAILABLE"
    elif fs in ("DISCONNECTED", "RECONNECTING", "CONNECTING"):
        status, label = "LOST", "DATA CONNECTION LOST"
    elif fs == "RESYNCING":
        status, label = "RESYNC", "RECONNECTED - WAITING FOR FRESH DATA"
    elif app.market != "OPEN":
        status, label = "MARKET CLOSED", "MARKET CLOSED - last prices shown"
    elif age is None or age > stale_ms:
        status, label = "STALE", "STALE"
    elif age > live_ms:
        status, label = "DELAYED", "DELAYED"
    else:
        status, label = "LIVE", "LIVE"
    offs = list(app.book.offsets)
    if offs:
        off_ms = round((statistics.median(offs) - 0.5) * 1000)        # exchange time is truncated to the second: centre it
        clock = {"status": "SYNCED" if abs(off_ms) <= float(cfgv(cfg, "CLOCK_MAX_OFFSET_MS")) and not st["future_ts"] else "OUT OF SYNC",
                 "offset_ms": off_ms, "note": "this computer's clock vs exchange timestamps (exchange gives whole seconds: ±500 ms)"}
    else:
        clock = {"status": "N/A", "offset_ms": None, "note": "no exchange timestamps received yet"}
    gaps = getattr(app, "gaps", [])
    rs = getattr(app, "resync", {}) or {}
    rec = getattr(app, "recon", {}) or {}
    quality = [
        {"name": "Connection", "status": "PASS" if fs == "LIVE" else "FAIL", "detail": fs},
        {"name": "Freshness", "status": "PASS" if status == "LIVE" else ("N/A" if status == "MARKET CLOSED" else "FAIL"), "detail": f"last tick {age} ms ago" if age is not None else "no live tick yet"},
        {"name": "Timestamps", "status": "PASS" if clock["status"] == "SYNCED" else ("N/A" if clock["status"] == "N/A" else "FAIL"),
         "detail": f"clock offset {clock['offset_ms']} ms · out-of-order rejected {st['out_of_order']} · future-dated {st['future_ts']}"},
        {"name": "Sequence", "status": "N/A", "detail": "Shoonya sends no sequence numbers; order is checked by exchange time instead"},
        {"name": "Missing data (gaps)", "status": "PASS" if not [g for g in gaps if g.get("to") is None] else "FAIL", "detail": f"{len(gaps)} gap(s) today"},
        {"name": "Duplicates", "status": "PASS", "detail": f"{st['duplicates']} identical repeat ticks ignored"},
        {"name": "Resync", "status": "PASS" if rs.get("status") == "COMPLETE" else ("FAIL" if rs.get("status") == "FAILED" else "N/A"), "detail": rs.get("status") or "not run yet"},
        {"name": "Broker sync", "status": {"OK": "PASS", "MISMATCH": "FAIL"}.get(rec.get("status"), "N/A"), "detail": rec.get("detail") or "paper only - nothing at the broker"}]
    return {"status": status, "label": label, "age_ms": age, "live_ms": live_ms, "stale_ms": stale_ms, "feed_state": fs,
            "source": f"{app.broker.title()} ({feed.get('method') or 'WebSocket'})" if app.feed else "none",
            "ticks": st["live_ticks"], "dropped": st["rejected"], "duplicates": st["duplicates"], "out_of_order": st["out_of_order"],
            "reconnects": feed.get("reconnects", 0), "last_reconnect": feed.get("last_reconnect"), "connected_since": feed.get("connected_since"),
            "exch_to_server": {**_stats(list(app.book.lat)), "note": "exchange timestamps are whole seconds, so this is accurate to about ±1000 ms"},
            "server_to_algo": _stats(list(getattr(app, "algo_lat", []))), "clock": clock, "gaps": gaps[-10:], "quality": quality,
            "sequence": "N/A (not provided by Shoonya)", "exchange_time": ist_ms(max((q.get("t") or 0) for q in app.book.q.values()) if app.book.q else None),
            "local_time": ist_ms(nowt), "server_now_ms": int(nowt * 1000)}


def data_check(app, sym):
    """Live-data part of the trading gate for one symbol (used before EVERY new automatic entry and again right before the order)."""
    q = app.book.get(sym)
    if q.get("src") == "portal-delayed" and cfgv(app.cfg, "PAPER_ON_DELAYED").lower() in ("yes", "y", "true", "1") and app.trader.mode() != "REAL":
        return []                                                     # opted-in delayed paper practice (labelled in entry_checks)
    D = data_state(app)
    mx = float(cfgv(app.cfg, "ENTRY_MAX_AGE_MS"))
    age = round((time.time() - q["recv"]) * 1000) if q.get("recv") else None
    rs = (getattr(app, "resync", {}) or {}).get("status")
    return [{"name": "Market data LIVE", "ok": D["status"] == "LIVE", "detail": f"{D['label']}" + (f" · last tick {D['age_ms']} ms ago" if D["age_ms"] is not None else "")},
            {"name": f"{sym} price fresh", "ok": age is not None and age <= mx and q.get("src") in LIVE_SRC,
             "detail": f"{'—' if age is None else f'{age} ms'} old from {q.get('src') or 'nowhere'} (max {mx:.0f} ms, live stream only)"},
            {"name": "Resync complete", "ok": rs == "COMPLETE", "detail": rs or "not run yet"},
            {"name": "Clock", "ok": D["clock"]["status"] != "OUT OF SYNC", "detail": f"{D['clock']['status']}" + (f" ({D['clock']['offset_ms']} ms)" if D["clock"]["offset_ms"] is not None else "")}]


def real_check(app):
    """REAL-mode extra gate: broker stream up, positions reconciled, no unresolved order."""
    fs = (app.feed.health() if app.feed else {}).get("state")
    rec = getattr(app, "recon", {}) or {}
    return [{"name": "Broker connected", "ok": fs == "LIVE", "detail": str(fs)},
            {"name": "Positions reconciled with broker", "ok": rec.get("status") == "OK", "detail": rec.get("detail") or "not checked yet"}]


def load_real():
    try:
        return json.load(open(REAL_FILE))
    except Exception:  # noqa
        return []


SH_STATUS = {"OPEN": "OPEN", "PENDING": "PENDING", "TRIGGER_PENDING": "PENDING", "COMPLETE": "COMPLETE", "REJECTED": "REJECTED",
             "CANCELED": "CANCELLED", "CANCELLED": "CANCELLED"}
FINAL = ("COMPLETE", "REJECTED", "CANCELLED", "FAILED")


def sync_orders(app):
    """Real orders: read the broker's order book, update each order's status/fill/rejection - never left 'pending' forever."""
    recs = load_real()
    live = [r for r in recs if r.get("order_id") and r.get("status") not in FINAL]
    if not live or not app.feed or not hasattr(app.feed, "order_book"):
        return 0
    book = {str(o.get("norenordno")): o for o in app.feed.order_book()}
    n = 0
    for r in live:
        o = book.get(str(r["order_id"]))
        if not o:
            continue
        st = SH_STATUS.get(str(o.get("status", "")).upper(), str(o.get("status")))
        filled = int(float(o.get("fillshares") or 0))
        if st == "OPEN" and 0 < filled < int(r["qty"]):
            st = "PARTIALLY FILLED"
        if st != r.get("status") or filled != r.get("filled"):
            r.update(status=st, filled=filled, avg=float(o["avgprc"]) if o.get("avgprc") else r.get("avg"), broker_msg=o.get("rejreason") or o.get("status"),
                     updated=now().isoformat(timespec="seconds"))
            if st in ("COMPLETE", "PARTIALLY FILLED"):
                r.setdefault("t", {})["fill"] = time.time()
            typ = {"COMPLETE": "ORDER_FILLED", "PARTIALLY FILLED": "ORDER_PARTIALLY_FILLED", "REJECTED": "ORDER_REJECTED",
                   "CANCELLED": "ORDER_CANCELLED", "OPEN": "ORDER_ACCEPTED", "PENDING": "ORDER_ACCEPTED"}.get(st, "ORDER_UPDATE")
            app.journal.add(typ, f"broker: {r['side']} {r['sym']} order {r['order_id']} {st}" + (f" · {filled} filled @ {r['avg']}" if filled else "")
                            + (f" · {o.get('rejreason')}" if o.get("rejreason") else ""), mode="LIVE", symbol=r["sym"], trade_id=r.get("trade_id"),
                            order_id=r["order_id"], source="broker")
            n += 1
    if n:
        json.dump(recs, open(REAL_FILE, "w"), indent=1)
        reconcile(app)
    return n


def reconcile(app):
    """Compare what 16VITAWS thinks it holds at the broker with the broker's own position book. Mismatch -> REAL entries paused."""
    if not real_active(app):
        app.recon = {"status": "N/A", "detail": "paper only - nothing at the broker", "rows": [], "at": now().strftime("%H:%M:%S")}
        return app.recon
    if not app.feed or not hasattr(app.feed, "positions"):
        app.recon = {"status": "MISMATCH", "detail": f"{app.broker.title()} position check not supported here - reconcile by hand", "rows": [], "at": now().strftime("%H:%M:%S")}
        return app.recon
    try:
        rows = app.feed.positions()
    except Exception as e:  # noqa
        app.recon = {"status": "MISMATCH", "detail": f"could not read broker positions: {scrub(e, app.cfg)}", "rows": [], "at": now().strftime("%H:%M:%S")}
        return app.recon
    day = now().date().isoformat()
    mine = collections.Counter()
    for r in load_real():
        if str(r.get("time", ""))[:10] == day and r.get("filled"):
            mine[r["sym"]] += int(r["filled"]) * (1 if r["side"] == "BUY" else -1)
    broker = collections.Counter()
    for p in rows:
        sym = str(p.get("tsym", "")).replace("-EQ", "")
        q = int(float(p.get("daybuyqty") or 0)) - int(float(p.get("daysellqty") or 0)) if p.get("daybuyqty") is not None else int(float(p.get("netqty") or 0))
        if sym in mine or sym in app.watch:
            broker[sym] += q
    diff = [{"sym": s, "portal": mine.get(s, 0), "broker": broker.get(s, 0)} for s in sorted(set(mine) | set(broker)) if mine.get(s, 0) != broker.get(s, 0)]
    prev = (getattr(app, "recon", {}) or {}).get("status")
    app.recon = {"status": "MISMATCH" if diff else "OK", "rows": diff, "at": now().strftime("%H:%M:%S"),
                 "detail": ("; ".join(f"{d['sym']}: portal {d['portal']} vs broker {d['broker']}" for d in diff) + " - REAL entries paused") if diff else "positions match the broker"}
    if diff and prev != "MISMATCH":
        app.journal.add("POSITION_MISMATCH", "ACCOUNT RECONCILIATION REQUIRED: " + app.recon["detail"], mode="LIVE", source="broker")
        app.notify("16VITAWS: position mismatch", app.recon["detail"])
    return app.recon


def real_active(app):
    return app.cfg.get("MODE", "PAPER").upper() == "REAL" or any(str(r.get("time", ""))[:10] == now().date().isoformat() for r in load_real())


def resync(app):
    """After every (re)connect: do not trust the local state - refresh and check everything, then allow trading again."""
    steps = []
    app.resync = {"status": "IN PROGRESS", "started": now().strftime("%H:%M:%S"), "steps": steps}
    app.journal.add("RESYNC_STARTED", "RESYNC IN PROGRESS - new automatic entries paused", source="data")
    step = lambda name, ok, detail: steps.append({"name": name, "ok": bool(ok), "detail": detail})
    fs = (app.feed.health() if app.feed else {}).get("state")
    step("Market subscriptions", fs == "LIVE", f"stream {fs}" + (f" · {len(app.tokens)} instruments" if getattr(app, "tokens", None) else ""))
    fresh = sum(1 for q in app.book.snapshot().values() if q.get("recv") and time.time() - q["recv"] < 30)
    step("Latest quotes", fresh > 0, f"{fresh} instruments with a quote in the last 30 s")
    if real_active(app) and app.feed and hasattr(app.feed, "positions"):
        try:
            n = sync_orders(app); step("Open orders + order status", True, f"{n} order update(s) from the broker")
        except Exception as e:  # noqa
            step("Open orders + order status", False, scrub(e, app.cfg))
        try:
            lim = app.feed.limits(); app.funds = lim
            step("Funds / margin", lim is not None, f"cash {lim.get('cash')}" if lim else "not returned")
        except Exception as e:  # noqa
            step("Funds / margin", False, scrub(e, app.cfg))
        r = reconcile(app); step("Reconcile positions with broker", r["status"] == "OK", r["detail"])
    else:
        step("Positions / orders / funds", True, "PAPER: the local paper book is the record (nothing at the broker)")
        reconcile(app)
    try:
        app.refresh_chain(); step("Option chain", True, f"{len(app.chains)} chain(s) re-centred on the latest index price")
    except Exception as e:  # noqa
        step("Option chain", False, scrub(e, app.cfg))
    step("Indicators", True, "recalculated on the next tick (VWAP, day change, chain scores arrive with every tick)")
    step("P&L", True, "recalculated from the latest prices on every update")
    ok = all(s["ok"] for s in steps)
    app.resync.update(status="COMPLETE" if ok else "FAILED", finished=now().strftime("%H:%M:%S"))
    app.journal.add("RESYNC_COMPLETE" if ok else "RESYNC_FAILED", "RESYNC COMPLETE - trading allowed again" if ok else
                    "RESYNC FAILED - TRADING PAUSED: " + "; ".join(f"{s['name']}: {s['detail']}" for s in steps if not s["ok"]), source="data")
    return app.resync


def watchdog(app):
    """Runs on every pass of the main loop: detects lost/stale data (gaps), reconnects, and starts the resync after a reconnect."""
    D = data_state(app)
    prev = getattr(app, "_dstat", None)
    s = D["status"]
    if s != prev:
        app._dstat = s
        bad = s in ("STALE", "LOST", "UNAVAILABLE")
        if bad and app.market == "OPEN":
            app.gaps = (getattr(app, "gaps", []) + [{"from": now().strftime("%H:%M:%S"), "to": None, "status": s, "_t": time.time()}])[-50:]
            app.journal.add("DATA_STALE" if s == "STALE" else "DATA_CONNECTION_LOST", f"{D['label']} - NEW TRADES BLOCKED" +
                            (f" (last tick {D['age_ms']} ms ago)" if D["age_ms"] is not None else ""), source="data")
        elif s == "LIVE" and getattr(app, "gaps", None) and app.gaps[-1]["to"] is None:
            g = app.gaps[-1]; g.update(to=now().strftime("%H:%M:%S"), dur_s=round(time.time() - g["_t"], 1))
            app.journal.add("DATA_RESTORED", f"live data back after {g['dur_s']} s gap - fresh ticks arriving", source="data")
        if s in ("LOST", "UNAVAILABLE", "RESYNC") and (app.resync or {}).get("status") == "COMPLETE":
            app.resync = {**app.resync, "status": "NEEDED"}            # after a disconnect nothing local is trusted until resynced
        if s == "LIVE" and prev in (None, "LOST", "RESYNC", "UNAVAILABLE", "STALE", "MARKET CLOSED") and (app.resync or {}).get("status") != "IN PROGRESS":
            threading.Thread(target=resync, args=(app,), daemon=True).start()
    g = (getattr(app, "gaps", None) or [None])[-1]
    if g and g["to"] is None and not g.get("alerted") and time.time() - g["_t"] > 30 and app.market == "OPEN":
        g["alerted"] = True                                           # one phone alert per gap that lasts > 30 s
        app.notify("16VITAWS: live data stopped", f"{D['label']} since {g['from']}. New automatic trades are blocked until fresh data returns.")
    rs = app.resync or {}
    if rs.get("status") == "FAILED" and time.time() - getattr(app, "_rs_retry", 0) > 60 and s == "LIVE":
        app._rs_retry = time.time(); threading.Thread(target=resync, args=(app,), daemon=True).start()
    return D


# ---- unified trade/event model (single source of truth for chart markers, journal, positions, P&L, strategy stats)
def _iso_ts(x):
    try:
        return dt.datetime.fromisoformat(str(x)).timestamp()
    except (TypeError, ValueError):
        return None


def ledger(app):
    out = []
    snap = app.book.snapshot()
    stock_name = app.trader.strat()["name"]
    for i, t in enumerate(app.paper.s["trades"]):
        r = t.get("rec") or {}
        out.append({"id": r.get("trade_id") or f"S-{i + 1:04d}", "mode": "PAPER", "execution": "SIMULATED", "kind": "STOCK",
                    "strategy": r.get("strategy") or stock_name + (" (before trade records)" if not r else ""), "symbol": t["sym"],
                    "instrument": r.get("instrument") or f"{t['sym']} · NSE equity", "side": "BUY", "qty": t["qty"],
                    "signal_price": r.get("signal_price"), "order_price": r.get("order_price"), "fill_price": t["entry"], "stop": t.get("stop"),
                    "target": t.get("target"), "entry_time": t.get("opened"), "exit_time": t.get("closed"), "exit_price": t["exit"],
                    "exit_signal_price": t.get("exit_signal_price"), "exit_reason": t.get("why"), "exit_type": t.get("exit_type") or "N/A",
                    "gross": t.get("gross"), "charges": t.get("charges"), "net": t["pnl"], "status": "CLOSED", "ltp": None, "unrealized": 0.0,
                    "reasons": r.get("entry_reason"), "contrib": r.get("contrib"), "confidence": r.get("confidence"), "indicators": r.get("indicators"),
                    "checks": r.get("risk_checks"), "fill_model": r.get("fill_model"), "slippage": r.get("slippage"),
                    "timeline": timeline(r.get("t") or {}) if r else None, "order_id": r.get("trade_id"), "chart_sym": t["sym"],
                    "costs": t.get("costs"), "segment": "EQ_DELIVERY", "exit_slip": (t["exit"] - t["exit_signal_price"]) if t.get("exit_signal_price") else None})
    for sym, p in app.paper.s["pos"].items():
        r = p.get("rec") or {}
        ltp = (snap.get(sym) or {}).get("p")
        out.append({"id": r.get("trade_id") or f"S-open-{sym}", "mode": "PAPER", "execution": "SIMULATED", "kind": "STOCK",
                    "strategy": r.get("strategy") or stock_name, "symbol": sym, "instrument": r.get("instrument") or f"{sym} · NSE equity",
                    "side": "BUY", "qty": p["qty"], "signal_price": r.get("signal_price"), "order_price": r.get("order_price"), "fill_price": p["avg"],
                    "stop": p.get("stop"), "target": p.get("target"), "entry_time": p.get("at"), "exit_time": None, "exit_price": None,
                    "status": "OPEN", "ltp": ltp, "unrealized": round(((ltp or p["avg"]) - p["avg"]) * p["qty"], 2),
                    "data_age_ms": round((time.time() - snap[sym]["recv"]) * 1000) if snap.get(sym, {}).get("recv") else None,
                    "reasons": r.get("entry_reason") or [p.get("why")], "contrib": r.get("contrib"), "confidence": r.get("confidence"),
                    "indicators": r.get("indicators"), "checks": r.get("risk_checks"), "fill_model": r.get("fill_model"), "slippage": r.get("slippage"),
                    "timeline": timeline(r.get("t") or {}) if r else None, "order_id": r.get("trade_id"), "chart_sym": sym, "net": None,
                    "costs": {"buy": p.get("buy_costs")} if p.get("buy_costs") else None, "segment": "EQ_DELIVERY"})
    ch = app.chain_tr.s if getattr(app, "chain_tr", None) else {"trades": [], "open": None}
    for i, t in enumerate(ch.get("trades") or []):
        out.append({"id": t.get("trade_id") or f"O-{i + 1:04d}", "mode": "PAPER", "execution": "SIMULATED", "kind": "OPTION",
                    "strategy": t.get("strategy") or ChainTrader.STRATEGY, "symbol": t.get("underlying"), "instrument": t.get("tsym"), "side": "BUY",
                    "qty": t["qty"], "signal_price": t.get("signal_price"), "order_price": t.get("signal_price"), "fill_price": t["entry"],
                    "stop": t.get("stop"), "target": t.get("target"), "entry_time": t.get("entry_time"), "exit_time": t.get("exit_time"),
                    "exit_price": t.get("exit"), "exit_signal_price": t.get("exit_signal_price"), "exit_reason": t.get("why"), "exit_type": t.get("exit_type") or "N/A",
                    "gross": t.get("gross"), "charges": t.get("charges"), "net": t.get("pnl"), "status": "CLOSED", "unrealized": 0.0,
                    "reasons": t.get("reasons"), "contrib": t.get("contrib"), "confidence": t.get("score"), "fill_model": t.get("fill_model"),
                    "slippage": t.get("slippage"), "timeline": timeline(t.get("t") or {}) if t.get("t") else None, "order_id": t.get("trade_id"), "chart_sym": t.get("sym"),
                    "costs": t.get("costs"), "segment": "OPT", "exit_slip": (t["exit"] - t["exit_signal_price"]) if t.get("exit_signal_price") else None})
    o = ch.get("open")
    if o:
        q = snap.get(o["sym"]) or {}
        out.append({"id": o.get("trade_id") or "O-open", "mode": "PAPER", "execution": "SIMULATED", "kind": "OPTION", "strategy": o.get("strategy") or ChainTrader.STRATEGY,
                    "symbol": o.get("underlying"), "instrument": o.get("tsym"), "side": "BUY", "qty": o["qty"], "signal_price": o.get("signal_price"),
                    "order_price": o.get("signal_price"), "fill_price": o["entry"], "stop": o.get("stop"), "target": o.get("target"), "entry_time": o.get("entry_time"),
                    "status": "OPEN", "ltp": q.get("bid") or q.get("p"), "unrealized": round(((q.get("bid") or o["entry"]) - o["entry"]) * o["qty"], 2),
                    "data_age_ms": round((time.time() - q["recv"]) * 1000) if q.get("recv") else None, "reasons": o.get("reasons"), "contrib": o.get("contrib"),
                    "confidence": o.get("score"), "fill_model": o.get("fill_model"), "slippage": o.get("slippage"),
                    "timeline": timeline(o.get("t") or {}) if o.get("t") else None, "order_id": o.get("trade_id"), "chart_sym": o["sym"], "net": None,
                    "segment": "OPT", "costs": None})
    src = {**{(t.get("rec") or {}).get("trade_id"): (t.get("rec") or {}).get("t") for t in app.paper.s["trades"]},
           **{(p.get("rec") or {}).get("trade_id"): (p.get("rec") or {}).get("t") for p in app.paper.s["pos"].values()},
           **{t.get("trade_id"): t.get("t") for t in (ch.get("trades") or []) + ([o] if o else [])}}
    for t in out:
        T = src.get(t["id"]) or {}
        t["entry_ts"] = T.get("fill") or _iso_ts(t.get("entry_time"))                 # actual epoch of the fill (chart marker position)
        t["exit_ts"] = (T.get("exit") or _iso_ts(t.get("exit_time"))) if t["status"] == "CLOSED" else None
        if t.get("stop") is not None and t.get("fill_price"):
            t["risk"] = round((t["fill_price"] - t["stop"]) * t["qty"], 2)
            t["reward"] = round((t["target"] - t["fill_price"]) * t["qty"], 2) if t.get("target") else None
            t["rr"] = f"1 : {t['reward'] / t['risk']:.2f}" if t.get("reward") and t["risk"] > 0 else None
        t["capital"] = round(t["fill_price"] * t["qty"], 2) if t.get("fill_price") else None
        account(app, t)
    return out


OPT_RE = __import__("re").compile(r"^OPT (\w+) (\d{4}-\d{2}-\d{2}) ([\d.]+) (CE|PE)$")


def account(app, t):
    """THE accounting for one trade (single source of truth for every screen): turnover, itemised charges per side,
    gross, total charges, net, slippage cost, ROI, holding time, option details. Open trades: ESTIMATED exit charges."""
    rules, broker = getattr(app, "charges", DEFAULT_CHARGES), getattr(app, "broker", "SHOONYA")
    c = t.get("costs") or {}
    b, sl = c.get("buy"), c.get("sell")
    if t["status"] == "OPEN":
        px = t.get("ltp") or t["fill_price"]
        if not b:
            b = side_costs(rules, broker, t["segment"], "BUY", t["fill_price"], t["qty"], str(t.get("entry_time") or "")[:10] or None)
        sl = side_costs(rules, broker, t["segment"], "SELL", px, t["qty"])
        g = round((px - t["fill_price"]) * t["qty"], 2)
        t.update(gross_unrealized=g, est_exit_charges=sl.get("total"), charges_paid=b.get("total"),
                 est_net=None if b.get("total") is None or sl.get("total") is None else round(g - b["total"] - sl["total"], 2),
                 position_value=round(px * t["qty"], 2), charges_status="ESTIMATED (exit not done yet)")
    else:
        t["charges_status"] = ("CALCULATED from configured rules (paper: SIMULATED)" if t["mode"] == "PAPER" else
                               "CALCULATED - broker charges not available from the API; check the contract note") if b and sl else "DATA UNAVAILABLE (trade recorded before the charge engine)"
    keys = ("brokerage", "stt", "exchange", "sebi", "gst", "stamp", "other")
    t["cost_buy"], t["cost_sell"] = b, sl
    t["components"] = {k: round(((b or {}).get(k) or 0) + ((sl or {}).get(k) or 0), 2) if (b or sl) else None for k in keys}
    t["turnover"] = round(((b or {}).get("turnover") or t["fill_price"] * t["qty"]) + ((sl or {}).get("turnover") or 0), 2)
    ent = (t.get("slippage") or 0) * t["qty"]
    ex = -(t.get("exit_slip") or 0) * t["qty"] if t["status"] == "CLOSED" else 0
    t["slippage_cost"] = round(ent + ex, 2) if (t.get("slippage") is not None or t.get("exit_slip") is not None) else None
    t["roi_pct"] = round(t["net"] / t["capital"] * 100, 2) if t["status"] == "CLOSED" and t.get("net") is not None and t.get("capital") else None
    e, x = _iso_ts(t.get("entry_time")), _iso_ts(t.get("exit_time"))
    t["holding_min"] = round(((x or time.time()) - e) / 60, 1) if e else None
    m = OPT_RE.match(str(t.get("chart_sym") or ""))
    if m:
        t["option"] = {"underlying": m.group(1), "expiry": m.group(2), "strike": float(m.group(3)), "type": m.group(4),
                       "lot": (t.get("qty") or 0) // max(1, int(float(app.cfg.get("OPT_LOTS") or 1))) if getattr(app, "cfg", None) else None}
    return t


def period_report(trades, start, end, capital=None):
    """Profit & charges for closed trades whose EXIT date is in [start, end] (ISO dates), separately per mode - PAPER and LIVE
    are never added together. Open positions appear only as ESTIMATED unrealized."""
    out = {}
    for mode in ("PAPER", "LIVE"):
        cl = [t for t in trades if t["mode"] == mode and t["status"] == "CLOSED" and start <= str(t.get("exit_time") or "")[:10] <= end]
        op = [t for t in trades if t["mode"] == mode and t["status"] == "OPEN"]
        nets = [t["net"] for t in cl if t.get("net") is not None]
        gr = [t.get("gross") or 0 for t in cl]
        comp = {k: round(sum((t.get("components") or {}).get(k) or 0 for t in cl), 2) for k in ("brokerage", "stt", "exchange", "sebi", "gst", "stamp", "other")}
        used = sum(t.get("capital") or 0 for t in cl)
        wins, losses = [x for x in nets if x > 0], [x for x in nets if x < 0]
        out[mode] = {"mode": mode, "from": start, "to": end, "trades": len(cl), "buy_orders": len(cl), "sell_orders": len(cl),
                     "wins": len(wins), "losses": len(losses), "win_rate": round(100 * len(wins) / len(nets), 2) if nets else None,
                     "gross_profit": round(sum(g for g in gr if g > 0), 2), "gross_loss": round(sum(g for g in gr if g < 0), 2), "gross": round(sum(gr), 2),
                     **{k: v for k, v in comp.items()}, "taxes": round(comp["stt"] + comp["gst"] + comp["stamp"], 2),
                     "regulatory": round(comp["exchange"] + comp["sebi"], 2), "charges": round(sum(t.get("charges") or 0 for t in cl), 2),
                     "slippage": round(sum(t.get("slippage_cost") or 0 for t in cl), 2), "net": round(sum(nets), 2),
                     "net_profit": round(sum(wins), 2), "net_loss": round(sum(losses), 2),
                     "roi_pct": round(sum(nets) / used * 100, 2) if used else None, "roi_note": "net P&L / capital used by these trades",
                     "return_on_capital_pct": round(sum(nets) / capital * 100, 3) if capital and mode == "PAPER" else None,
                     "avg_profit": round(sum(wins) / len(wins), 2) if wins else None, "avg_loss": round(sum(losses) / len(losses), 2) if losses else None,
                     "largest_profit": max(wins) if wins else None, "largest_loss": min(losses) if losses else None,
                     "avg_trade": round(sum(nets) / len(nets), 2) if nets else None,
                     "best": max(cl, key=lambda t: t["net"] or 0)["id"] if cl else None, "worst": min(cl, key=lambda t: t["net"] or 0)["id"] if cl else None,
                     "open_positions": len(op), "unrealized_gross_est": round(sum(t.get("gross_unrealized") or 0 for t in op), 2),
                     "unrealized_net_est": round(sum(t.get("est_net") or 0 for t in op), 2),
                     "incomplete": sum(1 for t in cl if not str(t.get("charges_status", "")).startswith("CALCULATED"))}
    return out


def period_bounds(period, frm=None, to=None):
    d = now().date()
    if period == "yesterday":
        y = d - dt.timedelta(days=1); return y.isoformat(), y.isoformat()
    if period == "week":
        return (d - dt.timedelta(days=d.weekday())).isoformat(), d.isoformat()
    if period == "month":
        return d.replace(day=1).isoformat(), d.isoformat()
    if period == "custom" and frm and to:
        return str(frm)[:10], str(to)[:10]
    return d.isoformat(), d.isoformat()


def orders_view(app):
    """Order panel: paper fills (SIMULATED, instant) + real broker orders (status from the broker)."""
    rows = [{"time": f.get("time"), "mode": "PAPER", "execution": "SIMULATED", "side": f["side"], "symbol": f["sym"], "qty": f["qty"],
             "price": f["price"], "status": "COMPLETE (simulated)", "order_id": f.get("trade_id") or "paper", "broker_msg": "paper simulator - no broker"}
            for f in app.paper.s.get("fills", [])[-40:]]
    rows += [{"time": r.get("time"), "mode": "LIVE", "execution": "BROKER", "side": r["side"], "symbol": r["sym"], "qty": r["qty"], "price": r.get("limit"),
              "avg": r.get("avg"), "status": r.get("status") or "SUBMITTED", "order_id": r.get("order_id"), "broker_msg": r.get("broker_msg") or "",
              "broker": r.get("broker"), "order_type": "LIMIT", "product": "CNC (delivery)", "exchange": "NSE", "latency": timeline(r.get("t") or {})}
             for r in load_real()[-40:]]
    return sorted(rows, key=lambda r: str(r.get("time")), reverse=True)


def pnl_today(trades, start_capital):
    day = now().date().isoformat()
    closed = [t for t in trades if t["status"] == "CLOSED" and str(t.get("exit_time") or "")[:10] == day]
    nets = [t["net"] for t in closed if t.get("net") is not None]
    wins, losses = [x for x in nets if x > 0], [x for x in nets if x < 0]
    unreal = round(sum(t.get("unrealized") or 0 for t in trades if t["status"] == "OPEN"), 2)
    realized = round(sum(nets), 2)
    return {"realized": realized, "unrealized": unreal, "total": round(realized + unreal, 2),
            "gross_profit": round(sum(t["gross"] for t in closed if (t.get("gross") or 0) > 0), 2),
            "gross_loss": round(sum(t["gross"] for t in closed if (t.get("gross") or 0) < 0), 2),
            "charges": round(sum(t.get("charges") or 0 for t in closed), 2), "net": realized,
            "return_pct": round((realized + unreal) / start_capital * 100, 2) if start_capital else None,
            "trades": len(closed), "wins": len(wins), "losses": len(losses), "win_rate": round(100 * len(wins) / len(nets), 2) if nets else None,
            "avg_win": round(sum(wins) / len(wins), 2) if wins else None, "avg_loss": round(sum(losses) / len(losses), 2) if losses else None,
            "largest_win": max(wins) if wins else None, "largest_loss": min(losses) if losses else None,
            "best": max(closed, key=lambda t: t["net"])["id"] if closed else None, "worst": min(closed, key=lambda t: t["net"])["id"] if closed else None}


def strategy_perf(trades):
    out = {}
    day = now().date().isoformat()
    for t in trades:
        S = out.setdefault(t["strategy"], {"strategy": t["strategy"], "trades": 0, "wins": 0, "losses": 0, "pnl": 0.0, "open": 0, "today": 0, "_eq": [0.0]})
        if t["status"] == "OPEN":
            S["open"] += 1; continue
        n = t.get("net") or 0
        S["trades"] += 1; S["pnl"] += n; S["wins"] += n > 0; S["losses"] += n < 0
        S["today"] += str(t.get("exit_time") or "")[:10] == day
        S["_eq"].append(S["_eq"][-1] + n)
    for S in out.values():
        eq, peak, dd = S.pop("_eq"), 0.0, 0.0
        for x in eq:
            peak = max(peak, x); dd = max(dd, peak - x)
        S.update(pnl=round(S["pnl"], 2), win_rate=round(100 * S["wins"] / S["trades"], 2) if S["trades"] else None,
                 avg_trade=round(S["pnl"] / S["trades"], 2) if S["trades"] else None, max_drawdown=round(dd, 2))
    return sorted(out.values(), key=lambda S: -S["pnl"])


def signal_history(journal, n=40):
    """One row per signal: what happened to it (EXECUTED / REJECTED / INVALIDATED / WAITING), from the journal."""
    rows = {}
    for e in journal.tail(800):
        sid = e.get("signal_id")
        if not sid:
            continue
        r = rows.setdefault(sid, {"signal_id": sid, "time": e["time"], "symbol": e.get("symbol"), "strategy": e.get("strategy"), "signal": "BUY",
                                  "price": e.get("price"), "result": "SEEN", "reason": "", "trade_id": None})
        typ = e["type"]
        if typ == "SIGNAL_GENERATED":
            r.update(time=e["time"], price=e.get("price"), contrib=e.get("contrib"), why=e.get("why"))
        elif typ in ("SIGNAL_REJECTED", "SIGNAL_INVALIDATED") and r["result"] != "EXECUTED":
            r.update(result="REJECTED" if typ == "SIGNAL_REJECTED" else "INVALIDATED", reason=e["msg"])
        elif typ in ("POSITION_OPENED", "ORDER_FILLED") and e.get("trade_id"):
            r.update(result="EXECUTED", trade_id=e["trade_id"], reason="")
    return list(rows.values())[-n:][::-1]


def daily_report(app, trades=None):
    trades = trades if trades is not None else ledger(app)
    P = pnl_today(trades, app.paper.s.get("start"))
    perf = strategy_perf([t for t in trades if str(t.get("exit_time") or "")[:10] == now().date().isoformat() or t["status"] == "OPEN"])
    curve = getattr(app, "curve", [])
    eqs = [c[1] for c in curve]
    peak, dd = (eqs[0] if eqs else 0), 0.0
    for x in eqs:
        peak = max(peak, x); dd = max(dd, peak - x)
    closed = [t for t in perf if t["trades"]]
    return {"date": now().date().isoformat(), "mode": "PAPER", "starting_equity": eqs[0] if eqs else None, "ending_equity": eqs[-1] if eqs else None,
            "capital_used": round(sum(t.get("capital") or 0 for t in trades if str(t.get("entry_time") or "")[:10] == now().date().isoformat()), 2),
            **P, "max_drawdown": round(dd, 2) if eqs else None, "strategies": perf,
            "most_used": max(perf, key=lambda S: S["trades"] + S["open"])["strategy"] if perf else None,
            "best_strategy": closed[0]["strategy"] if closed else None, "worst_strategy": closed[-1]["strategy"] if closed else None}


_STATE_CACHE = {"at": 0.0, "v": None, "lock": threading.Lock()}


def mask_id(x):
    x = str(x or "")
    return ("X" * max(0, len(x) - 4) + x[-4:]) if x else "not set"


def instrument_of(app, sym):
    if sym in SH_INDEX_TOKENS and app.broker == "SHOONYA":
        return "NSE", SH_INDEX_TOKENS[sym]
    for k, v in list((getattr(app, "tokens", None) or {}).items()):
        if v == sym:
            return tuple(k.split("|")) if "|" in k else ("NSE", k)
    return None


def candles_json(app, sym):
    """1-minute candles for the chart: today's history from Shoonya (TPSeries) + candles built from the SAME live ticks the
    algorithm uses, + every algorithm marker from the unified trade record. Nothing is synthesised."""
    bars = app.book.candles(sym)
    key = f"{sym}|{now().date().isoformat()}"
    h = app.hist.get(key)
    note = None
    if (h is None or (not h["c"] and time.time() - h["at"] > 120)) and app.feed and hasattr(app.feed, "tpseries") and app.sh_auth and app.sh_auth.session:
        ins = instrument_of(app, sym)
        if ins:
            st = dt.datetime.combine(now().date(), dt.time(9, 15), IST).timestamp()
            try:
                app.hist[key] = {"c": app.feed.tpseries(ins[0], ins[1], st, time.time()), "at": time.time()}
            except Exception as e:  # noqa
                app.hist[key] = {"c": [], "at": time.time()}; note = f"history not available: {scrub(e, app.cfg)}"
    hist = (app.hist.get(key) or {}).get("c") or []
    first = bars[0][0] if bars else float("inf")
    candles = [c for c in hist if c[0] < first] + bars
    mk, lines = [], []
    for t in ledger(app):
        if t.get("chart_sym") != sym:
            continue
        mk.append({"ts": t["entry_ts"], "price": t["fill_price"], "type": "AUTO_BUY", "text": f"BUY {t['qty']}", "trade_id": t["id"], "mode": t["mode"]})
        if t["status"] == "CLOSED":
            typ = {"STOP_LOSS": "SL", "TRAILING_STOP": "SL", "TARGET": "TARGET", "MANUAL_EXIT": "MANUAL"}.get(t.get("exit_type"), "EXIT")
            mk.append({"ts": t["exit_ts"], "price": t.get("exit_price"), "type": typ, "text": f"{typ} {t.get('net', 0):+,.0f}", "trade_id": t["id"], "mode": t["mode"]})
        else:
            lines += [{"price": t["fill_price"], "kind": "ENTRY", "trade_id": t["id"]}, {"price": t.get("stop"), "kind": "SL", "trade_id": t["id"]}]
            if t.get("target"):
                lines.append({"price": t["target"], "kind": "TARGET", "trade_id": t["id"]})
    for e in app.journal.tail(800):
        if e.get("symbol") == sym and e["type"] in ("SIGNAL_REJECTED", "SIGNAL_INVALIDATED") and e.get("price"):
            mk.append({"ts": e["ts"] / 1000, "price": e["price"], "type": "REJECTED", "text": "signal not executed", "msg": e["msg"], "mode": e["mode"]})
    try:
        for o in list(app.lv.acct["open"].values()) + list(app.lv.acct["closed"]):
            if o.get("sym") == sym and o.get("opened"):
                mk.append({"ts": dt.datetime.fromisoformat(o["opened"]).timestamp(), "price": o["entry"], "type": "AUTO_BUY" if o.get("dir") == "LONG" else "AUTO_SELL",
                           "text": f"5m LV {o.get('dir')} {o['qty']}", "mode": "PAPER"})
                if o.get("closed"):
                    mk.append({"ts": dt.datetime.fromisoformat(o["closed"]).timestamp(), "price": o["exit"], "type": "EXIT", "text": f"exit {o.get('exit_reason')}", "mode": "PAPER"})
                else:
                    lines += [{"price": o["entry"], "kind": "ENTRY"}, {"price": o.get("stop"), "kind": "SL"}, {"price": o.get("target"), "kind": "TARGET"}]
    except Exception:  # noqa
        pass
    return {"sym": sym, "tf": "1m", "candles": candles, "markers": [m for m in mk if m["ts"] and m["price"]], "lines": [l for l in lines if l["price"]],
            "source": (f"Shoonya 1-min history ({len(hist)}) + " if hist else "") + f"live ticks ({len(bars)} candles since this program started)",
            "note": note, "last_tick": ist_ms(app.book.get(sym).get("recv"))}


def contracts_view(app):
    """Every futures / option contract the runner is streaming right now, with its live price - so the portal can chart them."""
    snap = app.book.snapshot()
    px = lambda k: (snap.get(k) or {}).get("p")
    out = {"futures": [{"sym": k, "ltp": px(k)} for k in sorted(getattr(app, "futs", {}).values())], "options": {}}
    for u, ch in (getattr(app, "chains", {}) or {}).items():
        rows = [{"strike": r["strike"], "ce": chain_sym(u, ch["expiry"], r["strike"], "CE"), "pe": chain_sym(u, ch["expiry"], r["strike"], "PE")} for r in ch["rows"]]
        for r in rows:
            r["ce_ltp"], r["pe_ltp"] = px(r["ce"]), px(r["pe"])
        out["options"][u] = {"expiry": str(ch["expiry"]), "atm": ch["atm"], "rows": rows}
    return out


def candles5_json(app, sym, day=None):
    """5-minute candles (exact exchange volume) for the chart / candle analysis. Today: exchange history + live ticks. Past days: only what this
    program recorded itself (none are invented)."""
    day = day or now().date().isoformat()
    try:
        cs = app.lv.candles5(sym, day) if day == now().date().isoformat() else json.load(open(os.path.join(HOME, f"lv5_{day}.json"))).get(sym, [])
    except Exception:  # noqa
        cs = []
    t0 = time.time()
    out = [c for c in cs if c["t"] + 300 <= t0 or day != now().date().isoformat()]
    return {"sym": sym, "interval": "5m", "date": day, "n": len(out), "complete_only": True,
            "d": [dt.datetime.fromtimestamp(c["t"], IST).isoformat(timespec="seconds") for c in out], "o": [c["o"] for c in out], "h": [c["h"] for c in out],
            "l": [c["l"] for c in out], "c": [c["c"] for c in out], "v": [c["v"] for c in out], "vmiss": [c["vmiss"] for c in out],
            "source": "Shoonya 1-minute history + live ticks, aggregated to 5 minutes" if out else "no candles for this symbol/date"}


def paper_progress(app):
    """How far the paper test is, in trades (not days), and - honestly - why nothing was counted today."""
    st, op = app.paper.record(), app.opt.record()
    n_st = len(app.paper.s["trades"])
    first = min([t.get("opened") or "" for t in app.paper.s["trades"]] + [t.get("entry_time") or "" for t in app.chain_tr.s.get("trades") or []]
                + [t.get("opened") or "" for t in app.opt.s.get("trades") or []] or [""]) or None
    why = []
    sig = app.trader.signals or {}
    if app.market != "OPEN":
        why.append(f"market is {app.market} - trades are only counted in market hours (Mon-Fri 09:15-15:30, not holidays)")
    if not sig.get("buys"):
        why.append(f"stocks: the engine gave 0 BUY signals today" + (f" (market regime {sig.get('regime')} - the strategy does not buy in a falling market)" if sig.get("regime") == "BEAR" else ""))
    else:
        w = [f"{x['sym']}: {x.get('status')} - {'; '.join(x.get('why_not') or []) or 'ok'}" for x in app.trader.watching.values()]
        why.append("stocks: " + (" | ".join(w) if w else f"{len(sig['buys'])} BUY signal(s) waiting for a live price near their entry"))
    a = app.opt.active or {}
    if a.get("action") != "BUY":
        why.append("options spread: no spread signal from the engine today")
    elif app.opt.sig and (dt.date.fromisoformat(app.opt.sig["expiry"]) - now().date()).days <= app.opt.P["exit_dte"]:
        why.append(f"options spread: {a.get('name')} expires in {(dt.date.fromisoformat(app.opt.sig['expiry']) - now().date()).days} day(s) - too close to expiry to open")
    elif not app.opt.values():
        why.append("options spread: waiting for live prices of both legs (needs the Shoonya login)")
    for u, d in (getattr(app, "decisions", {}) or {}).items():
        if not str(d.get("decision", "")).startswith("BUY"):
            why.append(f"option chain {u}: {d.get('decision')} - {(d.get('reasons') or ['-'])[0]}")
    if not getattr(app, "decisions", None):
        why.append("option chain: not built yet (needs the Shoonya login and live index prices)")
    D = data_state(app)
    if D["status"] not in ("LIVE", "MARKET CLOSED"):
        why.append(f"live data: {D['label']} - no paper entry is allowed without fresh live prices")
    return {"unit": "closed trades (not days)", "first_trade": first,
            "stocks": {"closed": n_st, "need": GATE["min_closed"], "passed": st["passed"], "checks": st["checks"],
                       "open": len(app.paper.s["pos"])},
            "options": {"closed": op["closed"], "need": op["need"], "passed": op["passed"], "pf": op["pf"],
                        "spreads": len(app.opt.s.get("trades") or []), "chain": len(app.chain_tr.s.get("trades") or []),
                        "open": int(bool(app.opt.s.get("open"))) + int(bool(app.chain_tr.s.get("open")))},
            "not_counted": "Cloud autopilot trades (GitHub, ~15-min delayed prices) are practice only and do not count - the real-money test uses live laptop trades.",
            "why_none_today": why}


def portfolio_view(app):
    """ONE picture of every PAPER account: where the (virtual) money is, what is open, and the profit / loss of each strategy.
    Built only from the saved paper books - nothing estimated. A value that cannot be known is None (shown as a dash)."""
    snap = app.book.snapshot()
    ltp = lambda sym, fb: (snap.get(sym) or {}).get("p") or fb
    accts, rows = [], []

    def add(key, name, kind, start, closed, opened, note=None):
        nets = [c for c in closed if c is not None]
        unreal = sum(r["unrealized"] for r in opened if r["unrealized"] is not None) if opened else 0.0
        inv = sum(r["invested"] for r in opened) if opened else 0.0
        real = round(sum(nets), 2)
        accts.append({"key": key, "name": name, "kind": kind, "start": start, "realized": real, "unrealized": round(unreal, 2), "net": round(real + unreal, 2),
                      "invested": round(inv, 2), "equity": round(start + real + unreal, 2) if start else None,
                      "return_pct": round((real + unreal) / start * 100, 2) if start else None,
                      "trades": len(nets), "wins": sum(1 for n in nets if n > 0), "losses": sum(1 for n in nets if n < 0),
                      "win_rate": round(100 * sum(1 for n in nets if n > 0) / len(nets), 1) if nets else None,
                      "open": len(opened), "note": note})
        rows.extend({**r, "account": name, "kind": kind} for r in opened)

    P = app.paper.s
    op = []
    for sym, p in (P.get("pos") or {}).items():
        l = ltp(sym, None)
        op.append({"sym": sym, "dir": "LONG", "qty": p["qty"], "entry": p["avg"], "ltp": l, "invested": round(p["avg"] * p["qty"], 2),
                   "unrealized": round((l - p["avg"]) * p["qty"], 2) if l else None})
    add("stocks", app.trader.strat()["name"], "Stocks (delivery)", float(P.get("start") or 0), [t.get("pnl") for t in P.get("trades") or []], op)

    lv_nets, today = [], app.lv.day
    try:
        for fn in sorted(os.listdir(HOME)):
            if fn.startswith("lowvol_") and fn.endswith(".json") and fn != f"lowvol_{today}.json":
                try:
                    lv_nets += [c.get("net") for c in (json.load(open(os.path.join(HOME, fn))).get("acct") or {}).get("closed") or []]
                except (OSError, ValueError):
                    pass
    except OSError:
        pass
    lv_nets += [c.get("net") for c in app.lv.acct.get("closed") or []]
    op = []
    for sym, o in (app.lv.acct.get("open") or {}).items():
        l = ltp(sym, None)
        sgn = 1 if o.get("dir") == "LONG" else -1
        op.append({"sym": sym, "dir": o.get("dir"), "qty": o["qty"], "entry": o["entry"], "ltp": l, "invested": round(o["entry"] * o["qty"], 2),
                   "unrealized": round(sgn * (l - o["entry"]) * o["qty"], 2) if l else None})
    add("lowvol", "5-minute low-volume breakout (default intraday)", "Intraday stocks", float(app.lv.acct.get("start") or 0), lv_nets, op,
        "profit and loss added up over all saved days; each day starts from the same capital")

    fno = getattr(app, "fno", None)
    if fno is not None:
        fn_nets = []
        try:
            for fn in sorted(os.listdir(HOME)):
                if fn.startswith("fno_") and fn.endswith(".json") and fn != "fno_%s.json" % fno.day:
                    fn_nets += [c.get("net") for c in (json.load(open(os.path.join(HOME, fn))).get("acct") or {}).get("closed") or []]
        except Exception:  # noqa
            pass
        fn_nets += [c.get("net") for c in fno.acct.get("closed") or []]
        op = []
        for sym, o in (fno.acct.get("open") or {}).items():
            l = ltp(sym, None)
            sgn = 1 if o.get("dir") == "LONG" else -1
            op.append({"sym": sym, "dir": o.get("dir"), "qty": o["qty"], "entry": o["entry"], "ltp": l, "invested": round(o["entry"] * o["qty"], 2),
                       "unrealized": round(sgn * (l - o["entry"]) * o["qty"], 2) if l else None})
        add("fnodesk", "F&O desk (your stocks, 15k, max 3 trades a day)", "Intraday stocks", float(fno.acct.get("start") or 0), fn_nets, op, "profit and loss added up over all saved days")

    fs = getattr(app, "fs", None)
    if fs is not None:
        op = []
        for sym, o in (fs.s.get("open") or {}).items():
            l = ltp(sym, None)
            sgn = 1 if o.get("dir") == "LONG" else -1
            op.append({"sym": sym, "dir": o.get("dir"), "qty": o["left"], "entry": o["entry"], "ltp": l, "invested": round(o["entry"] * o["left"], 2),
                       "unrealized": round(sgn * (l - o["entry"]) * o["left"], 2) if l else None})
        add("fibswing", "Fibonacci swing (golden zone, with trap filter)", "Intraday stocks", float(fs.s.get("start") or 0), [c.get("net") for c in fs.s.get("closed") or []], op,
            "tight stop, half off at the first target, one trade per swing")

    ch = app.chain_tr.s if getattr(app, "chain_tr", None) else {}
    op = []
    o = ch.get("open")
    if o:
        q = snap.get(o["sym"]) or {}
        l = q.get("bid") or q.get("p")
        op.append({"sym": o.get("tsym") or o["sym"], "dir": "LONG", "qty": o["qty"], "entry": o["entry"], "ltp": l, "invested": round(o["entry"] * o["qty"], 2),
                   "unrealized": round((l - o["entry"]) * o["qty"], 2) if l else None})
    add("chain", ChainTrader.STRATEGY, "Options (CE/PE)", 0.0, [t.get("pnl") for t in ch.get("trades") or []], op, "no fixed capital: money used per trade")

    so = app.opt.s or {}
    op = []
    o = so.get("open")
    if o:
        op.append({"sym": o.get("name"), "dir": "SPREAD", "qty": o.get("qty"), "entry": o.get("debit"), "ltp": None,
                   "invested": round((o.get("debit") or 0) * (o.get("qty") or 0), 2), "unrealized": None})
    add("spread", "NIFTY debit spread", "Options (spread)", 0.0, [t.get("pnl") for t in so.get("trades") or []], op, "no fixed capital: money used per trade")

    tot = {"realized": round(sum(a["realized"] for a in accts), 2), "unrealized": round(sum(a["unrealized"] for a in accts), 2),
           "invested": round(sum(a["invested"] for a in accts), 2), "trades": sum(a["trades"] for a in accts), "open": len(rows),
           "wins": sum(a["wins"] for a in accts), "losses": sum(a["losses"] for a in accts)}
    tot["net"] = round(tot["realized"] + tot["unrealized"], 2)
    tot["win_rate"] = round(100 * tot["wins"] / (tot["wins"] + tot["losses"]), 1) if (tot["wins"] + tot["losses"]) else None
    by = {}
    for r in rows:
        by[r["kind"]] = round(by.get(r["kind"], 0) + r["invested"], 2)
    return {"accounts": accts, "open": rows, "total": tot, "allocation": by, "reset_at": getattr(app, "paper_reset_at", None), "mode": "PAPER"}


PAPER_RESET_PHRASE = "RESET PAPER"


def reset_paper(app):
    """Start every PAPER account again from zero. The old books are MOVED to ~/vision_live/archive/ (nothing is deleted), so the numbers can still be
    looked at later. REAL orders, settings, the Shoonya login and all safety locks are not touched."""
    stamp = now().strftime("%Y%m%d_%H%M%S")
    arch = os.path.join(HOME, "archive", f"paper_reset_{stamp}")
    os.makedirs(arch, exist_ok=True)
    moved = []
    names = [PAPER_FILE, OPT_FILE, os.path.join(HOME, "options_chain_paper.json"), os.path.join(HOME, "journal.jsonl"), os.path.join(HOME, "fibswing.json")]
    try:
        names += [os.path.join(HOME, f) for f in os.listdir(HOME) if (f.startswith("lowvol_") or f.startswith("curve_") or f.startswith("fno_")) and f.endswith(".json")]
    except OSError:
        pass
    for fp in names:
        if os.path.exists(fp):
            try:
                os.replace(fp, os.path.join(arch, os.path.basename(fp)))
                moved.append(os.path.basename(fp))
            except OSError:
                pass
    cap = float(app.cfg.get("PAPER_CAPITAL") or 15000)
    app.paper.s = {"cash": cap, "start": cap, "pos": {}, "trades": [], "fills": [], "done": {}}
    app.paper.save()
    app.opt.s = {"open": None, "trades": [], "entered": {}}
    app.opt.sig, app.opt.legs = None, None
    app.opt.save()
    app.chain_tr.s = {"open": None, "trades": [], "signals": {}}
    app.chain_tr.save() if hasattr(app.chain_tr, "save") else None
    app.lv.reset_day(now().date().isoformat())
    app.lv.save()
    if getattr(app, "fno", None) is not None:
        app.fno.reset_day(now().date().isoformat())
        app.fno.smart = {}
        app.fno.save()
    if getattr(app, "fs", None) is not None:
        capf = fs_num(app.cfg, "FS_CAPITAL")
        app.fs.s = {"start": capf, "cash": capf, "open": {}, "closed": [], "used": {}, "curve": [], "trades_today": 0, "day": app.fs.day}
        app.fs.sym = {}
        app.fs.save()
    app.curve = []
    with app.journal.lock:
        app.journal.ev, app.journal.n = [], 0
    app.paper_reset_at = now().isoformat(timespec="seconds")
    _STATE_CACHE.update(at=0, v=None)
    audit("paper_reset", moved=len(moved), archive=arch)
    app.journal.add("PAPER_RESET", f"all PAPER accounts were reset to zero by you (old books kept in {arch})", source="user")
    return {"ok": True, "moved": moved, "archive": arch, "capital": cap, "at": app.paper_reset_at}


def state_json(app, max_age=0.2):
    """Everything the screens show, built from ONE snapshot of the central state (cached 200 ms so many screens share one build)."""
    with _STATE_CACHE["lock"]:
        if _STATE_CACHE["v"] is not None and time.time() - _STATE_CACHE["at"] < max_age and _STATE_CACHE.get("app") is app:
            return _STATE_CACHE["v"]
        v = _build_state(app)
        _STATE_CACHE.update(at=time.time(), v=v, app=app)
        return v


def _build_state(app):
    snap = app.book.snapshot()
    nowt = time.time()
    order = ["NIFTY", "BANKNIFTY"] + [s for s in app.watch if s not in ("NIFTY", "BANKNIFTY")]
    quotes = []
    for s in order:
        q = snap.get(s, {})
        t = q.get("t")
        quotes.append({"sym": s, "p": q.get("p"), "pc": q.get("pc"), "o": q.get("o"), "h": q.get("h"), "l": q.get("l"), "vwap": q.get("vwap"),
                       "bid": q.get("bid"), "ask": q.get("ask"), "v": q.get("v"), "oi": q.get("oi"), "src": q.get("src"), "seq": q.get("seq"),
                       "time": dt.datetime.fromtimestamp(t, IST).strftime("%H:%M:%S") if t else None,
                       "exch_ts": t, "recv_ts": q.get("recv"), "recv_time": ist_ms(q.get("recv")),
                       "age": round(nowt - t, 1) if t else None,                                  # seconds since the EXCHANGE time
                       "age_ms": round((nowt - q["recv"]) * 1000) if q.get("recv") else None})    # ms since it ARRIVED here
    pos = [{"sym": s, "qty": p["qty"], "avg": p["avg"], "stop": p["stop"], "target": p.get("target"), "ltp": snap.get(s, {}).get("p"),
            "pnl": ((snap.get(s, {}).get("p") or p["avg"]) - p["avg"]) * p["qty"], "trade_id": (p.get("rec") or {}).get("trade_id"),
            "age_ms": round((nowt - snap[s]["recv"]) * 1000) if snap.get(s, {}).get("recv") else None} for s, p in app.paper.s["pos"].items()]
    D = data_state(app)
    trades = ledger(app)
    P = pnl_today(trades, app.paper.s.get("start"))
    open_t = [t for t in trades if t["status"] == "OPEN"]
    pnl_basis = max([snap.get(t["chart_sym"], {}).get("recv") or 0 for t in open_t] or [0]) or None
    invested = sum(p["qty"] * p["avg"] for p in app.paper.s["pos"].values())
    pos_val = sum(p["qty"] * (snap.get(s, {}).get("p") or p["avg"]) for s, p in app.paper.s["pos"].items())
    opt_prem = sum(t["capital"] or 0 for t in open_t if t["kind"] == "OPTION")
    curve = getattr(app, "curve", [])
    lim = float(app.cfg.get("MAX_DAILY_LOSS") or 2000)
    loss = max(0.0, -P["total"])
    start_eq = curve[0][1] if curve else None
    killed, paused = app.safety.killed(), app.safety.paused()
    if not app.feed and not getattr(app, "tokens", None):
        ast, adet = "ERROR", "no broker connection configured (settings.env)"
    elif killed:
        ast, adet = "PAUSED", "KILL SWITCH ON - no new orders"
    elif paused:
        ast, adet = "PAUSED", "paused by you - open positions are still managed (stops/targets)"
    elif app.market != "OPEN":
        ast, adet = "MARKET CLOSED", f"NSE {app.market}"
    elif D["status"] != "LIVE":
        ast, adet = "WAITING", f"DATA NOT FRESH ENOUGH FOR AUTOMATIC TRADING ({D['label']}) - new entries blocked"
    elif (getattr(app, "resync", {}) or {}).get("status") != "COMPLETE":
        ast, adet = "WAITING", f"resync {(app.resync or {}).get('status') or 'not run yet'} - new entries blocked"
    else:
        ast, adet = "RUNNING", "watching live ticks"
    real_on = app.trader.mode() == "REAL"
    recs = load_real()
    pending = [r for r in recs if r.get("status") not in FINAL and r.get("order_id")]
    rec = getattr(app, "recon", {}) or {}
    cd = getattr(app, "decisions", {}) or {}
    algo = {"status": ast, "detail": adet, "mode": "LIVE" if real_on else "PAPER", "mode_requested": app.cfg.get("MODE", "PAPER").upper(),
            "broker": app.broker.title(), "broker_state": (app.feed.health() if app.feed else {}).get("state"), "market": app.market, "data": D["status"],
            "last_scan": ist_ms(app.trader.last_scan), "last_chain_scan": ist_ms(getattr(app, "last_decide", None)),
            "next_scan": "on the next live tick (event-driven); option chain every 0.5 s",
            "watching": list(app.trader.watching.values()), "engine_blocked": app.trader.signals.get("blocked") or [],
            "regime": app.trader.signals.get("regime"), "strategy": app.trader.strat(), "chain": {u: {k: d.get(k) for k in
                ("decision", "reasons", "warnings", "score", "confidence", "contract", "plan", "bias", "spot", "atm", "expiry", "paused", "min_score")} for u, d in cd.items()},
            "health": [{"name": "Data feed", "status": D["status"], "ok": D["status"] in ("LIVE", "MARKET CLOSED")},
                       {"name": "Strategy engine", "status": "RUNNING" if app.trader.last_scan and nowt - app.trader.last_scan < 120 else "IDLE (no tick in 2 min)", "ok": True},
                       {"name": "Risk engine", "status": "ACTIVE" + (" · KILL" if killed else ""), "ok": True},
                       {"name": "Execution", "status": "LIVE broker" if real_on else "PAPER simulator", "ok": True},
                       {"name": "Broker", "status": str((app.feed.health() if app.feed else {}).get("state")), "ok": (app.feed.health() if app.feed else {}).get("state") == "LIVE"},
                       {"name": "Storage", "status": "OK (journal + paper book on this computer)", "ok": True},
                       {"name": "Last event", "status": (app.journal.ev[-1]["time_ms"] if app.journal.ev else "—"), "ok": True}]}
    status_bar = {"data": {"status": D["status"], "age_ms": D["age_ms"]}, "algorithm": ast,
                  "broker": (app.feed.health() if app.feed else {}).get("state") or "NOT STARTED",
                  "orders": ("PENDING " + str(len(pending))) if pending else ("SYNCED" if real_on or recs else "SYNCED (paper: instant, simulated)"),
                  "positions": {"OK": "SYNCED", "MISMATCH": "MISMATCH"}.get(rec.get("status"), "SYNCED (paper)"),
                  "pnl": {"updated": ist_ms(pnl_basis), "age_ms": round((nowt - pnl_basis) * 1000) if pnl_basis else None},
                  "clock": D["clock"]["status"]}
    return {"time": now().strftime("%H:%M:%S"), "served_at_ms": int(nowt * 1000),
            "feed": app.feed.health() if app.feed else {"state": "DISCONNECTED", "last_error": "no credentials"},
            "mode": app.trader.mode(), "mode_requested": app.cfg.get("MODE", "PAPER").upper(), "market": app.market,
            "twofa": app.safety.twofa.status(), "live_auth": {**app.safety.auth.status(), "current_strategy": {"EQUITY": app.trader.strat()["id"], "OPTIONS": "index_options_regime"}},
            "killed": killed, "paused": paused, "quotes": quotes, "positions": pos,
            "account": {"equity": app.paper.equity(app.book), "cash": app.paper.s["cash"], "closed": len(app.paper.s["trades"]), "today": app.paper.realized_today()},
            "real_blockers": app.safety.real_blockers(app.paper), "gate": app.paper.record(), "signals": app.trader.signals,
            "events": [{"time": e["time"], "kind": e.get("kind") or e["type"].lower(), "msg": e["msg"]} for e in app.journal.ev[-60:] if e.get("kind")],
            "rejected": app.book.rejected, "options": app.opt.state(), "broker_health": broker_health(app), "lowvol": app.lv.view(), "binance": app.bn.status(), "contracts": contracts_view(app), "portfolio": portfolio_view(app), "fibswing": app.fs.view(), "fnodesk": app.fno.view(), "pot": app.pot.view(),
            "chain": {"decisions": cd, "paper": app.chain_tr.state() if getattr(app, "chain_tr", None) else None,
                      "config": {k: app.cfg.get(k) or v for k, v in CHAIN_DEFAULTS.items()}},
            "data": D, "status_bar": status_bar, "algo": algo, "resync": getattr(app, "resync", {}), "recon": rec,
            "trades": trades[-1500:], "orders": orders_view(app), "pnl": P,
            "profit": {"today": period_report(trades, *period_bounds("today"), capital=app.paper.s.get("start")), "charges_file": os.path.join(HOME, CHARGES_FILE_NAME),
                       "rules_checked": (getattr(app, "charges", None) or {}).get("checked"), "sources": (getattr(app, "charges", None) or {}).get("sources")},
            "who": {"broker": app.broker.title(), "account": mask_id(app.cfg.get("SHOONYA_UID") if app.broker == "SHOONYA" else app.cfg.get("ANGEL_CLIENT_ID")),
                    "scope": "this computer only - your broker login, positions and P&L never leave this PC"},
            "capital": {"total": app.paper.s.get("start"), "available": app.paper.s["cash"], "invested": round(invested, 2),
                        "margin_used": round(invested, 2), "margin_note": "delivery (cash segment, no leverage): margin used = amount invested",
                        "position_value": round(pos_val, 2), "option_premium": round(opt_prem, 2), "equity": round(app.paper.equity(app.book), 2),
                        "funds_broker": getattr(app, "funds", None)},
            "risk": {"start_equity_today": start_eq, "today": P["total"], "limit": lim, "loss_used_pct": round(loss / lim * 100, 1) if lim else None,
                     "status": "DAILY LOSS LIMIT REACHED" if loss >= lim else ("WARNING" if loss >= lim / 2 else "SAFE"),
                     "exposure": round(pos_val + opt_prem, 2), "open_risk": round(sum(max(0, t.get("risk") or 0) for t in open_t), 2),
                     "positions": len(open_t), "largest": max(open_t, key=lambda t: t.get("capital") or 0)["instrument"] if open_t else None,
                     "risk_per_trade": lim / 2, "max_order_value": float(app.cfg.get("MAX_ORDER_VALUE") or 25000),
                     "max_positions": int(float(app.cfg.get("MAX_OPEN_POSITIONS") or 3)), "orders_today": app.safety.orders_today,
                     "max_orders": int(float(app.cfg.get("MAX_ORDERS_PER_DAY") or 3))},
            "curve": curve[-800:], "perf": strategy_perf(trades), "journal": app.journal.tail(250), "signal_history": signal_history(app.journal),
            "report": getattr(app, "report", None) or daily_report(app, trades),
            "config": {k: cfgv(app.cfg, k) for k in DATA_DEFAULTS}, "paper_progress": paper_progress(app)}


def broker_health(app):
    """One honest status object: is the login OK, is my internet address right, are prices really live, are real orders blocked?"""
    cfg, a = app.cfg, app.sh_auth
    feed = app.feed.health() if app.feed else {"state": "NOT STARTED"}
    snap = app.book.snapshot()
    fresh = sum(1 for q in snap.values() if q.get("recv") and time.time() - q["recv"] < 60)
    ip = getattr(app, "ipinfo", None) or {}
    reg = registered_ip(cfg)
    ipst = "UNKNOWN" if not (ip.get("ip") and reg) else ("MATCH" if ip["ip"] == reg else "MISMATCH")
    live = feed.get("state") == "LIVE" and fresh > 0
    dly = getattr(app, "delayed", None)
    delayed_on = bool(dly and dly.last_ok and not live)
    return {"broker": app.broker, "auth_mode": "OAuth (Shoonya login page)" if app.broker == "SHOONYA" else "API key + TOTP",
            "client_id": "configured" if cfg.get("SHOONYA_CLIENT_ID") else "MISSING",
            "secret": "configured" if cfg.get("SHOONYA_SECRET") else "MISSING",
            "redirect_uri": "http://127.0.0.1:8765/shoonya/callback",
            "auth": a.status() if a else "n/a", "auth_reason": getattr(a, "fail_reason", None), "auth_detail": getattr(a, "fail_msg", None),
            "auth_failed_at": getattr(a, "fail_at", None), "auth_attempts": getattr(a, "fail_count", 0),
            "token": "present (today)" if a and a.session else "absent",
            "public_ip": ip.get("ip"), "public_ip_status": ip.get("status", "NOT CHECKED"), "public_ip_checked": ip.get("checked"),
            "registered_ip": reg, "registered_ip_source": "settings.env" if cfg.get("SHOONYA_REGISTERED_IP") else ("last accepted login" if reg else None),
            "ip_status": ipst, "market_data": "LIVE" if live else ("DELAYED ~15 min (portal, last pull " + dly.last_ok + ") - Shoonya " + str(feed.get("state")) if delayed_on else "NOT LIVE - " + str(feed.get("state"))),
            "last_tick_age_s": feed.get("last_tick_age_s"), "symbols_requested": len(app.tokens), "symbols_live": fresh,
            "paper_engine": "RUNNING", "mode": app.trader.mode(),
            "real_orders": "BLOCKED" if app.trader.mode() != "REAL" else "ALLOWED (limits apply)"}


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # the browser closing a page or giving up on a slow answer is normal - no scary tracebacks on screen
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


PORTAL_ORIGIN = "https://16vitaws.github.io"
PORTAL_POSTS = ("/kill", "/resume", "/pause", "/unpause", "/paper/close_all", "/paper/reset", "/fno/select", "/fno/start", "/fno/stop", "/fno/auto", "/pot/close", "/pot/keep", "/desk/settings", "/orders/cancel_all", "/live/revoke")
PORTAL_PATHS = ("/api/state", "/api/pot", "/api/desk", "/api/ping", "/api/fib_backtest", "/api/desk_backtest", "/api/fno_chart", "/stream", "/api/candles", "/api/report") + PORTAL_POSTS
LOCAL_ORIGINS = ("http://127.0.0.1:8765", "http://localhost:8765")


def kill_actions(app):
    """Kill switch, beyond 'stop new orders': both live authorisations are revoked, pending REAL orders are cancelled, and the user is told
    plainly which REAL positions are STILL OPEN at the broker. Nothing here closes a broker position on its own - closing is the user's decision."""
    auth = getattr(getattr(app, "safety", None), "auth", None)
    if auth:
        auth.revoke(None, "kill switch")
    cancelled = 0
    for r in load_real():
        if r.get("order_id") and r.get("status") not in FINAL and app.feed and hasattr(app.feed, "cancel_order"):
            try:
                cancelled += bool(app.feed.cancel_order(r["order_id"]))
            except Exception as e:  # noqa
                app.journal.add("BROKER_ERROR", f"cancel {r['order_id']} failed: {scrub(e, app.cfg)}", mode="LIVE", source="broker")
    open_eq = sorted(getattr(app.trader, "real", {}) or {})
    opt = getattr(app, "opt", None)
    open_opt = [opt.s["open"]["name"]] if getattr(opt, "s", None) and opt.s.get("open") and opt.mode() == "REAL" else []
    left = open_eq + open_opt
    msg = f"KILL SWITCH: no new real orders; {cancelled} pending real order(s) cancelled; live trading revoked for equity and options."
    if left:
        msg += " STILL OPEN AT YOUR BROKER (not closed automatically): " + ", ".join(left) + ". Close them in your broker app, or decide to keep them."
    if getattr(app, "journal", None):
        app.journal.add("KILL_SWITCH", msg, mode="LIVE", source="user")
    audit("KILL_SWITCH", cancelled=cancelled, open_positions=left)
    if getattr(app, "notify", None):
        app.notify("KILL SWITCH ON", msg)
    return {"cancelled": cancelled, "open_positions": left}


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _cors(self):
            # only the 16VITAWS portal may read the state or press STOP/RESUME from the browser
            if self.headers.get("Origin") == PORTAL_ORIGIN:
                self.send_header("Access-Control-Allow-Origin", PORTAL_ORIGIN)
                self.send_header("Vary", "Origin")

        def do_OPTIONS(self):
            if not self._local() or self.headers.get("Origin") != PORTAL_ORIGIN or self.path.split("?")[0] not in PORTAL_PATHS:
                self.send_error(403); return
            self.send_response(204); self._cors()
            self.send_header("Access-Control-Allow-Methods", "GET, POST")
            self.send_header("Access-Control-Allow-Headers", "X-Vision, Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Max-Age", "600")
            self.end_headers()

        def _local(self):
            return self.client_address[0] in ("127.0.0.1", "::1")

        def do_GET(self):
            if not self._local():
                self.send_error(403); return
            if self.path == "/":
                b = PAGE.encode(); self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            elif self.path == "/binance":
                b = BN_FORM.encode(); self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            elif self.path == "/shoonya/login" and app.sh_auth:
                self.send_response(302); self.send_header("Location", app.sh_auth.login_url()); self.end_headers()
            elif self.path.startswith("/shoonya/callback") and app.sh_auth:
                ok, msg = app.shoonya_code(self.path)
                b = (f"<html><body style='font:18px system-ui;background:#0B1220;color:#E8EEF8;padding:40px'><h2>{'Logged in to Shoonya' if ok else 'Login failed'}</h2>"
                     f"<p>{msg}</p><p><a style='color:#9FD0FF' href='/'>Back to VISION LIVE</a></p></body></html>").encode()
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(b)
            elif self.path.split("?")[0] == "/api/fib_backtest":
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                try:
                    out = fib_backtest_json(app, (qs.get("sym") or [""])[0].upper(), int((qs.get("tf") or [app.fs.cfg.get("FS_TF") or "15"])[0]))
                except Exception as e:  # noqa
                    out = {"ok": False, "reason": "backtest failed: " + scrub(e, app.cfg)}
                b = json.dumps(out, default=str).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self._cors(); self.end_headers(); self.wfile.write(b)
            elif self.path.split("?")[0] == "/api/desk_backtest":
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if (qs.get("run") or [""])[0] == "1":
                    app.dbt.start(int((qs.get("days") or ["15"])[0]))
                b = json.dumps(app.dbt.view(), default=str).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self._cors(); self.end_headers(); self.wfile.write(b)
            elif self.path.split("?")[0] == "/api/fno_chart":
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                try:
                    out = fno_chart_json(app, (qs.get("sym") or [""])[0])
                except Exception as e:  # noqa
                    out = {"ok": False, "reason": "chart failed: " + scrub(e, app.cfg)}
                b = json.dumps(out, default=str).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self._cors(); self.end_headers(); self.wfile.write(b)
            elif self.path.split("?")[0] == "/api/ping":                 # tiny and instant: lets the portal tell "runner closed" from "slow network"
                b = json.dumps({"ok": True, "t": time.time(), "feed": (app.feed.health() if app.feed else {"state": "NOT STARTED"})}, default=str).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self._cors(); self.end_headers(); self.wfile.write(b)
            elif self.path == "/api/desk":
                b = json.dumps(desk_view(app), default=str).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self._cors()
                self.end_headers(); self.wfile.write(b)
            elif self.path == "/api/pot":
                b = json.dumps(app.pot.view(), default=str).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self._cors()
                self.end_headers(); self.wfile.write(b)
            elif self.path == "/api/state":
                b = json.dumps(state_json(app), default=str).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self._cors()
                self.end_headers(); self.wfile.write(b)
            elif self.path.split("?")[0] == "/stream":
                # event-driven: a new state goes out as soon as a tick arrives (at most every 250 ms for the screen; the
                # trading engine is NOT throttled by this), plus a heartbeat every second so the screen can prove it is current
                self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Cache-Control", "no-cache")
                self._cors(); self.end_headers()
                ver, last = -1, 0.0
                try:
                    while True:
                        ver = app.book.wait_change(ver, 1.0)
                        gap = 0.25 - (time.time() - last)
                        if gap > 0:
                            time.sleep(gap)
                        last = time.time()
                        self.wfile.write(("data: " + json.dumps(state_json(app), default=str) + "\n\n").encode()); self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    return
            elif self.path.startswith("/api/report"):
                import urllib.parse as up
                q = {k: v[0] for k, v in up.parse_qs(up.urlparse(self.path).query).items()}
                a, z = period_bounds(q.get("period", "today"), q.get("from"), q.get("to"))
                b = json.dumps(period_report(ledger(app), a, z, capital=app.paper.s.get("start")), default=str).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self._cors(); self.end_headers(); self.wfile.write(b)
            elif self.path.startswith("/api/candles"):
                import urllib.parse as up
                qs = up.parse_qs(up.urlparse(self.path).query)
                sym = (qs.get("sym") or ["NIFTY"])[0]
                if (qs.get("iv") or [""])[0] == "5":
                    b = json.dumps(candles5_json(app, sym, (qs.get("date") or [None])[0]), default=str).encode()
                else:
                    b = json.dumps(candles_json(app, sym), default=str).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json")
                self._cors(); self.end_headers(); self.wfile.write(b)
            else:
                self.send_error(404)

        def do_POST(self):
            # local-only + custom header: a web page elsewhere cannot trigger these (CSRF protection)
            if not self._local() or self.headers.get("X-Vision") != "1":
                self.send_error(403); return
            origin = self.headers.get("Origin")
            if origin and origin not in LOCAL_ORIGINS and not (origin == PORTAL_ORIGIN and self.path in PORTAL_POSTS):
                self.send_error(403); return                # the portal can only stop/pause/resume and close PAPER positions - never buy
            pause_file = os.path.join(os.path.dirname(KILL_FILE), "PAUSED")
            body = {}
            if self.path.startswith("/2fa/") or self.path in ("/resume", "/live/enable", "/live/revoke", "/paper/reset", "/fno/select", "/fno/start", "/fno/stop", "/fno/auto", "/desk/settings"):
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    body = json.loads(self.rfile.read(min(n, 4000)).decode("utf-8", "ignore") or "{}")
                except ValueError:
                    body = {}
            tf = getattr(getattr(app, "safety", None), "twofa", None)
            if self.path in ("/binance/connect", "/binance/disconnect"):
                if origin and origin not in LOCAL_ORIGINS:      # the key can be entered ONLY on this laptop's own screen
                    self.send_error(403); return
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    bd = json.loads(self.rfile.read(min(n, 4000)).decode("utf-8", "ignore") or "{}")
                except ValueError:
                    bd = {}
                r = app.bn.connect(str(bd.get("key") or ""), str(bd.get("secret") or "")) if self.path.endswith("connect") else app.bn.disconnect()
                if r.get("ok"):
                    app.journal.add("BINANCE_LINK", "Binance read-only key " + ("saved" if self.path.endswith("connect") else "removed"), source="user")
                b = json.dumps(r).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b); return
            if self.path.startswith("/2fa/"):
                if tf is None:
                    self.send_error(404); return
                if origin and origin not in LOCAL_ORIGINS:      # 2-step set-up / unlock: ONLY on this laptop's own screen
                    self.send_error(403); return
                if self.path == "/2fa/setup":
                    r = tf.setup_start()
                elif self.path == "/2fa/confirm":
                    r = tf.setup_confirm(body.get("code"))
                elif self.path == "/2fa/unlock":
                    r = tf.unlock(body.get("code"))
                    if r["ok"]:
                        app.journal.add("REAL_UNLOCKED", "REAL money unlocked for today with your authenticator code", mode="LIVE", source="user")
                elif self.path == "/2fa/lock":
                    tf.lock(); r = {"ok": True, "msg": "REAL money locked."}
                    app.journal.add("REAL_LOCKED", "REAL money locked by you", mode="LIVE", source="user")
                else:
                    self.send_error(404); return
                b = json.dumps(r).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b); return
            if self.path == "/live/enable":
                if origin and origin not in LOCAL_ORIGINS:     # ENABLING real trading is possible ONLY on this laptop's own screen, never from the website
                    self.send_error(403); return
                blk = None
                if app.safety.killed():
                    blk = "the kill switch is ON - switch it off first"
                elif tf is not None and tf.blocker():
                    blk = tf.blocker()
                ok, msg = app.safety.auth.grant(body.get("segment"), body.get("strategy"), body.get("max_risk"), body.get("max_daily_loss"),
                                                body.get("max_qty"), body.get("confirm"), body.get("ack"), blocker=blk)
                if ok:
                    app.journal.add("LIVE_ENABLED", msg, mode="LIVE", source="user")
                b = json.dumps({"ok": ok, "msg": msg}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b); return
            if self.path in ("/pot/close", "/pot/keep"):
                res = app.pot.command(self.path)
                b = json.dumps(res).encode()
                self.send_response(200 if res.get("ok") else 400); self._cors(); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b); return
            if self.path == "/desk/settings":
                try:
                    res = desk_apply(app, body if isinstance(body, dict) else {})
                except Exception as e:  # noqa
                    res = {"ok": False, "msg": "failed: " + scrub(e, app.cfg)}
                b = json.dumps(res, default=str).encode()
                self.send_response(200 if res.get("ok") else 400); self._cors(); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b); return
            if self.path in ("/fno/select", "/fno/start", "/fno/stop", "/fno/auto"):
                try:
                    res = app.fno.command(self.path, body)
                except Exception as e:  # noqa
                    res = {"ok": False, "msg": "failed: " + scrub(e, app.cfg)}
                b = json.dumps(res, default=str).encode()
                self.send_response(200 if res.get("ok") else 400); self._cors(); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b); return
            if self.path == "/paper/reset":
                ok = isinstance(body, dict) and str(body.get("confirm") or "").strip().upper() == PAPER_RESET_PHRASE
                try:
                    res = reset_paper(app) if ok else {"ok": False, "msg": f"type {PAPER_RESET_PHRASE} to confirm"}
                except Exception as e:  # noqa
                    res = {"ok": False, "msg": "reset failed: " + scrub(e, app.cfg)}
                b = json.dumps(res).encode()
                self.send_response(200 if res.get("ok") else 400); self._cors(); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b); return
            if self.path == "/resume" and tf is not None and tf.enabled() and os.path.exists(KILL_FILE):
                ok, msg = tf.check(body.get("code"), "resume")
                if not ok:
                    b = json.dumps({"ok": False, "need_code": True, "msg": msg}).encode()
                    self.send_response(401); self._cors(); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b); return
            if self.path == "/live/revoke":
                seg = (body.get("segment") if isinstance(body, dict) else None) or None
                app.safety.auth.revoke(seg, "revoked from the screen")
                app.journal.add("LIVE_REVOKED", f"REAL {seg or 'EQUITY and OPTIONS'} trading revoked by you - no new real orders", mode="LIVE", source="user")
            elif self.path == "/kill":
                open(KILL_FILE, "w").write(now().isoformat()); app.trader.log("kill", "KILL SWITCH ON - no new orders")
                kill_actions(app)
            elif self.path == "/pause":
                open(pause_file, "w").write(now().isoformat()); app.journal.add("ALGO_PAUSED", "algorithm PAUSED by you - no new entries; open positions still managed", source="user")
            elif self.path == "/unpause":
                if os.path.exists(pause_file):
                    os.remove(pause_file)
                app.journal.add("ALGO_RESUMED", "algorithm RESUMED by you", source="user")
            elif self.path == "/paper/close_all":
                n = app.trader.close_all_paper() + (app.chain_tr.close_all() if getattr(app, "chain_tr", None) else 0)
                app.journal.add("MANUAL_EXIT", f"you closed all PAPER positions ({n})", source="user")
            elif self.path == "/orders/cancel_all":
                n = 0
                for r in load_real():
                    if r.get("order_id") and r.get("status") not in FINAL and app.feed and hasattr(app.feed, "cancel_order"):
                        try:
                            n += bool(app.feed.cancel_order(r["order_id"]))
                        except Exception as e:  # noqa
                            app.journal.add("BROKER_ERROR", f"cancel {r['order_id']} failed: {scrub(e, app.cfg)}", mode="LIVE", source="broker")
                app.journal.add("ORDERS_CANCEL_REQUESTED", f"cancel requested for {n} pending REAL order(s)", mode="LIVE", source="user")
            elif self.path == "/shoonya/code" and app.sh_auth:
                n = int(self.headers.get("Content-Length") or 0)
                ok, msg = app.shoonya_code(self.rfile.read(min(n, 4000)).decode("utf-8", "ignore"))
                b = json.dumps({"ok": ok, "msg": msg}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b); return
            elif self.path == "/quit":                      # a newer copy is starting: hand over (local screen only)
                app.trader.log("start", "a new copy of 16VITAWS LIVE is starting - this one closes")
                self.send_response(204); self.end_headers()
                threading.Thread(target=lambda: (time.sleep(0.5), os._exit(0)), daemon=True).start(); return
            elif self.path == "/resume":
                if os.path.exists(KILL_FILE):
                    os.remove(KILL_FILE)
                app.trader.log("kill", "kill switch off")
            self.send_response(204); self._cors(); self.end_headers()
    return H


# ------------------------------------------------------------------ opening low-volume strategy (5-minute candles, PAPER only)
NIFTY50 = ("ADANIENT,ADANIPORTS,APOLLOHOSP,ASIANPAINT,AXISBANK,BAJAJ-AUTO,BAJFINANCE,BAJAJFINSV,BEL,BHARTIARTL,CIPLA,COALINDIA,DRREDDY,EICHERMOT,"
           "ETERNAL,GRASIM,HCLTECH,HDFCBANK,HDFCLIFE,HEROMOTOCO,HINDALCO,HINDUNILVR,ICICIBANK,INDIGO,INFY,ITC,JIOFIN,JSWSTEEL,KOTAKBANK,LT,M&M,MARUTI,"
           "NESTLEIND,NTPC,ONGC,POWERGRID,RELIANCE,SBILIFE,SBIN,SHRIRAMFIN,SUNPHARMA,TATACONSUMER,TATAMOTORS,TATASTEEL,TCS,TECHM,TITAN,TRENT,ULTRACEMCO,WIPRO")
LV_DEFAULTS = {"LV_RR": "2", "LV_VOL_MULT": "1.0", "LV_MAX_RISK_PCT": "1.5", "LV_CUTOFF": "11:00", "LV_CAPITAL": "15000", "LV_RISK_PCT": "1.0",
               "LV_VOL_BASE": "avg3", "LV_MAX_TRADES": "5", "LV_MAX_POS": "3", "LV_MKT_PCT": "0.15", "LV_SQUAREOFF": "15:15", "LV_SLIP_BPS": "5", "LV_MAX_CHASE_R": "0.25"}


def lv_primary(cfg):
    """The 5-minute low-volume breakout is the DEFAULT intraday strategy. INTRADAY_PRIMARY=OFF in settings turns the priority off."""
    return str((cfg or {}).get("INTRADAY_PRIMARY") or "LOWVOL").upper() != "OFF"


def lv_num(cfg, k):
    try:
        return float((cfg or {}).get(k) or LV_DEFAULTS[k])
    except ValueError:
        return float(LV_DEFAULTS[k])


def lv_hm(cfg, k):
    h, m = ((cfg or {}).get(k) or LV_DEFAULTS[k]).split(":")
    return int(h) * 60 + int(m)


def lv_agg5(bars):
    """1-minute bars [ts, o, h, l, c, v|None] -> 5-minute candles aligned to the exchange clock (IST is a whole number of 5-minute steps from UTC).
    A candle whose volume is unknown for any minute is flagged vmiss and is never used as a reference or confirmation candle."""
    out = {}
    for ts, o, h, l, c, v in sorted(bars):
        k = int(ts // 300 * 300)
        x = out.get(k)
        if x is None:
            out[k] = {"t": k, "o": o, "h": h, "l": l, "c": c, "v": v or 0, "n": 1, "vmiss": v is None}
        else:
            x["h"], x["l"], x["c"] = max(x["h"], h), min(x["l"], l), c
            x["v"] += v or 0
            x["n"] += 1
            x["vmiss"] = x["vmiss"] or v is None
    return [out[k] for k in sorted(out)]


def lv_merge_minutes(hist, live):
    """Exchange history (Shoonya TPSeries) wins for any minute it has; live tick-built bars fill the rest."""
    have = {int(c[0] // 60 * 60): c for c in hist}
    for c in live:
        have.setdefault(int(c[0] // 60 * 60), c)
    return [have[k] for k in sorted(have)]


class OpeningLowVol:
    """First three 5-minute candles (09:15-09:30, observation only) -> lowest-volume candle = reference.
    Later candle CLOSING beyond the reference high (bullish) / low (bearish) in the market's direction, with volume expansion,
    = entry. Stop = the reference candle's opposite extreme (wick included). Targets 1:2 / 1:3 / 1:4. New entries only until the cutoff.
    PAPER ONLY: this class has no connection to any broker order function. Every symbol always shows a status and a reason."""

    def __init__(self, cfg, book, charges, broker, app=None):
        self.cfg, self.book, self.charges, self.broker, self.app = cfg, book, charges, broker, app
        self.day = None
        self.sym = {}
        self.hist = {}
        self.hist_at = {}
        self.errors = collections.deque(maxlen=20)
        self.last_scan = None
        self.reset_day(now().date().isoformat())

    # ---- state
    def path(self):
        return os.path.join(HOME, f"lowvol_{self.day}.json")

    def reset_day(self, day):
        self.day = day
        cap = lv_num(self.cfg, "LV_CAPITAL")
        self.acct = {"start": cap, "cash": cap, "open": {}, "closed": [], "curve": [], "trades_today": 0}
        self.sym, self.hist, self.hist_at = {}, {}, {}
        try:
            s = json.load(open(self.path()))
            self.acct = s.get("acct") or self.acct
        except Exception:  # noqa
            pass

    def save(self):
        try:
            os.makedirs(HOME, exist_ok=True)
            json.dump({"acct": self.acct, "day": self.day}, open(self.path(), "w"), default=str)
        except OSError:
            pass

    # ---- candles
    def minute_bars(self, sym):
        live = self.book.candles(sym)
        return lv_merge_minutes(self.hist.get(sym) or [], live)

    def candles5(self, sym, day=None):
        d0 = dt.datetime.combine(dt.date.fromisoformat(day or self.day), dt.time(0, 0), IST).timestamp()
        return [c for c in lv_agg5(self.minute_bars(sym)) if d0 <= c["t"] < d0 + 86400]

    def backfill(self, syms):
        """Today's exchange 1-minute history (needed when the program or the login started after 09:15). Rate-limited, best effort."""
        app = self.app
        if not app or not getattr(app, "feed", None) or not hasattr(app.feed, "tpseries") or not app.sh_auth or not app.sh_auth.session:
            return 0
        n = 0
        st = dt.datetime.combine(now().date(), dt.time(9, 15), IST).timestamp()
        for s in syms:
            if time.time() - self.hist_at.get(s, 0) < 900 and s in self.hist:
                continue
            ins = instrument_of(app, s)
            if not ins:
                continue
            try:
                self.hist[s] = app.feed.tpseries(ins[0], ins[1], st, time.time())
                self.hist_at[s] = time.time()
                n += 1
            except Exception as e:  # noqa
                self.errors.append(f"{s}: history not available ({scrub(e, self.cfg)})"[:200])
                self.hist_at[s] = time.time()
            time.sleep(1.1)                                              # stay under Shoonya's documented rate limit
        return n

    # ---- decisions
    def market_dir(self):
        q = self.book.get("NIFTY")
        if not q.get("p") or not q.get("pc") or q.get("src") not in LIVE_SRC:
            return None, None
        chg = (q["p"] / q["pc"] - 1) * 100
        th = lv_num(self.cfg, "LV_MKT_PCT")
        return (1 if chg >= th else -1 if chg <= -th else 0), chg

    def levels(self, entry, stop, side):
        risk = abs(entry - stop)
        sgn = 1 if side == "CALL" else -1
        return {"entry": round(entry, 2), "stop": round(stop, 2), "risk": round(risk, 2), "t": {f"1:{m}": round(entry + sgn * risk * m, 2) for m in (2, 3, 4)}}

    def scan_symbol(self, sym, mdir, mchg, now_ts):
        day_open = dt.datetime.combine(dt.date.fromisoformat(self.day), dt.time(9, 15), IST).timestamp()
        cutoff = dt.datetime.combine(dt.date.fromisoformat(self.day), dt.time(0, 0), IST).timestamp() + lv_hm(self.cfg, "LV_CUTOFF") * 60
        S = self.sym.setdefault(sym, {"rejected": [], "setup": None, "taken": False})
        cs = [c for c in self.candles5(sym) if c["t"] + 300 <= now_ts]            # COMPLETED candles only
        S["candles_seen"] = len(cs)
        obs = [c for c in cs if day_open <= c["t"] < day_open + 900]
        if now_ts < day_open + 900:
            S.update(state="OBSERVING", reason=f"observation window 09:15-09:30: {len(obs)} of 3 candles complete; no trading before 09:30")
            return S
        if len(obs) < 3 or any(c["vmiss"] for c in obs):
            S.update(state="NO SETUP", reason=f"opening candles incomplete ({len(obs)} of 3, volume {'missing' if any(c['vmiss'] for c in obs) else 'ok'}) - history for 09:15-09:30 not available, so no reference candle", ref=None)
            return S
        ref = min(obs, key=lambda c: (c["v"], c["t"]))
        mean_v = sum(c["v"] for c in obs) / 3.0
        S["ref"] = {k: ref[k] for k in ("t", "o", "h", "l", "c", "v")}
        S["obs_mean_vol"] = round(mean_v)
        if ref["v"] <= 0:
            S.update(state="NO SETUP", reason="reference candle volume is zero/unavailable")
            return S
        if S.get("taken"):
            S.update(state="TRADED", reason="one trade per symbol per day - already taken")
            return S
        q = self.book.get(sym)
        nq = self.book.get("NIFTY")
        sch = (q["p"] / q["pc"] - 1) * 100 if q.get("p") and q.get("pc") else None
        after = [c for c in cs if c["t"] >= day_open + 900 and c["t"] < cutoff]
        mult = lv_num(self.cfg, "LV_VOL_MULT")
        base_v = ref["v"] if str(self.cfg.get("LV_VOL_BASE") or LV_DEFAULTS["LV_VOL_BASE"]).strip().lower() == "ref" else mean_v     # avg3 = average of the 3 opening candles, ref = the quiet reference candle
        rej = []
        found = None
        for c in after:
            up_close, dn_close = c["c"] > ref["h"], c["c"] < ref["l"]
            wick_up, wick_dn = c["h"] > ref["h"] and not up_close, c["l"] < ref["l"] and not dn_close
            hm = dt.datetime.fromtimestamp(c["t"], IST).strftime("%H:%M")
            if wick_up or wick_dn:
                rej.append(f"{hm}: false breakout - pierced the reference {'high' if wick_up else 'low'} but closed back inside")
                continue
            if not (up_close or dn_close):
                continue
            side = "CALL" if up_close else "PUT"
            if mdir in (None, 0):
                rej.append(f"{hm}: {side} breakout ignored - market direction {'unknown' if mdir is None else 'neutral'} (no forced trade)")
                continue
            if (side == "CALL") != (mdir == 1):
                rej.append(f"{hm}: {side} breakout is against the market direction ({'bullish' if mdir == 1 else 'bearish'}) - rejected")
                continue
            if (side == "CALL" and c["c"] <= c["o"]) or (side == "PUT" and c["c"] >= c["o"]):
                rej.append(f"{hm}: breakout candle colour does not agree with the direction - rejected")
                continue
            if c["vmiss"] or c["v"] < mult * base_v:
                rej.append(f"{hm}: weak volume confirmation ({c['v']:,} vs needed {mult * base_v:,.0f}) - rejected")
                continue
            if sch is not None and mchg is not None and ((side == "CALL" and sch <= mchg) or (side == "PUT" and sch >= mchg)):
                rej.append(f"{hm}: stock is not stronger/weaker than NIFTY ({sch:+.2f}% vs {mchg:+.2f}%) - rejected")
                continue
            found = (side, c)
            break
        S["rejected"] = rej[-6:]
        if not found:
            if now_ts >= cutoff:
                S.update(state="NO SETUP", reason=f"no valid breakout before the {self.cfg.get('LV_CUTOFF') or LV_DEFAULTS['LV_CUTOFF']} cutoff" + (f" ({len(rej)} candidate(s) rejected)" if rej else ""))
            else:
                S.update(state="WATCHING", reason=f"reference candle {dt.datetime.fromtimestamp(ref['t'], IST).strftime('%H:%M')} (volume {ref['v']:,}); waiting for a closed candle beyond {ref['h']:.2f} / {ref['l']:.2f} with volume >= {mult * base_v:,.0f}")
            return S
        side, c = found
        stop = ref["l"] if side == "CALL" else ref["h"]
        px = q.get("ask") if side == "CALL" else q.get("bid")
        px = px or q.get("p")
        if not px:
            S.update(state="WAITING", reason="breakout confirmed but no live price")
            return S
        lv = self.levels(px, stop, side)
        risk_pct = lv["risk"] / px * 100 if px else 99
        if (side == "CALL" and px <= stop) or (side == "PUT" and px >= stop) or lv["risk"] <= 0:
            S.update(state="REJECTED", reason="price already beyond the stop - setup invalid")
            return S
        if risk_pct > lv_num(self.cfg, "LV_MAX_RISK_PCT"):
            S.update(state="REJECTED", reason=f"poor risk-reward: stop is {risk_pct:.2f}% away (max {lv_num(self.cfg, 'LV_MAX_RISK_PCT')}%)")
            return S
        if abs(px - c["c"]) > lv_num(self.cfg, "LV_MAX_CHASE_R") * lv["risk"]:
            S.update(state="MISSED", reason=f"price moved {abs(px - c['c']):.2f} from the confirmation close (> {lv_num(self.cfg, 'LV_MAX_CHASE_R')}R) - not chasing")
            return S
        S["setup"] = {"side": side, "confirm_t": c["t"], "confirm_vol": c["v"], **lv}
        S.update(state="SETUP", reason=f"{side} setup confirmed: closed {c['c']:.2f} beyond the reference candle with volume {c['v']:,}")
        return S

    def live_ok(self, sym):
        q = self.book.get(sym)
        return bool(q.get("recv")) and q.get("src") in LIVE_SRC and (time.time() - q["recv"]) <= float(cfgv(self.cfg, "ENTRY_MAX_AGE_MS")) / 1000.0

    def cost(self, side, px, qty):
        try:
            t = side_costs(self.charges, self.broker, "EQ_INTRADAY", side, px, qty).get("total")
        except Exception:  # noqa
            t = None
        return round(float(t), 2) if t is not None else round(px * qty * float(cfgv(self.cfg, "PAPER_COST_PCT")) / 100.0, 2)

    def enter(self, sym, S):
        if fno_merged(self.app):
            S.update(state="REJECTED", reason="merged: the F&O desk runs this same 5-minute rule on the automatically chosen F&O stocks")
            return
        st = S["setup"]
        slip = lv_num(self.cfg, "LV_SLIP_BPS") / 10000.0
        long_ = st["side"] == "CALL"
        px = st["entry"] * (1 + slip if long_ else 1 - slip)
        risk = abs(px - st["stop"])
        qty = int(self.acct["start"] * lv_num(self.cfg, "LV_RISK_PCT") / 100.0 // risk) if risk > 0 else 0
        qty = min(qty, int(self.acct["cash"] * 0.95 // px)) if long_ else qty
        pot = pot_of(self)
        if pot is not None and pot.on():
            g = pot.gate("lowvol", sym, "LONG" if long_ else "SHORT")
            if g:
                S.update(state="REJECTED", reason=g); return
            q0, qty = qty, pot.fit_qty(px, qty)
            if q0 >= 1 and qty < 1:
                S.update(state="REJECTED", reason=f"no free money in the Rs {pot.capital():,.0f} pot (Rs {pot.room():,.0f} free)"); return
        if qty < 1:
            S.update(state="REJECTED", reason="position size is 0 at the allowed risk")
            return
        rr = lv_num(self.cfg, "LV_RR")
        tgt = px + (risk * rr if long_ else -risk * rr)
        fee = self.cost("BUY" if long_ else "SELL", px, qty)
        self.acct["cash"] += (-px * qty if long_ else px * qty) - fee
        self.acct["open"][sym] = {"sym": sym, "side": st["side"], "dir": "LONG" if long_ else "SHORT", "qty": qty, "entry": round(px, 2), "stop": st["stop"], "target": round(tgt, 2),
                                  "targets": st["t"], "rr": rr, "risk_amount": round(risk * qty, 2), "reward_amount": round(risk * rr * qty, 2), "entry_fee": fee,
                                  "risk_ps": round(risk, 4), "trail": 0, "max_r": 0.0,
                                  "opened": now().isoformat(timespec="seconds"), "reason": S["reason"]}
        self.acct["trades_today"] += 1
        S["taken"] = True
        S.update(state="IN TRADE", reason=f"paper {'long' if long_ else 'short'} {qty} @ {px:.2f}, stop {st['stop']:.2f}, target {tgt:.2f}")
        self.save()

    def ratchet(self, o, p, long_):
        """Profit ladder. Once the trade is 2R in profit (R = the distance from entry to the first stop) the stop jumps to just under the 2R level; at 3R it jumps to just under 3R,
        and so on for as long as the price keeps climbing. The stop only ever moves in the trade's favour. All numbers come from the desk settings."""
        rps = float(o.get("risk_ps") or 0)
        if rps <= 0:
            return
        r = ((p - o["entry"]) if long_ else (o["entry"] - p)) / rps
        if r > float(o.get("max_r") or 0):
            o["max_r"] = round(r, 3)
        start, step, buf = fno_num(self.cfg, "FNO_TRAIL_START"), max(0.1, fno_num(self.cfg, "FNO_TRAIL_STEP")), fno_num(self.cfg, "FNO_TRAIL_BUFFER")
        if float(o.get("max_r") or 0) < start:
            return
        lvl = start + math.floor((o["max_r"] - start) / step + 1e-9) * step
        lock = round(lvl - buf, 3)
        if o.get("locked_r") is not None and lock <= float(o["locked_r"]):
            return
        ns = round(o["entry"] + (lock if long_ else -lock) * rps, 2)
        if (long_ and ns > o["stop"]) or ((not long_) and ns < o["stop"]):
            o["stop"], o["locked_r"] = ns, lock
            o["target"] = round(o["entry"] + (lvl + step if long_ else -(lvl + step)) * rps, 2)
            o.setdefault("trail_log", []).append(f"{now().strftime('%H:%M:%S')} reached {o['max_r']:.2f}R - stop moved to {ns:.2f} (locks {lock:.2f}R)")
            self.save()

    def manage(self, sym, p, ts_exit=False):
        o = self.acct["open"].get(sym)
        if not o or not p:
            return
        long_ = o["dir"] == "LONG"
        hit = None
        if o.get("trail"):
            self.ratchet(o, p, long_)
        if (long_ and p <= o["stop"]) or (not long_ and p >= o["stop"]):
            hit, px = ("TRAIL" if o.get("locked_r") is not None else "STOP"), min(p, o["stop"]) if long_ else max(p, o["stop"])
        elif (not o.get("trail")) and ((long_ and p >= o["target"]) or (not long_ and p <= o["target"])):
            hit, px = "TARGET", o["target"]
        elif ts_exit:
            hit, px = "SQUARE-OFF", p
        if not hit:
            return
        slip = lv_num(self.cfg, "LV_SLIP_BPS") / 10000.0
        px = px * (1 - slip if long_ else 1 + slip)
        fee = self.cost("SELL" if long_ else "BUY", px, o["qty"])
        gross = (px - o["entry"]) * o["qty"] * (1 if long_ else -1)
        net = gross - fee - o["entry_fee"]
        self.acct["cash"] += (px * o["qty"] if long_ else -px * o["qty"]) - fee
        eq = self.acct["cash"] + sum((x["entry"] * x["qty"] if x["dir"] == "LONG" else -x["entry"] * x["qty"]) for k, x in self.acct["open"].items() if k != sym)
        self.acct["closed"].append({**{k: o[k] for k in ("sym", "side", "dir", "qty", "entry", "stop", "target", "risk_amount", "opened")}, "exit": round(px, 2), "exit_reason": hit,
                                    "max_r": o.get("max_r"), "locked_r": o.get("locked_r"), "closed": now().isoformat(timespec="seconds"), "gross": round(gross, 2), "charges": round(fee + o["entry_fee"], 2), "net": round(net, 2)})
        del self.acct["open"][sym]
        self.acct["curve"].append(round(self.acct["start"] + sum(t["net"] for t in self.acct["closed"]), 2))
        self.sym.get(sym, {})["state"] = "CLOSED"
        self.sym.get(sym, {})["reason"] = f"{hit} {net:+,.2f} net"
        self.save()

    def step(self, market="OPEN"):
        """Called a few times a second from the main loop. Cheap when nothing changed (candles are rebuilt at most every 2 s)."""
        t = now()
        if t.date().isoformat() != self.day:
            self.reset_day(t.date().isoformat())
        ts = time.time()
        if market != "OPEN" or t.weekday() >= 5:
            self.last_scan = {"at": t.strftime("%H:%M:%S"), "note": f"market {market} - strategy idle"}
            return
        mins = t.hour * 60 + t.minute
        for sym in list(self.acct["open"]):                            # exits are checked on every pass
            q = self.book.get(sym)
            if q.get("p") and q.get("src") in LIVE_SRC:
                self.manage(sym, q["p"], ts_exit=mins >= lv_hm(self.cfg, "LV_SQUAREOFF"))
        if ts - getattr(self, "_last", 0) < 2:
            return
        self._last = ts
        mdir, mchg = self.market_dir()
        self.mdir, self.mchg = mdir, mchg
        syms = [s for s in self.book.snapshot() if s not in INDEX_NAMES and not s.startswith("OPT ")]
        n = 0
        for sym in syms:
            try:
                S = self.scan_symbol(sym, mdir, mchg, ts)
                n += 1
                if S.get("state") == "SETUP" and sym not in self.acct["open"]:
                    if self.acct["trades_today"] >= lv_num(self.cfg, "LV_MAX_TRADES"):
                        S.update(state="REJECTED", reason="max trades per day reached")
                    elif len(self.acct["open"]) >= lv_num(self.cfg, "LV_MAX_POS"):
                        S.update(state="REJECTED", reason="max open positions reached")
                    elif mins >= lv_hm(self.cfg, "LV_CUTOFF"):
                        S.update(state="REJECTED", reason="after the entry cutoff")
                    elif not self.live_ok(sym):
                        S.update(state="WAITING", reason="setup valid but the price is not live/fresh - entry refused")
                    else:
                        self.enter(sym, S)
            except Exception as e:  # noqa
                self.errors.append(f"{sym}: {e}"[:200])
        self.last_scan = {"at": t.strftime("%H:%M:%S"), "scanned": n, "market_dir": mdir, "nifty_chg": round(mchg, 3) if mchg is not None else None}

    def priority_for(self, sym):
        """Reason the other (daily-signal) algorithm must wait on this symbol, or None. Applies only while this strategy still has work to do on it."""
        if not lv_primary(self.cfg):
            return None
        t = now()
        if t.date().isoformat() != self.day or t.weekday() >= 5 or t.hour * 60 + t.minute >= lv_hm(self.cfg, "LV_SQUAREOFF"):
            return None
        if sym in self.acct["open"]:
            return "5-minute low-volume breakout holds an open paper position here - it has priority for intraday trades"
        if (self.sym.get(sym) or {}).get("state") in ("SETUP", "IN TRADE"):
            return "5-minute low-volume breakout has a valid setup on this stock - it is the default intraday strategy and goes first"
        return None

    # ---- numbers for the screens
    def stats(self):
        T = self.acct["closed"]
        w = [x for x in T if x["net"] > 0]
        l = [x for x in T if x["net"] <= 0]
        gp, gl = sum(x["gross"] for x in T if x["gross"] > 0), sum(x["gross"] for x in T if x["gross"] <= 0)
        eq = [self.acct["start"]] + self.acct["curve"]
        pk, dd = eq[0], 0.0
        for v in eq:
            pk = max(pk, v)
            dd = min(dd, (v - pk) / pk * 100 if pk else 0)
        def side(s):
            ts = [x for x in T if x["side"] == s]
            return {"trades": len(ts), "net": round(sum(x["net"] for x in ts), 2), "wins": sum(1 for x in ts if x["net"] > 0)}
        unreal = 0.0
        for k, o in self.acct["open"].items():
            p = self.book.get(k).get("p")
            if p:
                unreal += (p - o["entry"]) * o["qty"] * (1 if o["dir"] == "LONG" else -1)
        return {"trades": len(T), "wins": len(w), "losses": len(l), "win_rate": round(len(w) / len(T) * 100, 1) if T else None,
                "gross_profit": round(gp, 2), "gross_loss": round(gl, 2), "charges": round(sum(x["charges"] for x in T), 2),
                "net": round(sum(x["net"] for x in T), 2), "unrealised": round(unreal, 2), "max_drawdown_pct": round(dd, 2),
                "avg_rr": round(sum(x["net"] / x["risk_amount"] for x in T if x["risk_amount"]) / len([x for x in T if x["risk_amount"]]), 2) if any(x["risk_amount"] for x in T) else None,
                "bullish": side("CALL"), "bearish": side("PUT"), "equity": round(self.acct["start"] + sum(x["net"] for x in T) + unreal, 2)}

    def view(self):
        t = now()
        rows = []
        for sym, S in sorted(self.sym.items()):
            rows.append({"sym": sym, "state": S.get("state"), "reason": S.get("reason"), "ref": S.get("ref"), "rejected": S.get("rejected"), "setup": S.get("setup"), "candles": S.get("candles_seen")})
        return {"strategy": "Opening low-volume 5-minute breakout", "mode": "PAPER", "default_intraday": lv_primary(self.cfg), "auto_paper": True, "day": self.day, "market_dir": getattr(self, "mdir", None), "nifty_chg": getattr(self, "mchg", None),
                "last_scan": self.last_scan, "next_scan": "every 2 s while NSE is open (09:30-11:00 for new entries)", "symbols": rows[:120],
                "positions": list(self.acct["open"].values()), "trades": self.acct["closed"][-60:], "stats": self.stats(), "errors": list(self.errors)[-5:],
                "settings": {k: (self.cfg.get(k) or v) for k, v in LV_DEFAULTS.items()},
                "history_symbols": len(self.hist), "universe": len(rows),
                "note": "Paper equity trades (long for bullish, short for bearish). Option-contract selection is not part of this module."}


# ------------------------------------------------------------------ Binance link (READ-ONLY key stored on this laptop; no order function exists)
BN_HOSTS = ("https://api.binance.com", "https://data-api.binance.vision")
BN_FORM = """<html><body style='font:17px system-ui;background:#0B1220;color:#E8EEF8;padding:32px;max-width:640px'>
<h2>Connect Binance (read-only)</h2>
<p>Create the key on Binance: <b>Profile &rarr; API Management &rarr; Create API &rarr; System generated</b>. Tick <b>Enable Reading ONLY</b>.
<b>Do not tick Trading or Withdrawals.</b> If you can, restrict the key to this laptop's IP. The key stays on this laptop; it is never sent to GitHub or to this website.</p>
<p>API key<br><input id=k style='width:100%;padding:8px' autocomplete=off></p>
<p>Secret<br><input id=s type=password style='width:100%;padding:8px' autocomplete=off></p>
<button id=b style='padding:10px 18px'>Check &amp; save</button> <button id=d style='padding:10px 18px'>Disconnect</button>
<pre id=m style='white-space:pre-wrap'></pre>
<script>const P=(p,b)=>fetch(p,{method:'POST',headers:{'X-Vision':'1','Content-Type':'application/json'},body:JSON.stringify(b||{})}).then(r=>r.json());
document.getElementById('b').onclick=async()=>{const m=document.getElementById('m');m.textContent='checking with Binance...';const r=await P('/binance/connect',{key:document.getElementById('k').value.trim(),secret:document.getElementById('s').value.trim()});document.getElementById('s').value='';m.textContent=r.msg};
document.getElementById('d').onclick=async()=>{const r=await P('/binance/disconnect');document.getElementById('m').textContent=r.msg};</script></body></html>"""


class BinanceLink:
    """Stores a Binance API key pair in HOME/binance.json (this laptop only) after proving it is READ-ONLY. It reads balances and prices.
    There is deliberately no order, transfer or withdrawal call anywhere in this class; live Binance trading stays unavailable."""

    def __init__(self, session=None):
        self.path = os.path.join(HOME, "binance.json")
        if session is None:
            import requests as session
        self.req = session
        self.info = {}
        try:
            self.cred = json.load(open(self.path))
        except Exception:  # noqa
            self.cred = {}

    def _signed(self, host, path, params=None):
        q = dict(params or {}, timestamp=int(time.time() * 1000), recvWindow=10000)
        qs = urllib.parse.urlencode(q)
        sig = hmac.new(self.cred["secret"].encode(), qs.encode(), hashlib.sha256).hexdigest()
        return self.req.get(f"{host}{path}?{qs}&signature={sig}", headers={"X-MBX-APIKEY": self.cred["key"]}, timeout=15)

    def connect(self, key, secret):
        if not key or not secret or len(key) < 20 or len(secret) < 20:
            return {"ok": False, "msg": "Paste both the API key and the secret."}
        old = self.cred
        self.cred = {"key": key, "secret": secret}
        try:
            r = self._signed(BN_HOSTS[0], "/sapi/v1/account/apiRestrictions")
            j = r.json()
        except Exception as e:  # noqa
            self.cred = old
            return {"ok": False, "msg": f"Could not reach Binance ({type(e).__name__}). It may be blocked on this network - nothing was saved."}
        if r.status_code != 200 or "enableReading" not in j:
            self.cred = old
            return {"ok": False, "msg": f"Binance refused the key: {str(j.get('msg') or r.status_code)[:140]} - nothing was saved."}
        if j.get("enableWithdrawals") or j.get("enableInternalTransfer") or j.get("permitsUniversalTransfer"):
            self.cred = old
            return {"ok": False, "msg": "This key can WITHDRAW or TRANSFER money. For your safety it was NOT saved. Edit the key on Binance to 'Enable Reading' only (no withdrawals, no transfers) and try again."}
        if j.get("enableSpotAndMarginTrading") or j.get("enableFutures") or j.get("enableMargin"):
            self.cred = old
            return {"ok": False, "msg": "This key can TRADE. Trading stays locked in this system, so it was NOT saved. Use a key with 'Enable Reading' only."}
        if not j.get("enableReading"):
            self.cred = old
            return {"ok": False, "msg": "The key has no read permission - nothing was saved."}
        os.makedirs(HOME, exist_ok=True)
        json.dump({"key": key, "secret": secret, "saved": now().isoformat(timespec="seconds"), "ip_restricted": bool(j.get("ipRestrict"))}, open(self.path, "w"))
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        self.cred = json.load(open(self.path))
        return {"ok": True, "msg": "Connected: read-only key verified and saved on this laptop." + ("" if j.get("ipRestrict") else " Tip: restrict the key to your IP on Binance.")}

    def disconnect(self):
        self.cred, self.info = {}, {}
        try:
            os.remove(self.path)
        except OSError:
            pass
        return {"ok": True, "msg": "Binance key removed from this laptop."}

    def balances(self):
        if not self.cred.get("key"):
            return None
        try:
            r = self._signed(BN_HOSTS[0], "/api/v3/account")
            j = r.json()
            if r.status_code != 200:
                return {"error": str(j.get("msg") or r.status_code)[:120]}
            bal = [{"asset": b["asset"], "free": float(b["free"]), "locked": float(b["locked"])} for b in j.get("balances", []) if float(b["free"]) + float(b["locked"]) > 0]
            return {"assets": bal[:30], "at": now().strftime("%H:%M:%S")}
        except Exception as e:  # noqa
            return {"error": f"{type(e).__name__}"}

    def status(self):
        k = self.cred.get("key")
        if not k:
            return {"connected": False, "mode": "NOT CONNECTED", "note": "Open the laptop screen /binance to connect a read-only key."}
        if time.time() - self.info.get("t", 0) > 60:
            self.info = {"t": time.time(), "bal": self.balances()}
        return {"connected": True, "key": k[:4] + "…" + k[-4:], "saved": self.cred.get("saved"), "permissions": "READ-ONLY (verified when saved)", "trading": "LOCKED - no Binance order function exists",
                "balances": self.info.get("bal")}


# ------------------------------------------------------------------ app
# ------------------------------------------------------------------ Fibonacci swing strategy (PAPER only, NSE stocks, intraday candles)
# Pure functions first (every rule is unit-tested), then the paper account that runs them on the live Shoonya candles.
# Rules follow the 16VITAWS Fibonacci master spec: confirmed (non-repainting) 10/10 pivots, swing >= 1.5 ATR, EMA200 trend, ADX >= 22,
# golden zone 0.50-0.618 touched within 5 completed candles, strong confirmation candle, RSI band, volume > SMA20, one entry per swing,
# SL = 0.786 -/+ 0.5 ATR, TP1 = fib 0 (half off, stop to entry), TP2 = fib -0.272.  Added: a TRAP filter (false breakouts / exhaustion wicks that
# stop-hunt retail traders), a hard cap on the stop distance, and risk that shrinks by itself after losses.
FS_DEFAULTS = {"FS_SYMBOLS": "RELIANCE,HDFCBANK,ICICIBANK,INFY,TCS,SBIN,AXISBANK,ITC,LT,BHARTIARTL", "FS_TF": "15", "FS_CAPITAL": "15000",
               "FS_RISK_PCT": "0.5", "FS_PIVOT": "10", "FS_ATR": "14", "FS_MIN_SWING_ATR": "1.5", "FS_EMA": "200", "FS_ADX": "14", "FS_MIN_ADX": "22",
               "FS_RSI": "14", "FS_LOOKBACK": "5", "FS_MAX_TRADES": "3", "FS_MAX_POS": "2", "FS_MAX_DAILY_LOSS_PCT": "1.5", "FS_MAX_STOP_PCT": "1.2",
               "FS_MIN_RR": "1.0", "FS_SLIP_BPS": "5", "FS_ENTRY_FROM": "09:30", "FS_ENTRY_TO": "14:45", "FS_SQUAREOFF": "15:15", "FS_HIST_DAYS": "16",
               "FS_TRAP": "ON", "FS_ENABLED": "ON"}


def fs_num(cfg, k):
    try:
        return float((cfg or {}).get(k) or FS_DEFAULTS[k])
    except ValueError:
        return float(FS_DEFAULTS[k])


def fs_hm(cfg, k):
    h, m = str((cfg or {}).get(k) or FS_DEFAULTS[k]).split(":")
    return int(h) * 60 + int(m)


def fs_ema(vals, n):
    out, k, e = [], 2.0 / (n + 1), None
    for v in vals:
        e = v if e is None else e + k * (v - e)
        out.append(e)
    return out


def fs_atr(bars, n=14):
    """Wilder ATR. None until n true ranges exist."""
    out, prev_c, a, trs = [], None, None, []
    for b in bars:
        tr = b["h"] - b["l"] if prev_c is None else max(b["h"] - b["l"], abs(b["h"] - prev_c), abs(b["l"] - prev_c))
        prev_c = b["c"]
        if a is None:
            trs.append(tr)
            if len(trs) == n:
                a = sum(trs) / n
        else:
            a = (a * (n - 1) + tr) / n
        out.append(a)
    return out


def fs_rsi(closes, n=14):
    out, ag, al = [None] * len(closes), None, None
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        g, l = max(d, 0.0), max(-d, 0.0)
        if ag is None:
            gains.append(g); losses.append(l)
            if len(gains) == n:
                ag, al = sum(gains) / n, sum(losses) / n
        else:
            ag, al = (ag * (n - 1) + g) / n, (al * (n - 1) + l) / n
        if ag is not None:
            out[i] = 100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al)
    return out


def fs_adx(bars, n=14):
    """Wilder ADX. None until 2n bars exist."""
    L = len(bars)
    out = [None] * L
    if L < 2 * n:
        return out
    tr, pdm, mdm = [], [], []
    for i in range(1, L):
        up, dn = bars[i]["h"] - bars[i - 1]["h"], bars[i - 1]["l"] - bars[i]["l"]
        pdm.append(up if up > dn and up > 0 else 0.0)
        mdm.append(dn if dn > up and dn > 0 else 0.0)
        c = bars[i - 1]["c"]
        tr.append(max(bars[i]["h"] - bars[i]["l"], abs(bars[i]["h"] - c), abs(bars[i]["l"] - c)))
    st, sp, sm = sum(tr[:n]), sum(pdm[:n]), sum(mdm[:n])
    dxs = []
    for j in range(n - 1, len(tr)):
        if j > n - 1:
            st, sp, sm = st - st / n + tr[j], sp - sp / n + pdm[j], sm - sm / n + mdm[j]
        pdi, mdi = (100 * sp / st if st else 0.0), (100 * sm / st if st else 0.0)
        dxs.append((j + 1, 100 * abs(pdi - mdi) / (pdi + mdi) if (pdi + mdi) else 0.0))
    a = sum(d for _, d in dxs[:n]) / n if len(dxs) >= n else None
    if a is None:
        return out
    out[dxs[n - 1][0]] = a
    for k in range(n, len(dxs)):
        a = (a * (n - 1) + dxs[k][1]) / n
        out[dxs[k][0]] = a
    return out


def fs_pivots(bars, left=10, right=10):
    """Swing highs/lows. A pivot at bar i is only KNOWN once bar i+right has closed (conf = i+right): nothing here looks at a bar that does not exist yet,
    so the pivots found on bars[:k+1] are exactly the pivots of the full list whose conf <= k (no repainting)."""
    out = []
    for i in range(left, len(bars) - right):
        h, l = bars[i]["h"], bars[i]["l"]
        if all(h > bars[j]["h"] for j in range(i - left, i)) and all(h > bars[j]["h"] for j in range(i + 1, i + right + 1)):
            out.append({"i": i, "p": h, "t": "H", "conf": i + right, "ts": bars[i]["t"]})
        if all(l < bars[j]["l"] for j in range(i - left, i)) and all(l < bars[j]["l"] for j in range(i + 1, i + right + 1)):
            out.append({"i": i, "p": l, "t": "L", "conf": i + right, "ts": bars[i]["t"]})
    return sorted(out, key=lambda x: (x["i"], x["t"]))


def fs_levels(p1, p2):
    """Fibonacci levels for the swing p1 -> p2 (p2 is the later, confirmed pivot). Level 0.000 is the swing END, 1.000 the swing START."""
    up = p2["t"] == "H"
    hi, lo = (p2["p"], p1["p"]) if up else (p1["p"], p2["p"])
    rg = hi - lo
    at = (lambda r: hi - r * rg) if up else (lambda r: lo + r * rg)
    return {"dir": "LONG" if up else "SHORT", "hi": hi, "lo": lo, "range": rg, "l0": at(0.0), "l50": at(0.5), "l618": at(0.618), "l786": at(0.786), "l1": at(1.0),
            "ext": at(-0.272), "zone": (min(at(0.5), at(0.618)), max(at(0.5), at(0.618)))}


def fs_trap(bars, t, side, vol_sma=None):
    """Retail-trap check on completed candles only. Returns {"blocked": bool, "reasons": [...], "tags": [...]}.
    BULL/BEAR TRAP: price broke the prior 20-bar high/low in the last 6 bars and then closed back inside within 3 bars (the breakout trapped breakout buyers/sellers).
    EXHAUSTION WICK: one of the last 2 candles has a rejection wick >= 60% of its range on >= 2x average volume (big players distributing into the move).
    SWEEP-RECLAIM (a plus, never a block): a wick took out a recent extreme and the candle closed back - the stop-hunt is done, the move is often genuine."""
    reasons, tags = [], []
    long_ = side == "LONG"
    for k in range(max(21, t - 5), t + 1):
        prior = bars[k - 20:k]
        if len(prior) < 20:
            continue
        ref = max(b["h"] for b in prior) if long_ else min(b["l"] for b in prior)
        broke = bars[k]["h"] > ref if long_ else bars[k]["l"] < ref
        if broke:
            nxt = bars[k + 1:min(k + 4, t + 1)]
            if any((b["c"] < ref) if long_ else (b["c"] > ref) for b in nxt):
                reasons.append(f"{'bull' if long_ else 'bear'} trap: the break of {ref:.2f} failed and price closed back inside")
                break
    avg_v = vol_sma
    if avg_v:
        for k in (t - 1, t):
            b = bars[k]
            rg = b["h"] - b["l"]
            if rg <= 0:
                continue
            wick = (b["h"] - max(b["o"], b["c"])) if long_ else (min(b["o"], b["c"]) - b["l"])
            if wick / rg >= 0.6 and b["v"] >= 2 * avg_v:
                reasons.append(f"exhaustion wick on heavy volume ({b['v'] / avg_v:.1f}x average): the other side rejected this price")
                break
    lows = [b["l"] for b in bars[max(0, t - 25):t - 4]]
    highs = [b["h"] for b in bars[max(0, t - 25):t - 4]]
    if lows and highs:
        for b in bars[t - 4:t + 1]:
            if long_ and b["l"] < min(lows) and b["c"] > min(lows):
                tags.append("stop-hunt below the recent low was reclaimed"); break
            if (not long_) and b["h"] > max(highs) and b["c"] < max(highs):
                tags.append("stop-hunt above the recent high was rejected"); break
    return {"blocked": bool(reasons), "reasons": reasons, "tags": tags}


def fs_eval(bars, P, used=None, sym="", tf=15, ind=None, piv_all=None):
    """Decide on the LAST completed candle only (index t = len(bars)-1). Returns a dict that always says why:
    state NO DATA / NO SWING / WAITING / REJECTED / SIGNAL, reason, the swing, the levels and every indicator value."""
    used = used if used is not None else {}
    t = len(bars) - 1
    need = int(P["ema"]) + 5
    if t + 1 < need:
        return {"state": "NO DATA", "reason": f"needs {need} completed candles for EMA{int(P['ema'])}, has {t + 1}"}
    cl = [b["c"] for b in bars]
    ema = ind["ema"] if ind else fs_ema(cl, int(P["ema"]))
    atr = ind["atr"] if ind else fs_atr(bars, int(P["atr"]))
    adx = ind["adx"] if ind else fs_adx(bars, int(P["adx"]))
    rsi = ind["rsi"] if ind else fs_rsi(cl, int(P["rsi"]))
    vols = [b["v"] for b in bars]
    vsma = sum(vols[t - 19:t + 1]) / 20.0
    A, X, Rv, E = atr[t], adx[t], rsi[t], ema[t]
    snap = {"close": round(cl[t], 2), "ema": round(E, 2), "atr": round(A, 2) if A else None, "adx": round(X, 1) if X is not None else None,
            "rsi": round(Rv, 1) if Rv is not None else None, "vol_ratio": round(vols[t] / vsma, 2) if vsma else None, "bar_t": bars[t]["t"]}
    if None in (A, X, Rv):
        return {"state": "NO DATA", "reason": "indicators are still warming up", **snap}
    piv = [p for p in piv_all if p["conf"] <= t] if piv_all is not None else fs_pivots(bars[:t + 1], int(P["left"]), int(P["right"]))
    if len(piv) < 2:
        return {"state": "NO SWING", "reason": "no confirmed swing yet (pivots need 10 candles on each side)", **snap}
    p2 = piv[-1]
    p1 = next((p for p in reversed(piv[:-1]) if p["t"] != p2["t"]), None)
    if not p1:
        return {"state": "NO SWING", "reason": "only one kind of pivot confirmed so far", **snap}
    lv = fs_levels(p1, p2)
    side = lv["dir"]
    sid = f"{sym}|{tf}m|{p1['ts']}|{p2['ts']}|{side}"
    snap.update(side=side, swing_id=sid, levels={k: round(v, 2) if isinstance(v, float) else v for k, v in lv.items() if k != "zone"}, zone=[round(lv["zone"][0], 2), round(lv["zone"][1], 2)])
    if lv["range"] < P["min_swing_atr"] * A:
        return {"state": "REJECTED", "reason": f"swing {lv['range']:.2f} is smaller than {P['min_swing_atr']} x ATR ({P['min_swing_atr'] * A:.2f})", **snap}
    if sid in used:
        return {"state": "REJECTED", "reason": "this swing already produced its one allowed entry", **snap}
    long_ = side == "LONG"
    after = bars[p2["i"] + 1:t + 1]
    if long_ and any(b["h"] > lv["l0"] for b in after) or (not long_) and any(b["l"] < lv["l0"] for b in after):
        return {"state": "REJECTED", "reason": "price has already gone past the swing end (level 0.000): the first target is used up", **snap}
    if any((b["c"] < lv["l786"]) if long_ else (b["c"] > lv["l786"]) for b in after):
        return {"state": "REJECTED", "reason": "a candle closed beyond the 0.786 level: the pullback invalidated the swing", **snap}
    z0, z1 = lv["zone"]
    k0 = max(p2["i"] + 1, t - int(P["lookback"]) + 1)
    touched = any(b["l"] <= z1 and b["h"] >= z0 for b in bars[k0:t + 1])
    if not touched:
        return {"state": "WAITING", "reason": f"price has not pulled back into the golden zone {z0:.2f}-{z1:.2f} in the last {int(P['lookback'])} candles", **snap}
    b = bars[t]
    rng = b["h"] - b["l"]
    body_ok = rng > 0 and abs(b["c"] - b["o"]) > 0.5 * rng
    if long_:
        conf = b["c"] > b["o"] and body_ok and b["c"] > lv["l50"]
        rsi_ok, trend = 45 <= Rv <= 68, cl[t] > E and E > ema[t - 5]
    else:
        conf = b["c"] < b["o"] and body_ok and b["c"] < lv["l50"]
        rsi_ok, trend = 32 <= Rv <= 55, cl[t] < E and E < ema[t - 5]
    why = []
    if not conf:
        why.append("no strong confirmation candle (colour, body over 50% of range, close beyond the 0.50 level)")
    if not rsi_ok:
        why.append(f"RSI {Rv:.0f} outside the allowed band")
    if not vols[t] > vsma:
        why.append("volume is not above its 20-candle average")
    if not trend:
        why.append("EMA200 trend does not agree")
    if X < P["min_adx"]:
        why.append(f"ADX {X:.0f} is below {P['min_adx']:.0f} (no trend strength)")
    if why:
        return {"state": "WAITING", "reason": "; ".join(why), **snap}
    sl = lv["l786"] - 0.5 * A if long_ else lv["l786"] + 0.5 * A
    entry = b["c"]
    risk = abs(entry - sl)
    tp1, tp2 = lv["l0"], lv["ext"]
    if risk <= 0 or (long_ and sl >= entry) or ((not long_) and sl <= entry):
        return {"state": "REJECTED", "reason": "stop is not on the safe side of the entry", **snap}
    if risk / entry * 100 > P["max_stop_pct"]:
        return {"state": "REJECTED", "reason": f"stop would be {risk / entry * 100:.2f}% away - wider than the {P['max_stop_pct']}% cap (small stops protect the account)", **snap}
    rr1 = abs(tp1 - entry) / risk
    if rr1 < P["min_rr"]:
        return {"state": "REJECTED", "reason": f"reward to the first target is only {rr1:.2f}x the risk (needs {P['min_rr']}x)", **snap}
    trap = fs_trap(bars, t, side, vsma) if P.get("trap", True) else {"blocked": False, "reasons": [], "tags": []}
    snap["trap"] = trap
    if trap["blocked"]:
        return {"state": "REJECTED", "reason": "TRAP WARNING - " + "; ".join(trap["reasons"]), **snap}
    score = 50 + min(15, (X - P["min_adx"]) * 1.5) + min(15, ((vols[t] / vsma) - 1) * 15) + min(10, (rr1 - 1) * 10) + (10 if trap["tags"] else 0)
    return {"state": "SIGNAL", "reason": "all conditions met on the closed candle", "side": side, "entry": round(entry, 2), "sl": round(sl, 2), "tp1": round(tp1, 2),
            "tp2": round(tp2, 2), "risk": round(risk, 2), "rr1": round(rr1, 2), "rr2": round(abs(tp2 - entry) / risk, 2), "score": round(max(0, min(100, score))),
            "swing_id": sid, "tags": trap["tags"], **{k: v for k, v in snap.items() if k not in ("side", "swing_id")}, "levels": snap["levels"], "zone": snap["zone"]}


def fs_params(cfg):
    n = lambda k: fs_num(cfg, k)
    return {"left": int(n("FS_PIVOT")), "right": int(n("FS_PIVOT")), "atr": int(n("FS_ATR")), "min_swing_atr": n("FS_MIN_SWING_ATR"), "ema": int(n("FS_EMA")),
            "adx": int(n("FS_ADX")), "min_adx": n("FS_MIN_ADX"), "rsi": int(n("FS_RSI")), "lookback": int(n("FS_LOOKBACK")), "max_stop_pct": n("FS_MAX_STOP_PCT"),
            "min_rr": n("FS_MIN_RR"), "trap": str((cfg or {}).get("FS_TRAP") or FS_DEFAULTS["FS_TRAP"]).upper() != "OFF"}


def fs_session_open(ts):
    return (int(ts) + 19800) // 86400 * 86400 - 19800 + 33300          # 09:15 IST of that day, as epoch seconds


def fs_agg(bars1m, tf, now_ts):
    """1-minute bars [ts, o, h, l, c, v] -> COMPLETED tf-minute candles aligned to 09:15 IST of each session. A candle still forming is never returned."""
    tfs, out = int(tf) * 60, {}
    for ts, o, h, l, c, v in sorted(bars1m):
        d0 = fs_session_open(ts)
        if ts < d0 or ts >= d0 + 375 * 60:
            continue
        k = d0 + (int(ts - d0) // tfs) * tfs
        x = out.get(k)
        if x is None:
            out[k] = {"t": k, "o": o, "h": h, "l": l, "c": c, "v": v or 0}
        else:
            x["h"], x["l"], x["c"] = max(x["h"], h), min(x["l"], l), c
            x["v"] += v or 0
    res = []
    for k in sorted(out):
        d0 = fs_session_open(k)
        if k + tfs <= now_ts or now_ts >= d0 + 375 * 60:
            res.append(out[k])
    return res


def fs_size(equity, risk_pct, risk_per_share, price, cash_cap, mult=1.0):
    """Quantity so that (entry - stop) x qty never exceeds the allowed risk, and never more than the cash that exists. 0 means 'do not trade'."""
    if risk_per_share <= 0 or price <= 0:
        return 0
    q = int((equity * risk_pct / 100.0 * mult) // risk_per_share)
    return max(0, min(q, int(cash_cap // price)))


def fs_adapt(closed):
    """Risk shrinks by itself after losses (consecutive-loss ladder 100/75/50/25 %) and new entries pause while the last 12 trades have a profit factor below 0.8."""
    n = 0
    for t in reversed(closed):
        if t["net"] <= 0:
            n += 1
        else:
            break
    mult = max(0.25, 1.0 - 0.25 * n)
    last = closed[-12:]
    gp, gl = sum(t["net"] for t in last if t["net"] > 0), -sum(t["net"] for t in last if t["net"] < 0)
    paused = len(last) >= 12 and gl > 0 and gp / gl < 0.8
    return mult, n, paused


def fs_backtest(bars, P, cost_fn=None, slip_bps=5.0, capital=100000.0, risk_pct=0.5, sym="X", tf=15, max_stop_pct=None):
    """Bar-by-bar replay on a candle list. At each bar the decision uses ONLY bars up to and including it; the entry fills at the NEXT bar's open (+ slippage);
    stop is checked before targets inside a bar (worst case); TP1 books half and moves the stop to entry; all positions close at the last candle of the session.
    Returns {"trades": [...], "stats": {...}}."""
    cost_fn = cost_fn or (lambda side, px, q: 0.0)
    slip = slip_bps / 10000.0
    used, trades, pos, eq = {}, [], None, capital
    cl = [b["c"] for b in bars]
    ind = {"ema": fs_ema(cl, P["ema"]), "atr": fs_atr(bars, P["atr"]), "adx": fs_adx(bars, P["adx"]), "rsi": fs_rsi(cl, P["rsi"])}
    pend = None
    piv_all = fs_pivots(bars, P["left"], P["right"])           # a pivot is only used once its conf index has passed (identical to recomputing on bars[:t+1])

    def close(part_qty, px, why, bar):
        nonlocal eq
        long_ = pos["dir"] == "LONG"
        exit_px = px * (1 - slip if long_ else 1 + slip)
        gross = (exit_px - pos["entry"]) * part_qty * (1 if long_ else -1)
        fee = cost_fn("SELL" if long_ else "BUY", exit_px, part_qty) + pos["fee"] * part_qty / pos["qty"]
        net = gross - fee
        eq += net
        trades.append({"sym": sym, "dir": pos["dir"], "qty": part_qty, "entry": round(pos["entry"], 2), "exit": round(exit_px, 2), "exit_reason": why,
                       "gross": round(gross, 2), "charges": round(fee, 2), "net": round(net, 2), "closed_t": bar["t"], "opened_t": pos["t"], "swing_id": pos["sid"]})
        pos["left"] -= part_qty

    for t in range(len(bars)):
        b = bars[t]
        d0 = fs_session_open(b["t"])
        last_of_day = t + 1 >= len(bars) or fs_session_open(bars[t + 1]["t"]) != d0
        if pend and not pos:
            long_ = pend["side"] == "LONG"
            px = b["o"] * (1 + slip if long_ else 1 - slip)
            q = fs_size(eq, risk_pct, abs(px - pend["sl"]), px, eq * 0.95, pend.get("mult", 1.0)) if (long_ and px > pend["sl"]) or ((not long_) and px < pend["sl"]) else 0
            if q >= 1:
                pos = {"dir": pend["side"], "entry": px, "qty": q, "left": q, "sl": pend["sl"], "tp1": pend["tp1"], "tp2": pend["tp2"], "tp1_done": False, "t": b["t"],
                       "sid": pend["swing_id"], "fee": cost_fn("BUY" if long_ else "SELL", px, q)}
                used[pend["swing_id"]] = b["t"]
            pend = None
        if pos:
            long_ = pos["dir"] == "LONG"
            hit_sl = b["l"] <= pos["sl"] if long_ else b["h"] >= pos["sl"]
            if hit_sl:
                close(pos["left"], pos["sl"], "BREAKEVEN STOP" if pos["tp1_done"] else "STOP", b)
            else:
                if not pos["tp1_done"] and ((b["h"] >= pos["tp1"]) if long_ else (b["l"] <= pos["tp1"])):
                    half = pos["qty"] // 2
                    if half >= 1:
                        close(half, pos["tp1"], "TP1", b)
                    pos["tp1_done"], pos["sl"] = True, pos["entry"]
                if pos["tp1_done"] and pos["left"] > 0 and ((b["h"] >= pos["tp2"]) if long_ else (b["l"] <= pos["tp2"])):
                    close(pos["left"], pos["tp2"], "TP2", b)
            if pos["left"] > 0 and last_of_day:
                close(pos["left"], b["c"], "SQUARE-OFF", b)
            if pos["left"] <= 0:
                pos = None
        if not pos and not pend and t + 1 >= P["ema"] + 5 and not last_of_day:
            sig = fs_eval(bars[:t + 1], P, used, sym, tf, ind={k: v[:t + 1] for k, v in ind.items()}, piv_all=piv_all)
            if sig["state"] == "SIGNAL":
                pend = sig
    nets = [x["net"] for x in trades]
    gp, gl = sum(n for n in nets if n > 0), -sum(n for n in nets if n < 0)
    pk, dd, run = capital, 0.0, capital
    for n in nets:
        run += n
        pk = max(pk, run)
        dd = max(dd, pk - run)
    return {"trades": trades, "stats": {"trades": len(nets), "wins": sum(1 for n in nets if n > 0), "losses": sum(1 for n in nets if n <= 0),
            "net": round(sum(nets), 2), "gross_profit": round(gp, 2), "gross_loss": round(-gl, 2), "profit_factor": round(gp / gl, 2) if gl else None,
            "win_rate": round(100 * sum(1 for n in nets if n > 0) / len(nets), 1) if nets else None, "max_drawdown": round(dd, 2),
            "avg_win": round(gp / max(1, sum(1 for n in nets if n > 0)), 2) if nets else None, "avg_loss": round(-gl / max(1, sum(1 for n in nets if n <= 0)), 2) if nets else None}}


class FibSwing:
    """PAPER account that runs fs_eval on the live candles of a short list of liquid NSE stocks. It has no connection to any broker order function."""

    def __init__(self, cfg, book, charges, broker, app=None, path=None):
        self.cfg, self.book, self.charges, self.broker, self.app = cfg, book, charges, broker, app
        self.path = path or os.path.join(HOME, "fibswing.json")
        self.hist, self.hist_at, self.sym, self.errors, self.last_scan = {}, {}, {}, collections.deque(maxlen=20), None
        self.day = now().date().isoformat()
        cap = fs_num(cfg, "FS_CAPITAL")
        self.s = {"start": cap, "cash": cap, "open": {}, "closed": [], "used": {}, "curve": [], "trades_today": 0, "day": self.day}
        try:
            self.s.update(json.load(open(self.path)))
        except Exception:  # noqa
            pass
        self.s.setdefault("used", {})
        if self.s.get("day") != self.day:
            self.s["day"], self.s["trades_today"] = self.day, 0

    def save(self):
        try:
            os.makedirs(HOME, exist_ok=True)
            tmp = self.path + ".tmp"
            json.dump(self.s, open(tmp, "w"), default=str)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def symbols(self):
        return [x.strip().upper() for x in str((self.cfg or {}).get("FS_SYMBOLS") or FS_DEFAULTS["FS_SYMBOLS"]).split(",") if x.strip()]

    def cost(self, side, px, qty):
        try:
            t = side_costs(self.charges, self.broker, "EQ_INTRADAY", side, px, qty).get("total")
        except Exception:  # noqa
            t = None
        return round(float(t), 2) if t is not None else round(px * qty * float(cfgv(self.cfg, "PAPER_COST_PCT")) / 100.0, 2)

    def refresh_history(self):
        """Real exchange 1-minute history (Shoonya TPSeries) for the last FS_HIST_DAYS days - needed so EMA200 has enough candles. Rate-limited, best effort."""
        app = self.app
        if not app or not getattr(app, "feed", None) or not hasattr(app.feed, "tpseries") or not app.sh_auth or not app.sh_auth.session:
            return 0
        n, days = 0, int(fs_num(self.cfg, "FS_HIST_DAYS"))
        for s in self.symbols():
            if time.time() - self.hist_at.get(s, 0) < 600 and s in self.hist:
                continue
            ins = instrument_of(app, s)
            if not ins:
                self.sym[s] = {"state": "NO DATA", "reason": "symbol is not subscribed on the live feed"}
                continue
            try:
                self.hist[s] = app.feed.tpseries(ins[0], ins[1], time.time() - days * 86400, time.time())
                n += 1
            except Exception as e:  # noqa
                self.errors.append(f"{s}: history not available ({scrub(e, self.cfg)})"[:200])
            self.hist_at[s] = time.time()
            time.sleep(1.1)
        return n

    def bars(self, sym):
        live = self.book.candles(sym)
        merged = lv_merge_minutes(self.hist.get(sym) or [], live)
        return fs_agg(merged, int(fs_num(self.cfg, "FS_TF")), time.time())

    def live_ok(self, sym):
        q = self.book.get(sym)
        return bool(q.get("recv")) and q.get("src") in LIVE_SRC and (time.time() - q["recv"]) <= float(cfgv(self.cfg, "ENTRY_MAX_AGE_MS")) / 1000.0

    def equity(self):
        e = self.s["cash"]
        for k, o in self.s["open"].items():
            px = self.book.get(k).get("p") or o["entry"]
            e += px * o["left"] if o["dir"] == "LONG" else -px * o["left"]
        return e

    def _leg(self, sym, o, qty, px, why):
        long_ = o["dir"] == "LONG"
        slip = fs_num(self.cfg, "FS_SLIP_BPS") / 10000.0
        px = px * (1 - slip if long_ else 1 + slip)
        fee = self.cost("SELL" if long_ else "BUY", px, qty)
        efee = o["entry_fee"] * qty / o["qty"]
        gross = (px - o["entry"]) * qty * (1 if long_ else -1)
        net = gross - fee - efee
        self.s["cash"] += (px * qty if long_ else -px * qty) - fee
        o["left"] -= qty
        self.s["closed"].append({"sym": sym, "dir": o["dir"], "side": "CALL" if long_ else "PUT", "qty": qty, "entry": o["entry"], "exit": round(px, 2), "exit_reason": why,
                                 "gross": round(gross, 2), "charges": round(fee + efee, 2), "net": round(net, 2), "opened": o["opened"],
                                 "closed": now().isoformat(timespec="seconds"), "swing_id": o["swing_id"], "stop": o["sl"], "target": o["tp2"], "risk_amount": o["risk_amount"]})
        self.s["curve"].append(round(self.s["start"] + sum(t["net"] for t in self.s["closed"]), 2))

    def manage(self, sym, p, sq=False):
        o = self.s["open"].get(sym)
        if not o or not p:
            return
        long_ = o["dir"] == "LONG"
        if (long_ and p <= o["sl"]) or ((not long_) and p >= o["sl"]):
            self._leg(sym, o, o["left"], min(p, o["sl"]) if long_ else max(p, o["sl"]), "BREAKEVEN STOP" if o["tp1_done"] else "STOP")
        elif not o["tp1_done"] and ((long_ and p >= o["tp1"]) or ((not long_) and p <= o["tp1"])):
            half = o["qty"] // 2
            if half >= 1:
                self._leg(sym, o, half, o["tp1"], "TP1")
            o["tp1_done"], o["sl"] = True, o["entry"]                      # the rest can no longer lose money (apart from charges)
        elif o["tp1_done"] and ((long_ and p >= o["tp2"]) or ((not long_) and p <= o["tp2"])):
            self._leg(sym, o, o["left"], o["tp2"], "TP2")
        elif sq:
            self._leg(sym, o, o["left"], p, "SQUARE-OFF")
        if o["left"] <= 0:
            del self.s["open"][sym]
        self.save()

    def enter(self, sym, sig):
        long_ = sig["side"] == "LONG"
        slip = fs_num(self.cfg, "FS_SLIP_BPS") / 10000.0
        px = (self.book.get(sym).get("p") or sig["entry"]) * (1 + slip if long_ else 1 - slip)
        sl = sig["sl"]
        if (long_ and px <= sl) or ((not long_) and px >= sl):
            return "price already through the stop"
        if abs(px - sl) / px * 100 > fs_num(self.cfg, "FS_MAX_STOP_PCT"):
            return "stop is now wider than the cap"
        mult, nloss, paused = fs_adapt(self.s["closed"])
        if paused:
            return "auto-pause: the last 12 trades have a profit factor below 0.8"
        q = fs_size(self.equity(), fs_num(self.cfg, "FS_RISK_PCT"), abs(px - sl), px, self.s["cash"] * 0.95 if long_ else self.equity() * 0.95, mult * (0.75 if sig["score"] < 60 else 1.0))
        pot = pot_of(self)
        if pot is not None and pot.on():
            g = pot.gate("fibswing", sym, sig["side"])
            if g:
                return g
            q0, q = q, pot.fit_qty(px, q)
            if q0 >= 1 and q < 1:
                return f"no free money in the Rs {pot.capital():,.0f} pot (Rs {pot.room():,.0f} free)"
        if q < 1:
            return "position size is 0 at the allowed risk"
        fee = self.cost("BUY" if long_ else "SELL", px, q)
        self.s["cash"] += (-px * q if long_ else px * q) - fee
        self.s["open"][sym] = {"sym": sym, "dir": sig["side"], "side": "CALL" if long_ else "PUT", "qty": q, "left": q, "entry": round(px, 2), "sl": sl, "tp1": sig["tp1"], "tp2": sig["tp2"],
                               "tp1_done": False, "swing_id": sig["swing_id"], "entry_fee": fee, "risk_amount": round(abs(px - sl) * q, 2), "score": sig["score"],
                               "opened": now().isoformat(timespec="seconds"), "risk_mult": round(mult, 2), "stop": sl, "target": sig["tp2"]}
        self.s["used"][sig["swing_id"]] = now().isoformat(timespec="seconds")
        self.s["trades_today"] += 1
        self.save()
        return None

    def step(self, market="OPEN"):
        t = now()
        if t.date().isoformat() != self.day:
            self.day = t.date().isoformat()
            self.s["day"], self.s["trades_today"] = self.day, 0
        ts = time.time()
        if str((self.cfg or {}).get("FS_ENABLED") or "ON").upper() == "OFF":
            self.last_scan = {"at": t.strftime("%H:%M:%S"), "note": "switched OFF in settings (FS_ENABLED=OFF)"}
            return
        if market != "OPEN" or t.weekday() >= 5:
            self.last_scan = {"at": t.strftime("%H:%M:%S"), "note": f"market {market} - strategy idle"}
            return
        mins = t.hour * 60 + t.minute
        sq = mins >= fs_hm(self.cfg, "FS_SQUAREOFF")
        for sym in list(self.s["open"]):
            q = self.book.get(sym)
            if q.get("p") and q.get("src") in LIVE_SRC:
                self.manage(sym, q["p"], sq)
        if ts - getattr(self, "_last", 0) < 5:
            return
        self._last = ts
        P = fs_params(self.cfg)
        tf = int(fs_num(self.cfg, "FS_TF"))
        today_pl = sum(x["net"] for x in self.s["closed"] if str(x["closed"])[:10] == self.day)
        halted = today_pl <= -self.s["start"] * fs_num(self.cfg, "FS_MAX_DAILY_LOSS_PCT") / 100.0
        n = 0
        for sym in self.symbols():
            try:
                bars = self.bars(sym)
                if not bars:
                    self.sym[sym] = {"state": "NO DATA", "reason": "no candles yet (history not loaded or market data missing)"}
                    continue
                key = (sym, bars[-1]["t"])
                if self.sym.get(sym, {}).get("_key") == key and self.sym[sym].get("state") != "SIGNAL":
                    continue                                            # nothing new: the decision only changes when a candle closes
                sig = fs_eval(bars, P, self.s["used"], sym, tf)
                sig["_key"] = key
                self.sym[sym] = sig
                n += 1
                if sig["state"] != "SIGNAL" or sym in self.s["open"]:
                    continue
                why = None
                if halted:
                    why = "daily loss limit reached - no new trades today"
                elif self.s["trades_today"] >= fs_num(self.cfg, "FS_MAX_TRADES"):
                    why = "max trades per day reached"
                elif len(self.s["open"]) >= fs_num(self.cfg, "FS_MAX_POS"):
                    why = "max open positions reached"
                elif not (fs_hm(self.cfg, "FS_ENTRY_FROM") <= mins < fs_hm(self.cfg, "FS_ENTRY_TO")):
                    why = "outside the entry window"
                elif not self.live_ok(sym):
                    why = "signal is valid but the price is not live/fresh - entry refused"
                else:
                    why = self.enter(sym, sig)
                if why:
                    self.sym[sym].update(state="REJECTED" if "refused" not in why else "WAITING", reason=why)
                else:
                    self.sym[sym].update(state="IN TRADE", reason="paper position opened")
            except Exception as e:  # noqa
                self.errors.append(f"{sym}: {e}"[:200])
        self.last_scan = {"at": t.strftime("%H:%M:%S"), "scanned": n, "halted": halted}

    def stats(self):
        T = self.s["closed"]
        w = [x for x in T if x["net"] > 0]
        gp, gl = sum(x["net"] for x in w), -sum(x["net"] for x in T if x["net"] <= 0)
        eq = [self.s["start"]] + self.s["curve"]
        pk, dd = eq[0], 0.0
        for v in eq:
            pk = max(pk, v)
            dd = max(dd, pk - v)
        mult, nloss, paused = fs_adapt(T)
        return {"trades": len(T), "wins": len(w), "losses": len(T) - len(w), "net": round(sum(x["net"] for x in T), 2), "win_rate": round(100 * len(w) / len(T), 1) if T else None,
                "profit_factor": round(gp / gl, 2) if gl else None, "max_drawdown": round(dd, 2), "risk_multiplier": mult, "loss_streak": nloss, "paused": paused,
                "today": round(sum(x["net"] for x in T if str(x["closed"])[:10] == self.day), 2)}

    def view(self):
        rows = []
        for s in self.symbols():
            x = {k: v for k, v in (self.sym.get(s) or {"state": "NO DATA", "reason": "not scanned yet"}).items() if k != "_key"}
            rows.append({"sym": s, **x})
        return {"enabled": str((self.cfg or {}).get("FS_ENABLED") or "ON").upper() != "OFF", "tf": int(fs_num(self.cfg, "FS_TF")), "mode": "PAPER", "rows": rows,
                "open": list(self.s["open"].values()), "closed": self.s["closed"][-60:], "stats": self.stats(), "last_scan": self.last_scan, "errors": list(self.errors)[-5:],
                "params": {k: (self.cfg or {}).get(k) or v for k, v in FS_DEFAULTS.items()}, "equity": round(self.equity(), 2), "start": self.s["start"]}


def fib_backtest_json(app, sym, tf):
    """Replays the strategy over the REAL exchange history the runner holds for this stock (Shoonya TPSeries). Decisions use only past candles; entries fill at the next candle's open.
    If the history is missing or too short it says so - it never invents candles."""
    fs = app.fs
    hist = fs.hist.get(sym)
    if not hist:
        return {"ok": False, "reason": "no exchange history loaded for this symbol yet (log in to Shoonya and wait a minute)"}
    bars = fs_agg(hist, tf, time.time())
    P = fs_params(app.cfg)
    if len(bars) < P["ema"] + 30:
        return {"ok": False, "reason": f"only {len(bars)} completed {tf}-minute candles of history - at least {P['ema'] + 30} are needed", "candles": len(bars)}
    r = fs_backtest(bars, P, cost_fn=fs.cost, slip_bps=fs_num(app.cfg, "FS_SLIP_BPS"), capital=fs_num(app.cfg, "FS_CAPITAL"), risk_pct=fs_num(app.cfg, "FS_RISK_PCT"), sym=sym, tf=tf)
    first, last = bars[0]["t"], bars[-1]["t"]
    return {"ok": True, "sym": sym, "tf": tf, "candles": len(bars), "from": dt.datetime.fromtimestamp(first, IST).strftime("%Y-%m-%d"), "to": dt.datetime.fromtimestamp(last, IST).strftime("%Y-%m-%d"),
            "note": "past results on real candles; costs and slippage included; not a promise about the future", **r}


# ------------------------------------------------------------------ desk backtest on REAL Shoonya 1-minute history (no invented candles)
BT_UNIVERSE = ("SBIN,ICICIBANK,AXISBANK,HDFCBANK,KOTAKBANK,INFY,TCS,HCLTECH,WIPRO,TECHM,RELIANCE,ITC,LT,NTPC,POWERGRID,ONGC,COALINDIA,TATASTEEL,JSWSTEEL,HINDALCO,"
               "TATAMOTORS,M&M,SUNPHARMA,CIPLA,DRREDDY,BAJFINANCE,BHARTIARTL,ASIANPAINT,TITAN,ADANIPORTS").split(",")
BT_VARIANTS = [
    ("Today's desk rules", "volume vs the average of the 3 opening candles, yesterday high/low, NIFTY side", {"base": "avg3", "mult": 1.0, "mkt": True, "pdhl": True}),
    ("Volume vs the quiet reference candle", "breakout candle volume at least the reference candle's", {"base": "ref", "mult": 1.0, "mkt": True, "pdhl": True}),
    ("Reference x1.5", "breakout candle volume at least 1.5 x the reference candle's", {"base": "ref", "mult": 1.5, "mkt": True, "pdhl": True}),
    ("No volume rule", "volume not checked", {"base": "ref", "mult": 0.0, "mkt": True, "pdhl": True}),
    ("Reference rule, no yesterday high/low rule", "drops the 'all 3 opening candles beyond yesterday's high/low' rule", {"base": "ref", "mult": 1.0, "mkt": True, "pdhl": False}),
    ("Reference rule, no NIFTY side, no yesterday rule", "only the 5-minute breakout with volume", {"base": "ref", "mult": 1.0, "mkt": False, "pdhl": False}),
]


def lv_bt_sim(data, nifty, days, par, cfg, costfn):
    """Replays the desk's 5-minute low-volume breakout on real history. data[sym][day] and nifty[day] are 1-minute bars [ts,o,h,l,c,v].
    Entry = open of the minute after the breakout candle closes (+slippage); stop = far side of the reference candle (must be 0.15%-0.8% away);
    profit ladder as the desk; square-off 15:15; costs included; at most FNO_MAX_TRADES per day (earliest first). Conservative: stop is checked before the high in each minute."""
    cap, lev = fno_num(cfg, "FNO_CAPITAL"), max(1.0, fno_num(cfg, "FNO_LEVERAGE"))
    bud, risk_cash = cap * lev * fno_num(cfg, "FNO_TRADE_PCT") / 100, cap * fno_num(cfg, "FNO_RISK_PCT") / 100
    mn, mx = fno_num(cfg, "FNO_MIN_STOP_PCT") / 100, fno_num(cfg, "FNO_MAX_STOP_PCT") / 100
    ch, cm = map(int, (cfg.get("FNO_CUTOFF") or FNO_DEFAULTS["FNO_CUTOFF"]).split(":"))
    th, slip = lv_num(cfg, "LV_MKT_PCT"), lv_num(cfg, "LV_SLIP_BPS") / 1e4
    st_, sp_, bf_ = fno_num(cfg, "FNO_TRAIL_START"), max(0.1, fno_num(cfg, "FNO_TRAIL_STEP")), fno_num(cfg, "FNO_TRAIL_BUFFER")
    out = []
    for di in range(1, len(days)):
        day, prev = days[di], days[di - 1]
        d0 = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(0, 0), IST).timestamp()
        op, cut, sq = d0 + 9 * 3600 + 15 * 60, d0 + ch * 3600 + cm * 60, d0 + 15 * 3600 + 15 * 60
        nb, npv = nifty.get(day) or [], nifty.get(prev) or []
        if not nb or not npv:
            continue
        n_prev_c = npv[-1][4]
        n5 = {c["t"]: c["c"] for c in lv_agg5(nb)}
        today = []
        for sym, per in data.items():
            bars, pbars = per.get(day) or [], per.get(prev) or []
            if not bars or not pbars:
                continue
            prev_c, pdh, pdl = pbars[-1][4], max(b[2] for b in pbars), min(b[3] for b in pbars)
            cs = lv_agg5(bars)
            obs = [c for c in cs if op <= c["t"] < op + 900]
            if len(obs) < 3 or any(c["vmiss"] for c in obs) or min(c["v"] for c in obs) <= 0:
                continue
            ref = min(obs, key=lambda c: (c["v"], c["t"]))
            base_v = ref["v"] if par["base"] == "ref" else sum(c["v"] for c in obs) / 3.0
            can_call = (not par["pdhl"]) or all(c["c"] > pdh for c in obs)
            can_put = (not par["pdhl"]) or all(c["c"] < pdl for c in obs)
            for c in [c for c in cs if op + 900 <= c["t"] < cut]:
                up, dn = c["c"] > ref["h"], c["c"] < ref["l"]
                if not (up or dn):
                    continue
                side = "CALL" if up else "PUT"
                if (side == "CALL" and not can_call) or (side == "PUT" and not can_put):
                    continue
                nc = n5.get(c["t"])
                mchg = (nc / n_prev_c - 1) * 100 if nc else None
                if par["mkt"]:
                    mdir = None if mchg is None else (1 if mchg >= th else -1 if mchg <= -th else 0)
                    if mdir in (None, 0) or (side == "CALL") != (mdir == 1):
                        continue
                    sch = (c["c"] / prev_c - 1) * 100
                    if (side == "CALL" and sch <= mchg) or (side == "PUT" and sch >= mchg):
                        continue
                if (side == "CALL" and c["c"] <= c["o"]) or (side == "PUT" and c["c"] >= c["o"]) or c["vmiss"] or c["v"] < par["mult"] * base_v:
                    continue
                eb = next((b for b in bars if b[0] >= c["t"] + 300), None)
                if not eb or eb[0] >= cut:
                    break
                long_ = side == "CALL"
                entry = eb[1] * (1 + slip if long_ else 1 - slip)
                stop = ref["l"] if long_ else ref["h"]
                dist = abs(entry - stop) / entry
                if not (mn <= dist <= mx) or (long_ and stop >= entry) or ((not long_) and stop <= entry):
                    break
                R = abs(entry - stop)
                qty = int(min(risk_cash / R, bud / entry))
                if qty < 1:
                    break
                hi, cur, exit_px, why = entry, stop, None, "square-off"
                for b in bars:
                    if b[0] < eb[0]:
                        continue
                    if b[0] >= sq:
                        exit_px = b[1]; break
                    if (long_ and b[3] <= cur) or ((not long_) and b[2] >= cur):
                        exit_px = min(cur, b[1]) if long_ else max(cur, b[1]); why = "stop"; break
                    hi = max(hi, b[2]) if long_ else min(hi, b[3])
                    mr = ((hi - entry) if long_ else (entry - hi)) / R
                    if mr >= st_:
                        lvl = st_ + math.floor((mr - st_) / sp_ + 1e-9) * sp_
                        ns = entry + (lvl - bf_) * R * (1 if long_ else -1)
                        cur = max(cur, ns) if long_ else min(cur, ns)
                if exit_px is None:
                    exit_px = bars[-1][4]
                exit_px = exit_px * (1 - slip if long_ else 1 + slip)
                gross = (exit_px - entry) * qty * (1 if long_ else -1)
                fees = costfn("BUY" if long_ else "SELL", entry, qty) + costfn("SELL" if long_ else "BUY", exit_px, qty)
                today.append({"sym": sym, "day": day, "side": side, "t": eb[0], "entry": round(entry, 2), "exit": round(exit_px, 2), "qty": qty, "why": why,
                              "gross": round(gross, 2), "fees": round(fees, 2), "net": round(gross - fees, 2), "r": round(gross / (R * qty), 2)})
                break
        out.extend(sorted(today, key=lambda x: x["t"])[:int(fno_num(cfg, "FNO_MAX_TRADES"))])
    return out


def lv_bt_stats(trades, days):
    def agg(tr):
        w = [t["net"] for t in tr if t["net"] > 0]; l = [-t["net"] for t in tr if t["net"] < 0]
        return {"n": len(tr), "wins": len(w), "win_rate": round(100 * len(w) / len(tr)) if tr else None, "net": round(sum(t["net"] for t in tr), 2),
                "pf": round(sum(w) / sum(l), 2) if l else None, "avg": round(sum(t["net"] for t in tr) / len(tr), 2) if tr else None,
                "avg_r": round(sum(t["r"] for t in tr) / len(tr), 2) if tr else None}
    mid = days[len(days) // 2] if days else ""
    a = agg(trades); h1 = agg([t for t in trades if t["day"] < mid]); h2 = agg([t for t in trades if t["day"] >= mid])
    if a["n"] < 30:
        v, note = "TOO FEW TRADES", f"{a['n']} trades - at least 30 are needed to say anything"
    elif a["net"] > 0 and (a["pf"] or 0) >= 1.3 and h1["net"] > 0 and h2["net"] > 0:
        v, note = "EDGE ON THIS HISTORY", "profit after costs in both halves of the period. Past results, not a promise"
    elif a["net"] <= 0:
        v, note = "NO EDGE", "lost money after costs on this history"
    else:
        v, note = "UNCLEAR", "small or inconsistent profit between the two halves"
    return {**a, "first_half": h1, "second_half": h2, "verdict": v, "note": note}


class DeskBacktest:
    """Downloads real 1-minute history (Shoonya TPSeries, rate-limited, cached on disk) for ~30 liquid F&O stocks + NIFTY and replays the desk's rules and
    a few variants on it, so a rule is judged on past market days instead of guessed. Runs in the background after the close, or on /api/desk_backtest?run=1."""

    def __init__(self, app):
        self.app, self.thread = app, None
        self.path, self.cache = os.path.join(HOME, "desk_backtest.json"), os.path.join(HOME, "bt_cache")
        self.status = {"state": "IDLE"}
        try:
            self.result = json.load(open(self.path))
        except Exception:  # noqa
            self.result = None

    def maybe_auto(self):
        r = self.result
        if self.thread and self.thread.is_alive():
            return
        if r and r.get("made_day", "") >= (now().date() - dt.timedelta(days=3)).isoformat():
            return
        if getattr(self, "_auto_day", None) == now().date():
            return
        self._auto_day = now().date()
        self.start()

    def start(self, days=15):
        if self.thread and self.thread.is_alive():
            return False
        a = self.app
        if not a or not getattr(a, "feed", None) or not hasattr(a.feed, "tpseries") or not a.sh_auth or not a.sh_auth.session:
            self.status = {"state": "NEEDS LOGIN", "note": "log in to Shoonya first - history comes from your Shoonya session"}
            return False
        self.status = {"state": "RUNNING", "done": 0, "total": 0, "errors": 0, "started": now().isoformat(timespec="seconds")}
        self.thread = threading.Thread(target=self.run, args=(days,), daemon=True)
        self.thread.start()
        return True

    def trading_days(self, n):
        d, out = now().date(), []
        if now().time() < dt.time(15, 40):
            d -= dt.timedelta(days=1)
        while len(out) < n + 1:
            if d.weekday() < 5:
                out.append(d.isoformat())
            d -= dt.timedelta(days=1)
        return sorted(out)

    def fetch(self, sym, day):
        os.makedirs(self.cache, exist_ok=True)
        f = os.path.join(self.cache, f"{re.sub(r'[^A-Za-z0-9]', '_', sym)}_{day}.json")
        try:
            return json.load(open(f))
        except Exception:  # noqa
            pass
        ins = instrument_of(self.app, sym)
        if not ins:
            return None
        d = dt.date.fromisoformat(day)
        bars = self.app.feed.tpseries(ins[0], ins[1], dt.datetime.combine(d, dt.time(9, 15), IST).timestamp(), dt.datetime.combine(d, dt.time(15, 30), IST).timestamp())
        time.sleep(1.1)
        if day < now().date().isoformat() or now().time() >= dt.time(15, 40):
            json.dump(bars, open(f, "w"))
        return bars

    def run(self, days):
        try:
            ds = self.trading_days(days)
            syms = ["NIFTY"] + [s for s in BT_UNIVERSE if instrument_of(self.app, s)]
            self.status.update(total=len(syms) * len(ds))
            data, nifty = {}, {}
            for s in syms:
                for d in ds:
                    try:
                        b = self.fetch(s, d)
                    except Exception as e:  # noqa
                        b = None; self.status["errors"] += 1; self.status["last_error"] = scrub(e, self.app.cfg)[:160]
                    self.status["done"] += 1
                    if not b:
                        continue
                    (nifty.__setitem__(d, b) if s == "NIFTY" else data.setdefault(s, {}).__setitem__(d, b))
            have = [d for d in ds if nifty.get(d)]
            cfg = dict(self.app.cfg)
            res = []
            for name, desc, par in BT_VARIANTS:
                tr = lv_bt_sim(data, nifty, have, par, cfg, self.app.fno.cost)
                res.append({"name": name, "desc": desc, **lv_bt_stats(tr, have[1:]), "sample": tr[-12:]})
            self.result = {"made_day": now().date().isoformat(), "made_at": now().isoformat(timespec="seconds"), "days": have[1:], "stocks": len(data), "variants": res,
                           "note": "Replay on real 1-minute history, costs and slippage included, earliest 3 trades a day. Past results only; the day's real order flow, spreads and gaps can differ."}
            json.dump(self.result, open(self.path, "w"), indent=1, default=str)
            self.status = {"state": "DONE", "errors": self.status["errors"]}
        except Exception as e:  # noqa
            self.status = {"state": "FAILED", "note": scrub(e, self.app.cfg)[:200]}

    def view(self):
        return {"status": self.status, "result": self.result}



# ------------------------------------------------------------------ F&O desk (PAPER only): you choose the F&O stocks, press Start, it trades the 5-minute low-volume breakout
# with a small account (default Rs 15,000), at most 3 trades a day, a tight stop and a 1:3 target. Every decision is explained and drawn on the chart.
# It reuses OpeningLowVol's candle/volume/market-direction rules, then adds: ranking of simultaneous setups (only the best are taken), a quality score,
# a big-player activity read (volume and candle shape - inferred, the exchange does not publish who buys), VWAP, a charges-vs-profit check and a daily loss limit.
FNO_FALLBACK = ("ABB,ABCAPITAL,ABFRL,ACC,ADANIENSOL,ADANIENT,ADANIGREEN,ADANIPORTS,ALKEM,AMBUJACEM,ANGELONE,APLAPOLLO,APOLLOHOSP,ASHOKLEY,ASIANPAINT,ASTRAL,AUBANK,"
                "AUROPHARMA,AXISBANK,BAJAJ-AUTO,BAJAJFINSV,BAJFINANCE,BANDHANBNK,BANKBARODA,BANKINDIA,BDL,BEL,BHARATFORG,BHARTIARTL,BHEL,BIOCON,BOSCHLTD,BPCL,BRITANNIA,BSE,"
                "CANBK,CDSL,CESC,CGPOWER,CHOLAFIN,CIPLA,COALINDIA,COFORGE,COLPAL,CONCOR,CROMPTON,CUMMINSIND,DABUR,DALBHARAT,DELHIVERY,DIVISLAB,DIXON,DLF,DMART,DRREDDY,"
                "EICHERMOT,ETERNAL,EXIDEIND,FEDERALBNK,GAIL,GLENMARK,GMRAIRPORT,GODREJCP,GODREJPROP,GRASIM,HAL,HAVELLS,HCLTECH,HDFCAMC,HDFCBANK,HDFCLIFE,HEROMOTOCO,HINDALCO,"
                "HINDPETRO,HINDUNILVR,HINDZINC,HUDCO,ICICIBANK,ICICIGI,ICICIPRULI,IDEA,IDFCFIRSTB,IEX,IGL,INDHOTEL,INDIGO,INDUSINDBK,INDUSTOWER,INFY,IOC,IRCTC,IREDA,IRFC,ITC,"
                "JINDALSTEL,JIOFIN,JSWENERGY,JSWSTEEL,JUBLFOOD,KALYANKJIL,KEI,KOTAKBANK,KPITTECH,LAURUSLABS,LICHSGFIN,LICI,LODHA,LT,LTF,LTIM,LUPIN,M&M,M&MFIN,MANAPPURAM,"
                "MANKIND,MARICO,MARUTI,MAXHEALTH,MAZDOCK,MCX,MFSL,MOTHERSON,MPHASIS,MUTHOOTFIN,NATIONALUM,NAUKRI,NBCC,NCC,NESTLEIND,NHPC,NMDC,NTPC,NYKAA,OBEROIRLTY,OFSS,OIL,"
                "ONGC,PAGEIND,PATANJALI,PAYTM,PERSISTENT,PETRONET,PFC,PHOENIXLTD,PIDILITIND,PIIND,PNB,PNBHOUSING,POLICYBZR,POLYCAB,POWERGRID,PRESTIGE,RBLBANK,RECLTD,RELIANCE,"
                "RVNL,SAIL,SBICARD,SBILIFE,SBIN,SHREECEM,SHRIRAMFIN,SIEMENS,SONACOMS,SRF,SUNPHARMA,SUPREMEIND,SUZLON,SYNGENE,TATACONSUM,TATAELXSI,TATAMOTORS,TATAPOWER,"
                "TATASTEEL,TATATECH,TCS,TECHM,TIINDIA,TITAN,TORNTPHARM,TORNTPOWER,TRENT,TVSMOTOR,ULTRACEMCO,UNIONBANK,UNITDSPR,UNOMINDA,UPL,VBL,VEDL,VOLTAS,WIPRO,YESBANK,ZYDUSLIFE").split(",")
FNO_DEFAULTS = {"FNO_CAPITAL": "15000", "FNO_MAX_TRADES": "3", "FNO_MAX_POS": "3", "FNO_RR": "2", "FNO_RISK_PCT": "1.5", "FNO_MAX_STOP_PCT": "0.8", "FNO_MIN_STOP_PCT": "0.15",
                "FNO_MIN_SCORE": "65", "FNO_MAX_PICKS": "12", "FNO_LEVERAGE": "1", "FNO_CUTOFF": "11:30", "FNO_MAX_DAILY_LOSS_PCT": "3", "FNO_MAX_COST_PCT": "25",
                "FNO_TRADE_PCT": "32", "FNO_TRAIL_ON": "1", "FNO_TRAIL_START": "2", "FNO_TRAIL_STEP": "1", "FNO_TRAIL_BUFFER": "0.1", "FNO_LIVE_AFTER": "10",
                "FNO_BREADTH": "1", "FNO_BREADTH_BULL": "55", "FNO_BREADTH_BEAR": "45", "FNO_BREADTH_COVER": "60", "FNO_USE_PDHL": "1",
                "FNO_SECTOR": "1", "FNO_OI_TOP": "5", "FNO_OI_REQUIRED": "0", "FNO_SECTOR_MIN": "5",
                "FNO_SECTOR_AGREE": "60", "FNO_FLIP": "1", "FNO_FLIP_CHECKS": "2", "FNO_FLIP_MAX": "2", "FNO_RESCAN": "1"}


def fno_num(cfg, k):
    try:
        return float((cfg or {}).get(k) or FNO_DEFAULTS[k])
    except ValueError:
        return float(FNO_DEFAULTS[k])


def fno_master_stocks(http):
    """{underlying: lot size} of every stock that has a futures contract in Shoonya's NFO master (= the exchange's current F&O stock list)."""
    import io, zipfile, csv
    z = zipfile.ZipFile(io.BytesIO(cached_get(http, SH_NFO, "nfo")))
    out = {}
    for row in csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8")):
        g = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        if g.get("instrument") == "FUTSTK" and g.get("symbol"):
            try:
                out.setdefault(g["symbol"], int(float(g.get("lotsize") or 0)))
            except ValueError:
                out.setdefault(g["symbol"], 0)
    return out


def fno_vwap(cs):
    """Running VWAP of today's COMPLETED 5-minute candles (typical price x volume). None while no volume is known."""
    pv = vv = 0.0
    out = []
    for c in cs:
        if not c.get("vmiss") and c["v"] > 0:
            pv += (c["h"] + c["l"] + c["c"]) / 3.0 * c["v"]
            vv += c["v"]
        out.append(round(pv / vv, 2) if vv else None)
    return out


def fno_smart_money(cs, last_n=6):
    """Big-player footprints read from completed 5-minute candles (volume vs the previous 12 candles, range, where the candle closed, wicks).
    INFERRED, not observed: the exchange does not publish who is buying. Returns {events, bias BUY/SELL/NEUTRAL, suspicious, text}."""
    ev = []
    for i in range(5, len(cs)):
        c = cs[i]
        prev = [x for x in cs[max(0, i - 12):i] if not x.get("vmiss") and x["v"] > 0]
        if c.get("vmiss") or len(prev) < 4:
            continue
        av = sum(x["v"] for x in prev) / len(prev)
        ar = sum(x["h"] - x["l"] for x in prev) / len(prev)
        rng = c["h"] - c["l"]
        if av <= 0 or rng <= 0 or ar <= 0:
            continue
        ratio = c["v"] / av
        if ratio < 2.5:
            continue
        cp = (c["c"] - c["l"]) / rng
        up_wick = (c["h"] - max(c["o"], c["c"])) / rng
        dn_wick = (min(c["o"], c["c"]) - c["l"]) / rng
        hm = dt.datetime.fromtimestamp(c["t"], IST).strftime("%H:%M")
        w = min(ratio, 5.0) / 2.5
        if rng >= 1.0 * ar and cp >= 0.7 and c["c"] > c["o"]:
            e = ("AGGRESSIVE BUYING", "BUY", w, f"{ratio:.1f}x normal volume, wide candle closing near its high: buyers are paying up")
        elif rng >= 1.0 * ar and cp <= 0.3 and c["c"] < c["o"]:
            e = ("AGGRESSIVE SELLING", "SELL", -w, f"{ratio:.1f}x normal volume, wide candle closing near its low: sellers are hitting bids")
        elif rng <= 0.7 * ar:
            side = "BUY" if cp > 0.55 else "SELL" if cp < 0.45 else "NEUTRAL"
            e = ("ABSORPTION", side, (w * 0.6 if side == "BUY" else -w * 0.6 if side == "SELL" else 0.0),
                 f"{ratio:.1f}x normal volume but the price barely moved: a large player is quietly absorbing the other side" + (" (closed firm)" if side == "BUY" else " (closed weak)" if side == "SELL" else ""))
        elif up_wick >= 0.5 and c["c"] < c["h"]:
            e = ("REJECTION AT HIGH", "SELL", -w * 0.8, f"{ratio:.1f}x normal volume and a long upper wick: buyers were trapped at the high")
        elif dn_wick >= 0.5:
            e = ("REJECTION AT LOW", "BUY", w * 0.8, f"{ratio:.1f}x normal volume and a long lower wick: sellers were trapped at the low (stop-hunt reversed)")
        else:
            continue
        ev.append({"t": c["t"], "hm": hm, "kind": e[0], "side": e[1], "ratio": round(ratio, 1), "w": round(e[2], 2), "note": e[3]})
    recent = ev[-last_n:] if ev else []
    last_t = cs[-1]["t"] if cs else 0
    recent = [x for x in recent if x["t"] >= last_t - 300 * last_n]
    net = sum(x["w"] for x in recent)
    bias = "BUY" if net >= 1.0 else "SELL" if net <= -1.0 else "NEUTRAL"
    susp = any(x["ratio"] >= 3.0 for x in recent)
    text = {"BUY": "big buying pressure in the last 30 minutes", "SELL": "big selling pressure in the last 30 minutes", "NEUTRAL": "no clear big-player direction in the last 30 minutes"}[bias]
    if susp:
        text += " - unusual volume spike (3x or more) detected"
    return {"events": ev[-30:], "bias": bias, "suspicious": susp, "net": round(net, 2), "text": text}


def fno_merged(app):
    """The F&O desk and the 5-minute strategy are the same rule: when merged (default) only the F&O desk opens trades."""
    return app is not None and getattr(app, "fno", None) is not None and str((getattr(app, "cfg", None) or {}).get("FNO_MERGE") or "1").strip().lower() not in ("0", "off", "no", "false")


class FnoDesk(OpeningLowVol):
    """PAPER account for the F&O stocks YOU choose. No connection to any broker order function."""

    def __init__(self, cfg, book, charges, broker, app=None):
        c = dict(cfg or {})
        for lk, fk in (("LV_CAPITAL", "FNO_CAPITAL"), ("LV_MAX_TRADES", "FNO_MAX_TRADES"), ("LV_RR", "FNO_RR"), ("LV_RISK_PCT", "FNO_RISK_PCT"),
                       ("LV_MAX_RISK_PCT", "FNO_MAX_STOP_PCT"), ("LV_CUTOFF", "FNO_CUTOFF"), ("LV_MAX_POS", "FNO_MAX_POS")):
            c[lk] = str(c.get(fk) or FNO_DEFAULTS[fk])
        self.sel_path = os.path.join(HOME, "fnosel.json")
        self.universe, self.lots, self.universe_src, self.universe_day = list(FNO_FALLBACK), {}, "built-in list (not yet checked against the exchange)", None
        self.selected, self.started_day, self.sub_msg, self.sub_missing, self.smart = [], None, "", [], {}
        self.breadth, self.pd, self.pd_at, self.side_src, self.sub_all_day, self.breadth_sub = {"status": "WAITING", "side": None}, {}, {}, "NIFTY", None, ""
        self.pinned_day, self.stopped_day, self.auto_at, self.auto_note, self.auto_why = None, None, 0.0, "", {}
        self.pick_dir, self.sector_info, self.stock_futs, self.pick_day = {}, {"status": "WAITING", "note": "the sector scan starts at 09:20"}, {}, None
        self.blog, self.flip_n, self.flip_cnt, self.rescans, self._blog_at, self._scan_at, self.hl_saved = [], 0, 0, 0, 0.0, 0.0, None
        super().__init__(c, book, charges, broker, app)
        try:
            d = json.load(open(self.sel_path))
            self.selected = [s for s in d.get("symbols") or [] if isinstance(s, str)][:int(fno_num(self.cfg, "FNO_MAX_PICKS"))]
            self.started_day = d.get("started_day")
            self.pinned_day, self.stopped_day = d.get("pinned_day"), d.get("stopped_day")
            if d.get("pick_day") == now().date().isoformat():
                self.pick_day, self.pick_dir = d["pick_day"], {k: int(v) for k, v in (d.get("dir") or {}).items()}
                self.sector_info = d.get("sector_info") or self.sector_info
        except Exception:  # noqa
            pass

    def path(self):
        return os.path.join(HOME, f"fno_{self.day}.json")

    def auto_on(self):
        return str(self.cfg.get("FNO_AUTO") or "1").strip().lower() not in ("0", "off", "no", "false")

    def auto_pick(self):
        """AUTO mode: after the 09:20 market side is locked, the desk itself chooses the F&O stocks that are already moving the SAME way as the market
        (live change against yesterday's close, strongest first) and starts itself. Re-checked every 5 minutes until the entry cutoff.
        Choosing your own stocks (or pressing Stop) switches auto off for that day. Nothing is estimated: a stock without a fresh live price is not picked."""
        t = now()
        today = t.date().isoformat()
        if not self.auto_on() or self.pinned_day == today or self.stopped_day == today or t.weekday() >= 5:
            return
        mins = t.hour * 60 + t.minute
        if mins < 560 or mins >= lv_hm(self.cfg, "LV_CUTOFF"):
            return
        if str(self.cfg.get("FNO_SECTOR") or FNO_DEFAULTS["FNO_SECTOR"]).strip().lower() not in ("0", "off", "no", "false"):
            return self.sector_pick(mins, t)
        side = self.breadth.get("side") if self.breadth.get("locked") else None
        if side not in (1, -1):
            self.auto_note = "waiting for the 09:20 market side (advances vs declines)" if not self.breadth.get("locked") else "market side is undecided today - no stock is picked"
            return
        if self.selected and time.time() - self.auto_at < 300:
            return
        fresh, cands = time.time() - 120, []
        for sym in self.universe:
            q = self.book.get(sym)
            if not (q.get("p") and q.get("pc") and q.get("src") in LIVE_SRC and q.get("recv") and q["recv"] >= fresh):
                continue
            chg = (q["p"] / q["pc"] - 1) * 100 * side
            if chg >= 0.3:
                cands.append((chg, q.get("v") or 0, sym))
        cands.sort(reverse=True)
        mx = int(fno_num(self.cfg, "FNO_MAX_PICKS"))
        picks = [c[2] for c in cands[:mx]]
        if not picks:
            self.auto_note = "no F&O stock with a fresh live price is moving with the market side yet"
            self.auto_at = time.time()
            return
        keep = [x for x in self.acct["open"] if x not in picks]
        self.selected = picks + keep
        self.auto_why = {c[2]: f"{'up' if side > 0 else 'down'} {c[0]:.2f}% against yesterday's close - same side as the market ({'bullish' if side > 0 else 'bearish'} breadth)" for c in cands[:mx]}
        for x in list(self.sym):
            if x not in self.selected:
                self.sym.pop(x, None)
        self.started_day = today
        self.auto_at = time.time()
        self.auto_note = f"{len(picks)} stock(s) picked at {t.strftime('%H:%M')} from {len(cands)} moving with the market"
        self.save_sel()
        if self.app and getattr(self.app, "feed", None):
            threading.Thread(target=self.subscribe, daemon=True).start()

    def oi_pct(self, sym):
        """% change of the stock's current-month FUTURES open interest against yesterday's (live feed values only), or None."""
        key = self.stock_futs.get(sym)
        q = self.book.get(key) if key else {}
        oi, poi = q.get("oi"), q.get("poi")
        if oi is None or not poi:
            return None
        return (oi - poi) / poi * 100.0

    def budget_per_trade(self):
        """The most one trade may spend: what the entry sizing really allows (so a stock whose single share costs more is never picked)."""
        st, lev = fno_num(self.cfg, "FNO_CAPITAL"), max(1.0, fno_num(self.cfg, "FNO_LEVERAGE"))
        return st * lev * fno_num(self.cfg, "FNO_TRADE_PCT") / 100.0

    def sector_rank(self):
        """Average live change (vs yesterday's close) of the F&O stocks of each sector, and how many of its stocks agree. Needs enough live prices; nothing is guessed."""
        fresh, by = time.time() - 120, {}
        for sym in self.universe:
            sec = SECTOR_OF.get(sym)
            q = self.book.get(sym)
            if not sec or not (q.get("p") and q.get("pc") and q.get("src") in LIVE_SRC and q.get("recv") and q["recv"] >= fresh):
                continue
            by.setdefault(sec, []).append((sym, (q["p"] / q["pc"] - 1) * 100))
        need = int(fno_num(self.cfg, "FNO_SECTOR_MIN"))
        rows = []
        for k, v in by.items():
            if len(v) < need:
                continue
            avg = sum(c for _, c in v) / len(v)
            agree = max(sum(1 for _, c in v if c > 0), sum(1 for _, c in v if c < 0)) / len(v) * 100
            rows.append({"sector": k, "avg": round(avg, 2), "n": len(v), "agree": round(agree), "members": [m for m, _ in v]})
        rows.sort(key=lambda r: -r["avg"])
        return rows

    def _sector_cands(self, sec, side):
        """Stocks of one sector that are above yesterday's high (gainers) / below yesterday's low (losers) AND that one trade can actually afford."""
        cands, rejected, bud = [], [], self.budget_per_trade()
        for sym in sec["members"]:
            q, pdv = self.book.get(sym), self.pd.get(sym) or {}
            lvl = pdv.get("h") if side == 1 else pdv.get("l")
            chg = round((q["p"] / q["pc"] - 1) * 100, 2)
            if not lvl:
                rejected.append({"sym": sym, "why": "yesterday's high/low not available yet"})
            elif q["p"] > bud:
                rejected.append({"sym": sym, "why": f"one share costs Rs {q['p']:,.0f}, more than the Rs {bud:,.0f} one trade may use"})
            elif (side == 1 and q["p"] > lvl) or (side == -1 and q["p"] < lvl):
                cands.append({"sym": sym, "chg": chg, "level": lvl, "price": q["p"], "oi": self.oi_pct(sym)})
            else:
                rejected.append({"sym": sym, "why": f"{'not above yesterday high' if side == 1 else 'not below yesterday low'} {lvl:g} (price {q['p']:g})"})
        return cands, rejected

    def sector_pick(self, mins, t):
        """09:20: the top gaining (or top losing) SECTOR on the market side; only its stocks above yesterday's high (below yesterday's low), that one trade can afford.
        09:25: of those, the few with the biggest % rise in futures open interest. If a sector has no usable stock the next one is tried.
        Locked until the side changes (see recheck_side) or, if nothing traded by 10:00, the scan is repeated. Stocks only - no index."""
        today = t.date().isoformat()
        cutoff = lv_hm(self.cfg, "LV_CUTOFF")
        if self.pick_day == today:
            if self.pick_dir:
                again = (str(self.cfg.get("FNO_RESCAN") or FNO_DEFAULTS["FNO_RESCAN"]).strip().lower() not in ("0", "off", "no", "false") and self.rescans < 3
                         and self.acct.get("trades_today", 0) == 0 and not self.acct["open"] and 600 <= mins < cutoff - 30 and time.time() - self.auto_at > 1500)
                if not again:
                    return
                self.rescans += 1
            elif time.time() - self._scan_at < 120:
                return
        self._scan_at = time.time()
        rows = self.sector_rank()
        if len(rows) < 3:
            self.sector_info = {"status": "DATA UNAVAILABLE", "note": "not enough live prices to rank the sectors yet", "at": t.strftime("%H:%M:%S")}
            self.auto_note = self.sector_info["note"]
            return
        top, bot = rows[0], rows[-1]
        bside = self.breadth.get("side") if self.breadth.get("locked") else None
        if bside in (1, -1):
            side, why = bside, ("market side bullish (breadth) - top GAINER sector" if bside == 1 else "market side bearish (breadth) - top LOSER sector")
        elif abs(top["avg"]) >= abs(bot["avg"]):
            side, why = 1, "market side not decided - the strongest mover is the top gainer sector"
        else:
            side, why = -1, "market side not decided - the strongest mover is the top loser sector"
        if self.breadth.get("flipped"):
            why += f" (side changed at {self.breadth.get('flipped_at')})"
        need_agree = fno_num(self.cfg, "FNO_SECTOR_AGREE")
        order = [r for r in rows if (r["avg"] > 0 if side == 1 else r["avg"] < 0) and r["agree"] >= need_agree]
        order.sort(key=lambda r: -r["avg"] if side == 1 else r["avg"])
        info = {"status": "SECTOR", "side": side, "why": why, "at": t.strftime("%H:%M:%S"), "scan": self.rescans + 1,
                "ranking": [{"sector": r["sector"], "avg": r["avg"], "n": r["n"], "agree": r["agree"]} for r in rows], "candidates": [], "rejected": [], "skipped": []}
        self.sector_info = info
        if not order:
            info.update(status="NO PICK", note=f"no sector has at least {need_agree:g}% of its stocks moving {'up' if side == 1 else 'down'} - no trade from this scan")
            self.auto_note = info["note"]; self.pick_day = today; return
        need_oi = str(self.cfg.get("FNO_OI_REQUIRED") or "0").strip().lower() not in ("0", "off", "no", "false")
        top_n = int(fno_num(self.cfg, "FNO_OI_TOP"))
        chosen = None
        for sec in order[:4]:
            if self.app and getattr(self.app, "feed", None):
                self.backfill_prev(sec["members"])
            cands, rej = self._sector_cands(sec, side)
            if mins < 565:
                ok = cands
            else:
                have = sorted([c for c in cands if c["oi"] is not None and c["oi"] > 0], key=lambda c: -c["oi"])
                rest = [] if need_oi else sorted([c for c in cands if c["oi"] is None], key=lambda c: -abs(c["chg"]))
                ok = (have + rest)[:top_n]
            if ok:
                chosen = (sec, cands, rej, ok)
                break
            info["skipped"].append({"sector": sec["sector"], "avg": sec["avg"], "why": "no stock passes yesterday's high/low, affordability and open interest" if mins >= 565 else "no stock passes yesterday's high/low and affordability"})
        if not chosen:
            info.update(status="NO PICK", sector=order[0]["sector"], avg=order[0]["avg"], note=f"{len(order[:4])} sector(s) tried - no affordable stock above yesterday's high / below yesterday's low with rising open interest - no trade from this scan")
            self.auto_note = info["note"]; self.pick_day = today; self.selected = [x for x in self.acct["open"]]; self.pick_dir = {}; self.save_sel()
            return
        sec, cands, rej, picks = chosen
        info.update(sector=sec["sector"], avg=sec["avg"], candidates=cands, rejected=rej)
        if mins < 565:
            info["status"] = "SHORTLIST"
            info["note"] = f"{sec['sector']}: {len(cands)} affordable stock(s) pass yesterday's {'high' if side == 1 else 'low'}; the open-interest check runs at 09:25"
            self.auto_note = info["note"]
            return
        for c in picks:
            c["confirmed"] = c["oi"] is not None
        info.update(status="PICKED", picks=[c["sym"] for c in picks], note=f"{sec['sector']} ({'gainers' if side == 1 else 'losers'}): {len(picks)} stock(s) kept at {t.strftime('%H:%M')} by open-interest change")
        self.pick_dir = {c["sym"]: side for c in picks}
        self.selected = [c["sym"] for c in picks] + [x for x in self.acct["open"] if x not in self.pick_dir]
        self.auto_why = {c["sym"]: (f"{sec['sector']} sector {sec['avg']:+.2f}%; {'above yesterday high' if side == 1 else 'below yesterday low'}; futures OI {c['oi']:+.1f}%" if c["oi"] is not None
                                     else f"{sec['sector']} sector {sec['avg']:+.2f}%; {'above yesterday high' if side == 1 else 'below yesterday low'}; OI NOT CONFIRMED (no OI data)") for c in picks}
        for x in list(self.sym):
            if x not in self.selected:
                self.sym.pop(x, None)
        self.pick_day, self.started_day, self.auto_at = today, today, time.time()
        self.auto_note = info["note"]
        self.save_sel()
        if self.app and getattr(self.app, "feed", None):
            threading.Thread(target=self.subscribe, daemon=True).start()

    def recheck_side(self, mins):
        """The 09:20 side is not frozen for the day any more. Every 5 minutes the advances/declines count is repeated (and written to fnoblog_<day>.json for the review).
        If the OPPOSITE side shows on FNO_FLIP_CHECKS checks in a row, the side changes and the sector scan starts again. Open trades are left alone."""
        b = self.breadth
        if not b.get("locked") or mins < 575 or time.time() - self._blog_at < 300:
            return
        self._blog_at = time.time()
        up, dn, flat, n = self.count_breadth()
        tot = len(self.universe)
        if not tot or n / tot * 100 < fno_num(self.cfg, "FNO_BREADTH_COVER"):
            return
        pct = up / n * 100
        nm = self.market_dir()[1]
        self.blog.append({"t": now().strftime("%H:%M"), "pct_up": round(pct, 1), "up": up, "down": dn, "nifty": None if nm is None else round(nm, 2)})
        try:
            json.dump(self.blog, open(os.path.join(HOME, f"fnoblog_{self.day}.json"), "w"))
        except OSError:
            pass
        if str(self.cfg.get("FNO_FLIP") or FNO_DEFAULTS["FNO_FLIP"]).strip().lower() in ("0", "off", "no", "false") or mins >= lv_hm(self.cfg, "LV_CUTOFF"):
            return
        new = 1 if pct >= fno_num(self.cfg, "FNO_BREADTH_BULL") else -1 if pct <= fno_num(self.cfg, "FNO_BREADTH_BEAR") else 0
        self.flip_cnt = self.flip_cnt + 1 if (new != 0 and new != b.get("side")) else 0
        if self.flip_cnt >= int(fno_num(self.cfg, "FNO_FLIP_CHECKS")) and self.flip_n < int(fno_num(self.cfg, "FNO_FLIP_MAX")):
            old, at = b.get("side"), now().strftime("%H:%M")
            self.flip_n, self.flip_cnt = self.flip_n + 1, 0
            b.update(side=new, flipped=True, flipped_at=at, pct_up=round(pct, 1), up=up, down=dn, flat=flat, counted=n,
                     note=f"side changed {at}: {pct:.0f}% of F&O stocks advancing on {int(fno_num(self.cfg, 'FNO_FLIP_CHECKS'))} checks in a row (09:20 said {'bullish' if old == 1 else 'bearish' if old == -1 else 'undecided'})")
            self.pick_day, self.pick_dir, self._scan_at = None, {}, 0.0
            self.selected = [x for x in self.acct["open"]]
            self.sector_info = {"status": "SIDE CHANGED", "note": b["note"], "at": at}
            self.auto_note = b["note"]
            self.save_sel()

    def save_daily_hl(self, mins):
        """After the close the day's real high/low/close of every F&O stock is kept on the laptop: tomorrow's 'yesterday high/low' then needs no internet call."""
        today = self.day
        if mins < 931 or self.hl_saved == today or now().weekday() >= 5:
            return
        hl, fresh = {}, time.time() - 3 * 3600
        for sym in self.universe:
            q = self.book.get(sym)
            if q.get("h") and q.get("l") and q.get("p") and q.get("recv") and q["recv"] >= fresh and q.get("src") in LIVE_SRC:
                hl[sym] = {"h": q["h"], "l": q["l"], "c": q["p"]}
        if len(hl) >= 0.5 * max(1, len(self.universe)):
            try:
                json.dump({"day": today, "hl": hl}, open(os.path.join(HOME, "daily_hl.json"), "w"))
                self.hl_saved = today
            except OSError:
                pass

    def load_daily_hl(self):
        try:
            d = json.load(open(os.path.join(HOME, "daily_hl.json")))
            if d.get("day") and d["day"] < self.day and (dt.date.fromisoformat(self.day) - dt.date.fromisoformat(d["day"])).days <= 5:
                return d["day"], d.get("hl") or {}
        except Exception:  # noqa
            pass
        return None, {}

    def save_sel(self):
        try:
            os.makedirs(HOME, exist_ok=True)
            json.dump({"symbols": self.selected, "started_day": self.started_day, "pinned_day": self.pinned_day, "stopped_day": self.stopped_day,
                       "pick_day": self.pick_day, "dir": self.pick_dir, "sector_info": self.sector_info}, open(self.sel_path, "w"))
        except OSError:
            pass

    def running(self):
        return self.started_day == now().date().isoformat()

    def reset_day(self, day):
        super().reset_day(day)
        self.pd, self.pd_at = {}, {}
        self.breadth = {"status": "WAITING", "side": None, "note": "the advances/declines count is taken at 09:20"}
        try:
            b = json.load(open(os.path.join(HOME, f"fnob_{day}.json")))
            if isinstance(b, dict) and b.get("locked"):
                self.breadth = b
        except Exception:  # noqa
            pass

    # ---- market breadth (advances vs declines across ALL F&O stocks) and yesterday's high/low
    def breadth_on(self):
        return fno_num(self.cfg, "FNO_BREADTH") > 0

    def count_breadth(self):
        up = dn = flat = n = 0
        fresh = time.time() - 300
        for s in self.universe:
            q = self.book.get(s)
            if not (q.get("p") and q.get("pc") and q.get("src") in LIVE_SRC and q.get("recv") and q["recv"] >= fresh):
                continue
            n += 1
            if q["p"] > q["pc"]:
                up += 1
            elif q["p"] < q["pc"]:
                dn += 1
            else:
                flat += 1
        return up, dn, flat, n

    def update_breadth(self, mins):
        """Taken at 09:20 and then fixed for the day. Never guessed: with too few live prices it says DATA UNAVAILABLE and the desk falls back to NIFTY's direction."""
        if self.breadth.get("locked"):
            return
        if not self.breadth_on():
            self.breadth = {"status": "OFF", "side": None, "note": "breadth check is switched off (FNO_BREADTH=0) - NIFTY's direction is used"}
            return
        if mins < 560:
            self.breadth = {"status": "WAITING", "side": None, "note": "the advances/declines count is taken at 09:20"}
            return
        up, dn, flat, n = self.count_breadth()
        tot = len(self.universe)
        need = fno_num(self.cfg, "FNO_BREADTH_COVER")
        if not tot or n / tot * 100 < need:
            self.breadth = {"status": "DATA UNAVAILABLE", "side": None, "up": up, "down": dn, "flat": flat, "counted": n, "universe": tot,
                            "note": f"only {n} of {tot} F&O stocks have a live price (need {need:g}%) - NIFTY's direction is used instead"}
            return
        pct = up / n * 100
        side = 1 if pct >= fno_num(self.cfg, "FNO_BREADTH_BULL") else -1 if pct <= fno_num(self.cfg, "FNO_BREADTH_BEAR") else 0
        at = now().strftime("%H:%M:%S")
        self.breadth = {"status": "OK", "locked": True, "side": side, "up": up, "down": dn, "flat": flat, "counted": n, "universe": tot, "pct_up": round(pct, 1), "at": at,
                        "late": mins >= 575, "note": ("counted at " + at + " because live prices for the F&O stocks were not ready at 09:20" if mins >= 575 else "counted at 09:20")}
        try:
            os.makedirs(HOME, exist_ok=True)
            json.dump(self.breadth, open(os.path.join(HOME, f"fnob_{self.day}.json"), "w"))
        except OSError:
            pass

    def breadth_text(self):
        b = self.breadth
        if b.get("locked"):
            sd = {1: "BULLISH - only buys are considered", -1: "BEARISH - only sells are considered", 0: "UNDECIDED - no trade today"}[b["side"]]
            return f"{b['up']} advancing, {b['down']} declining, {b['flat']} unchanged of {b['counted']} F&O stocks ({b['pct_up']:g}% up, {b['note']}): {sd}"
        return f"{b.get('status', 'WAITING')}: {b.get('note', '')}"

    def subscribe_all(self):
        """All F&O stocks on the live feed so the advances/declines count has real prices. Sent in small batches."""
        app = self.app
        if not app or app.broker != "SHOONYA" or not getattr(app, "feed", None) or not hasattr(app.feed, "add_tokens"):
            return
        self.sub_all_day = now().date().isoformat()
        try:
            toks = sh_symbol_tokens(app.req, self.universe)
        except Exception as e:  # noqa
            self.breadth_sub = "could not read Shoonya's symbol list: " + scrub(e, self.cfg)
            return
        have = set(app.tokens.values())
        more = {tok: s for s, tok in toks.items() if tok and s not in have}
        items = list(more.items())
        for i in range(0, len(items), 40):
            chunk = dict(items[i:i + 40])
            app.feed.add_tokens(chunk)
            app.tokens.update(chunk)
            time.sleep(0.3)
        try:                                                                      # current-month futures of every F&O stock: their open interest is the 09:25 confirmation
            fs = getattr(app, "stock_futs_master", None) or {}
            more_f = {}
            for u in self.universe:
                live = sorted((f for f in fs.get(u, []) if f["expiry"] >= now().date()), key=lambda f: f["expiry"])[:2]
                if len(live) > 1 and (live[0]["expiry"] - now().date()).days <= 2:       # expiry week: positions roll over, so the near month's OI change means nothing - use the next month
                    live = live[1:]
                live = live[:1]
                if live:
                    key = fut_sym(u, live[0]["expiry"].isoformat())
                    self.stock_futs[u] = key
                    more_f[f"NFO|{live[0]['token']}"] = key
            items = list(more_f.items())
            for i in range(0, len(items), 40):
                app.feed.add_tokens(dict(items[i:i + 40])); time.sleep(0.3)
        except Exception as e:  # noqa
            self.errors.append(f"futures subscription: {scrub(e, self.cfg)}"[:200])
        miss = [s for s in self.universe if not toks.get(s)]
        self.breadth_sub = f"{len(toks) - len(miss)} of {len(self.universe)} F&O stocks on the live feed" + (f" ({len(miss)} not found on Shoonya)" if miss else "")

    def backfill_prev(self, syms):
        """Yesterday's real high/low/close from Shoonya's 1-minute history of the last trading day (walks back over weekends/holidays). Rate-limited."""
        app = self.app
        fday, fhl = self.load_daily_hl()
        if fhl and (not app or not getattr(app, "feed", None) or not hasattr(app.feed, "tpseries") or not app.sh_auth or not app.sh_auth.session):
            for s in syms:
                if s not in self.pd and fhl.get(s):
                    self.pd[s] = {"h": fhl[s]["h"], "l": fhl[s]["l"], "c": fhl[s]["c"], "for_day": fday, "bars": 0, "src": "saved at yesterday's close"}
        if not app or not getattr(app, "feed", None) or not hasattr(app.feed, "tpseries") or not app.sh_auth or not app.sh_auth.session:
            return 0
        n = 0
        d0 = dt.date.fromisoformat(self.day)
        for s in syms:
            if s in self.pd or time.time() - self.pd_at.get(s, 0) < 900:
                continue
            if fhl.get(s):                                               # kept from yesterday's close: no internet call needed
                self.pd[s] = {"h": fhl[s]["h"], "l": fhl[s]["l"], "c": fhl[s]["c"], "for_day": fday, "bars": 0, "src": "saved at yesterday's close"}
                n += 1
                continue
            ins = instrument_of(app, s)
            if not ins:
                continue
            self.pd_at[s] = time.time()
            try:
                for back in range(1, 8):
                    d = d0 - dt.timedelta(days=back)
                    if d.weekday() >= 5:
                        continue
                    st = dt.datetime.combine(d, dt.time(9, 15), IST).timestamp()
                    et = dt.datetime.combine(d, dt.time(15, 30), IST).timestamp()
                    bars = app.feed.tpseries(ins[0], ins[1], st, et)
                    time.sleep(1.1)                                      # stay under Shoonya's documented rate limit
                    if bars:
                        self.pd[s] = {"h": max(b[2] for b in bars), "l": min(b[3] for b in bars), "c": bars[-1][4], "for_day": d.isoformat(), "bars": len(bars)}
                        n += 1
                        break
                else:
                    self.errors.append(f"{s}: no trading-day history found for yesterday's high/low")
            except Exception as e:  # noqa
                self.errors.append(f"{s}: yesterday's high/low not available ({scrub(e, self.cfg)})"[:200])
        return n

    def refresh_universe(self, http):
        """Once a day: the real current F&O stock list from the exchange master (falls back to the built-in list)."""
        today = now().date().isoformat()
        if self.universe_day == today:
            return
        self.universe_day = today
        try:
            m = fno_master_stocks(http)
            if len(m) >= 100:
                self.universe, self.lots, self.universe_src = sorted(m), m, f"Shoonya NFO master {today} ({len(m)} stocks)"
        except Exception as e:  # noqa
            self.errors.append(f"F&O list: {scrub(e, self.cfg)}"[:200])

    def watch_syms(self):
        return list(dict.fromkeys(self.selected + list(self.acct["open"])))

    # ---- commands from the portal / local screen (paper only)
    def command(self, path, body):
        body = body if isinstance(body, dict) else {}
        if path == "/fno/select":
            want = []
            for s in body.get("symbols") or []:
                s = str(s).strip().upper()
                if s and s not in want:
                    want.append(s)
            bad = [s for s in want if s not in self.universe]
            if bad:
                return {"ok": False, "msg": "not in the F&O list: " + ", ".join(bad[:8])}
            mx = int(fno_num(self.cfg, "FNO_MAX_PICKS"))
            if len(want) > mx:
                return {"ok": False, "msg": f"choose at most {mx} stocks (Shoonya limits how fast history can be loaded)"}
            keep = [s for s in self.acct["open"] if s not in want]       # a stock with an open paper position can not be dropped
            self.selected = (want + keep)[:max(mx, len(want) + len(keep))]
            self.pinned_day = now().date().isoformat()                    # your own list: auto-choosing is off for today
            for s in list(self.sym):
                if s not in self.selected:
                    self.sym.pop(s, None)
            self.save_sel()
            threading.Thread(target=self.subscribe, daemon=True).start()
            return {"ok": True, "selected": self.selected, "msg": f"{len(self.selected)} stock(s) selected" + (f" ({', '.join(keep)} kept: open position)" if keep else "")}
        if path == "/fno/start":
            if not self.selected:
                return {"ok": False, "msg": "choose at least one stock first"}
            self.started_day = now().date().isoformat()
            self.stopped_day = None
            self.save_sel()
            if self.app:
                self.app.journal.add("FNO_START", f"F&O desk started (paper) on {len(self.selected)} stock(s)", source="user")
            return {"ok": True, "msg": "started for today - it trades paper money only, and must be started again each day"}
        if path == "/fno/stop":
            self.started_day, self.stopped_day = None, now().date().isoformat()
            self.save_sel()
            return {"ok": True, "msg": "stopped - no new entries; open paper positions are still managed"}
        if path == "/fno/auto":
            self.pinned_day = self.stopped_day = None
            self.auto_at = 0.0
            self.save_sel()
            return {"ok": True, "msg": "AUTO is back on - the desk chooses the F&O stocks itself after the 09:20 market side"}
        return {"ok": False, "msg": "unknown command"}

    def subscribe(self):
        """Adds the chosen stocks to the live Shoonya feed without reconnecting."""
        app = self.app
        if not app or app.broker != "SHOONYA" or not getattr(app, "feed", None):
            self.sub_msg = "live feed is not Shoonya - cannot add stocks"
            return
        try:
            toks = sh_symbol_tokens(app.req, self.watch_syms())
        except Exception as e:  # noqa
            self.sub_msg = "could not read Shoonya's symbol list: " + scrub(e, self.cfg)
            return
        have = set(app.tokens.values())
        more = {tok: s for s, tok in toks.items() if tok and s not in have}
        self.sub_missing = [s for s in self.watch_syms() if not toks.get(s)]
        if more:
            if hasattr(app.feed, "add_tokens"):
                app.feed.add_tokens(more)
            app.tokens.update(more)
        self.sub_msg = f"subscribed {len(more)} new, {len(toks) - len(more)} already on the feed" + (f"; not found on Shoonya: {', '.join(self.sub_missing)}" if self.sub_missing else "")

    # ---- decisions
    def smart_for(self, sym):
        cs = [c for c in self.candles5(sym) if c["t"] + 300 <= time.time()]
        s = fno_smart_money(cs)
        self.smart[sym] = s
        return s

    def score_setup(self, sym, S, mdir, mchg):
        st = S["setup"]
        long_ = st["side"] == "CALL"
        q = self.book.get(sym)
        px = q.get("p")
        sch = (q["p"] / q["pc"] - 1) * 100 if q.get("p") and q.get("pc") else None
        risk_pct = st["risk"] / st["entry"] * 100
        mean_v = S.get("obs_mean_vol") or 1
        vr = st["confirm_vol"] / max(1, mean_v)
        cs = [c for c in self.candles5(sym) if c["t"] + 300 <= time.time()]
        vw = (fno_vwap(cs) or [None])[-1]
        sm = self.smart_for(sym)
        want = "BUY" if long_ else "SELL"
        parts = {"base rules passed": 20,
                 "volume expansion": max(0, min(25, round((vr - 1) / 2 * 25))),
                 "tight stop": max(0, min(20, round((fno_num(self.cfg, "FNO_MAX_STOP_PCT") - risk_pct) / 0.6 * 20))),
                 "stronger/weaker than NIFTY": max(0, min(20, round(abs(sch - mchg) / 1.0 * 20))) if sch is not None and mchg is not None else 0,
                 "price on the right side of VWAP": 15 if vw and px and ((long_ and px > vw) or (not long_ and px < vw)) else 0,
                 "big players agree": 20 if sm["bias"] == want else (-15 if sm["bias"] not in ("NEUTRAL", want) else 0)}
        score = max(0, min(100, sum(parts.values())))
        S["score"], S["score_parts"], S["smart"] = score, parts, {"bias": sm["bias"], "text": sm["text"], "suspicious": sm["suspicious"]}
        pd_line = None
        if fno_num(self.cfg, "FNO_USE_PDHL") > 0:
            lvl = self.pd.get(sym)
            d_open = dt.datetime.combine(dt.date.fromisoformat(self.day), dt.time(9, 15), IST).timestamp()
            first3 = [c for c in cs if d_open <= c["t"] < d_open + 900]
            if not lvl:
                S.update(state="REJECTED", reason="yesterday's high/low: DATA UNAVAILABLE (Shoonya history for the last trading day was not loaded) - the rule cannot be checked, so no trade")
                return
            if len(first3) < 3:
                S.update(state="REJECTED", reason="the 3 opening candles are not all available, so they cannot be compared with yesterday's high/low")
                return
            closes = [c["c"] for c in first3]
            ok = all(x > lvl["h"] for x in closes) if long_ else all(x < lvl["l"] for x in closes)
            cl = ", ".join(f"{x:.2f}" for x in closes)
            if not ok:
                S.update(state="REJECTED", reason=f"the 3 opening candles did not all close {'above yesterday' + chr(39) + 's high ' + format(lvl['h'], '.2f') if long_ else 'below yesterday' + chr(39) + 's low ' + format(lvl['l'], '.2f')} (closes {cl}) - no clean break of yesterday's range")
                return
            pd_line = f"Yesterday's high {lvl['h']:.2f} / low {lvl['l']:.2f} ({lvl['for_day']}): the 3 opening candles closed at {cl}, all {'above the high' if long_ else 'below the low'} - a clean break of yesterday's range."
        if risk_pct < fno_num(self.cfg, "FNO_MIN_STOP_PCT"):
            S.update(state="REJECTED", reason=f"stop is only {risk_pct:.2f}% away - normal 5-minute noise and charges would take it (minimum {fno_num(self.cfg, 'FNO_MIN_STOP_PCT')}%)")
            return
        if sm["bias"] not in ("NEUTRAL", want) and sm["suspicious"]:
            S.update(state="REJECTED", reason=f"big players are moving the OTHER way ({sm['text']}) - a likely trap for {'buyers' if long_ else 'sellers'}")
            return
        c = next((x for x in cs if x["t"] == st["confirm_t"]), None)
        hm = dt.datetime.fromtimestamp(st["confirm_t"], IST).strftime("%H:%M")
        ref = S.get("ref") or {}
        why = [f"Reference candle {dt.datetime.fromtimestamp(ref.get('t', 0), IST).strftime('%H:%M')}: the quietest of the first three 5-minute candles (volume {ref.get('v', 0):,}), range {ref.get('l', 0):.2f} - {ref.get('h', 0):.2f}.",
               f"The {hm} candle CLOSED {'above' if long_ else 'below'} it" + (f" at {c['c']:.2f}" if c else "") + f" on {vr:.1f}x the opening average volume - a real break, not a wick.",
               f"NIFTY is {'bullish' if mdir == 1 else 'bearish'} ({mchg:+.2f}%) and this stock is {'stronger' if long_ else 'weaker'} ({sch:+.2f}%)." if sch is not None and mchg is not None else "Market direction agrees.",
               (f"Price {px:.2f} is {'above' if long_ else 'below'} VWAP {vw:.2f}." if vw and px and parts["price on the right side of VWAP"] else (f"Price is on the wrong side of VWAP {vw:.2f} (no points)." if vw else "VWAP unavailable (no volume yet).")),
               f"Big-player read: {sm['text']}.",
               f"Stop = the reference candle's opposite end ({st['stop']:.2f}, only {risk_pct:.2f}% away); target 1:{fno_num(self.cfg, 'FNO_RR'):g} = {st['entry'] + (1 if long_ else -1) * st['risk'] * fno_num(self.cfg, 'FNO_RR'):.2f}.",
               f"Quality score {score}/100 (needs {fno_num(self.cfg, 'FNO_MIN_SCORE'):g}): " + ", ".join(f"{k} {v:+d}" for k, v in parts.items()) + "."]
        extra = [("Market side: " + self.breadth_text() + ".") if self.breadth.get("locked") else
                 f"Breadth: {self.breadth.get('status')} - {self.breadth.get('note', '')}. Market side taken from NIFTY ({mchg:+.2f}%) instead." if mchg is not None else
                 f"Breadth: {self.breadth.get('status')} - {self.breadth.get('note', '')}."]
        if pd_line:
            extra.append(pd_line)
        why[1:1] = extra
        S["why"] = why

    def manage(self, sym, p, ts_exit=False):
        o = self.acct["open"].get(sym)
        sc = (o or {}).get("score")
        n0 = len(self.acct["closed"])
        super().manage(sym, p, ts_exit)
        if len(self.acct["closed"]) > n0:
            self.acct["closed"][-1]["score"] = sc
            self.save()

    @staticmethod
    def _bucket(r):
        r = (r or "").lower()
        for key, name in (("yesterday", "yesterday's high/low rule"), ("opening candles", "yesterday's high/low rule"), ("market direction", "against the market side"),
                          ("below the", "quality score under the minimum"), ("other way", "big players moving the other way"), ("noise", "stop too small (noise)"),
                          ("already took", "3-trade limit already used"), ("charges", "charges too high for the target"), ("daily loss", "daily loss limit"),
                          ("max open", "max open positions"), ("cutoff", "after the entry cutoff"), ("afford", "not enough free money")):
            if key in r:
                return name
        return "other"

    def eod_report(self):
        """Plain-language review built ONLY from today's real paper numbers. Ideas to test, never conclusions: one day is a tiny sample."""
        t = now()
        final = t.hour * 60 + t.minute >= 930
        cl = list(self.acct["closed"])
        n = len(cl)
        gross = round(sum(x.get("gross", 0) for x in cl), 2)
        ch = round(sum(x.get("charges", 0) for x in cl), 2)
        net = round(sum(x.get("net", 0) for x in cl), 2)
        wins = [x for x in cl if x.get("net", 0) > 0]
        rs = []
        for x in cl:
            ra = x.get("risk_amount") or 0
            rs.append(round(x.get("gross", 0) / ra, 2) if ra else None)
        counts, states = {}, {}
        for s, S in self.sym.items():
            st = S.get("state") or "NOT SCANNED YET"
            states[st] = states.get(st, 0) + 1
            if st == "REJECTED":
                b = self._bucket(S.get("reason"))
                counts[b] = counts.get(b, 0) + 1
        tips = []

        def minutes(iso):
            try:
                d = dt.datetime.fromisoformat(iso)
                return d.hour * 60 + d.minute
            except (TypeError, ValueError):
                return None
        if n == 0 and not self.acct["open"]:
            top = sorted(counts.items(), key=lambda kv: -kv[1])[:3]
            tips.append({"title": "No trade so far", "text": "Nothing passed every rule" + (": the biggest blockers were " + ", ".join(f"{k} ({v})" for k, v in top) + "." if top else ".") + " Taking no trade is a valid result for this strategy; it only trades the best 3 setups."})
        if n:
            scored = sorted([(x.get("score"), x, r) for x, r in zip(cl, rs) if x.get("score") is not None], key=lambda a: -a[0])
            if len(scored) >= 2:
                tips.append({"title": "Score against result", "text": "By score: " + ", ".join(f"{x['sym']} {sc} -> {'%+.1fR' % r if r is not None else 'n/a'} ({x['exit_reason']})" for sc, x, r in scored) + ". This is only a first look: it needs many days before it says whether higher scores really do better."})
            fast = [x for x in cl if x.get("exit_reason") == "STOP" and minutes(x.get("opened")) is not None and minutes(x.get("closed")) is not None and minutes(x["closed"]) - minutes(x["opened"]) <= 15]
            if fast:
                tips.append({"title": "Quick stop-outs", "text": f"{len(fast)} trade(s) ({', '.join(x['sym'] for x in fast)}) hit the stop within 15 minutes of entry. Open their charts: if the breakout candle closed only just above the line, a stricter close rule is an idea to test over many days."})
            late = [x for x in cl if (minutes(x.get("opened")) or 0) >= 630]
            if late and len(late) < n:
                ln, en_ = sum(x["net"] for x in late), sum(x["net"] for x in cl if x not in late)
                tips.append({"title": "Late entries", "text": f"{len(late)} of {n} trade(s) were entered after 10:30 and made Rs {ln:+.0f}; the earlier ones made Rs {en_:+.0f}. If late entries keep lagging over many days, an earlier cutoff (FNO_CUTOFF) or a time stop is worth testing."})
            elif late:
                tips.append({"title": "Late entries", "text": f"All {n} trade(s) were entered after 10:30 (net Rs {sum(x['net'] for x in late):+.0f}). Watch whether later entries do worse over many days."})
            if gross > 0 and ch / gross * 100 > 25:
                tips.append({"title": "Charges", "text": f"Charges were Rs {ch:.0f}, which is {ch / gross * 100:.0f}% of the day's gross profit (Rs {gross:.0f}). Every trade pays its charges win or lose, so setups with a small target are barely worth taking."})
            elif gross <= 0 and ch > 0:
                tips.append({"title": "Charges", "text": f"Charges were Rs {ch:.0f} on a gross result of Rs {gross:.0f}."})
            open_ = [x for x in cl if x.get("exit_reason") == "SQUARE-OFF"]
            if open_:
                tips.append({"title": "Held to square-off", "text": f"{', '.join(x['sym'] for x in open_)} reached neither stop nor target and was closed at the end of the day (net Rs {sum(x['net'] for x in open_):+.0f}). Money was tied up for hours; note how often this happens."})
        if counts:
            tips.append({"title": "What blocked other stocks", "text": ", ".join(f"{k}: {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])) + ". If one filter blocks nearly everything for many days, review that filter."})
        b = self.breadth
        mc = getattr(self, "mchg", None)
        if b.get("locked") and mc is not None and b.get("side") in (1, -1):
            agree = (b["side"] > 0) == (mc > 0)
            tips.append({"title": "Market side check", "text": f"Breadth said {'BULLISH' if b['side'] > 0 else 'BEARISH'} ({b['pct_up']:g}% advancing) and NIFTY is {mc:+.2f}% so far: the side {'agreed with' if agree else 'DISAGREED with'} NIFTY's move{'' if final else ' (the day is not over)'}."})
        elif b.get("status") in ("DATA UNAVAILABLE", "WAITING") and self.running():
            tips.append({"title": "Market side", "text": f"Breadth was not counted ({b.get('note', '')}), so NIFTY's direction decided the side."})
        ck = self.checks()
        nohist = [c["sym"] for c in ck if not c["history"] or c.get("pdh") is None]
        if ck and nohist:
            tips.append({"title": "Data problems", "text": f"{len(nohist)} of {len(ck)} chosen stock(s) were missing candle history or yesterday's high/low ({', '.join(nohist[:6])}), so they could not trade. Fix the data before judging the strategy."})
        tips.append({"title": "Be careful", "text": "One day and a few trades prove nothing. Do not change a rule after one day; look for the same pattern across about 20 trading days. Paper results leave out real-market slippage and missed fills."})
        return {"final": final, "day": self.day, "trades": n, "wins": len(wins), "losses": n - len(wins), "gross": gross, "charges": ch, "net": net,
                "avg_r": round(sum(r for r in rs if r is not None) / max(1, len([r for r in rs if r is not None])), 2) if any(r is not None for r in rs) else None,
                "r_list": rs, "open_positions": len(self.acct["open"]), "blockers": counts, "states": states, "tips": tips,
                "note": "Built from this runner's own paper numbers. Rejection counts only cover the time the runner stayed on."}

    def enter(self, sym, S):
        st = S["setup"]
        slip = lv_num(self.cfg, "LV_SLIP_BPS") / 10000.0
        long_ = st["side"] == "CALL"
        px = st["entry"] * (1 + slip if long_ else 1 - slip)
        risk = abs(px - st["stop"])
        start = self.acct["start"]
        lev = fno_num(self.cfg, "FNO_LEVERAGE")
        used = sum(o["entry"] * o["qty"] for o in self.acct["open"].values())
        free = max(0.0, min(start * lev * 0.95 - used, start * lev * fno_num(self.cfg, "FNO_TRADE_PCT") / 100.0))     # one trade may use only its share, so 3 can be open together
        pot = pot_of(self)
        if pot is not None and pot.on():
            g = pot.gate("fnodesk", sym, "LONG" if long_ else "SHORT")
            if g:
                S.update(state="REJECTED", reason=g); return
            free = min(free, pot.room() * 0.98)
        q_risk = int(start * lv_num(self.cfg, "LV_RISK_PCT") / 100.0 // risk) if risk > 0 else 0
        q_cap = int(free // px)
        qty = min(q_risk, q_cap)
        if qty < 1:
            S.update(state="REJECTED", reason=f"cannot afford even 1 share with the free {'margin' if lev > 1 else 'money'} (Rs {free:,.0f}) at {px:.2f}" if q_cap < 1 else "position size is 0 at the allowed risk")
            return
        rr = lv_num(self.cfg, "LV_RR")
        tgt = px + (risk * rr if long_ else -risk * rr)
        fee = self.cost("BUY" if long_ else "SELL", px, qty)
        rt = fee + self.cost("SELL" if long_ else "BUY", tgt, qty)
        reward = risk * rr * qty
        if reward > 0 and rt / reward * 100 > fno_num(self.cfg, "FNO_MAX_COST_PCT"):
            S.update(state="REJECTED", reason=f"charges (about Rs {rt:.0f}) would eat {rt / reward * 100:.0f}% of the Rs {reward:.0f} target profit - not worth it at this size")
            return
        self.acct["cash"] += (-px * qty if long_ else px * qty) - fee
        why = list(S.get("why") or []) + [f"Size: allowed risk Rs {start * lv_num(self.cfg, 'LV_RISK_PCT') / 100:.0f}, stop distance {risk:.2f}/share -> {q_risk} by risk, {q_cap} by free {'margin' if lev > 1 else 'money'} -> bought {qty}. If stopped you lose about Rs {risk * qty:.0f}; at the target you make about Rs {reward:.0f} (before charges Rs {rt:.0f})."]
        self.acct["open"][sym] = {"sym": sym, "side": st["side"], "dir": "LONG" if long_ else "SHORT", "qty": qty, "entry": round(px, 2), "stop": st["stop"], "target": round(tgt, 2),
                                  "targets": st["t"], "rr": rr, "risk_amount": round(risk * qty, 2), "reward_amount": round(reward, 2), "entry_fee": fee, "score": S.get("score"),
                                  "risk_ps": round(risk, 4), "trail": 1 if fno_num(self.cfg, "FNO_TRAIL_ON") >= 0.5 else 0, "max_r": 0.0,
                                  "opened": now().isoformat(timespec="seconds"), "reason": S["reason"], "why": why}
        self.acct["trades_today"] += 1
        S["taken"] = True
        S.update(state="IN TRADE", reason=f"paper {'long' if long_ else 'short'} {qty} @ {px:.2f}, stop {st['stop']:.2f}, target {tgt:.2f}")
        self.save()

    def step(self, market="OPEN"):
        t = now()
        if t.date().isoformat() != self.day:
            self.reset_day(t.date().isoformat())
        ts = time.time()
        if market != "OPEN" or t.weekday() >= 5:
            self.last_scan = {"at": t.strftime("%H:%M:%S"), "note": f"market {market} - idle"}
            return
        mins = t.hour * 60 + t.minute
        for sym in list(self.acct["open"]):
            q = self.book.get(sym)
            if q.get("p") and q.get("src") in LIVE_SRC:
                self.manage(sym, q["p"], ts_exit=mins >= lv_hm(self.cfg, "LV_SQUAREOFF"))
        if ts - getattr(self, "_last", 0) < 2:
            return
        self._last = ts
        mdir, mchg = self.market_dir()
        try:
            self.update_breadth(mins)
            self.recheck_side(mins)
            self.save_daily_hl(mins)
        except Exception as e:  # noqa
            self.errors.append(f"breadth: {scrub(e, self.cfg)}"[:200])
        if self.breadth.get("locked"):
            mdir, self.side_src = self.breadth["side"], "breadth"
        else:
            self.side_src = "NIFTY"
        self.mdir, self.mchg = mdir, mchg
        setups, n = [], 0
        for sym in self.watch_syms():
            try:
                sdir = self.pick_dir.get(sym, mdir)                                    # a sector pick trades its own side
                S = self.scan_symbol(sym, sdir, mchg, ts)
                n += 1
                if S.get("state") == "SETUP" and sym not in self.acct["open"]:
                    self.score_setup(sym, S, sdir, mchg)
                    if S.get("state") == "SETUP":
                        setups.append((S.get("score", 0), sym, S))
                elif S.get("state") in ("WATCHING", "OBSERVING", "NO SETUP", "TRADED"):
                    self.smart_for(sym)
            except Exception as e:  # noqa
                self.errors.append(f"{sym}: {e}"[:200])
        today_net = sum(x["net"] for x in self.acct["closed"])
        for score, sym, S in sorted(setups, key=lambda x: -x[0]):               # best setup first: only the strongest use the 3 daily trades
            if not self.running():
                S.update(state="SETUP", reason=S["reason"].split(" | ")[0] + " | algo is NOT started - press Start to let it trade")
            elif today_net <= -self.acct["start"] * fno_num(self.cfg, "FNO_MAX_DAILY_LOSS_PCT") / 100.0:
                S.update(state="REJECTED", reason="daily loss limit reached - no more trades today")
            elif self.acct["trades_today"] >= lv_num(self.cfg, "LV_MAX_TRADES"):
                S.update(state="REJECTED", reason=f"already took the {int(lv_num(self.cfg, 'LV_MAX_TRADES'))} trades allowed today")
            elif len(self.acct["open"]) >= lv_num(self.cfg, "LV_MAX_POS"):
                S.update(state="REJECTED", reason="max open positions reached")
            elif mins >= lv_hm(self.cfg, "LV_CUTOFF"):
                S.update(state="REJECTED", reason="after the entry cutoff")
            elif score < fno_num(self.cfg, "FNO_MIN_SCORE"):
                S.update(state="REJECTED", reason=f"quality score {score} is below the {fno_num(self.cfg, 'FNO_MIN_SCORE'):g} needed - only the very best setups are traded")
            elif not self.live_ok(sym):
                S.update(state="WAITING", reason="setup valid but the price is not live/fresh - entry refused")
            else:
                self.enter(sym, S)
        self.last_scan = {"at": t.strftime("%H:%M:%S"), "scanned": n, "market_dir": mdir, "nifty_chg": round(mchg, 3) if mchg is not None else None, "setups": len(setups)}

    def checks(self):
        """Plain-language proof that it is working, per stock."""
        out = []
        for s in self.watch_syms():
            q = self.book.get(s)
            age = round(time.time() - q["recv"], 1) if q.get("recv") else None
            n5 = (self.sym.get(s) or {}).get("candles_seen")
            lv = self.pd.get(s) or {}
            out.append({"sym": s, "price": q.get("p"), "live": q.get("src") in LIVE_SRC, "tick_age_s": age, "history": s in self.hist, "candles5": n5,
                        "subscribed": s not in self.sub_missing, "pdh": lv.get("h"), "pdl": lv.get("l")})
        return out

    def view(self):
        rows = []
        for s in self.watch_syms():
            S = self.sym.get(s) or {}
            sm = self.smart.get(s) or {}
            rows.append({"sym": s, "state": S.get("state") or "NOT SCANNED YET", "reason": S.get("reason") or "waiting for the first scan", "score": S.get("score"), "setup": S.get("setup"),
                         "ref": S.get("ref"), "bias": sm.get("bias"), "smart_text": sm.get("text"), "suspicious": sm.get("suspicious"), "rejected": S.get("rejected"), "lot": self.lots.get(s)})
        v = OpeningLowVol.view(self)
        v["sector"] = self.sector_info
        v["breadth_log"] = self.blog[-30:]
        try:
            scan = []
            for u, d in (getattr(self.app, "decisions", None) or {}).items():
                rows = {}
                for sd in ("ce", "pe"):
                    lst = d.get(sd) or []
                    why = collections.Counter((re.sub(r"[0-9][0-9,.]*", "#", x["rejected"]) if x.get("rejected") else None) for x in lst)
                    why.pop(None, None)
                    rows[sd] = {"ok": sum(1 for x in lst if not x.get("rejected")), "n": len(lst), "best": ((d.get("best_" + sd) or {}).get("score")),
                                "why": (why.most_common(1)[0][0] if why else None)}
                k = d.get("contract") or {}
                scan.append({"und": u, "decision": d.get("decision"), "side": d.get("side"), "score": d.get("score"), "contract": k.get("tsym"), "ask": k.get("ask"),
                             "lot_cost": round(k["ask"] * k["lot"]) if k.get("ask") and k.get("lot") else None, "why": ((d.get("reasons") or [""])[0])[:160],
                             "dir": (getattr(self, "pick_dir", {}) or {}).get(u), "ce": rows["ce"], "pe": rows["pe"]})
            v["option_scan"] = scan
        except Exception:  # noqa
            v["option_scan"] = []
        try:
            v["backtest"] = self.app.dbt.view() if self.app and getattr(self.app, "dbt", None) else None
        except Exception:  # noqa
            v["backtest"] = None
        try:
            v["scorecard"] = self.app.chain_tr.scorecard() if self.app and getattr(self.app, "chain_tr", None) else None
        except Exception:  # noqa
            v["scorecard"] = None
        v.update(auto={"on": self.auto_on(), "pinned": self.pinned_day == now().date().isoformat(), "stopped": self.stopped_day == now().date().isoformat(), "note": self.auto_note,
                       "why": self.auto_why, "at": self.auto_at, "merged": fno_merged(self.app)},
                 strategy="One desk: F&O stocks, opening low-volume 5-minute breakout (auto-chosen stocks)", rows=rows, symbols=[], running=self.running(), selected=self.selected, universe=self.universe,
                 universe_src=self.universe_src, sub_msg=self.sub_msg, checks=self.checks(), rules=self.rules(), universe_n=len(self.universe),
                 breadth=self.breadth, breadth_text=self.breadth_text(), breadth_sub=self.breadth_sub, side_src=self.side_src, eod=self.eod_report())
        v["settings"] = {k: (self.cfg.get(k) or d) for k, d in FNO_DEFAULTS.items()}
        v["note"] = "Paper trading of F&O-listed STOCKS (cash/intraday). Option contracts are not traded here. Big-player activity is inferred from volume and candle shape."
        return v

    def rules(self):
        c = self.cfg
        return [f"Capital Rs {fno_num(c, 'FNO_CAPITAL'):,.0f} (paper) - never more; leverage x{fno_num(c, 'FNO_LEVERAGE'):g}",
                f"At most {int(fno_num(c, 'FNO_MAX_TRADES'))} trades a day, {int(fno_num(c, 'FNO_MAX_POS'))} open at once; only setups scoring {fno_num(c, 'FNO_MIN_SCORE'):g}/100 or more",
                f"Small stop: at most {fno_num(c, 'FNO_MAX_STOP_PCT'):g}% from entry (and not under {fno_num(c, 'FNO_MIN_STOP_PCT'):g}%, which is just noise)",
                (f"Big target, no ceiling: at 1:{fno_num(c, 'FNO_TRAIL_START'):g} the stop jumps just under that level, at 1:{fno_num(c, 'FNO_TRAIL_START') + fno_num(c, 'FNO_TRAIL_STEP'):g} it jumps again, and so on while the price keeps going - a reversal still leaves at least the last locked level"
                 if fno_num(c, 'FNO_TRAIL_ON') >= 0.5 else f"Big target: 1:{fno_num(c, 'FNO_RR'):g} (you risk 1 to make {fno_num(c, 'FNO_RR'):g})"),
                (f"Options in the same desk: NIFTY/BANKNIFTY CE on a bullish day, PE on a bearish day (same advances/declines side), score {c.get('OPT_MIN_SCORE') or CHAIN_DEFAULTS['OPT_MIN_SCORE']}+, one lot must fit {c.get('OPT_MONEY_PCT') or CHAIN_DEFAULTS['OPT_MONEY_PCT']}% of the money and lose at most {c.get('OPT_MAX_LOSS_PCT') or CHAIN_DEFAULTS['OPT_MAX_LOSS_PCT']}% at its {c.get('OPT_SL_PCT') or CHAIN_DEFAULTS['OPT_SL_PCT']}% stop; stocks and options share the {int(fno_num(c, 'FNO_MAX_TRADES'))} trades a day"
                 if str(c.get("POT_OPTIONS") or "1").strip().lower() not in ("0", "off", "no", "false") else "Options: switched off in the desk settings"),
                f"Risk per trade {fno_num(c, 'FNO_RISK_PCT'):g}% of capital (Rs {fno_num(c, 'FNO_CAPITAL') * fno_num(c, 'FNO_RISK_PCT') / 100:,.0f}); daily loss limit {fno_num(c, 'FNO_MAX_DAILY_LOSS_PCT'):g}% (Rs {fno_num(c, 'FNO_CAPITAL') * fno_num(c, 'FNO_MAX_DAILY_LOSS_PCT') / 100:,.0f})",
                f"Market side at 09:20 from breadth: {fno_num(c, 'FNO_BREADTH_BULL'):g}% or more of F&O stocks advancing = bullish (buys only); {fno_num(c, 'FNO_BREADTH_BEAR'):g}% or less = bearish (sells only); in between = no trade. If breadth data is missing, NIFTY's direction is used and the screen says so",
                "Buys only if all 3 opening candles close above yesterday's high; sells only if all 3 close below yesterday's low (yesterday's high/low from Shoonya history - if missing, no trade)",
                f"5-minute strategy: first 3 candles observe; quietest = reference; a candle must CLOSE beyond it with volume, in NIFTY's direction; entries until {self.cfg.get('LV_CUTOFF')}",
                f"Skipped if charges would eat more than {fno_num(c, 'FNO_MAX_COST_PCT'):g}% of the target profit, or if big players move the other way",
                "Square-off 15:15. Paper only: no real order can be sent from here."]


def fno_chart_json(app, sym):
    """Everything the chart needs in one answer: completed 5-minute candles, VWAP, reference candle, plan (entry/stop/target), your paper trades, big-player events, the reasons."""
    d = app.fno
    sym = (sym or "").upper()
    cs = [c for c in d.candles5(sym) if c["t"] + 300 <= time.time()]
    S = d.sym.get(sym) or {}
    sm = fno_smart_money(cs)
    pos = d.acct["open"].get(sym)
    toep = lambda iso: int(dt.datetime.fromisoformat(iso).replace(tzinfo=IST).timestamp()) if iso else None
    trades = []
    for t in d.acct["closed"]:
        if t["sym"] == sym:
            trades.append({**{k: t[k] for k in ("dir", "qty", "entry", "exit", "exit_reason", "net", "stop", "target")}, "opened_t": toep(t.get("opened")), "closed_t": toep(t.get("closed"))})
    others = []
    lv_, fs_ = getattr(app, "lv", None), getattr(app, "fs", None)
    for name, lst, opened_k in (("5-minute", (lv_.acct.get("closed") if lv_ else None) or [], "opened"), ("Fibonacci", (fs_.s.get("closed") if fs_ else None) or [], "opened")):
        for t in lst:
            if t.get("sym") == sym and str(t.get("closed"))[:10] == d.day:
                others.append({"strategy": name, "dir": t.get("dir"), "qty": t.get("qty"), "entry": t.get("entry"), "exit": t.get("exit"), "why": t.get("exit_reason"), "net": t.get("net"),
                               "opened_t": toep(t.get(opened_k)), "closed_t": toep(t.get("closed"))})
    for name, o in (("5-minute", ((lv_.acct.get("open") if lv_ else None) or {}).get(sym)), ("Fibonacci", ((fs_.s.get("open") if fs_ else None) or {}).get(sym))):
        if o:
            others.append({"strategy": name, "dir": o.get("dir"), "qty": o.get("qty"), "entry": o.get("entry"), "exit": None, "why": "open now", "net": None,
                           "opened_t": toep(o.get("opened")), "closed_t": None, "stop": o.get("stop") or o.get("sl"), "target": o.get("target") or o.get("tp2")})
    q = d.book.get(sym)
    return {"sym": sym, "n": len(cs), "day": d.day, "others": others, "candles": [{"t": c["t"], "hm": dt.datetime.fromtimestamp(c["t"], IST).strftime("%H:%M"), "o": c["o"], "h": c["h"], "l": c["l"], "c": c["c"], "v": c["v"], "vmiss": c["vmiss"]} for c in cs],
            "vwap": fno_vwap(cs), "ref": S.get("ref"), "state": S.get("state"), "reason": S.get("reason"), "score": S.get("score"), "score_parts": S.get("score_parts"), "why": S.get("why") or (pos or {}).get("why"),
            "pdh": (d.pd.get(sym) or {}).get("h"), "pdl": (d.pd.get(sym) or {}).get("l"), "pdc": (d.pd.get(sym) or {}).get("c"), "pd_day": (d.pd.get(sym) or {}).get("for_day"),
            "breadth": d.breadth, "breadth_text": d.breadth_text(), "side_src": d.side_src,
            "rejected": S.get("rejected"), "setup": S.get("setup"), "position": ({**pos, "opened_t": toep(pos.get("opened"))} if pos else None), "trades": trades, "smart": sm,
            "quote": {"p": q.get("p"), "pc": q.get("pc"), "age_s": round(time.time() - q["recv"], 1) if q.get("recv") else None, "live": q.get("src") in LIVE_SRC},
            "running": d.running(), "rules": d.rules(), "note": "Big-player events are inferred from volume and candle shape, not from exchange data about who traded."}




POT_DEFAULTS = {"POT_ON": "1", "POT_CAPITAL": "15000", "POT_TARGET": "1000", "POT_ASK_SECS": "120", "POT_KEEP_MIN": "15", "POT_JUDGE_TRADES": "10", "POT_ONE_DESK": "1", "POT_OPTIONS": "1"}


def pot_num(cfg, k):
    try:
        return float((cfg or {}).get(k) or POT_DEFAULTS[k])
    except (TypeError, ValueError):
        return float(POT_DEFAULTS[k])


def pot_of(eng):
    return getattr(getattr(eng, "app", None), "pot", None)


# ---- desk settings: every number of the one desk can be changed from the portal (saved in desk_settings.json, applied at once)
DESK_PATH = os.path.join(HOME, "desk_settings.json")
# key: (label, kind, min, max, help)
DESK_FIELDS = [
    ("POT_CAPITAL", "Money for trading (Rs)", "num", 1000, 10000000, "The only money used, shared by everything. Never more."),
    ("FNO_MAX_TRADES", "Trades per day", "num", 1, 20, "After this many trades no new trade opens that day."),
    ("FNO_MAX_POS", "Open at once", "num", 1, 10, "How many trades may be open together."),
    ("FNO_MIN_SCORE", "Smallest quality score (out of 100)", "num", 40, 95, "Only setups scoring at least this are taken. Higher = fewer, safer trades."),
    ("FNO_MAX_STOP_PCT", "Biggest stop distance (%)", "num", 0.2, 3, "A setup whose stop is further than this from entry is skipped."),
    ("FNO_MIN_STOP_PCT", "Smallest stop distance (%)", "num", 0.05, 1, "Stops tighter than this are just noise and are skipped."),
    ("FNO_TRADE_PCT", "Most money in one trade (% of money)", "num", 10, 100, "32 means three trades can be open together. 100 lets one trade use everything."),
    ("FNO_RISK_PCT", "Risk per trade (% of money)", "num", 0.1, 5, "If a trade hits its first stop you lose about this much."),
    ("FNO_MAX_DAILY_LOSS_PCT", "Daily loss limit (% of money)", "num", 0.5, 10, "When the day's loss reaches this, no new trade opens."),
    ("FNO_RR", "First target (R)", "num", 1, 6, "1 R = the distance from entry to the stop. Used for the size/charges check."),
    ("FNO_TRAIL_ON", "Profit ladder (1 = on, 0 = off)", "num", 0, 1, "On: no fixed target - the stop climbs behind the price. Off: the trade exits at the first target."),
    ("FNO_TRAIL_START", "Ladder starts at (R)", "num", 1, 6, "At this profit the stop first jumps up to protect it (2 = the 1:2 level)."),
    ("FNO_TRAIL_STEP", "Ladder step (R)", "num", 0.5, 3, "Every extra step of profit moves the stop up again (1 = 1:3, 1:4, ...)."),
    ("FNO_TRAIL_BUFFER", "Stop sits this far below the level (R)", "num", 0, 0.5, "So normal wiggle does not stop you out exactly at the level."),
    ("FNO_CUTOFF", "No new trades after (HH:MM)", "time", 0, 0, "Open trades are still managed until the 15:15 square-off."),
    ("POT_TARGET", "Daily net profit to bank (Rs)", "num", 100, 100000, "At this net profit (all charges paid) you are asked whether to close everything."),
    ("POT_ONE_DESK", "One desk only (1 = on, 0 = let other strategies trade too)", "num", 0, 1, "On: swing, Fibonacci and option strategies stay quiet; only this desk trades."),
    ("FNO_SECTOR", "Pick stocks by sector (1 = on, 0 = off)", "num", 0, 1, "09:20: the strongest sector (top gainers or top losers) is chosen; inside it only stocks above yesterday's high (gainers) or below yesterday's low (losers) are kept."),
    ("FNO_FLIP", "Change the market side when the market turns (1 = on, 0 = off)", "num", 0, 1, "Every 5 minutes the advances/declines count is repeated. If the opposite side shows on 2 checks in a row, the side changes and the sector scan is repeated (at most twice a day)."),
    ("FNO_RESCAN", "Choose again if nothing traded by 10:00 (1 = on, 0 = off)", "num", 0, 1, "If no trade was taken and nothing is open, the sector scan is repeated (up to 3 times) so a late move is not missed."),
    ("FNO_OI_TOP", "Stocks kept after the 09:25 open-interest check", "num", 1, 10, "At 09:25 the stocks with the biggest % rise in open interest are kept (institutional activity = a big move is likely)."),
    ("FNO_OI_REQUIRED", "Skip stocks without open-interest data (1 = yes)", "num", 0, 1, "Off: a stock with no OI data can still be picked but is marked OI NOT CONFIRMED."),
    ("POT_OPTIONS", "Stock options (CE/PE of the chosen stocks) in the desk (1 = on, 0 = off)", "num", 0, 1, "On: the desk can also buy a CE (gainer sector) or a PE (loser sector) of a chosen stock, under the same pot, trade limit and ladder. Indexes are never traded."),
    ("OPT_MIN_SCORE", "Smallest option score (out of 100)", "num", 50, 95, "The option-chain engine must score the contract at least this."),
    ("OPT_SL_PCT", "Option stop (% of the premium paid)", "num", 5, 60, "A bought option is sold when its price falls this far."),
    ("OPT_MONEY_PCT", "Most money in one option trade (% of money)", "num", 10, 100, "One lot must cost no more than this share of the pot."),
    ("OPT_MAX_LOSS_PCT", "Most loss on one option trade (% of money)", "num", 0.5, 20, "If the lot x the option stop is more than this, the trade is skipped."),
    ("FNO_BREADTH_BULL", "Market bullish when % advancing is at least", "num", 50, 80, "Decided at 09:20 from the F&O stocks. Buys only on a bullish day."),
    ("FNO_BREADTH_BEAR", "Market bearish when % advancing is at most", "num", 20, 50, "Sells only on a bearish day. In between = no trade."),
    ("FNO_LIVE_AFTER", "Closed paper trades before you may ask for live", "num", 5, 200, "Live trading stays locked until you approve it yourself."),
]
DESK_KEYS = {f[0]: f for f in DESK_FIELDS}


def desk_load(cfg):
    """Applies the saved desk settings on top of settings.env (called at start)."""
    try:
        d = json.load(open(DESK_PATH))
    except Exception:  # noqa
        return {}
    ok, _ = desk_check(d)
    for k, v in ok.items():
        cfg[k] = v
    return ok


def desk_check(body):
    """-> (clean {key: str}, [problems]). Unknown keys and out-of-range values are refused, never guessed."""
    ok, bad = {}, []
    for k, v in (body or {}).items():
        f = DESK_KEYS.get(k)
        if not f:
            bad.append(f"{k}: not a desk setting")
            continue
        _, label, kind, lo, hi, _h = f
        v = str(v).strip()
        if kind == "time":
            try:
                h, m = v.split(":")
                if not (0 <= int(h) <= 23 and 0 <= int(m) <= 59):
                    raise ValueError
                ok[k] = f"{int(h):02d}:{int(m):02d}"
            except ValueError:
                bad.append(f"{label}: use HH:MM, for example 11:30")
            continue
        try:
            x = float(v)
        except ValueError:
            bad.append(f"{label}: '{v}' is not a number")
            continue
        if not (lo <= x <= hi) or x != x:
            bad.append(f"{label}: must be between {lo:g} and {hi:g}")
            continue
        ok[k] = f"{x:g}"
    if "FNO_MAX_STOP_PCT" in ok and "FNO_MIN_STOP_PCT" in ok and float(ok["FNO_MIN_STOP_PCT"]) >= float(ok["FNO_MAX_STOP_PCT"]):
        bad.append("Smallest stop distance must be below the biggest stop distance")
    return ok, bad


def desk_view(app):
    c = app.cfg
    fn = getattr(app, "fno", None)
    closed = list((fn.acct.get("closed") if fn is not None else None) or []) + list(app.lv.acct.get("closed") or [])
    n = len(closed)
    net = round(sum(float(t.get("net") or 0) for t in closed), 2)
    wins = sum(1 for t in closed if float(t.get("net") or 0) > 0)
    need = int(fno_num(c, "FNO_LIVE_AFTER"))
    return {"fields": [{"key": k, "label": lb, "kind": kd, "min": lo, "max": hi, "help": h, "value": str(c.get(k) or POT_DEFAULTS.get(k) or FNO_DEFAULTS.get(k) or CHAIN_DEFAULTS.get(k))}
                       for k, lb, kd, lo, hi, h in DESK_FIELDS],
            "paper": {"trades": n, "wins": wins, "net": net, "win_rate": round(wins * 100.0 / n, 1) if n else None, "needed": need,
                      "ready": n >= need and net > 0,
                      "note": ("Enough paper trades with a positive total - you may now ask to switch to live. It stays locked until YOU approve it." if n >= need and net > 0
                               else f"{n} of {need} closed paper trades so far" + (" - the total is not positive yet" if n >= need else "") + ". Live trading stays locked until you approve it yourself.")}}


def desk_apply(app, body):
    ok, bad = desk_check(body)
    if bad:
        return {"ok": False, "msg": "; ".join(bad)}
    if not ok:
        return {"ok": False, "msg": "nothing to change"}
    try:
        cur = json.load(open(DESK_PATH))
    except Exception:  # noqa
        cur = {}
    cur.update(ok)
    tmp = DESK_PATH + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(cur, fh, indent=1)
    os.replace(tmp, DESK_PATH)
    for k, v in ok.items():
        app.cfg[k] = v
    if "POT_CAPITAL" in ok:
        for k in ("PAPER_CAPITAL", "LV_CAPITAL", "FS_CAPITAL", "FNO_CAPITAL"):
            app.cfg[k] = str(int(float(ok["POT_CAPITAL"])))
    fn = getattr(app, "fno", None)
    if fn is not None:
        for k, v in ok.items():
            fn.cfg[k] = v
        if "POT_CAPITAL" in ok:
            fn.cfg["FNO_CAPITAL"] = fn.cfg["LV_CAPITAL"] = str(int(float(ok["POT_CAPITAL"])))
        for lk, fk in (("LV_MAX_TRADES", "FNO_MAX_TRADES"), ("LV_RR", "FNO_RR"), ("LV_RISK_PCT", "FNO_RISK_PCT"), ("LV_MAX_RISK_PCT", "FNO_MAX_STOP_PCT"),
                       ("LV_CUTOFF", "FNO_CUTOFF"), ("LV_MAX_POS", "FNO_MAX_POS")):
            if fk in ok:
                fn.cfg[lk] = ok[fk]
    if "POT_CAPITAL" in ok:
        app.pot.migrate()
    app.journal.add("DESK_SETTINGS", "desk settings changed: " + ", ".join(f"{k}={v}" for k, v in ok.items()), source="user")
    return {"ok": True, "msg": "saved and applied now: " + ", ".join(f"{DESK_KEYS[k][1]} = {v}" for k, v in ok.items())}


class DayPot:
    """ONE shared money pot for every PAPER strategy (default Rs 15,000 - the money actually available).
    1. Money: the total value of all open paper trades together can never go above the pot.
    2. Profit lock: when the day's NET profit (every charge deducted, open trades valued at live prices minus their exit charges) reaches the target
       (default Rs 1,000) the portal is asked 'close everything and bank it?'. No answer within the wait (default 2 minutes) and the net profit is still
       at or above the target -> everything is closed automatically and no new trade is opened for the rest of the day.
    3. Strategies with a proven losing record (enough closed trades, negative net) get no new entries.
    PAPER only. Nothing here can place a real order."""

    def __init__(self, cfg, app):
        self.cfg, self.app = cfg, app
        self.lock = threading.RLock()
        self.day, self.s, self.snap, self.snap_at, self._last = None, {}, None, 0.0, 0.0
        self.rank, self.rank_at, self.errors = [], 0.0, []
        self._load(now().date().isoformat())

    # ---- settings
    def on(self):
        return str(self.cfg.get("POT_ON") or "1").strip().lower() not in ("0", "off", "no", "false")

    def capital(self):
        return pot_num(self.cfg, "POT_CAPITAL")

    def target(self):
        return pot_num(self.cfg, "POT_TARGET")

    # ---- state file (one per day)
    def path(self):
        return os.path.join(HOME, f"pot_{self.day}.json")

    def _load(self, day):
        self.day = day
        try:
            self.s = json.load(open(self.path()))
        except Exception:  # noqa
            self.s = {}
        self.s.setdefault("status", "WATCHING")
        self.s.setdefault("log", [])
        self.s["day"] = day

    def save(self):
        try:
            os.makedirs(HOME, exist_ok=True)
            json.dump(self.s, open(self.path(), "w"), default=str)
        except OSError:
            pass

    def log(self, msg):
        self.s["log"] = (self.s.get("log") or [])[-29:] + [{"time": now().strftime("%H:%M:%S"), "msg": msg}]
        self.save()

    # ---- the numbers: only from the saved paper books, nothing estimated
    def snapshot(self):
        app, snap, today = self.app, self.app.book.snapshot(), now().date().isoformat()
        real, rows, blind = 0.0, [], []

        def live(sym):
            q = snap.get(sym) or {}
            if q.get("p") and q.get("recv") and time.time() - q["recv"] <= 20 and q.get("src") in LIVE_SRC:
                return q["p"]
            return None

        def add(acct, sym, inv, unreal):
            rows.append({"account": acct, "sym": sym, "invested": round(inv, 2), "unrealized": None if unreal is None else round(unreal, 2)})
            if unreal is None:
                blind.append(f"{sym} ({acct}): no fresh live price")

        def guard(name, fn):
            try:
                fn()
            except Exception as e:  # noqa
                blind.append(f"{name}: {scrub(e, app.cfg)}"[:120])

        def swing():
            nonlocal real
            P = app.paper.s
            real += sum(t.get("pnl") or 0 for t in P.get("trades") or [] if str(t.get("closed"))[:10] == today)
            for sym, p in (P.get("pos") or {}).items():
                l = live(sym)
                bc = ((p.get("buy_costs") or {}).get("total")) or 0
                u = None if l is None else (l - p["avg"]) * p["qty"] - bc - (app.paper.costs("SELL", l, p["qty"]).get("total") or 0)
                add("Trend + Breakout Swing", sym, p["avg"] * p["qty"], u)

        def intraday(eng, label):
            nonlocal real
            real += sum(t.get("net") or 0 for t in eng.acct.get("closed") or [] if str(t.get("closed"))[:10] == today)
            for sym, o in (eng.acct.get("open") or {}).items():
                l, long_ = live(sym), o.get("dir") == "LONG"
                u = None if l is None else (l - o["entry"]) * o["qty"] * (1 if long_ else -1) - o.get("entry_fee", 0) - eng.cost("SELL" if long_ else "BUY", l, o["qty"])
                add(label, sym, o["entry"] * o["qty"], u)

        def fib():
            nonlocal real
            fs = app.fs
            real += sum(t.get("net") or 0 for t in fs.s.get("closed") or [] if str(t.get("closed"))[:10] == today)
            for sym, o in (fs.s.get("open") or {}).items():
                l, long_ = live(sym), o.get("dir") == "LONG"
                u = None if l is None else (l - o["entry"]) * o["left"] * (1 if long_ else -1) - o.get("entry_fee", 0) * o["left"] / max(1, o["qty"]) - fs.cost("SELL" if long_ else "BUY", l, o["left"])
                add("Fibonacci swing", sym, o["entry"] * o["left"], u)

        def chain():
            nonlocal real
            ch = app.chain_tr.s
            real += sum(t.get("pnl") or 0 for t in ch.get("trades") or [] if str(t.get("exit_time") or t.get("entry_time"))[:10] == today)
            o = ch.get("open")
            if o:
                q = snap.get(o["sym"]) or {}
                l = q.get("bid") or q.get("p")
                u = None
                if l and q.get("recv") and time.time() - q["recv"] <= 20:
                    tc = trade_costs(getattr(app.chain_tr, "rules", DEFAULT_CHARGES), getattr(app.chain_tr, "broker", "SHOONYA"), "OPT", o["entry"], l, o["qty"])
                    ch_ = tc["charges"] if tc["charges"] is not None else sum(v for v in tc["components"].values() if v)
                    u = tc["gross"] - ch_
                add("AI Option Chain", o.get("tsym") or o["sym"], o["entry"] * o["qty"], u)

        def spread():
            nonlocal real
            so = app.opt.s or {}
            real += sum(t.get("pnl") or 0 for t in so.get("trades") or [] if str(t.get("closed"))[:10] == today)
            o = so.get("open")
            if o:
                v = app.opt.values()
                u = None if not v else (v["close_value"] - o["debit"]) * o["qty"] - 80
                add("NIFTY debit spread", o.get("name"), (o.get("debit") or 0) * (o.get("qty") or 0), u)

        guard("swing", swing)
        guard("5-minute low-volume", lambda: intraday(app.lv, "5-minute low-volume"))
        if getattr(app, "fno", None) is not None:
            guard("F&O desk", lambda: intraday(app.fno, "F&O desk"))
        guard("fibonacci", fib)
        guard("option chain", chain)
        guard("spread", spread)
        unreal = round(sum(r["unrealized"] for r in rows if r["unrealized"] is not None), 2)
        inv = round(sum(r["invested"] for r in rows), 2)
        out = {"realized": round(real, 2), "unrealized": unreal, "net": round(real + unreal, 2), "invested": inv, "rows": rows, "blind": blind, "at": now().strftime("%H:%M:%S")}
        self.snap, self.snap_at = out, time.time()
        return out

    def current(self):
        return self.snap if self.snap and time.time() - self.snap_at < 3 else self.snapshot()

    def room(self):
        return max(0.0, self.capital() - self.current()["invested"])

    # ---- which strategy has earned the right to trade (real saved results only)
    def ranking(self):
        if time.time() - self.rank_at < 300 and self.rank:
            return self.rank
        try:
            pv = portfolio_view(self.app)
            need = int(pot_num(self.cfg, "POT_JUDGE_TRADES"))
            R = []
            for a in pv["accounts"]:
                judged = a["trades"] >= need
                R.append({"key": a["key"], "name": a["name"], "trades": a["trades"], "net": a["realized"], "win_rate": a["win_rate"],
                          "blocked": bool(judged and a["realized"] < 0),
                          "note": (f"lost Rs {-a['realized']:,.0f} over {a['trades']} closed trades - no new entries until its record turns positive" if judged and a["realized"] < 0
                                   else f"only {a['trades']} closed trades so far (judged after {need})" if not judged else "record is positive")})
            R.sort(key=lambda r: (r["trades"] >= need and r["net"] > 0, r["net"]), reverse=True)
            self.rank, self.rank_at = R, time.time()
        except Exception as e:  # noqa
            self.errors.append(f"ranking: {scrub(e, self.app.cfg)}"[:150])
        return self.rank

    def held_by(self, sym):
        """Which strategy already holds this stock (one stock, one strategy at a time)."""
        app = self.app
        try:
            if sym in (app.lv.acct.get("open") or {}):
                return "lowvol"
            if getattr(app, "fno", None) is not None and sym in (app.fno.acct.get("open") or {}):
                return "fnodesk"
            if sym in (app.fs.s.get("open") or {}):
                return "fibswing"
            if sym in (app.paper.s.get("pos") or {}):
                return "stocks"
        except Exception:  # noqa
            pass
        return None

    def one_desk(self):
        return str(self.cfg.get("POT_ONE_DESK") or POT_DEFAULTS["POT_ONE_DESK"]).strip().lower() not in ("0", "off", "no", "false")

    def opt_on(self):
        return str(self.cfg.get("POT_OPTIONS") or POT_DEFAULTS["POT_OPTIONS"]).strip().lower() not in ("0", "off", "no", "false")

    def desk_count(self):
        """Trades the one desk took today: stocks + options together (open ones count too)."""
        app, d = self.app, now().date().isoformat()
        fn, ct = getattr(app, "fno", None), getattr(app, "chain_tr", None)
        n = int(fn.acct.get("trades_today") or 0) if fn is not None else 0
        if ct is not None:
            n += len(ct.today_trades()) + (1 if (ct.s.get("open") or {}).get("entry_time", "")[:10] == d else 0)
        return n

    def gate(self, who, sym=None, direction=None):
        """Reason a strategy may NOT open a new trade right now, or None."""
        if not self.on():
            return None
        if who != "fnodesk" and self.one_desk() and not (who == "chain" and self.opt_on()):
            return "one-desk mode: only the merged F&O + 5-minute desk opens trades (turn it off in the desk settings to let the other strategies trade too)"
        if who in ("fnodesk", "chain"):
            mx = int(fno_num(self.cfg, "FNO_MAX_TRADES"))
            if self.desk_count() >= mx:
                return f"the desk already took its {mx} trades today (stocks and options together)"
            lim = self.capital() * fno_num(self.cfg, "FNO_MAX_DAILY_LOSS_PCT") / 100.0
            if self.current()["net"] <= -lim:
                return f"daily loss limit reached (net {self.current()['net']:+,.0f}, limit -{lim:,.0f}) - no new trade today"
        if sym:
            h = self.held_by(sym)
            if h and h != who:
                return f"{sym} is already held by another strategy ({h}) - all strategies work together: one stock, one position"
        if direction and who != "fnodesk":
            fn = getattr(self.app, "fno", None)
            b = (fn.breadth if fn is not None else None) or {}
            if b.get("locked") and b.get("side") in (1, -1) and (direction == "LONG") != (b["side"] > 0):
                return f"against today's market side ({'BULLISH' if b['side'] > 0 else 'BEARISH'} by advances/declines) - every strategy trades the same side"
        st = self.s.get("status")
        if st == "DONE":
            return f"the day's profit was banked at {str(self.s.get('done_at') or '')[-8:-3]} - no new trade today"
        if st == "ASKING":
            return "waiting for your answer on booking today's profit - no new trade meanwhile"
        for r in self.ranking():
            if r["key"] == who and r["blocked"]:
                return r["note"]
        return None

    def fit_qty(self, px, qty):
        if not self.on() or px <= 0:
            return qty
        return max(0, min(int(qty), int(self.room() * 0.98 // px)))

    def entry_block(self, who, notional):
        g = self.gate(who)
        if g:
            return g
        if self.on() and notional > self.room() + 0.5:
            snap = self.current()
            return f"the Rs {self.capital():,.0f} pot has only Rs {self.room():,.0f} free (Rs {snap['invested']:,.0f} is in open trades); this needs Rs {notional:,.0f}"
        return None

    # ---- first start with the new pot: every paper account is cut down to the pot size
    def migrate(self):
        cap, app, done = self.capital(), self.app, []
        if not self.on():
            return done
        for name, d, ck in (("stocks", app.paper.s, None), ("5-minute", app.lv.acct, None), ("F&O", getattr(app, "fno", None) and app.fno.acct, None), ("Fibonacci", app.fs.s, None)):
            if not d or not d.get("start") or abs(float(d["start"]) - cap) < 0.5:
                continue
            delta = cap - float(d["start"])
            d["start"], d["cash"] = cap, float(d.get("cash") or 0) + delta
            done.append(f"{name} {delta + cap - delta:,.0f} -> {cap:,.0f}")
        if done:
            app.paper.save(); app.lv.save(); app.fs.save()
            if getattr(app, "fno", None) is not None:
                app.fno.save()
            self.log("start capital of every paper account set to the shared pot: " + "; ".join(done))
        return done

    # ---- closing everything
    def close_everything(self, why):
        app, n, snap = self.app, 0, self.app.book.snapshot()
        px = lambda sym, fb: (snap.get(sym) or {}).get("p") or fb
        for eng in (app.lv, getattr(app, "fno", None)):
            if eng is None:
                continue
            for sym in list(eng.acct.get("open") or {}):
                try:
                    eng.manage(sym, px(sym, eng.acct["open"][sym]["entry"]), ts_exit=True); n += 1
                except Exception as e:  # noqa
                    self.errors.append(f"close {sym}: {scrub(e, app.cfg)}"[:150])
        for sym in list((app.fs.s.get("open") or {})):
            try:
                app.fs.manage(sym, px(sym, app.fs.s["open"][sym]["entry"]), True); n += 1
            except Exception as e:  # noqa
                self.errors.append(f"close {sym}: {scrub(e, app.cfg)}"[:150])
        try:
            n += app.trader.close_all_paper(why)
        except Exception as e:  # noqa
            self.errors.append(f"close swing: {scrub(e, app.cfg)}"[:150])
        try:
            n += app.chain_tr.close_all(why)
        except Exception as e:  # noqa
            self.errors.append(f"close options: {scrub(e, app.cfg)}"[:150])
        try:
            if (app.opt.s or {}).get("open"):
                v = app.opt.values()
                if v:
                    app.opt.exit(v["close_value"], why); n += 1
        except Exception as e:  # noqa
            self.errors.append(f"close spread: {scrub(e, app.cfg)}"[:150])
        return n

    def _finish(self, by, net_before):
        n = self.close_everything("profit target reached - everything closed" + (" by you" if by == "you" else " (no answer in time)"))
        snap = self.snapshot()
        self.s.update(status="DONE", done_at=now().isoformat(timespec="seconds"), done_by=by, banked=snap["realized"], closed_n=n, still_open=len(snap["rows"]))
        self.log(f"CLOSED {n} position(s) ({'you pressed Close' if by == 'you' else 'no answer in time'}): net before closing Rs {net_before:+,.0f}, booked today Rs {snap['realized']:+,.0f} after all charges. No new trade today.")
        try:
            self.app.notify("16VITAWS pot: profit banked", f"Closed {n} paper position(s). Booked today Rs {snap['realized']:+,.0f} net of all charges.")
        except Exception:  # noqa
            pass

    def tick(self):
        if not self.on():
            return
        t, ts = now(), time.time()
        with self.lock:
            if t.date().isoformat() != self.day:
                self._load(t.date().isoformat())
            if self.app.market != "OPEN" or t.weekday() >= 5 or ts - self._last < 1.5:
                return
            self._last = ts
            snap = self.snapshot()
            net, tgt, st = snap["net"], self.target(), self.s.get("status")
            self.s["peak"] = max(self.s.get("peak") or 0, net)
            if st == "DONE":
                return
            ans = self.s.pop("answer", None)
            if ans == "close":
                return self._finish("you", net)
            if ans == "keep" and st == "ASKING":
                mins = pot_num(self.cfg, "POT_KEEP_MIN")
                self.s.update(status="SNOOZED", snooze_until=ts + mins * 60, deadline=None)
                self.log(f"you chose to keep trading - I ask again in {mins:g} minutes if the net profit is still Rs {tgt:,.0f} or more")
                return
            if st == "ASKING":
                if ts >= (self.s.get("deadline") or 0):
                    if net >= tgt:
                        return self._finish("timeout", net)
                    self.s.update(status="WATCHING", deadline=None)
                    self.log(f"no answer, but the net profit fell to Rs {net:+,.0f} (below Rs {tgt:,.0f}) - nothing closed, watching again")
                return
            if st == "SNOOZED" and ts < (self.s.get("snooze_until") or 0):
                return
            if net >= tgt:
                secs = int(pot_num(self.cfg, "POT_ASK_SECS"))
                self.s.update(status="ASKING", asked_at=ts, deadline=ts + secs)
                self.log(f"net profit Rs {net:+,.0f} reached the Rs {tgt:,.0f} target - asking you; if there is no answer in {secs} s and it is still at or above the target, everything is closed")
                try:
                    self.app.notify("16VITAWS: close all and bank the profit?", f"Net profit Rs {net:+,.0f}. Open the portal and press Close all. No answer in {secs} s = closes automatically.")
                except Exception:  # noqa
                    pass
            elif st == "SNOOZED":
                self.s.update(status="WATCHING")

    def command(self, path):
        with self.lock:
            if not self.on():
                return {"ok": False, "msg": "the daily pot is switched off (POT_ON=0)"}
            if self.s.get("status") == "DONE":
                return {"ok": True, "msg": "already closed for today"}
            if path == "/pot/close":
                self.s["answer"] = "close"
            elif path == "/pot/keep":
                if self.s.get("status") != "ASKING":
                    return {"ok": False, "msg": "nothing is being asked right now"}
                self.s["answer"] = "keep"
            else:
                return {"ok": False, "msg": "unknown command"}
            self.save()
            return {"ok": True, "msg": "received - done within a couple of seconds"}

    def view(self):
        with self.lock:
            snap = self.current()
            cap, tgt = self.capital(), self.target()
            dl = self.s.get("deadline")
            return {"on": self.on(), "day": self.day, "capital": cap, "target": tgt, "status": self.s.get("status"), "net": snap["net"], "realized": snap["realized"],
                    "unrealized": snap["unrealized"], "invested": snap["invested"], "free": round(max(0.0, cap - snap["invested"]), 2),
                    "over": round(max(0.0, snap["invested"] - cap), 2), "progress_pct": round(max(0.0, min(100.0, snap["net"] / tgt * 100)), 1) if tgt else None,
                    "ask_seconds_left": max(0, int(dl - time.time())) if dl and self.s.get("status") == "ASKING" else None, "ask_secs": int(pot_num(self.cfg, "POT_ASK_SECS")), "keep_min": pot_num(self.cfg, "POT_KEEP_MIN"),
                    "done_at": self.s.get("done_at"), "done_by": self.s.get("done_by"), "banked": self.s.get("banked"), "closed_n": self.s.get("closed_n"),
                    "snooze_until": self.s.get("snooze_until"), "rows": snap["rows"], "blind": snap["blind"], "ranking": self.ranking(), "log": (self.s.get("log") or [])[-8:],
                    "errors": self.errors[-3:], "at": snap["at"],
                    "rules": [f"Only Rs {cap:,.0f} in total, shared by every paper strategy - open trades together can never be worth more",
                              f"When the NET profit (every charge deducted) reaches Rs {tgt:,.0f} you are asked: close everything and bank it?",
                              f"No answer in {int(pot_num(self.cfg, 'POT_ASK_SECS'))} seconds and the profit is still at or above Rs {tgt:,.0f} -> everything is closed and no new trade opens that day",
                              "A strategy that has lost money over its first 10 closed trades gets no new entries"]}

class App:
    def __init__(self, cfg):
        import requests
        desk_load(cfg)
        if str(cfg.get("POT_ON") or "1").strip().lower() not in ("0", "off", "no", "false"):
            for k in ("PAPER_CAPITAL", "LV_CAPITAL", "FS_CAPITAL", "FNO_CAPITAL"):
                cfg[k] = str(int(pot_num(cfg, "POT_CAPITAL")))
        self.cfg, self.req = cfg, requests
        self.site = (cfg.get("VISION_SITE") or "https://16vitaws.github.io/market-scanner").rstrip("/")
        self.broker = (cfg.get("BROKER") or "SHOONYA").upper()
        self.charges = load_charges()
        self.book, self.safety = Book(), Safety(cfg)
        self.paper = Paper(cfg.get("PAPER_CAPITAL") or 15000, cost_pct=cfgv(cfg, "PAPER_COST_PCT"),
                           costs=lambda side, p, q: side_costs(self.charges, self.broker, "EQ_DELIVERY", side, p, q))
        self.journal = Journal()
        self.resync, self.recon, self.gaps, self.funds, self.report = {}, {}, [], None, None
        self.algo_lat, self.hist = collections.deque(maxlen=600), {}
        self.curve_path = os.path.join(HOME, f"curve_{now().date().isoformat()}.json")
        try:
            self.curve = json.load(open(self.curve_path))
        except Exception:  # noqa
            self.curve = []
        self.market, self.feed = "…", None
        self.broker = (cfg.get("BROKER") or "SHOONYA").upper()
        self.sh_auth = ShoonyaAuth(cfg) if self.broker == "SHOONYA" else None
        self.watch = []
        self.tokens = {}
        self.trader = Trader(cfg, self.book, self.paper, self.safety, {}, None, self.notify, journal=self.journal)
        self.trader.data_check = lambda sym: data_check(self, sym)
        self.trader.real_check = lambda: real_check(self)
        self.opt = OptionsTrader(cfg, self.book, self.safety, self.notify)
        self.opt_loaded = None
        self.ipinfo = None
        self.delayed = None
        self.chain_tr = ChainTrader(cfg, self.book, self.notify, journal=self.journal)
        self.lv = OpeningLowVol(cfg, self.book, self.charges, self.broker, app=self)
        self.fs = FibSwing(cfg, self.book, self.charges, self.broker, app=self)
        self.fno = FnoDesk(cfg, self.book, self.charges, self.broker, app=self)
        self.dbt = DeskBacktest(self)
        self.trader.defer = self.lv.priority_for
        self.pot = DayPot(cfg, self)
        self.trader.pot, self.chain_tr.pot, self.opt.pot = self.pot, self.pot, self.pot
        try:
            self.pot.migrate()
        except Exception as e:  # noqa
            self.pot.errors.append(f"migrate: {scrub(e, cfg)}"[:150])
        self.bn = BinanceLink()
        self.chain_tr.rules, self.chain_tr.broker = self.charges, self.broker
        self.opt.extra_trades = lambda: [{"pnl": t["pnl"]} for t in self.chain_tr.s.get("trades") or [] if t.get("pnl") is not None]
        self.chains, self.decisions, self.nfo, self.nfo_day, self.last_decide = {}, {}, None, None, 0.0
        self.decisions_test = {}
        self.stock_futs_master, self.nfo_loading = {}, False
        self._chain_lock = threading.Lock()

    def _fno_loop(self):
        """F&O desk: the real F&O stock list once a day, subscription of the chosen stocks, and their opening-candle history."""
        subscribed = None
        while True:
            try:
                self.fno.refresh_universe(self.req)
                self.fno.auto_pick()
                w = tuple(self.fno.watch_syms())
                if w and w != subscribed and self.feed and getattr(self.feed, "state", "") == "LIVE":
                    self.fno.subscribe(); subscribed = w
                live = bool(self.sh_auth and self.sh_auth.session and self.feed and getattr(self.feed, "state", "") == "LIVE")
                if live and self.fno.breadth_on() and self.fno.sub_all_day != now().date().isoformat():
                    self.fno.subscribe_all()
                if live:
                    self.fno.backfill_prev(self.fno.watch_syms())
                if self.market == "OPEN" and live:
                    self.fno.backfill(self.fno.watch_syms())
            except Exception as e:  # noqa
                self.fno.errors.append(f"loop: {scrub(e, self.cfg)}"[:200])
            time.sleep(30)

    def _fs_history_loop(self):
        """Loads the multi-day 1-minute history the Fibonacci strategy needs (EMA200). Only while logged in and the feed is LIVE; every 10 minutes at most."""
        while True:
            try:
                if self.sh_auth and self.sh_auth.session and self.feed and getattr(self.feed, "state", "") == "LIVE":
                    self.fs.refresh_history()
            except Exception as e:  # noqa
                self.fs.errors.append(f"history: {scrub(e, self.cfg)}"[:200])
            time.sleep(60)

    def _lv_backfill_loop(self):
        """Keeps today's 1-minute exchange history for the scanned symbols (so a late start still has the 09:15-09:30 candles)
        and saves the day's completed 5-minute candles to disk for later review."""
        while True:
            try:
                if self.market == "OPEN" and self.sh_auth and self.sh_auth.session and self.feed and getattr(self.feed, "state", "") == "LIVE":
                    syms = [x for x in self.book.snapshot() if x not in INDEX_NAMES and not x.startswith("OPT ")]
                    self.lv.backfill(syms)
                    day = self.lv.day
                    json.dump({x: self.lv.candles5(x) for x in syms}, open(os.path.join(HOME, f"lv5_{day}.json"), "w"))
            except Exception as e:  # noqa
                self.lv.errors.append(f"history: {scrub(e, self.cfg)}"[:200])
            time.sleep(30)

    def refresh_ip(self, force=False):
        try:
            self.ipinfo = check_public_ip(self.req, max_age=0 if force else 600)
        except Exception:  # noqa
            pass

    def _ip_loop(self):
        while True:                                                     # every 10 minutes - never a continuous poll
            self.refresh_ip(force=True); time.sleep(600)

    def shoonya_code(self, text):
        try:
            self.sh_auth.exchange(text)
            if self.feed:
                self.feed.login_event.set()
            self.trader.log("login", "Shoonya login OK - live prices starting")
            return True, "Live prices are starting. You can close this tab."
        except Exception as e:  # noqa
            m = scrub(e, self.cfg)
            self.refresh_ip(force=True)
            n = self.sh_auth.fail_count or 1
            prev = next((x for x in reversed(self.trader.events) if x.get("kind") == "login"), None)
            if prev and prev.get("base") == m and n > 1:                    # same error again: one line with a counter, not 100 lines
                prev.update(time=now().strftime("%H:%M:%S"), msg=f"Shoonya login failed ({n} times, last {now().strftime('%H:%M')}): {m}")
            else:
                self.trader.log("login", f"Shoonya login failed: {m}", base=m)
            return False, m

    def refresh_chain(self):
        """Discover the live option chain around ATM for each configured index (contracts only from Shoonya's NFO list),
        re-centre when the index has moved more than 2 strikes, and stream every contract in the window."""
        if self.broker != "SHOONYA" or not self.feed:
            return
        with self._chain_lock:                                             # main loop and resync may both ask
            return self._refresh_chain()

    def _refresh_chain(self):
        custom = [u.strip().upper() for u in (self.cfg.get("OPT_CHAIN_UNDERLYINGS") or CHAIN_DEFAULTS["OPT_CHAIN_UNDERLYINGS"]).split(",") if u.strip()]
        picks = list(getattr(self.fno, "pick_dir", {}) or {}) if getattr(self, "fno", None) else []
        if self.nfo_day != now().date():
            if self.nfo_loading:
                return
            self.nfo_loading = True
            try:
                opts, futs = nfo_stock_master(self.req)
                if custom:                                                  # indexes only when YOU ask for them in OPT_CHAIN_UNDERLYINGS
                    opts.update(nfo_index_options(self.req, [u for u in custom if u not in opts]))
                self.nfo, self.stock_futs_master, self.nfo_day = opts, futs, now().date()
            except Exception as e:  # noqa
                self.chain_tr.log(f"option list download failed ({scrub(e, self.cfg)}) - retry in a minute"); return
            finally:
                self.nfo_loading = False
        unds = list(dict.fromkeys(custom + picks))
        self.futs = {}
        n = int(self.cfg.get("OPT_CHAIN_STRIKES") or CHAIN_DEFAULTS["OPT_CHAIN_STRIKES"])
        mdte = int(self.cfg.get("OPT_MIN_DTE") or CHAIN_DEFAULTS["OPT_MIN_DTE"])
        for u in unds:
            spot = self.book.get(u).get("p")
            ch = self.chains.get(u)
            if not spot:
                continue
            if ch:
                ks = [r["strike"] for r in ch["rows"]]
                near = min(ks, key=lambda k: abs(k - spot))
                if abs(ks.index(near) - ks.index(ch["atm"])) <= 2 and ch["expiry"] >= (now().date() + dt.timedelta(days=mdte)).isoformat():
                    continue
            new = chain_window(self.nfo, u, spot, n, mdte)
            if not new:
                continue
            self.chains[u] = new
            more = {f"NFO|{r[ot]['token']}": chain_sym(u, new["expiry"], r["strike"], ot) for r in new["rows"] for ot in ("CE", "PE")}
            if hasattr(self.feed, "add_tokens"):
                self.feed.add_tokens(more)
            self.chain_tr.log(f"{u} option chain: expiry {new['expiry']}, ATM {new['atm']:g}, {len(more)} contracts streaming")

    def run_chain(self):
        """Every 0.5 s (on fresh ticks): CE/PE decision per index; the best BUY (if any) goes to the paper-only chain trader."""
        if not self.chains or time.time() - self.last_decide < 0.5:
            return
        self.last_decide = time.time()
        regime = (self.trader.signals or {}).get("regime")
        want = set(getattr(self.fno, "pick_dir", {}) or {}) | set([x.strip().upper() for x in (self.cfg.get("OPT_CHAIN_UNDERLYINGS") or "").split(",") if x.strip()])
        o_ = self.chain_tr.s.get("open")
        if o_:
            want.add(o_["underlying"])
        for u, ch in self.chains.items():
            if u not in want:
                continue
            try:
                mk = self.market if self.market in ("OPEN", "CLOSED", "WEEKEND", "HOLIDAY") else market_state()
                self.decisions[u] = decide(self.book, ch, self.cfg, regime, mk, fit=self.chain_tr.fit_fn())       # best contract the pot can really take
                self.decisions_test[u] = decide(self.book, ch, self.cfg, regime, mk)                               # best contract ignoring the pot (test book)
            except Exception as e:  # noqa
                self.decisions[u] = {"underlying": u, "decision": "NO_TRADE", "reasons": [f"engine error: {e}"], "paused": True}
        o = self.chain_tr.s.get("open")
        try:
            self.chain_tr.shadow_step(self.decisions_test)
        except Exception as e:  # noqa
            self.chain_tr.log(f"test book error: {e}")
        if o:
            return self.chain_tr.on_decision(self.decisions.get(o["underlying"]))
        buys = [d for d in self.decisions.values() if str(d.get("decision", "")).startswith("BUY_")]
        self.chain_tr.on_decision(max(buys, key=lambda d: d["score"]) if buys else None)

    def periodic(self):
        """Every 30 s: equity-curve point (market hours), and the daily report once after the close."""
        if self.market == "OPEN":
            tr = ledger(self)
            P = pnl_today(tr, self.paper.s.get("start"))
            ch = self.chain_tr.s if getattr(self, "chain_tr", None) else {"trades": []}
            eq = self.paper.equity(self.book) + sum(t.get("pnl") or 0 for t in ch.get("trades") or []) + sum(t.get("unrealized") or 0 for t in tr if t["kind"] == "OPTION" and t["status"] == "OPEN")
            self.curve.append([int(time.time()), round(eq, 2), P["realized"], P["unrealized"]])
            try:
                json.dump(self.curve[-1200:], open(self.curve_path, "w"))
            except OSError:
                pass
        try:
            self.chain_tr.shadow_step({})                              # closes test trades at 15:15 even when no fresh decision arrives
            if now().time() >= dt.time(15, 35) and now().weekday() < 5:
                self.dbt.maybe_auto()
        except Exception as e:  # noqa
            self.chain_tr.log(f"test book / backtest housekeeping error: {e}")
        if now().time() >= dt.time(15, 31) and now().weekday() < 5 and not getattr(self, "_reported", None) == now().date():
            self._reported = now().date()
            self.report = daily_report(self)
            try:
                os.makedirs(os.path.join(HOME, "reports"), exist_ok=True)
                json.dump(self.report, open(os.path.join(HOME, "reports", f"{self.report['date']}.json"), "w"), indent=1, default=str)
            except OSError:
                pass
            r = self.report
            if r["trades"] or any(t["status"] == "OPEN" for t in ledger(self)):
                self.notify("16VITAWS daily report (paper)", f"{r['trades']} trades · net ₹{r['net']:,.0f} · open P&L ₹{r['unrealized']:,.0f}"
                            + (f" · win rate {r['win_rate']}%" if r["win_rate"] is not None else "") + f" · best strategy: {r['best_strategy'] or '-'}")
            self.journal.add("DAILY_REPORT", f"daily report saved: {r['trades']} trades, net ₹{r['net']:,.2f}")

    def check_ready(self):
        """Tell the user (phone + screen) the moment a paper track record earns the right to real money - once.
        This is the 'good time' signal: proven on live paper trades, not a promise of profit."""
        regime = (self.trader.signals or {}).get("regime") or "?"
        for key, name, rec in (("stocks", "Stocks algorithm", self.paper.record()), ("options", "NIFTY options algorithm", self.opt.record())):
            flag = os.path.join(HOME, f"ready_{key}.flag")
            if rec.get("passed") and not os.path.exists(flag):
                open(flag, "w").write(now().isoformat(timespec="seconds"))
                if key == "stocks":
                    detail = "; ".join(f"{c['check']}: {c['value']}" for c in rec.get("checks", []))
                else:
                    detail = f"{rec.get('closed')} closed trades, profit factor {rec.get('pf')}"
                msg = (f"{name} passed its paper test ({detail}). Market regime today: {regime}. If you want, you can now switch it to "
                       "real money in settings.env (CONSENT, STATIC_IP_REGISTERED, MODE=REAL). Start small. Past paper results are not a "
                       "guarantee - real trading can still lose money.")
                self.trader.log("ready", "READY FOR REAL MONEY: " + msg)
                self.notify("16VITAWS: ready for real money", msg)
            elif not rec.get("passed") and os.path.exists(flag):
                os.remove(flag)                                           # record fell below the bar: warn again next time it passes
                self.trader.log("ready", f"{name}: paper record fell below the bar again - stay on paper / reduce real size.")
                self.notify("16VITAWS: paper record weakened", f"{name} no longer passes its paper test. Consider stopping real trading.")

    def login_reminder(self):
        """Trading day, 08:45-15:00 IST, Shoonya not logged in -> ONE phone message per day with the login link.
        Paper trades on live prices (the ones that count toward real money) only start after this daily login."""
        if self.broker != "SHOONYA" or getattr(self.sh_auth, "session", None):
            return
        t = now()
        if t.weekday() >= 5 or not (dt.time(8, 45) <= t.time() < dt.time(15, 0)):
            return
        if t.time() >= dt.time(9, 15) and self.market != "OPEN":
            return                                                         # holiday / closed day: no reminder
        if getattr(self, "_login_reminded", None) == t.date():
            return
        self._login_reminded = t.date()
        self.trader.log("login", "Reminder sent to your phone: log in to Shoonya so paper trading runs on live prices today.")
        self.notify("16VITAWS: log in to Shoonya now",
                    "Open http://127.0.0.1:8765 on your laptop and click 'Login to Shoonya'. Until then paper trading uses "
                    "15-minute-delayed prices and today's trades do not count toward real money.")

    def notify(self, title, msg):
        try:
            self.req.post(f"https://ntfy.sh/{self.cfg.get('NTFY_TOPIC') or 'vision-ai-16vitaws-k7q2m9x4'}", data=msg.encode(),
                          headers={"Title": title, "Priority": "5", "Tags": "chart_with_upwards_trend"}, timeout=10)
        except Exception:  # noqa
            pass

    def fetch(self, name):
        """Portal data file. The website copy can be missing for a while after a code update, so fall back to the
        same file on the gh-pages branch (identical data) - the algorithm never runs without today's signals."""
        try:
            r = self.req.get(f"{self.site}/api/{name}.json?t={int(time.time())}", timeout=20)
            r.raise_for_status()
            return r.json()
        except Exception:  # noqa
            r = self.req.get(f"{RAW_SITE}api/{name}.json?t={int(time.time()) // 60}", timeout=20)
            r.raise_for_status()
            return r.json()

    def refresh_portal(self):
        try:
            sig = self.fetch("signals"); self.trader.set_signals(sig)
        except Exception as e:  # noqa
            self.trader.log("warn", f"could not read portal signals: {e}")
        try:
            cal = self.fetch("calendar"); self.market = market_state((cal.get("markets") or {}).get("NSE"))
        except Exception:  # noqa
            self.market = market_state()
        try:
            self.safety.site_kill = bool(self.fetch("live_control").get("kill"))
        except Exception:  # noqa
            pass
        self.load_options()

    def load_options(self):
        """Today's options signal -> its two real contracts on Shoonya -> live prices for both legs."""
        try:
            sig = (self.fetch("options_model") or {}).get("signal") or {}
        except Exception as e:  # noqa
            self.opt.log("warn", f"could not read the portal's options signal: {e}"); return
        legs = None
        if self.broker == "SHOONYA" and sig.get("action") == "BUY" and sig.get("name") != self.opt_loaded:
            try:
                legs = sh_option_legs(self.req, sig); self.opt_loaded = sig["name"]
                self.opt.log("signal", f"today's options signal: {sig['name']} - legs {legs['long']['tsym']} / {legs['short']['tsym']}")
            except Exception as e:  # noqa
                self.opt.log("warn", f"{scrub(e, self.cfg)}"); self.opt_loaded = sig.get("name")
        self.opt.set_signal(sig, legs)
        L = self.opt.leg_syms()
        if L:
            more = {f"NFO|{self.opt.legs[r]['token']}": L[r] for r in ("long", "short")}
            if self.feed and hasattr(self.feed, "add_tokens"):
                self.feed.add_tokens(more)
            else:
                self.tokens.update(more)

    def build_watch(self):
        extra = [s.strip().upper() for s in (self.cfg.get("WATCH") or "").split(",") if s.strip()]
        sig = [b["symbol"] for b in self.trader.signals["buys"]] + list(self.trader.signals["sells"])
        lvu = NIFTY50.split(",") if (self.cfg.get("LV_UNIVERSE") or "NIFTY50").upper() != "OFF" else []     # symbols the low-volume strategy scans
        fno = self.fno.watch_syms() if getattr(self, "fno", None) else []
        self.watch = list(dict.fromkeys(["NIFTY", "BANKNIFTY"] + list(self.paper.s["pos"]) + fno + sig + extra + lvu))[:200]
        self.tokens = {}
        if self.broker == "SHOONYA":
            for s, tok in sh_symbol_tokens(self.req, self.watch).items():
                if tok:
                    self.tokens[tok] = s
        else:
            rows = self.req.get(SCRIP_MASTER, timeout=90).json()
            eq = {r["symbol"][:-3]: r["token"] for r in rows if r.get("exch_seg") == "NSE" and str(r.get("symbol", "")).endswith("-EQ")}
            for s in self.watch:
                tok = INDEX_TOKENS.get(s) or eq.get(s)
                if tok:
                    self.tokens[tok] = s
        self.trader.tokens = {s: t for t, s in self.tokens.items()}
        missing = [s for s in self.watch if s not in self.trader.tokens]
        if missing:
            self.trader.log("warn", f"no {self.broker.title()} symbol code for: {', '.join(missing[:10])}")

    def _boot(self):
        try:
            self._boot_inner()
        except Exception as e:  # noqa
            try:
                self.trader.log("error", f"start-up step failed: {scrub(e, self.cfg)} - it retries after the next restart")
            except Exception:  # noqa
                pass

    def _daily_refresh(self):
        """A copy left running overnight starts the next day fresh: at 08:00-09:00 with nothing open it fetches the newest program and restarts itself
        (the new copy takes over this one's port). Never while a paper trade is open."""
        t = now()
        if t.date().isoformat() == getattr(self, "_born_day", None) or not (480 <= t.hour * 60 + t.minute < 540) or t.weekday() >= 5:
            return
        if self.paper.s.get("pos") or (getattr(self, "fno", None) and self.fno.acct.get("open")) or (getattr(self, "chain_tr", None) and self.chain_tr.s.get("open")):
            return
        self._born_day = t.date().isoformat()                            # try once per day
        try:
            r = self.req.get(f"https://raw.githubusercontent.com/16VITAWS/market-scanner/main/runner/vision_live.py", timeout=40)
            if r.ok and len(r.content) > 100000:
                compile(r.content, "vision_live.py", "exec")
                me = os.path.abspath(__file__)
                open(me + ".new", "wb").write(r.content); os.replace(me + ".new", me)
        except Exception:  # noqa
            pass
        try:
            import subprocess
            kw = {"creationflags": 0x00000010} if os.name == "nt" else {}      # new console window on Windows
            subprocess.Popen([sys.executable, os.path.abspath(__file__)], cwd=os.path.dirname(os.path.abspath(__file__)), **kw)
            self.trader.log("start", "new trading day: restarting with the newest program")
        except Exception:  # noqa
            pass

    def _boot_inner(self):
        """Everything that needs the internet runs here, in the background, so the screen opens at once and a slow download can never freeze the start."""
        self.refresh_portal()
        need = ("SHOONYA_UID", "SHOONYA_CLIENT_ID", "SHOONYA_SECRET") if self.broker == "SHOONYA" else \
            ("ANGEL_API_KEY", "ANGEL_CLIENT_ID", "ANGEL_PASSWORD", "ANGEL_TOTP_SECRET")
        missing = [k for k in need if not self.cfg.get(k)]
        if missing:
            self.trader.log("setup", f"Add your {self.broker.title()} details to {SETTINGS} (missing: {', '.join(missing)}), then restart. No prices until then.")
        else:
            try:
                self.build_watch()
            except Exception as e:  # noqa
                self.trader.log("error", f"could not load the symbol list: {scrub(e, self.cfg)} - restart to retry")
            self.load_options()                                            # add today's two option legs to the stream
            if self.broker == "SHOONYA":
                self.feed = ShoonyaFeed(self.cfg, self.book, self.tokens, self.sh_auth)
                if not self.sh_auth.session:
                    self.trader.log("login", "Click 'Login to Shoonya' at the top of this screen (once a day).")
            else:
                self.feed = Feed(self.cfg, self.book, self.tokens)
            self.trader.feed = self.feed; self.opt.feed = self.feed; self.feed.start()
            self.delayed = PortalDelayedFeed(self.req, self.book, lambda: list(self.watch),
                                             lambda: self.feed is None or self.feed.health().get("state") != "LIVE")
            self.delayed.start()
            if self.broker == "SHOONYA" and not self.sh_auth.session:
                self.trader.log("start", f"PAPER engine running ({self.trader.mode()} mode) on the portal's DELAYED prices (~15 min) until the "
                                         f"Shoonya login works; then it switches to live ticks for {len(self.tokens)} symbols. Real orders: BLOCKED.")
            else:
                self.trader.log("start", f"{self.broker}: connecting to {len(self.tokens)} symbols in {self.trader.mode()} mode")
        threading.Thread(target=self._lv_backfill_loop, daemon=True).start()
        threading.Thread(target=self._fs_history_loop, daemon=True).start()
        threading.Thread(target=self._fno_loop, daemon=True).start()

    def run(self):
        os.makedirs(HOME, exist_ok=True)
        self._born_day = now().date().isoformat()
        port = int(self.cfg.get("PORT") or 8765)
        srv = None
        for attempt in range(4):
            try:
                srv = QuietServer(("127.0.0.1", port), make_handler(self))
                break
            except OSError:
                if attempt < 3:                                           # an older copy is running: ask it to close, take over
                    try:
                        self.req.post(f"http://127.0.0.1:{port}/quit", headers={"X-Vision": "1", "Origin": f"http://127.0.0.1:{port}"}, timeout=5)
                    except Exception:  # noqa
                        pass
                    time.sleep(3)
                    if attempt == 1:
                        kill_old_copy(port)                                # it did not answer (frozen after sleep?): close only a stuck 16VITAWS copy
        if srv is None:
            print(f"\n  16VITAWS LIVE is already running on this computer (port {port}). Nothing to do - open the 16VITAWS portal.\n", flush=True)
            return
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        threading.Thread(target=self._ip_loop, daemon=True).start()
        print(f"\n  VISION LIVE screen:  http://127.0.0.1:{port}\n", flush=True)
        print("  Starting: the live screen is open now; prices and the stock list load in the background (about a minute).\n", flush=True)
        threading.Thread(target=self._boot, daemon=True).start()
        seen = {}
        last_portal = time.time()
        ver, last_slow, last_orders = -1, 0.0, 0.0
        while True:
            ver = self.book.wait_change(ver, 0.5)                          # wakes on the next tick - no fixed polling delay
            try:
                watchdog(self)
            except Exception as e:  # noqa
                self.journal.add("DATA_ERROR", f"data watchdog error: {e}", source="data")
            if time.time() - last_slow > 30:
                last_slow = time.time(); self.periodic(); self._daily_refresh()
            if time.time() - last_orders > 5 and real_active(self):
                last_orders = time.time()
                try:
                    sync_orders(self)
                    if time.time() - getattr(self, "_last_recon", 0) > float(cfgv(self.cfg, "RECONCILE_S")):
                        self._last_recon = time.time(); reconcile(self)
                except Exception as e:  # noqa
                    self.journal.add("BROKER_ERROR", f"order/position sync failed: {scrub(e, self.cfg)}", mode="LIVE", source="broker")
            if time.time() - last_portal > 60:
                self.refresh_portal(); last_portal = time.time()
                self.check_ready()
                self.login_reminder()
                try:
                    self.refresh_chain()
                except Exception as e:  # noqa
                    self.chain_tr.log(f"option chain error: {scrub(e, self.cfg)}")
            try:
                self.run_chain()
            except Exception as e:  # noqa
                self.chain_tr.log(f"option decision error: {scrub(e, self.cfg)}")
            try:
                self.lv.step(self.market)
            except Exception as e:  # noqa
                self.lv.errors.append(f"step: {scrub(e, self.cfg)}"[:200])
            try:
                self.fs.step(self.market)
            except Exception as e:  # noqa
                self.fs.errors.append(f"step: {scrub(e, self.cfg)}"[:200])
            try:
                self.fno.step(self.market)
            except Exception as e:  # noqa
                self.fno.errors.append(f"step: {scrub(e, self.cfg)}"[:200])
            try:
                self.pot.tick()
            except Exception as e:  # noqa
                self.pot.errors.append(f"tick: {scrub(e, self.cfg)}"[:200])
            for s, q in self.book.snapshot().items():                     # act on every symbol that ticked since last pass
                if q.get("recv") != seen.get(s):
                    seen[s] = q.get("recv")
                    if q.get("recv"):
                        self.algo_lat.append((time.time() - q["recv"]) * 1000)   # tick arrived -> algorithm processed it
                    try:
                        if s.startswith("OPT "):
                            self.opt.on_tick(self.market)
                        else:
                            self.trader.on_tick(s, self.market)
                    except Exception as e:  # noqa
                        self.trader.log("error", f"{s}: {e}")


def diagnose(cfg, http=None, out=print):
    """python vision_live.py --diagnose-shoonya : a plain report. Never prints a secret, token or login code."""
    import platform, socket
    http = http or __import__("requests")
    ok = lambda b: "OK" if b else "PROBLEM"
    out("16VITAWS LIVE - Shoonya connection check")
    out(f"  Python              {platform.python_version()} ({sys.executable})")
    out(f"  Shoonya library     none needed - this program talks to Shoonya's official REST/WebSocket API directly (OAuth)")
    for k in ("SHOONYA_UID", "SHOONYA_CLIENT_ID", "SHOONYA_SECRET"):
        out(f"  {k:<19} {'configured' if cfg.get(k) else 'MISSING - add it to ' + SETTINGS}")
    out(f"  Redirect URL        must be exactly http://127.0.0.1:8765/shoonya/callback on Shoonya's Api Key page")
    ip = check_public_ip(http, max_age=0)
    out(f"  Internet address    {ip.get('ip') or ip['status']}" + (f" (services disagree: {', '.join(ip.get('seen', []))})" if ip["status"] == "UNCERTAIN" else ""))
    reg = registered_ip(cfg)
    out(f"  Registered address  {reg or 'unknown - set SHOONYA_REGISTERED_IP in settings.env, or it is learned after the first good login'}")
    if ip.get("ip") and reg:
        out(f"  Address check       {'MATCH' if ip['ip'] == reg else 'MISMATCH - put ' + ip['ip'] + ' in Primary IP Address on Shoonya, click Update'}")
    try:
        socket.getaddrinfo("api.shoonya.com", 443); dns = True
    except OSError:
        dns = False
    out(f"  DNS api.shoonya.com {ok(dns)}")
    try:
        http.get("https://api.shoonya.com/NSE_symbols.txt.zip", timeout=15, stream=True); web = True
    except Exception:  # noqa
        web = False
    out(f"  HTTPS to Shoonya    {ok(web)}")
    a = ShoonyaAuth(cfg, http)
    out(f"  Today's login       {'YES - token saved for today' if a.session else 'NO - click Login to Shoonya in the portal'}")
    out(f"  Mode                {(cfg.get('MODE') or 'PAPER').upper()} (real orders need MODE=REAL plus every safety lock)")
    out("  Note: Shoonya requires a STATIC registered address. Mobile internet changes it, so logins fail until you update it.")


def kill_old_copy(port):
    """Windows: if an older copy of THIS program holds the screen port and no longer answers, stop that process (only one whose command line is vision_live)."""
    if os.name != "nt":
        return
    try:
        import subprocess
        ps = ("$p=(Get-NetTCPConnection -LocalPort %d -State Listen -ErrorAction SilentlyContinue | Select -First 1).OwningProcess; "
              "if($p -and $p -ne $PID){ $c=(Get-CimInstance Win32_Process -Filter \"ProcessId=$p\").CommandLine; if($c -match 'vision_live'){ Stop-Process -Id $p -Force } }" % int(port))
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], timeout=20, capture_output=True)
        time.sleep(2)
    except Exception:  # noqa
        pass


def keep_awake():
    """Windows only: ask the PC not to go to idle-sleep while this program runs (screen lock is fine and does not stop it).
    It cannot override closing the lid - set 'When I close the lid: Do nothing' in Windows power settings for that."""
    try:
        import ctypes
        if os.name == "nt":
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)   # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
            return True
    except Exception:  # noqa
        pass
    return False


def main():
    cfg = load_settings()
    if keep_awake():
        print("  Keep-awake: ON (the PC will not idle-sleep while this runs; screen lock is fine).", flush=True)
    if apply_proxy(cfg):
        print("  Fixed internet address: all broker traffic goes through your STATIC_PROXY.", flush=True)
    if "--diagnose-shoonya" in sys.argv:
        diagnose(cfg); return
    try:
        App(cfg).run()
    except KeyboardInterrupt:
        print("stopped")
    except Exception:  # noqa
        audit("crash", error=scrub(traceback.format_exc(), cfg)); raise


if __name__ == "__main__":
    main()
