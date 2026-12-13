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
import zipfile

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
    try:
        val = fn()
    except Exception:
        # Nguồn ngoài lỗi: vẫn trả bản cũ (nếu có) để trang không mất số.
        if val is not None:
            return val, {"age": int(now - ts), "cached": True, "stale": True, "updated": ts}
        raise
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
# ==================================================================
# định giá: giá hợp lý tự động (P/E quá khứ, P/B - ROE, DCF)
# ==================================================================
"""Ba cách tính giá trị hợp lý. Mỗi cách in rõ giả định của nó.

- P/E quá khứ: EPS 4 quý × P/E trung vị 5 năm của chính mã.
- P/B - ROE: BVPS × P/B hợp lý, với P/B hợp lý = (ROE - g) / (r - g).
- DCF: tiền kinh doanh trừ capex, tăng 5 năm, chiết khấu về hôm nay.

Toàn bộ giả định (r, g, P/E mục tiêu, số cổ phiếu) do máy tự tính từ BCTC
và giá đã có, có chặn trần - chặn sàn. Không gọi AI, không bịa số.
"""

FAIR_TTL = 6 * 3600
BANK_SECTORS = {"tai-chinh"}          # ngân hàng / chứng khoán / bảo hiểm: P/B hợp hơn DCF
REALESTATE_SECTORS = {"bat-dong-san"}

FIN_KEYS_FAIR = {
    "equity": ("von chu so huu",),
    "assets": ("tong cong tai san",),
    "capex": (
        "tien chi de mua sam xay dung tscd va cac tai san dai han khac",
        "chi phi mua sam xay dung tao tai san co dinh va cac tai san dai han khac",
        "mua sam xay dung tscd",
        "chi phi mua sam xay dung",
    ),
}


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _fy(label):
    """Năm của kỳ báo cáo: '2024' hoặc 'Năm 2024' -> 2024."""
    m = re.search(r"((?:19|20)\d{2})", str(label or ""))
    return int(m.group(1)) if m else None


def _price_at(rows, iso_day):
    """Giá đóng cửa gần nhất không sau ngày iso_day."""
    best = None
    for r in rows:
        if r["date"] <= iso_day:
            best = r
        else:
            break
    return best["c"] if best else None


def _fin_pairs(fin, code, keys):
    """[(kỳ, giá trị)] của một chỉ tiêu trong một báo cáo, bỏ kỳ trống."""
    rep = (fin.get("reports") or {}).get(code) or {}
    labels = rep.get("periods") or []
    vals = _fin_pick(rep, keys) or []
    out = []
    for i, lab in enumerate(labels):
        v = vals[i] if i < len(vals) else None
        if v is None:
            continue
        out.append((str(lab), float(v)))
    return out


def _cagr(pairs, years=3):
    """Tăng trưởng kép %/năm của chuỗi (kỳ, giá trị) trong `years` năm gần nhất."""
    if len(pairs) < 2:
        return None
    last_label, last_val = pairs[-1]
    y1 = _fy(last_label)
    base = None
    for lab, val in pairs:
        y = _fy(lab)
        if y1 and y and y1 - y >= years and val > 0:
            base = (y, val)
            break
    if not base or last_val is None or base[1] <= 0 or last_val <= 0:
        return None
    span = max(1, y1 - base[0])
    try:
        return ((last_val / base[1]) ** (1.0 / span) - 1) * 100
    except (ValueError, ZeroDivisionError):
        return None


def _shares_from_cap(cap_bn, price):
    """Số cổ phiếu suy ra từ vốn hóa và giá. Lọc con số vô lý."""
    if not cap_bn or not price:
        return None
    shares = cap_bn * 1e9 / price
    if 5e6 <= shares <= 2e10:
        return shares
    return None


def fair_value(symbol: str, ttl: int = FAIR_TTL):
    """Giá hợp lý + khoảng giá + giả định. Trả (data, meta) như các hàm khác."""
    symbol = symbol.upper()

    def fetch():
        val, _vmeta = valuation(symbol)
        rows, _pmeta = bars(symbol, 3000)
        if not rows:
            raise HttpError(f"Không có giá cho {symbol}")
        price = rows[-1]["c"]
        notes = []
        shares = _shares_from_cap(val.get("market_cap_bn"), price)

        try:
            fin, _fmeta = statements(symbol, "NAM")
        except HttpError as exc:
            fin = {"reports": {}}
            notes.append(f"Không tải được BCTC năm: {exc}")

        profit = _fin_pairs(fin, "KQKD", FIN_KEYS["profit"])
        revenue = _fin_pairs(fin, "KQKD", FIN_KEYS["revenue"])
        equity = _fin_pairs(fin, "CDKT", FIN_KEYS_FAIR["equity"])
        cfo = _fin_pairs(fin, "LCTT", FIN_KEYS["cfo"])
        capex = _fin_pairs(fin, "LCTT", FIN_KEYS_FAIR["capex"])

        sector = SYMBOL_SECTOR.get(symbol) or ""

        # ---- giả định chung, tự tính và có chặn trần ----
        g_raw = _cagr(revenue, 3)
        g = _clamp(g_raw if g_raw is not None else 5.0, 0.0, 15.0)          # %/năm
        cap_bn = val.get("market_cap_bn") or 0
        r = 13.0 + (1.5 if cap_bn and cap_bn < 5000 else 0.0)                 # %/năm
        r = _clamp(r, 11.0, 18.0)

        methods = []

        # ---- 1. P/E quá khứ ----
        band = []
        if shares:
            for label, p in profit[-10:]:
                y = _fy(label)
                if not y or p <= 0:
                    continue
                px = _price_at(rows, f"{y}-12-31")
                eps = p * 1e9 / shares
                if not px or eps <= 0:
                    continue
                pe = px / eps
                if 2 <= pe <= 60:      # bỏ số vô lý (lãi quá nhỏ, giá quá lạ)
                    band.append({"year": y, "pe": round(pe, 2)})
        band = sorted(band, key=lambda b: b["year"])[-5:]
        for b in band:
            b.pop("year", None)
        pe_list = [b["pe"] for b in band]
        target_pe = _clamp(statistics.median(pe_list), 5.0, 25.0) if len(pe_list) >= 3 else 12.0
        pe_now = val.get("pe")
        if pe_now and pe_now > 0:
            eps_ltm = price / pe_now
            eps_src = "EPS 4 quý suy từ P/E hiện tại của VNDirect"
        elif profit and profit[-1][1] > 0 and shares:
            eps_ltm = profit[-1][1] * 1e9 / shares
            eps_src = f"EPS năm {profit[-1][0]} chia số cổ phiếu"
        else:
            eps_ltm = None
            eps_src = ""
        pe_value = eps_ltm * target_pe if eps_ltm and eps_ltm > 0 else None
        methods.append({
            "key": "pe",
            "label": "P/E quá khứ",
            "value": round(pe_value, 0) if pe_value else None,
            "ok": bool(pe_value and pe_value > 0),
            "why": (f"EPS {fmt_vnd(eps_ltm)} × P/E mục tiêu {target_pe:.1f}"
                    if eps_ltm else "Chưa đủ lợi nhuận để tính P/E"),
            "assumptions": [
                f"P/E mục tiêu {target_pe:.1f} — lấy trung vị {len(pe_list)} năm" if len(pe_list) >= 3
                else "P/E mục tiêu 12,0 — chưa đủ 3 năm để lấy trung vị",
                eps_src or "thiếu EPS",
            ],
        })

        # ---- 2. P/B - ROE ----
        roe = None
        if equity and profit and equity[-1][1] > 0:
            roe = profit[-1][1] / equity[-1][1] * 100
        bvps = val.get("bvps")
        fair_pb = None
        pb_value = None
        if roe is not None and bvps:
            fair_pb = _clamp((roe / 100 - g / 100) / (r / 100 - g / 100), 0.4, 6.0)
            pb_value = bvps * fair_pb
        methods.append({
            "key": "pb",
            "label": "P/B – ROE",
            "value": round(pb_value, 0) if pb_value else None,
            "ok": bool(pb_value and pb_value > 0),
            "why": (f"BVPS {fmt_vnd(bvps)} × P/B hợp lý {fair_pb:.2f}"
                    if pb_value else "Thiếu BVPS hoặc ROE để tính"),
            "assumptions": [
                f"ROE {roe:.1f}% — lợi nhuận năm {profit[-1][0]} chia vốn chủ sở hữu" if roe is not None else "thiếu ROE",
                f"Tăng trưởng dài hạn g {g:.1f}% · lãi suất chiết khấu r {r:.1f}%",
            ],
        })

        # ---- 3. DCF ----
        dcf_value = None
        dcf_note = ""
        if sector in BANK_SECTORS:
            dcf_note = "Ngân hàng / chứng khoán / bảo hiểm: dòng tiền không dùng được cho DCF"
        elif not shares:
            dcf_note = "Thiếu số cổ phiếu để chia giá trị"
        elif not cfo:
            dcf_note = "Thiếu lưu chuyển tiền kinh doanh"
        else:
            fcf = cfo[-1][1]
            capex_bn = None
            for lab, v in capex[::-1]:
                if _fy(lab) and _fy(lab) <= (_fy(cfo[-1][0]) or 9999):
                    capex_bn = abs(v)
                    break
            if capex_bn is None:
                fcf = fcf * 0.75
                dcf_note = "Chưa có capex: dùng 75% tiền kinh doanh làm dòng tiền tự do"
            else:
                fcf = fcf - capex_bn
            if fcf > 0:
                rate, gt = r / 100, 0.03
                pv = 0.0
                for t in range(1, 6):
                    pv += fcf * (1 + g / 100) ** t / (1 + rate) ** t
                tv = fcf * (1 + g / 100) ** 5 * (1 + gt) / (rate - gt)
                ev = pv + tv / (1 + rate) ** 5
                dcf_value = ev * 1e9 / shares
            else:
                dcf_note = dcf_note or "Dòng tiền tự do âm — DCF không dùng được"
        methods.append({
            "key": "dcf",
            "label": "DCF",
            "value": round(dcf_value, 0) if dcf_value else None,
            "ok": bool(dcf_value and dcf_value > 0),
            "why": (f"Tiền kinh doanh {cfo[-1][0]} trừ capex, tăng {g:.1f}%/năm 5 năm" if dcf_value else dcf_note),
            "assumptions": [
                f"Chiết khấu r {r:.1f}% · tăng dài hạn 3,0%",
                dcf_note or "đã dùng capex thật từ lưu chuyển tiền tệ",
            ],
        })

        # ---- bỏ cách lệch quá xa giá hiện tại, rồi gộp ----
        good = []
        for m in methods:
            v = m["value"]
            if not v:
                continue
            if v > price * 4 or v < price * 0.25:
                m["ok"] = False
                m["why"] = (m["why"] + " · bỏ vì lệch quá xa giá hiện tại").strip(" ·")
                continue
            good.append(m)

        weights = {"pb": 0.5, "pe": 0.3, "dcf": 0.2} if sector in REALESTATE_SECTORS else {"pe": 0.4, "pb": 0.3, "dcf": 0.3}
        if sector in BANK_SECTORS:
            weights = {"pb": 0.7, "pe": 0.3, "dcf": 0.0}
        wsum = sum(weights.get(m["key"], 0) for m in good) or 1.0
        mid = sum(weights.get(m["key"], 0) * m["value"] for m in good) / wsum if good else None
        if mid:
            low = min(m["value"] for m in good)
            high = max(m["value"] for m in good)
            if len(good) == 1:
                low, high = mid * 0.9, mid * 1.1
        else:
            low = high = None

        spread = ((high - low) / mid) if mid else None
        if not mid:
            confidence, conf_note = "không đủ", "Không cách nào tính được — thiếu BCTC hoặc mã đang lỗ."
        elif len(good) < 2:
            confidence, conf_note = "thấp", "Chỉ 1 cách tính được, nên chỉ để tham khảo."
        elif spread is not None and spread <= 0.3:
            confidence, conf_note = "khá", "Các cách tính gần nhau."
        elif spread is not None and spread <= 0.6:
            confidence, conf_note = "vừa", "Các cách tính lệch nhau vừa phải."
        else:
            confidence, conf_note = "thấp", "Các cách tính lệch nhau nhiều — đọc bảng giả định trước khi tin."

        if not shares:
            notes.append("Không suy được số cổ phiếu từ vốn hóa — khoảng giá có thể sai.")
        if len(band) < 3:
            notes.append("Chưa đủ 3 năm P/E để lấy trung vị, đang dùng P/E 12,0.")
        notes.append("Giá hợp lý là ước lượng từ số đã công bố, chậm hơn thị trường 1-3 tháng. Không phải khuyến nghị mua bán.")

        return {
            "symbol": symbol,
            "price": price,
            "price_date": rows[-1]["date"],
            "fin_year": _fy(profit[-1][0]) if profit else None,
            "range": {
                "low": round(low, 0) if low else None,
                "mid": round(mid, 0) if mid else None,
                "high": round(high, 0) if high else None,
            },
            "upside_pct": round((mid / price - 1) * 100, 1) if mid else None,
            "confidence": confidence,
            "confidence_note": conf_note,
            "methods": methods,
            "assumptions": {
                "r_pct": round(r, 1),
                "g_pct": round(g, 1),
                "g_source": "tăng trưởng doanh thu 3 năm" if g_raw is not None else "mặc định 5% (thiếu doanh thu)",
                "target_pe": round(target_pe, 1),
                "pe_years": len(pe_list),
                "shares": int(shares) if shares else None,
                "sector": sector or None,
            },
            "notes": notes,
        }

    return cached(f"fair_{symbol}", ttl, fetch)


def fmt_vnd(v):
    if v is None:
        return "–"
    return f"{v:,.0f} đ".replace(",", ".")


# ==================================================================
# backtest: luật giá trên dữ liệu thật + nhật ký điểm để sau này
# ==================================================================
"""Ba luật đơn giản, mỗi luật chỉ dùng giá và khối lượng đã có.

Tín hiệu tính ở giá đóng cửa, vào/ra lệnh ở giá mở cửa phiên sau.
Phí 0,15% mỗi chiều. Không tính thuế, trượt giá, T+2.

Điểm tổng hợp của web (watchlist) chưa backtest được vì chưa có lịch sử điểm.
Hàm signal_log_put lưu điểm mỗi phiên để vài tháng nữa làm được.
"""

BT_RULES = {
    "breakout20": "Vượt đỉnh N phiên thì mua, thủng MA N thì bán",
    "rsi30": "RSI14 dưới ngưỡng mua thì mua, trên ngưỡng bán thì bán",
    "cross": "MA nhanh cắt lên MA chậm thì mua, cắt xuống thì bán",
    "va": "Giá rơi dưới mép dưới vùng đông rồi đóng cửa trở lại thì mua; chạm mép trên hoặc rơi lại dưới mép dưới thì bán",
}
BT_COST = 0.0015           # giữ tên cũ cho chỗ khác dùng
BT_BUY_COST = 0.0015       # phí mua
BT_SELL_COST = 0.0025      # phí + thuế bán
BT_STOP_LOSS = 0.07        # cắt lỗ cứng 7% dưới giá mua
BT_TS_ATR = 2.5            # trailing stop = 2,5 x ATR14
BT_HOLD_MIN = 3            # T+2.5: bán sớm nhất sau 3 phiên
BT_TRAIN_FRAC = 0.7        # 70% đầu để học, 30% cuối để kiểm tra
BT_MIN_TRAIN_TRADES = 10   # ít hơn thì bộ tham số bị loại
BT_META_THR = 0.55         # xác suất tối thiểu để vào lệnh ở tập Test
BT_LABEL_MIN = 0.02        # lãi trên 2% thì nhãn = 1
BT_MIN_BARS = 400
BT_META_FEATURES = ("rsi14", "vol_ratio", "atr_pct", "dist_ma200", "foreign_net_5")
BT_META_LABELS = {
    "rsi14": "RSI14 lúc vào",
    "vol_ratio": "Khối lượng / MA20 khối lượng",
    "atr_pct": "ATR14 / giá",
    "dist_ma200": "Giá cách MA200 (%)",
    "foreign_net_5": "Khối ngoại ròng 5 phiên (tỷ)",
}


def _sma_at(closes, n, i):
    if i + 1 < n:
        return None
    return sum(closes[i - n + 1:i + 1]) / n


def _ma_series(closes, n):
    out = [None] * len(closes)
    total = 0.0
    for i, c in enumerate(closes):
        total += c
        if i >= n:
            total -= closes[i - n]
        if i + 1 >= n:
            out[i] = total / n
    return out


def _vol_ma_series(rows, n=20):
    out = [None] * len(rows)
    total = 0.0
    for i, r in enumerate(rows):
        total += r["v"]
        if i >= n:
            total -= rows[i - n]["v"]
        if i + 1 >= n:
            out[i] = total / n
    return out


def _atr_series(rows, n=14):
    """ATR Wilder: trung bình true range, làm mượt theo hệ số (n-1)/n."""
    out = [None] * len(rows)
    if len(rows) <= n:
        return out
    trs = []
    for i in range(1, len(rows)):
        h, l, pc = rows[i]["h"], rows[i]["l"], rows[i - 1]["c"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    a = sum(trs[:n]) / n
    out[n] = a
    for i in range(n + 1, len(rows)):
        a = (a * (n - 1) + trs[i - 1]) / n
        out[i] = a
    return out


def _rsi_series(closes, n=14):
    out = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    ag = sum(gains[:n]) / n
    al = sum(losses[:n]) / n
    for i in range(n, len(closes)):
        if i > n:
            ag = (ag * (n - 1) + gains[i - 1]) / n
            al = (al * (n - 1) + losses[i - 1]) / n
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def _bt_grid(rule):
    """Dải tham số quét trên tập Train."""
    if rule == "rsi30":
        return [{"buy": b, "sell": s} for b in (25, 30, 35) for s in (65, 70, 75)]
    if rule == "cross":
        return [{"fast": f, "slow": s} for f, s in ((20, 50), (20, 100), (50, 200))]
    if rule == "va":
        return [{"sessions": s} for s in (10, 20, 40)]
    return [{"n": n} for n in (10, 15, 20, 30, 50)]


def _bt_param_label(rule, p):
    if rule == "rsi30":
        return f"RSI mua {p['buy']} / bán {p['sell']}"
    if rule == "cross":
        return f"MA{p['fast']}/MA{p['slow']}"
    if rule == "va":
        return f"Vùng đông {p['sessions']} phiên"
    return f"Đỉnh {p['n']} phiên"


def _bt_signals(rows, rule, params=None):
    """Tín hiệu mua/bán theo luật và bộ tham số. Tính ở giá đóng cửa."""
    closes = [r["c"] for r in rows]
    n = len(closes)
    buy = [False] * n
    sell = [False] * n
    p = dict(params or {})
    if rule == "breakout20":
        m = int(p.get("n", 20))
        ma = _ma_series(closes, m)
        for i in range(m, n):
            if closes[i] > max(closes[i - m:i]):
                buy[i] = True
            if ma[i] is not None and closes[i] < ma[i]:
                sell[i] = True
    elif rule == "rsi30":
        lo = float(p.get("buy", 30))
        hi = float(p.get("sell", 65))
        rsi = _rsi_series(closes, 14)
        for i in range(n):
            if rsi[i] is None:
                continue
            if rsi[i] < lo:
                buy[i] = True
            if rsi[i] > hi:
                sell[i] = True
    elif rule == "va":
        ses = int(p.get("sessions", VP_SESSIONS))
        _poc, vah, val = _bt_va_series(rows, ses)
        vma = _vol_ma_series(rows, 20)
        for i in range(1, n):
            if None in (vah[i], vah[i - 1], val[i], val[i - 1], vma[i]) or not vma[i]:
                continue
            # hôm qua đóng dưới VAL, hôm nay đóng trở lại trên VAL: từ chối giá thấp
            if closes[i - 1] < val[i - 1] and closes[i] >= val[i] and (rows[i].get("v") or 0) >= 1.2 * vma[i]:
                buy[i] = True
            if closes[i] >= vah[i] or closes[i] < val[i]:
                sell[i] = True
    else:
        fast = int(p.get("fast", 50))
        slow = int(p.get("slow", 200))
        mf = _ma_series(closes, fast)
        ms = _ma_series(closes, slow)
        for i in range(1, n):
            if None in (mf[i], ms[i], mf[i - 1], ms[i - 1]):
                continue
            if mf[i] > ms[i] and mf[i - 1] <= ms[i - 1]:
                buy[i] = True
            if mf[i] < ms[i] and mf[i - 1] >= ms[i - 1]:
                sell[i] = True
    return buy, sell


# ---------------- cấu trúc giá trị phiên (Volume Profile / AMT) ----------------
VP_SESSIONS = 20     # số phiên dựng hồ sơ khối lượng
VP_BINS = 40         # số bước giá chia dải thấp–cao
VP_VALUE_AREA = 0.70  # vùng giá trị giữ 70% khối lượng


def _vp_profile(rows, sessions=VP_SESSIONS, bins=VP_BINS):
    """Hồ sơ khối lượng theo giá, dựng từ dữ liệu ngày có sẵn (o/h/l/c/v).

    Chia dải [thấp nhất, cao nhất] thành các bước giá rồi rải khối lượng
    của từng phiên đều trong khoảng thấp–cao của phiên đó. Đây là cách
    xấp xỉ; không phải khớp lệnh từng tick.
    """
    if not rows:
        return None
    win = rows[-sessions:] if (sessions and len(rows) > sessions) else list(rows)
    if len(win) < 5:
        return None
    lo = min(r["l"] for r in win)
    hi = max(r["h"] for r in win)
    if not (hi > lo > 0):
        return None
    step = (hi - lo) / bins
    vol = [0.0] * bins
    for r in win:
        a = int((r["l"] - lo) / step)
        b = int((r["h"] - lo) / step)
        a = max(0, min(bins - 1, a))
        b = max(0, min(bins - 1, b))
        if b < a:
            a, b = b, a
        share = (r.get("v") or 0.0) / (b - a + 1)
        for k in range(a, b + 1):
            vol[k] += share
    total = sum(vol)
    if total <= 0:
        return None
    poc_i = max(range(bins), key=lambda k: vol[k])
    left = right = poc_i
    acc = vol[poc_i]
    while acc < total * VP_VALUE_AREA and (left > 0 or right < bins - 1):
        lv = vol[left - 1] if left > 0 else -1.0
        rv = vol[right + 1] if right < bins - 1 else -1.0
        if rv >= lv:
            right += 1
            acc += vol[right]
        else:
            left -= 1
            acc += vol[left]
    mid = lambda k: lo + (k + 0.5) * step
    return {
        "sessions": len(win),
        "bins": [{"p": round(mid(k), 1), "v": round(vol[k])} for k in range(bins)],
        "poc": mid(poc_i),
        "vah": mid(right),
        "val": mid(left),
        "area_pct": round(acc / total * 100, 1),
        "low": lo,
        "high": hi,
    }


def _zone_call(close, poc, vah, val, rej_up, rej_dn, acc_up, acc_dn):
    """Việc nên làm khi đọc vùng giá đông. Trả về (mã, nhãn, câu giải thích)."""
    if acc_up >= 2:
        return ("da-len", "Đã vượt mép trên",
                "Giá đóng cửa trên mép trên từ 2 phiên liền. Đang giữ: giữ tiếp. Chưa có: chờ giá lùi về mép trên rồi mua, đừng đuổi giá.")
    if acc_dn >= 2:
        return ("da-thung", "Đã thủng mép dưới",
                "Giá đóng cửa dưới mép dưới từ 2 phiên liền. Đang giữ: bán dần hoặc đặt cắt lỗ. Chưa có: không mua.")
    if rej_up:
        return ("cho-ban", "Đẩy lên bị hụt",
                f"{rej_up} phiên trong 10 phiên vượt mép trên rồi đóng cửa quay lại. Đang giữ: canh bán khi giá không vượt được mép trên. Chưa có: đứng ngoài chờ.")
    if rej_dn:
        return ("cho-mua", "Đẩy xuống bị hụt",
                f"{rej_dn} phiên trong 10 phiên thủng mép dưới rồi đóng cửa quay lại. Chờ mua khi giá đóng cửa trên mép dưới và khối lượng tăng.")
    if close > poc:
        return ("cho", "Nửa trên vùng đông",
                "Giá ở nửa trên vùng đông. Chưa có tín hiệu rõ. Chờ thêm, không mua đuổi.")
    return ("cho", "Nửa dưới vùng đông",
            "Giá ở nửa dưới vùng đông. Chờ giá về mép dưới rồi đóng cửa bật lên; đó mới là điểm mua theo vùng đông.")


def _amt(rows, sessions=VP_SESSIONS):
    """Số liệu cấu trúc cho một mã: POC, VAH, VAL, chấp nhận / từ chối giá.

    Không có sổ lệnh L2 và khớp lệnh từng tick nên không đo được lệnh chờ
    bị hủy. Chỉ dùng giá và khối lượng để suy ra chấp nhận / từ chối.
    """
    prof = _vp_profile(rows, sessions)
    if not prof:
        return None
    last = rows[-1]
    close = last["c"]
    poc, vah, val = prof["poc"], prof["vah"], prof["val"]
    tail = rows[-10:]
    rej_up = sum(1 for r in tail if r["h"] > vah and r["c"] < vah)
    rej_dn = sum(1 for r in tail if r["l"] < val and r["c"] > val)
    inside5 = sum(1 for r in rows[-5:] if val <= r["c"] <= vah)
    acc_up = acc_dn = 0
    for r in reversed(rows[-6:]):
        if r["c"] > vah:
            acc_up += 1
        else:
            break
    for r in reversed(rows[-6:]):
        if r["c"] < val:
            acc_dn += 1
        else:
            break
    vols = [r.get("v") or 0.0 for r in rows[-20:]]
    avg = sum(vols) / len(vols) if vols else 0.0
    vol_ratio = (last.get("v") or 0.0) / avg if avg else None
    if close > vah:
        state = "trên mép trên"
    elif close < val:
        state = "dưới mép dưới"
    else:
        state = "trong vùng đông"
    action, action_label, action_text = _zone_call(close, poc, vah, val, rej_up, rej_dn, acc_up, acc_dn)
    return {
        "action": action,
        "action_label": action_label,
        "action_text": action_text,
        "date": last["date"],
        "sessions": prof["sessions"],
        "bins": prof["bins"],
        "poc": round(poc, 1),
        "vah": round(vah, 1),
        "val": round(val, 1),
        "low": round(prof["low"], 1),
        "high": round(prof["high"], 1),
        "close": round(close, 1),
        "area_pct": prof["area_pct"],
        "state": state,
        "inside5": inside5,
        "rej_up": rej_up,
        "rej_dn": rej_dn,
        "acc_up": acc_up,
        "acc_dn": acc_dn,
        "vol_ratio": round(vol_ratio, 2) if vol_ratio else None,
    }


def _bt_va_series(rows, sessions=VP_SESSIONS, bins=24):
    """POC / VAH / VAL của từng phiên, chỉ dùng dữ liệu tới phiên đó (không nhìn trước)."""
    n = len(rows)
    poc, vah, val = [None] * n, [None] * n, [None] * n
    for i in range(min(sessions, 5), n):
        prof = _vp_profile(rows[:i + 1], sessions, bins)
        if prof:
            poc[i], vah[i], val[i] = prof["poc"], prof["vah"], prof["val"]
    return poc, vah, val


def _bt_close_trade(entry, price, date, idx, units, why):
    value = units * price * (1 - BT_SELL_COST)
    return {
        "buy_date": entry["date"],
        "buy_price": round(entry["price"], 0),
        "sell_date": date,
        "sell_price": round(price, 0),
        "days": idx - entry["i"],
        "ret_pct": round((value / entry["cash"] - 1) * 100, 2),
        "reason": why,
        "entry_i": entry["i"],
    }, value


def _bt_simulate(rows, buy, sell, atr, start, end):
    """Mô phỏng từ phiên start tới end: khớp giá mở cửa phiên sau tín hiệu,
    T+2.5, bỏ phiên trần/sàn (o == h == l), phí 0,15% mua và 0,25% bán,
    cắt lỗ 7% và trailing stop 2,5 ATR14."""
    cash, units, entry, peak = 1.0, 0.0, None, 0.0
    curve, trades, markers = [], [], []
    for i in range(start, end + 1):
        r = rows[i]
        o, h, l, c = r["o"], r["h"], r["l"], r["c"]
        flat = o <= 0 or o == h == l  # trắng bên mua / bên bán
        sold = False
        if entry is not None:
            if h > peak:
                peak = h
            if i - entry["i"] >= BT_HOLD_MIN and not flat:
                fixed = entry["price"] * (1 - BT_STOP_LOSS)
                stop = max(fixed, peak - BT_TS_ATR * (entry["atr"] or 0.0))
                px = None
                if o <= stop:
                    px = o
                elif l <= stop:
                    px = stop
                if px is not None:
                    why = "cắt lỗ 7%" if stop <= fixed + 1e-9 else "trailing stop 2,5 ATR"
                    trade, cash = _bt_close_trade(entry, px, r["date"], i, units, why)
                    trades.append(trade)
                    markers.append({"date": r["date"], "type": "sell", "price": round(px, 1), "reason": why})
                    units, entry, sold = 0.0, None, True
        if entry is not None and not sold and not flat and i > start and sell[i - 1]:
            if i - entry["i"] >= BT_HOLD_MIN:
                trade, cash = _bt_close_trade(entry, o, r["date"], i, units, "tín hiệu bán")
                trades.append(trade)
                markers.append({"date": r["date"], "type": "sell", "price": round(o, 1), "reason": "tín hiệu bán"})
                units, entry, sold = 0.0, None, True
        if entry is None and not sold and i > start and buy[i - 1] and not flat:
            entry_cash = cash
            cash = cash * (1 - BT_BUY_COST)
            units = cash / o
            cash = 0.0
            peak = o
            entry = {"i": i, "date": r["date"], "price": o, "cash": entry_cash,
                     "atr": atr[i - 1] or atr[i] or 0.0}
            markers.append({"date": r["date"], "type": "buy", "price": round(o, 1), "reason": "tín hiệu mua"})
        curve.append((r["date"], cash + units * c))
    if entry is not None and units > 0:
        last = rows[end]
        trade, cash = _bt_close_trade(entry, last["c"], last["date"], end, units, "đóng cuối kỳ (tạm tính)")
        trade["open"] = True
        trades.append(trade)
        markers.append({"date": last["date"], "type": "sell", "price": round(last["c"], 1), "reason": "đóng cuối kỳ"})
        curve[-1] = (last["date"], cash)
    return curve, trades, markers


def _bt_metrics(curve, trades):
    """Chỉ số đo lường một giai đoạn. curve = [(ngày, giá trị vốn)]."""
    empty = {
        "total_ret": None, "cagr_pct": None, "max_drawdown": None, "sharpe_ratio": None,
        "profit_factor": None, "win_rate": None, "trades": 0, "avg_hold_days": None,
        "wins": 0, "avg_trade": None, "best": None, "worst": None,
    }
    vals = [v for _d, v in curve]
    if len(vals) < 2 or not vals[0]:
        return empty
    total = vals[-1] / vals[0] - 1
    years = (len(vals) - 1) / 252.0
    cagr = None
    if years > 0 and vals[-1] > 0:
        cagr = (vals[-1] / vals[0]) ** (1 / years) - 1
    peak, mdd = vals[0], 0.0
    rets = []
    for k in range(1, len(vals)):
        rets.append(vals[k] / vals[k - 1] - 1 if vals[k - 1] else 0.0)
        peak = max(peak, vals[k])
        mdd = min(mdd, vals[k] / peak - 1)
    mean = sum(rets) / len(rets)
    var = sum((x - mean) ** 2 for x in rets) / (len(rets) - 1) if len(rets) > 1 else 0.0
    sd = var ** 0.5
    sharpe = mean / sd * (252 ** 0.5) if sd > 0 else None
    wins = [t for t in trades if t["ret_pct"] > 0]
    gross_p = sum(t["ret_pct"] for t in trades if t["ret_pct"] > 0)
    gross_l = -sum(t["ret_pct"] for t in trades if t["ret_pct"] < 0)
    return {
        "total_ret": round(total * 100, 2),
        "cagr_pct": round(cagr * 100, 2) if cagr is not None else None,
        "max_drawdown": round(mdd * 100, 2),
        "sharpe_ratio": round(sharpe, 2) if sharpe is not None else None,
        "profit_factor": round(gross_p / gross_l, 2) if gross_l > 0 else None,
        "win_rate": round(len(wins) / len(trades) * 100, 1) if trades else None,
        "trades": len(trades),
        "avg_hold_days": round(sum(t["days"] for t in trades) / len(trades), 1) if trades else None,
        "wins": len(wins),
        "avg_trade": round(sum(t["ret_pct"] for t in trades) / len(trades), 2) if trades else None,
        "best": round(max((t["ret_pct"] for t in trades), default=0), 2) if trades else None,
        "worst": round(min((t["ret_pct"] for t in trades), default=0), 2) if trades else None,
    }


def _bt_feature_row(rows, i, rsi, atr, volma, ma200, frn):
    r = rows[i]
    c = r["c"]
    ma = ma200[i]
    vma = volma[i]
    return {
        "rsi14": rsi[i],
        "vol_ratio": (r["v"] / vma) if vma else None,
        "atr_pct": (atr[i] / c * 100) if (atr[i] is not None and c) else None,
        "dist_ma200": ((c - ma) / ma * 100) if ma else None,
        "foreign_net_5": frn.get(r["date"]),
    }


def _bt_logistic(X, y, iters=500, lr=0.25, l2=0.02):
    """Logistic Regression bằng gradient descent thuần Python (X đã chuẩn hóa)."""
    k = len(X[0])
    w = [0.0] * (k + 1)
    n = len(X)
    for _ in range(iters):
        g = [0.0] * (k + 1)
        for xi, yi in zip(X, y):
            z = w[0] + sum(w[j + 1] * xi[j] for j in range(k))
            z = max(-30.0, min(30.0, z))
            p = 1.0 / (1.0 + 2.718281828459045 ** (-z))
            err = p - yi
            g[0] += err
            for j in range(k):
                g[j + 1] += err * xi[j]
        w[0] -= lr * g[0] / n
        for j in range(k):
            w[j + 1] -= lr * (g[j + 1] / n + l2 * w[j + 1])
    return w


def _bt_prob(w, x):
    z = w[0] + sum(w[j + 1] * x[j] for j in range(len(x)))
    z = max(-30.0, min(30.0, z))
    return 1.0 / (1.0 + 2.718281828459045 ** (-z))


def _bt_single_returns(rows, buy, sell, atr, start, end):
    """Mỗi tín hiệu mua là một lệnh riêng: vào ở mở cửa phiên sau, thoát theo
    cắt lỗ / trailing stop / tín hiệu bán / cuối kỳ. Dùng để gán nhãn học."""
    out = {}
    for i in range(start, end):
        if not buy[i]:
            continue
        j = i + 1
        r = rows[j]
        if r["o"] <= 0 or r["o"] == r["h"] == r["l"]:
            continue
        entry = {"i": j, "date": r["date"], "price": r["o"], "cash": 1.0,
                 "atr": atr[i] or atr[j] or 0.0}
        units = (1 - BT_BUY_COST) / r["o"]
        peak = r["o"]
        exit_px = exit_i = None
        for k in range(j + 1, end + 1):
            rk = rows[k]
            o, h, l = rk["o"], rk["h"], rk["l"]
            flat = o <= 0 or o == h == l
            if h > peak:
                peak = h
            if k - j >= BT_HOLD_MIN and not flat:
                fixed = entry["price"] * (1 - BT_STOP_LOSS)
                stop = max(fixed, peak - BT_TS_ATR * (entry["atr"] or 0.0))
                if o <= stop:
                    exit_px, exit_i = o, k
                elif l <= stop:
                    exit_px, exit_i = stop, k
                if exit_px is not None:
                    break
                if sell[k - 1]:
                    exit_px, exit_i = o, k
                    break
        if exit_px is None:
            exit_px, exit_i = rows[end]["c"], end
        val = units * exit_px * (1 - BT_SELL_COST)
        out[i] = round((val - 1) * 100, 2)
    return out


def _bt_meta_fit(samples, labels, names):
    """Chuẩn hóa Z-score rồi huấn luyện. Trả bộ tham số hoặc None."""
    if len(samples) < 20 or len(set(labels)) < 2:
        return None
    cols = list(zip(*samples))
    means, stds = [], []
    for col in cols:
        m = sum(col) / len(col)
        var = sum((x - m) ** 2 for x in col) / max(1, len(col) - 1)
        means.append(m)
        stds.append(var ** 0.5 or 1.0)
    X = [[(x - means[j]) / stds[j] for j, x in enumerate(row)] for row in samples]
    w = _bt_logistic(X, labels)
    hit = 0
    for xi, yi in zip(X, labels):
        hit += 1 if (_bt_prob(w, xi) >= 0.5) == bool(yi) else 0
    return {
        "ok": True,
        "weights": w,
        "means": means,
        "stds": stds,
        "names": names,
        "samples": len(samples),
        "win_base": round(sum(labels) / len(labels) * 100, 1),
        "accuracy": round(hit / len(labels) * 100, 1),
    }


def backtest(symbol: str, rule: str = "breakout20", days: int = 1500, ttl: int = 3600):
    """Walk-forward backtest: quét tham số trên 70% đầu, kiểm tra trên 30% cuối,
    lọc tín hiệu bằng Meta-Labeling (Logistic Regression thuần Python)."""
    symbol = symbol.upper()
    rule = rule if rule in BT_RULES else "breakout20"

    def fetch():
        rows, _m = bars(symbol, days)
        if len(rows) < BT_MIN_BARS:
            raise HttpError(f"Chưa đủ {symbol} phiên để chạy (cần {BT_MIN_BARS})")
        closes = [r["c"] for r in rows]
        n = len(rows)
        atr = _atr_series(rows, 14)
        rsi = _rsi_series(closes, 14)
        volma = _vol_ma_series(rows, 20)
        ma200 = _ma_series(closes, 200)
        split = int(n * BT_TRAIN_FRAC)
        split = max(min(220, n - 80), min(n - 80, split))
        if split <= 0 or n - split < 60:
            raise HttpError("Chuỗi giá quá ngắn để chia Train / Test")

        # khối ngoại: chỉ lấy 300 phiên gần nhất, thiếu thì bỏ đặc trưng này
        frn = {}
        frn_rows = []
        try:
            frn_rows, _f = _foreign_history(symbol, 300)
        except (HttpError, OSError, TypeError, ValueError):
            frn_rows = []
        for k in range(4, len(frn_rows)):
            win = frn_rows[k - 4:k + 1]
            vals = [x.get("foreign_net") for x in win]
            if all(v is not None for v in vals):
                frn[frn_rows[k]["date"]] = round(sum(vals) / 1e9, 2)

        # 1) Grid Search trên tập Train, chọn Sharpe cao nhất, tối thiểu 10 lệnh
        grid, best = [], None
        for p in _bt_grid(rule):
            b, s = _bt_signals(rows, rule, p)
            curve, trades, _mk = _bt_simulate(rows, b, s, atr, 0, split - 1)
            m = _bt_metrics(curve, trades)
            grid.append({
                "params": p,
                "label": _bt_param_label(rule, p),
                "trades": m["trades"],
                "total_ret": m["total_ret"],
                "sharpe": m["sharpe_ratio"],
                "max_drawdown": m["max_drawdown"],
            })
            if m["trades"] >= BT_MIN_TRAIN_TRADES and m["sharpe_ratio"] is not None:
                if best is None or m["sharpe_ratio"] > best[0]:
                    best = (m["sharpe_ratio"], p)
        picked = best[1] if best else _bt_grid(rule)[0]
        buy, sell = _bt_signals(rows, rule, picked)
        tr_curve, tr_trades, _tr_mk = _bt_simulate(rows, buy, sell, atr, 0, split - 1)
        is_stats = _bt_metrics(tr_curve, tr_trades)
        grid.sort(key=lambda g: (g["sharpe"] is not None, g["sharpe"] or -99), reverse=True)

        # 2) Meta-Labeling: mỗi tín hiệu mua trên tập Train là một mẫu
        samples, labels = [], []
        sig_ret = _bt_single_returns(rows, buy, sell, atr, 0, split - 1)
        for i in sorted(sig_ret):
            f = _bt_feature_row(rows, i, rsi, atr, volma, ma200, frn)
            samples.append(f)
            labels.append(1 if sig_ret[i] >= BT_LABEL_MIN * 100 else 0)
        used = []
        if samples:
            for name in BT_META_FEATURES:
                if all(s.get(name) is not None for s in samples):
                    used.append(name)
        model = _bt_meta_fit([[s[name] for name in used] for s in samples], labels, used) if used else None
        model_note = ""
        if not used:
            model_note = "Không đủ đặc trưng để học (thiếu RSI, ATR, MA200 hoặc khối ngoại)."
        elif model is None:
            model_note = "Chưa đủ lệnh mẫu hoặc chỉ có một loại kết quả — bỏ qua bộ lọc."
        elif "foreign_net_5" not in used:
            model_note = "Không có dữ liệu khối ngoại cho đủ 5 phiên, mô hình bỏ đặc trưng đó."

        # 3) Áp bộ lọc lên tập Test
        buy_test = list(buy)
        blocked = passed = 0
        if model is not None:
            for i in range(split, n):
                if not buy_test[i]:
                    continue
                f = _bt_feature_row(rows, i, rsi, atr, volma, ma200, frn)
                if any(f[k] is None for k in used):
                    buy_test[i] = False
                    blocked += 1
                    continue
                x = [(f[k] - model["means"][j]) / model["stds"][j] for j, k in enumerate(used)]
                if _bt_prob(model["weights"], x) < BT_META_THR:
                    buy_test[i] = False
                    blocked += 1
                else:
                    passed += 1

        filter_used = model is not None and passed > 0
        if model is not None and passed == 0:
            # bộ lọc chặn hết: chạy lại không lọc để vẫn có kết quả, ghi rõ trong báo cáo
            buy_test = list(buy)
            model_note = ((model_note + " ") if model_note else "") + \
                "Bộ lọc chặn toàn bộ tín hiệu ở tập Test, nên kết quả chạy không lọc."
        ot_curve, ot_trades, markers = _bt_simulate(rows, buy_test, sell, atr, split, n - 1)
        oos_stats = _bt_metrics(ot_curve, ot_trades)

        # 4) Đường vốn chuẩn hóa về 100 tại ngày đầu tập Test
        base = ot_curve[0][1] if ot_curve and ot_curve[0][1] else 1.0
        hold_base = rows[split]["c"]
        vn_by_day = {}
        try:
            vn, _v = bars("VNINDEX", days, True)
            vn_by_day = {r["date"]: r["c"] for r in vn if r.get("c")}
        except HttpError:
            pass
        test_dates = [d for d, _v in ot_curve]
        vn_base = None
        for d in test_dates:
            if d in vn_by_day:
                vn_base = vn_by_day[d]
                break
        equity = []
        for k, (d, v) in enumerate(ot_curve):
            idx = split + k
            equity.append({
                "date": d,
                "v": round(v / base * 100, 2),
                "c": round(rows[idx]["c"], 0),
                "bh": round(rows[idx]["c"] / hold_base * 100, 2) if hold_base else None,
                "vn": round(vn_by_day[d] / vn_base * 100, 2) if (vn_base and d in vn_by_day) else None,
            })
        if len(equity) <= 900:
            thin = equity
        else:
            thin = equity[::max(1, len(equity) // 900)] + [equity[-1]]

        def ret_of(key):
            vals = [e[key] for e in equity if e[key] is not None]
            return round(vals[-1] - 100, 2) if vals else None

        is_sh = is_stats["sharpe_ratio"]
        oos_sh = oos_stats["sharpe_ratio"]
        if is_sh is None or oos_sh is None:
            verdict = "chưa đủ số để so"
        elif oos_sh >= is_sh * 0.7:
            verdict = "ổn định — tập Test giữ được phần lớn phong độ"
        elif oos_sh > 0:
            verdict = "yếu hơn — tập Test mất một phần lợi thế"
        else:
            verdict = "cảnh báo — tập Test không giữ được lợi thế"

        weights = []
        if model is not None:
            for j, name in enumerate(model["names"]):
                wt = model["weights"][j + 1]
                weights.append({
                    "name": name,
                    "label": BT_META_LABELS.get(name, name),
                    "weight": round(wt, 3),
                    "effect": "tăng xác suất thắng" if wt > 0 else "giảm xác suất thắng",
                })
            weights.sort(key=lambda x: abs(x["weight"]), reverse=True)

        payload = {
            "symbol": symbol,
            "rule": rule,
            "rule_label": BT_RULES[rule],
            "params": picked,
            "params_label": _bt_param_label(rule, picked),
            "from": rows[0]["date"],
            "to": rows[-1]["date"],
            "bars": n,
            "split_date": rows[split]["date"],
            "train_bars": split,
            "test_bars": n - split,
            "cost_pct": BT_BUY_COST * 100,
            "costs": {"buy_pct": BT_BUY_COST * 100, "sell_pct": BT_SELL_COST * 100},
            "rules": {
                "hold_min": BT_HOLD_MIN,
                "stop_loss_pct": BT_STOP_LOSS * 100,
                "trailing_atr": BT_TS_ATR,
                "illiquid_filter": "bỏ phiên có giá mở = cao = thấp",
            },
            "stats": oos_stats,
            "in_sample": is_stats,
            "benchmark": {
                "label": "Mua và giữ " + symbol,
                "total_ret": ret_of("bh"),
                "vnindex_total_ret": ret_of("vn"),
            },
            "equity": thin,
            "markers": markers,
            "trades": ot_trades,
            "learning_report": {
                "grid": grid,
                "min_train_trades": BT_MIN_TRAIN_TRADES,
                "best": {
                    "params": picked,
                    "label": _bt_param_label(rule, picked),
                    "sharpe_is": is_sh,
                    "picked": best is not None,
                },
                "stability": {
                    "sharpe_is": is_sh,
                    "sharpe_oos": oos_sh,
                    "ret_is": is_stats["total_ret"],
                    "ret_oos": oos_stats["total_ret"],
                    "verdict": verdict,
                },
                "model": {
                    "ok": model is not None,
                    "threshold": BT_META_THR,
                    "features": [{"name": k, "label": BT_META_LABELS.get(k, k)} for k in used],
                    "samples": model["samples"] if model else len(samples),
                    "win_base": model["win_base"] if model else None,
                    "accuracy": model["accuracy"] if model else None,
                    "weights": weights,
                    "blocked_signals": blocked,
                    "passed_signals": passed,
                    "filter_used": filter_used,
                    "note": model_note,
                },
            },
            "note": ("Học trên 70% đầu, kiểm tra trên 30% cuối. Tín hiệu tính ở giá đóng cửa, khớp ở giá mở cửa "
                     "phiên sau. T+2.5, phí mua 0,15%, phí và thuế bán 0,25%, bỏ phiên trần/sàn, "
                     "cắt lỗ 7%, trailing stop 2,5 ATR14. Kết quả quá khứ không lặp lại."),
        }
        return payload

    return cached(f"bt6_{symbol}_{rule}_{days}", ttl, fetch)


def _signal_log_init():
    with _cache_lock:
        conn = _cache_conn()
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS signal_log ("
                "day TEXT, symbol TEXT, score REAL, close REAL, PRIMARY KEY (day, symbol))"
            )
            conn.commit()
        finally:
            conn.close()


def signal_log_put(day: str, items: list):
    """Lưu điểm watchlist của một phiên. Lỗi thì bỏ qua, không làm hỏng API."""
    rows = []
    for it in items or []:
        sym = (it or {}).get("symbol")
        score = (it or {}).get("score")
        if not sym or score is None:
            continue
        rows.append((day, str(sym).upper(), float(score), (it or {}).get("close")))
    if not rows:
        return 0
    try:
        _signal_log_init()
        with _cache_lock:
            conn = _cache_conn()
            try:
                conn.executemany(
                    "INSERT OR REPLACE INTO signal_log (day, symbol, score, close) VALUES (?, ?, ?, ?)",
                    rows,
                )
                conn.commit()
            finally:
                conn.close()
        return len(rows)
    except (sqlite3.Error, OSError, TypeError, ValueError):
        return 0


def signal_log_stats(symbol: str | None = None):
    """Số phiên đã lưu điểm — dùng để biết khi nào backtest điểm tổng hợp được."""
    try:
        _signal_log_init()
        with _cache_lock:
            conn = _cache_conn()
            try:
                if symbol:
                    rows = conn.execute(
                        "SELECT day, score, close FROM signal_log WHERE symbol = ? ORDER BY day",
                        (symbol.upper(),),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT day, score, close FROM signal_log ORDER BY day"
                    ).fetchall()
            finally:
                conn.close()
    except (sqlite3.Error, OSError):
        return {"sessions": 0, "first": None, "last": None, "rows": []}
    days = sorted({r[0] for r in rows})
    return {
        "sessions": len(days),
        "first": days[0] if days else None,
        "last": days[-1] if days else None,
        "rows": [{"day": r[0], "score": r[1], "close": r[2]} for r in rows][-400:],
    }


# ==================================================================
# xuất BCTC ra Excel (.xlsx) — tự ghi zip + XML, không thêm thư viện
# ==================================================================
def _xml_esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _col_name(idx: int) -> str:
    name = ""
    idx += 1
    while idx:
        idx, rem = divmod(idx - 1, 26)
        name = chr(65 + rem) + name
    return name


def _sheet_xml(rows) -> str:
    out = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>',
        "<sheetData>",
    ]
    for r_i, row in enumerate(rows):
        cells = []
        for c_i, val in enumerate(row):
            ref = f"{_col_name(c_i)}{r_i + 1}"
            if val is None or val == "":
                continue
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cells.append(f'<c r="{ref}" s="{"2" if r_i else "1"}"><v>{val}</v></c>')
            else:
                style = '1' if r_i == 0 else "0"
                cells.append(f'<c r="{ref}" t="inlineStr" s="{style}"><is><t>{_xml_esc(val)}</t></is></c>')
        out.append(f'<row r="{r_i + 1}">{"".join(cells)}</row>')
    out.append("</sheetData></worksheet>")
    return "".join(out)


def xlsx_bytes(sheets) -> bytes:
    """sheets = [{'name': str, 'rows': [[ô, ...], ...]}] -> nội dung file .xlsx."""
    import io
    import zipfile

    sheets = [s for s in sheets if s.get("rows")][:8]
    n = len(sheets)
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(n)
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        f"{overrides}</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>'
    )
    sheet_tags = "".join(
        f'<sheet name="{_xml_esc(s["name"][:31])}" sheetId="{i + 1}" r:id="rId{i + 1}"/>'
        for i, s in enumerate(sheets)
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{sheet_tags}</sheets></workbook>"
    )
    wb_rels = "".join(
        f'<Relationship Id="rId{i + 1}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{i + 1}.xml"/>'
        for i in range(n)
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{wb_rels}<Relationship Id="rId{n + 1}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/></Relationships>'
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="3">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        '<xf numFmtId="4" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
        '</cellXfs></styleSheet>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        z.writestr("xl/styles.xml", styles)
        for i, s in enumerate(sheets):
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", _sheet_xml(s["rows"]))
    return buf.getvalue()


# ==================================================================
# END NEW-BACKEND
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
        "EuH/AE3BODgjYQAA"
    ),
    "styles.css": (
        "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"
    ),
    "app.js": (
        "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"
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

    # Vùng giá đông: dùng luôn 260 phiên đã tải, không gọi thêm mạng.
    zone_action = zone_label = zone_state = None
    try:
        _z = _amt(rows)
        if _z:
            zone_action, zone_label, zone_state = _z["action"], _z["action_label"], _z["state"]
    except (ValueError, KeyError, TypeError, ZeroDivisionError):
        pass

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
        "zone_action": zone_action,
        "zone_label": zone_label,
        "zone_state": zone_state,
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
                "zone_action": item.get("zone_action"),
                "zone_label": item.get("zone_label"),
                "zone_state": item.get("zone_state"),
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

    value, meta = cached("watchlist_v3", ttl, fetch)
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


@app.get("/api/structure/{symbol}")
def api_structure(symbol: str, days: int = Query(400, ge=60, le=3000)):
    """POC, VAH, VAL và trạng thái chấp nhận / từ chối giá của một mã."""
    rows, _m, meta = _quote(symbol, days)
    data = _amt(rows)
    if not data:
        raise HTTPException(status_code=404, detail="Chưa đủ dữ liệu giá để dựng vùng giá trị")
    return {**data, "symbol": symbol.upper(), "meta": meta}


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
        "structure": _amt(rows),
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


@app.get("/api/valuation/{symbol}")
def api_valuation(symbol: str):
    """Giá hợp lý + khoảng giá + giả định, tính tự động từ BCTC và giá."""
    symbol = symbol.upper()
    if symbol in ETF_SYMBOLS or _is_index(symbol):
        raise HTTPException(status_code=400, detail="Chỉ áp dụng cho cổ phiếu")
    try:
        data, meta = fair_value(symbol)
    except HttpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {**data, "meta": meta}


@app.get("/api/backtest")
def api_backtest(
    symbol: str = Query("FPT", min_length=1, max_length=12),
    rule: str = Query("breakout20", pattern="^(breakout20|rsi30|cross|va)$"),
    days: int = Query(1500, ge=400, le=3000),
):
    """Chạy một luật giá trên dữ liệu thật, so với mua-giữ và VN-Index."""
    symbol = symbol.upper()
    if symbol in ETF_SYMBOLS or _is_index(symbol):
        raise HTTPException(status_code=400, detail="Chỉ áp dụng cho cổ phiếu")
    try:
        data, meta = backtest(symbol, rule, days)
    except HttpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {**data, "rules": BT_RULES, "log": signal_log_stats(symbol), "meta": meta}


@app.get("/api/financials/{symbol}/xlsx")
def api_financials_xlsx(symbol: str, type: str = Query("QUY", pattern="^(QUY|NAM)$")):
    """Tải BCTC ra file Excel: 3 sheet, đơn vị tỷ đồng, đóng băng hàng tiêu đề."""
    symbol = symbol.upper()
    if symbol in ETF_SYMBOLS or _is_index(symbol):
        raise HTTPException(status_code=400, detail="Chỉ áp dụng cho cổ phiếu")
    try:
        data, _meta = statements(symbol, type)
    except HttpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    sheets = []
    for code in ("CDKT", "KQKD", "LCTT"):
        rep = (data.get("reports") or {}).get(code) or {}
        periods = rep.get("periods") or []
        rows = (rep.get("rows") or [])
        if not periods or not rows:
            continue
        body = [["Chỉ tiêu", *periods]]
        for row in rows:
            body.append([row.get("name") or row.get("code"), *row.get("values")])
        sheets.append({"name": rep.get("label") or code, "rows": body})
    if not sheets:
        raise HTTPException(status_code=404, detail="Chưa có báo cáo tài chính cho mã này")
    blob = xlsx_bytes(sheets)
    fname = f"{symbol}_BCTC_{type}_{datetime.now(VN_TZ).date()}.xlsx"
    return Response(
        blob,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/signal-log")
def api_signal_log(symbol: str | None = Query(None, max_length=12)):
    """Lịch sử điểm watchlist đã lưu (để backtest điểm tổng hợp sau này)."""
    return signal_log_stats(symbol)


@app.get("/api/watchlist")
def api_watchlist():
    """Danh sách cổ phiếu đáng chú ý (k-means + Isolation Forest, dữ liệu thật)."""
    try:
        data, meta = watchlist()
    except HttpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    # Lưu điểm phiên này để vài tháng nữa backtest được điểm tổng hợp.
    try:
        signal_log_put(str(data.get("as_of") or datetime.now(VN_TZ).date()), data.get("items") or [])
    except Exception:
        pass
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
