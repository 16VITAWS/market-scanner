"""
NSE lists fetched at run time - NOTHING here is a hard-coded stock list.

  sector index constituents   archives.nseindia.com/content/indices/<file>.csv     (official NSE sector index lists)
  Nifty 500 + Industry        archives.nseindia.com/content/indices/ind_nifty500list.csv
  F&O eligible underlyings    archives.nseindia.com/content/fo/fo_mktlots.csv        (symbol, lot size per expiry month)
  F&O end-of-day contracts    .../content/fo/BhavCopy_NSE_FO_0_0_0_<YYYYMMDD>_F_0000.csv.zip   (OI, change in OI, volume, EOD premium)

Every fetch is cached to data/universe_cache/. If NSE is unreachable the last good copy is used and labelled CACHED <date>;
if there is no copy either, the list is empty and labelled UNAVAILABLE. Nothing is ever guessed or filled in from memory.
"""
import io, os, csv, json, zipfile, datetime as dt
import requests
import pandas as pd
from .flows import HOSTS, UA

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

# Classification configuration: maps NAMES to sources; it contains no stocks.
# id, display name, official index-list files (tried in order), Nifty 500 'Industry' keywords, excluded words, index id in the symbol master
SECTOR_DEFS = [
    ("BANKING",      "Banking",              ["ind_niftybanklist.csv"],                                       [],                                 [],            "BANKNIFTY"),
    ("PRIVATE_BANK", "Private Banks",        ["ind_nifty_privatebanklist.csv", "ind_niftyprivatebanklist.csv"], [],                               [],            None),
    ("PSU_BANK",     "PSU Banks",            ["ind_niftypsubanklist.csv"],                                    [],                                 [],            "NIFTYPSUBANK"),
    ("FIN_SERVICES", "Financial Services",   ["ind_niftyfinancelist.csv", "ind_niftyfinancialserviceslist.csv"], ["financial services"],          [],            "FINNIFTY"),
    ("IT",           "IT",                   ["ind_niftyitlist.csv"],                                         ["information technology"],         [],            "NIFTYIT"),
    ("AUTO",         "Automobile",           ["ind_niftyautolist.csv"],                                       ["automobile"],                     [],            "NIFTYAUTO"),
    ("PHARMA",       "Pharmaceuticals",      ["ind_niftypharmalist.csv"],                                     [],                                 [],            "NIFTYPHARMA"),
    ("HEALTHCARE",   "Healthcare",           ["ind_niftyhealthcarelist.csv", "ind_niftyhealthcareindexlist.csv"], ["healthcare"],                 [],            None),
    ("FMCG",         "FMCG",                 ["ind_niftyfmcglist.csv"],                                       ["fast moving"],                    [],            "NIFTYFMCG"),
    ("CONS_DURABLES", "Consumer Durables",   ["ind_niftyconsumerdurableslist.csv"],                           ["consumer durables"],              [],            None),
    ("METALS",       "Metals",               ["ind_niftymetallist.csv"],                                      ["metals"],                         [],            "NIFTYMETAL"),
    ("REALTY",       "Realty",               ["ind_niftyrealtylist.csv"],                                     ["realty"],                         [],            "NIFTYREALTY"),
    ("OIL_GAS",      "Oil and Gas",          ["ind_niftyoilgaslist.csv"],                                     ["oil gas", "oil, gas"],            [],            None),
    ("ENERGY",       "Energy",               ["ind_niftyenergylist.csv"],                                     ["oil gas", "oil, gas", "power"],   [],            "NIFTYENERGY"),
    ("INFRA",        "Infrastructure",       ["ind_niftyinfralist.csv"],                                      ["construction"],                   ["materials"], "NIFTYINFRA"),
    ("CAPITAL_GOODS", "Capital Goods",       [],                                                              ["capital goods"],                  [],            None),
    ("CHEMICALS",    "Chemicals",            [],                                                              ["chemicals"],                      [],            None),
    ("TELECOM",      "Telecom",              [],                                                              ["telecom"],                        [],            None),
    ("MEDIA",        "Media",                ["ind_niftymedialist.csv"],                                      ["media"],                          [],            "NIFTYMEDIA"),
    ("CEMENT",       "Cement",               [],                                                              ["construction materials", "cement"], [],          None),
]

NIFTY500_FILE = "ind_nifty500list.csv"
LOTS_PATH = "/content/fo/fo_mktlots.csv"
BHAV_PATH = "/content/fo/BhavCopy_NSE_FO_0_0_0_{ymd}_F_0000.csv.zip"


def now_ist():
    return dt.datetime.now(IST)


def _get_text(path):
    last = None
    for h in HOSTS:
        try:
            r = requests.get(h + path, headers=UA, timeout=25)
            if r.ok and len(r.content) > 50:
                return r.text, h + path
            last = f"HTTP {r.status_code}"
        except Exception as e:  # noqa
            last = str(e)
    raise RuntimeError(last or "unavailable")


def _get_bytes(path):
    last = None
    for h in HOSTS:
        try:
            r = requests.get(h + path, headers=UA, timeout=40)
            if r.ok and len(r.content) > 200:
                return r.content, h + path
            last = f"HTTP {r.status_code}"
        except Exception as e:  # noqa
            last = str(e)
    raise RuntimeError(last or "unavailable")


def fetch_text_cached(path, cache_dir, fetch=None):
    """Returns (text|None, status, url). status: FETCHED | CACHED <date> | UNAVAILABLE: reason.
    `fetch` defaults to this module's _get_text, looked up at call time."""
    fetch = fetch or _get_text
    cp = os.path.join(cache_dir, path.replace("/", "_") + ".json")
    try:
        text, url = fetch(path)
        os.makedirs(cache_dir, exist_ok=True)
        with open(cp, "w") as f:
            json.dump({"fetched": now_ist().isoformat(timespec="seconds"), "url": url, "text": text}, f)
        return text, "FETCHED", url
    except Exception as e:  # noqa
        try:
            c = json.load(open(cp))
            return c["text"], f"CACHED {c['fetched'][:10]}", c.get("url")
        except Exception:  # noqa
            return None, f"UNAVAILABLE: {str(e)[:80]}", None


def parse_constituents(text):
    """NSE index list CSV -> DataFrame[symbol, name, industry]."""
    df = pd.read_csv(io.StringIO(text), skipinitialspace=True)
    df.columns = [c.strip() for c in df.columns]
    col = {c.lower(): c for c in df.columns}
    sym, nm, ind = col.get("symbol"), col.get("company name"), col.get("industry")
    if not sym:
        raise ValueError("no Symbol column")
    out = pd.DataFrame({"symbol": df[sym].astype(str).str.strip(),
                        "name": df[nm].astype(str).str.strip() if nm else df[sym].astype(str).str.strip(),
                        "industry": df[ind].astype(str).str.strip() if ind else "Unknown"})
    return out[(out.symbol != "") & (out.symbol.str.lower() != "nan")].drop_duplicates("symbol").reset_index(drop=True)


def load_nifty500_table(cache_dir, fetch=None):
    text, status, url = fetch_text_cached(f"/content/indices/{NIFTY500_FILE}", cache_dir, fetch)
    if text is None:
        return None, status
    try:
        return parse_constituents(text), status
    except Exception as e:  # noqa
        return None, f"UNAVAILABLE: parse error {e}"


def load_sector_members(cache_dir, nifty500=None, fetch=None):
    """-> ({sector_id: {name, members, source, status, file, index_id}}, {symbol: company name}).
    Sectors with no official list are derived from the Nifty 500 'Industry' column; every unclaimed industry becomes its own sector."""
    out, claimed, names = {}, set(), {}
    have500 = nifty500 is not None and len(nifty500) > 0
    for sid, display, files, kws, excl, idx in SECTOR_DEFS:
        rec = {"id": sid, "name": display, "index_id": idx, "members": [], "source": "UNAVAILABLE", "status": "no source yet", "file": None}
        for fn in files:
            text, status, url = fetch_text_cached(f"/content/indices/{fn}", cache_dir, fetch)
            if text is None:
                rec["status"] = status
                continue
            try:
                df = parse_constituents(text)
            except Exception as e:  # noqa
                rec["status"] = f"parse error {e}"
                continue
            if len(df):
                rec.update(members=df.symbol.tolist(), source="NSE official sector-index list", status=status, file=fn)
                names.update(dict(zip(df.symbol, df.name)))
                break
        match = (lambda s: any(k in s.lower() for k in kws) and not any(x in s.lower() for x in excl)) if kws else (lambda s: False)
        if not rec["members"] and kws and have500:
            m = nifty500[nifty500.industry.map(match)]
            if len(m):
                rec.update(members=m.symbol.tolist(), source="Nifty 500 'Industry' classification (no official sector-index list fetched)", status="derived")
        if kws and have500:
            claimed |= {i for i in nifty500.industry.unique() if match(i)}
        out[sid] = rec
    if have500:
        names.update(dict(zip(nifty500.symbol, nifty500.name)))
        for ind in sorted(set(nifty500.industry.unique()) - claimed - {"Unknown", "nan", ""}):
            sid = "OTHER_" + "".join(ch if ch.isalnum() else "_" for ch in ind.upper())
            out[sid] = {"id": sid, "name": ind, "index_id": None, "members": nifty500[nifty500.industry == ind].symbol.tolist(),
                        "source": "Nifty 500 'Industry' classification", "status": "derived", "file": None, "other": True}
    return out, names


def parse_lots(text):
    """fo_mktlots.csv -> {'months': [...], 'indices': [...], 'stocks': [...]}; rows {symbol, name, lots:{'2026-12': 500,...}}."""
    rows = list(csv.reader(text.replace('\r\n', '\n').replace('\r', '\n').splitlines()))
    hdr_i = next((i for i, r in enumerate(rows) if any(c.strip().upper() == "SYMBOL" for c in r)), None)
    if hdr_i is None:
        raise ValueError("lot list has no SYMBOL header")
    hdr = [c.strip() for c in rows[hdr_i]]
    si = [c.upper() for c in hdr].index("SYMBOL")
    months = []
    for j in range(si + 1, len(hdr)):
        try:
            months.append((j, dt.datetime.strptime(hdr[j].upper(), "%b-%Y").strftime("%Y-%m")))
        except ValueError:
            continue
    section, idx_rows, stk_rows = "indices", [], []
    for r in rows[hdr_i + 1:]:
        cells = [c.strip() for c in r]
        if not any(cells):
            continue
        nonempty = [c for c in cells if c]
        joined = " ".join(cells).lower()
        if len(nonempty) == 1 and "individual securities" in joined:
            section = "stocks"; continue
        if len(nonempty) == 1 and "indices" in joined:
            section = "indices"; continue
        if len(cells) <= si or not cells[si]:
            continue
        lots = {}
        for j, ym in months:
            try:
                v = int(float(cells[j])) if j < len(cells) and cells[j] not in ("", "-") else None
            except ValueError:
                v = None
            if v:
                lots[ym] = v
        if not lots:
            continue
        rec = {"symbol": cells[si], "name": cells[0] if si > 0 and cells[0] else cells[si], "lots": lots}
        (idx_rows if section == "indices" else stk_rows).append(rec)
    return {"months": [m for _, m in months], "indices": idx_rows, "stocks": stk_rows}


def load_lots(cache_dir, fetch=None):
    empty = {"months": [], "indices": [], "stocks": []}
    text, status, url = fetch_text_cached(LOTS_PATH, cache_dir, fetch)
    if text is None:
        return empty, status, url
    try:
        return parse_lots(text), status, url
    except Exception as e:  # noqa
        return empty, f"UNAVAILABLE: parse error {e}", url


def _num(x):
    try:
        s = str(x).strip().replace(",", "")
        return float(s) if s not in ("", "-", "nan", "None") else None
    except Exception:
        return None


def parse_bhav(text):
    """UDiFF F&O bhavcopy -> DataFrame of contracts: sym, tp, expiry, strike, opt, close, settle, underlying_px, oi, chg_oi, volume, value, lot, kind, stock."""
    df = pd.read_csv(io.StringIO(text), skipinitialspace=True)
    df.columns = [c.strip() for c in df.columns]
    if not {"TckrSymb", "FinInstrmTp", "XpryDt"} <= set(df.columns):
        raise ValueError("bhavcopy columns not recognised: " + ", ".join(df.columns[:8]))
    g = lambda c: df[c].map(_num) if c in df else pd.Series([None] * len(df), dtype="float64")
    out = pd.DataFrame({
        "sym": df["TckrSymb"].astype(str).str.strip(),
        "tp": df["FinInstrmTp"].astype(str).str.strip().str.upper(),
        "expiry": pd.to_datetime(df["XpryDt"], errors="coerce").dt.date,
        "strike": g("StrkPric"),
        "opt": df["OptnTp"].astype(str).str.strip().str.upper() if "OptnTp" in df else "",
        "close": g("ClsPric"), "settle": g("SttlmPric"), "underlying_px": g("UndrlygPric"),
        "oi": g("OpnIntrst"), "chg_oi": g("ChngInOpnIntrst"), "volume": g("TtlTradgVol"), "value": g("TtlTrfVal"), "lot": g("NewBrdLotQty"),
    })
    out["kind"] = out.tp.map(lambda t: "FUT" if t in ("STF", "IDF") else ("OPT" if t in ("STO", "IDO") else None))
    out["stock"] = out.tp.isin(["STF", "STO"])
    return out[out.kind.notna() & out.expiry.notna()].reset_index(drop=True)


def load_bhav(cache_dir, today=None, holidays=(), fetch=None, max_back=7):
    """Latest F&O bhavcopy on or before `today`. -> (DataFrame|None, date|None, status).
    The raw file is large, so it is not written to disk (the daily job commits data/ to GitHub Pages)."""
    fetch = fetch or _get_bytes
    d, tries, errs = (today or now_ist().date()), 0, []
    while tries < max_back + 3 and len(errs) < max_back:
        if d.weekday() < 5 and str(d) not in set(holidays):
            try:
                raw, url = fetch(BHAV_PATH.format(ymd=d.strftime("%Y%m%d")))
                z = zipfile.ZipFile(io.BytesIO(raw))
                return parse_bhav(z.read(z.namelist()[0]).decode("utf-8", "ignore")), d, "FETCHED " + str(d)
            except Exception as e:  # noqa
                errs.append(f"{d}: {str(e)[:60]}")
        d -= dt.timedelta(days=1)
        tries += 1
    return None, None, "UNAVAILABLE: " + "; ".join(errs[:2])
