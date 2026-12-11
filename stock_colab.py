# -*- coding: utf-8 -*-
"""VN Market Terminal - bản chạy trên Google Colab (file .py, không cần notebook).

CÁCH DÙNG TRÊN COLAB
Cách 1 — một cell duy nhất (không cần file phụ):
    Mở file này, Ctrl+A copy toàn bộ nội dung, dán vào 1 cell Colab rồi bấm Run.
Cách 2 — notebook:
    Mở stock_colab.ipynb, bấm Runtime -> Run all.
Cách 3 — upload file .py:
    Upload stock_colab.py lên Colab rồi chạy  %run stock_colab.py
    (dùng  !python stock_colab.py  thì ô nhập key không nhận phím gõ -> AI tắt, vẫn đủ API).

Khi được hỏi, dán key Gemini (Enter để bỏ trống), tuỳ chọn nhập model và ngrok token.
Giao diện web hiện NGAY trong cell (khung bên dưới). Script cũng in link công khai
https://....trycloudflare.com -> mở trên tab riêng hoặc gửi bạn bè.
Cell phải đang chạy thì server mới sống. Bấm Stop (hoặc Ctrl+C) để tắt.

File này là MỘT file duy nhất: HTML/CSS/JS của giao diện đã nhúng sẵn (nén),
nên không cần kèm thư mục static/ — chép file đi đâu cũng chạy ra web.
Sửa giao diện trong static/ rồi chạy  python3 tools_embed_static.py  để nhúng lại.

Chạy không cần hỏi (dùng biến môi trường):
    GEMINI_API_KEY=AIza... python stock_colab.py
    Có GEMINI_API_KEY (hoặc GOOGLE_API_KEY / OPENAI_API_KEY) trong biến môi trường
    thì script không hỏi gì nữa — hợp với Render, Docker, Colab đặt %env.

Lưu ý: key chỉ nằm trong RAM của phiên, không ghi ra file.
"""
import os
import subprocess
import sys


def _ensure_deps():
    """Cài thư viện còn thiếu (Colab mặc định chưa có fastapi/uvicorn)."""
    try:
        import fastapi  # noqa: F401
        import uvicorn  # noqa: F401
        import requests  # noqa: F401
        return
    except ImportError:
        print("Đang cài thư viện (fastapi, uvicorn, requests)…")
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q",
             "fastapi>=0.110", "uvicorn>=0.29", "requests>=2.31"],
            check=False,
        )


_ensure_deps()

try:  # để log in ra ngay khi chạy bằng !python / nohup
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

"""Backend API cho web theo dõi cổ phiếu / ETF / ngành / vĩ mô (thị trường Việt Nam).

Một file duy nhất, không phụ thuộc package con. Chạy:

    pip install -r requirements.txt
    python stock_api.py            # http://localhost:8000

Endpoint (tất cả trả JSON):
    GET /api/health
    GET /api/meta                                  danh sách mã, ETF, ngành
    GET /api/overview                              chỉ số + top/bottom ngành + vĩ mô + USD
    GET /api/stock/{symbol}?days=400               giá, chỉ báo, khối ngoại/tự doanh 60 phiên,
                                                   giao dịch thoả thuận, BCTC 8 quý
    GET /api/financials/{symbol}?type=QUY|NAM      BCTC 8 quý hoặc 10 năm
    GET /api/news?limit=45                         tin CafeF + chấm tác động ngành (AI nếu có key)
    GET /api/etf                                   so sánh ETF với VNINDEX
    GET /api/etf/{symbol}?days=400
    GET /api/sectors                               hiệu suất ngành (Simplize)
    GET /api/sectors/{slug}
    GET /api/cycle                                 chu kỳ ngành: pha, điểm 0-100, RS, tăng trưởng LNST
    GET /api/macro                                 vĩ mô + tỷ giá
    GET /api/search?q=F                            tìm mã

Nguồn dữ liệu: entrade (giá), VNDirect + CafeF + 24hmoney (dòng tiền),
CafeF (BCTC, tin tức), Simplize (ngành), laisuattietkiem.vn + Vietcombank (vĩ mô).
Cache trong SQLite ./data/market_cache.db, TTL 5 phút - 12 giờ tuỳ endpoint.

Dạng dữ liệu chính (dùng để dựng giao diện):

/api/stock/{symbol}
  symbol, is_etf
  quote          {date, close, chg1d, ret1w, ret1m, ret3m, ytd, vol20, val20,
                  ma20, ma50, ma200, rsi14, atr14, high52, low52}
  bars           [{t (mốc giây), date "YYYY-MM-DD", o, h, l, c, v}]
  flows          [{date, foreign_buy, foreign_sell, foreign_net, prop_buy, prop_sell, prop_net}] (60 phiên)
  flow_summary   {foreign_net_5/20, prop_net_5/20, foreign_total, prop_total, sessions}
  putthrough     [{date, pt_value, pt_vol, pt_price}] (giao dịch thoả thuận, 60 phiên)
  putthrough_summary {value_5, value_20, sessions, last}
  financials     {periodType, count, reports: [{period, year, quarter, sections: [...]}]}
  meta           {price, flow, putthrough, financials}  (mỗi cái có updated/nguồn)

/api/news
  items          [{title, link, feed, published (mốc giây), summary, tickers:[...],
                   ai?: true,  impacts:[{slug, name, direction up|down|neutral,
                                        score, reason, weak}]}]
  sector_impact  [{slug, name, up, down, neutral, score, direction}]
  llm            {enabled, refined}
  meta.updated, latest

/api/overview
  indices [{symbol, name, close, chg1d, ret1m, ytd, spark:[...]}]
  market  {foreign_net, prop_net, ...}
  sectors {top: [...], bottom: [...], meta}
  macro   {items: [{label, value, unit, period}], meta}
  fx      {usd: {code, buy, sell, transfer}, meta}

/api/financials/{symbol}?type=QUY|NAM  → {symbol, periodType, count, reports, meta}
/api/etf, /api/sectors, /api/macro, /api/search: xem hàm tương ứng bên dưới.

Gợi ý cho người dựng frontend: gọi song song các endpoint, hiển thị skeleton khi chờ
(lần đầu có thể 3-10 giây vì phải lấy dữ liệu từ nguồn), cache phía server nên lần sau nhanh.
"""
# ======================================================================
# CẤU HÌNH - CHỈ SỬA PHẦN NÀY
# ======================================================================
# Dán key Gemini vào đây để bật phần AI chấm tác động tin tức.
# Lấy key miễn phí: https://aistudio.google.com/apikey  (dạng AIza...)
GEMINI_API_KEY = ""

# Hoặc dùng OpenAI (để trống nếu đã dùng Gemini ở trên)
OPENAI_API_KEY = ""
LLM_MODEL = ""      # để trống = gemini-2.0-flash / gpt-4o-mini

PORT = 8000         # đổi cổng nếu cần

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
import hashlib
import html
import json
import math
import os
import re
import requests
import sqlite3
import statistics
import threading
import time
import unicodedata
import xml.etree.ElementTree as ET

# ==================================================================
# universe
# ==================================================================
"""Vũ trụ theo dõi: VN30, mã mở rộng và các chứng chỉ quỹ ETF trên HOSE."""

VN30 = (
    "ACB BCM BID BVH CTG FPT GAS GVR HDB HPG MBB MSN MWG PLX POW SAB SSI STB TCB TPB VCB VHM "
    "VIB VIC VJC VNM VPB VRE LPB SHB"
).split()

EXTRA = (
    "AAA ANV BMP BSR CII CMG CTD CTR DBC DCM DGC DGW DHC DIG DPM DPR DXG EIB FRT FTS GEX GMD "
    "HAG HAH HCM HDG HHV HSG IDC KBC KDC KDH KOS LCG MSB NKG NLG NT2 NVL OCB PAN PC1 PDR PET "
    "PHR PNJ PVD PVS PVT REE SBT SCS SHS SSB SZC TCH TNG VCG VCI VGC VHC VIX VND VPI VSC PTB "
    "TLG HVN CSV NAF VTP"
).split()

INDICES = [
    {"symbol": "VNINDEX", "name": "VN-Index", "kind": "index"},
    {"symbol": "VN30", "name": "VN30-Index", "kind": "index"},
    {"symbol": "HNX", "name": "HNX-Index", "kind": "index"},
]

# Chứng chỉ quỹ ETF phổ biến trên HOSE. Mã không còn giao dịch sẽ tự bị loại khi tải giá.
ETFS = [
    {"symbol": "E1VFVN30", "name": "DCVFM VN30 ETF", "bench": "VN30"},
    {"symbol": "FUEVFVND", "name": "DCVFM VNDIAMOND ETF", "bench": "VNINDEX"},
    {"symbol": "FUESSVFL", "name": "SSIAM VNFL ETF", "bench": "VNINDEX"},
    {"symbol": "FUEVN100", "name": "DCVFM VN100 ETF", "bench": "VNINDEX"},
    {"symbol": "FUEDCMID", "name": "DCVFM VNMIDCAP ETF", "bench": "VNINDEX"},
    {"symbol": "FUEMAV30", "name": "MAFM VN30 ETF", "bench": "VN30"},
    {"symbol": "FUESSV30", "name": "SSIAM VN30 ETF", "bench": "VN30"},
    {"symbol": "FUEKIV30", "name": "KIM VN30 ETF", "bench": "VN30"},
    {"symbol": "FUEKIVFS", "name": "KIM Growth VNFINSELECT", "bench": "VNINDEX"},
    {"symbol": "FUCTVGF3", "name": "TVCG3 (quỹ)", "bench": "VNINDEX"},
    {"symbol": "FUCTVGF4", "name": "TVCG4 (quỹ)", "bench": "VNINDEX"},
    {"symbol": "FUCTVGF5", "name": "TVCG5 (quỹ)", "bench": "VNINDEX"},
]

ETF_SYMBOLS = {e["symbol"] for e in ETFS}
ALL_SYMBOLS = list(dict.fromkeys(VN30 + EXTRA + [e["symbol"] for e in ETFS]))

SECTOR_GROUPS = [
    {"slug": "tai-chinh", "name": "Tài chính"},
    {"slug": "bat-dong-san", "name": "Bất động sản"},
    {"slug": "cong-nghe", "name": "Công nghệ"},
    {"slug": "cong-nghiep", "name": "Công nghiệp"},
    {"slug": "hang-hoa-thiet-yeu", "name": "Hàng hóa thiết yếu"},
    {"slug": "hang-hoa-khong-thiet-yeu", "name": "Hàng hóa không thiết yếu"},
    {"slug": "cham-soc-suc-khoe", "name": "Chăm sóc sức khỏe"},
    {"slug": "nang-luong", "name": "Năng lượng"},
    {"slug": "nguyen-vat-lieu", "name": "Nguyên vật liệu"},
    {"slug": "tien-ich", "name": "Tiện ích"},
    {"slug": "dich-vu-hoc-thuat-va-giao-duc", "name": "Dịch vụ học thuật & giáo dục"},
]


# ==================================================================
# base
# ==================================================================
"""Lớp nền: session HTTP dùng chung + cache đĩa có TTL."""



# Thư mục làm việc: cạnh file khi chạy file, hoặc thư mục hiện tại khi dán code vào cell Colab.
try:
    _HERE = os.path.dirname(os.path.abspath(__file__))
except NameError:  # cell Colab không có __file__
    _HERE = os.getcwd()
ROOT = _HERE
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

_local = threading.local()


class HttpError(RuntimeError):
    pass


# Chặn nguồn dữ liệu chặn IP (HTTP 429/403) khi quét nhiều mã cùng lúc.
_NET_SEM = threading.Semaphore(4)
NET_GAP = 0.05


def session() -> requests.Session:
    s = getattr(_local, "s", None)
    if s is None:
        s = requests.Session()
        s.headers.update(HEADERS)
        _local.s = s
    return s


def get(url: str, params: dict | None = None, timeout: int = 20, retries: int = 2) -> requests.Response:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with _NET_SEM:
                r = session().get(url, params=params, timeout=timeout)
            time.sleep(NET_GAP)
            if r.status_code == 200:
                return r
            last = HttpError(f"HTTP {r.status_code} tại {url}")
            if r.status_code in (400, 404):
                break
        except requests.RequestException as exc:  # mạng chập chờn
            last = HttpError(str(exc))
        time.sleep(0.3 * (attempt + 1))
    raise last or HttpError(url)


def post_json(url: str, payload: dict, headers: dict | None = None, timeout: int = 30, retries: int = 1):
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with _NET_SEM:
                r = session().post(url, json=payload, headers=headers, timeout=timeout)
            time.sleep(NET_GAP)
            if r.status_code == 200:
                return r.json()
            last = HttpError(f"HTTP {r.status_code} tại {url.split('?')[0]}")
            if r.status_code in (400, 401, 403, 404):
                break
        except requests.RequestException as exc:
            last = HttpError(str(exc))
        time.sleep(0.4 * (attempt + 1))
    raise last or HttpError(url.split("?")[0])


def get_json(url: str, params: dict | None = None, **kw):
    r = get(url, params=params, **kw)
    try:
        return r.json()
    except ValueError as exc:
        raise HttpError(f"JSON không hợp lệ từ {url}") from exc


def get_text(url: str, params: dict | None = None, **kw) -> str:
    return get(url, params=params, **kw).text


# ==================================================================
# cache: một file SQLite, bật WAL để nhiều luồng cùng đọc/ghi
# ==================================================================
CACHE_DB = os.path.join(ROOT, "data", "market_cache.db")
_cache_lock = threading.Lock()
_cache_ready = False


def _cache_conn():
    """Mở connection mới mỗi lần gọi: connection sqlite3 không dùng chung giữa luồng."""
    global _cache_ready
    os.makedirs(os.path.dirname(CACHE_DB), exist_ok=True)
    conn = sqlite3.connect(CACHE_DB, timeout=15)
    conn.execute("PRAGMA busy_timeout = 5000")
    if not _cache_ready:
        try:
            conn.execute("PRAGMA journal_mode = WAL")
        except sqlite3.Error:  # ổ đĩa mạng (Google Drive) có thể không hỗ trợ WAL
            pass
        conn.execute(
            "CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, ts REAL, value TEXT)"
        )
        conn.commit()
        _cache_ready = True
    return conn


def cache_get(key: str):
    try:
        with _cache_lock:
            conn = _cache_conn()
            try:
                row = conn.execute(
                    "SELECT ts, value FROM cache WHERE key = ?", (key,)
                ).fetchone()
            finally:
                conn.close()
        if not row:
            return None, None
        return row[0], json.loads(row[1])
    except (sqlite3.Error, OSError, ValueError, TypeError):
        return None, None


def cache_put(key: str, value) -> float:
    ts = time.time()
    blob = json.dumps(value, ensure_ascii=False)
    with _cache_lock:
        conn = _cache_conn()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO cache (key, ts, value) VALUES (?, ?, ?)",
                (key, ts, blob),
            )
            conn.commit()
        finally:
            conn.close()
    return ts


def cached(key: str, ttl: int, fn, force: bool = False):
    """Trả (value, meta). meta.age = số giây kể từ lần tải thật gần nhất."""
    ts, val = cache_get(key)
    now = time.time()
    if not force and ts and (now - ts) < ttl and val is not None:
        return val, {"age": int(now - ts), "cached": True, "updated": ts}
    val = fn()
    ts = cache_put(key, val)
    return val, {"age": 0, "cached": False, "updated": ts}


def safe_float(value, default=None):
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    s = (
        str(value)
        .strip()
        .replace(",", "")
        .replace("%", "")
        .replace("+", "")
        .replace("\u2212", "-")
    )
    try:
        return float(s)
    except ValueError:
        return default


# ==================================================================
# prices
# ==================================================================
"""Giá OHLCV: entrade (stock + index + ETF), fallback VNDirect, kèm chỉ báo cơ bản."""



VN_TZ = timezone(timedelta(hours=7))
STOCK_URL = "https://services.entrade.com.vn/chart-api/v2/ohlcs/stock"
INDEX_URL = "https://services.entrade.com.vn/chart-api/v2/ohlcs/index"
VND_URL = "https://dchart-api.vndirect.com.vn/dchart/history"

PRICE_TTL = 900       # 15 phút trong phiên
PRICE_TTL_OFF = 3600  # sau đóng cửa


def _date(ts) -> str:
    return datetime.fromtimestamp(int(ts), VN_TZ).strftime("%Y-%m-%d")


def _normalize(raw: dict, is_index: bool) -> list[dict]:
    t = raw.get("t") or []
    o = raw.get("o") or []
    h = raw.get("h") or []
    l = raw.get("l") or []
    c = raw.get("c") or []
    v = raw.get("v") or []
    rows = []
    for i in range(len(t)):
        try:
            rows.append(
                {
                    "date": _date(t[i]),
                    "o": float(o[i]),
                    "h": float(h[i]),
                    "l": float(l[i]),
                    "c": float(c[i]),
                    "v": float(v[i] or 0),
                }
            )
        except (IndexError, TypeError, ValueError):
            continue
    rows.sort(key=lambda r: r["date"])
    if not rows:
        return []
    if not is_index:
        # entrade trả nghìn đồng với cổ phiếu/ETF → đổi sang VND
        if statistics.median(r["c"] for r in rows) < 500:
            for r in rows:
                for k in ("o", "h", "l", "c"):
                    r[k] = round(r[k] * 1000, 2)
    return rows


def _from_entrade(symbol: str, is_index: bool, days: int) -> list[dict]:
    now = int(time.time())
    frm = now - int(days * 1.7 * 86400)
    url = INDEX_URL if is_index else STOCK_URL
    raw = get_json(url, {"resolution": "1D", "symbol": symbol, "from": frm, "to": now})
    if isinstance(raw, dict) and raw.get("status"):
        raise HttpError(f"Mã không hợp lệ: {symbol}")
    return _normalize(raw, is_index)


def _from_vndirect(symbol: str, is_index: bool, days: int) -> list[dict]:
    now = int(time.time())
    frm = now - int(days * 1.7 * 86400)
    raw = get_json(
        VND_URL,
        {"resolution": "D", "symbol": symbol, "from": frm, "to": now},
    )
    if raw.get("s") != "ok":
        raise HttpError(f"VNDirect không có dữ liệu {symbol}")
    rows = []
    for i, ts in enumerate(raw.get("t") or []):
        rows.append(
            {
                "date": _date(ts),
                "o": float(raw["o"][i]),
                "h": float(raw["h"][i]),
                "l": float(raw["l"][i]),
                "c": float(raw["c"][i]),
                "v": float(raw["v"][i] or 0),
            }
        )
    rows.sort(key=lambda r: r["date"])
    if not is_index and rows and statistics.median(r["c"] for r in rows) < 500:
        for r in rows:
            for k in ("o", "h", "l", "c"):
                r[k] = round(r[k] * 1000, 2)
    return rows


def bars(symbol: str, days: int = 400, is_index: bool = False, ttl: int = PRICE_TTL):
    symbol = symbol.upper()

    def fetch():
        try:
            rows = _from_entrade(symbol, is_index, days)
        except HttpError:
            rows = []
        if len(rows) < 30:
            rows = _from_vndirect(symbol, is_index, days)
        return rows

    rows, meta = cached(f"px_{symbol}_{days}", ttl, fetch)
    return rows, meta


def _pct(a, b):
    if a is None or b in (None, 0):
        return None
    return (a / b - 1) * 100


def _ma(closes, n):
    if len(closes) < n:
        return None
    return sum(closes[-n:]) / n


def _rsi(closes, n=14):
    if len(closes) < n + 1:
        return None
    gains, losses = 0.0, 0.0
    for i in range(-n, 0):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    if losses == 0:
        return 100.0
    rs = (gains / n) / (losses / n)
    return round(100 - 100 / (1 + rs), 2)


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
    year = last["date"][:4]
    base_ytd = None
    for r in rows:
        if r["date"][:4] == year:
            base_ytd = r["c"]
            break
    prior_year = [r for r in rows if r["date"][:4] < year]
    if prior_year:
        base_ytd = prior_year[-1]["c"]

    vols = [r["v"] for r in rows[-20:]]
    values = [r["c"] * r["v"] for r in rows[-20:]]
    return {
        "date": last["date"],
        "close": round(closes[-1], 2),
        "unit": "điểm" if is_index else "đ",
        "chg1d": round(_pct(closes[-1], closes[-2]), 2) if len(closes) > 1 else None,
        "ret1w": round(_pct(closes[-1], closes[-6]), 2) if len(closes) > 6 else None,
        "ret1m": round(_pct(closes[-1], closes[-22]), 2) if len(closes) > 22 else None,
        "ret3m": round(_pct(closes[-1], closes[-64]), 2) if len(closes) > 64 else None,
        "ret6m": round(_pct(closes[-1], closes[-126]), 2) if len(closes) > 126 else None,
        "ret1y": round(_pct(closes[-1], closes[-251]), 2) if len(closes) > 251 else None,
        "ytd": round(_pct(closes[-1], base_ytd), 2) if base_ytd else None,
        "ma20": round(_ma(closes, 20), 2) if _ma(closes, 20) else None,
        "ma50": round(_ma(closes, 50), 2) if _ma(closes, 50) else None,
        "ma200": round(_ma(closes, 200), 2) if _ma(closes, 200) else None,
        "rsi14": _rsi(closes),
        "atr14": round(_atr(rows), 2) if _atr(rows) else None,
        "high52": max(r["h"] for r in rows[-251:]),
        "low52": min(r["l"] for r in rows[-251:]),
        "vol20": int(sum(vols) / len(vols)) if vols else None,
        "val20": int(sum(values) / len(values)) if values else None,
        "bars": len(rows),
        "change": round(closes[-1] - closes[-2], 2) if len(closes) > 1 else None,
    }


def series(rows: list[dict], n: int | None = None) -> list[dict]:
    data = rows[-n:] if n else rows
    return [{"date": r["date"], "c": r["c"], "v": r["v"]} for r in data]
def candlesticks(rows: list[dict], n: int | None = None) -> list[dict]:
    """Nến Nhật: mở / cao / thấp / đóng / khối lượng để vẽ biểu đồ nến."""
    data = rows[-n:] if n else rows
    return [
        {"date": r["date"], "o": r["o"], "h": r["h"], "l": r["l"], "c": r["c"], "v": r["v"]}
        for r in data
        if r.get("o") is not None and r.get("h") is not None and r.get("l") is not None
    ]


def normalized(rows: list[dict], n: int = 250) -> list[dict]:
    data = rows[-n:]
    if not data:
        return []
    base = data[0]["c"]
    return [
        {"date": r["date"], "value": round((r["c"] / base - 1) * 100, 2)}
        for r in data
        if base
    ]


def last_close(symbol: str, is_index: bool = False):
    rows, _ = bars(symbol, 40, is_index)
    return rows[-1]["c"] if rows else None


# ==================================================================
# flows
# ==================================================================
"""Dòng tiền: khối ngoại + tự doanh (24hmoney), giao dịch thỏa thuận (CafeF)."""



VN_TZ = timezone(timedelta(hours=7))
FLOW_URL = "https://api-finance-t19.24hmoney.vn/v1/web/stock/statistic-investor-history"
FOREIGN_URL = "https://api-finfo.vndirect.com.vn/v4/foreigns"
PT_URL = "https://cafef.vn/du-lieu/Ajax/PageNew/DataHistory/PriceHistory.ashx"
NN_URL = "https://cafef.vn/du-lieu/Ajax/PageNew/DataGDNN/GDNuocNgoai.ashx"
TD_URL = "https://cafef.vn/du-lieu/Ajax/PageNew/DataHistory/GDTuDoanh.ashx"

FLOW_TTL = 6 * 3600
PT_TTL = 6 * 3600
MKT_TTL = 300
FLOW_SESSIONS = 60


def _iso(ts) -> str:
    return datetime.fromtimestamp(int(ts), VN_TZ).strftime("%Y-%m-%d")


def _dmy_to_iso(s: str) -> str:
    try:
        d, m, y = str(s).strip().split("/")
        return f"{y}-{m.zfill(2)}-{d.zfill(2)}"
    except ValueError:
        return str(s)


def _flow_24h(symbol: str, ttl: int = FLOW_TTL):
    """24hmoney: 20 phiên gần nhất, có cả khối ngoại và tự doanh."""

    def fetch():
        payload = get_json(FLOW_URL, {"symbol": symbol})
        rows = []
        for it in payload.get("data") or []:
            ts = it.get("trading_date")
            if not ts:
                continue
            fb = safe_float(it.get("foreign_buy_matched"), 0) or 0
            fs = safe_float(it.get("foreign_sell_matched"), 0) or 0
            pb = safe_float(it.get("proprietary_buy_matched"), 0) or 0
            ps = safe_float(it.get("proprietary_sell_matched"), 0) or 0
            rows.append(
                {
                    "date": _iso(ts),
                    "close": safe_float(it.get("close_value")),
                    "foreign_buy": fb,
                    "foreign_sell": fs,
                    "foreign_net": fb - fs,
                    "prop_buy": pb,
                    "prop_sell": ps,
                    "prop_net": pb - ps,
                }
            )
        rows.sort(key=lambda r: r["date"])
        return rows

    return cached(f"flow_{symbol}", ttl, fetch)


def _foreign_history(symbol: str, sessions: int, ttl: int = FLOW_TTL):
    """VNDirect finfo: lịch sử khối ngoại theo mã, mỗi phiên một dòng (VND)."""

    def fetch():
        size = max(60, min(300, sessions + 30))
        payload = get_json(FOREIGN_URL, {"q": f"code:{symbol}", "size": size, "sort": "tradingDate:desc"})
        rows = []
        for it in payload.get("data") or []:
            date = str(it.get("tradingDate") or "")[:10]
            if not date:
                continue
            buy = safe_float(it.get("buyVal"), 0) or 0
            sell = safe_float(it.get("sellVal"), 0) or 0
            if not buy and not sell:
                continue
            rows.append(
                {
                    "date": date,
                    "foreign_buy": buy,
                    "foreign_sell": sell,
                    "foreign_net": buy - sell,
                }
            )
        rows.sort(key=lambda r: r["date"])
        return rows[-sessions:]

    return cached(f"frn_{symbol}_{sessions}", ttl, fetch)


def _prop_history(symbol: str, sessions: int, ttl: int = FLOW_TTL, max_pages: int = 6):
    """CafeF tự doanh theo mã: 20 dòng/trang, lấy đủ số phiên cần."""
    end = datetime.now(VN_TZ)
    start = end - timedelta(days=max(120, sessions * 3))

    def page(exchange: str, index: int):
        return get_json(
            TD_URL,
            {
                "Symbol": symbol,
                "Exchange": exchange,
                "StartDate": start.strftime("%Y-%m-%d"),
                "EndDate": end.strftime("%Y-%m-%d"),
                "PageIndex": index,
                "PageSize": 20,
            },
        )

    def fetch():
        for exchange in ("HOSE", "HNX"):
            rows: list[dict] = []
            try:
                for index in range(1, max_pages + 1):
                    payload = page(exchange, index)
                    data = payload.get("Data") or {}
                    batch = (data.get("Data") or {}).get("ListDataTudoanh") or []
                    if not batch:
                        break
                    for it in batch:
                        buy = safe_float(it.get("GtMua"), 0) or 0
                        sell = safe_float(it.get("GtBan"), 0) or 0
                        rows.append(
                            {
                                "date": _dmy_to_iso(it.get("Date")),
                                "prop_buy": buy,
                                "prop_sell": sell,
                                "prop_net": buy - sell,
                            }
                        )
                    if len(rows) >= sessions:
                        break
            except HttpError:
                continue
            if rows:
                rows.sort(key=lambda r: r["date"])
                return rows[-sessions:]
        return []

    return cached(f"prop_{symbol}_{sessions}", ttl, fetch)


def investor_flow(symbol: str, sessions: int = FLOW_SESSIONS, ttl: int = FLOW_TTL):
    """Gộp 3 nguồn: 24hmoney (20 phiên, có close) + VNDirect (khối ngoại) + CafeF (tự doanh)."""
    symbol = symbol.upper()

    def fetch():
        merged: dict[str, dict] = {}

        def slot(date: str) -> dict:
            return merged.setdefault(
                date,
                {
                    "date": date,
                    "close": None,
                    "foreign_buy": None,
                    "foreign_sell": None,
                    "foreign_net": None,
                    "prop_buy": None,
                    "prop_sell": None,
                    "prop_net": None,
                },
            )

        try:
            rows, _ = _flow_24h(symbol, ttl)
        except HttpError:
            rows = []
        for row in rows:
            slot(row["date"]).update(row)

        try:
            foreign, _ = _foreign_history(symbol, sessions, ttl)
        except HttpError:
            foreign = []
        for row in foreign:
            slot(row["date"]).update(row)

        try:
            prop, _ = _prop_history(symbol, sessions, ttl)
        except HttpError:
            prop = []
        for row in prop:
            slot(row["date"]).update(row)

        items = [merged[d] for d in sorted(merged)]
        return items[-sessions:]

    return cached(f"flow_{symbol}_{sessions}", ttl, fetch)


def putthrough(symbol: str, max_pages: int = 10, ttl: int = PT_TTL):
    symbol = symbol.upper()

    def row_of(it: dict) -> dict:
        close = safe_float(it.get("GiaDongCua"))
        if close is not None and close < 500:  # CafeF trả nghìn đồng với cổ phiếu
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
        return get_json(PT_URL, {"Symbol": symbol, "PageIndex": page, "PageSize": 30}).get("Data") or {}

    def fetch():
        first = page_payload(1)
        total = int(first.get("TotalCount") or 0)
        first_batch = first.get("Data") or []
        rows = [row_of(it) for it in first_batch]
        if not first_batch:
            return rows
        per_page = len(first_batch)
        pages = min(max_pages, math.ceil(total / per_page)) if total else 1
        if pages > 1:
            with ThreadPoolExecutor(max_workers=6) as ex:
                rest = list(ex.map(page_payload, range(2, pages + 1)))
            for payload in rest:
                rows.extend(row_of(it) for it in payload.get("Data") or [])
        rows.sort(key=lambda r: r["date"])
        return rows

    return cached(f"pt_{symbol}", ttl, fetch)


def market_snapshot(ttl: int = MKT_TTL):
    """Ảnh chụp toàn thị trường: thanh khoản, thỏa thuận, khối ngoại, tự doanh."""

    def fetch():
        out: dict = {}
        try:
            payload = get_json(PT_URL, {"Symbol": "VNINDEX", "PageIndex": 1, "PageSize": 30})
            data = payload.get("Data") or {}
            tr = data.get("TradingReport") or {}
            out["date"] = _dmy_to_iso(data.get("DateIndex") or "")
            out["index_close"] = safe_float(data.get("ClosePriceIndex"))
            out["index_chg"] = safe_float(data.get("PctIndex"))
            out["matched_value"] = (safe_float(tr.get("giaTriKhopLenh"), 0) or 0) * 1e9
            out["pt_value"] = (safe_float(tr.get("giaTriThoaThuan"), 0) or 0) * 1e9
            out["matched_volume"] = safe_float(tr.get("khoiLuongKhopLenh"), 0)
            out["pt_volume"] = safe_float(tr.get("khoiLuongThoaThuan"), 0)
        except HttpError:
            out["date"] = None

        # Khối ngoại toàn HOSE: thử hôm nay rồi lùi 5 ngày
        day = datetime.now(VN_TZ)
        for back in range(0, 6):
            d = (day - timedelta(days=back)).strftime("%Y-%m-%d")
            try:
                nn = get_json(NN_URL, {"TradeCenter": "HOSE", "Date": d})
                data = nn.get("Data") or {}
                if data.get("BuyValue"):
                    out["foreign_date"] = d
                    out["foreign_buy"] = safe_float(data.get("BuyValue"), 0)
                    out["foreign_sell"] = safe_float(data.get("SellValue"), 0)
                    out["foreign_net"] = safe_float(data.get("DiffValue"), 0)
                    break
            except HttpError:
                continue

        # Tự doanh toàn thị trường (CafeF trả theo mã VNINDEX = tổng)
        try:
            end = datetime.now(VN_TZ)
            start = end - timedelta(days=10)
            td = get_json(
                TD_URL,
                {
                    "Symbol": "VNINDEX",
                    "Exchange": "HOSE",
                    "StartDate": start.strftime("%Y-%m-%d"),
                    "EndDate": end.strftime("%Y-%m-%d"),
                },
            )
            tr = (td.get("Data") or {}).get("TradingReport") or {}
            buy = safe_float(tr.get("TongGtMua"), 0)
            sell = safe_float(tr.get("TongGtBan"), 0)
            out["prop_buy"] = buy
            out["prop_sell"] = sell
            out["prop_net"] = (buy or 0) - (sell or 0)
            out["prop_date"] = _dmy_to_iso((td.get("Data") or {}).get("DateIndex") or "")
        except HttpError:
            pass
        return out

    return cached("market_snapshot", ttl, fetch)


# ==================================================================
# financials
# ==================================================================
"""Báo cáo tài chính từ CafeF (CDKT / KQKD / LCTT), đơn vị tỷ đồng."""



CONFIG = {
    "CDKT": {
        "url": "https://apiweb.cafef.vn/api/v2/BCTC/GetReportCDKT",
        "params": {"reportType": "ALL"},
        "label": "Cân đối kế toán",
    },
    "KQKD": {
        "url": "https://apiweb.cafef.vn/api/v1/BCTC/GetReportDetail",
        "params": {"reportType": "KQKD"},
        "label": "Kết quả kinh doanh",
    },
    "LCTT": {
        "url": "https://apiweb.cafef.vn/api/v1/BCTC/GetReportLCTT",
        "params": {"reportType": "ALL"},
        "label": "Lưu chuyển tiền tệ",
    },
}

FIN_TTL = 12 * 3600


def _extract_name_map(obj) -> dict[str, str]:
    names: dict[str, str] = {}

    def walk(x):
        if isinstance(x, dict):
            code = str(x.get("code", "")).strip()
            name = x.get("name")
            if code and name:
                names.setdefault(code, " ".join(str(name).split()))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for item in x:
                walk(item)

    walk(obj)
    return names


def _flatten_periods(obj) -> list[dict]:
    out: list[dict] = []
    if isinstance(obj, dict):
        if "year" in obj and ("quater" in obj or "quarter" in obj) and "data" in obj:
            out.append(obj)
        else:
            for v in obj.values():
                out.extend(_flatten_periods(v))
    elif isinstance(obj, list):
        for item in obj:
            out.extend(_flatten_periods(item))
    return out


def _fetch_raw(symbol: str, code: str, type_time: str = "QUY", want: int = 8, max_pages: int = 3):
    cfg = CONFIG[code]
    periods: list[dict] = []
    name_map: dict[str, str] = {}
    seen: set[tuple] = set()
    for page in range(1, max_pages + 1):
        params = {
            "symbol": symbol.upper(),
            "pageIndex": page,
            "pageSize": 20,
            "TypeTime": type_time,
            **cfg["params"],
        }
        payload = get_json(cfg["url"], params)
        if not payload.get("isSuccess"):
            break
        val = payload.get("value") or {}
        if not name_map and "templace" in val:
            name_map = _extract_name_map(val["templace"])
        batch = _flatten_periods(val.get("data") or [])
        if not batch:
            break
        periods.extend(batch)
        seen.update((p.get("year"), p.get("quater", p.get("quarter"))) for p in batch)
        # CafeF trả 5 kỳ/trang với báo cáo năm, 10 kỳ/trang với báo cáo quý.
        if len(seen) >= want:
            break
    return periods, name_map


def _report(symbol: str, code: str, count: int, type_time: str = "QUY"):
    periods, name_map = _fetch_raw(symbol, code, type_time, count, 3 if type_time == "NAM" else 2)

    # CafeF tách mỗi kỳ thành nhiều section (tài sản / nguồn vốn) → phải merge theo kỳ.
    merged: dict[tuple, dict] = {}
    for p in periods:
        y = int(p.get("year") or 0)
        q = int(p.get("quater", p.get("quarter")) or 0)
        label = str(p.get("time") or (f"Q{q}/{y}" if q else str(y)))
        entry = merged.setdefault((y, q, label), {"y": y, "q": q, "label": label, "items": {}})
        for item in p.get("data") or []:
            if not isinstance(item, dict) or not item.get("code"):
                continue
            c = str(item["code"])
            raw = item.get("value")
            if raw in (-1, None, "-", ""):
                entry["items"].setdefault(c, None)
                continue
            f = safe_float(raw)
            value = round(f / 1e9, 3) if f is not None else None
            prev = entry["items"].get(c)
            if value is not None or prev is None:
                entry["items"][c] = value
            if c not in name_map and item.get("name"):
                name_map[c] = " ".join(str(item["name"]).split())

    picked = sorted(merged.values(), key=lambda e: (e["y"], e["q"]))[-count:]
    labels = [e["label"] for e in picked]

    rows: dict[str, dict] = {}
    for idx, entry in enumerate(picked):
        for c, value in entry["items"].items():
            rec = rows.setdefault(
                c,
                {"code": c, "name": name_map.get(c) or c, "values": [None] * len(picked)},
            )
            rec["values"][idx] = value

    ordered = [r for r in rows.values() if any(v is not None for v in r["values"])]
    return {"label": CONFIG[code]["label"], "periods": labels, "rows": ordered}, periods


PERIOD_COUNT = {"QUY": 8, "NAM": 10}


def statements(symbol: str, period_type: str = "QUY", count: int | None = None, ttl: int = FIN_TTL):
    """period_type = QUY (8 quý gần nhất) hoặc NAM (10 năm gần nhất)."""
    symbol = symbol.upper()
    period_type = "NAM" if str(period_type).upper().startswith("N") else "QUY"
    count = count or PERIOD_COUNT[period_type]

    def fetch():
        out = {"symbol": symbol, "periodType": period_type, "count": count, "reports": {}}
        errors = []
        with ThreadPoolExecutor(max_workers=3) as ex:
            futures = {code: ex.submit(_report, symbol, code, count, period_type) for code in CONFIG}
        for code, fut in futures.items():
            try:
                report, _periods = fut.result()
                report["code"] = code
                out["reports"][code] = report
            except HttpError as exc:
                errors.append(f"{code}: {exc}")
        out["errors"] = errors
        return out

    return cached(f"fin_{symbol}_{period_type}_{count}", ttl, fetch)


# ==================================================================
# sectors
# ==================================================================
"""Chỉ số ngành từ Simplize (đọc __NEXT_DATA__, không cần trình duyệt)."""



BASE = "https://simplize.vn/co-phieu/nganh"
SECTOR_TTL = 1800
_NEXT = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S)


def _page_props(url: str) -> dict:
    html = get_text(url, timeout=25)
    m = _NEXT.search(html)
    if not m:
        raise HttpError("Không tìm thấy dữ liệu nhúng của Simplize")
    data = json.loads(m.group(1))
    return (data.get("props") or {}).get("pageProps") or {}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _row(item: dict) -> dict:
    cap = _num(item.get("marketCap"))
    return {
        "name": item.get("name"),
        "slug": item.get("slug"),
        "parentName": item.get("parentName"),
        "pe": _num(item.get("peRatio")),
        "pb": _num(item.get("pbRatio")),
        "marketCap": cap,
        "cap_bn": round(cap / 1e9, 0) if cap else None,
        "tickers": item.get("totalTicker"),
        "chg1d": _num(item.get("pricePctChg1d")),
        "chg7d": _num(item.get("pricePctChg7d")),
        "chg30d": _num(item.get("pricePctChg30d")),
        "chg_ytd": _num(item.get("pricePctChgYtd")),
        "chg1y": _num(item.get("pricePctChg1y")),
        "chg3y": _num(item.get("pricePctChg3y")),
        "div_yield": _num(item.get("divYieldRatio")),
        "eps_growth": _num(item.get("netIncomeLtmGrowth")),
    }


def overview(ttl: int = SECTOR_TTL):
    def fetch():
        props = _page_props(BASE)
        groups = [_row(g) for g in props.get("parentIndustryGroups") or []]
        summary = props.get("summary") or {}
        cap = _num(summary.get("marketCapVnd"))
        return {
            "groups": groups,
            "summary": {
                "tickers": summary.get("totalTicker"),
                "marketCap": cap,
                "cap_bn": round(cap / 1e9, 0) if cap else None,
                "pe": _num(summary.get("peRatio")),
                "pb": _num(summary.get("pbRatio")),
            },
        }

    return cached("sector_overview", ttl, fetch)


def detail(slug: str, ttl: int = SECTOR_TTL):
    def fetch():
        props = _page_props(f"{BASE}/{slug}")
        rows = [_row(s) for s in props.get("sectorList") or []]
        rows.sort(key=lambda r: r.get("cap_bn") or 0, reverse=True)
        summary = props.get("summary") or {}
        cap = _num(summary.get("marketCapVnd"))
        return {
            "slug": slug,
            "name": summary.get("industryName"),
            "summary": {
                "tickers": summary.get("totalTicker"),
                "cap_bn": round(cap / 1e9, 0) if cap else None,
                "pe": _num(summary.get("peRatio")),
                "pb": _num(summary.get("pbRatio")),
            },
            "industries": rows,
        }

    return cached(f"sector_{slug}", ttl, fetch)


# ==================================================================
# cycle — chu kỳ ngành (tự động)
# ==================================================================
VN_TZ = timezone(timedelta(hours=7))
SSI_URL = "https://iboard-api.ssi.com.vn/statistics/charts/history"
VND_URL = "https://dchart-api.vndirect.com.vn/dchart/history"
CYCLE_TTL = 1800  # 30 phút: trong phiên tự cập nhật giá ngành
HISTORY_FILE = os.path.join(CACHE_DIR, "cycle_history.json")
FUND_FILE = os.path.join(CACHE_DIR, "cycle_fund_history.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

CYCLE_SECTORS = [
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

# Mã bluechip tham khảo để tra cứu sau khi chọn ngành (không phải khuyến nghị mua từng mã).
CYCLE_TICKERS = {
    "tai-chinh": ["VCB", "TCB", "SSI", "VND"],
    "bat-dong-san": ["VHM", "VIC", "NLG", "KDH"],
    "cong-nghe": ["FPT", "CMG", "DGW"],
    "cong-nghiep": ["REE", "GMD", "HAH", "VTP"],
    "hang-hoa-thiet-yeu": ["VNM", "MSN", "SAB"],
    "hang-hoa-khong-thiet-yeu": ["MWG", "PNJ", "VJC", "FRT"],
    "cham-soc-suc-khoe": ["DHG", "IMP", "DBD"],
    "nang-luong": ["GAS", "PLX", "PVD", "BSR"],
    "nguyen-vat-lieu": ["HPG", "HSG", "NKG", "DGC"],
    "tien-ich": ["POW", "NT2", "BWE"],
}

# Tỷ trọng cổ phiếu tối đa theo pha thị trường (phần còn lại là tiền mặt).
CYCLE_EXPOSURE = {"expansion": 80, "recovery": 60, "slowdown": 40, "contraction": 25}

CYCLE_STAGES = {
    "recovery": {
        "label": "Phục hồi",
        "note": "Giá còn yếu nhưng lợi nhuận đã tăng — đầu chu kỳ, định giá thường còn rẻ.",
    },
    "expansion": {
        "label": "Mở rộng",
        "note": "Giá trên MA200 và lợi nhuận tăng — pha tăng trưởng, dòng tiền thường mạnh nhất.",
    },
    "slowdown": {
        "label": "Chậm lại",
        "note": "Giá vẫn trên MA200 nhưng lợi nhuận giảm — thị trường đã phản ánh phần lớn tin tốt.",
    },
    "contraction": {
        "label": "Suy thoái",
        "note": "Giá dưới MA200 và lợi nhuận giảm — pha co lại, chờ tín hiệu đảo chiều.",
    },
    "sideway": {
        "label": "Đi ngang",
        "note": "Lợi nhuận gần như không đổi so cùng kỳ, giá chưa tách hướng.",
    },
    "price_only": {
        "label": "Chỉ theo giá",
        "note": "Thiếu số liệu lợi nhuận để xác định pha cơ bản, chỉ xếp theo xu hướng giá.",
    },
}

CYCLE_QUADRANTS = {
    "leading": "Dẫn dắt",
    "improving": "Cải thiện",
    "weakening": "Suy yếu",
    "lagging": "Tụt lại",
}

CYCLE_SIGNALS = {
    "buy": {"label": "Mua dần", "note": "Pha đầu chu kỳ, RS đang cải thiện — giải ngân từng phần."},
    "hold": {"label": "Nắm giữ", "note": "Xu hướng và lợi nhuận cùng chiều — giữ, không đuổi giá."},
    "trim": {"label": "Chốt lời", "note": "Đà giá hoặc RS đã yếu — hạ một phần tỷ trọng."},
    "avoid": {"label": "Đứng ngoài", "note": "Cả giá và lợi nhuận đều xấu — chờ xác nhận đảo chiều."},
    "watch": {"label": "Theo dõi", "note": "Tín hiệu chưa đủ rõ — chờ thêm 1-2 tuần xác nhận."},
}


def _cyc_rows(payload: dict) -> list[dict]:
    t = payload.get("t") or []
    c = payload.get("c") or payload.get("close") or []
    out = []
    for i, ts in enumerate(t):
        try:
            close = float(c[i])
        except (IndexError, TypeError, ValueError):
            continue
        out.append({"date": datetime.fromtimestamp(int(ts), VN_TZ).strftime("%Y-%m-%d"), "c": close})
    out.sort(key=lambda r: r["date"])
    return out


def _cyc_fetch(code: str, days: int = 900) -> list[dict]:
    now = int(time.time())
    frm = now - int(days * 1.6 * 86400)
    ssi_headers = {
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://iboard.ssi.com.vn/",
        "Origin": "https://iboard.ssi.com.vn",
    }
    rows: list[dict] = []
    try:
        r = requests.get(
            SSI_URL,
            params={"resolution": "1D", "symbol": code, "from": frm, "to": now},
            headers=ssi_headers,
            timeout=25,
        )
        if r.status_code == 200:
            rows = _cyc_rows((r.json() or {}).get("data") or {})
    except (requests.RequestException, ValueError):
        rows = []

    if len(rows) < 30:  # VNDirect dchart cần Referer/Origin, thiếu là 406
        try:
            r = requests.get(
                VND_URL,
                params={"resolution": "D", "symbol": code, "from": frm, "to": now},
                headers={
                    "User-Agent": UA,
                    "Accept": "application/json, text/plain, */*",
                    "Referer": "https://dboard.vndirect.com.vn/",
                    "Origin": "https://dboard.vndirect.com.vn",
                },
                timeout=25,
            )
            if r.status_code == 200:
                rows = _cyc_rows(r.json() or {})
        except (requests.RequestException, ValueError):
            pass

    if not rows:
        raise HttpError(f"Không lấy được chỉ số ngành {code}")
    return rows


def _cyc_bars(code: str, ttl: int = CYCLE_TTL):
    value, meta = cached(f"cyc_{code}", ttl, lambda: _cyc_fetch(code))
    return value, meta


def _cyc_mean(xs: list[float]):
    return sum(xs) / len(xs) if xs else None


def _cyc_ma_streak(closes: list[float]) -> int:
    """Số phiên liên tiếp đóng cửa trên MA200 (dương) hoặc dưới MA200 (âm)."""
    if len(closes) < 203:
        return 0
    streak = 0
    for k in range(0, 6):
        end = len(closes) - k
        ma = _cyc_mean(closes[end - 200 : end])
        if not ma:
            break
        up = closes[end - 1] > ma
        if streak == 0:
            streak = 1 if up else -1
        elif (streak > 0) == up:
            streak += 1 if up else -1
        else:
            break
    return streak


def _cyc_metrics(bars: list[dict], market: list[dict]) -> dict | None:
    closes = [r["c"] for r in bars]
    if len(closes) < 60:
        return None
    last = closes[-1]

    def ret(n: int):
        if len(closes) <= n or not closes[-1 - n]:
            return None
        return (last / closes[-1 - n] - 1) * 100

    ma50 = _cyc_mean(closes[-50:]) if len(closes) >= 50 else None
    ma200 = _cyc_mean(closes[-200:]) if len(closes) >= 200 else None
    ma200_prev = _cyc_mean(closes[-221:-21]) if len(closes) >= 221 else None
    slope = (ma200 / ma200_prev - 1) * 100 if ma200 and ma200_prev else None
    window = closes[-252:]
    hi, lo = max(window), min(window)
    pos = (last - lo) / (hi - lo) * 100 if hi > lo else 50.0
    above = (last / ma200 - 1) * 100 if ma200 else None

    trend = 0
    if ma200:
        trend += 1 if last > ma200 else -1
    if slope is not None:
        trend += 1 if slope > 0 else -1
    if ma50 and ma200:
        trend += 1 if ma50 > ma200 else -1

    rs_ratio = rs_mom = None
    if market:
        bench = {r["date"]: r["c"] for r in market}
        ratio = [r["c"] / bench[r["date"]] for r in bars if bench.get(r["date"])]
        if len(ratio) >= 70:
            base = _cyc_mean(ratio[-63:])
            if base:
                rs_ratio = (ratio[-1] / base - 1) * 100
            if ratio[-22]:
                rs_mom = (ratio[-1] / ratio[-22] - 1) * 100

    streak = _cyc_ma_streak(closes)
    confirm = "up" if streak >= 3 else "down" if streak <= -3 else "mixed"

    return {
        "close": round(last, 2),
        "returns": {k: _cyc_pct(v) for k, v in (("m1", ret(21)), ("m3", ret(63)), ("m6", ret(126)), ("m12", ret(250)))},
        "ma50": round(ma50, 2) if ma50 else None,
        "ma200": round(ma200, 2) if ma200 else None,
        "above_ma200": _cyc_pct(above),
        "slope200": _cyc_pct(slope),
        "high52": round(hi, 2),
        "low52": round(lo, 2),
        "high20": round(max(closes[-20:]), 2),
        "high60": round(max(closes[-60:]), 2),
        "range_pos": round(pos, 1),
        "drawdown": _cyc_pct((last / hi - 1) * 100 if hi else None),
        "rs_ratio": _cyc_pct(rs_ratio),
        "rs_momentum": _cyc_pct(rs_mom),
        "trend": trend,
        "ma_streak": streak,
        "trend_confirm": confirm,
        "spark": [round(x, 2) for x in closes[-60:]],
        "as_of": bars[-1]["date"],
        "bars": len(bars),
    }


def _cyc_pct(v):
    return round(v, 2) if v is not None else None


def _cyc_clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, v))


def _cyc_quadrant(rs_ratio, rs_mom) -> str | None:
    if rs_ratio is None or rs_mom is None:
        return None
    if rs_ratio >= 0:
        return "leading" if rs_mom >= 0 else "weakening"
    return "improving" if rs_mom >= 0 else "lagging"


def _cyc_stage(trend: int, eps) -> str:
    if eps is None:
        return "price_only"
    if abs(eps) <= 5:  # lợi nhuận gần như đi ngang
        return "sideway"
    fund_up = eps > 0
    price_up = trend >= 1
    if fund_up:
        return "expansion" if price_up else "recovery"
    return "slowdown" if price_up else "contraction"


def _cyc_score(m: dict, eps, pe_vs_market) -> int:
    """Điểm 0-100. Trọng số lấy theo IC đo được trên 4 năm chỉ số ngành HOSE.

    IC 63 phiên (tools_cycle_backtest.py): khoảng cách MA200 0,22 · đà 6 tháng 0,22 ·
    độ dốc MA200 0,17 · đà 3 tháng 0,17 · RS 3M 0,17 · vị thế 52 tuần 0,14.
    Cơ bản để nghiêng nhẹ (15%) vì LTM công bố chậm 45-90 ngày.
    """
    rets = m.get("returns") or {}
    dist_v = _cyc_clamp(50 + 1.2 * (m.get("above_ma200") or 0))
    slope_v = _cyc_clamp(50 + 4.0 * (m.get("slope200") or 0))
    pos_v = _cyc_clamp(m.get("range_pos") if m.get("range_pos") is not None else 50)
    trend_v = 0.45 * dist_v + 0.25 * slope_v + 0.30 * pos_v

    mom_v = 0.6 * _cyc_clamp(50 + 1.0 * (rets.get("m6") or 0)) + 0.4 * _cyc_clamp(50 + 1.5 * (rets.get("m3") or 0))
    rs_v = _cyc_clamp(50 + 1.5 * (m.get("rs_ratio") or 0))

    if eps is None:
        return int(round(_cyc_clamp(0.45 * trend_v + 0.30 * mom_v + 0.25 * rs_v)))

    eps_v = _cyc_clamp(50 + _cyc_clamp(eps, -100, 100) / 2)
    pe_v = 50.0 if pe_vs_market is None else _cyc_clamp(50 - 25 * (pe_vs_market - 1))
    fund_v = 0.7 * eps_v + 0.3 * pe_v
    return int(round(_cyc_clamp(0.40 * trend_v + 0.25 * mom_v + 0.20 * rs_v + 0.15 * fund_v)))


def _cyc_signal(stage: str, m: dict, quadrant: str | None) -> str:
    """Hành động gợi ý. Không phải lệnh mua/bán tự động, chỉ là khung phân bổ."""
    rs = m.get("rs_ratio")
    rs_ok = rs is None or rs > -5
    confirm = m.get("trend_confirm")
    pos = m.get("range_pos") or 50
    if stage == "recovery":
        # VN: giá dưới MA200 mà đang rơi (chưa xác nhận 3 phiên) thì chưa mua sớm
        if confirm == "down":
            return "watch"
        return "buy" if quadrant in ("improving", "leading") or (rs or 0) > 0 else "watch"
    if stage == "expansion":
        if pos >= 92 and (m.get("rs_momentum") or 0) < 0:
            return "trim"
        return "hold" if confirm != "down" else "watch"
    if stage == "slowdown":
        if (m.get("rs_momentum") or 0) < 0 or quadrant == "weakening":
            return "trim"
        return "hold"
    if stage == "contraction":
        return "watch" if confirm == "up" and rs_ok else "avoid"
    if stage == "sideway":
        if confirm == "up" and (m.get("rs_momentum") or 0) > 0:
            return "buy"
        return "watch"
    # price_only
    if confirm == "up" and rs_ok:
        return "hold"
    return "avoid" if confirm == "down" else "watch"


def _cyc_num(v) -> str:
    """Số kiểu Việt Nam: 1.659,55 (dấu chấm ngăn nghìn, dấu phẩy thập phân)."""
    if v is None:
        return "–"
    s = f"{v:,.2f}".rstrip("0").rstrip(".")
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _cyc_signed(v, unit: str = "%") -> str:
    return "–" if v is None else f"{v:+.1f}{unit}".replace(".", ",")


def _cyc_plan(rows: list[dict], market_phase: str, market_label: str, index_info: dict) -> dict:
    """Danh sách ngành nên mua: thứ tự, tỷ trọng, điểm vào, điểm cắt, ngành chờ kích hoạt.

    Quy tắc lấy từ backtest (tools_cycle_backtest.py): giữ 3 ngành điểm cao nhất 63 phiên
    cho IC tốt nhất, nhưng chỉ giải ngân ngành có tín hiệu Mua dần (pha Phục hồi/Mở rộng +
    RS cải thiện + đã xác nhận 3 phiên). Tổng tỷ trọng cổ phiếu theo pha thị trường.
    """
    exposure = CYCLE_EXPOSURE.get(market_phase, 40)
    index_above = (index_info.get("above_ma200") or 0) > 0
    gate = []
    if market_phase != "expansion" and not index_above:
        if exposure > 40:
            exposure = 40
        gate.append(f"VN-Index còn dưới MA200 nên hạ tỷ trọng cổ phiếu xuống {exposure}%.")

    scores = sorted(r["score"] for r in rows)
    median = scores[len(scores) // 2] if scores else 0

    buys = [r for r in rows if r["signal"] == "buy"][:3]
    weights = []
    if buys:
        raw = [max(r["score"] - 45, 5) for r in buys]
        total = sum(raw) or 1
        weights = [max(5, int(round(exposure * x / total / 5.0)) * 5) for x in raw]
        weights[0] = max(5, min(40, weights[0] + exposure - sum(weights)))
        weights = [min(40, w) for w in weights]

    picks = []
    for i, r in enumerate(buys):
        close, ma200 = r.get("close"), r.get("ma200")
        if close and ma200 and close > ma200:
            entry = (
                f"Giải ngân 1/2 ngay quanh {_cyc_num(close)}, "
                f"1/2 khi vượt {_cyc_num(r.get('high20'))} (đỉnh 20 phiên)"
            )
            stop_price = ma200 * 0.97
        else:
            entry = (
                f"Chờ đóng cửa trên {_cyc_num(ma200)} (mức trung bình 200 phiên) 3 phiên mới mua 1/2, "
                f"phần còn lại khi ngành bắt đầu mạnh hơn thị trường"
            )
            stop_price = (close or ma200 or 0) * 0.93
        picks.append(
            {
                "slug": r["slug"],
                "name": r["name"],
                "index": r["index"],
                "score": r["score"],
                "stage_label": r["stage_label"],
                "signal_label": r["signal_label"],
                "weight": weights[i] if i < len(weights) else 0,
                "close": close,
                "ma200": ma200,
                "high20": r.get("high20"),
                "rs_ratio": r.get("rs_ratio"),
                "eps_growth": r.get("eps_growth"),
                "pe": r.get("pe"),
                "confidence": (r.get("confidence") or {}).get("level"),
                "tickers": CYCLE_TICKERS.get(r["slug"], []),
                "entry": entry,
                "stop": f"Cắt nếu đóng cửa dưới {_cyc_num(stop_price)} 3 phiên",
                "why": (
                    f"Điểm {r['score']}/100 · {r['stage_label']} · "
                    f"mạnh hơn thị trường 3 tháng {_cyc_signed(r.get('rs_ratio'))} · "
                    f"lợi nhuận 4 quý {_cyc_signed(r.get('eps_growth'))}"
                ),
            }
        )

    buy_slugs = {r["slug"] for r in buys}
    wait = []
    for r in rows:
        if len(wait) >= 3:
            break
        if r["slug"] in buy_slugs or r["score"] < median:
            continue
        if r["stage"] not in ("recovery", "expansion") or r["signal"] not in ("watch", "hold"):
            continue
        close, ma200, high20 = r.get("close"), r.get("ma200"), r.get("high20")
        if close and ma200 and close > ma200:
            trigger = f"vượt {_cyc_num(high20)} (đỉnh 20 phiên)"
        else:
            trigger = f"đóng cửa trên {_cyc_num(ma200)} (mức trung bình 200 phiên) 3 phiên"
        wait.append(
            {
                "slug": r["slug"],
                "name": r["name"],
                "index": r["index"],
                "score": r["score"],
                "weight": 0,
                "stage_label": r["stage_label"],
                "signal_label": r["signal_label"],
                "trigger": trigger,
                "tickers": CYCLE_TICKERS.get(r["slug"], []),
                "why": (
                    f"Điểm {r['score']}/100 · {r['stage_label']} · "
                    f"mạnh hơn thị trường 3 tháng {_cyc_signed(r.get('rs_ratio'))}"
                ),
            }
        )

    # Không có ngành mua ngay → chia sẵn tỷ trọng dự phòng cho danh sách chờ kích hoạt
    if not picks and wait:
        each = max(5, int(round(exposure / len(wait) / 5.0)) * 5)
        for w in wait:
            w["weight"] = min(each, exposure)

    avoid = [
        {
            "name": r["name"],
            "index": r["index"],
            "signal": r["signal"],
            "signal_label": r["signal_label"],
            "why": (
                f"{r['stage_label']} · mạnh hơn thị trường 3 tháng {_cyc_signed(r.get('rs_ratio'))} · "
                f"giá so mức trung bình 200 phiên {_cyc_signed(r.get('above_ma200'))}"
            ),
        }
        for r in rows
        if r["signal"] in ("trim", "avoid")
    ]

    if picks:
        stance = (
            f"Giải ngân {sum(p['weight'] for p in picks)}% vốn vào {len(picks)} ngành bên dưới, "
            f"giữ {100 - sum(p['weight'] for p in picks)}% tiền mặt, chia 2 lần và không mua đuổi khi trần."
        )
    elif wait:
        stance = (
            f"Chưa ngành nào đủ điều kiện mua ngay — để 100% tiền mặt, canh {wait[0]['name']} "
            f"kích hoạt (tối đa {exposure}% vốn khi vào)."
        )
    else:
        stance = "Không ngành nào đủ điều kiện — đứng ngoài, chờ tín hiệu mới."

    top_pick = None
    if picks:
        top_pick = {
            "name": picks[0]["name"],
            "index": picks[0]["index"],
            "weight": picks[0]["weight"],
            "action": picks[0]["entry"],
            "why": picks[0]["why"],
        }
    elif wait:
        top_pick = {
            "name": wait[0]["name"],
            "index": wait[0]["index"],
            "weight": wait[0]["weight"],
            "action": f"Mua {wait[0]['weight']}% khi {wait[0]['trigger']}",
            "why": wait[0]["why"],
        }

    return {
        "top_pick": top_pick,
        "stance": stance,
        "exposure_pct": exposure,
        "cash_pct": 100 - exposure,
        "market_phase": market_phase,
        "market_phase_label": market_label,
        "buy": picks,
        "wait": wait,
        "avoid": avoid,
        "gate": gate,
        "rules": [
            "Chỉ mua ngành có tín hiệu Mua dần: giai đoạn Phục hồi/Mở rộng, đang mạnh hơn thị trường, "
            "đã xác nhận 3 phiên.",
            "Tối đa 3 ngành, tỷ trọng theo điểm, trần 40%/ngành, giữ tối thiểu 20% tiền mặt.",
            "Cắt khi đóng cửa dưới ngưỡng 3 phiên; hiệu lực tốt nhất ở khung 1 quý, không phải lướt sóng.",
        ],
    }


def cycle_plan_text(data: dict) -> str:
    """Bản in gọn cho Colab/terminal: hôm nay nên mua ngành nào, tỷ trọng bao nhiêu."""
    plan = data.get("plan") or {}
    out = [
        "=" * 62,
        f" NÊN MUA NGÀNH NÀO — dữ liệu tới {data.get('as_of', '–')}",
        "=" * 62,
        f"Pha thị trường: {plan.get('market_phase_label', '–')} · "
        f"cổ phiếu {plan.get('exposure_pct', '–')}% / tiền mặt {plan.get('cash_pct', '–')}%",
        str(plan.get("stance") or ""),
    ]
    for line in plan.get("gate") or []:
        out.append("· " + line)
    top = plan.get("top_pick")
    if top:
        out.append(f"Ưu tiên số 1: {top['name']} ({top['index']}) — {top['action']}")

    buys = plan.get("buy") or []
    out.append("")
    out.append("MUA NGAY (theo thứ tự ưu tiên):" if buys else "MUA NGAY: chưa có ngành nào đủ điều kiện.")
    for i, b in enumerate(buys, 1):
        out.append(f"  {i}. {b['name']} ({b['index']}) — {b['weight']}% vốn cổ phiếu · {b['why']}")
        out.append(f"     Vào: {b['entry']}")
        out.append(f"     Cắt: {b['stop']}")
        out.append("     Mã tham khảo: " + (", ".join(b.get("tickers") or []) or "–"))

    wait = plan.get("wait") or []
    if wait:
        out.append("")
        out.append("CHỜ KÍCH HOẠT (chưa mua, canh giá):")
        for w in wait:
            out.append(
                f"  · {w['name']} ({w['index']}) — {w.get('weight') or 0}% khi kích hoạt · "
                f"{w['why']} → mua khi {w['trigger']}"
            )

    avoid = plan.get("avoid") or []
    if avoid:
        out.append("")
        out.append("TRÁNH / CHỐT LỜI:")
        for a in avoid:
            out.append(f"  · {a['name']} — {a['signal_label']} ({a['why']})")

    out.append("")
    out.append("Lưu ý: " + " ".join(data.get("caveats") or []))
    return "\n".join(out)


def _cyc_confidence(m: dict, fund: dict) -> dict:
    """Độ tin cậy: chỉ số ngành HOSE có ít mã, dữ liệu ngắn hay thiếu LNST thì tín hiệu nhiễu hơn."""
    score = 0
    score += 2 if (m.get("bars") or 0) >= 600 else 1 if (m.get("bars") or 0) >= 300 else 0
    score += 2 if (fund.get("cap_bn") or 0) >= 300_000 else 1 if (fund.get("cap_bn") or 0) >= 80_000 else 0
    score += 2 if fund.get("eps_growth") is not None else 0
    level = "cao" if score >= 5 else "vừa" if score >= 3 else "thấp"
    reasons = []
    if (m.get("bars") or 0) < 300:
        reasons.append("chưa đủ 300 phiên")
    if (fund.get("cap_bn") or 0) < 80_000:
        reasons.append("vốn hóa nhóm nhỏ, dễ nhiễu")
    if fund.get("eps_growth") is None:
        reasons.append("thiếu LNST LTM")
    return {"level": level, "reasons": reasons}


def _cyc_market() -> list[dict]:
    """Giá VN-Index để tính sức mạnh tương đối."""
    rows, _ = bars("VNINDEX", 800, True)
    return rows


def _cyc_fund_map() -> tuple[dict, float | None]:
    """P/E và tăng trưởng LNST LTM của từng nhóm ngành, kèm P/E trung bình thị trường (Simplize)."""
    data, _ = overview()
    groups = {g.get("slug"): g for g in data.get("groups") or [] if g.get("slug")}
    market_pe = (data.get("summary") or {}).get("pe")
    return groups, market_pe


def _cyc_history(scores: dict[str, int]) -> dict[str, list]:
    """Lưu điểm mỗi ngày để thấy điểm chu kỳ đang lên hay xuống. Lỗi ghi đĩa thì bỏ qua."""
    today = datetime.now(VN_TZ).strftime("%Y-%m-%d")
    data: dict = {}
    try:
        with open(HISTORY_FILE, encoding="utf-8") as f:
            data = json.load(f) or {}
    except (OSError, ValueError):
        data = {}
    data[today] = scores
    if len(data) > 400:
        for key in sorted(data)[:-400]:
            data.pop(key, None)
    try:
        os.makedirs(os.path.dirname(HISTORY_FILE), exist_ok=True)
        tmp = HISTORY_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, HISTORY_FILE)
    except OSError:
        pass
    return data


def _cyc_fund_history(snapshot: dict) -> dict:
    """Lưu EPS LTM growth + P/E mỗi ngày; dùng để tính gia tốc lợi nhuận (báo cáo quý công bố chậm)."""
    today = datetime.now(VN_TZ).strftime("%Y-%m-%d")
    data: dict = {}
    try:
        with open(FUND_FILE, encoding="utf-8") as f:
            data = json.load(f) or {}
    except (OSError, ValueError):
        data = {}
    data[today] = snapshot
    if len(data) > 400:
        for key in sorted(data)[:-400]:
            data.pop(key, None)
    try:
        os.makedirs(os.path.dirname(FUND_FILE), exist_ok=True)
        tmp = FUND_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, FUND_FILE)
    except OSError:
        pass
    return data


def _cyc_fund_change(fund_history: dict, slug: str, field: str = "eps") -> float | None:
    """Chênh lệch giá trị so với lần chụp cũ nhất trong ~30 ngày gần nhất."""
    days = [d for d in sorted(fund_history) if (fund_history[d] or {}).get(slug, {}).get(field) is not None]
    if len(days) < 2:
        return None
    latest = fund_history[days[-1]][slug][field]
    cutoff = (datetime.strptime(days[-1], "%Y-%m-%d") - timedelta(days=30)).strftime("%Y-%m-%d")
    older = [d for d in days[:-1] if d <= cutoff] or days[:-1]
    base = fund_history[older[0]][slug][field]
    return latest - base if latest is not None and base is not None else None


def _cyc_trend_points(history: dict, slug: str) -> dict:
    """Điểm hiện tại so với lần chụp gần nhất trước đó (thường là hôm qua) và 5 phiên trước."""
    days = [d for d in sorted(history) if slug in (history[d] or {})]
    points = [(d, history[d][slug]) for d in days][-21:]
    if not points:
        return {"score_chg": None, "history": []}
    latest = points[-1][1]
    prev = points[-2][1] if len(points) > 1 else None
    prev5 = points[-6][1] if len(points) > 5 else None
    return {
        "score_chg": latest - prev if prev is not None else None,
        "score_chg5": latest - prev5 if prev5 is not None else None,
        "history": [[d, v] for d, v in points],
    }


def cycle_overview(ttl: int = CYCLE_TTL):
    """Trả (value, meta): pha chu kỳ + điểm + RS + tín hiệu cho từng ngành, kèm tổng quan thị trường."""

    def fetch():
        try:
            market = _cyc_market()
        except HttpError:
            market = []

        try:
            sector_meta, market_pe = _cyc_fund_map()
        except HttpError:
            sector_meta, market_pe = {}, None

        rows = []
        failures = []
        for item in CYCLE_SECTORS:
            try:
                bars, _ = _cyc_bars(item["index"])
            except HttpError as exc:
                failures.append({"slug": item["slug"], "index": item["index"], "error": str(exc)})
                continue
            m = _cyc_metrics(bars, market)
            if not m:
                failures.append({"slug": item["slug"], "index": item["index"], "error": "thiếu dữ liệu giá"})
                continue
            fund = sector_meta.get(item["slug"]) or {}
            eps = fund.get("eps_growth")
            pe = fund.get("pe")
            pe_vs_market = (pe / market_pe) if pe and market_pe else None
            stage = _cyc_stage(m["trend"], eps)
            quadrant = _cyc_quadrant(m["rs_ratio"], m["rs_momentum"])
            signal = _cyc_signal(stage, m, quadrant)
            rows.append(
                {
                    "slug": item["slug"],
                    "name": item["name"],
                    "index": item["index"],
                    **m,
                    "stage": stage,
                    "stage_label": CYCLE_STAGES[stage]["label"],
                    "stage_note": CYCLE_STAGES[stage]["note"],
                    "quadrant": quadrant,
                    "quadrant_label": CYCLE_QUADRANTS.get(quadrant or "", None),
                    "signal": signal,
                    "signal_label": CYCLE_SIGNALS[signal]["label"],
                    "signal_note": CYCLE_SIGNALS[signal]["note"],
                    "score": _cyc_score(m, eps, pe_vs_market),
                    "confidence": _cyc_confidence(m, fund),
                    "eps_growth": _cyc_pct(eps),
                    "pe": _cyc_pct(pe),
                    "pe_vs_market": round(pe_vs_market, 2) if pe_vs_market else None,
                    "market_cap_bn": fund.get("cap_bn"),
                }
            )

        if not rows:
            raise HttpError("Không lấy được chỉ số ngành nào")

        rows.sort(key=lambda r: r["score"], reverse=True)

        fund_snapshot = {
            r["slug"]: {"eps": r["eps_growth"], "pe": r["pe"]} for r in rows
        }
        fund_history = _cyc_fund_history(fund_snapshot)
        for r in rows:
            r["eps_chg"] = _cyc_pct(_cyc_fund_change(fund_history, r["slug"], "eps"))
            r["pe_chg"] = _cyc_pct(_cyc_fund_change(fund_history, r["slug"], "pe"))

        history = _cyc_history({r["slug"]: r["score"] for r in rows})
        for r in rows:
            r.update(_cyc_trend_points(history, r["slug"]))

        counts = {k: 0 for k in CYCLE_STAGES}
        for r in rows:
            counts[r["stage"]] = counts.get(r["stage"], 0) + 1
        up = counts["expansion"] + counts["recovery"]
        down = counts["slowdown"] + counts["contraction"]
        earn = sum(1 for r in rows if (r["eps_growth"] or 0) > 0)
        earn_share = round(earn / len(rows) * 100)
        above = [r for r in rows if (r["above_ma200"] or 0) > 0]
        breadth = round(len(above) / len(rows) * 100)

        # VN-Index: xu hướng chỉ số chung, dùng để phân biệt "phục hồi thật" với "hồi kỹ thuật"
        index_info = {}
        if market:
            im = _cyc_metrics(market, [])
            if im:
                index_info = {
                    "close": im["close"],
                    "above_ma200": im["above_ma200"],
                    "returns": im["returns"],
                    "trend_confirm": im["trend_confirm"],
                    "as_of": im["as_of"],
                }

        # Pha cả thị trường = độ rộng (bao nhiêu ngành trên MA200) × chiều lợi nhuận × VN-Index
        index_up = (index_info.get("above_ma200") or 0) > 0
        if breadth >= 60:
            main_stage = "expansion" if up >= down else "slowdown"
        elif breadth >= 30:
            main_stage = "recovery" if earn_share >= 50 else "slowdown"
        else:
            main_stage = "recovery" if earn_share >= 50 and index_up else "contraction" if not index_up else "slowdown"
        if main_stage == "contraction" and earn_share >= 50:
            stage_note = (
                "Giá còn dưới MA200 nhưng lợi nhuận LTM vẫn tăng — thị trường đang chiết khấu; "
                "chờ VN-Index vượt MA200 để xác nhận đáy."
            )
        elif main_stage == "recovery" and not index_up:
            stage_note = "Lợi nhuận đã cải thiện nhưng VN-Index còn dưới MA200 — phục hồi chưa được xác nhận."
        else:
            stage_note = CYCLE_STAGES[main_stage]["note"]
        market_note = (
            f"{len(above)}/{len(rows)} ngành trên MA200, {earn}/{len(rows)} ngành có lợi nhuận LTM tăng"
            + (f", VN-Index {'trên' if index_up else 'dưới'} MA200" if index_info else "")
            + ". "
            + stage_note
        )
        leaders = [{"slug": r["slug"], "name": r["name"], "score": r["score"]} for r in rows[:3]]
        laggards = [{"slug": r["slug"], "name": r["name"], "score": r["score"]} for r in rows[-3:]]
        buys = [r["name"] for r in rows if r["signal"] == "buy"]
        trims = [r["name"] for r in rows if r["signal"] in ("trim", "avoid")]

        as_of = max(r["as_of"] for r in rows)
        return {
            "as_of": as_of,
            "ttl_min": ttl // 60,
            "method": (
                "Giá chỉ số từng ngành trên HOSE: so với mức trung bình 200 phiên, hướng đi của mức "
                "trung bình đó, đà tăng 3 và 6 tháng, sức mạnh so với VN-Index, vị thế trong khoảng 52 tuần; "
                "kết hợp tăng trưởng lợi nhuận 4 quý gần nhất và giá/lợi nhuận so với mặt bằng thị trường "
                "(Simplize). Trọng số các chỉ tiêu lấy từ kết quả thử lại trên 4 năm dữ liệu."
            ),
            "caveats": [
                "Lợi nhuận 4 quý lấy từ báo cáo quý, công bố chậm 45-90 ngày — không phải số realtime.",
                "Chỉ số ngành HOSE gồm ít mã, không tính cổ tức; biên độ ±7% và thanh toán T+2,5 làm "
                "tín hiệu ngắn hạn dễ nhiễu.",
                "Hiệu quả rõ nhất khi nhìn theo quý: trong 4 năm thử, nhóm 3 ngành điểm cao nhất thường "
                "hơn mức trung bình khoảng 3-4% mỗi quý — dùng để chia tỷ trọng ngành, không phải điểm "
                "mua từng cổ phiếu.",
            ],
            "plan": _cyc_plan(
                rows, main_stage, CYCLE_STAGES[main_stage]["label"], index_info
            ),
            "market": {
                "phase": main_stage,
                "phase_label": CYCLE_STAGES[main_stage]["label"],
                "note": market_note,
                "counts": counts,
                "breadth_above_ma200": breadth,
                "earnings_positive_share": earn_share,
                "median_score": sorted(r["score"] for r in rows)[len(rows) // 2],
                "leaders": leaders,
                "laggards": laggards,
                "buy_list": buys,
                "reduce_list": trims,
                "vnindex": index_info,
            },
            "sectors": rows,
            "failures": failures,
        }

    return cached("cycle_overview", ttl, fetch)

# ==================================================================
# macro
# ==================================================================
"""Vĩ mô độ trễ thấp: bộ chỉ tiêu tổng hợp (SBV/GSO/HSX...) + tỷ giá Vietcombank."""



VN_TZ = timezone(timedelta(hours=7))
MACRO_URL = "https://laisuattietkiem.vn/data/macro/latest.json"
VCB_URL = "https://portal.vietcombank.com.vn/Usercontrols/TVPortal.TyGia/pXML.aspx"
MACRO_TTL = 1800
FX_TTL = 900
MACRO_SERIES_URL = "https://laisuattietkiem.vn/data/macro/series.json"
IMF_CPI_URL = "https://api.db.nomics.world/v22/series/IMF/IFS/M.VN.PCPI_IX?observations=1"
TTL_ANNUAL = 86400

GROUP_VI = {
    "monetary": "Tiền tệ & Ngân hàng",
    "exchange": "Tiền tệ & Ngân hàng",
    "price": "Giá cả",
    "inflation": "Giá cả",
    "real economy": "Kinh tế thực",
    "production": "Kinh tế thực",
    "trade": "Thương mại",
    "investment": "Đầu tư",
    "growth": "Tăng trưởng",
    "labor": "Lao động",
    "foreign": "Vốn ngoại",
    "external": "Vốn ngoại",
    "capital": "Thị trường vốn",
}

GROUP_ORDER = [
    "Tiền tệ & Ngân hàng",
    "Giá cả",
    "Kinh tế thực",
    "Thương mại",
    "Đầu tư",
    "Vốn ngoại",
    "Thị trường vốn",
    "Tăng trưởng",
    "Lao động",
]


def _group_vi(raw: str) -> str:
    low = (raw or "").lower()
    for key, label in GROUP_VI.items():
        if key in low:
            return label
    return raw or "Khác"


def _month_end(year: int, month: int) -> date:
    nxt = date(year + (1 if month == 12 else 0), 1 if month == 12 else month + 1, 1)
    return nxt - timedelta(days=1)


def _period_date(period: str) -> date | None:
    """Chuyển '2026-12-03', '2026-11', '2026-11-YTD', '2026-Q3', '2026-11-16/2026-11-20' thành ngày cuối kỳ."""
    if not period:
        return None
    p = str(period).strip()
    if "/" in p:
        found = [d for d in (_period_date(x) for x in p.split("/") if x.strip()) if d]
        return max(found) if found else None
    p = re.sub(r"-?YTD$", "", p.upper()).strip(" -")
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p):
            return date.fromisoformat(p)
        m = re.fullmatch(r"(\d{4})-?Q(\d)", p)
        if m:
            return _month_end(int(m.group(1)), int(m.group(2)) * 3)
        m = re.fullmatch(r"(\d{4})-(\d{1,2})", p)
        if m:
            return _month_end(int(m.group(1)), int(m.group(2)))
        m = re.fullmatch(r"(\d{4})", p)
        if m:
            return date(int(m.group(1)), 12, 31)
    except (ValueError, TypeError):
        return None
    return None


def _lag(period: str, collected: str) -> int | None:
    p = _period_date(period)
    if not p:
        return None
    try:
        c = datetime.fromisoformat(str(collected).replace("Z", "+00:00")).date()
    except (ValueError, TypeError):
        c = datetime.now(VN_TZ).date()
    return max((c - p).days, 0)


def snapshot(ttl: int = MACRO_TTL):
    def fetch():
        payload = get_json(MACRO_URL, timeout=25)
        items = []
        for it in payload.get("indicators") or []:
            period = it.get("period")
            collected = it.get("collectedAt")
            items.append(
                {
                    "id": it.get("indicatorId"),
                    "name": it.get("indicatorName"),
                    "group": _group_vi(it.get("group") or ""),
                    "group_raw": it.get("group"),
                    "subgroup": it.get("subgroup"),
                    "unit": it.get("unit"),
                    "frequency": it.get("frequency"),
                    "period": period,
                    "value": safe_float(it.get("value")),
                    "valueText": it.get("valueText"),
                    "source": it.get("sourceName"),
                    "sourceCode": it.get("sourceCode"),
                    "sourceUrl": it.get("sourceUrl"),
                    "collectedAt": collected,
                    "status": it.get("status"),
                    "lagDays": _lag(period, collected),
                    "notes": it.get("notes") or [],
                }
            )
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
            "indicators": items,
            "health": payload.get("sourceHealth") or [],
        }

    return cached("macro_snapshot", ttl, fetch)


def fx_rates(ttl: int = FX_TTL):
    def fetch():
        text = get_text(VCB_URL, timeout=20)
        root = ET.fromstring(text.strip())
        stamp = (root.findtext("DateTime") or "").strip()
        rows = []
        for ex in root.findall("Exrate"):
            rows.append(
                {
                    "code": (ex.get("CurrencyCode") or "").strip(),
                    "name": (ex.get("CurrencyName") or "").strip(),
                    "buy": safe_float(ex.get("Buy")),
                    "transfer": safe_float(ex.get("Transfer")),
                    "sell": safe_float(ex.get("Sell")),
                }
            )
        return {"updated": stamp, "rates": rows}

    return cached("fx_vcb", ttl, fetch)


def macro_series(ttl: int = MACRO_TTL):
    """Chuỗi gốc để dự báo: CPI bình quân lũy kế theo tháng, tỷ giá trung tâm theo ngày."""

    def fetch():
        payload = get_json(MACRO_SERIES_URL, timeout=40)
        out: dict[str, list] = {}
        for it in payload.get("indicators") or []:
            p = _period_date(it.get("period"))
            v = safe_float(it.get("value"))
            if p is None or v is None:
                continue
            out.setdefault(it.get("indicatorId"), []).append(
                {"period": it.get("period"), "date": p.isoformat(), "value": v}
            )
        for rows in out.values():
            rows.sort(key=lambda r: r["date"])
        return {"updatedAt": payload.get("updatedAt"), "series": out}

    return cached("macro_series", ttl, fetch)


def imf_cpi(ttl: int = TTL_ANNUAL):
    """CPI Việt Nam theo tháng (IMF IFS) — chỉ dùng để tính mùa vụ tháng 12."""

    def fetch():
        payload = get_json(IMF_CPI_URL, timeout=30)
        docs = (payload.get("series") or {}).get("docs") or []
        if not docs:
            return {"periods": [], "values": []}
        return {"periods": docs[0].get("period") or [], "values": docs[0].get("value") or []}

    return cached("imf_cpi", ttl, fetch)


def _pstdev(xs: list[float]) -> float | None:
    if len(xs) < 2:
        return None
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))


def _vnum(n: float, dec: int = 0) -> str:
    """Số kiểu Việt Nam: 1.234,5"""
    s = f"{n:,.{dec}f}"
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def cpi_december_stats(ttl: int = TTL_ANNUAL):
    """Tháng 12 CPI thường tăng thêm bao nhiêu %, và cách dự báo này lệch bao nhiêu điểm %."""

    def fetch():
        data, _ = imf_cpi()
        idx = {p: v for p, v in zip(data.get("periods") or [], data.get("values") or []) if v is not None}
        dec = {}
        for p in idx:
            prev = p[:5] + "11"
            if p.endswith("-12") and prev in idx and idx[prev]:
                dec[int(p[:4])] = (idx[p] / idx[prev] - 1) * 100
        years = sorted(dec)
        if len(years) < 10:
            raise ValueError("Thiếu lịch sử CPI tháng")
        mean_dec = sum(dec[y] for y in years[-10:]) / 10
        errs = []
        for y in range(2010, years[-1] + 1):
            a, b = f"{y}-11", f"{y}-12"
            if not all(k in idx for k in (a, b, f"{y-1}-11", f"{y-1}-12")):
                continue
            prior = [dec[k] for k in years if k < y][-10:]
            if len(prior) < 5:
                continue
            m = sum(prior) / len(prior)
            fc = ((idx[a] / idx[f"{y-1}-11"]) * (1 + m / 100) - 1) * 100
            act = (idx[b] / idx[f"{y-1}-12"] - 1) * 100
            errs.append(fc - act)
        if not errs:
            raise ValueError("Không thử được CPI tháng 12")
        return {
            "dec_mom": round(mean_dec, 3),
            "mae": round(sum(abs(e) for e in errs) / len(errs), 2),
            "n": len(errs),
            "last_year": int(years[-1]),
        }

    return cached("cpi_dec_stats", ttl, fetch)


def build_forecast(by_id: dict, series: dict) -> dict:
    """Dự báo ngắn hạn chỉ từ số đã công bố, mỗi dòng kèm sai số đã đo trên dữ liệu thật."""
    today = datetime.now(VN_TZ).date()
    rows, cal = [], []

    cpi = by_id.get("nso_cpi_month_yoy") or {}
    c, cp = cpi.get("value"), str(cpi.get("period") or "")
    dec_point = None
    if c is not None and len(cp) >= 7:
        try:
            st, _ = cpi_december_stats()
        except Exception:
            st = {}
        m, mae = st.get("dec_mom"), st.get("mae")
        if m is not None:
            dec_point = ((1 + c / 100) * (1 + m / 100) - 1) * 100
            band = mae or 0
            y, mo = int(cp[:4]), int(cp[5:7])
            y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
            rows.append({
                "key": "cpi_m",
                "label": f"Lạm phát tháng {mo:02d}/{y}",
                "value": round(dec_point, 1), "unit": "%", "digits": 1,
                "lo": round(dec_point - band, 1), "hi": round(dec_point + band, 1),
                "how": (f"Tháng {int(cp[5:7])} đang là {_vnum(c, 2)}%. 10 năm qua, tháng 12 "
                        f"thường tăng thêm {_vnum(m, 2)}% so với tháng 11."),
                "err": f"Cách tính này lệch ±{_vnum(mae, 1)} điểm % khi thử lại {st.get('n')} năm",
            })

    ytd_rows = [r for r in (series.get("nso_cpi_average_ytd") or []) if r.get("value") is not None]
    ytd = ytd_rows[-1] if ytd_rows else {}
    yv, yp = ytd.get("value"), str(ytd.get("period") or "")
    if dec_point is not None and yv is not None and len(yp) >= 7 and c is not None:
        months = int(yp[5:7])
        if months >= 11:
            avg_so_far = yv
        else:
            avg_so_far = (yv * months + c) / (months + 1)
            months += 1
        avg_year = (avg_so_far * months + dec_point) / 12
        need = 4.5 * 12 - avg_so_far * months
        rows.append({
            "key": "cpi_year",
            "label": f"Lạm phát bình quân cả năm {yp[:4]}",
            "value": round(avg_year, 2), "unit": "%", "digits": 2,
            "lo": round((avg_so_far * months + dec_point - 1) / 12, 2),
            "hi": round((avg_so_far * months + dec_point + 1) / 12, 2),
            "how": (f"{months} tháng đã qua tăng bình quân {_vnum(avg_so_far, 2)}%. "
                    f"Chỉ vượt mục tiêu 4,5% nếu CPI tháng 12 trên {_vnum(need, 1)}%."),
            "err": "khoảng trên dưới ±1 điểm % cho riêng tháng 12",
        })

    gdp = by_id.get("nso_gdp_growth_quarter_yoy") or {}
    g3 = gdp.get("value")
    g9 = (by_id.get("nso_gdp_growth_ytd") or {}).get("value")
    q = re.search(r"Q(\d)", str(gdp.get("period") or ""))
    quarters = int(q.group(1)) if q else 3
    if g3 is not None and g9 is not None:
        n = quarters + 1
        rows.append({
            "key": "gdp_year",
            "label": f"GDP cả năm {str(gdp.get('period') or '')[:4] or today.year} (2 kịch bản quý cuối)",
            "value": round((g9 * quarters + (g3 + g9) / 2) / n, 1), "unit": "%", "digits": 1,
            "lo": round((g9 * quarters + (g9 - 1)) / n, 1),
            "hi": round((g9 * quarters + g3) / n, 1),
            "how": (f"{quarters} quý đã qua tăng {_vnum(g9, 2)}%, quý gần nhất +{_vnum(g3, 2)}%. "
                    "Cận dưới: quý cuối chậm hơn 1 điểm; cận trên: giữ nhịp như quý vừa rồi."),
            "err": "Không phải mô hình dự báo — chỉ là phép cộng từ số đã công bố",
        })

    daily = [r for r in (series.get("sbv_usd_central_rate") or []) if r.get("value")]
    rates = [r["value"] for r in daily]
    if len(rates) > 60:
        rets = [rates[i] / rates[i - 1] - 1 for i in range(1, len(rates))]
        sd = _pstdev(rets)
        if sd:
            last = rates[-1]
            band = 1.2816 * sd * math.sqrt(63) * last
            errs = [abs(rates[t] - rates[t + 21]) for t in range(60, len(rates) - 21)]
            mae1 = sum(errs) / len(errs) if errs else None
            target = today + timedelta(days=90)
            rows.append({
                "key": "fx_3m",
                "label": f"Tỷ giá trung tâm ngày {target:%d/%m/%Y}",
                "value": round(last), "unit": "đồng", "digits": 0,
                "lo": round(last - band), "hi": round(last + band),
                "how": ("Giữ nguyên mức hôm nay là dự báo tốt nhất: đã thử thêm xu hướng tăng và "
                        "sai nhiều hơn. Khoảng trên dưới là biên độ thật của 7 tháng qua."),
                "err": (f"Sai số 1 tháng đo được: {_vnum(mae1, 0)} đồng") if mae1 else "chưa đo được sai số",
            })

    monthly = date(today.year, today.month, 3)
    if monthly <= today:
        ny, nm = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
        monthly = date(ny, nm, 3)
    cal.append({
        "name": f"CPI tháng {today.month} và xuất nhập khẩu tháng {today.month}",
        "date": monthly.isoformat(),
        "days": (monthly - today).days,
    })

    return {
        "rows": rows,
        "calendar": cal,
        "note": ("Máy tính từ số đã công bố, không phải mô hình phức tạp. Mỗi dòng có khoảng và "
                 "sai số thật khi thử lại trên dữ liệu cũ — số thực tế vẫn có thể ra ngoài khoảng."),
    }


CHART_SERIES = (
    "sbv_usd_central_rate",
    "sbv_usd_reference_buy",
    "sbv_usd_reference_sell",
    "sbv_interbank_vnd_overnight",
    "sbv_interbank_vnd_1w",
    "sbv_interbank_vnd_1m",
    "sbv_interbank_vnd_3m",
    "nso_cpi_month_yoy",
    "nso_cpi_month_mom",
    "nso_retail_sales_month",
    "customs_export_value_month",
    "customs_import_value_month",
    "mpi_fdi_realized",
    "mof_public_investment_disbursement_rate",
)


def chart_series(series: dict) -> dict:
    """Lọc chuỗi cho biểu đồ: ít chuỗi, tối đa 130 điểm, dạng [ngày, giá trị]."""
    out = {}
    for key in CHART_SERIES:
        rows = [r for r in (series or {}).get(key) or [] if r.get("value") is not None]
        if not rows:
            continue
        rows = rows[-130:]
        out[key] = {
            "start": rows[0]["date"],
            "end": rows[-1]["date"],
            "points": [[r["date"], r["value"]] for r in rows],
        }
    return out


def headline(limit: int = 6):
    """Vài chỉ tiêu quan trọng nhất cho thanh tổng quan."""
    data, meta = snapshot()
    wanted = [
        "sbv_usd_central_rate",
        "nso_cpi_month_yoy",
        "nso_gdp_growth_quarter_yoy",
        "customs_export_value_month",
        "mpi_fdi_registered_total",
        "sbv_interbank_vnd_overnight",
    ]
    by_id = {i["id"]: i for i in data.get("indicators", [])}
    picked = [by_id[w] for w in wanted if w in by_id]
    if len(picked) < limit:
        picked += [i for i in data.get("indicators", []) if i not in picked][: limit - len(picked)]
    return picked[:limit], meta


# ==================================================================
# news
# ==================================================================
"""Tin tức mới nhất từ CafeF (RSS) + ước lượng chiều tác động tới từng nhóm ngành.

Cách phân loại là theo từ khóa: nhận diện nhóm ngành được nhắc tới (từ khóa ngành
hoặc mã cổ phiếu), rồi chấm điểm sắc thái tích cực / tiêu cực của tiêu đề + mô tả.
Không dùng mô hình ngôn ngữ, nên chỉ là gợi ý tham khảo.
"""



VN_TZ = timezone(timedelta(hours=7))
NEWS_TTL = 600

FEEDS = [
    ("thi-truong-chung-khoan", "Chứng khoán"),
    ("doanh-nghiep", "Doanh nghiệp"),
    ("vi-mo-dau-tu", "Vĩ mô - Đầu tư"),
    ("tai-chinh-ngan-hang", "Tài chính - Ngân hàng"),
    ("bat-dong-san", "Bất động sản"),
]

SECTOR_NAMES = {g["slug"]: g["name"] for g in SECTOR_GROUPS}

# Nhóm ngành ↔ mã cổ phiếu đang theo dõi (chỉ những mã có trong universe).
SECTOR_TICKERS = {
    "tai-chinh": "ACB BID BVH CTG EIB FTS HCM HDB LPB MBB MSB OCB SHB SSB SSI STB SHS TCB TPB VCB VIB VIX VND VPB VCI",
    "bat-dong-san": "BCM CII DIG DXG IDC KBC KDH KOS NLG NVL PDR SZC TCH VHM VIC VPI VRE",
    "cong-nghe": "FPT CMG CTR",
    "cong-nghiep": "CTD GEX GMD HAH HHV LCV LCG PC1 REE SCS VCG VSC VTP VJC HVN",
    "hang-hoa-thiet-yeu": "ANV DBC DGW HAG KDC PAN SBT TNG VHC NAF MSN SAB VNM",
    "hang-hoa-khong-thiet-yeu": "FRT MWG PNJ TLG",
    "cham-soc-suc-khoe": "DHC",
    "nang-luong": "BSR GAS PLX POW PVD PVS PVT",
    "nguyen-vat-lieu": "AAA BMP DCM DGC DPR GVR HPG HSG NKG PHR PTB VGC CSV",
    "tien-ich": "NT2",
    "dich-vu-hoc-thuat-va-giao-duc": "",
}

SYMBOL_SECTOR: dict[str, str] = {}
_UNIVERSE = set(ALL_SYMBOLS)
for _slug, _codes in SECTOR_TICKERS.items():
    for _code in _codes.split():
        if _code in _UNIVERSE:
            SYMBOL_SECTOR.setdefault(_code, _slug)

# Từ khóa nhận diện ngành trong tiêu đề / mô tả.
SECTOR_TERMS = {
    "tai-chinh": [
        "ngân hàng", "chứng khoán", "bảo hiểm", "tín dụng", "lãi suất", "nợ xấu",
        "trái phiếu", "tỷ giá", "nhà đầu tư nước ngoài", "khối ngoại", "vn-index",
        "hose", "vn30", "quỹ đầu tư", "cổ phiếu", "thanh khoản thị trường",
    ],
    "bat-dong-san": [
        "bất động sản", "nhà ở", "chung cư", "đất nền", "khu công nghiệp",
        "dự án căn hộ", "giá nhà", "sàn bất động sản", "quy hoạch",
    ],
    "cong-nghe": [
        "công nghệ", "phần mềm", "chuyển đổi số", "trí tuệ nhân tạo", "ai",
        "bán dẫn", "viễn thông", "trung tâm dữ liệu", "điện toán đám mây",
    ],
    "cong-nghiep": [
        "xây dựng", "hạ tầng", "đầu tư công", "cảng biển", "logistics",
        "vận tải", "hàng không", "đường sắt", "cao tốc", "khu chế xuất",
    ],
    "hang-hoa-thiet-yeu": [
        "thực phẩm", "nông nghiệp", "thủy sản", "gạo", "cà phê", "sữa",
        "bán lẻ thực phẩm", "chăn nuôi", "dệt may", "hồ tiêu",
    ],
    "hang-hoa-khong-thiet-yeu": [
        "ô tô", "xe máy", "du lịch", "khách sạn", "hàng hiệu", "trang sức",
        "bán lẻ", "đồ gia dụng",
    ],
    "cham-soc-suc-khoe": [
        "dược phẩm", "bệnh viện", "y tế", "sức khỏe", "vắc xin", "thiết bị y tế",
    ],
    "nang-luong": [
        "dầu khí", "dầu thô", "xăng dầu", "điện khí", "khí đốt", "than",
        "năng lượng", "nhà máy điện", "điện gió", "điện mặt trời", "lng",
    ],
    "nguyen-vat-lieu": [
        "thép", "hóa chất", "nhựa", "phân bón", "cao su", "ngành giấy", "xi măng",
        "vật liệu xây dựng", "quặng", "nhôm", "kim loại", "gỗ",
    ],
    "tien-ich": [
        "cấp nước", "điện lực", "môi trường", "hạ tầng nước", "tiện ích",
        "thủy điện", "nhiệt điện",
    ],
    "dich-vu-hoc-thuat-va-giao-duc": ["giáo dục", "trường học", "đào tạo", "edtech"],
}

# Sắc thái: trọng số theo từ khóa (đã bỏ dấu, so khớp trên văn bản thường).
POSITIVE = {
    "tăng": 1, "tăng trưởng": 1, "tăng mạnh": 2, "lãi": 1, "lãi đậm": 2, "lãi lớn": 2,
    "kỷ lục": 1, "vượt": 1, "vượt kế hoạch": 2, "ký kết": 1, "trúng thầu": 1,
    "phê duyệt": 1, "khởi công": 1, "mở rộng": 1, "hồi phục": 1, "bứt phá": 1,
    "tích cực": 1, "nâng hạng": 2, "mua ròng": 2, "mua vào": 1, "gom hàng": 1,
    "cổ tức": 1, "tăng vốn": 1, "khởi sắc": 1, "bùng nổ": 1, "lạc quan": 1,
    "dẫn đầu": 1, "đột phá": 1, "hút vốn": 1, "tăng tốc": 1, "được duyệt": 1,
}
NEGATIVE = {
    "giảm": 1, "giảm mạnh": 2, "giảm điểm": 1, "mất điểm": 2, "lỗ": 1, "lỗ đậm": 2,
    "thua lỗ": 2, "sụt giảm": 2, "lao dốc": 2, "tụt": 1, "mất giá": 1,
    "cắt giảm": 1, "phá sản": 3, "điều tra": 2, "khởi tố": 3, "vi phạm": 2,
    "chậm tiến độ": 2, "đình chỉ": 2, "tạm dừng": 1, "thu hồi": 1, "hủy": 1,
    "cảnh báo": 1, "rủi ro": 1, "bán mạnh": 2, "bán tháo": 3, "bán ròng": 2,
    "rút vốn": 2, "nợ xấu": 2, "hủy niêm yết": 3, "khó khăn": 1, "trì trệ": 1,
    "bi quan": 1, "lừa đảo": 2, "sập bẫy": 2, "kiện": 1, "suy giảm": 1,
    # Tin chi phí đầu vào: tăng lương / vật liệu / đơn giá là xấu cho bên chịu chi phí.
    "sức ép chi phí": 3, "áp lực chi phí": 3, "chịu sức ép": 2, "chi phí tăng": 2,
    "đội chi phí": 2, "đội vốn": 2, "bù đắp chi phí": 2, "chưa theo kịp": 1,
    "biên lợi nhuận giảm": 3, "lợi nhuận giảm": 2, "lợi nhuận sụt": 2,
}

# Chi phí đầu vào tăng → chỉ tính là xấu cho ngành *sử dụng* chi phí đó.
_COST_RISE = re.compile(
    r"(?:chi phí|lương|nhân công|vật liệu|đơn giá|giá vốn|giá đầu vào|lãi vay)"
    r"[^.]{0,40}?(?:tăng|tăng vọt|leo thang|đội lên|vọt|cao hơn)"
)
COST_BEARERS = {
    "cong-nghiep", "bat-dong-san", "hang-hoa-thiet-yeu",
    "hang-hoa-khong-thiet-yeu", "tien-ich", "cham-soc-suc-khoe", "cong-nghe",
}
COST_RISE_PENALTY = 3

# Cụm sự kiện: chấm theo cả cụm thay vì tách từng chữ, tránh "giảm áp lực lãi suất" bị tính là "giảm".
FRAME_POSITIVE = {
    "bơm ròng": 3, "bơm thanh khoản": 3, "bơm tiền": 2, "hỗ trợ thanh khoản": 3,
    "giảm áp lực lãi suất": 3, "hạ nhiệt lãi suất": 2, "giảm lãi suất": 3,
    "hạ lãi suất": 3, "nới lỏng tiền tệ": 3, "nới lỏng": 2, "hạ nhiệt": 1,
    "mua ròng trở lại": 3, "quay lại mua ròng": 3, "dòng tiền quay lại": 2,
    "thanh khoản dồi dào": 2, "sóng tiền": 1, "hút vốn": 1, "đón sóng": 1,
}
FRAME_NEGATIVE = {
    "hút ròng": 2, "rút ròng": 2, "bán ròng": 2, "thắt chặt tiền tệ": 3,
    "tăng lãi suất": 2, "lãi suất tăng": 2, "căng thẳng thanh khoản": 3,
    "mất thanh khoản": 3, "bán tháo": 3, "thua lỗ": 2,
}
FRAME_RULES = sorted(
    [(p, w) for p, w in FRAME_POSITIVE.items()] + [(p, -w) for p, w in FRAME_NEGATIVE.items()],
    key=lambda x: -len(x[0]),
)

# Mệnh đề bối cảnh, không phải sự kiện chính: "sau nhiều tháng hút ròng … bất ngờ bơm ròng".
_BACKGROUND = [
    re.compile(
        r"(?:sau|trước đó|chủ yếu|nhiều tháng|thời gian dài|giai đoạn|liên tục)"
        r"[^.,;]{0,30}(?:hút ròng|rút ròng|bán ròng)"
    ),
    re.compile(r"(?:sau|trước đó|chủ yếu|nhiều tháng|thời gian dài|giai đoạn|liên tục)"
               r"[^.,;]{0,30}(?:tăng|giảm)"),
]

_LONG_RATE = re.compile(r"(?<!\w)lãi (?:suất|vay|ngân hàng)(?!\w)")


def _compile(terms):
    return [(t, re.compile(r"(?<!\w)" + re.escape(t) + r"(?!\w)")) for t in terms]


_SECTOR_WORDS = {slug: _compile(terms) for slug, terms in SECTOR_TERMS.items()}
_POS_WORDS = [(w, s, re.compile(r"(?<!\w)" + re.escape(w) + r"(?!\w)")) for w, s in POSITIVE.items()]
_NEG_WORDS = [(w, s, re.compile(r"(?<!\w)" + re.escape(w) + r"(?!\w)")) for w, s in NEGATIVE.items()]


def _clean(text, limit: int = 300) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    text = " ".join(text.split())
    return text[:limit]


def _image(raw: str) -> str | None:
    m = re.search(r'<img[^>]+src="([^"]+)"', raw or "")
    return m.group(1) if m else None


def _parse_pub(value: str | None) -> float | None:
    try:
        return parsedate_to_datetime(value or "").timestamp()
    except (TypeError, ValueError):
        return None


def _feed(slug: str, label: str) -> list[dict]:
    xml = get_text(f"https://cafef.vn/{slug}.rss", timeout=15)
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise HttpError(f"RSS {slug} không hợp lệ") from exc
    out = []
    for item in root.iter("item"):
        title = _clean(item.findtext("title"), 400)
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        raw_desc = item.findtext("description") or ""
        out.append(
            {
                "title": title,
                "link": link,
                "summary": _clean(raw_desc, 420),
                "image": _image(raw_desc),
                "published": _parse_pub(item.findtext("pubDate")),
                "feed": label,
            }
        )
    return out


def _tickers(text: str) -> list[str]:
    found = {m for m in re.findall(r"\b[A-Z]{3}\b", text or "") if m in _UNIVERSE}
    return sorted(found)


def _prep(text: str) -> str:
    low = (text or "").lower()
    for pattern in _BACKGROUND:
        low = pattern.sub(" ", low)
    return low


def _frame(text: str):
    """Trả (điểm, lí do, phần văn bản còn lại sau khi bỏ cụm sự kiện)."""
    score, cues = 0, []
    for phrase, weight in FRAME_RULES:
        if phrase in text:
            score += weight
            cues.append(("+" if weight > 0 else "−") + phrase)
            text = text.replace(phrase, " ")
    return score, cues, text


def _keywords(text: str):
    text = _LONG_RATE.sub(" ", text)
    pos = [(w, s) for w, s, pattern in _POS_WORDS if pattern.search(text)]
    neg = [(w, s) for w, s, pattern in _NEG_WORDS if pattern.search(text)]
    cues = [f"+{w}" for w, _ in pos[:2]] + [f"−{w}" for w, _ in neg[:2]]
    return sum(s for _, s in pos) - sum(s for _, s in neg), cues


def _score(title: str, summary: str):
    """Tiêu đề mang thông điệp chính nên tính gấp đôi phần mô tả."""
    title_low, body_low = _prep(title), _prep(summary)

    tf, tcues, title_rest = _frame(title_low)
    bf, bcues, body_rest = _frame(body_low)
    tk, tk_cues = _keywords(title_rest)
    bk, bk_cues = _keywords(body_rest)

    score = 2 * (tf + tk) + (bf + bk)
    cues: list[str] = []
    for cue in tcues + tk_cues + bcues + bk_cues:
        if cue not in cues:
            cues.append(cue)
    return score, cues[:4]


def _impacts(title: str, summary: str, tickers: list[str]) -> list[dict]:
    low = f"{title} {summary}".lower()
    matched: dict[str, list[str]] = {}
    for slug, terms in _SECTOR_WORDS.items():
        hits = [term for term, pattern in terms if pattern.search(low)]
        if hits:
            matched[slug] = hits[:3]
    for sym in tickers:
        slug = SYMBOL_SECTOR.get(sym)
        if slug:
            matched.setdefault(slug, []).append(sym)

    base, cues = _score(title, summary)
    cost_rise = bool(_COST_RISE.search(low))
    if cost_rise:
        cues = cues[:3] + ["−chi phí đầu vào tăng"]
    reason = ", ".join(cues) if cues else "chưa có tín hiệu rõ"

    out = []
    for slug, hits in matched.items():
        score = base - (COST_RISE_PENALTY if cost_rise and slug in COST_BEARERS else 0)
        direction = "up" if score >= 2 else "down" if score <= -2 else "neutral"
        out.append(
            {
                "slug": slug,
                "name": SECTOR_NAMES.get(slug, slug),
                "direction": direction,
                "score": score,
                "weak": abs(score) <= 3,
                "reason": reason,
                "matched": hits,
            }
        )
    return out


def news(limit: int = 45, ttl: int = NEWS_TTL):
    def fetch():
        def load(feed):
            try:
                return _feed(*feed)
            except HttpError:
                return []

        with ThreadPoolExecutor(max_workers=5) as ex:
            batches = list(ex.map(load, FEEDS))

        seen: set[str] = set()
        items: list[dict] = []
        for batch in batches:
            for item in batch:
                if item["link"] in seen:
                    continue
                seen.add(item["link"])
                text = f"{item['title']} {item['summary']}"
                item["tickers"] = _tickers(text)
                item["impacts"] = _impacts(item["title"], item["summary"], item["tickers"])
                items.append(item)

        items.sort(key=lambda it: it["published"] or 0, reverse=True)
        items = items[:limit]

        # Tin mà bộ luật chưa chắc → nhờ LLM chấm lại (nếu có key).
        unsure = [
            it for it in items if not it["impacts"] or any(i.get("weak") for i in it["impacts"])
        ]
        refined = refine(unsure)
        for it in items:
            if refined.get(it["link"]):
                it["impacts"] = refined[it["link"]]
                it["ai"] = True

        agg: dict[str, dict] = {}
        for item in items:
            for imp in item["impacts"]:
                slot = agg.setdefault(
                    imp["slug"],
                    {"slug": imp["slug"], "name": imp["name"], "up": 0, "down": 0, "neutral": 0, "score": 0},
                )
                slot[imp["direction"]] += 1
                slot["score"] += imp["score"]

        sectors = sorted(agg.values(), key=lambda s: abs(s["score"]), reverse=True)
        for slot in sectors:
            slot["direction"] = "up" if slot["score"] > 0 else "down" if slot["score"] < 0 else "neutral"

        return {
            "items": items,
            "sector_impact": sectors,
            "feeds": [{"slug": s, "name": n, "count": len(b)} for (s, n), b in zip(FEEDS, batches)],
            "total": len(items),
            "llm": {"enabled": enabled(), "refined": len(refined)},
        }

    return cached("news", ttl, fetch)


def latest_time(data: dict) -> str | None:
    times = [it["published"] for it in data.get("items") or [] if it.get("published")]
    if not times:
        return None
    return datetime.fromtimestamp(max(times), VN_TZ).isoformat(timespec="seconds")


# ==================================================================
# llm
# ==================================================================
"""Chấm lại tin tức bằng LLM (tuỳ chọn).

Chỉ gọi cho những tin mà bộ luật từ khóa chưa chắc (không xác định được ngành
hoặc điểm yếu), nên chi phí thấp. Không có key thì module im lặng, app chạy
bằng luật như cũ.

Biến môi trường:
  GEMINI_API_KEY   — dùng Google Gemini (mặc định model gemini-2.0-flash)
  OPENAI_API_KEY   — dùng OpenAI hoặc endpoint tương thích (kèm LLM_BASE_URL)
  LLM_API_KEY      — key chung, dùng với LLM_PROVIDER=gemini|openai
  LLM_MODEL        — ghi đè model
  LLM_BASE_URL     — base URL kiểu OpenAI (mặc định https://api.openai.com/v1)
"""



GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_GEMINI = "gemini-2.0-flash"
DEFAULT_OPENAI = "gpt-4o-mini"
LLM_TTL = 7 * 24 * 3600
BATCH = 10

SECTOR_NAMES = {g["slug"]: g["name"] for g in SECTOR_GROUPS}
VALID_SLUGS = set(SECTOR_NAMES)
DIRECTIONS = {"up", "down", "neutral"}

SYSTEM = (
    "Bạn là chuyên gia phân tích thị trường chứng khoán Việt Nam. "
    "Nhiệm vụ: với mỗi tin, xác định những nhóm ngành bị ảnh hưởng và chiều tác động. "
    "Chỉ trả về JSON đúng schema, không giải thích ngoài JSON."
)


def _config():
    # 1) key dán trực tiếp ở đầu file, 2) mới đến biến môi trường
    if (GEMINI_API_KEY or "").strip():
        return "gemini", GEMINI_API_KEY.strip(), (LLM_MODEL or "").strip() or DEFAULT_GEMINI
    if (OPENAI_API_KEY or "").strip():
        return "openai", OPENAI_API_KEY.strip(), (LLM_MODEL or "").strip() or DEFAULT_OPENAI
    generic = (os.environ.get("LLM_API_KEY") or "").strip()
    gemini = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    openai = (os.environ.get("OPENAI_API_KEY") or "").strip()
    provider = (os.environ.get("LLM_PROVIDER") or "").strip().lower()
    model = (os.environ.get("LLM_MODEL") or "").strip()

    if generic:
        provider = provider or "openai"
        return provider, generic, model or (DEFAULT_GEMINI if provider == "gemini" else DEFAULT_OPENAI)
    if gemini and provider in ("", "gemini"):
        return "gemini", gemini, model or DEFAULT_GEMINI
    if openai:
        return "openai", openai, model or DEFAULT_OPENAI
    return None


def enabled() -> bool:
    return _config() is not None


def _key(link: str) -> str:
    return "llm_" + hashlib.sha1(link.encode("utf-8")).hexdigest()[:16]


def _prompt(batch: list[dict]) -> str:
    sectors = "\n".join(f'- "{s}" ({SECTOR_NAMES[s]})' for s in sorted(VALID_SLUGS))
    news = "\n\n".join(
        f'[{i}] {it["title"]}\n{it.get("summary", "")[:320]}' for i, it in enumerate(batch)
    )
    return (
        "Danh sách nhóm ngành hợp lệ (dùng đúng slug):\n"
        f"{sectors}\n\n"
        "Với mỗi tin bên dưới, chọn tối đa 2 nhóm ngành bị ảnh hưởng trực tiếp và ghi chiều tác động:\n"
        '- "up": có lợi cho ngành đó\n'
        '- "down": bất lợi\n'
        '- "neutral": có tác động nhưng chiều không rõ\n'
        "Lưu ý: chi phí đầu vào (lương, vật liệu, lãi vay) tăng là BẤT LỢI cho ngành dùng chi phí; "
        "tin bơm thanh khoản/hạ lãi suất thường có lợi cho tài chính và bất động sản. "
        "Nếu tin không liên quan ngành nào trong danh sách, trả mảng rỗng.\n\n"
        "Trả JSON đúng dạng:\n"
        '{"items":[{"id":0,"sectors":[{"slug":"tai-chinh","direction":"up","reason":"ngắn gọn, tối đa 20 từ"}]}]}\n\n'
        f"Tin cần chấm:\n{news}"
    )


def _parse(text: str, batch: list[dict]) -> dict[str, list[dict]]:
    match = re.search(r"\{.*\}", text or "", re.S)
    if not match:
        return {}
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return {}

    out: dict[str, list[dict]] = {}
    for entry in data.get("items") or []:
        try:
            idx = int(entry.get("id"))
        except (TypeError, ValueError):
            continue
        if not 0 <= idx < len(batch):
            continue
        impacts = []
        for sec in entry.get("sectors") or []:
            slug = str(sec.get("slug") or "").strip()
            direction = str(sec.get("direction") or "").strip().lower()
            if slug not in VALID_SLUGS or direction not in DIRECTIONS:
                continue
            reason = " ".join(str(sec.get("reason") or "").split())[:140]
            impacts.append(
                {
                    "slug": slug,
                    "name": SECTOR_NAMES[slug],
                    "direction": direction,
                    "score": 5 if direction == "up" else -5 if direction == "down" else 0,
                    "weak": False,
                    "reason": ("AI: " + reason) if reason else "AI",
                    "matched": [],
                }
            )
        if impacts:
            out[batch[idx]["link"]] = impacts[:2]
    return out


def _call(batch: list[dict]) -> dict[str, list[dict]]:
    cfg = _config()
    if not cfg:
        return {}
    provider, key, model = cfg
    prompt = _prompt(batch)

    if provider == "gemini":
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
        }
        raw = post_json(
            GEMINI_URL.format(model=model),
            payload,
            headers={"x-goog-api-key": key},
            timeout=45,
        )
        text = raw["candidates"][0]["content"]["parts"][0]["text"]
    else:
        base = (os.environ.get("LLM_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        payload = {
            "model": model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": prompt},
            ],
        }
        raw = post_json(
            base + "/chat/completions",
            payload,
            headers={"Authorization": f"Bearer {key}"},
            timeout=45,
        )
        text = raw["choices"][0]["message"]["content"]

    return _parse(text, batch)


def refine(items: list[dict], limit: int = 12) -> dict[str, list[dict]]:
    """Trả {link: impacts} cho các tin đã chấm lại; lỗi thì bỏ qua, giữ kết quả luật."""
    if not _config():
        return {}

    out: dict[str, list[dict]] = {}
    misses: list[dict] = []
    now = time.time()

    for item in items[:limit]:
        ts, value = cache_get(_key(item["link"]))
        if ts and now - ts < LLM_TTL and isinstance(value, list) and value:
            out[item["link"]] = value
        else:
            misses.append(item)

    for start in range(0, len(misses), BATCH):
        chunk = misses[start : start + BATCH]
        try:
            got = _call(chunk)
        except (HttpError, ValueError, KeyError, IndexError, TypeError):
            break
        for link, impacts in got.items():
            out[link] = impacts
            cache_put(_key(link), impacts)

    return out


# ==================================================================
# danh mục toàn thị trường + định giá (VNDirect)
# ==================================================================
"""Bổ sung: danh sách mã niêm yết lấy động từ VNDirect (HOSE + HNX + UPCOM),
VN30 lấy từ rổ chỉ số thật, và bộ chỉ số định giá P/E, P/B, BVPS, cổ tức, vốn hóa.
Đều là số thật của VNDirect; mạng lỗi thì tự lùi về danh sách cố định ở trên."""

VND_STOCKS_URL = "https://api-finfo.vndirect.com.vn/v4/stocks"
VND_RATIOS_URL = "https://api-finfo.vndirect.com.vn/v4/ratios"
UNIVERSE_TTL = 12 * 3600
VAL_TTL = 12 * 3600


# Giữ danh sách trong RAM để ô tìm kiếm không phải đọc lại file cache mỗi lần gõ.
_LISTED_MEM = {"ts": 0.0, "data": None}


def _plain(text: str) -> str:
    """Bỏ dấu tiếng Việt: gõ "thep" vẫn tìm ra "Thép"."""
    text = unicodedata.normalize("NFD", (text or "").lower())
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def _listed() -> dict:
    """Toàn bộ mã niêm yết: {mã: {symbol, name, short, exchange}}."""

    now = time.time()
    if _LISTED_MEM["data"] is not None and (now - _LISTED_MEM["ts"]) < UNIVERSE_TTL:
        return _LISTED_MEM["data"]

    def fetch():
        payload = get_json(VND_STOCKS_URL, {"q": "type:STOCK~status:listed", "size": 5000}, timeout=40)
        items = {}
        for row in payload.get("data") or []:
            code = str(row.get("code") or "").strip().upper()
            if not code:
                continue
            items[code] = {
                "symbol": code,
                "name": " ".join(str(row.get("companyName") or row.get("shortName") or code).split()),
                "short": " ".join(str(row.get("shortName") or code).split()),
                "exchange": str(row.get("floor") or "").upper(),
            }
        if len(items) < 300:
            raise HttpError("VNDirect không trả đủ danh sách niêm yết")
        return items

    try:
        data, _meta = cached("listed_all", UNIVERSE_TTL, fetch)
    except HttpError:
        return _LISTED_MEM["data"] or {}
    if data:
        _LISTED_MEM.update({"ts": time.time(), "data": data})
    return data or {}


def _vn30_real() -> list[str]:
    """Rổ VN30 thật (indexCode:VN30) — 30 mã hiện hành."""

    def fetch():
        payload = get_json(VND_STOCKS_URL, {"q": "indexCode:VN30", "size": 100}, timeout=20)
        codes = sorted({str(r.get("code") or "").upper() for r in payload.get("data") or [] if r.get("code")})
        if len(codes) < 20:
            raise HttpError("rổ VN30 không đủ mã")
        return codes

    try:
        codes, _meta = cached("vn30_real", UNIVERSE_TTL, fetch)
    except HttpError:
        return list(VN30)
    return codes or list(VN30)


def vn30_members() -> list[str]:
    """VN30 thật, giữ thứ tự cũ trước để hàng chip không nhảy loạn."""
    real = set(_vn30_real())
    return [s for s in VN30 if s in real] + sorted(real - set(VN30))


def search_market(q: str, limit: int = 12) -> list[dict]:
    """Tìm trên toàn bộ mã niêm yết: đúng mã → đầu mã → có trong tên công ty."""
    q = (q or "").strip().upper()
    if not q:
        return []
    needle = _plain(q)
    vn30 = set(vn30_members())
    listed = _listed()
    scored: list[tuple] = []
    for sym, info in listed.items():
        if sym == q:
            score = 100
        elif sym.startswith(q):
            score = 85
        elif needle in _plain(info["name"]):
            score = 60
        elif needle in _plain(info["short"]):
            score = 55
        else:
            continue
        scored.append((score, sym, info["name"], info["exchange"]))
    for etf in ETFS:  # ETF không nằm trong danh sách cổ phiếu
        sym = etf["symbol"]
        if sym not in listed and sym.startswith(q):
            scored.append((70, sym, etf["name"], "HOSE"))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [
        {
            "symbol": sym,
            "name": name,
            "exchange": exchange,
            "kind": "ETF" if sym in ETF_SYMBOLS else "Cổ phiếu",
            "index": sym in vn30,
        }
        for _score, sym, name, exchange in scored[:limit]
    ]


RATIO_CODES = {
    "pe": "PRICE_TO_EARNINGS",
    "pb": "PRICE_TO_BOOK",
    "bvps": "BVPS_CR",
    "div_yield": "DIVIDEND_YIELD",
    "market_cap": "MARKETCAP",
}


def _ratio(symbol: str, ratio_code: str, ttl: int):
    """Một chỉ số định giá, lấy bản mới nhất (sort reportDate:desc)."""

    def fetch():
        payload = get_json(
            VND_RATIOS_URL,
            {"q": f"code:{symbol}~ratioCode:{ratio_code}", "size": 1, "sort": "reportDate:desc"},
            timeout=20,
        )
        row = (payload.get("data") or [None])[0]
        if not row:
            return None
        return {"value": safe_float(row.get("value")), "as_of": str(row.get("reportDate") or "")[:10]}

    data, _meta = cached(f"ratio_{symbol}_{ratio_code}", ttl, fetch)
    return data


def valuation(symbol: str, ttl: int = VAL_TTL):
    """P/E, P/B, BVPS, tỷ suất cổ tức, vốn hóa — số thật của VNDirect kèm ngày số liệu."""
    symbol = symbol.upper()

    def fetch():
        raw = {}
        with ThreadPoolExecutor(max_workers=5) as ex:
            futs = {key: ex.submit(_ratio, symbol, code, ttl) for key, code in RATIO_CODES.items()}
            for key, fut in futs.items():
                try:
                    raw[key] = fut.result()
                except HttpError:
                    raw[key] = None

        def num(key):
            row = raw.get(key)
            return row.get("value") if row else None

        dates = [row["as_of"] for row in raw.values() if row and row.get("as_of")]
        as_of = max(dates) if dates else None
        stale = True
        if as_of:
            try:
                stale = (datetime.now(VN_TZ).date() - date.fromisoformat(as_of)).days > 30
            except ValueError:
                stale = True
        div = num("div_yield")
        if div is not None and abs(div) < 1:  # VNDirect trả 0,038 nghĩa là 3,8%
            div *= 100
        cap = num("market_cap")
        return {
            "pe": round(num("pe"), 2) if num("pe") is not None else None,
            "pb": round(num("pb"), 2) if num("pb") is not None else None,
            "bvps": round(num("bvps"), 0) if num("bvps") is not None else None,
            "div_yield": round(div, 2) if div is not None else None,
            "market_cap_bn": round(cap / 1e9, 0) if cap is not None else None,
            "as_of": as_of,
            "stale": stale,
            "source": "VNDirect (P/E, P/B, BVPS, cổ tức, vốn hóa)",
        }

    data, _meta = cached(f"valuation_{symbol}", ttl, fetch)
    return data, _meta


# ==================================================================
# mức A: giá khớp 1 phút + bảng điện (nguồn thật, không cần key)
# ==================================================================
"""Giá khớp gần nhất lấy từ nến 1 phút của Entrade (trễ ~1-2 phút so với sàn).
Bảng điện lấy từ feed công khai của VPS: giá trần/sàn/tham chiếu, 3 bước mua - bán,
khối lượng khớp, khối ngoại. Cả hai là dữ liệu thật, chỉ sống trong giờ giao dịch."""

VPS_BOARD_URL = "https://bgapidatafeed.vps.com.vn/getliststockdata"
BOARD_TTL = 5  # giây: đủ mượt mà không spam nguồn


def market_open(now: datetime | None = None) -> bool:
    """Thứ 2 - thứ 6, 9:00-11:30 và 13:00-14:45 giờ Việt Nam."""
    now = now or datetime.now(VN_TZ)
    if now.weekday() >= 5:
        return False
    hm = now.hour * 60 + now.minute
    return 9 * 60 <= hm <= 11 * 60 + 30 or 13 * 60 <= hm <= 14 * 60 + 45


def live_minute(symbol: str) -> dict:
    """Nến 1 phút gần nhất của mã — quy về VND, kèm thời điểm và độ trễ (giây)."""
    symbol = (symbol or "").strip().upper()
    now = int(time.time())
    raw = get_json(STOCK_URL, {
        "resolution": "1", "symbol": symbol, "from": now - 86400, "to": now,
    }, timeout=15)
    stamps = raw.get("t") or []
    if not stamps:
        raise HttpError(f"Chưa có nến 1 phút cho {symbol}")
    last = len(stamps) - 1
    closes = raw.get("c") or []
    volumes = raw.get("v") or []
    price = safe_float(closes[last] if last < len(closes) else None)
    if price is None:
        raise HttpError(f"Chưa có giá cho {symbol}")
    if price < 500:  # entrade trả nghìn đồng với cổ phiếu
        price = round(price * 1000, 2)
    volume = safe_float(volumes[last] if last < len(volumes) else 0, 0) or 0
    ts = int(stamps[last])
    return {
        "symbol": symbol,
        "price": price,
        "volume": int(volume),
        "bar_time": datetime.fromtimestamp(ts, VN_TZ).isoformat(timespec="seconds"),
        "lag_seconds": max(0, now - ts),
    }


def _board_px(value):
    """Giá bảng điện VPS trả theo nghìn đồng -> VND."""
    num = safe_float(value)
    if not num:
        return None
    return round(num * 1000, 0)


def _board_step(raw):
    """Một bước giá "48.5|3320|i" -> {price, volume}."""
    parts = str(raw or "").split("|")
    if len(parts) < 2:
        return None
    price = safe_float(parts[0])
    if not price:
        return None
    return {"price": round(price * 1000, 0), "volume": int(safe_float(parts[1], 0) or 0)}


def board(symbols: list[str] | None = None):
    """Bảng điện: trần/sàn/tham chiếu, giá khớp, 3 bước mua - bán, KL, khối ngoại."""
    syms = [s.strip().upper() for s in (symbols or []) if s and s.strip()][:60]
    if not syms:
        syms = vn30_members()

    def fetch():
        payload = get_json(f"{VPS_BOARD_URL}/{','.join(syms)}", timeout=15)
        by_sym = {}
        for row in payload or []:
            code = str(row.get("sym") or "").upper()
            if code:
                by_sym[code] = row
        out = []
        for sym in syms:
            row = by_sym.get(sym)
            if not row:
                out.append({"symbol": sym})
                continue
            out.append({
                "symbol": sym,
                "ref": _board_px(row.get("r")),
                "ceiling": _board_px(row.get("c")),
                "floor": _board_px(row.get("f")),
                "last": _board_px(row.get("lastPrice")),
                "change": round((safe_float(row.get("ot")) or 0) * 1000, 0),
                "chg1d": safe_float(row.get("changePc")),
                "open": _board_px(row.get("openPrice")),
                "high": _board_px(row.get("highPrice")),
                "low": _board_px(row.get("lowPrice")),
                "avg": _board_px(row.get("avePrice")),
                "volume": int(safe_float(row.get("lot"), 0) or 0),
                "last_volume": int(safe_float(row.get("lastVolume"), 0) or 0),
                "bids": [_board_step(row.get(f"g{i}")) for i in (1, 2, 3)],
                "asks": [_board_step(row.get(f"g{i}")) for i in (4, 5, 6)],
                "foreign_buy": int(safe_float(row.get("fBVol"), 0) or 0),
                "foreign_sell": int(safe_float(row.get("fSVolume"), 0) or 0),
            })
        return out

    key = "board_" + hashlib.md5(",".join(syms).encode("utf-8")).hexdigest()[:12]
    rows, meta = cached(key, BOARD_TTL, fetch)
    return rows, meta


# ==== EMBED-STATIC START ==== (tools_embed_static.py sinh ra, đừng sửa tay)
_EMBED_STATIC_B64 = {
    "index.html": (
        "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"
    ),
    "styles.css": (
        "H4sIANCVG2sC/809TW/rSHJ3/wrmPQzwPLE0JCVSsg0MsllsgDlncwiCIKBISmJMkVySsuxdzDkIgkWwCJAgmMsOBnuYXQyS"
        "IHt6BnLxIv/D+SWp/mR/FCnK1kyyH3421ayurq7vqm7d1GXZOr+4cJzJZLW5cd67K8/1wlv+wIcn8PfS99mTOKoT8mjmxf6i"
        "e0SHLXzfX7NneVak8Mj3Z+6MP2rThxYepcs0XXPwu32bEmjLVeSu+LN9Rd5LE+86YA+S8lDAo/U6iMOYPYriOC0IsHl8Ha05"
        "/ENUs3Er13dvL768uPjU+YWzKh8mTfbzrIClrco6SesJPLp14ONtu8uv4GHySJe/i+pNBhBcAq6KkoS+Q/9aRfHdpi73BSBb"
        "R0kW5ZMN+ReQ+OD5rls9OAv6M2odL/jEmXjuJ1dAkNCfz+YO+f0+qj8Qcl46QfDJpVOUkzqt0qhVPiETxWVe1jf8GSEYfbou"
        "i3ayjnZZ/njjvPuiaNP63ZXz7s/TTZk6f/EF/N48Nm26m+yzK2cSVVWeTtgT+CQqmkmT1tlaQgJywN548+qBUmnrXTlbH/4/"
        "A3J1RGBjD2m22QKlQ9elNJu2ZbWKakqwJGuqPAKU1nn6QKBHebYpJhnM29w4ZIfSmjzeRLClvls9aIQl8zt+yJ7KnWnbcgef"
        "wUdNmWcJpwThpktrIzar6IMHyHvhlePDAqbLgA6qyiZrsxJW0bRZfPdIngHafC9/PsmKJH24cWZya5O6rCbrLAd8gUnyff3B"
        "A2wvKXWmqzoqEqCMvlp0rWylnl9R/prm5aakhDpkSbuFCclinS2nKPuLL5ww0x4AXTNyyLk2dZbcOvB7nNp0VYlBKBTVClfO"
        "giTdXAlJIswYLddhpHLZe3cOzBsbO70kO52nLUwyaaoopps1DRizcGpsPSCIykt0LdZLM04I9lKlsBeQyHElk3EgHhmuSQDV"
        "D5eM8RpYX7wFGN321mketdl9esvhTvJ0DSuI9m15K4lO5JIMeJjwJ3P3/kDR4hCzotqDHE7XAKAty5ywN32m7p3nup9o7As7"
        "xXa6415jE9nTkcwstIA/oAbKfcvUalEWqSnNM75B6qJu1mW8b7ClsU+oeqSoaxMy7aqRHbRVs8/bhpKk24BoBQuDPZISNvcZ"
        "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"
        "X4bynMoWegAA"
    ),
    "app.js": (
        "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"
        "1rtjHxv+ZVTWcGs8PSAYYrR8qGPpESB9f+BH6LsP/hhh9h4nvZqUkKR1G4yU2qztDcm2qOF4nlcwvNyXmmh34xgmGxkPEHbT"
        "i1QdKvTNbPpakb4AoX7RJrPt0Fl13kVQC4TvX8O+rzo7CKKHbLgNn0/GeFXiM/qAMwKHxxchEdg5v7DMOPsCUCQ2JNy+Eei2"
        "IaPWWhAO46D62a/yg9tlV8YwuM9GzsnYIVuRnwk/ZA2kzeHODbG9PlmA5ExFSs80feY7uiq1TRiCsVNyic8w6ge+bsFvghDq"
        "2tvQ4F0eBxXJwX3naoE3KHILZWVMpkGOlXwKkg0N+nLHnQEwtro0CLMDd1gzeLIIjNkDeWjxXdeKyqj6TUlkqigSiFi0uQwr"
        "uCtfuuTqHc9dc0WuCRFMhc5ehjG8qQeFxc1Fymv8k5LPqt1xDSrV8/3Ko9U/++0Q6JKp7mLA3g9MekeugT6RUJrLyaxKvrCo"
        "vaPhj/kybmrxpJVaPOT50GOhS1qmxSOkORQ5LmVViQP4Ki0UR10qhT/CThC1g+oWA/KTlHrwt9ieqVE6T7snVZzrXN0eVINH"
        "m6NFyj0LCLKUXbFogiy1fLO8ROts/Kibp8/6zLU9iciMA22TyuJD8oMt3E0//2IqWQlcfkCVE4tIhGNC6TkvXspownVq0ueM"
        "Wc6glUnvpu5qh//W2CqJ0orFMDE2rwU7SzMzMHr51q3QSbMprsYxPZtdPn00HrYARYrTWOcAxQC6bq2GUrMCD4jIN71KLaPW"
        "BLchZd8yFjWmky+osAVsXdNqCRMu6DoHqlzNt3H14m001wsDWb9gK2kluZpWUatLtYpggK2Sc43qDN0mHD2yWRN6YrD/8nsM"
        "97wbQk1yg1x0gCzAQu0qE71T4800YEu3mSRvDxe5+UHUsTweyb3M4PEcBQeT9EDw4tsVQ9X1dGESlp3Icc71SWWvMwBaXl6C"
        "58b6yW9r/Ww1PihSoe/4TamvVUuD0E74M44B9VOb4hP0We3JB29xWIhfRuVeabV7+seP3zrYee/he4+fkCE78hRh1LMULI4D"
        "/yiIRGq323pjA60Yw+EoiSci9Vr7Db+LqiMDv9dTJTfa19tk6K67enjn7v2H+a4MPifXHdLXUzKntDvcEXQ10XxWt0AgA5lF"
        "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"
        "OnXs5P8BjcCux7lPAQA="
    ),
}

_EMBED_STATIC_MEDIA = {
    "index.html": "text/html; charset=utf-8",
    "styles.css": "text/css; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
}

_embed_static_mem = {}


def _embedded_static(name):
    """Bytes của file giao diện đã nhúng sẵn (None nếu không có)."""
    if name in _embed_static_mem:
        return _embed_static_mem[name]
    blob = _EMBED_STATIC_B64.get(name)
    if not blob:
        return None
    import base64
    import gzip

    data = gzip.decompress(base64.b64decode(blob))
    _embed_static_mem[name] = data
    return data


def _embedded_media(name):
    return _EMBED_STATIC_MEDIA.get(name, "application/octet-stream")
# ==== EMBED-STATIC END ====


# ==================================================================
# BCTC: soi dấu hiệu bất thường (quý + năm)
# ==================================================================
"""Soi báo cáo tài chính đã công bố, tìm chỗ "không bình thường":

- doanh thu / lợi nhuận đột biến so với kỳ trước (quý: so cùng kỳ năm trước),
- khoản phải thu hoặc hàng tồn kho tăng nhanh hơn doanh thu,
- lợi nhuận dương nhưng tiền từ hoạt động kinh doanh âm (lệch pha),
- biên lợi nhuận gộp đổi mạnh.

Tất cả là số thật lấy từ CafeF (đơn vị tỷ đồng). Chỉ là dấu hiệu để đọc tiếp,
không phải kết luận doanh nghiệp có gian lận.
"""

FIN_ALERT_NOTE = (
    "Số liệu từ báo cáo CafeF, đơn vị tỷ đồng. Báo cáo quý của Việt Nam ghi luỹ kế "
    "từ đầu năm, nên dòng tiền kinh doanh được trừ dồn để ra số từng quý. "
    "Ngưỡng: doanh thu/lợi nhuận lệch 40-50% là đột biến; phải thu hoặc tồn kho "
    "tăng nhanh hơn doanh thu từ 25 điểm phần trăm là đáng kiểm tra. "
    "Đây là dấu hiệu cần đọc tiếp (thuyết minh, công bố thông tin), không phải kết luận sai phạm."
)

# Tên chỉ tiêu đã bỏ dấu, xếp theo mức ưu tiên khớp.
FIN_KEYS = {
    "revenue": (
        "doanh thu thuan ve ban hang va cung cap dich vu",
        "doanh thu thuan",
        "doanh thu ban hang va cung cap dich vu",
    ),
    "profit": (
        "loi nhuan sau thue cua co dong cua cong ty me",
        "loi nhuan sau thue thu nhap doanh nghiep",
        "loi nhuan sau thue",
    ),
    "gross": ("loi nhuan gop",),
    "receivable": (
        "cac khoan phai thu ngan han",
        "phai thu ngan han cua khach hang",
        "phai thu ngan han",
        "cac khoan phai thu",
    ),
    "inventory": ("hang ton kho",),
    "cfo": (
        "luu chuyen tien thuan tu hoat dong kinh doanh",
        "luu chuyen tien thuan tu hdkd",
    ),
}

FIN_LABEL = {
    "revenue": "Doanh thu thuần",
    "profit": "Lợi nhuận sau thuế",
    "gross": "Lợi nhuận gộp",
    "receivable": "Phải thu ngắn hạn",
    "inventory": "Hàng tồn kho",
    "cfo": "Tiền từ hoạt động kinh doanh",
}


def _fin_key(name: str) -> str:
    # "đ" không tách dấu được bằng NFD, phải đổi tay.
    text = _plain(name).replace("đ", "d").replace(",", " ")
    return " ".join(text.split())


def _fin_pick(report: dict, keys: tuple):
    """Dòng chỉ tiêu khớp tên: đúng tên → bắt đầu bằng → có chứa (tên ngắn thắng)."""
    rows = (report or {}).get("rows") or []
    best = None
    best_rank = None
    for row in rows:
        name = _fin_key(row.get("name") or "")
        if not name:
            continue
        for order, key in enumerate(keys):
            if name == key:
                rank = (0, order, len(name))
            elif name.startswith(key):
                rank = (1, order, len(name))
            elif key in name:
                rank = (2, order, len(name))
            else:
                continue
            if best_rank is None or rank < best_rank:
                best, best_rank = row, rank
    return list(best.get("values") or []) if best else None


def _fin_period(label: str):
    """'Q2/2025' -> (2025, 2); '2025' -> (2025, 0)."""
    text = str(label or "")
    m = re.search(r"Q(\d)\s*[-/]\s*(\d{4})", text)
    if m:
        return int(m.group(2)), int(m.group(1))
    m = re.search(r"(\d{4})", text)
    if m:
        return int(m.group(1)), 0
    return None, None


def _fin_decumulate(values, labels):
    """Báo cáo quý: dòng tiền luỹ kế từ đầu năm -> số từng quý."""
    if not values:
        return values
    out = list(values)
    by_year: dict[int, list[tuple[int, int]]] = {}
    for i, label in enumerate(labels):
        year, quarter = _fin_period(label)
        if year and quarter:
            by_year.setdefault(year, []).append((i, quarter))
    for year, slots in by_year.items():
        slots.sort(key=lambda s: s[1])
        if len(slots) < 2:
            continue
        # Quý ghi 0 trong khi quý sau khác 0 là dữ liệu thiếu, không phải số thật.
        for pos, (idx, _q) in enumerate(slots):
            if out[idx] in (0, 0.0) and any(
                out[j] not in (None, 0, 0.0) for j, _ in slots[pos + 1:]
            ):
                out[idx] = None
        prev = None
        for idx, _q in slots:
            cur = out[idx]
            if cur is None:
                prev = None
                continue
            if prev is not None:
                out[idx] = round(cur - prev, 3)
            prev = cur
    return out


def _fin_change(values, i, lag: int = 1):
    """% thay đổi so với kỳ cách `lag` bước; bỏ qua khi kỳ gốc âm hoặc bằng 0."""
    if not values or i - lag < 0 or i >= len(values):
        return None
    cur, base = values[i], values[i - lag]
    if cur is None or base is None or abs(base) < 1e-6 or base <= 0:
        return None
    return round((cur - base) / abs(base) * 100, 1)


def financial_anomalies(fin: dict) -> dict:
    """Danh sách dấu hiệu bất thường trên BCTC quý hoặc năm (dùng chung 1 hàm)."""
    empty = {
        "periodType": (fin or {}).get("periodType") or "QUY",
        "score": None,
        "label": "chưa đủ dữ liệu",
        "signals": [],
        "latest": {},
        "coverage": {},
        "note": FIN_ALERT_NOTE,
    }
    if not fin or not fin.get("reports"):
        return empty

    reports = fin["reports"]
    kqkd = reports.get("KQKD") or {}
    cdkt = reports.get("CDKT") or {}
    lctt = reports.get("LCTT") or {}
    period_type = fin.get("periodType") or "QUY"
    labels = list(kqkd.get("periods") or cdkt.get("periods") or [])
    if not labels:
        return empty

    series = {
        "revenue": _fin_pick(kqkd, FIN_KEYS["revenue"]),
        "profit": _fin_pick(kqkd, FIN_KEYS["profit"]),
        "gross": _fin_pick(kqkd, FIN_KEYS["gross"]),
        "receivable": _fin_pick(cdkt, FIN_KEYS["receivable"]),
        "inventory": _fin_pick(cdkt, FIN_KEYS["inventory"]),
        "cfo": _fin_pick(lctt, FIN_KEYS["cfo"]),
    }
    if period_type == "QUY":
        series["cfo"] = _fin_decumulate(series.get("cfo"), labels)

    coverage = {k: bool(v and any(x is not None for x in v)) for k, v in series.items()}
    if not coverage["revenue"] and not coverage["profit"]:
        return empty

    step = 4 if period_type == "QUY" else 1  # quý: so cùng kỳ năm trước
    signals: list[dict] = []

    def add(i, code, title, detail, severity, values=None):
        signals.append(
            {
                "period": labels[i],
                "code": code,
                "title": title,
                "detail": detail,
                "severity": severity,
                "values": values or {},
            }
        )

    for i in range(1, len(labels)):
        rev = series["revenue"]
        pro = series["profit"]
        rec = series["receivable"]
        inv = series["inventory"]
        cfo = series["cfo"]

        rev_g = _fin_change(rev, i, step) if rev else None
        if rev_g is None and rev:
            rev_g = _fin_change(rev, i, 1)
        pro_g = _fin_change(pro, i, step) if pro else None
        if pro_g is None and pro:
            pro_g = _fin_change(pro, i, 1)

        if rev_g is not None and abs(rev_g) >= 40:
            add(
                i,
                "revenue_jump",
                "Doanh thu đột biến",
                f"Doanh thu {labels[i]} {'tăng' if rev_g > 0 else 'giảm'} {abs(rev_g):.1f}% "
                f"so với {labels[i - step] if i - step >= 0 else 'kỳ trước'} — kiểm tra hợp đồng lớn, "
                f"bán tài sản hay ghi nhận một lần.",
                "cao" if abs(rev_g) >= 80 else "vừa",
                {"revenue": rev[i], "growth": rev_g},
            )

        if pro is not None and i < len(pro) and pro[i] is not None:
            prev = pro[i - step] if i - step >= 0 else None
            if prev is not None and ((prev <= 0 < pro[i]) or (pro[i] <= 0 < prev)):
                add(
                    i,
                    "profit_flip",
                    "Lợi nhuận đảo chiều",
                    f"Lợi nhuận chuyển từ {'lỗ' if prev <= 0 else 'lãi'} sang "
                    f"{'lãi' if pro[i] > 0 else 'lỗ'} ({pro[i]:.1f} tỷ) — đọc thuyết minh xem có khoản một lần.",
                    "cao",
                    {"profit": pro[i]},
                )
            elif pro_g is not None and abs(pro_g) >= 50:
                add(
                    i,
                    "profit_jump",
                    "Lợi nhuận đột biến",
                    f"Lợi nhuận {'tăng' if pro_g > 0 else 'giảm'} {abs(pro_g):.1f}% — "
                    f"so lại với doanh thu để xem lợi nhuận đến từ hoạt động chính hay khoản khác.",
                    "vừa",
                    {"profit": pro[i], "growth": pro_g},
                )

        if rec and rev and rec[i] is not None and rev[i]:
            rec_g = _fin_change(rec, i, step) or _fin_change(rec, i, 1)
            share = abs(rec[i]) / abs(rev[i]) * 100 if rev[i] else None
            if rec_g is not None and rev_g is not None and share is not None and share >= 15:
                gap = rec_g - rev_g
                if gap >= 25 and rec_g >= 20:
                    add(
                        i,
                        "receivable",
                        "Phải thu tăng nhanh hơn doanh thu",
                        f"Phải thu tăng {rec_g:.1f}% trong khi doanh thu {rev_g:+.1f}% "
                        f"(lệch {gap:.1f} điểm %); phải thu bằng {share:.0f}% doanh thu. "
                        f"Bán chịu nhiều có thể làm lợi nhuận đẹp nhưng tiền chưa về.",
                        "cao" if gap >= 50 else "vừa",
                        {"receivable": rec[i], "growth": rec_g, "share": round(share, 1)},
                    )

        if inv and rev and inv[i] is not None and rev[i]:
            inv_g = _fin_change(inv, i, step) or _fin_change(inv, i, 1)
            share = abs(inv[i]) / abs(rev[i]) * 100 if rev[i] else None
            if inv_g is not None and rev_g is not None and share is not None and share >= 15:
                gap = inv_g - rev_g
                if gap >= 25 and inv_g >= 20:
                    add(
                        i,
                        "inventory",
                        "Hàng tồn kho tăng nhanh hơn doanh thu",
                        f"Tồn kho tăng {inv_g:.1f}% trong khi doanh thu {rev_g:+.1f}% "
                        f"(lệch {gap:.1f} điểm %); tồn kho bằng {share:.0f}% doanh thu. "
                        f"Hàng ứ lại thì có nguy cơ giảm giá và chậm thu tiền.",
                        "cao" if gap >= 50 else "vừa",
                        {"inventory": inv[i], "growth": inv_g, "share": round(share, 1)},
                    )

        if cfo and pro and cfo[i] is not None and pro[i] is not None:
            c, p = cfo[i], pro[i]
            if p > 0 and c < 0:
                add(
                    i,
                    "cfo_negative",
                    "Lợi nhuận dương nhưng tiền kinh doanh âm",
                    f"Lợi nhuận {p:.1f} tỷ nhưng tiền từ hoạt động kinh doanh {c:.1f} tỷ — "
                    f"lệch pha: hàng bán chưa thu tiền hoặc tiền bị giữ ở tồn kho, phải thu.",
                    "cao",
                    {"profit": p, "cfo": c},
                )
            elif p > 0 and c >= 0 and c / p < 0.5:
                add(
                    i,
                    "cfo_weak",
                    "Dòng tiền yếu hơn lợi nhuận",
                    f"Tiền kinh doanh chỉ bằng {c / p * 100:.0f}% lợi nhuận ({c:.1f} tỷ / {p:.1f} tỷ). "
                    f"Lợi nhuận trên giấy chưa chắc đã thành tiền.",
                    "vừa",
                    {"profit": p, "cfo": c, "ratio": round(c / p, 2)},
                )

        gross = series["gross"]
        if gross and i - step >= 0 and gross[i] is not None and gross[i - step] is not None:
            m1 = gross[i] / rev[i] * 100 if rev and rev[i] else None
            m0 = gross[i - step] / rev[i - step] * 100 if rev and rev[i - step] else None
            if m1 is not None and m0 is not None and abs(m1 - m0) >= 8:
                add(
                    i,
                    "margin",
                    "Biên lợi nhuận gộp đổi mạnh",
                    f"Biên gộp {m1:.1f}% so với {m0:.1f}% cùng kỳ — chênh {m1 - m0:+.1f} điểm %. "
                    f"Xem giá bán, giá vốn hay cơ cấu sản phẩm thay đổi.",
                    "vừa",
                    {"margin": round(m1, 1), "prev_margin": round(m0, 1)},
                )

    # Giữ tối đa 5 kỳ gần nhất, mỗi kỳ 4 dấu hiệu; xếp mới nhất lên đầu.
    keep_periods = list(dict.fromkeys(labels[::-1]))[:5]
    picked: list[dict] = []
    for label in keep_periods:
        bunch = [s for s in signals if s["period"] == label]
        bunch.sort(key=lambda s: {"cao": 0, "vừa": 1, "thấp": 2}.get(s["severity"], 3))
        picked.extend(bunch[:4])

    # Mỗi loại dấu hiệu chỉ trừ điểm một lần (mức nặng nhất), tránh một lỗi
    # lặp lại nhiều kỳ làm điểm về 0.
    worst = {}
    for sig in picked:
        rank = {"cao": 0, "vừa": 1, "thấp": 2}.get(sig["severity"], 3)
        if sig["code"] not in worst or rank < worst[sig["code"]]:
            worst[sig["code"]] = rank
    score = 100
    for rank in worst.values():
        score -= {0: 18, 1: 10, 2: 5}.get(rank, 5)
    score = max(0, min(100, score))
    if score >= 80:
        label = "ổn định"
    elif score >= 60:
        label = "cần xem lại"
    elif score >= 40:
        label = "nhiều điểm cần kiểm tra"
    else:
        label = "rủi ro cao"

    last = len(labels) - 1
    latest = {}
    for key in ("revenue", "profit", "cfo", "receivable", "inventory"):
        vals = series.get(key)
        if not vals or vals[last] is None:
            continue
        latest[key] = {
            "label": FIN_LABEL[key],
            "value": vals[last],
            "growth": _fin_change(vals, last, step) if step == 4 else _fin_change(vals, last, 1),
            "yoy": _fin_change(vals, last, 4) if step == 4 else None,
        }

    return {
        "periodType": period_type,
        "period": labels[last],
        "score": score,
        "label": label,
        "signals": picked,
        "latest": latest,
        "coverage": coverage,
        "note": FIN_ALERT_NOTE,
    }


# ==================================================================
# Watchlist: lọc cổ phiếu đáng chú ý bằng học không giám sát
# ==================================================================
"""Chọn mã đáng theo dõi từ dòng tiền thật + giá + định giá + BCTC + chu kỳ ngành.

Cách làm:
1. Lấy giá 250 phiên và dòng tiền 20 phiên (khối ngoại, tự doanh) cho rổ ứng viên.
2. Tính các chỉ số có ích thực tế: cường độ mua ròng, khối lượng so bình quân,
   vị thế giá trong nền, RSI, xu hướng MA200.
3. Bỏ bớt chỉ số trùng nhau (tương quan > 0.85) — feature selection.
4. Chuẩn hoá rồi gom cụm k-means (4 nhóm) và chấm điểm bất thường bằng
   Isolation Forest (cài thuần Python, không cần sklearn).
5. Với 16 mã điểm cao nhất: thêm P/E, P/B (VNDirect) và điểm BCTC, rồi xếp lại.

Chỉ là danh sách để đọc tiếp, không phải khuyến nghị mua.
"""

WATCH_TTL = 3 * 3600
WATCH_DEEP = 16
WATCH_MAX = 80

# Ngành của từng mã trong rổ ứng viên (dùng để nối với tab chu kỳ ngành).
SYMBOL_SECTOR = {
    "ACB": "tai-chinh", "BCM": "bat-dong-san", "BID": "tai-chinh", "BVH": "tai-chinh",
    "CTG": "tai-chinh", "FPT": "cong-nghe", "GAS": "nang-luong", "GVR": "nguyen-vat-lieu",
    "HDB": "tai-chinh", "HPG": "nguyen-vat-lieu", "MBB": "tai-chinh", "MSN": "hang-hoa-thiet-yeu",
    "MWG": "hang-hoa-khong-thiet-yeu", "PLX": "nang-luong", "POW": "tien-ich",
    "SAB": "hang-hoa-thiet-yeu", "SSI": "tai-chinh", "STB": "tai-chinh", "TCB": "tai-chinh",
    "TPB": "tai-chinh", "VCB": "tai-chinh", "VHM": "bat-dong-san", "VIB": "tai-chinh",
    "VIC": "bat-dong-san", "VJC": "hang-hoa-khong-thiet-yeu", "VNM": "hang-hoa-thiet-yeu",
    "VPB": "tai-chinh", "VRE": "bat-dong-san", "LPB": "tai-chinh", "SHB": "tai-chinh",
    "AAA": "nguyen-vat-lieu", "ANV": "hang-hoa-thiet-yeu", "BMP": "nguyen-vat-lieu",
    "BSR": "nang-luong", "CII": "cong-nghiep", "CMG": "cong-nghe", "CTD": "cong-nghiep",
    "CTR": "cong-nghe", "DBC": "hang-hoa-thiet-yeu", "DCM": "nguyen-vat-lieu",
    "DGC": "nguyen-vat-lieu", "DGW": "hang-hoa-khong-thiet-yeu", "DHC": "nguyen-vat-lieu",
    "DIG": "bat-dong-san", "DPM": "nguyen-vat-lieu", "DPR": "nguyen-vat-lieu",
    "DXG": "bat-dong-san", "EIB": "tai-chinh", "FRT": "hang-hoa-khong-thiet-yeu",
    "FTS": "tai-chinh", "GEX": "cong-nghiep", "GMD": "cong-nghiep", "HAG": "hang-hoa-thiet-yeu",
    "HAH": "cong-nghiep", "HCM": "tai-chinh", "HDG": "tien-ich", "HHV": "cong-nghiep",
    "HSG": "nguyen-vat-lieu", "IDC": "bat-dong-san", "KBC": "bat-dong-san",
    "KDC": "hang-hoa-thiet-yeu", "KDH": "bat-dong-san", "KOS": "bat-dong-san",
    "LCG": "cong-nghiep", "MSB": "tai-chinh", "NKG": "nguyen-vat-lieu", "NLG": "bat-dong-san",
    "NT2": "tien-ich", "NVL": "bat-dong-san", "OCB": "tai-chinh", "PAN": "hang-hoa-thiet-yeu",
    "PC1": "cong-nghiep", "PDR": "bat-dong-san", "PET": "hang-hoa-khong-thiet-yeu",
    "PHR": "nguyen-vat-lieu", "PNJ": "hang-hoa-khong-thiet-yeu", "PVD": "nang-luong",
    "PVS": "nang-luong", "PVT": "nang-luong", "REE": "cong-nghiep", "SBT": "hang-hoa-thiet-yeu",
    "SCS": "cong-nghiep", "SHS": "tai-chinh", "SSB": "tai-chinh", "SZC": "bat-dong-san",
    "TCH": "bat-dong-san", "TNG": "hang-hoa-khong-thiet-yeu", "VCG": "cong-nghiep",
    "VCI": "tai-chinh", "VGC": "nguyen-vat-lieu", "VHC": "hang-hoa-thiet-yeu",
    "VIX": "tai-chinh", "VND": "tai-chinh", "VPI": "bat-dong-san", "VSC": "cong-nghiep",
    "PTB": "nguyen-vat-lieu", "TLG": "hang-hoa-khong-thiet-yeu", "HVN": "hang-hoa-khong-thiet-yeu",
    "CSV": "nguyen-vat-lieu", "NAF": "hang-hoa-thiet-yeu", "VTP": "cong-nghiep",
}

WATCH_CRITERIA = [
    {"key": "flow", "label": "Cường độ mua ròng", "why": "Khối ngoại và tự doanh ròng 20 phiên chia cho thanh khoản — so được giữa mã lớn và mã nhỏ."},
    {"key": "volume", "label": "Khối lượng tăng", "why": "Khối lượng 5 phiên so bình quân 50 phiên: tiền vào thường đi trước giá."},
    {"key": "range", "label": "Vị thế giá trong nền", "why": "Giá còn thấp trong nền 60 phiên mà tiền vào là dấu hiệu gom hàng; sát đỉnh thì dễ đuổi giá."},
    {"key": "trend", "label": "Xu hướng", "why": "Giá trên MA200, MA50 cắt lên MA200 và đà 3 tháng — tránh bắt dao rơi."},
    {"key": "valuation", "label": "Vùng định giá", "why": "P/E và P/B so với trung vị rổ ứng viên; chỉ tính cho mã đang có lãi."},
    {"key": "fin", "label": "BCTC ổn định", "why": "Điểm từ bộ soi bất thường BCTC — trừ điểm khi lợi nhuận, phải thu, tồn kho, dòng tiền có dấu hiệu lệch."},
    {"key": "cycle", "label": "Chu kỳ ngành", "why": "Ngành đang phục hồi hoặc mở rộng được cộng điểm, suy thoái bị trừ."},
    {"key": "ml", "label": "Học không giám sát", "why": "K-means gom 4 nhóm theo hồ sơ chỉ số; Isolation Forest đánh dấu mã có hồ sơ khác lạ so với phần còn lại."},
]

WATCH_FEATURES = [
    ("flow_pp", "Ngoại ròng 20 phiên / thanh khoản"),
    ("prop_pp", "Tự doanh ròng 20 phiên / thanh khoản"),
    ("vol_ratio", "KL 5 phiên / KL 50 phiên"),
    ("turn_ratio", "GT 5 phiên / GT 50 phiên"),
    ("range_pos", "Vị thế giá trong nền 60 phiên"),
    ("ret1m", "Tăng 1 tháng"),
    ("ret3m", "Tăng 3 tháng"),
    ("rsi14", "RSI 14"),
    ("above_ma", "Giá trên MA200"),
    ("persist", "Số phiên ngoại mua ròng / 20"),
]


def _watch_universe() -> list[str]:
    syms = list(vn30_members())
    for s in EXTRA:
        if s not in syms:
            syms.append(s)
    return syms[:WATCH_MAX]


def _watch_metrics(sym: str):
    """Giá + dòng tiền -> bộ chỉ số thô của một mã."""
    try:
        rows, _ = bars(sym, 260, False, ttl=PRICE_TTL_OFF)
    except HttpError:
        return None
    if len(rows) < 70:
        return None
    closes = [r["c"] for r in rows]
    vols = [r["v"] for r in rows]
    vals = [r["c"] * r["v"] for r in rows]

    def avg(xs, n):
        return sum(xs[-n:]) / n if len(xs) >= n else None

    vol5, vol50, val20 = avg(vols, 5), avg(vols, 50), avg(vals, 20)
    if not vol5 or not vol50 or not val20:
        return None

    flows: list[dict] = []
    try:
        flows, _ = _flow_24h(sym, 6 * 3600)
    except HttpError:
        flows = []
    last20 = flows[-20:]
    fnet = sum(r.get("foreign_net") or 0 for r in last20)
    pnet = sum(r.get("prop_net") or 0 for r in last20)
    sessions = len(last20) or 0
    turnover = val20 * sessions if sessions else None
    flow_pp = round(fnet / turnover * 100, 2) if turnover else None
    prop_pp = round(pnet / turnover * 100, 2) if turnover else None
    persist = (
        round(sum(1 for r in last20 if (r.get("foreign_net") or 0) > 0) / sessions * 100)
        if sessions
        else None
    )

    # Động lượng dòng tiền: bình quân 5 phiên gần nhất so với 15 phiên trước đó.
    f5_avg = f_prev = p5_avg = p_prev = flow_mom = prop_mom = None
    if len(flows) >= 20 and val20:
        tail5, prev15 = flows[-5:], flows[-20:-5]
        f5_avg = sum(r.get("foreign_net") or 0 for r in tail5) / 5
        p5_avg = sum(r.get("prop_net") or 0 for r in tail5) / 5
        f_prev = sum(r.get("foreign_net") or 0 for r in prev15) / 15
        p_prev = sum(r.get("prop_net") or 0 for r in prev15) / 15
        flow_mom = round((f5_avg - f_prev) / val20 * 100, 2)
        prop_mom = round((p5_avg - p_prev) / val20 * 100, 2)

    window = closes[-60:]
    hi, lo = max(window), min(window)
    range_pos = round((closes[-1] - lo) / (hi - lo) * 100, 1) if hi > lo else 50.0
    ma50 = avg(closes, 50)
    ma200 = avg(closes, 200)

    def ret(n):
        return round((closes[-1] / closes[-1 - n] - 1) * 100, 2) if len(closes) > n else None

    return {
        "symbol": sym,
        "close": round(closes[-1], 2),
        "chg1d": round((closes[-1] / closes[-2] - 1) * 100, 2) if len(closes) > 1 else None,
        "flow_pp": flow_pp,
        "prop_pp": prop_pp,
        "flow_5_avg": round(f5_avg) if f5_avg is not None else None,
        "flow_prev15": round(f_prev) if f_prev is not None else None,
        "flow_mom": flow_mom,
        "prop_5_avg": round(p5_avg) if p5_avg is not None else None,
        "prop_prev15": round(p_prev) if p_prev is not None else None,
        "prop_mom": prop_mom,
        "vol_ratio": round(vol5 / vol50, 2),
        "turn_ratio": round((avg(vals, 5) or 0) / (avg(vals, 50) or 1), 2),
        "range_pos": range_pos,
        "ret1m": ret(21),
        "ret3m": ret(63),
        "rsi14": _rsi(closes),
        "above_ma": 1.0 if (ma200 and closes[-1] > ma200) else 0.0,
        "ma_stack": 1.0 if (ma50 and ma200 and ma50 > ma200) else 0.0,
        "persist": float(persist or 0),
        "foreign_net_20": fnet,
        "prop_net_20": pnet,
        "val20": val20,
        "days": len(closes),
        "as_of": rows[-1]["date"],
    }


def _watch_accum(item: dict):
    """Điểm 0-100 cho dấu hiệu gom hàng, kèm lý do đọc được."""
    reasons: list[str] = []
    score = 0.0

    flow = item.get("flow_pp")
    if flow is not None:
        x = max(-5.0, min(5.0, flow)) / 5.0
        score += 15 + 15 * x
        if flow >= 1:
            reasons.append(f"Khối ngoại mua ròng {flow:.1f}% thanh khoản 20 phiên")
        elif flow <= -1:
            reasons.append(f"Khối ngoại bán ròng {abs(flow):.1f}% thanh khoản 20 phiên")
    prop = item.get("prop_pp")
    if prop is not None:
        x = max(-4.0, min(4.0, prop)) / 4.0
        score += 5 + 5 * x
        if prop >= 1:
            reasons.append(f"Tự doanh mua ròng {prop:.1f}% thanh khoản")

    # Động lượng dòng tiền ngoại: 5 phiên gần nhất so với 15 phiên trước.
    mom = item.get("flow_mom")
    prev, now = item.get("flow_prev15"), item.get("flow_5_avg")
    if mom is not None:
        if prev is not None and now is not None and prev < 0 and now > 0 and mom >= 0.5:
            score += 8
            reasons.append("Khối ngoại đảo chiều: 15 phiên trước bán ròng, 5 phiên gần nhất mua ròng")
        elif mom >= 1.0:
            score += 3
            reasons.append(f"Khối ngoại mua mạnh dần ({mom:.1f}% thanh khoản mỗi phiên)")

    vr = item.get("vol_ratio") or 1.0
    x = max(-1.0, min(1.0, math.log(vr) / math.log(2))) if vr > 0 else 0.0
    score += 7.5 + 7.5 * x
    if vr >= 1.3:
        reasons.append(f"Khối lượng 5 phiên gấp {vr:.1f} lần bình quân 50 phiên")

    pos = item.get("range_pos")
    if pos is not None:
        x = max(-1.0, min(1.0, 1 - 2 * pos / 100))
        score += 7.5 + 7.5 * x
        if pos <= 35:
            reasons.append(f"Giá ở {pos:.0f}% nền 60 phiên — còn thấp")

    if item.get("above_ma"):
        score += 5
    if item.get("ma_stack"):
        score += 5
        reasons.append("MA50 nằm trên MA200")
    if (item.get("ret3m") or 0) > 0:
        score += 5

    rsi = item.get("rsi14")
    if rsi is not None:
        if 40 <= rsi <= 65:
            score += 10
        elif 30 <= rsi < 40 or 65 < rsi <= 75:
            score += 5
        if rsi > 75:
            reasons.append(f"RSI {rsi:.0f} — đã nóng, dễ điều chỉnh")

    score += (item.get("persist") or 0) / 100 * 5
    return round(max(0.0, min(100.0, score)), 1), reasons


def _watch_matrix(items: list[dict], names: list[str]):
    """Chuẩn hoá robust: (v - trung vị) / IQR; IQR = 0 thì dùng sd rồi 1.0.

    Dùng trung vị và khoảng tứ phân vị thay trung bình/độ lệch chuẩn để một mã
    có giao dịch đột biến không kéo lệch cả cột (hay gặp ở thị trường Việt Nam).
    """
    cols = []
    for name in names:
        raw = [float(it[name]) if it.get(name) is not None else None for it in items]
        known = [v for v in raw if v is not None]
        med = statistics.median(known) if known else 0.0
        filled = [med if v is None else v for v in raw]
        iqr = 0.0
        if len(filled) >= 4:
            q1, _q2, q3 = statistics.quantiles(filled, n=4)
            iqr = q3 - q1
        scale = iqr if iqr > 0 else (statistics.pstdev(filled) or 1.0)
        if not scale:
            scale = 1.0
        cols.append([(v - med) / scale for v in filled])
    return [[cols[j][i] for j in range(len(names))] for i in range(len(items))]


def _watch_corr(a: list[float], b: list[float]) -> float:
    n = len(a)
    if n < 3:
        return 0.0
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a) ** 0.5
    vb = sum((y - mb) ** 2 for y in b) ** 0.5
    if not va or not vb:
        return 0.0
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (va * vb)


def _watch_select(names: list[str], z: list[list[float]], limit: float = 0.85):
    """Bỏ chỉ số trùng nhau: giữ chỉ số đứng trước, bỏ chỉ số tương quan cao với nó."""
    keep: list[int] = []
    dropped: list[dict] = []
    for j, name in enumerate(names):
        col = [row[j] for row in z]
        clash = None
        for k in keep:
            r = _watch_corr(col, [row[k] for row in z])
            if abs(r) >= limit:
                clash = (names[k], r)
                break
        if clash:
            dropped.append({"feature": name, "same_as": clash[0], "r": round(clash[1], 2)})
        else:
            keep.append(j)
    return [names[j] for j in keep], dropped


def _watch_kmeans(z: list[list[float]], k: int = 4, iters: int = 60, seed: int = 11):
    import random

    rnd = random.Random(seed)
    n = len(z)
    if not n:
        return []
    k = max(1, min(k, n))
    centers = [list(z[rnd.randrange(n)])]
    while len(centers) < k:
        dist = []
        for row in z:
            dist.append(min(sum((a - b) ** 2 for a, b in zip(row, c)) for c in centers))
        total = sum(dist) or 1.0
        pick, acc = rnd.random() * total, 0.0
        chosen = None
        for i, d in enumerate(dist):
            acc += d
            if acc >= pick:
                chosen = i
                break
        centers.append(list(z[chosen if chosen is not None else rnd.randrange(n)]))
    labels = [0] * n
    for _ in range(iters):
        changed = False
        for i, row in enumerate(z):
            best = min(
                range(len(centers)),
                key=lambda c: sum((a - b) ** 2 for a, b in zip(row, centers[c])),
            )
            if labels[i] != best:
                labels[i] = best
                changed = True
        for c in range(len(centers)):
            pts = [z[i] for i in range(n) if labels[i] == c]
            if pts:
                centers[c] = [sum(p[j] for p in pts) / len(pts) for j in range(len(pts[0]))]
        if not changed:
            break
    return labels


def _watch_iforest(z: list[list[float]], trees: int = 60, sample: int = 64, seed: int = 7):
    """Isolation Forest thuần Python -> điểm 0-100, càng cao càng khác phần còn lại."""
    import random

    rnd = random.Random(seed)
    n = len(z)
    if n < 12:
        return [50.0] * n
    dim = len(z[0])
    size = min(sample, n)

    def build(pts, depth, limit):
        if depth >= limit or len(pts) <= 2:
            return ("leaf", len(pts))
        j = rnd.randrange(dim)
        vals = [p[j] for p in pts]
        lo, hi = min(vals), max(vals)
        if lo == hi:
            return ("leaf", len(pts))
        cut = lo + (hi - lo) * rnd.random()
        left = [p for p in pts if p[j] < cut]
        right = [p for p in pts if p[j] >= cut]
        return ("split", j, cut, build(left, depth + 1, limit), build(right, depth + 1, limit))

    def depth_of(node, point):
        depth = 0
        while node[0] == "split":
            _, j, cut, left, right = node
            node = left if point[j] < cut else right
            depth += 1
        size_leaf = node[1]
        if size_leaf <= 1:
            return depth
        harmonic = math.log(size_leaf - 1) + 0.5772156649
        return depth + 2 * harmonic - 2 * (size_leaf - 1) / size_leaf

    limit = max(2, int(math.ceil(math.log(size, 2))))
    forest = [build(rnd.sample(z, size), 0, limit) for _ in range(trees)]
    harmonic = math.log(size - 1) + 0.5772156649 if size > 2 else 1.0
    norm = 2 * harmonic - 2 * (size - 1) / size
    out = []
    for point in z:
        avg = sum(depth_of(t, point) for t in forest) / len(forest)
        raw = 2 ** (-(avg / norm)) if norm else 0.5
        out.append(round(max(0.0, min(1.0, raw)) * 100, 1))
    return out


def _watch_enrich(sym: str):
    """Định giá + điểm BCTC cho nhóm mã điểm cao."""
    pe = pb = None
    try:
        row = _ratio(sym, RATIO_CODES["pe"], VAL_TTL)
        pe = row.get("value") if row else None
    except HttpError:
        pe = None
    try:
        row = _ratio(sym, RATIO_CODES["pb"], VAL_TTL)
        pb = row.get("value") if row else None
    except HttpError:
        pb = None
    fin_score, fin_label = None, None
    try:
        data, _ = statements(sym, "QUY")
        alerts = financial_anomalies(data)
        fin_score, fin_label = alerts.get("score"), alerts.get("label")
    except HttpError:
        pass
    return {"pe": round(pe, 2) if pe and pe > 0 else None,
            "pb": round(pb, 2) if pb and pb > 0 else None,
            "fin_score": fin_score, "fin_label": fin_label}


def _watch_cycle_map() -> dict:
    """Ngành -> pha chu kỳ + tín hiệu (lấy từ bộ tính sẵn của tab Ngành)."""
    try:
        data, _ = cycle_overview()
    except HttpError:
        return {}
    return {
        r["slug"]: {
            "stage": r.get("stage"),
            "stage_label": r.get("stage_label"),
            "signal": r.get("signal"),
            "signal_label": r.get("signal_label"),
            "score": r.get("score"),
        }
        for r in data.get("sectors") or []
    }


def _watch_cycle_bonus(stage: str | None) -> float:
    return {"recovery": 8.0, "expansion": 5.0, "sideway": 0.0,
            "slowdown": -3.0, "contraction": -6.0}.get(stage or "", 0.0)


def watchlist(ttl: int = WATCH_TTL):
    """Bảng theo dõi: lọc, gom cụm, xếp hạng (cache 3 giờ)."""

    def fetch():
        universe = _watch_universe()
        raw: list[dict] = []
        with ThreadPoolExecutor(max_workers=8) as ex:
            for item in ex.map(_watch_metrics, universe):
                if item:
                    raw.append(item)
        if len(raw) < 8:
            raise HttpError("Không lấy đủ dữ liệu giá/dòng tiền cho watchlist")

        for item in raw:
            item["accum"], item["reasons"] = _watch_accum(item)

        names = [n for n, _ in WATCH_FEATURES]
        z_all = _watch_matrix(raw, names)
        used, dropped = _watch_select(names, z_all)
        idx = [names.index(n) for n in used]
        z = [[row[j] for j in idx] for row in z_all]

        labels = _watch_kmeans(z, 4)
        unusual = _watch_iforest(z)

        # Nhóm k-means xếp hạng theo điểm gom hàng trung bình của nhóm.
        means = {}
        for lab in set(labels):
            pts = [raw[i]["accum"] for i in range(len(raw)) if labels[i] == lab]
            means[lab] = sum(pts) / len(pts)
        order = sorted(means, key=lambda k: means[k], reverse=True)
        # Tên cụm chỉ để phân nhóm vô giám sát, không phải xếp hạng đầu tư.
        cluster_names = ["A · hồ sơ mạnh", "B · khá", "C · trung tính", "D · yếu"]
        cluster_of = {lab: cluster_names[min(i, 3)] for i, lab in enumerate(order)}

        cycles = _watch_cycle_map()
        for i, item in enumerate(raw):
            item["cluster"] = cluster_of[labels[i]]
            item["iforest"] = unusual[i]
            sector = SYMBOL_SECTOR.get(item["symbol"])
            info = cycles.get(sector or "") or {}
            item["sector"] = sector
            item["sector_name"] = next(
                (g["name"] for g in CYCLE_SECTORS if g["slug"] == sector), None
            )
            item["stage"] = info.get("stage")
            item["stage_label"] = info.get("stage_label")
            item["signal"] = info.get("signal")
            item["signal_label"] = info.get("signal_label")
            item["cycle_bonus"] = _watch_cycle_bonus(item["stage"])
            item["provisional"] = item["accum"] + item["cycle_bonus"]

        # Đào sâu nhóm dẫn đầu: định giá + BCTC.
        raw.sort(key=lambda x: x["provisional"], reverse=True)
        deep = raw[:WATCH_DEEP]
        enrich = {}
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = {it["symbol"]: ex.submit(_watch_enrich, it["symbol"]) for it in deep}
            for sym, fut in futs.items():
                try:
                    enrich[sym] = fut.result()
                except Exception:
                    enrich[sym] = {}

        pe_vals = [e["pe"] for e in enrich.values() if e.get("pe")]
        pb_vals = [e["pb"] for e in enrich.values() if e.get("pb")]
        pe_med = statistics.median(pe_vals) if pe_vals else None
        pb_med = statistics.median(pb_vals) if pb_vals else None

        for item in raw:
            ex_info = enrich.get(item["symbol"]) or {}
            item.update({k: ex_info.get(k) for k in ("pe", "pb", "fin_score", "fin_label")})
            value_parts = []
            if item["pe"] and pe_med:
                value_parts.append(max(0.0, min(1.0, item["pe"] / pe_med)))
            if item["pb"] and pb_med:
                value_parts.append(max(0.0, min(1.0, item["pb"] / pb_med)))
            item["value_score"] = (
                round(100 - sum(value_parts) / len(value_parts) * 100, 1) if value_parts else None
            )
            value = item["value_score"] if item["value_score"] is not None else 50.0
            fin = item["fin_score"] if item["fin_score"] is not None else 50.0
            item["score"] = round(0.6 * item["accum"] + 0.2 * value + 0.2 * fin, 1)
            if item["pe"] and pe_med and item["pe"] <= pe_med:
                item["reasons"].append(f"P/E {item['pe']:.1f} thấp hơn trung vị nhóm ({pe_med:.1f})")
            if item["fin_score"] is not None and item["fin_score"] >= 70:
                item["reasons"].append(f"BCTC điểm {item['fin_score']}/100 — {item['fin_label']}")
            if item["stage"] in ("recovery", "expansion"):
                item["reasons"].append(
                    f"Ngành {item['sector_name'] or ''}: {item['stage_label']} · {item['signal_label']}"
                )

        raw.sort(key=lambda x: x["score"], reverse=True)
        items = []
        for rank, item in enumerate(raw, 1):
            if rank <= 5:
                group = "high"
            elif rank <= 15:
                group = "watch"
            else:
                group = "rest"
            items.append({
                "rank": rank,
                "group": group,
                "symbol": item["symbol"],
                "sector": item["sector"],
                "sector_name": item["sector_name"],
                "stage": item["stage"],
                "stage_label": item["stage_label"],
                "signal": item["signal"],
                "signal_label": item["signal_label"],
                "close": item["close"],
                "chg1d": item["chg1d"],
                "ret1m": item["ret1m"],
                "ret3m": item["ret3m"],
                "rsi14": item["rsi14"],
                "vol_ratio": item["vol_ratio"],
                "range_pos": item["range_pos"],
                "flow_pp": item["flow_pp"],
                "prop_pp": item["prop_pp"],
                "foreign_net_20": item["foreign_net_20"],
                "prop_net_20": item["prop_net_20"],
                "pe": item["pe"],
                "pb": item["pb"],
                "fin_score": item["fin_score"],
                "fin_label": item["fin_label"],
                "accum": item["accum"],
                "value_score": item["value_score"],
                "iforest": item["iforest"],
                "cluster": item["cluster"],
                "score": item["score"],
                "deep": item["symbol"] in enrich,
                "reasons": item["reasons"][:4],
            })
        items = items[:40]

        return {
            "as_of": max((it.get("as_of") or "") for it in raw) or None,
            "universe": len(universe),
            "scanned": len(raw),
            "deep_count": len(enrich),
            "criteria": WATCH_CRITERIA,
            "features": {
                "used": used,
                "dropped": dropped,
                "all": [{"key": k, "label": lb} for k, lb in WATCH_FEATURES],
            },
            "groups": [
                {"key": "high", "label": "Ưu tiên cao", "note": "Điểm từ 65: dòng tiền, kỹ thuật, định giá và BCTC cùng ủng hộ."},
                {"key": "watch", "label": "Đáng theo dõi", "note": "Điểm 55-65: có vài tín hiệu tốt, cần thêm 1-2 tuần xác nhận."},
                {"key": "rest", "label": "Tham khảo", "note": "Điểm dưới 55: tín hiệu chưa rõ hoặc đã nóng."},
            ],
            "items": items,
            "method": (
                "Giá 250 phiên và dòng tiền khối ngoại/tự doanh 20 phiên từ nguồn công khai. "
                "Chỉ số được chuẩn hoá, bỏ chỉ số trùng (tương quan > 0.85), gom 4 cụm bằng k-means "
                "và chấm bất thường bằng Isolation Forest. 16 mã điểm cao nhất được thêm P/E, P/B "
                "và điểm BCTC. Điểm cuối = 60% tín hiệu gom hàng + 20% định giá + 20% BCTC."
            ),
            "caveats": [
                "Dòng tiền khối ngoại/tự doanh là số đã khớp trong 20 phiên gần nhất, không phải lệnh đang chờ.",
                "P/E, P/B lấy bản mới nhất của VNDirect, có thể chậm vài tuần so với giá hôm nay.",
                "K-means và Isolation Forest chỉ xếp nhóm theo số liệu quá khứ; nhóm đẹp không bảo đảm giá tăng.",
                "Danh sách để đọc tiếp, không phải khuyến nghị mua bán.",
            ],
        }

    value, meta = cached("watchlist_v1", ttl, fetch)
    return value, meta


# ==================================================================
# ETF: chỉ số đặc thù + chấm điểm, chọn lọc đặc trưng
# ==================================================================
"""Đo chất lượng quỹ ETF bằng số liệu tính được từ giá thật:

- Sai số bám chỉ số (tracking error, năm hoá, 60 phiên) — càng thấp càng tốt.
- Chênh lệch lợi suất 1 năm so chỉ số (tracking difference).
- Phí quản lý công bố của từng quỹ.
- Thanh khoản 20 phiên, đà 3 tháng, biến động 60 phiên.

Chấm điểm theo z-score, bỏ chỉ số trùng nhau. Chỉ số tham chiếu ở đây là chỉ số
giá (VN30 / VN-Index), không phải chỉ số tổng thu nhập, nên TE cao hơn số quỹ công bố
khoảng bằng tỷ suất cổ tức của rổ (khoảng 1,5-2%/năm).
"""

ETF_FEES = {
    "E1VFVN30": 0.65,
    "FUEVFVND": 0.80,
    "FUESSVFL": 0.65,
    "FUEVN100": 0.67,
    "FUESSV30": 0.55,
    "FUEMAV30": 0.60,
    "FUEKIV30": 0.55,
}

ETF_METRICS = [
    ("te", "Sai số bám chỉ số (TE)", "thấp tốt", "Độ lệch chuẩn của chênh lệch lợi suất ngày so chỉ số, năm hoá 60 phiên. Càng thấp quỹ càng bám sát chỉ số."),
    ("td", "Chênh lệch 1 năm", "cao tốt", "Lợi suất quỹ trừ lợi suất chỉ số trong 250 phiên, đơn vị điểm phần trăm."),
    ("cost", "Phí quản lý", "thấp tốt", "Phí quản lý công bố, % NAV mỗi năm, trích từ tài sản quỹ."),
    ("liq", "Thanh khoản", "cao tốt", "Giá trị khớp bình quân 20 phiên — quỹ càng lớn càng dễ mua bán."),
    ("mom", "Đà 3 tháng", "cao tốt", "Lợi suất 63 phiên gần nhất."),
    ("vol", "Biến động", "thấp tốt", "Độ lệch chuẩn lợi suất ngày, năm hoá 60 phiên — mức rủi ro ngắn hạn."),
]

ETF_METRIC_LABEL = {k: lb for k, lb, _dir, _why in ETF_METRICS}


def _etf_quality(rows: list[dict], bench_rows: list[dict], fee):
    """TE, tracking difference, biến động, đà — tính từ chuỗi giá thật."""
    if not rows or not bench_rows:
        return {}
    bench = {r["date"]: r["c"] for r in bench_rows}
    pairs = [(r["date"], r["c"], bench[r["date"]]) for r in rows if bench.get(r["date"])]
    if len(pairs) < 70:
        return {}
    fund_ret, bench_ret = [], []
    for i in range(1, len(pairs)):
        f0, f1 = pairs[i - 1][1], pairs[i][1]
        b0, b1 = pairs[i - 1][2], pairs[i][2]
        if f0 and b0:
            fund_ret.append(f1 / f0 - 1)
            bench_ret.append(b1 / b0 - 1)
    diffs = [a - b for a, b in zip(fund_ret, bench_ret)]
    window = diffs[-60:]
    te = statistics.pstdev(window) * math.sqrt(252) * 100 if len(window) > 20 else None
    vol = statistics.pstdev(fund_ret[-60:]) * math.sqrt(252) * 100 if len(fund_ret) > 20 else None

    def total_return(seq):
        if len(seq) < 2:
            return None
        return (seq[-1] / seq[0] - 1) * 100

    fund_slice = [p[1] for p in pairs[-251:]]
    bench_slice = [p[2] for p in pairs[-251:]]
    td = None
    if len(fund_slice) >= 120:
        fr, br = total_return(fund_slice), total_return(bench_slice)
        if fr is not None and br is not None:
            td = fr - br
    mom = total_return([p[1] for p in pairs[-64:]])
    return {
        "te": round(te, 2) if te is not None else None,
        "td": round(td, 2) if td is not None else None,
        "cost": fee,
        "vol": round(vol, 2) if vol is not None else None,
        "mom": round(mom, 2) if mom is not None else None,
        "sessions": len(pairs),
    }


# Chỉ số tham chiếu có sẵn trong nguồn mở. Quỹ không có chỉ số tương ứng thì
# không tính sai số bám chỉ số (so với VN-Index sẽ sai bản chất).
ETF_BENCH = {
    "E1VFVN30": "VN30",
    "FUESSV30": "VN30",
    "FUEMAV30": "VN30",
    "FUEKIV30": "VN30",
    "FUEVN100": "VN100",
}

# Quỹ đóng, không phải ETF hoán đổi danh mục -> không chấm chung.
ETF_CLOSED = {"FUCTVGF3", "FUCTVGF4", "FUCTVGF5"}


def etf_ranking(ttl: int = 1800):
    """Chấm điểm quỹ: chọn đặc trưng, chuẩn hoá, cộng điểm, xếp nhóm."""

    def fetch():
        bench_cache: dict[str, list[dict]] = {}
        for code in set(ETF_BENCH.values()) | {"VNINDEX"}:
            try:
                rows, _ = bars(code, 400, True, ttl=PRICE_TTL)
            except HttpError:
                rows = []
            bench_cache[code] = rows
        bench_metrics = metrics(bench_cache.get("VNINDEX") or [], True) or {}

        items = []

        def load(item):
            if item["symbol"] in ETF_CLOSED:
                return None
            try:
                rows, meta = bars(item["symbol"], 400, False, ttl=PRICE_TTL)
            except HttpError:
                return None
            m = metrics(rows)
            if not m:
                return None
            bench_code = ETF_BENCH.get(item["symbol"])
            quality = (
                _etf_quality(rows, bench_cache.get(bench_code) or [], ETF_FEES.get(item["symbol"]))
                if bench_code
                else {}
            )
            quality["cost"] = ETF_FEES.get(item["symbol"])
            quality["bench"] = bench_code
            quality["bench_note"] = (
                None
                if bench_code
                else "Nguồn mở chỉ có VN30, VN100 và VN-Index; quỹ này theo chỉ số khác nên không tính sai số bám chỉ số."
            )
            return {
                **item,
                **{k: m[k] for k in ("date", "close", "chg1d", "ret1m", "ret3m", "ytd", "vol20", "val20")},
                "quality": quality,
                "meta": meta,
            }

        with ThreadPoolExecutor(max_workers=6) as ex:
            for got in ex.map(load, ETFS):
                if got:
                    items.append(got)

        if not items:
            raise HttpError("Không lấy được dữ liệu ETF")

        names = [k for k, _lb, _d, _w in ETF_METRICS]
        for it in items:
            for k in names:
                it[k] = (it["quality"] or {}).get(k)

        cols = {}
        for k in names:
            vals = [it[k] for it in items if it.get(k) is not None]
            if len(vals) < 3:
                continue
            mu = sum(vals) / len(vals)
            sd = statistics.pstdev(vals) or 1.0
            cols[k] = (mu, sd)

        present = [k for k in names if k in cols]
        z = []
        for it in items:
            row = []
            for k in present:
                mu, sd = cols[k]
                val = it[k] if it.get(k) is not None else mu
                row.append((val - mu) / sd)
            z.append(row)
        used, dropped = _watch_select(present, z, 0.85)
        direction = {k: d for k, _lb, d, _w in ETF_METRICS}

        comp = []
        for i, _it in enumerate(items):
            parts = []
            for k in used:
                raw = z[i][present.index(k)]
                parts.append(raw if direction[k] == "cao tốt" else -raw)
            comp.append(sum(parts) / len(parts) if parts else 0.0)
        mu = sum(comp) / len(comp)
        sd = statistics.pstdev(comp) or 1.0
        for i, it in enumerate(items):
            it["score"] = round(max(0.0, min(100.0, 50 + 15 * (comp[i] - mu) / sd)), 1)

        items.sort(key=lambda x: x["score"], reverse=True)
        for rank, it in enumerate(items, 1):
            it["rank"] = rank
            if it["score"] >= 62:
                it["group"], it["group_label"] = "high", "Đáng chú ý"
            elif it["score"] >= 45:
                it["group"], it["group_label"] = "watch", "Theo dõi"
            else:
                it["group"], it["group_label"] = "low", "Ít ưu tiên"

        return {
            "benchmark": {
                "symbol": "VNINDEX",
                "ytd": bench_metrics.get("ytd"),
                "ret1m": bench_metrics.get("ret1m"),
            },
            "etfs": items,
            "excluded": sorted(ETF_CLOSED),
            "metrics": [{"key": k, "label": lb, "direction": d, "why": w} for k, lb, d, w in ETF_METRICS],
            "features": {
                "used": [ETF_METRIC_LABEL[k] for k in used],
                "dropped": [
                    {"feature": ETF_METRIC_LABEL.get(d["feature"], d["feature"]),
                     "same_as": ETF_METRIC_LABEL.get(d["same_as"], d["same_as"]),
                     "r": d["r"]}
                    for d in dropped
                ],
            },
            "method": (
                "Chỉ số đặc thù tính từ chuỗi giá thật. Mỗi chỉ số được chuẩn hoá (z-score), "
                "bỏ chỉ số trùng nhau, rồi cộng điểm theo hướng tốt/xấu. "
                "Điểm 50 là mức trung bình của nhóm quỹ đang xét."
            ),
            "caveats": [
                "Sai số bám chỉ số tính từ giá khớp trên sàn, không phải NAV; vì thế cao hơn số quỹ công bố và có cả phần chênh lệch giá so với giá trị tài sản ròng.",
                "Chưa có NAV và iNAV công bố theo ngày bằng nguồn mở, nên tab không hiện chênh lệch giá/NAV.",
                "Phí quản lý là số công bố của quỹ, không phải tổng chi phí (TER).",
                "Quỹ đóng (FUCTVGF) không được chấm vì không phải ETF hoán đổi danh mục.",
            ],
            "generatedAt": datetime.now(VN_TZ).isoformat(timespec="seconds"),
        }

    value, meta = cached("etf_rank_v2", ttl, fetch)
    return value, meta


# ==================================================================
# FastAPI app
# ==================================================================
"""API cho web theo dõi cổ phiếu / ETF / ngành / vĩ mô."""




ROOT = _HERE
STATIC = os.path.join(ROOT, "static")
VN_TZ = timezone(timedelta(hours=7))

app = FastAPI(title="VN Market Terminal", docs_url=None, redoc_url=None)


# ------------------------------------------------------------------ helpers
def _bars(symbol: str, days: int, is_index: bool):
    try:
        return bars(symbol, days, is_index)
    except HttpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _is_index(symbol: str) -> bool:
    return symbol.upper() in {i["symbol"] for i in INDICES}


def _quote(symbol: str, days: int = 400):
    symbol = symbol.upper()
    is_index = _is_index(symbol)
    rows, meta = _bars(symbol, days, is_index)
    m = metrics(rows, is_index)
    if not m:
        raise HTTPException(status_code=404, detail=f"Không có dữ liệu giá cho {symbol}")
    m["symbol"] = symbol
    m["is_index"] = is_index
    return rows, m, meta


# ------------------------------------------------------------------ routes
@app.get("/api/meta")
def api_meta():
    listed = _listed()
    return {
        "vn30": vn30_members(),
        "extra": EXTRA,
        "etfs": ETFS,
        "indices": INDICES,
        "sectors": SECTOR_GROUPS,
        "universe": {
            "count": len(listed),
            "source": "VNDirect (HOSE + HNX + UPCOM)" if listed else "danh sách cố định",
        },
        "serverTime": datetime.now(VN_TZ).isoformat(timespec="seconds"),
    }


@app.get("/api/overview")
def api_overview():
    def idx(item):
        try:
            rows, meta = bars(item["symbol"], 400, True)
        except HttpError:
            return None
        m = metrics(rows, True)
        if not m:
            return None
        m.update({"symbol": item["symbol"], "name": item["name"]})
        m["spark"] = series(rows, 60)
        m["meta"] = meta
        return m

    with ThreadPoolExecutor(max_workers=4) as ex:
        indices = list(ex.map(idx, INDICES))
        mkt_f = ex.submit(market_snapshot)

    try:
        sector_data, sector_meta = overview()
        groups = sorted(
            [g for g in sector_data["groups"] if g.get("chg1d") is not None],
            key=lambda g: g.get("chg1d") or 0,
            reverse=True,
        )
    except HttpError:
        groups, sector_meta = [], None

    try:
        macro_items, macro_meta = headline()
    except HttpError:
        macro_items, macro_meta = [], None

    try:
        fx, fx_meta = fx_rates()
        usd = next((r for r in fx.get("rates", []) if r["code"] == "USD"), None)
    except HttpError:
        usd, fx_meta = None, None

    market_snap, market_meta = mkt_f.result()
    return {
        "indices": [i for i in indices if i],
        "market": market_snap,
        "marketMeta": market_meta,
        "sectors": {
            "top": groups[:5],
            "bottom": groups[-5:][::-1],
            "meta": sector_meta,
        },
        "macro": {"items": macro_items, "meta": macro_meta},
        "fx": {"usd": usd, "meta": fx_meta},
        "generatedAt": datetime.now(VN_TZ).isoformat(timespec="seconds"),
    }


@app.get("/api/stock/{symbol}")
def api_stock(symbol: str, days: int = Query(400, ge=60, le=3000), with_fin: bool = True):
    rows, m, meta = _quote(symbol, days)
    symbol = symbol.upper()
    is_etf = symbol in ETF_SYMBOLS

    with ThreadPoolExecutor(max_workers=5) as ex:
        f_flow = ex.submit(investor_flow, symbol)
        f_pt = ex.submit(putthrough, symbol)
        f_fin = ex.submit(statements, symbol, "QUY") if (with_fin and not m["is_index"] and not is_etf) else None
        f_val = ex.submit(valuation, symbol) if (not m["is_index"] and not is_etf) else None

        try:
            flow_rows, flow_meta = f_flow.result()
        except HttpError:
            flow_rows, flow_meta = [], None
        try:
            pt_rows, pt_meta = f_pt.result()
        except HttpError:
            pt_rows, pt_meta = [], None
        fin, fin_meta = None, None
        if f_fin is not None:
            try:
                fin, fin_meta = f_fin.result()
            except HttpError:
                pass
        val, val_meta = None, None
        if f_val is not None:
            try:
                val, val_meta = f_val.result()
            except HttpError:
                pass

    flow_60 = flow_rows[-60:]
    pt_60 = pt_rows[-60:]
    return {
        "symbol": symbol,
        "quote": m,
        "bars": series(rows, days),
        "candles": candlesticks(rows, days),
        "flows": flow_60,
        "flow_summary": {
            "foreign_net_5": sum(r["foreign_net"] or 0 for r in flow_rows[-5:]),
            "foreign_net_20": sum(r["foreign_net"] or 0 for r in flow_rows[-20:]),
            "prop_net_5": sum(r["prop_net"] or 0 for r in flow_rows[-5:]),
            "prop_net_20": sum(r["prop_net"] or 0 for r in flow_rows[-20:]),
            "foreign_total": sum(r["foreign_net"] or 0 for r in flow_rows),
            "prop_total": sum(r["prop_net"] or 0 for r in flow_rows),
            "sessions": len(flow_rows),
        },
        "putthrough": pt_60,
        "putthrough_summary": {
            "value_5": sum(r["pt_value"] or 0 for r in pt_rows[-5:]),
            "value_20": sum(r["pt_value"] or 0 for r in pt_rows[-20:]),
            "sessions": len(pt_rows),
            "last": pt_rows[-1] if pt_rows else None,
        },
        "financials": fin,
        "valuation": val,
        "meta": {"price": meta, "flow": flow_meta, "putthrough": pt_meta,
                 "financials": fin_meta, "valuation": val_meta},
        "is_etf": is_etf,
    }


@app.get("/api/financials/{symbol}")
def api_financials(symbol: str, type: str = Query("QUY", pattern="^(QUY|NAM)$")):
    """BCTC theo quý (8 quý) hoặc theo năm (10 năm)."""
    symbol = symbol.upper()
    if symbol in ETF_SYMBOLS or _is_index(symbol):
        raise HTTPException(status_code=400, detail="Chỉ áp dụng cho cổ phiếu")
    try:
        data, meta = statements(symbol, type)
    except HttpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {**data, "meta": meta}


@app.get("/api/news")
def api_news(limit: int = Query(45, ge=10, le=120)):
    try:
        data, meta = news(limit)
    except HttpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {**data, "meta": meta, "latest": latest_time(data)}


@app.get("/api/etf")
def api_etf():
    bench_rows, _ = bars("VNINDEX", 400, True)
    bench = metrics(bench_rows, True) or {}

    def load(item):
        try:
            rows, meta = bars(item["symbol"], 400, False)
        except HttpError:
            return None
        m = metrics(rows)
        if not m:
            return None
        return {
            **item,
            **{k: m[k] for k in ("date", "close", "chg1d", "ret1w", "ret1m", "ret3m", "ytd", "vol20", "val20")},
            "vs_market": round((m.get("ytd") or 0) - (bench.get("ytd") or 0), 2),
            "spark": series(rows, 60),
            "meta": meta,
        }

    with ThreadPoolExecutor(max_workers=6) as ex:
        items = [x for x in ex.map(load, ETFS) if x]
    items.sort(key=lambda x: x.get("val20") or 0, reverse=True)
    return {
        "benchmark": {"symbol": "VNINDEX", "ytd": bench.get("ytd"), "ret1m": bench.get("ret1m")},
        "etfs": items,
        "generatedAt": datetime.now(VN_TZ).isoformat(timespec="seconds"),
    }


@app.get("/api/etf/{symbol}")
def api_etf_detail(symbol: str, days: int = Query(400, ge=60, le=3000)):
    rows, m, meta = _quote(symbol, days)
    bench_rows, bmeta = bars("VNINDEX", days, True)
    return {
        "symbol": symbol.upper(),
        "quote": m,
        "bars": series(rows, days),
        "benchmark": {
            "symbol": "VNINDEX",
            "series": normalized(bench_rows, days),
            "meta": bmeta,
        },
        "self_series": normalized(rows, days),
        "meta": meta,
    }


@app.get("/api/sectors")
def api_sectors():
    data, meta = overview()
    return {**data, "meta": meta}


@app.get("/api/sectors/{slug}")
def api_sector_detail(slug: str):
    try:
        data, meta = detail(slug)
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


@app.get("/api/macro")
def api_macro():
    data, meta = snapshot()
    fx, fx_meta = fx_rates()
    # Dự báo là phần thêm: nguồn phụ lỗi thì tab vĩ mô vẫn hiện số chính thức.
    try:
        series, _ = macro_series()
        by_series = (series or {}).get("series") or {}
        forecast = build_forecast(
            {i["id"]: i for i in data.get("indicators", []) if i.get("id")},
            by_series,
        )
        charts = chart_series(by_series)
    except Exception:
        forecast = {"rows": [], "calendar": [], "note": ""}
        charts = {}
    return {**data, "fx": {"data": fx, "meta": fx_meta}, "forecast": forecast,
            "charts": charts, "meta": meta}


@app.get("/api/search")
def api_search(q: str = Query("", min_length=0, max_length=40)):
    """Tìm trên toàn bộ mã niêm yết: đúng mã → đầu mã → có trong tên công ty."""
    return {"results": search_market(q)}


# ------------------------------------------------------------------ route phụ
@app.get("/api/fin-alerts/{symbol}")
def api_fin_alerts(symbol: str, type: str = Query("QUY", pattern="^(QUY|NAM)$")):
    """Soi dấu hiệu bất thường trên BCTC quý hoặc năm."""
    symbol = symbol.upper()
    if symbol in ETF_SYMBOLS or _is_index(symbol):
        raise HTTPException(status_code=400, detail="Chỉ áp dụng cho cổ phiếu")
    try:
        data, meta = statements(symbol, type)
    except HttpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "symbol": symbol,
        "anomalies": financial_anomalies(data),
        "meta": meta,
    }


@app.get("/api/watchlist")
def api_watchlist():
    """Danh sách cổ phiếu đáng chú ý (k-means + Isolation Forest, dữ liệu thật)."""
    try:
        data, meta = watchlist()
    except HttpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {**data, "meta": meta}


@app.get("/api/etf-rank")
def api_etf_rank():
    """Chấm điểm quỹ ETF theo sai số bám chỉ số, phí, thanh khoản, đà và biến động."""
    try:
        data, meta = etf_ranking()
    except HttpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {**data, "meta": meta}


# ==================================================================
# Chính sách: nhà nước còn dư địa gì · đã làm gì · sắp tới làm gì
# ==================================================================
WB_RESERVE_URL = ("https://api.worldbank.org/v2/country/VN/indicator/"
                  "FI.RES.TOTL.CD?format=json&per_page=6")
POLICY_TTL = 3600
POLICY_TERMS = (
    "lãi suất", "tỷ giá", "ngân sách", "đầu tư công", "thuế", "tín dụng", "dự trữ",
    "ngoại hối", "chính phủ", "thủ tướng", "quốc hội", "nghị quyết", "ngân hàng nhà nước",
    "trái phiếu", "gói hỗ trợ", "giá điện", "lương", "chính sách", "giải ngân", "quy hoạch",
    "phê duyệt", "chỉ đạo", "tháo gỡ", "đầu tư", "hạ tầng",
)
POLICY_STRONG = (
    "lãi suất", "tỷ giá", "ngân sách", "đầu tư công", "thuế", "tín dụng", "dự trữ",
    "ngoại hối", "chính phủ", "thủ tướng", "quốc hội", "nghị quyết", "ngân hàng nhà nước",
    "trái phiếu", "giải ngân",
)


def wb_reserves(ttl: int = POLICY_TTL * 12) -> list:
    """Dự trữ ngoại hối theo năm (Ngân hàng Thế giới) — nguồn mở, công bố chậm."""

    def fetch():
        payload = get_json(WB_RESERVE_URL, timeout=25)
        out = []
        if isinstance(payload, list) and len(payload) > 1:
            for r in payload[1] or []:
                if r.get("value"):
                    out.append({"year": int(r["date"]), "usd": float(r["value"])})
        if not out:
            raise ValueError("Ngân hàng Thế giới không trả số dự trữ")
        out.sort(key=lambda r: r["year"])
        return out

    return cached("wb_reserves", ttl, fetch)


def _pol_period(period) -> str:
    p = str(period or "")
    m = re.search(r"(\d{4})-(\d{2})(?!\d)", p)
    if m:
        return f"{m.group(2)}/{m.group(1)}"
    m = re.search(r"(\d{4})-?Q(\d)", p)
    return f"Q{m.group(2)}/{m.group(1)}" if m else p


def _pol_months(period) -> int | None:
    m = re.search(r"\d{4}-(\d{2})(?!\d)", str(period or ""))
    return int(m.group(1)) if m else None


def policy_outlook(series: dict | None = None, by_id: dict | None = None) -> dict:
    """Đọc số đã công bố, suy ra nhà nước đang làm gì và có thể làm gì tiếp."""
    series = series or {}
    by_id = by_id or {}

    def srows(key: str) -> list:
        return [r for r in (series.get(key) or []) if r.get("value") is not None]

    def slast(key: str):
        got = srows(key)
        return got[-1] if got else None

    def sval(key: str):
        row = by_id.get(key) or slast(key) or {}
        return row.get("value")

    res, done, nxt, caveats = [], [], [], []

    # ---------------- tỷ giá trung tâm ----------------
    fx_rows = srows("sbv_usd_central_rate")
    fx_row = by_id.get("sbv_usd_central_rate") or (fx_rows[-1] if fx_rows else {})
    fx_val = fx_row.get("value")

    def fx_chg(back: int):
        if len(fx_rows) <= back or not fx_rows[-1 - back].get("value"):
            return None
        return (fx_rows[-1]["value"] / fx_rows[-1 - back]["value"] - 1) * 100

    fx_1m, fx_3m = fx_chg(21), fx_chg(63)
    sell = sval("sbv_usd_reference_sell")
    band = (sell / fx_val - 1) * 100 if (sell and fx_val) else None

    # ---------------- dự trữ ngoại hối ----------------
    reserve, cover = None, None
    try:
        reserve = wb_reserves()[0][-1]
    except Exception:
        reserve = None
    imp_month = sval("customs_import_value_month")
    if reserve and imp_month:
        cover = reserve["usd"] / imp_month
    if reserve:
        if cover is None:
            st = "warn"
            note = "Chỉ có số cả năm của Ngân hàng Thế giới; chưa có số tháng."
        elif cover < 2:
            st, note = "bad", f"≈{_vnum(cover, 1)} tháng nhập khẩu hàng hóa. Mức này mỏng, khó bán đô can thiệp mạnh."
        elif cover < 3:
            st, note = "warn", f"≈{_vnum(cover, 1)} tháng nhập khẩu hàng hóa. Mức trung bình, can thiệp phải tiết kiệm."
        else:
            st, note = "ok", f"≈{_vnum(cover, 1)} tháng nhập khẩu hàng hóa. Còn chỗ để can thiệp."
        res.append({
            "key": "reserve", "name": "Dự trữ ngoại hối",
            "value": f"{_vnum(reserve['usd'] / 1e9, 1)} tỷ USD",
            "period": f"số năm {reserve['year']}",
            "status": st, "note": note, "source": "World Bank",
        })
    else:
        res.append({
            "key": "reserve", "name": "Dự trữ ngoại hối", "value": "không có số",
            "period": "", "status": "na",
            "note": "Chưa tải được số năm của Ngân hàng Thế giới.", "source": "World Bank",
        })

    # ---------------- ngân sách ----------------
    thu, chi = slast("nso_budget_thu_ytd"), slast("nso_budget_chi_ytd")
    bal = None
    if thu and chi:
        bal = (thu["value"] - chi["value"]) / 1000
        res.append({
            "key": "budget", "name": "Ngân sách nhà nước",
            "value": ("+" if bal >= 0 else "") + _vnum(bal, 1) + " nghìn tỷ",
            "period": f"{_pol_period(thu.get('period'))} lũy kế",
            "status": "ok" if bal >= 0 else "warn",
            "note": (f"Thu {_vnum(thu['value'] / 1000, 1)} · chi {_vnum(chi['value'] / 1000, 1)} nghìn tỷ. "
                     + ("Thu vượt chi nên còn chỗ tăng chi đầu tư." if bal >= 0
                        else "Chi vượt thu, dư địa hẹp hơn.")),
            "source": "NSO · Bộ Tài chính",
        })

    # ---------------- tỷ giá (ô) ----------------
    if fx_val:
        chg = fx_3m if fx_3m is not None else fx_1m
        if chg is None:
            st = "warn"
        elif abs(chg) < 1:
            st = "ok"
        elif abs(chg) < 2.5:
            st = "warn"
        else:
            st = "bad"
        bits = []
        if chg is not None:
            bits.append(f"3 tháng {'tăng' if chg > 0 else 'giảm'} {_vnum(abs(chg), 2)}%")
        if band is not None:
            bits.append(f"giá bán tham khảo cao hơn trung tâm {_vnum(band, 1)}%")
        res.append({
            "key": "fx", "name": "Tỷ giá trung tâm",
            "value": _vnum(fx_val, 0) + " đ/USD",
            "period": _pol_period(fx_row.get("period")),
            "status": st, "note": " · ".join(bits) or "Số do Ngân hàng Nhà nước công bố hằng ngày.",
            "source": "SBV",
        })

    # ---------------- thanh khoản ----------------
    vnd, usd = sval("sbv_interbank_vnd_overnight"), sval("sbv_interbank_usd_overnight")
    spread = vnd - usd if (vnd is not None and usd is not None) else None
    if spread is not None:
        res.append({
            "key": "liq", "name": "Lãi vay qua đêm",
            "value": f"VND {_vnum(vnd, 2)}% · USD {_vnum(usd, 2)}%",
            "period": "tuần gần nhất",
            "status": "ok" if spread <= 0 else "warn" if spread <= 1.5 else "bad",
            "note": f"Chênh {_vnum(spread, 2)} điểm %. Chênh dương = tiền đồng căng hơn tiền đô.",
            "source": "SBV",
        })

    # ---------------- lạm phát ----------------
    cpi_ytd = slast("nso_cpi_average_ytd")
    cpi_mom = sval("nso_cpi_month_mom")
    cpi_yoy = sval("nso_cpi_month_yoy")
    if cpi_ytd:
        v = cpi_ytd["value"]
        bits = []
        if cpi_mom is not None:
            bits.append(f"tháng gần nhất so tháng trước {_vnum(cpi_mom, 2)}%")
        if cpi_yoy is not None:
            bits.append(f"so cùng kỳ {_vnum(cpi_yoy, 2)}%")
        bits = [bits[0].capitalize()] + bits[1:] if bits else []
        res.append({
            "key": "cpi", "name": "Lạm phát bình quân",
            "value": _vnum(v, 2) + "%",
            "period": f"{_pol_period(cpi_ytd.get('period'))} lũy kế",
            "status": "ok" if v < 4 else "warn" if v <= 4.5 else "bad",
            "note": "Mục tiêu cả năm 4,5%. " + (" · ".join(bits) + "." if bits else ""),
            "source": "NSO",
        })

    # ---------------- giải ngân đầu tư công ----------------
    disb_row = by_id.get("mof_public_investment_disbursement_rate") or {}
    disb = disb_row.get("value")
    disb_months = _pol_months(disb_row.get("period")) or 12
    pace = disb_months / 12 * 100
    gap = disb - pace if disb is not None else None
    if disb is not None:
        res.append({
            "key": "disb", "name": "Giải ngân đầu tư công",
            "value": _vnum(disb, 1) + "% kế hoạch",
            "period": f"{disb_months} tháng",
            "status": "ok" if (gap is not None and gap >= -3) else "warn" if (gap is not None and gap >= -10) else "bad",
            "note": (f"Nhịp cần khoảng {_vnum(pace, 0)}%. "
                     + (f"Chậm {_vnum(abs(gap), 1)} điểm — sức ép đẩy vốn ra." if gap is not None and gap < 0
                        else "Đúng nhịp.")),
            "source": "Bộ Tài chính",
        })

    # ---------------- phát hành trái phiếu chính phủ ----------------
    comp_row = by_id.get("hnx_gbond_annual_plan_completion") or slast("hnx_gbond_annual_plan_completion") or {}
    comp = comp_row.get("value")
    comp_months = _pol_months(comp_row.get("period")) or 12
    comp_pace = comp_months / 12 * 100
    comp_gap = comp - comp_pace if comp is not None else None
    if comp is not None:
        res.append({
            "key": "gbond", "name": "Phát hành trái phiếu chính phủ",
            "value": _vnum(comp, 0) + "% kế hoạch năm",
            "period": f"{comp_months} tháng",
            "status": "ok" if (comp_gap is not None and comp_gap >= -5) else "warn",
            "note": (f"Nhịp cần khoảng {_vnum(comp_pace, 0)}%. "
                     + ("Phát hành chậm thường dồn về cuối năm và kéo lợi suất lên."
                        if comp_gap is not None and comp_gap < 0 else "Bám sát kế hoạch.")),
            "source": "HSX",
        })

    # ---------------- thương mại ----------------
    tb_ytd = sval("customs_trade_balance_ytd")
    tb_m = srows("customs_trade_balance_month")[-3:]
    if tb_ytd is not None:
        months_txt = " · ".join(f"{_pol_period(r.get('period'))}: {_vnum(r['value'] / 1e9, 1)}" for r in tb_m)
        res.append({
            "key": "trade", "name": "Cán cân thương mại",
            "value": _vnum(tb_ytd / 1e9, 1) + " tỷ USD",
            "period": "lũy kế",
            "status": "ok" if tb_ytd >= 0 else "warn",
            "note": (f"3 tháng gần đây (tỷ USD): {months_txt}. "
                     + ("Thặng dư giúp bớt áp lực tỷ giá." if tb_m and all(r["value"] > 0 for r in tb_m)
                        else "Thâm hụt tháng dương lại thì dự trữ mới tăng được.")),
            "source": "Hải quan",
        })

    headline = []
    if cpi_ytd:
        v = cpi_ytd["value"]
        headline.append("Tiền tệ: " + ("hết dư địa nới vì lạm phát sát mục tiêu" if v > 4.5
                                       else "dư địa hẹp" if v > 3.5 else "còn dư địa nới"))
    if bal is not None:
        headline.append("Tài khóa: " + ("còn chỗ" if bal >= 0 else "chặt"))
    if cover is not None:
        headline.append("Dự trữ ngoại hối: " + ("mỏng" if cover < 2 else "tạm ổn" if cover < 3 else "dày"))
    if spread is not None:
        headline.append("Thanh khoản: " + ("căng" if spread > 1 else "bình thường"))

    # ---------------- đã làm gì ----------------
    if fx_3m is not None and fx_val:
        base = fx_rows[-64]["value"] if len(fx_rows) > 64 else None
        done.append({
            "when": _pol_period(fx_row.get("period")),
            "tone": "neutral" if abs(fx_3m) < 1 else ("down" if fx_3m > 0 else "up"),
            "title": f"Để tỷ giá trung tâm {'tăng' if fx_3m > 0 else 'giảm'} {_vnum(abs(fx_3m), 2)}% trong 3 tháng",
            "detail": ((f"Từ {_vnum(base, 0)} lên {_vnum(fx_val, 0)} đ/USD. "
                        "Tăng đều nghĩa là chọn cách để đồng tiền yếu dần thay vì bán ngoại tệ.")
                       if fx_3m > 0 and base else "Mức công bố hằng ngày, không có bước nhảy lớn."),
        })
    if spread is not None and spread > 0:
        done.append({
            "when": "tuần gần nhất",
            "tone": "neutral",
            "title": f"Giữ lãi vay qua đêm bằng đồng cao hơn bằng đô {_vnum(spread, 2)} điểm %",
            "detail": "Ngân hàng vay nhau bằng tiền đồng tốn hơn vay bằng đô. Cách này giữ người giữ đồng lại, đỡ áp lực tỷ giá.",
        })
    if disb is not None:
        done.append({
            "when": f"{disb_months} tháng",
            "tone": "up" if (gap is not None and gap >= -3) else "down",
            "title": f"Giải ngân {_vnum(disb, 1)}% kế hoạch vốn đầu tư công",
            "detail": (f"Thời gian đã qua {_vnum(pace, 0)}% năm. "
                       + (f"Thiếu {_vnum(abs(gap), 1)} điểm, nên các tháng còn lại phải chạy nhanh hơn."
                          if gap is not None and gap < 0 else "Giữ đúng nhịp kế hoạch.")),
        })
    if comp is not None:
        done.append({
            "when": f"{comp_months} tháng",
            "tone": "neutral",
            "title": f"Huy động {_vnum(comp, 0)}% kế hoạch trái phiếu chính phủ năm",
            "detail": f"Thời gian đã qua {_vnum(comp_pace, 0)}% năm. Phần còn lại thường dồn vào quý cuối.",
        })
    if bal is not None and thu:
        done.append({
            "when": _pol_period(thu.get("period")),
            "tone": "up" if bal >= 0 else "down",
            "title": ("Thu ngân sách vượt chi " if bal >= 0 else "Chi ngân sách vượt thu ")
                     + f"{_vnum(abs(bal), 1)} nghìn tỷ",
            "detail": "Số lũy kế từ đầu năm. Thu vượt chi là chỗ để tăng chi đầu tư hoặc giảm thuế, phí.",
        })
    if cpi_ytd:
        done.append({
            "when": _pol_period(cpi_ytd.get("period")),
            "tone": "down" if cpi_ytd["value"] > 4.5 else "up",
            "title": f"Giữ lạm phát bình quân {_vnum(cpi_ytd['value'], 2)}% so mục tiêu 4,5%",
            "detail": ("Đã vượt mục tiêu nên khó nới tiền tệ." if cpi_ytd["value"] > 4.5
                       else "Còn dưới mục tiêu nên vẫn còn chỗ nới nếu cần."),
        })
    if tb_ytd is not None:
        done.append({
            "when": "lũy kế",
            "tone": "up" if (tb_m and all(r["value"] > 0 for r in tb_m)) else "neutral",
            "title": ("Cán cân thương mại lũy kế " + ("thặng dư " if tb_ytd >= 0 else "thâm hụt ")
                      + f"{_vnum(abs(tb_ytd) / 1e9, 1)} tỷ USD"),
            "detail": ("Ba tháng gần đây đều thặng dư nên nguồn ngoại tệ về đều."
                       if tb_m and all(r["value"] > 0 for r in tb_m)
                       else "Các tháng gần đây còn âm dương lẫn nhau."),
        })

    # ---------------- sắp tới ----------------
    def add_next(title, chance, why, trigger, market, tone="neutral"):
        nxt.append({"title": title, "chance": chance, "horizon": "1–3 tháng",
                    "why": why, "trigger": trigger, "market": market, "tone": tone})

    if gap is not None and gap < -5:
        add_next(
            "Đẩy giải ngân đầu tư công và phát hành thêm trái phiếu cho phần còn lại",
            "cao",
            f"Giải ngân mới {_vnum(disb, 1)}% trong khi đã qua {_vnum(pace, 0)}% năm.",
            "Nếu giải ngân tháng tới không tăng thêm khoảng 5 điểm % thì phải dồn vốn vào quý cuối.",
            "Xây dựng, vật liệu, hạ tầng hưởng lợi; lợi suất trái phiếu chính phủ dễ nhích lên.",
            "up",
        )
    if cpi_ytd and cpi_ytd["value"] > 4.4:
        add_next(
            "Chưa giảm lãi suất điều hành",
            "cao",
            f"Lạm phát bình quân {_vnum(cpi_ytd['value'], 2)}% đã sát hoặc vượt mục tiêu 4,5%.",
            "Chỉ nới khi CPI tháng sau giảm thêm và tỷ giá không tăng.",
            "Ngân hàng và bất động sản chịu chi phí vốn cao; doanh nghiệp vay nhiều bị ảnh hưởng.",
            "down",
        )
    elif cpi_ytd and cpi_ytd["value"] < 3.5:
        add_next(
            "Có thể giảm lãi suất điều hành 25–50 điểm cơ bản",
            "vừa",
            f"Lạm phát bình quân {_vnum(cpi_ytd['value'], 2)}% còn dưới mục tiêu.",
            "Nếu lạm phát tháng tới vẫn dưới 3,5% và tỷ giá ổn thì có thể nới.",
            "Bất động sản, chứng khoán, doanh nghiệp vay nhiều hưởng lợi.",
            "up",
        )
    if cover is not None and cover < 2.5 and spread is not None and spread > 0:
        add_next(
            "Giữ dự trữ, để đồng tiền yếu dần thay vì bán đô",
            "cao",
            f"Dự trữ khoảng {_vnum(cover, 1)} tháng nhập khẩu, lãi đồng cao hơn đô {_vnum(spread, 2)} điểm %.",
            "Nếu đồng đô tăng mạnh trên thị trường thế giới, cách rẻ nhất là nới biên độ chứ không xả dự trữ.",
            "Xuất khẩu, thủy sản, dệt may có lợi; doanh nghiệp vay bằng đô chịu thêm chi phí.",
            "neutral",
        )
    if tb_m and all(r["value"] > 0 for r in tb_m):
        add_next(
            "Mua lại ngoại tệ để tăng dự trữ",
            "vừa",
            "Ba tháng gần đây thương mại đều thặng dư.",
            "Nếu thặng dư giữ trên khoảng 2 tỷ USD một tháng thì có điều kiện mua đô.",
            "Tỷ giá bớt căng; giá hàng nhập tính theo đồng rẻ hơn tương đối.",
            "up",
        )
    if bal is not None and bal > 0:
        gdp = sval("nso_gdp_growth_quarter_yoy")
        add_next(
            "Dùng dư địa ngân sách để giảm thuế, phí hoặc tăng chi",
            "vừa",
            f"Thu vượt chi {_vnum(bal, 1)} nghìn tỷ"
            + (f"; GDP quý gần nhất +{_vnum(gdp, 2)}%." if gdp is not None else "."),
            "Nếu thu quý cuối vẫn vượt chi thì có thể có gói giảm thuế, phí cho doanh nghiệp nhỏ.",
            "Doanh nghiệp nhỏ, bán lẻ, vận tải hưởng lợi trực tiếp.",
            "up",
        )
    if comp_gap is not None and comp_gap < -5:
        add_next(
            "Dồn phát hành trái phiếu chính phủ vào các tháng còn lại",
            "cao",
            f"Mới huy động {_vnum(comp, 0)}% kế hoạch năm trong khi đã qua {_vnum(comp_pace, 0)}% năm.",
            "Nếu các tháng tới không huy động nhanh hơn thì phải tăng lãi suất phát hành.",
            "Lợi suất trái phiếu tăng; ngân hàng giữ trái phiếu có thể lãi hơn một chút.",
            "neutral",
        )
    if cpi_mom is not None and cpi_mom < 0:
        add_next(
            "Lạm phát tháng gần nhất giảm — mở lại dư địa nới",
            "thấp",
            f"CPI tháng so tháng {_vnum(cpi_mom, 2)}%.",
            "Phải chờ thêm một tháng giảm nữa và lạm phát bình quân về dưới 4% mới đủ chắc.",
            "Trái phiếu và cổ phiếu nhạy lãi suất chạy trước tin này.",
            "up",
        )

    rank = {"cao": 0, "vừa": 1, "thấp": 2}
    nxt.sort(key=lambda r: rank.get(r["chance"], 3))

    # ---------------- tin chính sách ----------------
    picks = []
    try:
        feed = news(120)[0]
        scored = []
        for it in feed.get("items") or []:
            low = f"{it.get('title') or ''} {it.get('summary') or ''}".lower()
            hits = sum(1 for t in POLICY_TERMS if t in low)
            strong = any(t in low for t in POLICY_STRONG)
            if strong or hits >= 2:
                scored.append((hits + (2 if strong else 0), it.get("published") or 0, it))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        for _, _, it in scored[:6]:
            picks.append({"title": it.get("title"), "link": it.get("link"),
                          "published": it.get("published"), "feed": it.get("feed")})
    except Exception:
        picks = []

    caveats.extend([
        "Dự trữ ngoại hối chỉ có số cả năm của Ngân hàng Thế giới, chậm khoảng 1 năm. "
        "Ngân hàng Nhà nước không công bố số theo tháng. Vì vậy số tháng nhập khẩu là ước tính.",
        "Ngân sách nhà nước có số đến tháng 09/2026, chậm khoảng 2 tháng so với số vĩ mô khác.",
        "Phần “sắp tới” là suy luận theo quy tắc từ số đã công bố, không phải thông tin nội bộ. "
        "“Khả năng” là đánh giá định tính, không phải xác suất đo được.",
        "Số công bố có thể được điều chỉnh lại. Tin chính sách chỉ là tiêu đề báo, không phải văn bản chính thức.",
    ])

    return {
        "asOf": datetime.now(VN_TZ).isoformat(timespec="seconds"),
        "headline": " · ".join(headline),
        "resources": res,
        "done": done,
        "next": nxt,
        "news": picks,
        "caveats": caveats,
    }


@app.get("/api/policy")
def api_policy():
    """Nhà nước còn dư địa gì, đã làm gì gần nhất, sắp tới có thể làm gì."""
    try:
        data, meta = snapshot()
        by_id = {i["id"]: i for i in data.get("indicators", []) if i.get("id")}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        sdata, _ = macro_series()
        by_series = (sdata or {}).get("series") or {}
    except Exception:
        by_series = {}
    return {**policy_outlook(by_series, by_id), "meta": meta}


# ==================================================================
# AI brief: 4 gạch đầu dòng cho một mã (Gemini, có bản dự phòng bằng quy tắc)
# ==================================================================
AI_BRIEF_TTL = 6 * 3600
AI_BRIEF_RULE_TTL = 600

AI_BRIEF_SYSTEM = (
    "Bạn là chuyên gia phân tích dữ liệu thị trường chứng khoán Việt Nam. "
    "Chỉ được dùng đúng các số trong JSON người dùng gửi. "
    "Không bịa số và không suy đoán số không có trong JSON. "
    "Không đưa ra lời khuyên mua hay bán, không nêu giá mục tiêu. "
    "Viết bằng tiếng Việt, câu ngắn. Trả về đúng 4 gạch đầu dòng, "
    "mỗi dòng bắt đầu bằng '1. ', '2. ', '3. ', '4. ' theo thứ tự: "
    "(1) xu hướng giá và kỹ thuật; (2) hành vi dòng tiền lớn; "
    "(3) sức khỏe báo cáo tài chính và định giá; (4) điểm mâu thuẫn hoặc rủi ro cần lưu ý. "
    "Mỗi dòng tối đa 30 từ. Nếu thiếu số cho một mục thì ghi rõ 'thiếu số'."
)


def _brief_num(v, dec: int = 1) -> str:
    return _vnum(v, dec) if isinstance(v, (int, float)) else "–"


def _brief_ty(v):
    return _brief_num(v / 1e9, 1) + " tỷ" if isinstance(v, (int, float)) else "–"


def _ai_brief_numbers(symbol: str) -> dict:
    """Gom số đã tính sẵn của một mã. Nguồn nào lỗi thì để trống nguồn đó."""
    rows, m, _meta = _quote(symbol, 400)

    def rel_ma(ma):
        return round((m["close"] / ma - 1) * 100, 2) if ma else None

    numbers = {
        "symbol": symbol,
        "asOf": rows[-1]["date"] if rows else None,
        "price": {
            "close": m.get("close"),
            "chg1d": m.get("chg1d"),
            "ret1m": m.get("ret1m"),
            "ret3m": m.get("ret3m"),
            "ret6m": m.get("ret6m"),
            "rsi14": m.get("rsi14"),
            "above_ma20_pct": rel_ma(m.get("ma20")),
            "above_ma50_pct": rel_ma(m.get("ma50")),
            "above_ma200_pct": rel_ma(m.get("ma200")),
            "vol20": m.get("vol20"),
            "val20": m.get("val20"),
        },
        "flow": None,
        "valuation": None,
        "financials": None,
        "cycle": None,
        "warnings": [],
    }

    try:
        flow_rows, _ = investor_flow(symbol)
    except HttpError:
        flow_rows = []
        numbers["warnings"].append("không tải được dòng tiền khối ngoại/tự doanh")
    if flow_rows:
        numbers["flow"] = {
            "foreign_net_5": sum(r.get("foreign_net") or 0 for r in flow_rows[-5:]),
            "foreign_net_20": sum(r.get("foreign_net") or 0 for r in flow_rows[-20:]),
            "prop_net_5": sum(r.get("prop_net") or 0 for r in flow_rows[-5:]),
            "prop_net_20": sum(r.get("prop_net") or 0 for r in flow_rows[-20:]),
            "sessions": len(flow_rows),
        }

    try:
        val, _ = valuation(symbol)
        numbers["valuation"] = {
            k: (val or {}).get(k)
            for k in ("pe", "pb", "div_yield", "market_cap_bn", "as_of", "stale")
        }
    except (HttpError, TypeError, AttributeError):
        numbers["warnings"].append("không tải được P/E, P/B")

    try:
        fin, _ = statements(symbol, "QUY")
        alerts = financial_anomalies(fin) or {}
        numbers["financials"] = {
            "score": alerts.get("score"),
            "label": alerts.get("label"),
            "signals": [s.get("title") for s in (alerts.get("signals") or [])[:5]],
        }
    except (HttpError, TypeError, AttributeError):
        numbers["warnings"].append("không tải được báo cáo tài chính")

    sector = SYMBOL_SECTOR.get(symbol)
    if sector:
        try:
            cyc, _ = cycle_overview()
            for row in cyc.get("sectors") or []:
                if row.get("slug") == sector:
                    numbers["cycle"] = {
                        "sector": row.get("name"),
                        "stage": row.get("stage_label"),
                        "signal": row.get("signal_label"),
                        "score": row.get("score"),
                        "rs_3m": row.get("rs_ratio"),
                        "rs_momentum": row.get("rs_momentum"),
                    }
                    break
        except HttpError:
            numbers["warnings"].append("không tải được chu kỳ ngành")
    else:
        numbers["warnings"].append("chưa xếp được mã này vào ngành")

    return numbers


def _ai_brief_rule(numbers: dict) -> str:
    """Bản 4 gạch đầu dòng ghép bằng quy tắc, dùng khi chưa có key hoặc AI lỗi."""
    p = numbers.get("price") or {}
    f = numbers.get("flow") or {}
    v = numbers.get("valuation") or {}
    fin = numbers.get("financials") or {}
    c = numbers.get("cycle") or {}

    ma_bits = []
    for label, key in (("MA20", "above_ma20_pct"), ("MA50", "above_ma50_pct"), ("MA200", "above_ma200_pct")):
        if p.get(key) is not None:
            ma_bits.append(f"{'trên' if p[key] >= 0 else 'dưới'} {label} {_vnum(abs(p[key]), 1)}%")
    line1 = (
        f"Giá {_brief_num(p.get('close'), 2)}; 1 tháng {_brief_num(p.get('ret1m'), 1)}%, "
        f"3 tháng {_brief_num(p.get('ret3m'), 1)}%, RSI {_brief_num(p.get('rsi14'), 0)}."
    )
    if ma_bits:
        line1 += " So với đường bình quân: " + ", ".join(ma_bits) + "."

    if f:
        line2 = (
            f"Khối ngoại ròng 5 phiên {_brief_ty(f.get('foreign_net_5'))}, "
            f"20 phiên {_brief_ty(f.get('foreign_net_20'))}; "
            f"tự doanh ròng 5 phiên {_brief_ty(f.get('prop_net_5'))}."
        )
    else:
        line2 = "Thiếu số dòng tiền khối ngoại và tự doanh."

    bits = []
    if v.get("pe") is not None:
        bits.append(f"P/E {_vnum(v['pe'], 1)}")
    if v.get("pb") is not None:
        bits.append(f"P/B {_vnum(v['pb'], 1)}")
    if fin.get("score") is not None:
        bits.append(f"điểm BCTC {_vnum(fin['score'], 0)}/100 ({fin.get('label') or '–'})")
    line3 = ", ".join(bits) or "Thiếu số định giá và báo cáo tài chính."
    if fin.get("signals"):
        line3 += ". Cảnh báo: " + "; ".join(fin["signals"][:3]) + "."

    risks = []
    rsi = p.get("rsi14")
    if rsi is not None and rsi > 70:
        risks.append(f"RSI {_vnum(rsi, 0)} đã nóng")
    if p.get("above_ma200_pct") is not None and p["above_ma200_pct"] > 0 and (p.get("ret1m") or 0) < 0:
        risks.append("giá còn trên MA200 nhưng 1 tháng đang giảm")
    if (f.get("foreign_net_20") or 0) < 0 and (p.get("ret3m") or 0) > 0:
        risks.append("giá 3 tháng tăng trong khi khối ngoại bán ròng 20 phiên")
    if v.get("pe") is not None and v["pe"] > 25:
        risks.append(f"P/E {_vnum(v['pe'], 1)} cao")
    if fin.get("signals"):
        risks.append("BCTC có tín hiệu bất thường")
    if c.get("stage") and c.get("signal"):
        risks.append(f"ngành {c.get('sector') or ''} đang ở pha {c['stage']}, tín hiệu {c['signal']}")
    line4 = "; ".join(risks) + "." if risks else "Không thấy mâu thuẫn lớn trong các số đang có."

    return "\n".join([f"1. {line1}", f"2. {line2}", f"3. {line3}", f"4. {line4}"])


def _ai_brief_gemini(numbers: dict, key: str, model: str) -> str:
    prompt = (
        "Dữ liệu mã " + str(numbers.get("symbol")) + " (JSON, số đã tính sẵn):\n"
        + json.dumps(numbers, ensure_ascii=False)
        + "\n\nViết đúng 4 gạch đầu dòng như yêu cầu."
    )
    payload = {
        "systemInstruction": {"parts": [{"text": AI_BRIEF_SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 700},
    }
    url = GEMINI_URL.format(model=model)
    headers = {"x-goog-api-key": key}
    try:
        payload["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}
        raw = post_json(url, payload, headers=headers, timeout=45)
    except HttpError:
        payload["generationConfig"].pop("thinkingConfig", None)
        raw = post_json(url, payload, headers=headers, timeout=45)
    parts = ((raw.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text") or "" for p in parts).strip()
    if not text:
        raise ValueError("Gemini không trả nội dung")
    return text


@app.get("/api/ai-brief/{symbol}")
def api_ai_brief(symbol: str):
    """4 gạch đầu dòng cho một mã: Gemini nếu có key, không thì bản quy tắc."""
    sym = (symbol or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{2,12}", sym):
        raise HTTPException(status_code=400, detail="Mã không hợp lệ")

    cfg = _config()
    note = ""
    if cfg and cfg[0] == "gemini":
        _provider, key, model = cfg

        def ask():
            numbers = _ai_brief_numbers(sym)
            text = _ai_brief_gemini(numbers, key, model)
            return {
                "symbol": sym,
                "source": "gemini",
                "model": model,
                "brief": text,
                "numbers": numbers,
                "asOf": datetime.now(VN_TZ).isoformat(timespec="seconds"),
            }

        try:
            data, meta = cached("ai_brief_" + sym, AI_BRIEF_TTL, ask)
            return {**data, "note": "", "meta": meta}
        except (HttpError, ValueError, KeyError, IndexError, TypeError) as exc:
            note = "Gemini chưa trả lời được (" + str(exc)[:120] + "). Đang dùng bản quy tắc."
    elif cfg:
        note = "Phần này chỉ gọi Gemini. Đang dùng bản quy tắc."
    else:
        note = "Chưa có API key Gemini. Đang dùng bản quy tắc."

    def rule():
        numbers = _ai_brief_numbers(sym)
        return {
            "symbol": sym,
            "source": "rule",
            "model": None,
            "brief": _ai_brief_rule(numbers),
            "numbers": numbers,
            "asOf": datetime.now(VN_TZ).isoformat(timespec="seconds"),
        }

    data, meta = cached("ai_brief_rule_" + sym, AI_BRIEF_RULE_TTL, rule)
    return {**data, "note": note, "meta": meta}


@app.get("/api/health")
def api_health():
    return {"ok": True, "time": datetime.now(VN_TZ).isoformat(timespec="seconds")}


@app.get("/api/live")
def api_live(symbol: str = Query("", max_length=12)):
    """Giá khớp 1 phút gần nhất (mức A) — chỉ sống trong giờ phiên."""
    sym = (symbol or "").strip().upper()
    if not sym:
        raise HTTPException(status_code=400, detail="Thiếu mã")
    if sym in {i["symbol"] for i in INDICES}:
        raise HTTPException(status_code=400, detail="Chỉ áp dụng cho cổ phiếu / ETF")
    try:
        data = live_minute(sym)
    except HttpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    ref = None
    try:
        rows, _ = bars(sym, 40)
        if rows:
            ref = rows[-1]["c"]
            # Nếu nến ngày cuối đã là hôm nay (sau 14:45), tham chiếu là phiên trước đó.
            if len(rows) > 1 and rows[-1]["date"] == (data["bar_time"] or "")[:10]:
                ref = rows[-2]["c"]
    except HttpError:
        ref = None
    data.update({
        "ref": ref,
        "chg1d": round((data["price"] / ref - 1) * 100, 2) if ref else None,
        "in_session": market_open(),
        "source": "Entrade (nến 1 phút)",
    })
    return data


@app.get("/api/board")
def api_board(symbols: str = Query("", max_length=600)):
    """Bảng điện (mặc định VN30): trần/sàn/TC, giá khớp, 3 bước mua - bán."""
    syms = [s for s in symbols.replace(" ", "").split(",") if s] if symbols else None
    try:
        rows, meta = board(syms)
    except HttpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "rows": rows,
        "in_session": market_open(),
        "updated": datetime.now(VN_TZ).isoformat(timespec="seconds"),
        "meta": meta,
        "source": "VPS (bảng điện)",
    }


@app.get("/")
def index():
    page = os.path.join(STATIC, "index.html")
    if os.path.exists(page):
        return FileResponse(page)
    data = _embedded_static("index.html")  # bản nhúng sẵn: chạy 1 file vẫn có UI
    if data is not None:
        return Response(data, media_type=_embedded_media("index.html"))
    return {
        "ok": True,
        "message": "API đang chạy. Endpoint: /api/health, /api/meta, /api/overview, "
        "/api/stock/{symbol}, /api/financials/{symbol}?type=QUY|NAM, /api/news, "
        "/api/etf, /api/etf/{symbol}, /api/sectors, /api/sectors/{slug}, /api/macro, /api/search?q=",
    }


@app.get("/static/{name:path}")
def static_asset(name: str):
    """File giao diện: ưu tiên thư mục static/ cạnh file, không có thì lấy bản nhúng."""
    path = os.path.join(STATIC, name)
    if os.path.isfile(path):
        return FileResponse(path)
    data = _embedded_static(name)
    if data is None:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(data, media_type=_embedded_media(name))


if os.path.isdir(STATIC):
    app.mount("/static", StaticFiles(directory=STATIC), name="static")


# ------------------------------------------------------------------ warm cache
def _warm():
    def load(sym, is_index):
        try:
            bars(sym, 400, is_index, ttl=PRICE_TTL_OFF)
        except HttpError:
            pass

    jobs = [(i["symbol"], True) for i in INDICES]
    jobs += [(s, False) for s in VN30]
    jobs += [(e["symbol"], False) for e in ETFS]
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(lambda j: load(*j), jobs))
    for fn in (overview, snapshot, fx_rates, market_snapshot, news, cycle_overview, macro_series):
        try:
            fn()
        except HttpError:
            pass


@app.on_event("startup")
def startup_warm():
    threading.Thread(target=_warm, daemon=True).start()

# ======================================================================
# CHẠY TRÊN GOOGLE COLAB / MÁY CÓ MẠNG CÔNG KHAI
# ======================================================================
def _ask(label: str) -> str:
    """Hiện ô nhập và trả về chuỗi đã nhập (Enter trống = bỏ qua)."""
    if os.environ.get("STOCK_NO_PROMPT"):
        return ""

    prompt = f"{label} (Enter để bỏ trống): "

    # Trong Colab/Jupyter (%run), input() hiện ô nhập thật của cell.
    try:
        from IPython import get_ipython

        if get_ipython() is not None:
            return input(prompt).strip()
    except Exception:
        pass

    # Chạy bằng terminal: ẩn ký tự khi gõ key.
    try:
        from getpass import getpass

        return getpass(prompt).strip()
    except Exception:
        try:
            return input(prompt).strip()
        except Exception:
            return ""


def _wait_health(port: int, timeout: int = 60) -> bool:
    import time
    import urllib.request

    for _ in range(timeout):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2).read()
            return True
        except Exception:
            time.sleep(1)
    return False


def _colab_show(port: int) -> bool:
    """Hiện giao diện web ngay trong cell Colab. Trả True nếu đã hiện."""
    try:
        from google.colab import output as colab_output
    except Exception:
        return False

    try:  # Colab mới: khung web ngay dưới cell, không cần link ngoài
        colab_output.serve_kernel_port_as_iframe(port, height=1000)
        print("Giao diện web ở khung bên dưới cell này.")
        return True
    except Exception:
        pass

    try:
        from IPython.display import IFrame, display

        url = colab_output.eval_js(f"google.colab.kernel.proxyPort({port})")
        display(IFrame(src=url, width="100%", height=1000))
        print("Giao diện web ở khung bên dưới cell này.")
        return True
    except Exception:
        return False


def _tunnel(port: int, ngrok_token: str = "") -> str | None:
    """Trả link công khai, hoặc None nếu không mở được."""
    import time

    if ngrok_token:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pyngrok"], check=False)
        from pyngrok import ngrok

        ngrok.set_auth_token(ngrok_token)
        return ngrok.connect(port, "http").public_url

    import urllib.request
    import re

    base = "/content" if os.path.isdir("/content") else os.getcwd()
    bin_path = os.path.join(base, "cloudflared")
    if not os.path.exists(bin_path):
        print("Đang tải cloudflared…")
        urllib.request.urlretrieve(
            "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64",
            bin_path,
        )
        os.chmod(bin_path, 0o755)

    log_path = os.path.join(base, "cloudflared.log")
    with open(log_path, "w") as log:
        subprocess.Popen(
            [bin_path, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"],
            stdout=log,
            stderr=subprocess.STDOUT,
        )

    for _ in range(45):
        text = open(log_path, errors="ignore").read()
        match = re.search(r"https://[-a-z0-9]+[.]trycloudflare[.]com", text)
        if match and "Registered tunnel connection" in text:
            return match.group(0)
        if "429" in text and "provisioning failed" in text:
            print("Cloudflare đang giới hạn số tunnel (429). Chờ ~1 phút rồi chạy lại.")
            return None
        time.sleep(1)

    print("Không lấy được link Cloudflare. Xem log:", log_path)
    return None


def main() -> None:
    global GEMINI_API_KEY, OPENAI_API_KEY, LLM_MODEL

    print("=" * 62)
    print(" VN Market Terminal — cổ phiếu / ETF / ngành / vĩ mô Việt Nam")
    print("=" * 62)
    print("Dán key rồi Enter. Bỏ trống vẫn chạy đủ API (chấm tin bằng luật).")
    print("Gemini key miễn phí: https://aistudio.google.com/apikey")
    print()

    env_gemini = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    env_openai = (os.environ.get("OPENAI_API_KEY") or "").strip()
    env_model = (os.environ.get("LLM_MODEL") or "").strip()
    env_ngrok = (os.environ.get("NGROK_AUTHTOKEN") or "").strip()

    if env_gemini or env_openai:
        # Đã có key trong biến môi trường (Render, Docker, Colab %env): không hỏi gì.
        GEMINI_API_KEY, OPENAI_API_KEY, LLM_MODEL = env_gemini, env_openai, env_model
        ngrok_token = env_ngrok
        print("Đã đọc key từ biến môi trường — không hỏi gì thêm.")
    else:
        GEMINI_API_KEY = _ask("Gemini API key")
        OPENAI_API_KEY = _ask("OpenAI API key (tuỳ chọn)")
        LLM_MODEL = _ask("Model (trống = mặc định)")
        ngrok_token = env_ngrok or _ask("ngrok authtoken (tuỳ chọn, để có link riêng)")

    cfg = _config()
    print()
    print("Chấm tin bằng AI:", f"BẬT — {cfg[0]} / {cfg[2]}" if cfg
          else "TẮT (chưa có key, dùng luật từ khóa)")

    import threading
    import time
    import uvicorn

    def _serve() -> None:
        uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")

    # Chạy lại cell: nếu server còn sống thì dùng lại, không mở thêm cổng thứ hai
    if _wait_health(PORT, timeout=2):
        print(f"Server đã chạy sẵn tại http://127.0.0.1:{PORT} — dùng lại.")
    else:
        threading.Thread(target=_serve, daemon=True).start()

    if not _wait_health(PORT):
        print("Server không khởi động được. Kiểm tra log phía trên.")
        return
    print(f"Server chạy tại http://127.0.0.1:{PORT}")

    # In luôn "nên mua ngành nào" ngay trong cell Colab (lần đầu mất ~10-20 giây tải dữ liệu)
    try:
        print()
        _plan_data, _ = cycle_overview(ttl=0)
        print(cycle_plan_text(_plan_data))
    except Exception as exc:  # nguồn dữ liệu lỗi thì bỏ qua, API vẫn chạy bình thường
        print("(Chưa tải được chu kỳ ngành:", exc, ")")
    print()

    # Hiện giao diện ngay trong cell (Colab) trước, rồi mới thử mở link công khai
    _colab_show(PORT)

    url = _tunnel(PORT, ngrok_token)
    if not url:
        try:
            from google.colab import output as colab_output

            url = colab_output.eval_js(f"google.colab.kernel.proxyPort({PORT})")
            print("Link Colab dưới đây chỉ máy bạn mở được (dùng khi Cloudflare bị giới hạn).")
        except Exception:
            url = None

    print()
    if url:
        print("LINK CÔNG KHAI:", url)
        print("Gửi link này cho bạn bè. Link sống khi cell này còn chạy.")
    else:
        print("Chưa có link công khai — server vẫn chạy nội bộ ở cổng", PORT)

    print("\nBấm Stop (hoặc Ctrl+C) để tắt server.")
    try:
        while True:
            time.sleep(60)
    except KeyboardInterrupt:
        print("\nĐã dừng.")


if __name__ == "__main__":
    main()
