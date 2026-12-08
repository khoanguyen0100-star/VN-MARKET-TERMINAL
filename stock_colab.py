# -*- coding: utf-8 -*-
"""VN Market Terminal v2 — một file cho Google Colab.

Khác bản cũ:
  - Danh mục mã lấy động từ VNDirect (1.500+ mã, 3 sàn), không còn VN30/EXTRA hardcode.
  - Search chạy trên toàn bộ mã niêm yết.
  - VN30 lấy từ rổ chỉ số thật (indexCode:VN30).
  - Có định giá P/E, P/B, BVPS, cổ tức kèm ngày số liệu (cảnh báo nếu cũ).
  - Ngành lấy chỉ số ngành thật từ VND dchart (VNFIN, VNREAL, ...).
  - BCTC, dòng tiền, thoả thuận, tin tức, vĩ mô giữ nguồn thật như bản cũ.

Chạy trong Colab: dán cả file vào 1 cell rồi chạy. Cuối file tự bật server + iframe.
"""

from __future__ import annotations

import json
import math
import os
import re
import statistics
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET

try:
    import requests
    from fastapi import FastAPI, HTTPException, Query
    from fastapi.responses import HTMLResponse, Response
    import uvicorn
except ImportError:  # Colab trắng
    import subprocess
    import sys

    subprocess.check_call(
        [sys.executable, "-m", "pip", "install", "-q", "requests", "fastapi", "uvicorn"]
    )
    import requests
    from fastapi import FastAPI, HTTPException, Query
    from fastapi.responses import HTMLResponse, Response
    import uvicorn


# ==================================================================
# config
# ==================================================================
VN_TZ = timezone(timedelta(hours=7))
try:
    ROOT = os.path.dirname(os.path.abspath(__file__))
except NameError:  # cell Colab không có __file__
    ROOT = os.getcwd()
CACHE_DIR = os.path.join(ROOT, "data", "cache")
os.makedirs(CACHE_DIR, exist_ok=True)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

STOCK_URL = "https://services.entrade.com.vn/chart-api/v2/ohlcs/stock"
INDEX_URL = "https://services.entrade.com.vn/chart-api/v2/ohlcs/index"
VND_CHART = "https://dchart-api.vndirect.com.vn/dchart/history"
VND_STOCKS = "https://api-finfo.vndirect.com.vn/v4/stocks"
VND_RATIOS = "https://api-finfo.vndirect.com.vn/v4/ratios"
VND_FOREIGN = "https://api-finfo.vndirect.com.vn/v4/foreigns"
FLOW_URL = "https://api-finance-t19.24hmoney.vn/v1/web/stock/statistic-investor-history"
CAFEF_PT = "https://cafef.vn/du-lieu/Ajax/PageNew/DataHistory/PriceHistory.ashx"
CAFEF_NN = "https://cafef.vn/du-lieu/Ajax/PageNew/DataGDNN/GDNuocNgoai.ashx"
CAFEF_TD = "https://cafef.vn/du-lieu/Ajax/PageNew/DataHistory/GDTuDoanh.ashx"
MACRO_URL = "https://laisuattietkiem.vn/data/macro/latest.json"
VCB_URL = "https://portal.vietcombank.com.vn/Usercontrols/TVPortal.TyGia/pXML.aspx"

PRICE_TTL = 900
PRICE_TTL_OFF = 3600
UNIVERSE_TTL = 12 * 3600
VAL_TTL = 12 * 3600
FLOW_TTL = 6 * 3600
FIN_TTL = 12 * 3600
SECTOR_TTL = 1800
MACRO_TTL = 1800
NEWS_TTL = 600
MKT_TTL = 300

SECTOR_GROUPS = [
    {"slug": "tai-chinh", "name": "Tài chính", "index": "VNFIN"},
    {"slug": "bat-dong-san", "name": "Bất động sản", "index": "VNREAL"},
    {"slug": "cong-nghe", "name": "Công nghệ", "index": "VNIT"},
    {"slug": "cong-nghiep", "name": "Công nghiệp", "index": "VNIND"},
    {"slug": "hang-hoa-thiet-yeu", "name": "Hàng hóa thiết yếu", "index": "VNCONS"},
    {"slug": "hang-hoa-khong-thiet-yeu", "name": "Hàng hóa không thiết yếu", "index": "VNCOND"},
    {"slug": "cham-soc-suc-khoe", "name": "Chăm sóc sức khỏe", "index": "VNHEAL"},
    {"slug": "nang-luong", "name": "Năng lượng", "index": "VNENE"},
    {"slug": "nguyen-vat-lieu", "name": "Nguyên vật liệu", "index": "VNMAT"},
    {"slug": "tien-ich", "name": "Tiện ích", "index": "VNUTI"},
]
SECTOR_NAMES = {g["slug"]: g["name"] for g in SECTOR_GROUPS}

# Bảng ngành cho các mã quen thuộc. Mã mới chưa có trong bảng sẽ được đoán theo tên
# công ty; không đoán được thì xếp vào "khac" và vẫn tra cứu được bình thường.
SECTOR_TICKERS = {
    "tai-chinh": "ACB BID BVH CTG EIB FTS HCM HDB LPB MBB MSB OCB SHB SSB SSI STB SHS TCB TPB VCB VIB VIX VND VPB VCI",
    "bat-dong-san": "BCM CII DIG DXG IDC KBC KDH KOS NLG NVL PDR SZC TCH VHM VIC VPI VRE",
    "cong-nghe": "FPT CMG CTR",
    "cong-nghiep": "CTD GEX GMD HAH HHV LCG PC1 REE SCS VCG VSC VTP VJC HVN",
    "hang-hoa-thiet-yeu": "ANV DBC DGW HAG KDC PAN SBT TNG VHC NAF MSN SAB VNM",
    "hang-hoa-khong-thiet-yeu": "FRT MWG PNJ TLG",
    "cham-soc-suc-khoe": "DHC DHG IMP DBD",
    "nang-luong": "BSR GAS PLX POW PVD PVS PVT",
    "nguyen-vat-lieu": "AAA BMP DCM DGC DPR GVR HPG HSG NKG PHR PTB VGC CSV",
    "tien-ich": "NT2 BWE POW",
}
SECTOR_BY_TICKER: dict[str, str] = {}
for _slug, _codes in SECTOR_TICKERS.items():
    for _code in _codes.split():
        SECTOR_BY_TICKER.setdefault(_code, _slug)

_SECTOR_HINTS = [
    (("ngân hàng", "bank", "chứng khoán", "securities", "bảo hiểm", "insurance"), "tai-chinh"),
    (("bất động sản", "real estate", "địa ốc", "khu công nghiệp", "hạ tầng khu"), "bat-dong-san"),
    (("công nghệ", "technology", "phần mềm", "software", "viễn thông", "telecom"), "cong-nghe"),
    (("xây dựng", "construction", "cảng", "logistics", "vận tải", "hàng không"), "cong-nghiep"),
    (("thực phẩm", "food", "sữa", "dairy", "thủy sản", "nông nghiệp", "dệt may"), "hang-hoa-thiet-yeu"),
    (("bán lẻ", "retail", "ô tô", "du lịch", "khách sạn", "trang sức"), "hang-hoa-khong-thiet-yeu"),
    (("dược", "pharma", "y tế", "bệnh viện", "healthcare"), "cham-soc-suc-khoe"),
    (("dầu khí", "oil", "gas", "xăng dầu", "năng lượng", "điện gió", "điện mặt trời"), "nang-luong"),
    (("thép", "steel", "hóa chất", "chemical", "nhựa", "phân bón", "xi măng", "vật liệu"), "nguyen-vat-lieu"),
    (("cấp nước", "water", "môi trường", "tiện ích", "thủy điện", "nhiệt điện"), "tien-ich"),
]

SEED_VN30 = (
    "ACB BCM BID BVH CTG FPT GAS GVR HDB HPG MBB MSN MWG PLX POW SAB SSI STB TCB TPB VCB VHM "
    "VIB VIC VJC VNM VPB VRE LPB SHB"
).split()
SEED_EXTRA = (
    "AAA ANV BMP BSR CII CMG CTD CTR DBC DCM DGC DGW DHC DIG DPM DPR DXG EIB FRT FTS GEX GMD "
    "HAG HAH HCM HDG HHV HSG IDC KBC KDC KDH KOS LCG MSB NKG NLG NT2 NVL OCB PAN PC1 PDR PET "
    "PHR PNJ PVD PVS PVT REE SBT SCS SHS SSB SZC TCH TNG VCG VCI VGC VHC VIX VND VPI VSC PTB "
    "TLG HVN CSV NAF VTP"
).split()
SEED_ETFS = [
    {"symbol": "E1VFVN30", "name": "DCVFM VN30 ETF", "bench": "VN30"},
    {"symbol": "FUEVFVND", "name": "DCVFM VNDIAMOND ETF", "bench": "VNINDEX"},
    {"symbol": "FUESSVFL", "name": "SSIAM VNFL ETF", "bench": "VNINDEX"},
    {"symbol": "FUEVN100", "name": "DCVFM VN100 ETF", "bench": "VNINDEX"},
    {"symbol": "FUEDCMID", "name": "DCVFM VNMIDCAP ETF", "bench": "VNINDEX"},
    {"symbol": "FUEMAV30", "name": "MAFM VN30 ETF", "bench": "VN30"},
    {"symbol": "FUESSV30", "name": "SSIAM VN30 ETF", "bench": "VN30"},
    {"symbol": "FUEKIV30", "name": "KIM VN30 ETF", "bench": "VN30"},
    {"symbol": "FUEKIVFS", "name": "KIM Growth VNFINSELECT", "bench": "VNINDEX"},
]
INDICES = [
    {"symbol": "VNINDEX", "name": "VN-Index"},
    {"symbol": "VN30", "name": "VN30-Index"},
    {"symbol": "HNX", "name": "HNX-Index"},
]


# ==================================================================
# cache: single-flight + stale-while-revalidate
# ==================================================================
_local = threading.local()
_HTTP_SEM = threading.BoundedSemaphore(10)
_CACHE_LOCKS: dict[str, threading.Lock] = {}
_CACHE_GUARD = threading.Lock()


class HttpError(RuntimeError):
    pass


def session() -> requests.Session:
    s = getattr(_local, "s", None)
    if s is None:
        s = requests.Session()
        s.headers.update(HEADERS)
        _local.s = s
    return s


def get(url: str, params: dict | None = None, timeout: int = 20, retries: int = 2,
        referer: str | None = None) -> requests.Response:
    last: Exception | None = None
    headers = {"Referer": referer, "Origin": referer[:-1]} if referer else None
    for attempt in range(retries + 1):
        try:
            with _HTTP_SEM:
                r = session().get(url, params=params, timeout=timeout, headers=headers)
            if r.status_code == 200:
                return r
            last = HttpError(f"HTTP {r.status_code} tại {url}")
            if r.status_code in (400, 404):
                break
        except requests.RequestException as exc:
            last = HttpError(str(exc))
        time.sleep(0.3 * (attempt + 1))
    raise last or HttpError(url)


def get_json(url: str, params: dict | None = None, **kw):
    r = get(url, params=params, **kw)
    try:
        return r.json()
    except ValueError as exc:
        raise HttpError(f"JSON không hợp lệ từ {url}") from exc


def get_text(url: str, params: dict | None = None, **kw) -> str:
    return get(url, params=params, **kw).text


def safe_float(value, default=None):
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().replace(",", "").replace("%", "").replace("+", "").replace("\u2212", "-")
    try:
        return float(s)
    except ValueError:
        return default


def _path(key: str) -> str:
    return os.path.join(CACHE_DIR, re.sub(r"[^A-Za-z0-9_.-]", "_", key) + ".json")


def cache_get(key: str):
    try:
        with open(_path(key), encoding="utf-8") as f:
            rec = json.load(f)
        return rec.get("ts"), rec.get("value")
    except (OSError, ValueError):
        return None, None


def cache_put(key: str, value) -> float:
    tmp = _path(key) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"ts": time.time(), "value": value}, f, ensure_ascii=False)
    os.replace(tmp, _path(key))
    return time.time()


def _lock_for(key: str) -> threading.Lock:
    with _CACHE_GUARD:
        lock = _CACHE_LOCKS.get(key)
        if lock is None:
            lock = _CACHE_LOCKS[key] = threading.Lock()
        return lock


def _refresh(key: str, fn, lock: threading.Lock):
    try:
        cache_put(key, fn())
    except Exception:
        pass
    finally:
        lock.release()


def cached(key: str, ttl: int, fn, force: bool = False):
    ts, val = cache_get(key)
    now = time.time()
    if not force and ts is not None and (now - ts) < ttl and val is not None:
        return val, {"age": int(now - ts), "cached": True, "updated": ts}
    lock = _lock_for(key)
    # Bản cũ còn trong 6×TTL: trả ngay, làm mới ở nền.
    if not force and val is not None and ts is not None and (now - ts) < ttl * 6:
        if lock.acquire(blocking=False):
            threading.Thread(target=_refresh, args=(key, fn, lock), daemon=True).start()
        return val, {"age": int(now - ts), "cached": True, "stale": True, "updated": ts}
    with lock:
        ts2, val2 = cache_get(key)
        if not force and ts2 is not None and (time.time() - ts2) < ttl and val2 is not None:
            return val2, {"age": int(time.time() - ts2), "cached": True, "updated": ts2}
        val2 = fn()
        ts2 = cache_put(key, val2)
        return val2, {"age": 0, "cached": False, "updated": ts2}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn")


def _sector_from_name(name: str) -> str:
    low = _norm(name)
    for terms, slug in _SECTOR_HINTS:
        if any(_norm(t) in low for t in terms):
            return slug
    return "khac"


# ==================================================================
# universe: toàn bộ mã niêm yết, VN30, ETF
# ==================================================================
def _fetch_listed_stocks() -> list[dict]:
    payload = get_json(VND_STOCKS, {"q": "type:STOCK~status:listed", "size": 5000}, timeout=40)
    rows = payload.get("data") or []
    if len(rows) < 100:
        raise HttpError("VNDirect không trả đủ danh sách niêm yết")
    return rows


def _fetch_vn30() -> set[str]:
    rows = get_json(VND_STOCKS, {"q": "indexCode:VN30", "size": 100}, timeout=20).get("data") or []
    return {str(r.get("code") or "").upper() for r in rows if r.get("code")}


def _fetch_etfs() -> list[dict]:
    try:
        rows = get_json(VND_STOCKS, {"q": "type:ETF~status:listed", "size": 300}, timeout=20).get("data") or []
    except HttpError:
        rows = []
    out = []
    for r in rows:
        code = str(r.get("code") or "").upper()
        if code:
            out.append({"symbol": code, "name": r.get("companyName") or code, "bench": "VNINDEX"})
    return out


def _seed_universe() -> list[dict]:
    items = []
    for code in SEED_VN30 + SEED_EXTRA:
        items.append({
            "symbol": code, "name": code, "exchange": "HOSE",
            "sector": SECTOR_BY_TICKER.get(code) or "khac",
            "is_etf": False, "vn30": code in SEED_VN30,
        })
    for e in SEED_ETFS:
        items.append({
            "symbol": e["symbol"], "name": e["name"], "exchange": "HOSE",
            "sector": "etf", "is_etf": True, "vn30": False, "bench": e.get("bench"),
        })
    return items


_UNI_MEM: dict = {"ts": 0.0, "data": None}


def universe(ttl: int = UNIVERSE_TTL):
    now = time.time()
    if _UNI_MEM["data"] is not None and (now - _UNI_MEM["ts"]) < ttl:
        return _UNI_MEM["data"], {"cached": True, "age": int(now - _UNI_MEM["ts"]), "updated": _UNI_MEM["ts"]}

    def fetch():
        try:
            stocks = _fetch_listed_stocks()
            vn30 = _fetch_vn30()
            etfs = _fetch_etfs()
            source = "VNDirect listing"
        except HttpError:
            items = _seed_universe()
            return {"items": items, "source": "seed (VNDirect lỗi)", "count": len(items)}

        items, seen = [], set()
        for r in stocks:
            code = str(r.get("code") or "").strip().upper()
            name = str(r.get("companyName") or r.get("shortName") or code).strip()
            if not code or not name or code in seen:
                continue
            seen.add(code)
            items.append({
                "symbol": code,
                "name": name,
                "short": str(r.get("shortName") or code),
                "exchange": str(r.get("floor") or "").upper(),
                "sector": SECTOR_BY_TICKER.get(code) or _sector_from_name(name),
                "is_etf": False,
                "vn30": code in vn30,
            })
        for e in etfs:
            code = e["symbol"]
            if code in seen:
                continue
            seen.add(code)
            items.append({
                "symbol": code, "name": e["name"], "short": code,
                "exchange": "HOSE", "sector": "etf",
                "is_etf": True, "vn30": False, "bench": e.get("bench"),
            })
        if len(items) < 100:
            items = _seed_universe()
            return {"items": items, "source": "seed (listing quá ít)", "count": len(items)}
        items.sort(key=lambda x: x["symbol"])
        return {"items": items, "source": source, "count": len(items), "vn30": sorted(vn30)}

    data, meta = cached("universe_v2", ttl, fetch)
    if data and not meta.get("stale"):
        _UNI_MEM.update({"ts": time.time(), "data": data})
    return data, meta


def all_items() -> list[dict]:
    return universe()[0]["items"]


_BY_MEM: dict = {"ref": None, "value": {}}


def by_symbol() -> dict[str, dict]:
    data, _ = universe()
    if _BY_MEM["ref"] is not data:
        _BY_MEM["ref"] = data
        _BY_MEM["value"] = {it["symbol"]: it for it in data["items"]}
    return _BY_MEM["value"]


def search_symbols(q: str, limit: int = 15) -> list[dict]:
    q = (q or "").strip().upper()
    if not q:
        return []
    needle = _norm(q)
    hits = []
    for it in all_items():
        sym = it["symbol"]
        score = 0
        if sym == q:
            score = 100
        elif sym.startswith(q):
            score = 80
        elif needle in _norm(it["name"]):
            score = 50
        elif needle in _norm(SECTOR_NAMES.get(it["sector"], "")):
            score = 20
        if score:
            hits.append((score, it))
    hits.sort(key=lambda x: (-x[0], x[1]["symbol"]))
    return [
        {
            "symbol": it["symbol"], "name": it["name"], "exchange": it["exchange"],
            "sector": it["sector"], "sectorName": SECTOR_NAMES.get(it["sector"], "Khác"),
            "is_etf": it["is_etf"], "vn30": it["vn30"],
        }
        for _, it in hits[:limit]
    ]


# ==================================================================
# prices + indicators
# ==================================================================
def _is_trading_time() -> bool:
    now = datetime.now(VN_TZ)
    hm = now.hour * 60 + now.minute
    return now.weekday() < 5 and (540 <= hm <= 690 or 780 <= hm <= 885)


def _price_ttl() -> int:
    return PRICE_TTL if _is_trading_time() else PRICE_TTL_OFF


def _date_of(ts) -> str:
    return datetime.fromtimestamp(int(ts), VN_TZ).strftime("%Y-%m-%d")


def _normalize_ohlc(raw: dict, is_index: bool) -> list[dict]:
    t = raw.get("t") or []
    o, h, l, c, v = (raw.get(k) or [] for k in ("o", "h", "l", "c", "v"))
    rows = []
    for i in range(len(t)):
        try:
            rows.append({
                "date": _date_of(t[i]),
                "o": float(o[i]), "h": float(h[i]), "l": float(l[i]),
                "c": float(c[i]), "v": float(v[i] or 0),
            })
        except (IndexError, TypeError, ValueError):
            continue
    rows.sort(key=lambda r: r["date"])
    if rows and not is_index and statistics.median(r["c"] for r in rows) < 500:
        for r in rows:  # entrade trả nghìn đồng
            for k in ("o", "h", "l", "c"):
                r[k] = round(r[k] * 1000, 2)
    return rows


def _from_entrade(symbol: str, is_index: bool, days: int) -> list[dict]:
    now = int(time.time())
    frm = now - int(days * 1.7 * 86400)
    raw = get_json(
        INDEX_URL if is_index else STOCK_URL,
        {"resolution": "1D", "symbol": symbol, "from": frm, "to": now},
    )
    if isinstance(raw, dict) and raw.get("status"):
        raise HttpError(f"Mã không hợp lệ: {symbol}")
    return _normalize_ohlc(raw, is_index)


def _from_vnd(symbol: str, is_index: bool, days: int) -> list[dict]:
    now = int(time.time())
    frm = now - int(days * 1.7 * 86400)
    raw = get_json(
        VND_CHART, {"resolution": "D", "symbol": symbol, "from": frm, "to": now},
        referer="https://dboard.vndirect.com.vn/", timeout=25,
    )
    if raw.get("s") != "ok":
        raise HttpError(f"VNDirect không có dữ liệu {symbol}")
    return _normalize_ohlc(raw, is_index)


def bars(symbol: str, days: int = 400, is_index: bool = False, ttl: int | None = None):
    symbol = symbol.upper()

    def fetch():
        try:
            rows = _from_entrade(symbol, is_index, days)
        except HttpError:
            rows = []
        if len(rows) < 30:
            rows = _from_vnd(symbol, is_index, days)
        return rows

    rows, meta = cached(f"px_{symbol}_{days}", ttl or _price_ttl(), fetch)
    return rows, meta


def _pct(a, b):
    if a is None or b in (None, 0):
        return None
    return (a / b - 1) * 100


def _ma(xs, n):
    return sum(xs[-n:]) / n if len(xs) >= n else None


def _rsi(closes, n=14):
    if len(closes) < n + 1:
        return None
    gains = losses = 0.0
    for i in range(-n, 0):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    if losses == 0:
        return 100.0
    return round(100 - 100 / (1 + (gains / n) / (losses / n)), 2)


def _atr(rows, n=14):
    if len(rows) < n + 1:
        return None
    trs = []
    for i in range(-n, 0):
        prev = rows[i - 1]["c"]
        trs.append(max(rows[i]["h"] - rows[i]["l"], abs(rows[i]["h"] - prev), abs(rows[i]["l"] - prev)))
    return sum(trs) / n


def metrics(rows: list[dict], is_index: bool = False) -> dict | None:
    if not rows:
        return None
    closes = [r["c"] for r in rows]
    last = rows[-1]
    ma20, ma50, ma200 = _ma(closes, 20), _ma(closes, 50), _ma(closes, 200)
    atr = _atr(rows)
    year = last["date"][:4]
    base_ytd = next((r["c"] for r in rows if r["date"][:4] == year), None)
    prior = [r for r in rows if r["date"][:4] < year]
    if prior:
        base_ytd = prior[-1]["c"]
    vols = [r["v"] for r in rows[-20:]]
    vals = [r["c"] * r["v"] for r in rows[-20:]]
    return {
        "date": last["date"],
        "close": round(closes[-1], 2),
        "unit": "điểm" if is_index else "đ",
        "change": round(closes[-1] - closes[-2], 2) if len(closes) > 1 else None,
        "chg1d": round(_pct(closes[-1], closes[-2]), 2) if len(closes) > 1 else None,
        "ret1w": round(_pct(closes[-1], closes[-6]), 2) if len(closes) > 6 else None,
        "ret1m": round(_pct(closes[-1], closes[-22]), 2) if len(closes) > 22 else None,
        "ret3m": round(_pct(closes[-1], closes[-64]), 2) if len(closes) > 64 else None,
        "ret6m": round(_pct(closes[-1], closes[-126]), 2) if len(closes) > 126 else None,
        "ret1y": round(_pct(closes[-1], closes[-251]), 2) if len(closes) > 251 else None,
        "ytd": round(_pct(closes[-1], base_ytd), 2) if base_ytd else None,
        "ma20": round(ma20, 2) if ma20 else None,
        "ma50": round(ma50, 2) if ma50 else None,
        "ma200": round(ma200, 2) if ma200 else None,
        "above_ma200": round(_pct(closes[-1], ma200), 2) if ma200 else None,
        "rsi14": _rsi(closes),
        "atr14": round(atr, 2) if atr else None,
        "high52": max(r["h"] for r in rows[-251:]),
        "low52": min(r["l"] for r in rows[-251:]),
        "vol20": int(sum(vols) / len(vols)) if vols else None,
        "val20": int(sum(vals) / len(vals)) if vals else None,
        "bars": len(rows),
    }


def series(rows: list[dict], n: int | None = None) -> list[dict]:
    data = rows[-n:] if n else rows
    return [{"date": r["date"], "c": r["c"], "v": r["v"]} for r in data]


def normalized(rows: list[dict], n: int = 250) -> list[dict]:
    data = rows[-n:]
    if not data:
        return []
    base = data[0]["c"]
    return [{"date": r["date"], "value": round((r["c"] / base - 1) * 100, 2)} for r in data] if base else []


# ==================================================================
# valuation (VNDirect ratios)
# ==================================================================
RATIO_CODES = {
    "pe": "PRICE_TO_EARNINGS",
    "pb": "PRICE_TO_BOOK",
    "bvps": "BVPS_CR",
    "div_yield": "DIVIDEND_YIELD",
    "market_cap": "MARKETCAP",
}


def _ratio(symbol: str, code: str, ttl: int):
    """Một ratio, lấy đúng bản mới nhất (sort reportDate:desc)."""

    def fetch():
        payload = get_json(VND_RATIOS, {
            "q": f"code:{symbol}~ratioCode:{code}",
            "size": 1, "sort": "reportDate:desc",
        }, timeout=20)
        row = (payload.get("data") or [None])[0]
        if not row:
            return None
        return {"value": safe_float(row.get("value")), "as_of": str(row.get("reportDate") or "")[:10]}

    return cached(f"ratio_{symbol}_{code}", ttl, fetch)


def valuation(symbol: str, ttl: int = VAL_TTL):
    """P/E, P/B, BVPS, cổ tức, vốn hoá — mỗi chỉ tiêu lấy bản mới nhất kèm ngày."""

    def fetch():
        out: dict = {}
        dates: list[str] = []
        with ThreadPoolExecutor(max_workers=5) as ex:
            futs = {key: ex.submit(_ratio, symbol, code, ttl) for key, code in RATIO_CODES.items()}
            for key, fut in futs.items():
                try:
                    row = fut.result()[0]
                except HttpError:
                    row = None
                out[key] = row
                if row and row.get("as_of"):
                    dates.append(row["as_of"])

        def num(key):
            row = out.get(key)
            return row.get("value") if row else None

        as_of = max(dates) if dates else None
        stale = True
        if as_of:
            try:
                stale = (datetime.now(VN_TZ).date() - date.fromisoformat(as_of)).days > 400
            except ValueError:
                stale = True
        dy = num("div_yield")
        if dy is not None and abs(dy) < 1:
            dy *= 100
        cap = num("market_cap")
        return {
            "pe": round(num("pe"), 2) if num("pe") is not None else None,
            "pb": round(num("pb"), 2) if num("pb") is not None else None,
            "bvps": round(num("bvps"), 0) if num("bvps") is not None else None,
            "div_yield": round(dy, 2) if dy is not None else None,
            "market_cap": round(cap / 1e9, 0) if cap is not None else None,
            "as_of": as_of,
            "stale": stale,
            "source": "VNDirect ratios (latest)",
        }

    data, meta = cached(f"val_{symbol}", ttl, fetch)
    return data, meta


# ==================================================================
# flows: khối ngoại + tự doanh + thoả thuận
# ==================================================================
def _iso(ts) -> str:
    if isinstance(ts, str):
        s = ts.strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s[:10]):
            return s[:10]
        ts = safe_float(s)
    ts = float(ts)
    if ts > 1e11:
        ts /= 1000
    return datetime.fromtimestamp(ts, VN_TZ).strftime("%Y-%m-%d")


def _dmy_to_iso(s: str) -> str:
    try:
        d, m, y = str(s).strip().split("/")
        return f"{y}-{m.zfill(2)}-{d.zfill(2)}"
    except ValueError:
        return str(s)


def _flow_24h(symbol: str, ttl: int = FLOW_TTL):
    def fetch():
        payload = get_json(FLOW_URL, {"symbol": symbol}, timeout=20)
        rows = []
        for it in payload.get("data") or []:
            ts = it.get("trading_date")
            if not ts:
                continue
            fb = safe_float(it.get("foreign_buy_matched"), 0) or 0
            fs = safe_float(it.get("foreign_sell_matched"), 0) or 0
            pb = safe_float(it.get("proprietary_buy_matched"), 0) or 0
            ps = safe_float(it.get("proprietary_sell_matched"), 0) or 0
            rows.append({
                "date": _iso(ts), "close": safe_float(it.get("close_value")),
                "foreign_buy": fb, "foreign_sell": fs, "foreign_net": fb - fs,
                "prop_buy": pb, "prop_sell": ps, "prop_net": pb - ps,
            })
        rows.sort(key=lambda r: r["date"])
        return rows

    return cached(f"flow24_{symbol}", ttl, fetch)


def _foreign_history(symbol: str, sessions: int, ttl: int = FLOW_TTL):
    def fetch():
        size = max(60, min(300, sessions + 30))
        payload = get_json(
            VND_FOREIGN,
            {"q": f"code:{symbol}", "size": size, "sort": "tradingDate:desc"},
            timeout=25,
        )
        rows = []
        for it in payload.get("data") or []:
            dt = str(it.get("tradingDate") or "")[:10]
            if not dt:
                continue
            buy = safe_float(it.get("buyVal"), 0) or 0
            sell = safe_float(it.get("sellVal"), 0) or 0
            if not buy and not sell:
                continue
            rows.append({"date": dt, "foreign_buy": buy, "foreign_sell": sell, "foreign_net": buy - sell})
        rows.sort(key=lambda r: r["date"])
        return rows[-sessions:]

    return cached(f"frn_{symbol}_{sessions}", ttl, fetch)


def _prop_history(symbol: str, sessions: int, ttl: int = FLOW_TTL, max_pages: int = 6):
    end = datetime.now(VN_TZ)
    start = end - timedelta(days=max(120, sessions * 3))

    def page(exchange: str, index: int):
        return get_json(CAFEF_TD, {
            "Symbol": symbol, "Exchange": exchange,
            "StartDate": start.strftime("%Y-%m-%d"), "EndDate": end.strftime("%Y-%m-%d"),
            "PageIndex": index, "PageSize": 100,
        }, timeout=20)

    def fetch():
        for exchange in ("HOSE", "HNX"):
            rows: list[dict] = []
            try:
                for index in range(1, max_pages + 1):
                    payload = page(exchange, index)
                    batch = ((payload.get("Data") or {}).get("Data") or {}).get("ListDataTudoanh") or []
                    if not batch:
                        break
                    for it in batch:
                        buy = safe_float(it.get("GtMua"), 0) or 0
                        sell = safe_float(it.get("GtBan"), 0) or 0
                        rows.append({
                            "date": _dmy_to_iso(it.get("Date")),
                            "prop_buy": buy, "prop_sell": sell, "prop_net": buy - sell,
                        })
                    if len(rows) >= sessions:
                        break
            except HttpError:
                continue
            if rows:
                rows.sort(key=lambda r: r["date"])
                return rows[-sessions:]
        return []

    return cached(f"prop_{symbol}_{sessions}", ttl, fetch)


def investor_flow(symbol: str, sessions: int = 60, ttl: int = FLOW_TTL):
    symbol = symbol.upper()

    def fetch():
        merged: dict[str, dict] = {}

        def slot(dt: str) -> dict:
            return merged.setdefault(dt, {
                "date": dt, "close": None,
                "foreign_buy": None, "foreign_sell": None, "foreign_net": None,
                "prop_buy": None, "prop_sell": None, "prop_net": None,
            })

        with ThreadPoolExecutor(max_workers=3) as ex:
            f1 = ex.submit(_flow_24h, symbol, ttl)
            f2 = ex.submit(_foreign_history, symbol, sessions, ttl)
            f3 = ex.submit(_prop_history, symbol, sessions, ttl)
            for fut, keys in ((f1, None), (f2, None), (f3, None)):
                try:
                    rows = fut.result()[0]
                except HttpError:
                    rows = []
                for row in rows:
                    slot(row["date"]).update(row)
        return [merged[d] for d in sorted(merged)][-sessions:]

    return cached(f"flow_{symbol}_{sessions}", ttl, fetch)


def putthrough(symbol: str, max_pages: int = 10, ttl: int = FLOW_TTL):
    symbol = symbol.upper()

    def row_of(it: dict) -> dict:
        close = safe_float(it.get("GiaDongCua"))
        if close is not None and close < 500:
            close = round(close * 1000, 2)
        return {
            "date": _dmy_to_iso(it.get("Ngay")),
            "close": close,
            "volume": safe_float(it.get("KhoiLuongKhopLenh"), 0),
            "value": (safe_float(it.get("GiaTriKhopLenh"), 0) or 0) * 1e9,
            "pt_volume": safe_float(it.get("KLThoaThuan"), 0),
            "pt_value": (safe_float(it.get("GtThoaThuan"), 0) or 0) * 1e9,
        }

    def page_payload(page: int) -> dict:
        return get_json(CAFEF_PT, {"Symbol": symbol, "PageIndex": page, "PageSize": 30}, timeout=20).get("Data") or {}

    def fetch():
        first = page_payload(1)
        total = int(first.get("TotalCount") or 0)
        first_batch = first.get("Data") or []
        rows = [row_of(it) for it in first_batch]
        if not first_batch:
            return rows
        pages = min(max_pages, math.ceil(total / max(1, len(first_batch)))) if total else 1
        if pages > 1:
            with ThreadPoolExecutor(max_workers=6) as ex:
                rest = list(ex.map(page_payload, range(2, pages + 1)))
            for payload in rest:
                rows.extend(row_of(it) for it in payload.get("Data") or [])
        rows.sort(key=lambda r: r["date"])
        return rows

    return cached(f"pt_{symbol}", ttl, fetch)


# ==================================================================
# financials (CafeF)
# ==================================================================
FIN_CONFIG = {
    "CDKT": {"url": "https://apiweb.cafef.vn/api/v2/BCTC/GetReportCDKT", "params": {"reportType": "ALL"}, "label": "Cân đối kế toán"},
    "KQKD": {"url": "https://apiweb.cafef.vn/api/v1/BCTC/GetReportDetail", "params": {"reportType": "KQKD"}, "label": "Kết quả kinh doanh"},
    "LCTT": {"url": "https://apiweb.cafef.vn/api/v1/BCTC/GetReportLCTT", "params": {"reportType": "ALL"}, "label": "Lưu chuyển tiền tệ"},
}


def _name_map(obj) -> dict[str, str]:
    names: dict[str, str] = {}

    def walk(x):
        if isinstance(x, dict):
            code, name = str(x.get("code", "")).strip(), x.get("name")
            if code and name:
                names.setdefault(code, " ".join(str(name).split()))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(obj)
    return names


def _periods(obj) -> list[dict]:
    out: list[dict] = []
    if isinstance(obj, dict):
        if "year" in obj and ("quater" in obj or "quarter" in obj) and "data" in obj:
            out.append(obj)
        else:
            for v in obj.values():
                out.extend(_periods(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(_periods(v))
    return out


def _fetch_raw(symbol: str, code: str, type_time: str, want: int, max_pages: int):
    cfg = FIN_CONFIG[code]
    periods, names, seen = [], {}, set()
    for page in range(1, max_pages + 1):
        payload = get_json(cfg["url"], {
            "symbol": symbol.upper(), "pageIndex": page, "pageSize": 20,
            "TypeTime": type_time, **cfg["params"],
        }, timeout=25)
        if not payload.get("isSuccess"):
            break
        value = payload.get("value") or {}
        if not names and "templace" in value:
            names = _name_map(value["templace"])
        batch = _periods(value.get("data") or [])
        if not batch:
            break
        periods.extend(batch)
        seen.update((p.get("year"), p.get("quater", p.get("quarter"))) for p in batch)
        if len(seen) >= want:
            break
    return periods, names


def _report(symbol: str, code: str, count: int, type_time: str):
    periods, names = _fetch_raw(symbol, code, type_time, count, 3 if type_time == "NAM" else 2)
    merged: dict[tuple, dict] = {}
    for p in periods:
        y = int(p.get("year") or 0)
        q = int(p.get("quater", p.get("quarter")) or 0)
        label = str(p.get("time") or (f"Q{q}/{y}" if q else str(y)))
        entry = merged.setdefault((y, q), {"y": y, "q": q, "label": label, "items": {}})
        for item in p.get("data") or []:
            if not isinstance(item, dict) or not item.get("code"):
                continue
            c = str(item["code"])
            raw = item.get("value")
            if raw in (-1, None, "-", ""):
                entry["items"].setdefault(c, None)
                continue
            f = safe_float(raw)
            if f is not None:
                entry["items"][c] = round(f / 1e9, 3)
                if c not in names and item.get("name"):
                    names[c] = " ".join(str(item["name"]).split())
    picked = sorted(merged.values(), key=lambda e: (e["y"], e["q"]))[-count:]
    labels = [e["label"] for e in picked]
    rows: dict[str, dict] = {}
    for idx, entry in enumerate(picked):
        for c, value in entry["items"].items():
            rec = rows.setdefault(c, {"code": c, "name": names.get(c) or c, "values": [None] * len(picked)})
            rec["values"][idx] = value
    return {
        "label": FIN_CONFIG[code]["label"],
        "periods": labels,
        "rows": [r for r in rows.values() if any(v is not None for v in r["values"])],
    }


def statements(symbol: str, period_type: str = "QUY", count: int | None = None, ttl: int = FIN_TTL):
    symbol = symbol.upper()
    period_type = "NAM" if str(period_type).upper().startswith("N") else "QUY"
    count = count or (10 if period_type == "NAM" else 8)

    def fetch():
        out = {"symbol": symbol, "periodType": period_type, "count": count, "reports": {}, "errors": []}
        with ThreadPoolExecutor(max_workers=3) as ex:
            futures = {code: ex.submit(_report, symbol, code, count, period_type) for code in FIN_CONFIG}
        for code, fut in futures.items():
            try:
                report = fut.result()
                report["code"] = code
                out["reports"][code] = report
            except HttpError as exc:
                out["errors"].append(f"{code}: {exc}")
        return out

    return cached(f"fin_{symbol}_{period_type}_{count}", ttl, fetch)
# ==================================================================
# market snapshot (3 sàn)
# ==================================================================
def _nn_one(exchange: str):
    day = datetime.now(VN_TZ)
    for back in (0, 1, 2):
        d = (day - timedelta(days=back)).strftime("%Y-%m-%d")
        try:
            data = get_json(CAFEF_NN, {"TradeCenter": exchange, "Date": d}, timeout=15).get("Data") or {}
            if data.get("BuyValue"):
                return exchange, {
                    "date": d,
                    "buy": safe_float(data.get("BuyValue"), 0),
                    "sell": safe_float(data.get("SellValue"), 0),
                    "net": safe_float(data.get("DiffValue"), 0),
                }
        except HttpError:
            continue
    return exchange, None


def market_snapshot(ttl: int = MKT_TTL):
    def fetch():
        out: dict = {"exchanges": {}}
        try:
            payload = get_json(CAFEF_PT, {"Symbol": "VNINDEX", "PageIndex": 1, "PageSize": 30}, timeout=20)
            data = payload.get("Data") or {}
            tr = data.get("TradingReport") or {}
            out["hose"] = {
                "date": _dmy_to_iso(data.get("DateIndex") or ""),
                "index_close": safe_float(data.get("ClosePriceIndex")),
                "index_chg": safe_float(data.get("PctIndex")),
                "matched_value": (safe_float(tr.get("giaTriKhopLenh"), 0) or 0) * 1e9,
                "pt_value": (safe_float(tr.get("giaTriThoaThuan"), 0) or 0) * 1e9,
                "matched_volume": safe_float(tr.get("khoiLuongKhopLenh"), 0),
                "pt_volume": safe_float(tr.get("khoiLuongThoaThuan"), 0),
            }
        except HttpError:
            out["hose"] = None

        with ThreadPoolExecutor(max_workers=3) as ex:
            for exchange, row in ex.map(_nn_one, ("HOSE", "HNX", "UPCOM")):
                out["exchanges"][exchange] = row

        try:
            end = datetime.now(VN_TZ)
            start = end - timedelta(days=10)
            td = get_json(CAFEF_TD, {
                "Symbol": "VNINDEX", "Exchange": "HOSE",
                "StartDate": start.strftime("%Y-%m-%d"), "EndDate": end.strftime("%Y-%m-%d"),
            }, timeout=20)
            tr = (td.get("Data") or {}).get("TradingReport") or {}
            buy = safe_float(tr.get("TongGtMua"), 0)
            sell = safe_float(tr.get("TongGtBan"), 0)
            out["prop"] = {"buy": buy, "sell": sell, "net": (buy or 0) - (sell or 0),
                           "date": _dmy_to_iso((td.get("Data") or {}).get("DateIndex") or "")}
        except HttpError:
            out["prop"] = None
        return out

    return cached("market_snapshot_v2", ttl, fetch)


# ==================================================================
# sectors (chỉ số ngành thật từ VND dchart)
# ==================================================================
def _sector_rows(code: str, ttl: int = SECTOR_TTL):
    def fetch():
        rows = _from_vnd(code, True, 900)
        if len(rows) < 30:
            raise HttpError(f"Thiếu dữ liệu chỉ số ngành {code}")
        return rows

    return cached(f"sec_{code}", ttl, fetch)


def _bench_metrics():
    rows, _ = bars("VNINDEX", 800, True)
    return metrics(rows, True) or {}


def sector_overview(ttl: int = SECTOR_TTL):
    def fetch():
        bench = _bench_metrics()

        def load(group):
            try:
                rows, _ = _sector_rows(group["index"], ttl)
                m = metrics(rows, True)
            except HttpError as exc:
                return {"slug": group["slug"], "name": group["name"], "index": group["index"],
                        "error": str(exc)}
            if not m:
                return {"slug": group["slug"], "name": group["name"], "index": group["index"],
                        "error": "thiếu dữ liệu"}
            return {
                "slug": group["slug"], "name": group["name"], "index": group["index"],
                "close": m["close"], "chg1d": m["chg1d"], "ret1w": m["ret1w"],
                "ret1m": m["ret1m"], "ret3m": m["ret3m"], "ret6m": m["ret6m"],
                "ytd": m["ytd"], "ma20": m["ma20"], "ma50": m["ma50"], "ma200": m["ma200"],
                "above_ma200": m["above_ma200"],
                "rs3m": round((m["ret3m"] or 0) - (bench.get("ret3m") or 0), 2)
                if m["ret3m"] is not None else None,
                "spark": [r["c"] for r in rows[-60:]],
                "as_of": m["date"],
                "source": "VNDirect sector index",
            }

        with ThreadPoolExecutor(max_workers=6) as ex:
            groups = list(ex.map(load, SECTOR_GROUPS))
        groups.sort(key=lambda g: g.get("chg1d") if g.get("chg1d") is not None else -999, reverse=True)
        return {"groups": groups, "benchmark": bench, "updated": datetime.now(VN_TZ).isoformat(timespec="seconds")}

    return cached("sector_overview_v2", ttl, fetch)


def _median(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 2) if xs else None


def sector_detail(slug: str, ttl: int = SECTOR_TTL):
    group = next((g for g in SECTOR_GROUPS if g["slug"] == slug), None)
    if not group:
        raise HttpError("Không có ngành này")

    def fetch():
        try:
            rows, _ = _sector_rows(group["index"], ttl)
            m = metrics(rows, True) or {}
        except HttpError:
            m = {}
        items = [it for it in all_items() if it["sector"] == slug and not it["is_etf"]]
        items.sort(key=lambda it: (not it["vn30"], it["symbol"]))
        members = items[:80]

        top = [it["symbol"] for it in members[:8]]
        breadth = {"above": 0, "total": 0, "pct": None}
        if top:
            def one(sym):
                try:
                    r, _ = bars(sym, 120, False)
                    q = metrics(r)
                    if not q or not q.get("ma20") or not q.get("close"):
                        return None
                    return q["close"] > q["ma20"]
                except HttpError:
                    return None

            with ThreadPoolExecutor(max_workers=6) as ex:
                vals = [v for v in ex.map(one, top) if v is not None]
            if vals:
                breadth = {"above": sum(vals), "total": len(vals), "pct": round(sum(vals) / len(vals) * 100, 1)}

        vals = []
        with ThreadPoolExecutor(max_workers=4) as ex:
            for v in ex.map(lambda s: valuation(s)[0], [it["symbol"] for it in members[:6]]):
                if v.get("pe") and not v.get("stale"):
                    vals.append(v)

        return {
            "slug": slug, "name": group["name"], "index": group["index"],
            "metrics": {k: m.get(k) for k in ("close", "chg1d", "ret1w", "ret1m", "ret3m", "ytd",
                                              "ma20", "ma50", "ma200", "above_ma200", "rsi14", "date")},
            "breadth": breadth,
            "pe": _median([v.get("pe") for v in vals]),
            "pb": _median([v.get("pb") for v in vals]),
            "members": [{"symbol": it["symbol"], "name": it["name"], "exchange": it["exchange"],
                         "vn30": it["vn30"]} for it in members],
            "source": "VNDirect sector index + VNDirect ratios",
        }

    return cached(f"sector_detail_v2_{slug}", ttl, fetch)


# ==================================================================
# cycle (mô hình gọn trên dữ liệu ngành thật)
# ==================================================================
def cycle_overview(ttl: int = SECTOR_TTL):
    def fetch():
        data, _ = sector_overview(ttl)
        bench = data.get("benchmark") or {}
        rows = []
        for g in data.get("groups") or []:
            if g.get("error") or g.get("ret3m") is None:
                continue
            above = g.get("above_ma200") or 0
            ret3 = g.get("ret3m") or 0
            ret1 = g.get("ret1m") or 0
            if above > 0 and ret3 > 0:
                stage = "expansion"
            elif above > 0:
                stage = "slowdown"
            elif ret3 > 0:
                stage = "recovery"
            else:
                stage = "contraction"

            score = 50 + 0.35 * ret3 + 0.20 * ret1 + (15 if above > 0 else -10)
            score += 8 if (g.get("rs3m") or 0) > 0 else -4
            score = int(max(0, min(100, round(score))))

            if stage == "expansion":
                signal = "hold"
            elif stage == "recovery":
                signal = "buy" if (g.get("rs3m") or 0) > 0 else "watch"
            elif stage == "slowdown":
                signal = "trim" if ret1 < 0 else "watch"
            else:
                signal = "avoid"

            rows.append({
                **g, "stage": stage, "score": score, "signal": signal,
                "stageLabel": {"expansion": "Mở rộng", "slowdown": "Chậm lại",
                               "recovery": "Phục hồi", "contraction": "Suy thoái"}[stage],
                "signalLabel": {"buy": "Mua dần", "hold": "Nắm giữ", "trim": "Chốt lời",
                                "watch": "Theo dõi", "avoid": "Đứng ngoài"}[signal],
            })
        rows.sort(key=lambda r: r["score"], reverse=True)
        picks = [r for r in rows if r["signal"] == "buy"][:3]
        if not picks:
            picks = rows[:3]
        total = 30 + 20 + 10
        plan = []
        for i, r in enumerate(picks):
            weight = (30, 20, 10)[i] if (bench.get("above_ma200") or 0) > 0 else (20, 10, 5)[i]
            if i >= len(picks):
                weight = 0
            close, ma200 = r.get("close"), r.get("ma200")
            stop = round((ma200 or close or 0) * 0.97, 2) if ma200 else None
            plan.append({
                "slug": r["slug"], "name": r["name"], "index": r["index"],
                "score": r["score"], "stageLabel": r["stageLabel"], "signalLabel": r["signalLabel"],
                "weight": weight, "close": close, "ma200": ma200,
                "rs3m": r.get("rs3m"),
                "entry": (f"Giải ngân quanh {close:,.0f}đ, thêm khi vượt MA200 {ma200:,.0f}đ"
                          if close and ma200 else "Chờ giá và MA200 rõ hơn"),
                "stop": f"Cắt nếu đóng cửa dưới {stop:,.0f}đ 3 phiên" if stop else "Chưa đủ dữ liệu",
                "why": f"Điểm {r['score']}/100 · {r['stageLabel']} · RS 3 tháng {r.get('rs3m') or 0:+.1f}%",
            })
        return {
            "rows": rows, "plan": plan, "market": bench,
            "note": ("Mô hình gọn: pha = xu hướng giá so với MA200 + đà 3 tháng; điểm = đà + "
                     "sức mạnh tương đối. Không phải backtest IC như bản cũ, chỉ là khung tham khảo."),
        }

    return cached("cycle_v2", ttl, fetch)


# ==================================================================
# macro + FX
# ==================================================================
GROUP_VI = {
    "Monetary / Banking": "Tiền tệ - Ngân hàng",
    "Prices": "Giá cả",
    "Growth": "Tăng trưởng",
    "External": "Kinh tế đối ngoại",
    "Fiscal": "Tài khóa",
    "Labor": "Lao động",
    "Real Estate": "Bất động sản",
    "Money Market": "Thị trường tiền tệ",
    "Interest Rate": "Lãi suất",
}
GROUP_ORDER = list(GROUP_VI.values())


def macro_snapshot(ttl: int = MACRO_TTL):
    def fetch():
        payload = get_json(MACRO_URL, timeout=25)
        items = []
        for it in payload.get("indicators") or []:
            raw_group = it.get("group") or ""
            items.append({
                "id": it.get("indicatorId"),
                "name": it.get("indicatorName"),
                "group": GROUP_VI.get(raw_group, raw_group),
                "unit": it.get("unit"),
                "frequency": it.get("frequency"),
                "period": it.get("period"),
                "value": safe_float(it.get("value")),
                "valueText": it.get("valueText"),
                "source": it.get("sourceName"),
                "collectedAt": it.get("collectedAt"),
                "status": it.get("status"),
            })
        groups: dict[str, list] = {}
        for it in items:
            groups.setdefault(it["group"], []).append(it)
        ordered = sorted(
            groups.items(),
            key=lambda kv: GROUP_ORDER.index(kv[0]) if kv[0] in GROUP_ORDER else len(GROUP_ORDER),
        )
        return {
            "generatedAt": payload.get("generatedAt"),
            "groups": [{"name": k, "items": v} for k, v in ordered],
        }

    return cached("macro_v2", ttl, fetch)


def fx_rates(ttl: int = MACRO_TTL):
    def fetch():
        root = ET.fromstring(get_text(VCB_URL, timeout=20).strip())
        rows = [{
            "code": (ex.get("CurrencyCode") or "").strip(),
            "name": (ex.get("CurrencyName") or "").strip(),
            "buy": safe_float(ex.get("Buy")),
            "transfer": safe_float(ex.get("Transfer")),
            "sell": safe_float(ex.get("Sell")),
        } for ex in root.findall("Exrate")]
        return {"updated": (root.findtext("DateTime") or "").strip(), "rates": rows}

    return cached("fx_vcb_v2", ttl, fetch)


def macro_headline(limit: int = 6):
    data, _ = macro_snapshot()
    by_id = {i["id"]: i for g in data.get("groups", []) for i in g["items"]}
    wanted = [
        "sbv_usd_central_rate", "nso_cpi_month_yoy", "nso_gdp_growth_quarter_yoy",
        "customs_export_value_month", "mpi_fdi_registered_total",
        "sbv_interbank_vnd_overnight", "nso_iip_yoy", "sbv_credit_growth_ytd",
    ]
    picked = [by_id[w] for w in wanted if w in by_id]
    return picked[:limit]


# ==================================================================
# news (CafeF RSS)
# ==================================================================
FEEDS = [
    ("thi-truong-chung-khoan", "Chứng khoán"),
    ("doanh-nghiep", "Doanh nghiệp"),
    ("vi-mo-dau-tu", "Vĩ mô - Đầu tư"),
    ("tai-chinh-ngan-hang", "Tài chính - Ngân hàng"),
    ("bat-dong-san", "Bất động sản"),
]

SECTOR_TERMS = {
    "tai-chinh": ["ngân hàng", "chứng khoán", "bảo hiểm", "lãi suất", "tín dụng", "khối ngoại", "vn-index"],
    "bat-dong-san": ["bất động sản", "chung cư", "nhà ở", "đất nền", "khu công nghiệp", "giá nhà"],
    "cong-nghe": ["công nghệ", "phần mềm", "chuyển đổi số", "trí tuệ nhân tạo", "bán dẫn", "viễn thông"],
    "cong-nghiep": ["xây dựng", "hạ tầng", "đầu tư công", "cảng biển", "logistics", "hàng không"],
    "hang-hoa-thiet-yeu": ["thực phẩm", "nông nghiệp", "thủy sản", "sữa", "dệt may", "chăn nuôi"],
    "hang-hoa-khong-thiet-yeu": ["bán lẻ", "ô tô", "du lịch", "khách sạn", "trang sức"],
    "cham-soc-suc-khoe": ["dược phẩm", "bệnh viện", "y tế", "sức khỏe", "vắc xin"],
    "nang-luong": ["dầu khí", "dầu thô", "xăng dầu", "khí đốt", "điện gió", "điện mặt trời"],
    "nguyen-vat-lieu": ["thép", "hóa chất", "nhựa", "phân bón", "xi măng", "vật liệu"],
    "tien-ich": ["cấp nước", "điện lực", "môi trường", "thủy điện", "nhiệt điện"],
}
_POS = ["tăng", "lãi", "kỷ lục", "vượt", "khởi công", "phê duyệt", "mua ròng", "cổ tức",
        "tăng trưởng", "hồi phục", "trúng thầu", "mở rộng", "nâng hạng"]
_NEG = ["giảm", "lỗ", "lao dốc", "bán ròng", "khởi tố", "điều tra", "vi phạm", "cảnh báo",
        "nợ xấu", "rút vốn", "đình chỉ", "chậm tiến độ", "thua lỗ"]


def _clean(text, limit=400):
    import html as _html
    text = re.sub(r"<[^>]+>", " ", text or "")
    return " ".join(_html.unescape(text).split())[:limit]


def _image(raw):
    m = re.search(r'<img[^>]+src="([^"]+)"', raw or "")
    return m.group(1) if m else None


def _pub(value):
    try:
        return parsedate_to_datetime(value or "").timestamp()
    except (TypeError, ValueError):
        return None


def _feed(slug, label):
    xml = get_text(f"https://cafef.vn/{slug}.rss", timeout=15)
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise HttpError(f"RSS {slug} lỗi") from exc
    out = []
    for item in root.iter("item"):
        title = _clean(item.findtext("title"), 300)
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        raw = item.findtext("description") or ""
        out.append({
            "title": title, "link": link, "summary": _clean(raw, 400),
            "image": _image(raw), "published": _pub(item.findtext("pubDate")), "feed": label,
        })
    return out


def _impact(title, summary, tickers):
    low = f"{title} {summary}".lower()
    hits = {}
    for slug, terms in SECTOR_TERMS.items():
        found = [t for t in terms if t in low]
        if found:
            hits[slug] = found[:3]
    for sym in tickers:
        slug = SECTOR_BY_TICKER.get(sym)
        if slug:
            hits.setdefault(slug, []).append(sym)
    score = 2 * sum(1 for w in _POS if w in title.lower())
    score += sum(1 for w in _POS if w in summary.lower())
    score -= 2 * sum(1 for w in _NEG if w in title.lower())
    score -= sum(1 for w in _NEG if w in summary.lower())
    direction = "up" if score >= 2 else "down" if score <= -2 else "neutral"
    return [{
        "slug": slug, "name": SECTOR_NAMES.get(slug, "Khác"),
        "direction": direction, "score": score, "matched": matched,
    } for slug, matched in hits.items()]


def news(limit: int = 45, ttl: int = NEWS_TTL):
    def fetch():
        def load(feed):
            try:
                return _feed(*feed)
            except HttpError:
                return []

        with ThreadPoolExecutor(max_workers=5) as ex:
            batches = list(ex.map(load, FEEDS))

        symbols = set(by_symbol())
        seen, items = set(), []
        for batch in batches:
            for item in batch:
                if item["link"] in seen:
                    continue
                seen.add(item["link"])
                text = f"{item['title']} {item['summary']}"
                item["tickers"] = sorted({m for m in re.findall(r"\b[A-Z]{3}\b", text) if m in symbols})
                item["impacts"] = _impact(item["title"], item["summary"], item["tickers"])
                items.append(item)
        items.sort(key=lambda it: it["published"] or 0, reverse=True)
        items = items[:limit]

        agg = {}
        for item in items:
            for imp in item["impacts"]:
                slot = agg.setdefault(imp["slug"], {"slug": imp["slug"], "name": imp["name"],
                                                    "up": 0, "down": 0, "neutral": 0, "score": 0})
                slot[imp["direction"]] += 1
                slot["score"] += imp["score"]
        sectors = sorted(agg.values(), key=lambda s: abs(s["score"]), reverse=True)
        for s in sectors:
            s["direction"] = "up" if s["score"] > 0 else "down" if s["score"] < 0 else "neutral"
        return {"items": items, "sector_impact": sectors, "total": len(items),
                "feeds": [{"slug": s, "name": n, "count": len(b)} for (s, n), b in zip(FEEDS, batches)]}

    return cached("news_v2", ttl, fetch)


# ==================================================================
# ETF
# ==================================================================
def etf_items() -> list[dict]:
    items = [it for it in all_items() if it["is_etf"]]
    if items:
        return items
    return [{"symbol": e["symbol"], "name": e["name"], "exchange": "HOSE",
             "sector": "etf", "is_etf": True, "vn30": False, "bench": e.get("bench")} for e in SEED_ETFS]


def etf_overview(ttl: int = SECTOR_TTL):
    def fetch():
        bench_rows, _ = bars("VNINDEX", 400, True)
        bench = metrics(bench_rows, True) or {}

        def load(item):
            try:
                rows, _ = bars(item["symbol"], 400, False)
                m = metrics(rows)
            except HttpError:
                return None
            if not m:
                return None
            return {
                "symbol": item["symbol"], "name": item["name"],
                "close": m["close"], "chg1d": m["chg1d"], "ret1m": m["ret1m"],
                "ret3m": m["ret3m"], "ytd": m["ytd"], "vol20": m["vol20"], "val20": m["val20"],
                "vs_market": round((m.get("ytd") or 0) - (bench.get("ytd") or 0), 2),
                "spark": [r["c"] for r in rows[-60:]],
                "as_of": m["date"],
            }

        with ThreadPoolExecutor(max_workers=6) as ex:
            items = [x for x in ex.map(load, etf_items()) if x]
        items.sort(key=lambda x: x.get("val20") or 0, reverse=True)
        return {"benchmark": {"ytd": bench.get("ytd"), "ret1m": bench.get("ret1m")}, "etfs": items}

    return cached("etf_v2", ttl, fetch)


def etf_detail(symbol: str, days: int = 400):
    rows, meta = bars(symbol, days, False)
    bench_rows, bmeta = bars("VNINDEX", days, True)
    m = metrics(rows, False)
    if not m:
        raise HttpError(f"Không có dữ liệu {symbol}")
    return {
        "symbol": symbol.upper(), "quote": m, "bars": series(rows, days),
        "benchmark": {"symbol": "VNINDEX", "series": normalized(bench_rows, days), "meta": bmeta},
        "self_series": normalized(rows, days), "meta": meta,
    }
# ==================================================================
# FastAPI
# ==================================================================
app = FastAPI(title="VN Market Terminal v2", docs_url=None, redoc_url=None)


@app.get("/api/health")
def api_health():
    return {"ok": True, "time": datetime.now(VN_TZ).isoformat(timespec="seconds")}


@app.get("/api/meta")
def api_meta():
    data, meta = universe()
    items = data["items"]
    return {
        "count": len(items),
        "stocks": sum(1 for it in items if not it["is_etf"]),
        "etfs": sum(1 for it in items if it["is_etf"]),
        "vn30": [it["symbol"] for it in items if it["vn30"]],
        "exchanges": sorted({it["exchange"] for it in items if it["exchange"]}),
        "sectors": SECTOR_GROUPS,
        "source": data.get("source"),
        "universeUpdated": meta.get("updated"),
        "serverTime": datetime.now(VN_TZ).isoformat(timespec="seconds"),
    }


@app.get("/api/search")
def api_search(q: str = Query("", max_length=40)):
    return {"results": search_symbols(q)}


@app.get("/api/overview")
def api_overview():
    def idx(item):
        try:
            rows, _ = bars(item["symbol"], 400, True)
            m = metrics(rows, True)
        except HttpError:
            return None
        if not m:
            return None
        m.update({"symbol": item["symbol"], "name": item["name"]})
        m["spark"] = [r["c"] for r in rows[-60:]]
        return m

    with ThreadPoolExecutor(max_workers=9) as ex:
        f_idx = [ex.submit(idx, it) for it in INDICES]
        f_mkt = ex.submit(market_snapshot)
        f_sec = ex.submit(sector_overview)
        f_macro = ex.submit(macro_headline)
        f_fx = ex.submit(fx_rates)

        indices = [r for r in (f.result() for f in f_idx) if r]
        try:
            market, market_meta = f_mkt.result()
        except HttpError:
            market, market_meta = None, None
        try:
            sectors, sector_meta = f_sec.result()
        except HttpError:
            sectors, sector_meta = {"groups": []}, None
        try:
            macro = f_macro.result()
        except HttpError:
            macro = []
        try:
            fx, fx_meta = f_fx.result()
            usd = next((r for r in fx.get("rates", []) if r["code"] == "USD"), None)
        except HttpError:
            usd, fx_meta = None, None

    groups = [g for g in sectors.get("groups") or [] if g.get("chg1d") is not None]
    return {
        "indices": indices,
        "market": market,
        "marketMeta": market_meta,
        "sectors": {"top": groups[:5], "bottom": groups[-5:][::-1], "meta": sector_meta},
        "macro": macro,
        "fx": {"usd": usd, "meta": fx_meta},
        "generatedAt": datetime.now(VN_TZ).isoformat(timespec="seconds"),
    }


@app.get("/api/stock/{symbol}")
def api_stock(symbol: str, days: int = Query(400, ge=60, le=3000), with_fin: bool = True):
    symbol = symbol.upper()
    info = by_symbol().get(symbol) or {
        "symbol": symbol, "name": symbol, "exchange": "", "sector": "khac",
        "is_etf": False, "vn30": False,
    }
    is_index = symbol in {"VNINDEX", "VN30", "HNX"}
    if is_index:
        info = {**info, "name": next((i["name"] for i in INDICES if i["symbol"] == symbol), symbol),
                "exchange": "HOSE", "sector": "index"}
    is_etf = bool(info.get("is_etf")) or symbol in {e["symbol"] for e in SEED_ETFS}
    rows, meta = bars(symbol, days, is_index)
    quote = metrics(rows, is_index)
    if not quote:
        raise HTTPException(status_code=404, detail=f"Không có dữ liệu giá cho {symbol}")

    flow_rows, pt_rows, fin, val = [], [], None, None
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_flow = ex.submit(investor_flow, symbol) if not is_index else None
        f_pt = ex.submit(putthrough, symbol) if not is_index else None
        f_fin = ex.submit(statements, symbol, "QUY") if (with_fin and not is_index and not is_etf) else None
        f_val = ex.submit(valuation, symbol) if (not is_index and not is_etf) else None
        if f_flow:
            try:
                flow_rows = f_flow.result()[0]
            except HttpError:
                pass
        if f_pt:
            try:
                pt_rows = f_pt.result()[0]
            except HttpError:
                pass
        if f_fin:
            try:
                fin = f_fin.result()[0]
            except HttpError:
                pass
        if f_val:
            try:
                val = f_val.result()[0]
            except HttpError:
                pass

    return {
        "symbol": symbol,
        "info": info,
        "quote": quote,
        "bars": series(rows, days),
        "valuation": val,
        "flows": flow_rows[-60:],
        "flow_summary": {
            "foreign_net_5": sum(r.get("foreign_net") or 0 for r in flow_rows[-5:]),
            "foreign_net_20": sum(r.get("foreign_net") or 0 for r in flow_rows[-20:]),
            "prop_net_5": sum(r.get("prop_net") or 0 for r in flow_rows[-5:]),
            "prop_net_20": sum(r.get("prop_net") or 0 for r in flow_rows[-20:]),
            "sessions": len(flow_rows),
        },
        "putthrough": pt_rows[-60:],
        "financials": fin,
        "meta": meta,
        "is_etf": is_etf,
        "is_index": is_index,
    }


@app.get("/api/financials/{symbol}")
def api_financials(symbol: str, type: str = Query("QUY", pattern="^(QUY|NAM)$")):
    try:
        data, meta = statements(symbol, type)
    except HttpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {**data, "meta": meta}


@app.get("/api/etf")
def api_etf():
    data, meta = etf_overview()
    return {**data, "meta": meta, "generatedAt": datetime.now(VN_TZ).isoformat(timespec="seconds")}


@app.get("/api/etf/{symbol}")
def api_etf_detail(symbol: str, days: int = Query(400, ge=60, le=3000)):
    try:
        return etf_detail(symbol, days)
    except HttpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/sectors")
def api_sectors():
    data, meta = sector_overview()
    return {**data, "meta": meta}


@app.get("/api/sectors/{slug}")
def api_sector_detail(slug: str):
    try:
        data, meta = sector_detail(slug)
    except HttpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {**data, "meta": meta}


@app.get("/api/cycle")
def api_cycle():
    try:
        data, meta = cycle_overview()
    except HttpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {**data, "meta": meta}


@app.get("/api/news")
def api_news(limit: int = Query(45, ge=10, le=120)):
    try:
        data, meta = news(limit)
    except HttpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    latest = max((it["published"] for it in data["items"] if it.get("published")), default=None)
    return {**data, "meta": meta,
            "latest": datetime.fromtimestamp(latest, VN_TZ).isoformat(timespec="seconds") if latest else None}


@app.get("/api/macro")
def api_macro():
    data, meta = macro_snapshot()
    try:
        fx, fx_meta = fx_rates()
    except HttpError:
        fx, fx_meta = {"rates": []}, None
    return {**data, "fx": fx, "headline": macro_headline(), "meta": meta, "fxMeta": fx_meta}


# ==================================================================
# UI
# ==================================================================
INDEX_HTML = r"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>VN Market Terminal</title>
<style>
:root{--bg:#0b1220;--card:#121c30;--line:#1f2c45;--text:#e6edf7;--muted:#8ba0bf;--up:#22c55e;--down:#ef4444;--accent:#38bdf8}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
header{display:flex;gap:16px;align-items:center;padding:12px 18px;border-bottom:1px solid var(--line);position:sticky;top:0;background:rgba(11,18,32,.96);z-index:20;backdrop-filter:blur(8px);flex-wrap:wrap}
.brand{font-weight:800;font-size:18px;letter-spacing:.3px}.brand span{color:var(--accent)}
.search{position:relative;flex:1;min-width:240px;max-width:520px}
.search input{width:100%;padding:9px 12px;border-radius:9px;border:1px solid var(--line);background:#0e1728;color:var(--text);outline:none}
.search input:focus{border-color:var(--accent)}
#hits{position:absolute;top:40px;left:0;right:0;background:#101b2e;border:1px solid var(--line);border-radius:9px;overflow:hidden;display:block}
#hits:empty{display:none}
.hit{padding:8px 11px;cursor:pointer;display:flex;justify-content:space-between;gap:10px}
.hit:hover{background:#17243a}.hit b{color:var(--accent)}
.stamp{color:var(--muted);font-size:12px}
nav{display:flex;gap:6px;padding:10px 18px;border-bottom:1px solid var(--line);overflow-x:auto}
nav button{background:transparent;border:1px solid transparent;color:var(--muted);padding:7px 13px;border-radius:8px;cursor:pointer;white-space:nowrap}
nav button:hover{color:var(--text)}
nav button.on{background:#152238;color:var(--text);border-color:var(--line)}
main{padding:18px;max-width:1280px;margin:0 auto}
.grid{display:grid;gap:12px}.idx{grid-template-columns:repeat(auto-fit,minmax(210px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:13px}
.click{cursor:pointer}.click:hover{border-color:#2f4a72}
.row{display:flex;justify-content:space-between;align-items:center;gap:8px}
.big{font-size:22px;font-weight:700;margin:4px 0}
.muted{color:var(--muted);font-size:12px}
.up{color:var(--up)}.down{color:var(--down)}.flat{color:var(--muted)}
.chart{width:100%;height:70px;display:block;margin:6px 0}
.chart.big{height:200px}
h1{font-size:20px;margin:0 0 4px}h2{font-size:15px;margin:20px 0 8px;color:#c9d8ee}
.tw{overflow-x:auto;border:1px solid var(--line);border-radius:12px}
table{width:100%;border-collapse:collapse;font-size:13px;min-width:560px}
th,td{padding:8px 10px;text-align:right;white-space:nowrap;border-bottom:1px solid #18243a}
th{color:var(--muted);font-weight:600;background:#0f1a2c;position:sticky;top:0}
th:first-child,td:first-child{text-align:left}
tr:last-child td{border-bottom:0}
tbody tr:hover{background:#152238}
.badge{display:inline-block;padding:1px 7px;border-radius:999px;font-size:11px;border:1px solid var(--line);color:var(--muted);margin-left:5px}
.badge.up{color:var(--up);border-color:#14532d;background:#052e16}
.badge.down{color:var(--down);border-color:#7f1d1d;background:#2a0b0b}
.badge.vn30{color:#fbbf24;border-color:#78350f;background:#2a1a05}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px}
.stat{background:#0f1a2c;border:1px solid var(--line);border-radius:10px;padding:9px 10px}
.stat b{display:block;font-size:16px}.stat span{color:var(--muted);font-size:11px}
.news{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:10px}
.news a{color:var(--text);text-decoration:none}.news a:hover{color:var(--accent)}
.loading,.err{padding:40px;text-align:center;color:var(--muted)}.err{color:#fca5a5}
.flex{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.tile{background:#0f1a2c;border:1px solid var(--line);border-radius:10px;padding:10px 12px;min-width:140px}
.tile b{display:block;font-size:17px}
@media(max-width:640px){main{padding:12px}.big{font-size:19px}}
</style></head><body>
<header>
  <div class="brand">VN<span>Market</span></div>
  <div class="search"><input id="q" placeholder="Tìm mã hoặc tên công ty (FPT, thép, ngân hàng...)" autocomplete="off"><div id="hits"></div></div>
  <div class="stamp" id="stamp"></div>
</header>
<nav id="tabs">
  <button data-tab="overview" class="on">Tổng quan</button>
  <button data-tab="sectors">Ngành</button>
  <button data-tab="etf">ETF</button>
  <button data-tab="news">Tin tức</button>
  <button data-tab="macro">Vĩ mô</button>
</nav>
<main id="main"><div class="loading">Đang tải dữ liệu...</div></main>
<script>
const $=s=>document.querySelector(s), main=$('#main');
const fmt=(v,d=0)=>v==null?'—':Number(v).toLocaleString('vi-VN',{maximumFractionDigits:d});
const pct=v=>v==null?'—':(v>0?'+':'')+Number(v).toFixed(2)+'%';
const cls=v=>v==null?'':v>0?'up':v<0?'down':'flat';
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const money=v=>v==null?'—':fmt(v/1e9,1)+' tỷ';
const badge=(t,c)=>`<span class="badge ${c||''}">${esc(t)}</span>`;
async function api(p){const r=await fetch(p);const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.detail||('HTTP '+r.status));return j}
function chart(rows,w=760,h=200){
  const nums=(rows||[]).map(v=>typeof v==='number'?v:v.c).filter(v=>v!=null);
  if(!nums.length)return'';
  const min=Math.min(...nums),max=Math.max(...nums),pad=(max-min)*0.08||Math.abs(max)*0.01||1;
  const lo=min-pad,hi=max+pad,n=nums.length;
  const x=i=>n===1?w/2:i*(w-2)/(n-1)+1, y=v=>h-2-(v-lo)/(hi-lo)*(h-4);
  const d=nums.map((v,i)=>`${i?'L':'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  const area=`${d} L${w-1},${h} L1,${h} Z`, up=nums[n-1]>=nums[0], color=up?'#22c55e':'#ef4444';
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" class="chart big"><path d="${area}" fill="${color}" opacity=".10"/><path d="${d}" fill="none" stroke="${color}" stroke-width="1.6"/></svg>`;
}
function table(headers,rows){
  const body=(rows||[]).map(r=>Array.isArray(r)?`<tr>${r.map(c=>`<td>${c}</td>`).join('')}</tr>`:String(r==null?'':r)).join('');
  return `<div class="tw"><table><thead><tr>${headers.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${body}</tbody></table></div>`;
}
function hitRow(r){return `<div class="hit" data-sym="${r.symbol}" onclick="pick('${r.symbol}')"><span><b>${r.symbol}</b> ${esc(r.name)}</span><span class="muted">${esc(r.exchange)} · ${esc(r.sectorName)}</span></div>`}
function pick(s){q.value='';hits.innerHTML='';openStock(s)}
const q=$('#q'),hits=$('#hits');let timer;
q.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(async()=>{
  const v=q.value.trim();if(!v){hits.innerHTML='';return}
  try{const d=await api('/api/search?q='+encodeURIComponent(v));hits.innerHTML=d.results.map(hitRow).join('')||'<div class="hit muted">Không thấy mã phù hợp</div>'}catch(e){hits.innerHTML=''}
},220)});
q.addEventListener('keydown',e=>{if(e.key==='Enter'){const f=hits.querySelector('.hit[data-sym]');if(f)pick(f.dataset.sym)}});
document.addEventListener('click',e=>{if(!e.target.closest('.search'))hits.innerHTML=''});
async function overview(){
  main.innerHTML='<div class="loading">Đang tải tổng quan...</div>';
  try{
    const d=await api('/api/overview'),m=d.market||{},h=m.hose||{},ex=m.exchanges||{},nn=ex.HOSE||{};
    const cards=(d.indices||[]).map(i=>`<div class="card click" onclick="openStock('${i.symbol}')">
      <div class="row"><b>${i.symbol}</b><span class="${cls(i.chg1d)}">${pct(i.chg1d)}</span></div>
      <div class="big">${fmt(i.close,2)}</div>${chart(i.spark,260,70)}
      <div class="muted">${esc(i.name)} · ${i.date}</div></div>`).join('');
    const secs=d.sectors||{}, top=secs.top||[], bot=secs.bottom||[];
    const secRows=r=>`<tr class="click" onclick="openSector('${r.slug}')"><td>${esc(r.name)}</td><td class="${cls(r.chg1d)}">${pct(r.chg1d)}</td><td class="${cls(r.ret1m)}">${pct(r.ret1m)}</td><td class="${cls(r.ytd)}">${pct(r.ytd)}</td></tr>`;
    main.innerHTML=`
      <div class="grid idx">${cards}</div>
      <h2>Thanh khoản & dòng tiền</h2>
      <div class="flex">
        <div class="tile"><span class="muted">Khớp lệnh HOSE</span><b>${money(h.matched_value)}</b></div>
        <div class="tile"><span class="muted">Thoả thuận HOSE</span><b>${money(h.pt_value)}</b></div>
        <div class="tile"><span class="muted">Ngoại HOSE (net)</span><b class="${cls(nn.net)}">${money(nn.net)}</b></div>
        <div class="tile"><span class="muted">Tự doanh HOSE (net)</span><b class="${cls((m.prop||{}).net)}">${money((m.prop||{}).net)}</b></div>
        <div class="tile"><span class="muted">USD/VND</span><b>${d.fx&&d.fx.usd?fmt(d.fx.usd.sell):'—'}</b></div>
      </div>
      <h2>Ngành mạnh / yếu</h2>
      <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">
        <div>${table(['Ngành','1D','1M','YTD'],top.map(secRows))}</div>
        <div>${table(['Ngành','1D','1M','YTD'],bot.map(secRows))}</div>
      </div>
      <h2>Vĩ mô</h2>
      <div class="grid idx">${(d.macro||[]).map(i=>`<div class="card"><div class="muted">${esc(i.name)}</div><div class="big">${esc(i.valueText||fmt(i.value,2))}</div><div class="muted">${esc(i.period||'')} · ${esc(i.source||'')}</div></div>`).join('')}</div>`;
    $('#stamp').textContent='Cập nhật '+new Date().toLocaleTimeString('vi-VN');
  }catch(e){main.innerHTML=`<div class="err">${esc(e.message)}</div>`}
}
async function openStock(sym){
  main.innerHTML=`<div class="loading">Đang tải ${esc(sym)}...</div>`;window.scrollTo(0,0);
  try{renderStock(await api('/api/stock/'+encodeURIComponent(sym)))}catch(e){main.innerHTML=`<div class="err">${esc(e.message)}</div>`}
}
function renderStock(d){
  const q=d.quote,info=d.info||{},v=d.valuation||{},fs=d.flow_summary||{};
  const stat=(l,val,c)=>`<div class="stat"><b class="${c||''}">${val}</b><span>${l}</span></div>`;
  const flows=(d.flows||[]).slice().reverse().slice(0,12);
  const flowRows=flows.map(r=>`<tr><td>${r.date}</td><td class="${cls(r.foreign_net)}">${money(r.foreign_net)}</td><td class="${cls(r.prop_net)}">${money(r.prop_net)}</td><td>${fmt(r.close,2)}</td></tr>`);
  const fin=d.financials&&d.financials.reports?d.financials.reports.KQKD:null;
  const finRows=fin?fin.rows.slice(0,14).map(r=>`<tr><td>${esc(r.name)}</td>${r.values.map(x=>`<td>${fmt(x,1)}</td>`).join('')}</tr>`):[];
  const valCard=v.pe||v.pb||v.bvps?`<h2>Định giá <span class="muted">${v.as_of?('số liệu '+v.as_of):''}${v.stale?' · cảnh báo: số liệu cũ':''}</span></h2>
    <div class="stats">${stat('P/E',fmt(v.pe,2))}${stat('P/B',fmt(v.pb,2))}${stat('BVPS',fmt(v.bvps,0)+'đ')}${stat('Cổ tức',v.div_yield==null?'—':fmt(v.div_yield,2)+'%')}${stat('Vốn hoá',v.market_cap==null?'—':fmt(v.market_cap,0)+' tỷ')}</div>`:'';
  main.innerHTML=`
    <div class="card">
      <div class="row"><div><h1>${d.symbol} ${info.vn30?badge('VN30','vn30'):''}${info.is_etf?badge('ETF'):''}</h1>
      <div class="muted">${esc(info.name||'')} · ${esc(info.exchange||'')} · ${esc((info.sector||'')==='khac'?'Khác':info.sector||'')}</div></div>
      <div style="text-align:right"><div class="big ${cls(q.chg1d)}">${fmt(q.close,2)}</div>
      <div class="${cls(q.chg1d)}">${pct(q.chg1d)} · ${q.change==null?'':fmt(q.change,2)}</div></div></div>
      ${chart(d.bars,900,220)}
      <div class="muted">${q.bars} phiên · cập nhật ${q.date}</div>
    </div>
    <h2>Chỉ số</h2>
    <div class="stats">
      ${stat('1 tuần',pct(q.ret1w),cls(q.ret1w))}${stat('1 tháng',pct(q.ret1m),cls(q.ret1m))}${stat('3 tháng',pct(q.ret3m),cls(q.ret3m))}${stat('YTD',pct(q.ytd),cls(q.ytd))}
      ${stat('MA20',fmt(q.ma20,2))}${stat('MA50',fmt(q.ma50,2))}${stat('MA200',fmt(q.ma200,2))}${stat('RSI14',fmt(q.rsi14,1))}
      ${stat('ATR14',fmt(q.atr14,2))}${stat('KL TB20',fmt(q.vol20,0))}${stat('GT TB20',money(q.val20))}${stat('52W cao/thấp',fmt(q.high52,0)+' / '+fmt(q.low52,0))}
    </div>
    ${valCard}
    ${d.is_index?'':`<h2>Dòng tiền 5/20 phiên <span class="muted">(tỷ đồng)</span></h2>
      <div class="stats">${stat('Ngoại 5P',money(fs.foreign_net_5),cls(fs.foreign_net_5))}${stat('Ngoại 20P',money(fs.foreign_net_20),cls(fs.foreign_net_20))}${stat('Tự doanh 5P',money(fs.prop_net_5),cls(fs.prop_net_5))}${stat('Tự doanh 20P',money(fs.prop_net_20),cls(fs.prop_net_20))}</div>
      <h2>Chi tiết dòng tiền</h2>${table(['Ngày','Ngoại net','Tự doanh net','Giá'],flowRows)}`}
    ${finRows.length?`<h2>Kết quả kinh doanh <span class="muted">(tỷ đồng)</span></h2>${table(['Chỉ tiêu',...fin.periods],finRows)}`:''}
    ${d.is_etf?`<div class="muted" style="margin-top:14px">ETF: giá và thanh khoản là dữ liệu thật; NAV/iNAV/holdings chưa có nguồn công khai ổn định.</div>`:''}`;
  window.scrollTo(0,0);
}
async function sectors(){
  main.innerHTML='<div class="loading">Đang tải ngành...</div>';
  try{
    const d=await api('/api/sectors');
    const rows=(d.groups||[]).map(g=>g.error?`<tr><td>${esc(g.name)}</td><td colspan="7" class="muted">${esc(g.error)}</td></tr>`:
      `<tr class="click" onclick="openSector('${g.slug}')"><td>${esc(g.name)}</td><td class="${cls(g.chg1d)}">${pct(g.chg1d)}</td><td class="${cls(g.ret1w)}">${pct(g.ret1w)}</td><td class="${cls(g.ret1m)}">${pct(g.ret1m)}</td><td class="${cls(g.ret3m)}">${pct(g.ret3m)}</td><td class="${cls(g.ytd)}">${pct(g.ytd)}</td><td class="${cls(g.rs3m)}">${pct(g.rs3m)}</td><td>${g.above_ma200==null?'—':pct(g.above_ma200)}</td></tr>`);
    main.innerHTML=`<h1>Ngành</h1><div class="muted">Chỉ số ngành thật từ VNDirect. Bấm một dòng để xem mã trong ngành.</div>${table(['Ngành','1D','1W','1M','3M','YTD','RS 3M','So MA200'],rows)}`;
  }catch(e){main.innerHTML=`<div class="err">${esc(e.message)}</div>`}
}
async function openSector(slug){
  main.innerHTML='<div class="loading">Đang tải ngành...</div>';
  try{
    const d=await api('/api/sectors/'+encodeURIComponent(slug)),m=d.metrics||{},b=d.breadth||{};
    const members=(d.members||[]).map(x=>`<tr class="click" onclick="openStock('${x.symbol}')"><td><b>${x.symbol}</b>${x.vn30?badge('VN30','vn30'):''}</td><td>${esc(x.name)}</td><td>${esc(x.exchange)}</td></tr>`);
    main.innerHTML=`<h1>${esc(d.name)} ${badge(d.index)}</h1>
      <div class="stats">${[['1D',m.chg1d],['1W',m.ret1w],['1M',m.ret1m],['3M',m.ret3m],['YTD',m.ytd],['MA200',m.above_ma200]].map(([l,v])=>`<div class="stat"><b class="${cls(v)}">${l==='MA200'?pct(v):pct(v)}</b><span>${l}</span></div>`).join('')}
      <div class="stat"><b>${b.pct==null?'—':b.pct+'%'}</b><span>Trên MA20 (${b.above||0}/${b.total||0})</span></div>
      <div class="stat"><b>${fmt(d.pe,1)}</b><span>P/E median</span></div><div class="stat"><b>${fmt(d.pb,1)}</b><span>P/B median</span></div></div>
      <h2>Mã trong ngành</h2>${table(['Mã','Tên','Sàn'],members)}`;
  }catch(e){main.innerHTML=`<div class="err">${esc(e.message)}</div>`}
}
async function etfs(){
  main.innerHTML='<div class="loading">Đang tải ETF...</div>';
  try{
    const d=await api('/api/etf');
    const rows=(d.etfs||[]).map(e=>`<tr class="click" onclick="openStock('${e.symbol}')"><td><b>${e.symbol}</b></td><td>${esc(e.name)}</td><td>${fmt(e.close,2)}</td><td class="${cls(e.chg1d)}">${pct(e.chg1d)}</td><td class="${cls(e.ret1m)}">${pct(e.ret1m)}</td><td class="${cls(e.ytd)}">${pct(e.ytd)}</td><td class="${cls(e.vs_market)}">${pct(e.vs_market)}</td><td>${money(e.val20)}</td></tr>`);
    main.innerHTML=`<h1>ETF</h1><div class="muted">Giá thật; NAV/iNAV/holdings chưa có nguồn ổn định.</div>${table(['Mã','Tên','Giá','1D','1M','YTD','Vs VNINDEX','GT TB20'],rows)}`;
  }catch(e){main.innerHTML=`<div class="err">${esc(e.message)}</div>`}
}
async function news(){
  main.innerHTML='<div class="loading">Đang tải tin...</div>';
  try{
    const d=await api('/api/news');
    const items=(d.items||[]).map(it=>{
      const tags=(it.impacts||[]).slice(0,3).map(i=>badge(i.name,i.direction==='up'?'up':i.direction==='down'?'down':'')).join('');
      return `<div class="card"><a href="${it.link}" target="_blank" rel="noopener"><b>${esc(it.title)}</b></a>
        <div class="muted" style="margin:6px 0">${esc(it.feed)} · ${it.published?new Date(it.published*1000).toLocaleString('vi-VN'):''}</div>
        <div>${esc(it.summary||'').slice(0,220)}</div><div style="margin-top:8px">${tags}</div></div>`;
    }).join('');
    main.innerHTML=`<h1>Tin tức</h1><div class="muted">RSS CafeF. Nhãn ngành là gợi ý theo từ khóa, không phải khuyến nghị.</div><div class="news" style="margin-top:12px">${items}</div>`;
  }catch(e){main.innerHTML=`<div class="err">${esc(e.message)}</div>`}
}
async function macro(){
  main.innerHTML='<div class="loading">Đang tải vĩ mô...</div>';
  try{
    const d=await api('/api/macro');
    const groups=(d.groups||[]).map(g=>`<h2>${esc(g.name)}</h2>${table(['Chỉ tiêu','Kỳ','Giá trị','Nguồn'],g.items.map(i=>`<tr><td>${esc(i.name)}</td><td>${esc(i.period||'')}</td><td>${esc(i.valueText||fmt(i.value,2))}</td><td class="muted">${esc(i.source||'')}</td></tr>`))}`).join('');
    const usd=(d.fx&&d.fx.rates||[]).filter(r=>['USD','EUR','JPY','CNY'].includes(r.code));
    main.innerHTML=`<h1>Vĩ mô</h1><div class="muted">Nguồn laisuattietkiem.vn; tỷ giá Vietcombank.</div>${groups}
      <h2>Tỷ giá</h2>${table(['Mã','Mua','Chuyển khoản','Bán'],usd.map(r=>`<tr><td>${r.code}</td><td>${fmt(r.buy,0)}</td><td>${fmt(r.transfer,0)}</td><td>${fmt(r.sell,0)}</td></tr>`))}`;
  }catch(e){main.innerHTML=`<div class="err">${esc(e.message)}</div>`}
}
const views={overview,sectors,etf:etfs,news,macro};
document.querySelectorAll('#tabs button').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('#tabs button').forEach(x=>x.classList.remove('on'));b.classList.add('on');views[b.dataset.tab]();
});
overview();
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def index():
    return HTMLResponse(INDEX_HTML)


# ==================================================================
# warm cache + runner
# ==================================================================
def _warm_jobs():
    try:
        universe()
    except Exception:
        pass
    for fn in (lambda: bars("VNINDEX", 400, True), market_snapshot, sector_overview, macro_snapshot):
        try:
            fn()
        except Exception:
            pass


@app.on_event("startup")
def _startup():
    threading.Thread(target=_warm_jobs, daemon=True).start()


def _in_colab() -> bool:
    try:
        import google.colab  # noqa: F401
        return True
    except Exception:
        return False


def _free_port(start: int) -> int:
    import socket

    for p in range(start, start + 20):
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", p))
            return p
        except OSError:
            continue
        finally:
            s.close()
    return start


def run(port: int = 8000, host: str = "127.0.0.1", show_iframe: bool = True):
    import urllib.request

    port = _free_port(port)
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()

    ok = False
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2).read()
            ok = True
            break
        except Exception:
            time.sleep(1)

    if not ok:
        print("Server chưa sẵn sàng, xem log ở trên.")
        return server

    if show_iframe:
        try:
            from google.colab import output
            output.serve_kernel_port_as_iframe(port, height=1000)
            print("Giao diện ở khung bên dưới cell.")
        except Exception:
            print(f"Mở http://{host}:{port}")
    else:
        print(f"Mở http://{host}:{port}")

    # Chạy bằng file .py trên terminal thì giữ process sống; trong Colab thì trả về ngay.
    if not _in_colab():
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
    return server


if __name__ == "__main__":
    run(port=int(os.environ.get("PORT", "8000")),
        host=os.environ.get("HOST", "127.0.0.1"))
