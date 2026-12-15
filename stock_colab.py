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


NAME_VI = {
    "sbv_usd_central_rate": "Tỷ giá trung tâm (NHNN)",
    "sbv_usd_reference_buy": "Tỷ giá mua vào của NHNN (tham khảo)",
    "sbv_usd_reference_sell": "Tỷ giá bán ra của NHNN (tham khảo)",
}


def _value_text(unit: str, value, fallback: str) -> str:
    """Số về đơn vị dễ đọc: USD -> tỷ USD, VND billion -> tỷ đồng."""
    if value is None:
        return fallback or ""
    u = (unit or "").strip()
    v = float(value)
    if u == "USD":
        if abs(v) >= 1e9:
            return _vnum(v / 1e9, 2) + " tỷ USD"
        return _vnum(v / 1e6, 0) + " triệu USD"
    if u == "million USD":
        return _vnum(v / 1000, 2) + " tỷ USD"
    if u == "VND billion":
        return _vnum(v, 0) + " tỷ đồng"
    if u == "VND billion/session":
        return _vnum(v, 0) + " tỷ đồng/phiên"
    if u == "VND/USD":
        return _vnum(v, 0) + " đ/USD"
    if u in ("% of assigned plan", "% of annual plan"):
        return _vnum(v, 2) + "% kế hoạch"
    if u == "%/year":
        return _vnum(v, 2) + "%/năm"
    if u == "percentage points":
        return ("+" if v > 0 else "") + _vnum(v, 2) + " điểm %"
    if u == "%":
        return _vnum(v, 2) + "%"
    return fallback or (_vnum(v, 2) + (" " + u if u else ""))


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
                    "name": NAME_VI.get(it.get("indicatorId")) or it.get("indicatorName"),
                    "group": _group_vi(it.get("group") or ""),
                    "group_raw": it.get("group"),
                    "subgroup": it.get("subgroup"),
                    "unit": it.get("unit"),
                    "frequency": it.get("frequency"),
                    "period": period,
                    "value": safe_float(it.get("value")),
                    "valueText": _value_text(it.get("unit"), safe_float(it.get("value")), it.get("valueText")),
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

    return cached("macro_snapshot2", ttl, fetch)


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
    "customs_export_value_ytd",
    "customs_import_value_month",
    "mpi_fdi_realized",
    "mpi_fdi_registered_total",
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
- DCF: chỉ hiện để tham khảo, không gộp vào giá hợp lý.
- DCF ngược: giá hiện tại đang giả định dòng tiền tăng bao nhiêu %/năm.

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

        # ---- 3. DCF (chỉ để tham khảo, không dùng trong giá hợp lý) ----
        dcf_value = None
        dcf_note = ""
        fcf = None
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
            "label": "DCF (tham khảo)",
            "value": round(dcf_value, 0) if dcf_value else None,
            "ok": bool(dcf_value and dcf_value > 0),
            "ref_only": True,
            "why": (f"Tiền kinh doanh {cfo[-1][0]} trừ capex, tăng {g:.1f}%/năm 5 năm" if dcf_value else dcf_note),
            "assumptions": [
                f"Chiết khấu r {r:.1f}% · tăng dài hạn 3,0%",
                "Không dùng trong giá hợp lý: mỗi doanh nghiệp cần giả định riêng.",
            ],
        })

        # ---- 4. DCF ngược: giá hiện tại đang giả định dòng tiền tăng bao nhiêu ----
        reverse = None
        if fcf and fcf > 0 and shares and price:
            target_ev = price * shares / 1e9          # tỷ đồng
            rate, gt = r / 100, 0.03

            def _pv(gx):
                pv = 0.0
                for t in range(1, 6):
                    pv += fcf * (1 + gx) ** t / (1 + rate) ** t
                tv = fcf * (1 + gx) ** 5 * (1 + gt) / (rate - gt)
                return pv + tv / (1 + rate) ** 5

            lo, hi = -0.30, 0.80
            implied = None
            if _pv(lo) <= target_ev <= _pv(hi):
                for _ in range(60):
                    mid_g = (lo + hi) / 2
                    if _pv(mid_g) < target_ev:
                        lo = mid_g
                    else:
                        hi = mid_g
                implied = (lo + hi) / 2 * 100
            if implied is not None:
                hist = round(g_raw, 1) if g_raw is not None else None
                gap = implied - hist if hist is not None else None
                if gap is None:
                    verdict = "khong-ro"
                elif gap > 5:
                    verdict = "cao-hon"
                elif gap < -5:
                    verdict = "thap-hon"
                else:
                    verdict = "gan"
                reverse = {
                    "implied_g_pct": round(implied, 1),
                    "hist_g_pct": hist,
                    "r_pct": round(r, 1),
                    "terminal_g_pct": 3.0,
                    "years": 5,
                    "fcf_bn": round(fcf, 0),
                    "verdict": verdict,
                }

        # ---- bỏ cách lệch quá xa giá hiện tại, rồi gộp ----
        good = []
        for m in methods:
            v = m["value"]
            if not v or m.get("ref_only"):
                continue
            if v > price * 4 or v < price * 0.25:
                m["ok"] = False
                m["why"] = (m["why"] + " · bỏ vì lệch quá xa giá hiện tại").strip(" ·")
                continue
            good.append(m)

        weights = {"pb": 0.6, "pe": 0.4} if sector in REALESTATE_SECTORS else {"pe": 0.5, "pb": 0.5}
        if sector in BANK_SECTORS:
            weights = {"pb": 0.7, "pe": 0.3}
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
        notes.append("DCF chỉ để tham khảo, không dùng trong giá hợp lý: mỗi doanh nghiệp cần giả định riêng.")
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
            "reverse_dcf": reverse,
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

    return cached(f"fair2_{symbol}", ttl, fetch)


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
        "Ef8Hm7SA/ThiAAA="
    ),
    "styles.css": (
        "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"
    ),
    "app.js": (
        "H4sIAEy1IGsC/+y9fY8b93ko+r8+xXgix2TEnX2RVpZX0grSSrJ1LMmqtJHrs2e7OySH5GTJGWpmyF1mDwEHwe3BRRE0PmlP"
        "UaRBrRhurtsEaZsUQaQbFOiq+R7rT3Kfl9/rvJBc2entPbgGrOX83l+f3/P+LH/LefrQeeAnB0HmbAfJIIz8vvPlx3/hdJI4"
        "yoKo7Xxr+VwrjtLMSTM/C5zrzvE5xxkEmb/hRKN+vwFf6WTQjPsbjnv30baLCZ0wehwM4ySDtPf/6P3bMnF7Mgwg6Y++/RGl"
        "BFnniax6Z/Xp3acPL65QRhq0sjh50h91dSetnp9k6YZzPMWvfuy3g7b68tPsPqTI76afQMmdXarnR+1+oD6HR1AI54KDW2k4"
        "MEX460w5Tw5HduqHt5Iw6OiEsd/Pl2lmxZTHoz5OtJkE/kE8ytZ4Ws3stj+Bkayur6zw9614hP13/H4aNM5Nr54Ta30e1rmW"
        "Bv26c33Tacet0SCIMu/ZKEgmT4I+rQ5lXxXlgz5WCNt2+W6Q3ekH+PPW5F4bs6GD5W85SzP+czpxMvCz2WXUmYg62G8b/lmj"
        "rqPg0LkXZX3v4WjQDJK71FbNHYdLTx+6DVh4OGDhYDS4m/itLIyj22E3xE1tN5yBf1Sa40xx1J1RRMlOZ5DVxg1HdIlnMew4"
        "tbFz/fp1Wn/nv/93h79gZQM4c0Ebk3g8Xpg+9B/WxvW6kwTZKIkc98uPf+RehVbEd9SpteserwGUu3puqrtOwy60pnpvOOmo"
        "0wmP4Lfr/gGGsn/+eOxswtm84bgXXAeOkzs9fyznX4ff3P903xplq59Cq1/DcDp9PzPHowYzGuJoxs41/mzHhxENT1QwxjJs"
        "5TdLzu1aOvRxrH6aXnfPH/Ogp+4mTEqvcsNx33Tr02vLWHjTnmY2MWf5xtj55jdhSG/A7FaKK8qHtQnDGDvLzmrwzlVR74Gf"
        "9Ty/mdaadWfzurO6sqJr40o3sTgkNnD8FxzXibq9k59D76cvf2OuDZVtOKtcSOSam+IP7/vNoF9rRsagmxGOGv6tGLb4hgJi"
        "bLDc1FOkhrVaHBZsBRdqYJvl4/G7cS1LjaHgh+zeWLIUlozWCG5nDbqj3wkCrdpteA28KD6s1cVgnCUHWqnLpU3hfFw2JjU+"
        "ffkPvnMUR13XLHLxsrHkcOSNHlJoGFqYOsPeyYvMyZLf/+Ppyx+39s3qVy5fmlmfmp863fD05U/sFiqrcJNTWNOTTydmHWP9"
        "grRVS60T/SRLwqgLDdy4geDAS4Jh328FteWdb17bdHeXuw2n1iIYWTt23G+6cF++6Q+GVwEqutfoq5/RxyZ9dOnjLfct/Hg2"
        "iuHTme60dus5kBRkT+BZHqW1LDjKGs5BGLUNeAQHzk0pfwnzYVj4Z4te9gzK4Zfe7HaMaUYdSHBpP+GHR3f1oT9AFMDFHDha"
        "NeoPJuzgF30gmKIxnvPTSdRy9JEbhrUhrDSPjHtMAjxg/qEfZk4nyFo9LiE3+A3I9+IDrgGvPOAog7QLNfbvn778q9A5f4wF"
        "eLBT2lQH9msiistOvqO6wNLfSeOoVr8qSmAv3/HagM2E8NZy4/Kby0zh7sLAnNoeDGPKXfSS+JCeujtJAg8xVKMGp/o0mD1N"
        "57+5jNvMfXO3sBiMruOP+lnqteJ+nOBufOPyrfWbFy/CvcqVaMZJO0i2ZLmk2/Rrq1cuAthYvwL/rFxqON7b9WK9DpwQr+MP"
        "wv4E6r3lwpMeJG7DfRJ048D59j23kU7SLBgsjcJG6kfpUhokYeet8nbS8Lt4ZlZXzWe8nfiHgJA0cI86Ydc8FC0+hIStiHPQ"
        "kjdcXX3ERT1etp2wvVt38ikwiDRL4gnvdT4XusD9o+HWWmoUtFn6cg0BL6ZB4vSCdN4g8TV9g4saP71+EHXx2OsZcBOdMEnx"
        "wnGxnZVdr6UzEaPVeVZLAGdXrbLyHFAdeCm4YbiV31i59fbNS7focf7GrYtrl1fvuH+oFeQ7lzGC3wfkgjBeAB0+UgryRvbx"
        "EQSsTkxo4A9rtYSgYuJByaDeEAWxGgA3RNtlXdlWWd2WqghYtT70G7w2+bwPw3bWAzTcu6xzhnEYZY/9djhKkS5Q6QApUzgM"
        "kOatrevkTtgHhD9LRoHRuN866NI7YnaOL/DqFVcWm+7yryn/iYd41FK9QgA5hpAQjgPRPCDGMDL4/2Y6BMT/sQ8VJMXg+IBN"
        "Y0KkaAgxGyCdQmoWoGaXaJxjpx2m8CZNRFEYgZPFcT8Lh5gZRH6zH7RVphwg7HzLJ/rp2Dkqb2VSlqzrB0yC8GDgYOBf3of/"
        "Amv+JJsQqUTr5up69Ge6GPiM/HHYpWWYC0LLaambfXj0vMxvuoT73/HhJao1s4hO1zFRapHnt9t3xlD1fgigLwqSmtvqh60D"
        "eKZrqpzjnKUDqtbklxVb9bK42+0HNRdJoDHcIERZATXEkYgna1bz4zA4NNsfU/vjWe2PvbBNXbhYeQlfcZyquH3UouwZKe6n"
        "8F0rFLgqd8oi1FR5KqPpEfjiHuNxkNCQEQl+g+ELk/WezKpTKx+Ir5qCtbqRQ3ycS1qgdK7+If7sw/TL6qdZDFtYrE/pXP8J"
        "/hTwkjkdJe3g3c8AXrpc55b4LOsyyDqi1J2sUzom2tOyQVGGGBX9TsvqD2M4l5OS+pzB9R/R77LqA7+VxCW1KZ0rP8CfZXXh"
        "SUhLqmIy13wIv2YjRUit/JPz6pPTl38ddZ3W6YtfDJ2oB3/KeRKaF/H4zt3Hd568t/fgCTKpHHmGAM5fWSFaic7EhvPOCn/S"
        "Futc2JYN56LMo9XV37xysvAKAmVYAd0WTlCWdqaSK9MaJQnc1ae0PAJKVDBzCDh44l7Wb1gXDJEJfVvMO5YEHXgvelvcT03f"
        "MtVLL2y3g6iIfPCWmSPk7eTcrj+ETL2gO1h8F0kbnqLceIMGXJIoheTFiTowdqDPrmGTeSSuBBTkLjw+gJWXPn+7KwrzDa+6"
        "yg2nopp9S6va5ptq38iKsuJWWrevoijfQPOqVRSk62ZcLFEMLhecHULax36/Zp+SBu8hFFOHpPiyjcM0bIb9MJsAxhd1A+uR"
        "I2y35ITZZ1G8B/Pe7jTwEyCvFmM3cuF70XCkKFVKWQoxyVXsUE69FR/ZpWB8SJZgOaQlOXU7HASIPSOL7CounOqiZF24H3Mx"
        "Wn2ogG3Eo6xmtGjcpmeEyOtmYU9GgZcl4UCD0DeeSSpXjd14t2EgNZcX2hXPsb5K03NObiqw+XJETISbCEqRQEZYo2hkJNPd"
        "Zfh3mdu88ew6YgVB1Irbwbcf39uKB4Cf4g4/q1tk9BvYjCeWWBE9GnnX8wojWMv3th/cR0r+WjscSz5gL8zcTeIMbr7fO/k1"
        "gP/s5OcDoLdPX3w+cQYnnznu+WNkvTyrT13BFby2DA1s7suRTGG/Af2c1605VlXUcUyiojAyqrQEYAMZlomAH1M54GvNTSP1"
        "2nJz07F4nINRFrSRv4njT7wIGSkAGxMPuSaKxyn/zKgZHPGVpFfBRTZwAlNrB0fEh/m33zgkRWF2sb1GdXOm3wHcu+a6agun"
        "5/LrpY9fEgwAQudPoMUZmVG75PBiZ0A4wGsqwYSuOAPNDvSto4MLu4IXHJ7OpBsghypOEedyASZlO3K3dl19ySDdfIQWGm3h"
        "5hJ/zWCRTgaQAi2rNxtSFJU9GXgka0o/DLNezb2zCuAaNi6ffvfbd6oy3LqCDPRuKaEZXnTuqYosqL2FWAWvBD4a1+lV232r"
        "7tGSMvSxboz5NL5O+/zY5npwzLd3MhC8Mtr2GU9Qya7THhqbFhNdnNbkCagj5ik/iKlubF59ke1e6MmS2MrcRyvHAbVQmzTs"
        "Mw+W6GXe4lIaCNm08KyrM8wV6wbr1331Qx9h5emLz0LEnv8SPp6N/OjLj/+Oj7AG+TMBvsbC5BMDYCVRI8ZaIsfG9MyhaoxQ"
        "lNSjvH368pdOPzx9+T9GxC6mBgHiouyZEF4CaZTYxSMACe2bcJvgHAQoe1hdqdcbgCseuOLcCvATJIl+O1VvxCHeoI6ggDcI"
        "0tTvBlAfvlx5BC1UujhZA9R0EySUCZkgYLuECdwO/io+LlAKxs2PCz0rAkLWQn5dxKf5yHDDLT8BaK9AdbFAFg+NfC5hfpfV"
        "wedGPiEhPT745CxQkSAe1kSRUsggFoVhi9Vu9boOC/egaq+72rZEfCKtgaJUEvQ58OgPnMif4DP20fZtxyg6yaDgqpII5jov"
        "Jhhj4QcUDu2kH1x3Ueax5Peh3Y0k7PYyvSzyCOKreq2ZbD64ubbiyJkP/DUSt+X7zn8W1oC4yIAltPxo7KdO2AYoiUlL549D"
        "A4lY5vxNqz3xcNMXv97Wu20eNM324QPGzGvRFd6CUFE88AtTEX1T53sgzy3fR1yG4+lVIULitCVcn4IIacDLBrjHsBee/H1E"
        "N04kblgP5TB70vOTgOoM8OoG7T1+UG84tYE3zMTXcj6/7nwLBYzOhsDRrUEhKAKM3rqAO7RUxw5Q9+67285B7/Tlj4dOHyBP"
        "1EOm1wZKj/OdANG/YfYc9+FlEgLXQjIKkS9reW/CUG3rEeNdkoepRgAY7Ms/9+HP6PTFLyJjCHLS3LtcoTeEwJ47F6mytzcd"
        "NaWy3t6HnE9CJ+rGpy+eh05y8s9Rlzssk7kP8NgEcBf2Ing+6XLSuKxUKX+nMcJt8mmPrXLN0aRuj2MbuTjt2I9688cwTOJh"
        "bgA6aUbvVEh3vauBLQpn8zg8nhS4aEbKAQEj70DcaTNrzFnjkqyUs1IGFbKAiWIblxRvKYq6XJKcLPGhdXPikqafzJSW7NCu"
        "mkfY3c6fKPdhbseLO7C7gHBlJ38vBAOHtCYa1j3NZxhnplhJbKeZscs7xVxqQwY/rtdnyFR23G/cunLl8sotnOI33r65fmvr"
        "Hbei/83rrKFSJgcrG9as8rt5IZKUFV1eVLJDz8HNoxCP8UTJg84k73lt6U7L7/dxKbkOHqsNqY6AIKblwRm11EWcV5+QMKZS"
        "DIRYD7XM21IuW16vuzSQUPQshwGdj1XnY+p4qiRJsuWiRKkgG9LPF6KgqEuw43keI5bMm0tveIAv4f7u7AKQLeY24yyLB6LA"
        "rnxcOHuJm829LpwoOBw0nhsi7ZzFRzCwkTJwRFVcm9SPJDKSKhytyA8g0ISaVanEqUpLOYpvoMruARJVzzEF1Cg1d0CBL0rZ"
        "yA2bW93q/f4ffad18iunbaD1qDIT9TzFk1H7E2bBINUoRiuJb3icRguv33TIgSc9CYe5RafC9ppTUvWShyVLTs2jCqJbjbke"
        "nBFPHuvyBBe3AT3CWTHaSEmIMM9tB56Vg9OXv3JkY8MgCWPS0CN9MMCOASluEVesCU88/HwO1M+rT05+OnEQlez7XdQuJf0j"
        "rCAUmCpQ5a+270xqvvoEVaM+a1lHYPzqC2dw8mt9BhaQ3xLXYC41rZXpeuHwMQkdNH12mJDIgpWXoLUlLJQarB8mWVFvGZcU"
        "iyt+TRL47YnJFyrmIs9n1VV55snUDXvj6OJKCQ7SHAGIURcTBwb4AzHwLXYLsu+EAIi5dzbHMWXSCVmL1F4JsiFGtxAvxVSK"
        "LOGg4SglH4B1Fc0FEh2VyKC5niZG+I1pzZJBt1jGXS/wipomR01Lmc+V8VUUd4konDLmihDJEe+07eTWnnhF9FPruphcMCvD"
        "FBHnuDOieZtjJxTf8Qyh5rvJQun4oZY9CHQgyG6y1nlNaZWpE8/KeJUqAN8wzr7zWnthLjkfUZZ41wv8J56hvnA9uCc5oG2j"
        "3wcwUji37qbJrhLPHXcy/fLjv7P4+RU8LiQAxO5cQGD3d65aqQVZXTTk5QrBhjlldRjEZmN7pTwwWSDPAGO+Eh9Pg4NGQloi"
        "39O9IOsozheqegY3MJXQRc1ZJznTfdglEvJoDUbcAGQZLfWF5Hgm490oD6dyCTC6JDtLJT88UxdwuueWz0ls5o2vXBYxY4hz"
        "KxRHWVWFGPO4BzVDD0TCrLuAseNwUw2FzNuvygrlP+j0VhaJJwu/lpKR0RWeD1GmLgt7cUSAXOkSQI27kFUl0KbjJ4uYA57m"
        "Ltf+u+HJc2S2MTfKVro4f4zK4oy4wSN3A4imsAVHdDREHg/gk/tzmLKvAyKk+M/GM2xgsSG+DfauRLKK4GNBdnCVTsrNewCD"
        "T198EcFg4pPnESwO0tWzpdU37+09+eDbj7fu7N2/eevOfdJK6QaIfiJXiH4AyE3YVOgWTDVyno0mOOlftvApQUyre/ryByG0"
        "hISUrflhvhOG9EBYLBmPinjnlTDcD5eaWEQjR5BXxwLVOyOwPxjk5wPny4//ZstcjC8//gnp63zfOQoGfGwi5+jki8xzxD4O"
        "e7SR/dOXPwmdg95ogozCwchfbkJ1z9gzQc0FBLTNwS5hmh4xftWpXI4d6V6CJXvBmPHpi5+NnDayPgh17p2+/D8RVf0nwF8T"
        "HECKaDQg0J852ckvop5ratQOJ/kBYJoeAH7VqZwHdCqpTipUoIihwC2090qJDgWGYVzg+VsmchX0UENUEIQxNqiOasikx6hx"
        "N1Lfyw/Zmb39+bdbnkp4ep2sh7fzJ5A6gNOROReB+FhdcbohECbm1hZe5pJnWc5ksZdZCFgV/mZq6FnIav5mtM2nWW5MuxKA"
        "Lbg04qz3SVlBwSwLbMwDWVM0kvT7fblSub0ibLZKdKXnYZywWbf+Dbr2ecUw1NBFSl3Ys7Q9qiXEIkxwpMN+mNWW/1t0Yble"
        "IHdSodgicjphPwN05VYcA/4S1ctOWo26tGl7TrKoqKFccZgJ6ZdLVgmu4BCooUXIV4DjB+JpSQAkOePTl99zotOXfx067VHU"
        "9Rzkq/4C9/B56KT+SB7gunOBWoX1iGISd1itw5Ao2VLV4KJqf6VlzFmBnHln0gTtDnLvyg4gn/EoaQWkbMc9c4JmHlw1Gjns"
        "BQg52p6fftCRSiMEC7PTlz9m7JozLdmrkuY4ZXAXR4YiXW8Ad7YvW+WmOImmD9/UPRcldKLlI7NZ1uDbAwP5B4cyXL1sU8Ek"
        "ykFk84K8YR6lMkCMVWxIbDAHBIAo3gmcqr4SVmHrethgjoGb0E2PE9SIGDZjwDi9wyTMiE9EVls23Nmzd5zOiKL4WkkAfQub"
        "3hqJMn1IkvuLLAihoSItuwxysRm3J54/HAK02OqF/XZNESPED0UyspbXMg+OghaA34EfAd6uX0CqIrBkTaRWPUv2y0nPkQZv"
        "uef71Q/hOW71Tr4YugqHk7psjPTWSmo98WOuRKbsZJBah0N7mdQcBbgsvpQ3ZnBK9IsNLZTMZlZd45DNUCdxmiGgTCPCnH6E"
        "z+XzDTR0/BXCpthZRtEO4lIv/9yZyxDjB+AR4uUWfoFm8Aq7oA/FbeUHwE+qzZOyOPMRNzEKYSYpTiIdVGYZCiituB7DI1Zj"
        "aoh2lpx1fraxfkBGiqoGlWjo1rj5C866JKGgMaiieRBYf0mMYpM7qJcOigtyAc2/GR4RKi7Gh2WmhjoXgjw5bYZ/uqABvoVb"
        "AbW88lutsCiGJUSetN9Ctgqvyg2VVejJ2bDaGSAcqJFBCl8LLM8P5F7DCQ22nmK5t494cLSWoUlYYtYFZ9W55ijM0GBBiT0e"
        "oUrAikzqxAk81JCO1CfWX3IQiq9ehYRrlIK/LlxHITVWvcAruHMgLNW0yqpzoYYFlqFvL4vvhkdBu7YmCVP6u7zsbCenLz9v"
        "0a2QxAOQCgMnPXmeOeOT3yIOinmvPkF0FMgOz3lw+uI3LbpNfwaUGRsifid1Dk6+iPGxx+botV/hHiKkAA56ob5zDYG0/UQ2"
        "3oSmoNtfDZ0+FmaiYXzyqUB0W1A5C09f/GvmaewpPqQjoXdHGvn0jbPTC7u9imI9o1g/fnRk3hPP87B9qyGjBBx5KEFtG0VG"
        "ESlJGlysG5LJhFmGeobfNpuqUdtLNAhUwFjxVi43uEP6WFkrSreJM6CE2xWWf8U5Vxn+KcHEsSG+sCwMpSjTfZcPA+1kCzA4"
        "H/ImKGu9d5ulrQ7JbDec1YbRlrAnLI7INCfMGRQa4uecMeGVhmksuHrFbCJnXcjf76EEUCZebJTaFJZIwKWo9RK8cBfxn9WG"
        "462u1V1da9o4w9rdOvk5XJhno5OfRs7aisNqPFXrt1Zcv4FfW1upN3LLxINcebvhvAPzXccxvr1eL67aWnGlb/spZO3A1C7u"
        "NgpLZ68x6jlF7/rDNL9wagn+Q+wtQ7S1YMclKLpGjBfWgFi4MGXKRZGyFs4XJPlq4DMk+tooVUn2jcUzZfyWlNGW99t5gpuh"
        "2P5Ulo1Lys+FduhQms8sNkOnYFWxItU4ldyple5wz/dwoXavloxMy51KLvkCnUkvD4BXYjXW5oMLTqp8SHA8OH35tyo5Vslb"
        "gFHK1J5K3UZLhKHK6FPGvt3n1DzQ05IDWdSoUGWOZuk/GHoUAKC38ff9cBDCobpi6mk4pEVhwZ405IPpssKjdeMCOH83s/8a"
        "JHklEyL0Qqh1oUYP0RK+EOaTbRX0j7AgPQ8XZhU8g9qICbjmKZDwK4en9tUniFYPXMCtVgGHWqnn9sDeBFOThLHop3G/Ri+C"
        "qV7SCyNpcDQ8WsIvTc/glyRo8HeONtk/f0zNoX0/PnRT58s//Z+OTOS3x7Tr5zJw1kQRkTldPn9MOONUXDQill99H6Xho9OX"
        "f50JDqyBzRDmw6ltwGRavX2TzS30BPvEpiJLG2SaJth012mTz5OwSKKI9nKIkmCpEL7UosEA5e6VkCh6cTXtTXIYQh/Gcd+t"
        "FwkRwipgJRml6wYZ+xywcA6JN27RitAQDvIThLuLS9M7+RT+HdP87HlsKN7dyQti5AG2CEjf83BZoKDQ8M/84qJ4Jg71GEbK"
        "I/7mN/mHx/fcm8CRNNTc7DzvEB9ExPovXbZwsvvF9mjiN4HuL2tQZcLB6WTYIOHwJpqG63xGDcQzYG3GSyYQjNxRM+BPJQI2"
        "nqUCWCiPAB2V9wCAIx+JYQpgHKtraw3nbSAjvUsIUhS4efsdQC2uoCGkyKrXq7T7oAFYm0dB0oLr7HcDRDvegcQWzL4bJ5Nc"
        "zuX/WDcP8DzEowwBI5yUdhh18ScB+Q06i4DkwSHY4HM0/RrRjlkKhfn9zr3SpPx5USobHrjmuL6Sz4mG/Zjhqpa7k1BA6btx"
        "PGCuScdny/rjAvtDM08MJgi7zGK+Qx5c2YwF1cLwyCDsiAFrcDF0VsSsRkWGrZqsFZNRwnceW/qWI0ZfN9kTAeKcBgMASy47"
        "a3Nce2EvRvOilSUeFlSva34OJtUruCpwR4VnxRS6psrTq+qJFYyqnLOdIKP0x6hAU2v7k/Rr2Q1eamxOeK9T08S0hmQebfCP"
        "qtnIOUNrYl6cMm9SzRB5rdDENtyc1OLNCXMQRioKTxk7FKIi1pwoxSNLFq81SlL269RN/KbL6AoXKPImD3tB0M9rgBm87wpW"
        "oOPAUiQBtnWbnTpJFrG+O4HXDvqZ/5HwB7jiXXGIsFtn3muDoFPKoE7cX8atkJ0E71LXlFVXjZ+owCAh1u5rzEJ0Q+AkQE48"
        "NP7HDXVYcyxLaGHDYj3yPTXK8M7rDYHDywPc8ofQKy6KGPG9dt0uWrJ3cEzYKR7zv+YtArLdSxcBZ2nPW0h8ELdgPiQ2zNMn"
        "ChzZlatm0bQXdhQAYiBQq2G7HlIAaulQhV9gLN+ixcVVt6RMM2/sXBhETUrQRWPSgEd1ZyloVYMfWV7uWe6+qlUXTm7jodKv"
        "ObaO5+zbJ3jIc7ZuNHTJ8chwoY2G/BbdWlFDCMCABMHbN1sIsbCqJ2uTshHvd3dn6XzqK681M7/LVFcYuXT136arf8lYVjHg"
        "BMF6+gcYcjJzyLneS1QmuS1TTfKIRnE0S03yyFZZtd8udqhqrFFSV+shFgR12xDznr0ewnfD66wKNj5zYcQlZbVUPVRM0JU4"
        "W6lWSE22Et0KreKqW7An+gdaetUJioBfR/1UzdF9ePMBHmK3efI8Ru362IleISNhw0x6Njr5nVvQU13Ap8Y+KbigekfUCuEV"
        "BHq+TMHF1GGZ3sDBXecxTve1Th8BsLuqKVOvtKCLaKsGakXEMkWX11rOclU9tWLztfSmlqM3ZLG9RA3Ez0dIfL8QQiCU4PzZ"
        "hvPog62G8/Tme/jPfZLFtKlkj40PWsyfEypoy0KPgMkRotRLeBI3gTCxXTv6iTT1ZoXSQWYhZUk778joDeHv0YOH3PyZ84KC"
        "Vc/i1CVXvkwrlSTTg0wojpSwngA1SZFdniq+ESt5nD9uDya1lKl4yW8yBz11BqcvvxCrD9lS6IamHm+vvJlnrxjaewRs8eVn"
        "0ITWvdDR2EcGF/7tI/IgMstNe3FG1Xa9O4oRjOcO9/pztKhEAjMFrItYu4L63nEfoFKAlNzhDLiaKg/DKpaX7K+KGn2rBg2G"
        "zh+u7YvnoSopjOXzZVlmefryb/FhJ++1gSqwrnYpiZFLhQOAYrSTsDdhO1ifLq/vq/K3kEeVsKu03GjFNihTYlIEEr6hKU8Z"
        "FLuquTxTMI0Fo6xJvH6l6kcjH8f9vQS5EhWdGCWU++z+6YufRdyfaa27c9BwxrsLm+xWGuwioBnX55vkyove70tdFThx+Gko"
        "eMJX3UCuU4/FO3vE7KjnwL3wuywL8YPS9pfgLrnaZXohO+uNYDFNJ+p2kVYvXhqMfKMJNwpGWeL3XaVODuO0fDPvy7nQjRat"
        "sanyvlXJhu2m7WDTb8PRgXWGWU21SaK1AMqMkJa6ufkQT23/5NOB0z35Obo/ujbMV8yEZRz5V1ge2q6bcmYAhRFK3TN6LfQe"
        "EsRls08GX7sekqtJGpj+7MLoKelPSPbiELmFdJXJATt8X+PvXp5XisD/jLxSAqIGd5JlRUPkeL0WvxSuXRA7TXZDTvC4wEHN"
        "dzmHgZorboqDYCkI4UNAqnmp65cazjurDRS/eu8wKxWXFKvfKJdHW/zWnHhnba3uavPDM3Fe1ys5r1de0wz7a3e4+wfgqO6/"
        "f39DCB1zLNTpwf5s/mm5aHGm9O1Szmg7J2ykLSiTws1i7DqzTbure1uFY4BexCloS/hd2KPVFdsuvdImHO2D8dKjW3zxtPRD"
        "9tOWsYM2fkkg0cBeYnItqJXkEHq19kYEMeARg2xvOEp7NWy9Bg864kMK6yVkqeXHG/hmm5JqgYIMNDbCwBlbVpgZWtB+L/L2"
        "jRgKVKQdLd45+cobFvuXKM3AxG/kGNrRzDEkwXdgmIXuX/3w9MUXE9aNEhLArjWiDYm5cANTG7dZlSoDzpiKZ+bqAErzo9CS"
        "9aNHq4lQzDaQo+JI21HVSI9GAFeh4vzBGguSHyy6cvkZGjuYC/law30DRykphNyI2cw6OfkXHJbLx4qSRB9RNz75VCKoSAbp"
        "AULHoixa5xPCRbYwsADUTnTyacyiWpjJ55nn1i1KIimz0Rr1laa7LAK3CMcs0Sq4R6O+MPfOEVjC9tEksZ6R/jmpoRnCTuTg"
        "PfNKRfkIYJ5p71MCw1QpwnHFq09c5cCh0uDsXN7wnoaxlIUZULybJW65gHjWKv2SNAf6SZpu3nDesrAneJLczTvbdwWC9JZ0"
        "xWj6dTKbHzVl8xWTh9OApkuook+PalHZTVJw3IhJ0z0j1qs8zcYgzJ8VI+OFYakEupE4qp4EF9Xuvp6VuPvCNKY71mB0NSvd"
        "cgNWrx6m3R9QvTC4VO3a+WOtM7jjrsJdPXnOxIrsCQjs1YHyI9ZwRIrh3GXHvVhe72Kh3kW73kfbt80qpsMyrADfVvHHT+6t"
        "XhK0IjSXhquIO0FRJKWskuiHTBWUfshKy62b5dZXZrRnN1hV8t3tZXIi4eIEAFteQwFPNqmJD7IJQYovV3XX9srB5B1SpIcl"
        "NN6zwaIUHsZ7AeRHe8fCkwYpdeEuAeqNy2g/i/6bGsdqXzFkGVzQUa/gpayvHQoU7Blq4a6vsVIYzF4lo+qtTEc/rHGf/Mc9"
        "Qzp4bUVBMf7KI0tiJaem1xShv9/O6e4b+vysZW3E51Ba6e2iRroO+yED3ZHdnAJqltMCVUQXqBa3mDIcQ9SDGk0XUWZMeLCZ"
        "MS14HjXFteXS75kCOavfWZKh6qGiSKlyqEU5r47jIpS+2x7/ylkAYOI2Pi7S1hu+xWujUAFVpq6L5w/gbTJkzQg/wyOHfSle"
        "HYN3A40dk/BNoOdzgsDd4BxU4BPh0UztvXqeJMaez0oT82gJGHSYYqBXSpg9rNdnq38ryjjv44w7KzSOTs87lg87VE/OU8GF"
        "ajW7Us4pWIlW0ZVKpaIrpFOUo2gvWnrZalIlnvJmzku5xiublBgMDGR1bb2xtr7esNSuS4by/148Gnk4MBzMkVQIx2sZH70X"
        "sBITE3uLujID/D2nyTy16GYGzejebH8h32ZnIFNXShyYfY2u0aqp3GFGoGc4yjAs2ajbsz1qDStkA0NJeqApKyKzuoG9dDQY"
        "+MmkKDqAR00peqOZ/c8iwX4nOVqttBEySNwDXGFKFrCC9so5DnPzMGZ4Zq4bTIhuypAWbzgfvOgLWOagkzuxG71QG5peSvNw"
        "svo2muyzK6WX8T9pUKjF3AaaUS//t7lXHf2ky7NsO8Wld3yWlMp6rJx1bVgDV6WTmi/N3jocnnySEsrY7ZgWOsWGyBCnkKaa"
        "yj81xVHJx0UOSX9XN1Ickqolx2MkyHb27XkBmNbCSnp6FVaTnyjr7FnzpCTVcmGECzROIzRa1t964haQyE+7DPrd0ODPIpEK"
        "bQmY2kIOFQoQyxujAH83qjqjbO1RuIQ2K4jcqmiys8jdXpcqsyVyArlWk3oCuwrYDivPaUE9+tlKRi1UsTNynsKECeBReYvS"
        "UYop14X3NRLPtz2tiFEv0acws23FhC8//puU1Ef8yZcf/2RDeJVJRxNYSVY3QCbbconxgbHdDcmCFHYFB2hE6vQpr0xFoWRZ"
        "Sn18wGOfUoEqJx9aRs8kS62IONSlyw4ZWxElZCI4oyYvDsOs9wjxCGwoV6OW0CFkR9kChwYUGpoROYb3YMjQQ+VGc0oTRecr"
        "yhGImu4SvIVJ7G5eLkdOrjU3NUO0G/qxsIfJ7QqKBJTHIiwqN/H05Y8jZpuy9csBcebgIfbhOPyFYLaKIDWWOgqyYg9gOD2s"
        "jc5whlLaaSp65GN+8jLsWKtBtkGGdjcpVnDET6FlgQ7kpGGvSpFKFahpS2SwAhHSu7kFMwCpyRXQehnLy867ShEnt3JaBkEC"
        "4AyBLiA7K6vsSliYWrNfcvJogKuLTXwfbw1xpccnv4bKv/PEWYDBwnnheeDBge9r4hOtj9dxcpC2qdIA/+IZ2l6vANNAjylm"
        "czfwa1l8LJGRmAj9lFddrdFimMf1gkizT7GhPSoc3Evr/vzqcvpGbpDDJCRNUrHjufvHrvSvcVt0DQVau7Rmdu2Pu2wpFCca"
        "s+fPJGiPoHwtBXDPPnpwIvm72GDH3FYL+ZEKdQ/qrDg7TC0sZgUPS2UKFtZOjm20q5EtuUjBuLzsWqFs259s9bpc2mux4VQw"
        "9lCgXeOkZZmyhNir1EGq6RuEHGl0pYuzMVaZeXfX9VWjBCv/sVgjLorqBdDjGLrmv8siI7+0M/FNaRuSreOxzGOK+nBaCFv+"
        "cHaAfHjKB1sPn3i6XP9bzrrV13uBP55QmF/o9pqA4LIRYUjhN9Ma5tc57jDnkX+AdZwh1bzuwEkFWsk4FG3yesqXU+sOjaKD"
        "SKjBUBbWhJZWMS8N+n2VgSwZkd4cTYgH0+kDxmLe+2SbLWmOHaxKvKMeGzeizzmkwUYTMxXVbADxg2ZIA4MegeTkX9DLw+nL"
        "741ctDGl4W04QjqHj8HPLCrWme5Ax7vWMB6iX6jrKj5NX3kryIFQFtw6vd8/j6SlpSFNxHemiWAUB09Ix5+hdxjTetET5DHP"
        "q6yLFrx889ofkPSQmmcPWVBJtiwWp6xp8stRaFbhOa1eLB9I6oUe0/wsZDd6nVUQuF9EvZycu2kYn0OXz4k1Gjk18cxAxnPx"
        "1vRicgyS9dBVx4hq17kruVsGq9bvppb0nwGexG0RE6IEFMfjlw0BIXUdzrnYa2qMZbocEePQT4hUMDR8ELNAbH/D2a9+XLt0"
        "MEhvgXX3SKEOOVkk3CVNhpx+nqZNvH2hhz+VkUHxAhkTsm7aeuXgm35bjP1dFkaT4xN81QHfEVPYNo6wdbrU2BXMwF4F3KWp"
        "vEmzwFMYdWkO4ayTnp9TakVNgUlxAoGJr7RPWzRNjECItOQBHqXP5IbdOn3xTzAgNTfuU0xpRU5JhOPSOswyGg3bEldsknpG"
        "jDmpNBj+qneF9o7fOXM3OQX2c2Whc3ifA+2iHh1MFAgT0547e/V95kbDbPM6ablDKQc351yK9s8fy3Eya70LnX/GmvY4nC+g"
        "12nZoaFKdX1gCusmX60FjrHkPlzgeMPMLaAzp5jwMO31UoJCFysZJT+HIvSJ5DeXjrb0Koq3bV0Dm1LoUznDbhzbN1UC/Zx3"
        "nDYeb4WGK9jPysndeCDs5PFKIvyVJA0SMvJ8HOHd91w1K40mhim6ieKxSXRWyn0OSOjI46znHYsx4qOgL7YDs71YlzmoCIrK"
        "pvwo29SWeAZavZMXDlASdP5IKxW90hqBE0wKkG8h/PuXUp+cqb0sEeqW6CHq2WhCwE74lvKEkgmQD2qQyF5Yy48Sl3eMajrm"
        "MHlc26jS2T75lxB1Df5+4Kx++fGP1uRZ0750BWn0acGZgVDt+c2QVYyqhrRqDQnHA8NatZcNz/RvFfhtGaiNoHZN5oTdD29w"
        "Gg8Cc3uv6+21un/fIqehHwkXS48ojQZGG0kETZ1JHGueg2LNSJxLNdTcrlSS60263PoRBfSPdsu9atLoWSBQOsTniTaTDwx9"
        "4OGWOcKZqcVaG2ZLnTjO3M1HguUn7qD94CtYs8EQBo01NAFI2otXq0+HBdMF+kRKxOKADUhpTXNHuH05am7eM+OE2IHcnpHx"
        "esF2icRI0oW4ecnYvyrcvb8u3rR9JgsKXB7W0qhm9UgdpObmdoGJg1wIp+eHDNUIvJMNUNEnCC4er6JYEX/UAFz200jw9eDs"
        "SWMicRzFsYtOfhU60AOAzIbjM7JCqybGtXXyvGV6wlaaghyvJc8vpIFYSEZDjIDvIGQNCNf6LJ7FO8xxJz2h6jIs6k+R3MLR"
        "q8pyjFL1tDJWcBkJsH2rwihjeCQD2R2ZmnpK46U0wpo4qSUnXzOSFx3tE2nFUiBQytnZ1rvM/GzGVxVDO1dC6HxRqsRpWfFr"
        "9iRFQwYJLHiJFsGj6WHGlk5+imrNpeixppC5KJy63+ObeJ3edkXQ0dqXk2zua61wKZ5cFVSvJMRhDndmq6TZa6dMk6ow7K90"
        "UnJ4a8VUbPzshmORZziJk7+aM4ssGRFHAnvTovXim1CYTIVeJNzocZC0w1amL3OZZQ8xYPCdZr6KYYCkcoizUrQ7Euef2CvS"
        "Bkj2NOQsfB8pgGp5GHPxHOs4ZMPilLTCMb6XiGYYSp6Mdhh6MajYnyufC6yW+SQE9A5o+B0vs2KmUVJbDwgtArQ7cWSPvbVQ"
        "D4T0bBbOjtFRhXShkSOo4Q36KaAl/iT3lOfeL88c8VtSs3HU56U6fyyRlWnZOWEsRCzqA1KN524yMqP9ZUu8bxSjYSOPRGeC"
        "RAyjShx62Xj45bt4zXd6SdC57vaybJhuLC8fHh56sGxd9KgQD5Y5RPeNZ9fPHz+bug6buF9395p9PzpwnSToX3ejOB6ioby7"
        "uX3y84EwGNjyO8Hda8v+pmfrd1bF9BDWrTc3JMVLRPkq+k97kdnU3qwQH/fvPb2z9/jO3cd3nry39+AJANq19ZWVlavnkJrp"
        "y2g9SixhxDDLhfNR/tBUJWU1jCXvoTsIVP/S2SJaVqEP4eKtJEaWGbnG8H1eCJiwSKQG7PcGV71+hjBKWC0fgIGGVR19QfCj"
        "GedGKSe2Qe72Tf8G5GqfSuV9gzO+n4vKULLpheAwVYEWxHhnWIxzKKZKk/EF7Lql8/euOWc0LGAf8343N0sMQL4nFBwQaDMZ"
        "z4YnQkmBgDibjYgU2ZRpPap7Yh/9drNOHBkO+dXAhOOi3Jg6JK+nPFJoICd2bzrItl9jz4w5mw1qq9Xr2vo0rPMlJDICVRLQ"
        "BEYkDQk3nH2nJLZwu8QOoZ23NxBQ1Cl7rhSaYdGmzPJpw9Z1iNcHuTJMsTWZclXyiGD5+eMaCcX2snAgw44LyR5pmV5mLXL2"
        "q9BHRwjnj6PgkAKM1VDx7H6M2lV4+UVgAnccLj196AqPpJJe7Zb52BGefdoYNRI2GMq2UxWb9/JK3d5fvmwzjpwkdN81rpVk"
        "cObhaYOwtP9DYoldeqeIZUkCnVU8YJAwBaSJcy44q1PRjtoNotFqUReerR9RVBUZ8mJa95xXP0Qaqy9pO4rww4PKE0/SpeWL"
        "32Q6HJEkeVFBCW8L2on9xCJokRbkgBmJsHp2eE/l+8F6PBaP135TKoaes58qxBtjmFMSCS4P3j0g9yMRMOG48FCkQaYelJrl"
        "FJgs30cJALrsaRhgiE1i1pF5BKnOqMgQDK1sXzCm4g1B+m9+03lDfxoHRtUjV+wmVNpQ5nkUY4jYY4ZnE56k6SVFmIU38m+x"
        "GTByXgDSQ3x1+gCMnRqckx+0tImgdDpfnxuetOTB/VA2WysLSGkFk6QR5IJJqlCLhTCIiKA9n+hhqxCIizzdqpZrPc1yBO3S"
        "8IYytzy8oZ5ou54PvbavMjdQLPdFxke+5QOIb0+dAVxOslRre2aMX84ARPIH2SLx5Wh4Z/FaI+LBff0R5HjdP7y5vfXe3n/9"
        "4OGdJ0L466Pkly+bdFSu3DtARphRVph53wXsaa/MCYSq0vSjBapgKbyxZfnK9QS1KfxUzG5SFJIVuPrcKroXGNLcMUPBXJC7"
        "/OEykC523tHOh5HmTGxdOZ+jw3GXxBD0zqKfj6uF0NTocELIKozd28GWSMHESPR8Symkw2os+hxyM4Z5DxZAWNgRPFYyUGji"
        "G6zkOIUcHXJY5C7oOO11vL2V+wgT/f5hHHc5JZtjeiL7ru3tygClupoVNWRqLHb96x15ztsdHgmNIfGWVzlg0pBuGT9GUUjO"
        "SRi8EWbCMFGAwHYQDPdasP2ZKvFpzNwAGdmEcJYLzq2t7S2spRmlnp/uxR0V82u6b4+wDImj5dt/9UNWaLwOmN+blrRPywEv"
        "OGuQlxsDJuE4PGeLuBTuU9MFEXHPx9hQi1UAWTkQ5RBWBBcsfJWELwMo90J6MkfY3/KcBye/hiEgR4UZ4keAaKGHr5NfibYI"
        "EetLhUuBf35BOFobuZGpiJPOfsvpdaeoLQVkEONSEhYXdZGtigihty/jvjFAQTjlC4aZSzQHv8c0VnxNrCcMdhyBivGgefva"
        "B6B4suLSSPci0J4Mv3bRiLN3Tsa3z4p629wm0pd27HCKKJ8p43VXu3yxardoOOwiI1eFPPqUcRKhDJq8sNsYF01gK7mGoslW"
        "fwQALNEehOwI9bkRpa04IfNzpLhwQPhNgnXmqC2vrqws1pC2s8dmCCbsRf7AiJI3pemk6FOGvRyZcexkRZ1bL7Hst3iX0GsS"
        "+CmAY+wZa4tPqWpNPMxEOyfh4dHSFHmQLpbQisyWVP705V8io+3FLzKq6U41G1Axw+irJGZ8/jAaUYaLridb5eHi9cHbkefO"
        "cj/ZqjvItGNXEK1iXHdDwkqniZUhxU/LoI174pzczeFEw8ahW/IsRvZTb2Ak+hh3vYNgUrf81epIItax6toihMMuu5wovyrU"
        "bOk9MXJofpQl707pPep6OTdceGcjvqYsKxCMbS4sI1Ea90T63SqzxpiDUjOLlbIsyKNlDhkuw+a1LDHuRdbb/Ma1ZfgXfz04"
        "+Uz9ftiFJ6aHOtm9kXNw+vJXKgf5CerjzdUH9Ntq0TYiqr25/X5dVXj//vL2rfUV9f1UKNe9+Fe8MN+Liq09Wr6jSuPDpqsa"
        "D5tKhEfv84Eub2sPqHTxupqdwe9kExNwkdSSYXxGPRzxlhi+uUzon38DskRuBN1d2rQFXwDZfbsgqEF45Udo9JO1S8pXvhNU"
        "EzEZdI3iFH2jaKQm7yKlvJ85QLtcyvRagFxcj6phiCdIOJ2RvyyeZtUkbLYkvQTZ6sDiS8pEJTxeuC1SGh8O862JZJPROWdm"
        "lsPG+cXJjeTeME6lwmNVeSg7rPJFSXn8oFdMl5wlGIe4EwonhHQI1Ivo8vxFAcITqrtURRqzNi3fMxGtRIBIP4aiR8qQJ22/"
        "ClGqIqqryPSi+8eZZPasZogbYIh5SzEzPQv1Vuwb8usKKPCHwgpnbsm9NO6TyZ9zFzYReUuoRXYdfVr9yEl/Tzqsz1uE2v8M"
        "Ber/HLGmXB7pz0gvCCWtpDVmIJphhxqedT42lfanjZjSI5yvQUB/30iqm7Dddk9DpfV7AB8I0TdzFJ18m2cibFlSirFlSTmi"
        "liUmppYlM1G1ToBaRGS2Ar9GCTub0SbSAivEaMdJ6JeIdVAWI3ItlLhVJG2wnEGatDT+07RwnZZ32JvkUR0DkWZ6rrxp7WeL"
        "JIU+qmXFQLcJCtTsqkZz90Zp0DZHDiOQfdFzkx+IJCdF9XYSD4e6BSMEekFvUA2SIiQ30bJhfPJzlED8lrwg+yNzeFbzvKZH"
        "0kUGrtKR3DH0xIUn5PzxkZdM6/szR69kbQXKYRBkvbjoN26o/KZxAcv7KxAoJANr+WM6R2UHQNFErSJNZLqcm8fgT+OQOSav"
        "wcU3nKkbbtQdYU9cbomLPtR9rFRliVtm2DrDWz2O/2vxVT9bQKCc1PPgq5zUz3JPr4ypxZq1PT+KB34/DFLD/3wZH3/BBWF5"
        "Pi6Ikubjzs7n5Vv7Us6wk06G7aKl4k8uWqYfoOfuixkvckREmOeAwgaUDdWwzdO6EPlBVh02SiMY63sWZrTQ4guk2jR7M7lu"
        "dLGYwYbbMkun2rN2BEeFk6vTvCv2YrZ2h1vqON/0yf06lwYbKhnSvnDKCEdNLOMU2U/MvPWFxyH+ItfZ+BPpWcodwisnIKBm"
        "z5ZMySdinSGl8dayxu5154Pmd4AKYqtkOGEe6nilGb+7JVzC8cLOHch3un5VSxUeydSH+zZtW8rVM1v0Mon5C6pkjGjhYdYz"
        "aRzDM0QVi0osAVkAHwNC68euMuZxx6cv/wFlaNKwyWVTStdANM0A7yTmBVQJdpB0n+XDU1w7yC+oFyIwW0LK3OShFjUNYag7"
        "UB0o1jFsezYhCVIR7zWL1HPalMIvp8J4sCyfIXI7+BeOTiacuIgKYVYbTnHYL+e18oNateblKvkwNTqIN4pnKnVocYQquSgo"
        "QTBT2HnlTqpAomgoTxuT07U0lvts2pZi6aQF6WLWHnoBb5M5GJBVDeTtf4ZWAMJzh6QbMCtDFQ5UZOFIJKaDPkFl9FH60RPm"
        "qGTZ+NxU2+SjT8qbNjLz6oda0LLhPFq+04B/bjWcW08fPWmwrmWGCowN1If5JAL89Fe+oZaChgeZUD95+vB2mADIwICw/9fA"
        "IX+eJvgujdNqOFSZoec2lsXMW6pfOJUt3SSVPmG6lH7nlNoceWvJvWXC0p7oDlVZ1RqzJwzhm9f0igFJ5Pv9DxiORYNqhDDo"
        "YQeDhaRfPbAFtFNlQpCK4A4WIC27wDtKr6PmwokSDmDHxH1BJ53sZnrZPvDOKj+SwoOarH1L127atQ09/BSPKYnf7Op4iKH+"
        "2GuOkdFfyqLhTNNeBLrQDcKw6BIM2arbbn9LXQ/qBRZkbxIG/XZlV6qEjFPyJj0j6LskHRGYKFuFp+rmUTcDPzkIsr2WP9xr"
        "RpVdWaXU9Mh1mlxDbQT+Z8IOES07qOtdC0KXIA9jFgJLfTwTS2NTGlEARV1jZIH2A8kabaE2HpnAxhsWekdS6ta/f8GanwK/"
        "GUulNdNArBQXlk6VAFU1Yclh4g8NJFbwMkzd12Zq56cGbIAkAg3wFy7iME6YfnxDYEcHwYQ6lHn1nFMhbK00ugiOahEiBFCh"
        "MLrhAbERJ+kN7XAFn13slzMsWpqYzIb+v0Y5M9R+a/XI6Ac9JaDgnxwGuTYBU4bkInFmoIXFiUs5l/Dap7N2WrsCn1ATMGAv"
        "NgsL0eqP4If2pfWY6qJdp52CwSWxys7KLmsV59aX27NIe1bFMHjZdqQ50S4cTqGHIayvWKqB7VElhUrlZqa5Q9SNyTdQA5zJ"
        "N5uvPoNjmBljr7hGWr0FK+cIZvOiaE5bPr4ezpO3jRIQ9iMb4qoRWRCdyBd1UV79EE1sxxRGjUAbBTCHw8ixv4re0iS5tLpC"
        "wM9SYKXduELEkp1u6h4f9cPowLjDR/30SN9hyq1zIQ+NQnCQCwXJwyVgHgRO3w6Zt4ydSMaENSmtD2NGX1xERUjG1JmhImRH"
        "UCyJmWh6v4FjKjZSHtjcSTEU2cQNFSGOoLy8s6VxjjpSj0pOU2qiMc3mZUk4ELrjhxir1q4tnMJhJyVu3d7oKA26xEMRnN2M"
        "BhZcTsy4CFAN4XGJuJjkqsSGzcKTvx+R1PT8sZiz6Yx1/xrl4NUfEoO+l+MNLiJixWnmJaxiuscW81451VY7ISjw3Dbo/5S6"
        "AE1KCjF55YRAgdA6MSlJp3Oydtedwx+0nKww2X2z/+lXEC5Y5yaOwmhIIXFYd7UCWi3Agr2zffd1uK93ss587WlE9RfVnWaD"
        "ChhNtdJ0PnYn601DJxhI9sBWm+ausYoJzmHUj6GoGZkzp1DN9fLq1IbaNIyQrAOgBSysFaOfjU5f/lZgbL8QwS5RqdrvxtQf"
        "8tr9G95oiBbT7frU1J+WgaJVo+y8gZ8/CUUN8AVlngjTA/IuI6rBM1/PlxCrIPOtmAFiIykUei3f8iy9blzz/wxa3Tm01tpe"
        "k7srF6EJz1YPcX1bIIbToazi8/z04dI9pE6dj7Zva35Z0wojQri3DGtiFsrpDeyb/S2qwQNlz6a/A8TeNgccgvNYpbJzW/+G"
        "iRU1brbvODXELrTWzn1mmTDFpVIfAXq8bKXI2CTFNk2NG9IRQmXRs+vfqNNceCGCyheCXGMAUuH3w8zw31f6LCygsROcTWEn"
        "WFBfJ7DUdZxyBRouKJ+rBTRjAh2NaTHNlaDEOC8oGuct1BJck1w7dHHma74887IqNRHM0hyBxUYCdcRA8FdJwyo+kByeMxzO"
        "GWArRo51xRAxc/4gN8lBfyDC9szXZwjmqjPMUP4Y+nCeu8Et/ISWSBGkPtVnihLyYUQr9CW+LqTGhIQm3TeuUJgYL6wx8Qaq"
        "TJhkn/XYLapBgbCmXIkCRy4DXdlQXL32mFcpxRgUuY+6SZsHGQxyCuCDgpaFLeYYeG3iLStVI+HFkrRqiHgkmYwj/ZKpQ2BU"
        "zMkmlM7AQCpyDBeTDkldiutOiW5FbjELugqsFCKUFcSqGvoKjlLckCoVeVUNrZXR0kokhnIGoXJfWR3DM1QwDFZSizyBGR2T"
        "f03RO8keVhpX1tkIQ0Y9PH35M89Qh2kmpIyBU6/Wx2BFDDUmxjRM7Mi6+Xzv6W6JV69aJczIwehCpZpqVyvcGmjE0jCSLSKn"
        "Gh+VB4FDjYhQTCWx04UrK2V0LFG0/UUtLaGT5YWcI0j5Zr/zgLiiaOcNv9DdPaTtpUD+Bhb1u8MBThrOkOnQXbslDorCbpcl"
        "JuoVWxlqt+52+BXEBRsKwRERWPphFLhmIBUr2C31aMclzsdxMoIeSU0aboYr88jarNIs1sIDEExJ0hWzjJ0iA6x8Y+XW2zcv"
        "3VIxVWQYIe8KrA0c00wGWVlpOLC1KUVFWfFW1xsOAp13/WHKIVXM2ExmdCa56SomzLwl5egLhXFevrV+8+LF4jgvyZTbfgoJ"
        "OzCwS7tzxm6OdbcQ+7cQPebrih+DsZOzIGHVUgrWAqca5haK9aFc1NEuCXS8eACoNSsA1NrXEP9JoFwiWo1ECXMhoL6GYDVX"
        "vvZYNWPhCas04HEl4Zwnbx1iJcwjceeq0BGL9HVYOE+oZjqfjSO6OBsnJyLrkbMyc7ir1LW01uRADa4Njmxr0uor/l6OjaOG"
        "XM3JcYV9i8Wuwd2oYNgsYO7OvS7hIfvPxRixVtBgjCgctzSUkpiOyCt9iz28JAFGsjXlvogWGQoQcP394X2897XUYxEr80we"
        "Ld8RPltSaWzAybd0MsmxNeukeolpHnlbM4ltd0tk/dySaZUJwBAJxq6Hv6rMMdPIzVtxWcR40dtNt4Sg7lZ4u5lhLJkABiZ6"
        "1jJu085MrXJXrbI2PJvXJO4Fr73ZJG5C19wbldQUtiiLtk9sJtFwyfLs5TkFKtXUSWvmNaXmWlDa52W2DaVQoymaUZpHxSQx"
        "8x6kyrosSrLs5rQ8ix/L1ix5FgtjqVsDED4ZNeUFJ2UYRdnCKZakbTmObtSkwrQeNIdRU4zyDGxeA/yfRbvZgvyViDkOr24s"
        "sh5gKaHQ9pQ5mobzQAKvuaVtVDJj8zKxglSMWzeNGdXN5CRpGoMX7LrwrNwL/VJ9HthhMusX9Dp/JKcvXrqmDaRu8ZbVYrmO"
        "zyZdacX5dTR3ViQw31qnsP9bdL/0s5HN7X1yH5Ug+LOEV1vk1jrsQCZqj9IMUXKLk1Q0nETTSWU5medrWUaHpryuopyChqEB"
        "DauLk7nQLJO3XMFmpS1emTFgyQsQLsJSrWrr4kpJY5D4eq0VgG9YBnyrlySUaADSgzPM0vKmVraxVQnzMMc+zDEQK9Gw1wFe"
        "C6FiC2Hk0lxaoMCvg5oL1JbmtAjwbGF5G2nmJtoz8VWq9gcQ5Om2Ne5YVOsqQ1TlqA0cdUDQnBX08qGXxug2YOCNI6J1beyV"
        "B1DuAMaIDiR3KSNeUom/Fvb2h87KTUJhQBQcFs+y/t6A9d4urkiPeBifAIr8LUaji7qG8g3CLQrxh2rVHJdPKlgrrh4rpqbq"
        "BUslaw+uYl0NzJ5n+ULvFzzMtlK31P/vu6GPljtotR/llRw1QmjV5I6ldIF5w8MeYB51g59MCYZZsLANl8iuhdAtME759N3y"
        "Y9gJVEVx3pQ7yGEE8yGU2Bcgu5W13TqXRiV0N58Qp5abFC+qbsGMb6RbMDHmgddM4E3Ment+Mx4HewMfyym4+Obrz1mJoikw"
        "gz+xYlPNnGDTWC13U7WTxovNyn4xxpFnzMx6NuysSsT9DHOWPpCIPe4L1XnUfKP9aZBn866zsrS6suJKAbNYBVSpc2qUVbc3"
        "aBC0Q1+aoqudYY81Zx3o5u3TF/8QoQnDLzPL5wfecxTUwFmAh/F11mDzwcjHhn8WlTXcHE32CIYYLe/r2KsESB/1/Qh9vcIf"
        "Iyzr46RbkxyStG6DkVKbup0B2T41HM/zCoahu1If7VYcw2QjQwxhNz1P4aFC68zGrxXqCxDq8xaZlYfOsvMAQS0gvn8N+77s"
        "bCGIHrBhOXw+GeFViU/oA84IHB5fhNDhYC7CcuTkF/BEYkPCTSiBbhsyat0F5Tire/Lz/OC22fU9DO6zoXM0csiW5cfCs1YD"
        "cXO4cwNsr0cWKjlTltIzTZ/5ji5KnROGYBzEQr5nGCUKZVzwmyCEuvY2NHjA46AiObjvXCzQBkVqoayMSTTIsZIPWrLxwdgf"
        "uDMAxpYXBmF2oCdrBk/mgTF7IPctuutSUVlWS5ZEpoo6hA+LNudhBXzle51Cg+C5W12Sa0IIU6Gz1yEMr+pBYXFzkfIWCaTq"
        "s2x3XINK9Xy/8mj1Tn49ALxkorvos3cGE9+Ra6BPJJTmcjKrki4s6vBo+GPKx01dnrRSl4c85XrMdEnLdHkEN4cijaasMLEH"
        "X6WF4qhDpfBH2A6iVlDdYkDur1IP/hbbM/VKZ+n4pIpynanhg2r6aBM1T8VnDkKWsjsdjZClln+d12idjTN18/RZn7q2TxaZ"
        "sadtZpl9SHETRHiCF7+YSFIClx+eyrGFJMIxofScczZl1OE6Nek3yCxn4MqkfVN3dYAYa2yVSGnFYpgvNq8F+8AzM5p+Agmh"
        "k2YTXI1DEp6dP344GjThiRSnsc6h7gF0XVsOpX4FHhCRb7oLW0S5CW5Dyv6BLGxMJ59RbQvIulWrJUw4o/sjqHIx38bFs7ex"
        "ulYYyNoZW0kr0dW0CltdqFUEA2w1nWtUZ+g24eiRTZ3QFoP9l98juOedEGpq55VlYKF2kZHeiSE5DdgSbyrR2/15DpPw6Vj8"
        "HclJZvB4DoO9cbonaPEbFUPV9XRhYpYdmc6LFlTcA0DLy0vw3Fg/+W2tn63MB0UqtB6/LiW2am4Q2jF/xjEDf2RjfAI/qz15"
        "+i6HEfpZVO7FXIczefz43b2tD+5/8Ji8VjtIU4RR11KzOAz8gyASqe/cXL8FyGPDCQfDJB6L1FtXrlxewbJ9v9uVaRfXLq/e"
        "IUN83dX9m7fu3M93ZdA5ue4Qv56Quafd4ZbAqwnns7oFBBnQLMLPqWuDC5R0/2jktwHzzmpHDWeiA6IcUQhOKW1xJvSJey6G"
        "SFBeDcu9qtWbdFE1OiosxlNqIIk0kqSQSt2E8AsAw6127iEshUiRsGajO5JmYuU1ye+R4Jqc+6uYuXayPu4ybxCj4//RoFjL"
        "ylEVoU89ZBhdzgbztTyOsJeR8emL3807995c08kP0eHxFYDH78GPS5fhx9BHnuf6muGPxT/6YzN+xirRpjgZQ+dHhX4d6vex"
        "TtGNvdUrVlsfnbEtubBlzWVCvjhuEKd2lXl8Yxn67YII1AKYibAcagsdYWxiGYjXmEQ4n7fYjXILyDjyINui0Im80C0KYyhY"
        "VISDd2EXVHiENvk/yHqUPyAX0C1s0dNy/2c0RD01hJj4/S3x+SwxQueO64Y+5xHh389quAWEyMB6TXTaR5xmnP8j3RVu5AUH"
        "kPtnmHAB2sK4JrU16BZ+Yu+1D50lB7+hqNHpcKIbeQ9KYENLRkMT3dBENPReaUMtHM3wqLZSB3INGx1O4LfRUd9vkbKq6bW+"
        "F/IdZoNDLiIsdPh0vFFrekdrzjVn6B2t4vyb+Be1ziCVPiecOxG5E86drJkriy8l9gNHz/QzLQTbaQxbgq6LeBS+Bgvw1ugD"
        "fq6KhNKGECaMNXFEC2YoszlJKPVJnUa/RDvP2HmK1KCzy4tlNjBTOCW83LO6iTjakQicozngrpsreIjamGjsKKiBbznr3jtw"
        "EC7ZxUjoqHws4H87VxrOxd0G/V29LH4sra6IX2vvyKQ1WerSmky6eHlXq6XtLF2BlT8UrckPblJ+iXblJzeuMrEH0dyuHDbF"
        "J8PFO4LJQJ99XLQJ/L6ofP/DPtR4djtteCLbk10n7vBM66bm55EJ1NZEgKEB4DXYNNbEq3aIt6Ru2EhShxoWmvVwGO1Jgy7g"
        "JbOONrI6do5WN7DrJQQLR2v0+wLOdoLpE0wHgD5Zo48LqEaom6EHCe8aXLS6RfqLK0fhtJuWQSfy2g90gsTXpnnn0F2lkZJ0"
        "l4aZqdpDuLGgDZk235BPVilTbCZ91aDQACXGYNap1+VZpQa71ogX3CzCWWlcepytMGmhWdgRosZHXhbfDY+gYaTUAJRh4sRO"
        "TK676y7aHvcJmcYbDKnL5tSDI7iqmNvPNUjt9e0GrTWC8UFlLZbtVjuuLsMp0nHXGYfB4a0Yul+Bp/H88YdT+Oc9HHeMtEo4"
        "ACzNT0J/iej06+6tKsTCeA3Fvl5DGwaeGIB/OR3+SSQ5fhovDST3SLEV09+z0nn5vnH34p1Lt7ZcoOuT+ABG943b72xdurKl"
        "lpOX0jhjzwDCOgo1paG08CqsrhjDwe8r05wMQa9reaMaxy1tVj+PmLapkPP5DRvY8ZExwLIBW6j9/JYlpl3ebm7EBnFgtYx6"
        "7gBeeMpYd1Vv6tGaTl4z2pwaO7b1zs07b6/JhKW2j9FtEx+GcMm5pDfS6EacHe5yorr5ULXNfVHWWbvJr5N/FKZifYz2uXlc"
        "rUvIYoM6S37U6sVwtYFMwRuJ6CbjYtOZ+2C0X9a2bGnpbE19CFjXmrmPq2v5cQ7CdrsfuJuDBeQMzpd/+j9fYxbi8OA0vvzT"
        "T2wIbDZ3/phQLHwcri0DBNrcv1qlgkCSs+Es0g+FanMcOw6raKpZ7hGbowkhgSjgy4dPQu0+zMQypqlT3iftkJUPYVOx5Lkq"
        "hataEwj2Epe+Q1ZNzLFM7BJskGbxh4dsho/6QBQc0JRa4sPRNFjf+ZqHNFjvkKAwCsnLlGFLhnHYm7iqeWGYNq+OqUd78mks"
        "+pKNwAOdnLWZLUP6K9tJYYUWaSaDFUOrbSOWPLL4oAWpU2WqhmTK4Cur20ZoWmGl0KftJthUujJ9VegyG4XzEAyG2UTS/YLw"
        "JGM25gGQ/83vjZwDFu9hUPMB8RiljNWI+IPmcD9xmijTa5PcKDRZAgK7R+0mILiGHv0qumEuHngKI7NFbR+QIBfDWD7PBBdd"
        "uzaEotKxIbdefTsOtbNjdYYPFxPfHObEN8Ix5KE44DR+bPLQOPHQIGoNmaPHnRXMUtkunXGEk7TKWEHmAAXQ7QYqSM2c3Uav"
        "hoaLMBW9bRyHbV56/rnw2m8nJ89FtBDy3d6HrQiLvvEQuPTCYcobQH3YO1DzxbLnIATWEnP1q8ROPi+P3AVfbJZGsn1L9qO9"
        "6c+/EbxI5c43c/PjUDNGbPty3Xi8+6S6zMoEuJ3GzZqhVI8rnsHzGsh5Dj3+1m68Czry50qb8fv9uCXsiodecDSM01ES7A1b"
        "8kCaRh0M6v7tNyZYH3otwG+MCsLN5gBDt5raLvongLah1xWhGhRc65Y+Q1hMRdZRO1LPsedxGABs94bIeSueTshalYD6978c"
        "kQOjiNmWq/knSje02D03yucuvDpyRhFfGVbnfa+itjI87XDLESTBH7oY08WcqA/8VhLP1TIVgdFvApV578G9bSLW237Yn2w4"
        "68jPDw7w5+rlhjOIo6yHH5cgA/D3JAsSyltbQSPEaOT3IW9thTj3Qid1QAy6MI0Vz0kbGAluDmQarBxBmS//yX9rH1+aLsG/"
        "a+Lf88seuk5G9tUNtjFiPhiZ59UxeptMgeG9jQaDG0569ZySYNhDqVk9iKb1iOqiEyPFany5LAuW4RL3y4GZ8s4VYyA/feim"
        "Y+KPwotXrYPs+Q558qoX8Tu0iK7JMmj4GLUxbGLeiYCwFbF5e2291mRuqaNXD/thVnOX4KfyiiXu0LJmrCleCZkSQQOTdCrc"
        "0kaofEdXoSZs8evTuuHsuCVuSykLgNET5cVKLE65phn5N9MC/sHJ8wkFVOuxTUKZ2g02z8q47OgXtUBVDGvUrkr9kCoS471V"
        "7ivdzQ8vp6dmjEu8gZaLsioHZWJfUBEl8dphF/nIN24wd9wu08cgKUJLIPHgC4oJX2b1Yml49Y3S8DWzNEGv61hpCfop5gPU"
        "R/Y9lmIhBUyFG6MKyFnHTOSqX1khyh1Wcn3FbKgsCFunNYOC6LSYreMqB2yWh/NZ9WBkUsacSJ/n7a6MOyibQ2eL+j1chJqA"
        "ppt+pFVPbxOPg0L6AUbz/Q1h+taPuTs4/j8SSb1QJJV1XvQQJAbDf5SqSD/oZBvnjzXrdcVgvb6DUrA4rdel0khOmj1vYhQR"
        "yt1Uk+HrpCz85JzoiqPhz79GOlPOjjLLl3de92ibqnYGPmbWJM/oqVF7QFo2hVVkhffNLaIqCEjAmorEfOGh6r0XH5rRTvLr"
        "yJ2XEE8Gj7kEWSwjm0pkpabZAUvyaNwmAWTBSHgAcoAIXwh4sJ4AwTmks0lAjIitDcIi+uJdKuNsPEBEYTvsB0VDYM3dIGwC"
        "MFMoNU+03ZzcwzeHteXYZBqwoLDlW5Juad7InIZjai/0wnad6u/gz12Mr3pVmM5L9T0/0S54xFfO+oOcMdCjinEh6bWHl5GK"
        "7kDKroi+4HG5uoVw7rCfjtYu10NciL5hEKbLcHjWHiA6RCRRQ7j9LFiOoonK8p/UCNGoL9UI1agvA0IdtCSuYYSZcOumDelA"
        "qTSg7N70FkKxJxE5EZB+sLMKo11yVqdL548HO2u7U0uK7gzRU2lburAR/R6xLxGNubxdJ7UZWjEYjezUWFYATCyIRNREU4YJ"
        "PHnk3SjsdBoOAoAG9NwxFgPng7mWno5K0JoL6BGa5+SF6d0QWgqoXl0thWSQiQFNyAYIGxJS9C//1z/jc05J12TS/00v/Jf/"
        "61OLu5ajJOFS9VAsg7pF1KemIZVmlIAVQUcodk0GUwHplUicqpJS0/ljXApFSebWEu8RLlpcpG8wyy0jzDKDuSbgVlxiY66y"
        "rKNVHlHCal08oDE/nnacxpGrmi15QbESLp/p2f6c1OmNPTo4eQosW6JkmE/Lj8Z+6oRtJNdF6Sk+Z5yxqcmi2MPI7G8o12q5"
        "BiuULEuFnauo2Uft6cezSH/ll4iQU5ou/poWKNn9Ypx667K0hoihEXxzozTeg+89Iqv2JvHE3ZVgFZLrFiBBJ0MMrWol9Sxf"
        "Qm1iEgtceZNCXUJphbcN0ddnC6aooQoHwSYhKp69msRU8WjBUtw/ffF8gOZrz0kDXoeJUc6F+KBtAIWFI5dRT2Qu9czu79RA"
        "OAYBnqQN8t4v6ZVed4MBSq3doDACpFLuNvIzgp5oIgTDmN6SbdDx2chXcCl5abAEQ2BNG1keN3LDWKJr151L3jpW2bZtEFDz"
        "hkwLLjXW3xQWR6iC71F7W2h7NbekdAVjAHpzoHUBY3kzdqxBwxrsCj8eOvZye2gdJ/gWGqZ7gj7X50rUeKeqwiRr6wMI6fIA"
        "zjkd22ROwiKbv4Vf795+VDgX4smBRm2YhP6xUYKPJChut1t2ZrDWrDMDN3jD0aWAKFldI+0ruODWFu//UZlBhz7O549hcVB3"
        "FQjH/r9/MYHEF/9asHl3LghPF+/oUU3fFDDD27c22NipzpFa97Q53hul7b0WShR8CuAa6JXvHFXf/NKa1uXvhAlFSxoKx/7a"
        "wZhIVqcN0AWrxLCV3c5DDmQ2YIMAL4D4wzbg17JKW8IDSwttgRMlrirMGF7OIEFbij3IdXdzvtT6M8pjtl0hQ9QVB0zjFniF"
        "8u/nusrx3v427iBH0+CRE9CYSnqGc2hyIkO8GKTVB63XEZNgiCAPz+//EUET24vh7adBCBRE2ledvvgtO1JEM7KBSJh6zv5C"
        "QHcbPf4LK1NUxc5Ofjpwag/fe/iwXrheNLOjGWAXMsVZXdE3SIQTWP72k9s2/LVWVCqfM1DGrAaHW8kt56Lgt3NUBn15My+g"
        "S44RjmrDedhFY60e+bl4CH+ciG2JPFcRWRecGh4yvLFoEEmxP/luQrKesOTHmfXotImr3jwBoJ340rEQ5Bh1YZtxgTxqw5Pw"
        "6czwu3NUCr7x/lqHnjyyNf3oYG8ctfficZBEKAXS0CGh924WfKhqYh6OgC1/FSTh5LMQjtwE+cLIifv7QeGYuhnptJOLKjw9"
        "4lWgju1nQfAll10k0Ya1etmZ1uO13wVyOn12hKL9+hgFQeGSQ81rIgISSV0kdahxrdDRqF4w4psy9OjDgRcSExn1o0UZiGG8"
        "NhZBAy07h8GRRiNaozSLB+keCn2SbI9WmFFNfQohr/oQzmjA9nmJ74Oio5GIhhoSiOVeJtTDhvLwHvUn/BhhWfneU9rMx2iC"
        "rp1nTVAhP6rG3ClhFWucE9bJzNDgRM9rAhODNDmxksHh/Gh8WBWmOOGZTuRUsbac6mT+XGmpDfGKXlV1vbQcQ2Fgy3+ystzQ"
        "6rRiZAlFcMwdfAuJWNstn9EDrIfVYSb4t7hrInXmXPxx96I1gOvORRyBmMLSRZxAewQ/a2nDYf5GivrjXotidS1D8TMAsT/m"
        "u4rKFl+MpKluCZFjHNQSyGROcjV4B22kFHiiQD5lL+5HykpDvVM39KP7kXh0XSNGJ4LRmuAAFbbakkgRb6iuH0BAl3mHqt74"
        "B6I7hIm4S/zCLwoPYRRl4LDGN2P/vkKtzx/zWZ2KpZacdPPAiwXkyKW4ciWvubxAuenso1BK5NlGFlPuh/Oo+TcNOqC+b7VO"
        "Z1DgCqZZ3EWtyouNUbGFxut6jkJz3iNZAjwBrw/VcbnLgHqnrVkNg2G4B9+AUHfDFPCDoL2XxZnfN8iO9gyOQ2V1C1okgd8v"
        "6dHvh98NctCV7ROucxWkMtqS+gYggYlq/1VOGZCYc53v3r4Hzye9mwcnvyu7yNi6BMyw1eIa6VQJMVWsJPej7dtuXYbgU1Si"
        "ayMMJuqtZraMw19ZABroizMPl26XsjJoAfHEbvdOX/5TS/pWEJIxc3HlgGbeLt6rG3ydBOaFmu0rdGtQNw0WIKuXnvNXP5Sr"
        "TyiNKo0uEVD6IYOzSlTn5DNC41/7LuCKlN2F4aipT2bc2YNvAI+AK4+DNEPV+712mDZHSRrQh02RQ+EFeSHvhtLD7U8jyTPI"
        "gFYkoXQRH15dzb8xxsGBXnXgZo3eMuQkLbBWz+aB6Bo2GsqeB/PD4dXumiNWfG6zD4ozWca9ouXN6z3xAknpF16fatEXuwNW"
        "QeFJYDV+9YUzOPm1KfgSO63ERTshgGx25M0yGipQ06n1eqWMi/zOF4Vci8iUiIHDWV4ZH0bzbxCgET3OUihLUc6Gsc3JbaYA"
        "lZzKVtwYKCEa6R1Wi7AKMrUdWI3xrhCsDXZIkDaWgjRDBjIQihllnBscW62Cd1Mv5d1U1SDujY38ozI9OjtD4X6DrcgapDvR"
        "IBOuVe+ykL+dM/zVS5fuXM5y2C5aQG/c6Oo3aufSTSfuh+om5py20/d7SDPLxIuWJ/e1vBN607O37ZGfKP6zO+SHuy8PjhRH"
        "8i4ifdrWKFiVw37souZuK5YR4ozavjvftjojYxJZNQoNSb4KNaNMyiuGCOcCD5r0/F/S3C1mtfCg2MC8sjU8MxXN/X/Ohb65"
        "ELOd6a9YzvRXV2yP985X86tPEhh2qs+srX27+TLf+kbfX8nLvtHO1+hvX1hKA6VXPpGpfUFJh+JIxBEpdwAp+MRHqDmbZEqb"
        "RyTC1ilv1+rYyjh/wiHVv6lIrcg53M9hIu2go+1OZzP94Jb8kWam6Qsojn9Z5dVDLAhoBXHazMs/q9JAVBK4iPYTMaPSRap0"
        "0awkbjRV2jU1x/2wT4HrrtPsVZjSnQOhY6HetYpXLRfsWDVY+qb69BZhQJYnQSad++sq+oUUvau+5XYabyiXgBYp2DyA3/Kg"
        "LRhfFArtsil2yWOA+EH6mu+BEWsFDmHpA6BnxxD0oOGY7+puhfqhjV0w+VG9FnPwCQOnsH1zWQ+3FTiGWhuYML5h1Xzt9x2Q"
        "B7ulr+mdFzDF1Pj6/1+ir/oSofSUePb/uzxGq3UdBGaxJwnBwwKPEm8ThnI1XyWRKm6WIdyVD5WVM0X1hE9amCNWXTlcLvE2"
        "TTTT/DAwbGdwtigwgtA7axgY6sr2Z82DrA7cK0c3I+DLUx7M1xnxhbUlOerILBfabFD5ek61v95QMMY6ihhwls0CRzwUX4Ym"
        "JKyJirESwCRxgW6iIRs+wUQQ5vNMGQhJk9RydQBU9ty6/aBnh7h7tchUXowARfDbTxBFQ6Uud8U1rpPVln2VxB3EMQORrnUN"
        "H/oPa5CI0cu2w0FQM5jlN5z9iLm1+fjNMDBZieZZJ6sQI5UFQAgOVkmrwMh6Lx4lKdbYsGuE0QhQBcwg84V//yIEMu7vDdaM"
        "YOMgn3rfYOi7s4uaCsauNCsu1/29aueYHJMcM4RPxNENgu+2i3VAssVdKQAzwJtFFrIyCzfOyJa2daLB13YTHJNT2QzmrqMh"
        "j1QUjs2t3mhy+vL7kTQOURlIrZ7FdSkMnRC9Es+lEuVlS5Adl3i+jnvn24/xz3959BH+effWI/yz9ZC+bn6birz/+EP88+Td"
        "2+6uZkMnHsZBqRe9oyY6SobyLsqF51msJSWhg3VciwStznVgCzMDvSGnnSApz0Uy3sgh93qv5VHv3Fy4WjMCPVVGVy2xJzSa"
        "NN2/9C4W4jhBUqnhJbdAlnquHeOk6xFHtBjeRGq95wwSJHdsQHbOyihvJ/QAnj0bBVFrQujy5ZWrpTXh7WO94hAewO5tf0J2"
        "RUAfb4pGYV1CpG3hoeDwnVTDzbdWZrejZ+mWxPswC7ZYUblQqFAMF9YthG4p2H7I1eTZ3XDeKoS2pbC1m61//0Ic37cAetjz"
        "hAe7tCbFud0kQwmjrtb/nWlNUzIloUTNMyJ2/Db6qoB15/gwSmWlcqa5BgklLFuP9xGwy54MeRU7rdWGpsbZUWrbzaSsxS1t"
        "PNci6xl2HI5xXIzTJKJfsAUg9CKfR9lbCm+bsDnmoSy2kgV7moL3zYo4MIvG/ZIRrGh4aIzdR5WUs78nNFv1Smwn6L+kS4yQ"
        "UAdEojWkAL+kCawy7pMKVP/0xecT6YiPxDGqwLu9ECqevDiT02wEfDyhCrfZ1irWepWxlHQkpZ7Yx4fC05r8vteeFfy8d4Y7"
        "Fx8YF86uOASkI4SLNOOus/tCFCCqMAjYTrF4E43u+4gSy2Izx4/weiseAa4yO2SRWihYKaQ1noxaLUC0b2YF3eZtodusVTJW"
        "L9fnehMW4S6EKQN7zumH3WgD7QFdtUkCudf2GOUebc+VR1b6GvzZGtGNyB6XnXksZnT+6IP7e0+2b25/m33KxkBL73DgcVgx"
        "jJXg7jZouzGdtr1BKCP6oIcr4pz8DgvABmM+7jNmo8QZkyMfUzEpE8Enydh3l6zTS4jdRzFsz2Q+tTukcguTu8gL/oGQbppL"
        "dFbKl7u1SV8x5GraV411BvG7Ze5bKQVM2tDEdKvZRJ2fftCpa6JJaBTUF6GPYWRLSZAuFl1KhE63Bcb/AdFR5frq8Ic47FIe"
        "TZsWA0kaseH9kxet2StYuXwW5YM9IvgnZnEusKknM8gUygR8VEtCCV1OOzYRfZybtRtQERIJ6hcR6pxVu0Q/oZq+1TuJgOrE"
        "2NfpgOkVnAsYGz9MHKRauGpVtNVhUrSGS2ZEXMWnADHInZVdNt7LdlZ3FwiuCv0YKJ00pp/OrsHYmK5kW+LR5BhJEopEMlyB"
        "TK9LR+izOpG2aGLmRkCFMpyoygmjcQLaceGIwRHA1Epy6ki5QlIDazvshZJruVEwQh0Jt3If20uHvSCSEzny8KvCDjxXD18q"
        "V/togU7RXtPwI6Yy2Hx7piWk9o2UWyJWYtETnO3qOjr5FUZX0QYLkO6zRjeFBPK4I2vdI4Ak9rqz+++2FwnSQWN0Njan1t9c"
        "mOiMGxCV+GyDxFaPXAfJJeRPNHwlX2SoEUS6j3Zu2c2z2AxHXi9Owu/G0WwfDPkBsj+kwj7PqmN4gMNDNVnkTEWm87b3AROP"
        "8n7gjqQ7rTM3d/rip+TmkO3kco3qKIZV9/ecjb0tqGNVOJ9tDFj46pP45Hmklayss3iYVp3Fw3TmWYzEWfTNRwhquU4vCTrS"
        "FVfkwUN0QNbVFE35urvX7KN7QHgK+tfdKI6HyCq2KF51xSPzip/Luc4oPW+R1wmCthlp5vwxvsiRRzqAaS9oqzNo0JT+6y44"
        "edIII3aCBzfl5Y+HbEJ4QBHPTQywdP1FDLUiGLaDq5nOfsgRnfC3I5281Q0IvwDujiPOyHXuYoj77XuP72xt3/vgIeHtoyHq"
        "spJ7uhZqnKJ1WHwYYSJZwcpEAYkwXSgowVoYISZuPn78wYe6RbTlVy2hFb/ZAlrzV2HyD+Gkzsfj6TyfTWillumsyDvfKhNF"
        "F71j+VLMXeTn8XbGS2mCJtavhru/rXYyJ62oEGWJK0E5pNM9xVnuL4DB4wjZZeLXGSH2K+Psem0MBU8/lPKKfn9wwwsipGvJ"
        "GuHmPeE3Cg2CZWhAsR5QFhBgck3Bq4JY2c17G0J5GeOGj5weGQMcBBOFsdPCVApy7YU2+Wdbfie4KyBUSPuy4BbuGw4GwsHQ"
        "b2VythxcZE8kKqdiapSckdtATrS9WnFatUvMtIiHcBXiFyPi7bVDdL4NGzWd4f4pbBWx+nQGVi9jmtnNnz8mULJjpO6iAE6B"
        "LTtnMTdQMDQODCrjPHHILjvEE6WJ2ELzWmPGLo59NOTDYMBQPgcwTAB/IlPDUpkpwOHUMeDp6zh5hRtWtnVEUqjXje4Hhx45"
        "fQk/U8QkhGPXWvP3zwfLFOA4QWdrDQeKPwekVxlAYsrLv6IIJuTSFu8My9sAltZVqMCGk/ojDqc4UELMf42MJ/SqWAhEZ74n"
        "fMB1yU8D1Pp1SHJ8hNZXsYH/EfVEwSZF7kRddvSjiQbcX378N9hX1GMXtcKYR8/hy49/opXTofqfo5mO5yCAbQFmOISXXIpY"
        "yfSYLTeb5MCaPdMZG9bqxdKJZ5sMjWQTnnObwAigODdIQnedarPRxog9tMO7R8F65RhmuORdyLeUIEz6NDceCy8B2qhSIL6o"
        "W0BOqsC9cO9Ezk4KPIIwK2ES8Oki90xh5smvHN/aFJLZrA0JV9jta+ih23uko/GvS2IfAxTYbmBDEQoQSXBdsST8oIignAsQ"
        "KCVUVrc3sBCDm7AEqJR5kM2FIhHenHk5bN/OueXIxHI0Rxm8qdpfEFZxCeIvpZOBnG1muDD642DgqFTyfnhra3tLToxjBVOj"
        "MwesmDXInqeYEzwCfkvgCFSQmFG4hCpvNk7vG7lM31l0AqzFgoSCKq9oA98WwkKW8P+WdxkEXUOO0YQoV+aKtXxaAoaL6khr"
        "mFQGJBlkBo0EUJEbzltOhUzk5j1bCJmnLquJTZxK2A5y8md5nIrzFjnSwT/8XHTO4saSP3d9ed8qo8EYUTqScOXPVLQvQxRT"
        "PUHYSD5nc7lXJnCKo1ZfhNoKCg7ZEDMKPD5QXqsfp+j11RW3bkfeoF3XdMSWmQ7uUMMziJ5kceuglinNRqjTIEqiLtx8mXip"
        "rgDFmnEf3rhWEvf72/HdMJpBoKRYx6BQOJPbQNN5+oEZ7bg1Qrs179koSCZPAONGrK/2FsyzyXPCiCqAjGOD7u5bdY9WiGkK"
        "7MwcHeCsvSCq1XLu24wh1znYAeB1S4Abu/UbHmfei7L4KXRUO3aaQc8fh6RLmQ7iOOsB7dbsx6gs6ZJivSsUIKf1BWVLpy9/"
        "EMHb/pl4PhlPX4xYvXvz3uO9rQ8e3iXS0gUs4rmLflmEnGkMqIWPCVLAJGA/pAiRkoieRs8pJkuOmhEc8c7Tvdtbd/cefrCN"
        "IZtx2WCB4qUeUD4b5EjKCmshWIJoX0e2v+w46tno5DmxDL7YEEGfSdLF3muFiWQheHc79ilE58gKRv3TCRvrwVz84exR4Gx/"
        "ERFi9gPhYKJkJCTJrhyPiG+9yIC6Po2Fgn7zAMgEUYGHktYNpzu68YvsjAnRIW4YsMmou5TE2LqF/uSrMA6UxsiEiXpY2wo0"
        "ybdgC13R1w4Tf3iv3XBaowSIS8Bh4+gRXByTssQi7CCTC2vPmJSDHg353uJLYQISzLYQKV3MG0cXVwrx2vLPPiJAQASQwFwM"
        "kLAZ1BAfBxJ1sbCClImVwmNvPfQ0sJlAtFkORHFAFSC0aYNQ6sICVjf7fdGCa1gxMn+r5dGM7wN4B8q52+0HNVdMEv1y4vyb"
        "0jKDN6jWNCGzAZPnwRl5CoXjpRiPot+0vN3PBTo5hhRQZnf9MFGwHybXCmyon/e02oHyLNyw/KzyYWIgnY8ow61ifE86RdiC"
        "/aXejevy5ZC8HKHnS2NUxesz4tBkkTlOmJ8eJuTVsQAgwimzWPTzNTN+qOYTMb+NFWSaJ8/RQRv8k518GkrmKWKvAj6iYz3B"
        "JOA5TYGaFNHnBW02IJceaytffvyjSytYD0BR3q0uzqOUYeMKGEn9IiNKP7oFzl8J2w9lhWTLsUxMrAj1ML/9+N5WPBjGUYBR"
        "FnnUxlUR24TOQMz33r4/xiZfd9pX89vYruTbLbgHUt5O015c3j5nLVnx2AGcwe/3JwZuUXZq6HpU8fjELM9yeYpOimntPHKA"
        "nVNerpzCPh07Vm1te8MkbCkvYegcgWx0OXmPXcnVkRRASoufHiiCrnj3JoGf6LA8+2qcsLBh++zxdu194rsBD/ZnQ6d/8jti"
        "PUg9AHlLPJGCYp1YqyzvrOzaIqgZ0Xjh3w6MSiFXO20Pk4AEiVrBriV51GtO3uyVC1b0Z3+IalZqLcUP9PWx4r1z2Yy0akaf"
        "RNf23V5VzVVv5ZLpCzrNhbTNe4J950rDqdXGyqd9TTjEp3i1deF3pF43mKxwOHoxBdyCBZQfVSLyQZE1yicM/d948YF0V+PG"
        "nU6lkLYzEHxRKQkbaL/4mESM6r046k/KVObcTSOIVI7AFIzWgfK/god7oF3goTETnC12oczacPMEtjBYQ/g6mCV81fGXoJJP"
        "NCVUgITRgA3pLHmXv5YXePlrRYkXBzFaUCNUwII2AwMOgrHXbnUMONG+1WdCLCGrkaSNPKt+GLT3uhjgRrojLouBBA0uQWMV"
        "mwoEVJEtYucfuJuEKgsfLhmRPYvhzUVGsN302GBc5+fUwCitFIeUzweZilWxyXPtwiYy5nT+GJpFUIfhQhD8oUSDkCh2sfX5"
        "SPqkgZUXvaJPGfSzRIh/Gx99ZCRHumAWJAN8QNQ46xhgaFEmCQ4vzyQprvjtEipjwTVdw0WFYfYAWRXHw/BKhfcHg9KoRdfF"
        "1IrjfWMfhtN5vZkKQCYFugMtw0Fuh61s19A5yp9b4R/duW0endxBO/lMkFH4igxYrmhvYXTy6UQwqOnhEcQy04qZ7RzYc+dz"
        "tYrRtbQUT+jZWcDB9NEiQulI43rL/6I96gRIh33huMs8fGwTSVqmyAWHTVmXPiOdiND/MXnTIWG+CFPnrHsrKyvkQklbzOfd"
        "IhtnuWv23S32jYmGDr1u89HyHdO7tNkME2N7w4DdOREGvE/5vjcMCOFgSxBxFQ2hwL5qn5XWDVrHxcFgmNIgFQ+D+kRPZ5el"
        "sSsGmSbTMvlIwAKmowlLbYwFg03w6ZQIJwEGjYtG6+MG7FZzt/heIr5rG0keyHN/oIwhjdyxzB2X5aYyFzrLmVKWvRDzQ7vR"
        "c14I7mbl9s3cXL6C8QplqwFsf/lLvz7rjR3rWDcD9H3EaOisGimqbon4R7IqIGBcVQetYeSqtMHK2AGLzPGJtEusRqJnzlfG"
        "ZvBGQ4TheG8s4auZYbxfsxcErvDvUex3nUfFL6u81zYi/fWtxKsfWsKmObtcosWKiPZUa/dqvHsRdbpOWlZzb47+aD5aX2HO"
        "FHvhXIk6lsiNtDGDiGgEmDmfQIB9VxPyM3D+GF38LTmchedQxGYw9bOuhTYeHVa0jLRULixSriodvrLKkpqwqs+Z/RI7VJAC"
        "c0acmJdcuG5WuA6+7E7+NltlWn5cvJ7FvcZXnrDVafkwZfRfQbNMZ02Jgne+ayGZHHYN5f55VYM8tE4dbgN/EkoEL7PV29Ci"
        "ZLm0xGdyVCk9EHBeVVhbEaJpMbMU5N+hmwaM7zeXd2epkd0StWolshnVYl4808yeKAGNnQCT+X/Ku57eNo4rfs+n2DJOQCLU"
        "lqIsO3HgGlaQNkHkRrDV5mAY1K64IgmRS4q7lEwYAgr0EAS9tCh6LIq0SIECDYyih6AxelK/iPNJOu/PzLyZnaUo2b60B8Pi"
        "zuy82Tczb2ben99zLDiw1n66t9+QYfBpuUGlEATvPeALmt8ukhY6a3iFEqm2vZpt7abzTCiRZH+tFmr9vrCCYJFbbmm7jvap"
        "Yzo7EP5glBujvO++YTuEFQVjz/2WWg49NrtJLZHbugneUB8wX0AM+T3A8/n4NMtLUCqDFbnZQH234tna+m5SoZPCG5pdqfF2"
        "yAdU39SY1H2TZ/fTVbrvp67uW7Pn4QJDgK0OHKiuHCfuHWR2fAPMgWbXYQ6Rf8PMwSBWkyPR8giIt9ZhEuq7V/KIQKNms/Fy"
        "hxdXsyVb0Iso1MhxtgSPL5/VuCZjzPsF4ZEfA9aPuip6RIRB1SwFr0pQZSr6JJJ9YW6tJtS6h2dgWvII8go+8JOm+m/6i9ks"
        "m3+UQOJQu+CXE2Nb8Fnp6xKrQmg5EawiQaY49ZqMRdIspE0hNDZeT6t4OLJCyLfYN47oqbKOacTxPdYjUlbdwFeaTMAI+/Xy"
        "h1/9VahufSPFnESDIylgH0rnWXI8XZTdjpNfrU+LxVk7oBTd7nQ+rDV9HKDpQ2+Q92hm3VUnzoD5wxn91vm70D9VFf47fxeo"
        "3wWP2WVxfuAtY9/uYYamv9Jn+Wp8ZTMIMfaKdpC0fONWEPHNYgZOUd/dj+kU5ilIRjkVjvJekUxm48yvkGJxqsZqCCEpfvGY"
        "jCbqfjPPR/mgN88gIUKlEToYjecx/uWVAm7ZmIrpT1+Jowafekl/ObaZtB4iy7VwWPgD6AMpyzHrYDxL5smk6IknQEcnfmd3"
        "eLTkHM2nEwdrq69EiqkCqeMKjfp4IDoYTGDcFwF6ci+ATCcbw1FeBqGKDj7BWNJyDuo1oFnOEzV2krK2czZLTlFIHcWGtRWq"
        "jX66v56ohhLZmOKM29bhAtxk4+ggeo/o7yQ87/+I2ixQ66bQFLmS/p6VO4Sdn778/h+gMlM3uJcv/sT4EBp2Gj3Z92Eooj3w"
        "nIWs9loHcDgtyuIeIMzQ3R0g4dq2D+hpC0bfcrgAYGpM2OO9CzAz8uX997rxdoQ3K7iw/G4UQRA49JukSxEPp+N+bzLCOLQt"
        "zQBBVV3Nn6sJD07LfPHC1wpI2q5OOQVR6yA1GJWxWg8RlDrVdUkvKeekmru//3DzZixd9nUqSKMBUxvVeG0l2HFI/4W6Es7G"
        "CJVO69RgipqTtNGzjNfIS1KwIgJ6Y9+M7B3y90a8cEoPqDXdSiZRzIMSGDBEpJtRzAa3LhSoXFHJp0DF8wPgSOE2owGBqReo"
        "6j2++NuMU35TEiBJ/zAZsJ53NflKPUldF7rEHw2T+SyLmqhZBUVnS5GG6gUW9DjbQcUOANPEr0bJjGzPoEtrNONXw3UgOi7L"
        "PM7BDC8u/rzgnHgu1ybJ0x4gmcKh9DLOBetCJxp4pHWo7s2nR+q8cJTAeY65NcNnPXq2gl1OPeIXZFL4A0bZqmnw40j/Up/W"
        "aNvEDHrCvvgOir5E17fnCF4LzZ4pwUoJuWop6yoW5BFV7FyEW1UHMOBwos6TfsaPkFw+hI2DRBKJCKiWnA56KIrgmEMSgneU"
        "SscZjJuasMOUBpcWZ4qxcrdBkyGtW0G//PnGpwwlaho+zRFdtHc1ApW3iNCTkOE1OyEjenayGJVLA2PPcGl0BcriU21jFfcT"
        "D0Fe3Y0MjLx6fSzR46nKWxZlNzshowO3j4D6zIwA6Cw994FngQiKTsQ/U4cKtWs3ZBsMpGoubaeAZtONuxEA1G5TTQ+YlobD"
        "4tBudukR0LoT7Uyn6uCVN/HzqKCKUkt3VQk+nJYGebiKO+yiDmsgWJc/cKDIvCx/IfR5wnjfXWC0GpoOUUqgj62LQ68BVm+2"
        "N7fUv812vLnVagj4Xwd93kz4RjrEdm7tbN/f2qrWF1O4cZpLyGxTlW1dDMJaAet9PVC91wXqDcD0WpBeg3FL/Qpi9nYdzN6u"
        "i0D7SoC9LBIQsxfQZSFvjJHwko75owrae03I3g/cz1gB2Nu53f6g095W06nbvRZy/LmYHeeOww8nPu9ToL6Oz7HSqI/Aj3d9"
        "yUKrRtyMFsv7JcOT35/PE8TuyTQ4Lwq+cdMTdHC0vfJLitAXw6UB+LYtyafUjFGg9JV4l6iE1MbjfvnE3Fsj3YbzlGTOxE3T"
        "MqloCjkGV5HEpfD5UXNi+UN34BE4JbjKQXg8iUFykRjF7CNmViFDH4+gLxOy2XxoS6CfRILKKfgLhba6fvAHnauDrpqAukHi"
        "drBF/ek1TcK1RLdpmGKnz6OsFNsVrDCzX50Nl5D7pKzuWVyvGE7PdpWIM5LnCtDo1X3mVggA/X1++AhsYRihP0rywVjvE9SA"
        "2tBJqKnO4smGX9qR3Wm8vbmzeXuz03AKWUR1NDQ7Me5BouQRfH7NzsUWuqvuXzTLfMj80J7lAKKTINSxCRf/RDeWF98mDQkY"
        "HjxBxIcOdn0a5kelhsGrvynLQocCFuHiaCCf0/nAg4sXMpPnH+6oEIkDi8bJ6EKLBdMDV18CHFw4FeLKcFK38IpQx9b3O/8n"
        "W6ya8osi2xNLBSrX7bQyt4LYc6sJEsz+6wPCgvjzNmSSg9VZ2jLxmT+zHhZuvpcwaOwZ7gmCjFmcnI/jMS6ox1QBj1hPnlhV"
        "Vgg3tnqKCPXnxjMgLTCw4Cd6iPkwoE4ChnpU/f+xY8fhZOa7swW0K2GlySXKF+P0tVpzEtSIrNarWHcy1Dngcry2DuOV9Cj2"
        "G2t1HLV6i8u1INYtz9NlQJvr6DIq9ewHX1sVYv0PA1oOIHiJlkNWkVqOaytIXOdC0oNwV1hDAl6JREA8cF9j7TSrc20OVsge"
        "xp2u6FHaUa2Kxc9QBMv6IbmONsfzGH463vwGt/XWCkBxiaVrwWEH1k1fArNShYH84moNraglv7eBUNxIt7dBSGEapkbro2b4"
        "dLEFa1/VF7kivO6E1YCyRQFJG4g/5D0JL7E4JGglivWDujCLs6rGXJ0fz6QbngMcc+aAj5/ZcfKgwGR74OJmXcjU7sW9grzU"
        "6Es9mxboA5tnA4i9ZMeyMzw73HhmIk7w+oy/krRo6lYg0mR72/ic+S58Kft76uo8UGnNBzooaGdxdnSUHZb+962MjnAMdruk"
        "bvsRDcb0WEc7UAQSGGa+yaMxZFL4MrehSADGggBJOuCIXpe+htG+gDsBu5HVKGrLK7uUj0GbFGvPcGqJNIU9dSSj/M+4rb9l"
        "Mnc80PRJFYUZp+E1Mn5C4mlBHExSZBzjLoCtLWqy/IwGmDiHxoCnJJriCvK5fqet4d7y4cVfcqdicni4UKfVJVVsQf5nYJBN"
        "Hk3VyiHkLFGSCocWv/67nHZ83XEMos/6PVht6lNZvVzWspA98zHpbnSygKZSeKBdXOs5jNAyr86/OKrsRK+Pk9C4nCwvviIo"
        "Hla3Hw9HhD3BMQA/fPXNCn7f0Qxfm9dtjIo4QUsmvTJTS89/I7YYOkogoek8jDrvSi6syA6bAT9juBsneTaucTPWxeyWvgMO"
        "xzi6PJDoydl8kJXJxi4IvlE+qHibzyqixEgC9L8UCPRaON+rCmAqgbf5zxqYEc3C6TEEWQk5AW3OglLNVmKHUKfJWhftq7GO"
        "LPCnL7//VxkNE71UIHM7wnpPo8+Maf1yBmLM5RihjdPRmC0ekPCQw3WsA/ZMbr+YPdF2D9yMNtTdwA1jctMUfISrAYA/TWYB"
        "6nHzducdtsq3TJH9hqi5pcrJD6BVm4NA5CFQJ4LJzMZwJKCD7j5x09CIUA2THibpyl9p10kQI2P5vHQHGpR+be/0ynCvGOxd"
        "FosYLomoqYEN4akSpjNCQqMrjrtyqsMlJ5o7SrguDTE3ewQJMZs4Qt3TbAWkK5JKuPebFeNmRs0cehHOlAYKLrZwPLjb2G54"
        "c5d9oVLoMGKbUljYjWfgxqOkNzmmWKPnprF6xmJg/eH0B9NfMcgfc5ogFJg7Fg7Wde2h6QJl+Jxvg6NCHnjhdHYA2ga22VeH"
        "lzYItwWypp/HZllKcDR24qAvR2Om5QIYM+n20NLBpU3pCko1ve2AHrr4iwdXmVVvB/NcoVJoIh7Y/Fa6NJVPxM0rPAl3L/4d"
        "9adq+k4vvl5rytGHrU5NYmwQNdlJKiLV4Va0EY1WpOsAS2aJfkbkGOVlq6IiG5F0WUPodEQtqX7EgPMUxPZq/MRE7L547uN7"
        "1ZGgDpFf0xo9Ig/my5KK0PUNFHxlJX7KPK27RtaPAWLISVvIq2Qi0SLCZB9ZgXPIxmaIQWVQVnn+QznlrHBY1dW1O54OyK1R"
        "/e97G6pnYY9DVYBovbA4WT9BiJUkgnV2Tq4FVlI14IcGI5pfgS42XHLhw6EvGf/zW96yydWFotQIEAUiXr4A91cARGO2mHgV"
        "I0xPL/4e2e4ojv3mcAi70Lc63jVGwg9QKUiIKn7DcHVoq5t6ClCSCxMnS70w3omqdRwUOHIKCeoHDAW356DPm1QJoZuBpF4T"
        "DArjUGRFgVHDrG4JOMRR1PIFTCkaxVsdIwKte9y6Hd1zHDTVpuN4Wa7o6dFojhNLzyD8TZG24IwKmnJncglshsBHlQT5jgHN"
        "bTc+OwVQ18qnmRWyRnhVOp1eHlbV9Hzp4SWORYBQHcwxuT9VZ4+mB6ptMbFCuWBxWbIj+nA0e2hhsiFK63O13QLuXbPWI1xg"
        "TfPxhu7JOTqMmpVyf+/Ty1CoW0Dkv3e6maucvQEA"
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
