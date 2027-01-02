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
LLM_MODEL = ""      # để trống = gemini-3.5-flash-lite / gpt-4o-mini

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
            detail = ""
            try:
                body = r.json()
                if isinstance(body, dict):
                    err = body.get("error")
                    detail = str(err.get("message") if isinstance(err, dict) else (err or ""))
            except ValueError:
                detail = r.text
            detail = " ".join((detail or "").split())[:160]
            last = HttpError(f"HTTP {r.status_code} tại {url.split('?')[0]}" + (f" — {detail}" if detail else ""))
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


def heikin_ashi(rows: list[dict]) -> list[dict]:
    """Nến Heikin-Ashi: làm mượt nhiễu giá để thấy xu hướng chính.

    đóng HA = trung bình (mở + cao + thấp + đóng) / 4
    mở HA = trung bình (mở HA + đóng HA) của nến trước
    cao/thấp HA lấy rộng hơn giữa giá thật và hai mức HA.
    """
    out, prev_o, prev_c = [], None, None
    for r in rows:
        if None in (r.get("o"), r.get("h"), r.get("l"), r.get("c")):
            continue
        c = (r["o"] + r["h"] + r["l"] + r["c"]) / 4.0
        o = (prev_o + prev_c) / 2.0 if prev_o is not None else (r["o"] + r["c"]) / 2.0
        h = max(r["h"], o, c)
        l = min(r["l"], o, c)
        out.append({
            "date": r["date"], "o": round(o, 2), "h": round(h, 2),
            "l": round(l, 2), "c": round(c, 2), "v": r.get("v") or 0,
            "green": c >= o,
        })
        prev_o, prev_c = o, c
    return out


def ha_trend(rows: list[dict]) -> dict:
    """Trạng thái Heikin-Ashi: xanh/đỏ, số phiên liền, râu dưới (bóng dưới)."""
    ha = heikin_ashi(rows)
    if not ha:
        return {}
    last = ha[-1]
    color = "green" if last["green"] else "red"
    streak = 1
    for i in range(len(ha) - 2, -1, -1):
        if (ha[i]["green"] and color == "green") or ((not ha[i]["green"]) and color == "red"):
            streak += 1
        else:
            break
    since = ha[-streak]["date"]
    lower_wick = round((last["o"] - last["l"]) / last["c"] * 100, 2) if last["c"] else None
    upper_wick = round((last["h"] - last["c"]) / last["c"] * 100, 2) if last["c"] else None
    return {
        "state": color, "streak": streak, "since": since,
        "close": last["c"], "open": last["o"], "high": last["h"], "low": last["l"],
        "lower_wick_pct": lower_wick, "upper_wick_pct": upper_wick,
    }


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


def putthrough(symbol: str, max_pages: int = 10, ttl: int = PT_TTL, key: str = ""):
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

    return cached(f"pt_{symbol}{key}", ttl, fetch)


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
  GEMINI_API_KEY   — dùng Google Gemini (mặc định model gemini-3.5-flash-lite)
  OPENAI_API_KEY   — dùng OpenAI hoặc endpoint tương thích (kèm LLM_BASE_URL)
  LLM_API_KEY      — key chung, dùng với LLM_PROVIDER=gemini|openai
  LLM_MODEL        — ghi đè model
  LLM_BASE_URL     — base URL kiểu OpenAI (mặc định https://api.openai.com/v1)
"""



GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
# gemini-2.0-flash đã ngừng. Flash-Lite rẻ, nhanh, đủ cho tóm tắt / trích xuất.
DEFAULT_GEMINI = "gemini-3.5-flash-lite"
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
    "ha": "Heikin-Ashi (lọc nhiễu): HA xanh liên tiếp thì mua, HA đỏ liên tiếp thì bán, giữ qua rung lắc ngắn",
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
    if rule == "ha":
        return [{"b": b, "s": s} for b in (1, 2) for s in (1, 2, 3, 4, 5)]
    return [{"n": n} for n in (10, 15, 20, 30, 50)]


def _bt_param_label(rule, p):
    if rule == "rsi30":
        return f"RSI mua {p['buy']} / bán {p['sell']}"
    if rule == "cross":
        return f"MA{p['fast']}/MA{p['slow']}"
    if rule == "va":
        return f"Vùng đông {p['sessions']} phiên"
    if rule == "ha":
        return f"HA xanh {p['b']} phiên liền thì mua · HA đỏ {p['s']} phiên liền thì bán"
    return f"Đỉnh {p['n']} phiên"


def _bt_neighbors(rule, picked):
    """Các bộ tham số lân cận: đổi đúng một tham số sang giá trị kế tiếp trong lưới."""
    grid = _bt_grid(rule)
    out, seen = [], {tuple(sorted(picked.items()))}
    for key in picked:
        vals = sorted({g[key] for g in grid if key in g})
        cur = picked.get(key)
        if cur not in vals:
            continue
        k = vals.index(cur)
        for nk in (k - 1, k + 1):
            if 0 <= nk < len(vals):
                cand = dict(picked)
                cand[key] = vals[nk]
                t = tuple(sorted(cand.items()))
                if t not in seen:
                    seen.add(t)
                    out.append(cand)
    return out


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
    elif rule == "ha":
        bw = int(p.get("b", 1))
        sw = int(p.get("s", 1))
        ha = heikin_ashi(rows)
        greens = [1 if h.get("green") else 0 for h in ha]
        gs = rs = 0
        for i in range(len(greens)):
            gs = gs + 1 if greens[i] else 0
            rs = rs + 1 if not greens[i] else 0
            if gs == bw:
                buy[i] = True
            if rs == sw:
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


def _bt_trade_stats(trades):
    """Thống kê gộp từ danh sách lệnh: dùng cho một mã và cho cả giỏ mã."""
    n = len(trades)
    if not n:
        return {
            "trades": 0, "wins": 0, "win_rate": None, "profit_factor": None,
            "avg_trade": None, "avg_hold_days": None, "best": None, "worst": None,
            "max_consec_loss": 0,
        }
    wins = [t for t in trades if t["ret_pct"] > 0]
    gross_p = sum(t["ret_pct"] for t in trades if t["ret_pct"] > 0)
    gross_l = -sum(t["ret_pct"] for t in trades if t["ret_pct"] < 0)
    streak = worst_streak = 0
    for t in trades:
        if t["ret_pct"] > 0:
            streak = 0
        else:
            streak += 1
            worst_streak = max(worst_streak, streak)
    return {
        "trades": n,
        "wins": len(wins),
        "win_rate": round(len(wins) / n * 100, 1),
        "profit_factor": round(gross_p / gross_l, 2) if gross_l > 0 else None,
        "avg_trade": round(sum(t["ret_pct"] for t in trades) / n, 2),
        "avg_hold_days": round(sum(t["days"] for t in trades) / n, 1),
        "best": round(max(t["ret_pct"] for t in trades), 2),
        "worst": round(min(t["ret_pct"] for t in trades), 2),
        "max_consec_loss": worst_streak,
    }


def _bt_metrics(curve, trades):
    """Chỉ số đo lường một giai đoạn. curve = [(ngày, giá trị vốn)]."""
    empty = {
        "total_ret": None, "cagr_pct": None, "max_drawdown": None, "sharpe_ratio": None,
        "calmar": None, "profit_factor": None, "win_rate": None, "trades": 0,
        "avg_hold_days": None, "wins": 0, "avg_trade": None, "best": None, "worst": None,
        "longest_dd_bars": None, "max_consec_loss": None,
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
    under = max_under = 0
    rets = []
    for k in range(1, len(vals)):
        rets.append(vals[k] / vals[k - 1] - 1 if vals[k - 1] else 0.0)
        if vals[k] >= peak:
            peak = vals[k]
            under = 0
        else:
            under += 1
            if under > max_under:
                max_under = under
        mdd = min(mdd, vals[k] / peak - 1)
    mean = sum(rets) / len(rets)
    var = sum((x - mean) ** 2 for x in rets) / (len(rets) - 1) if len(rets) > 1 else 0.0
    sd = var ** 0.5
    sharpe = mean / sd * (252 ** 0.5) if sd > 0 else None
    ts = _bt_trade_stats(trades)
    return {
        "total_ret": round(total * 100, 2),
        "cagr_pct": round(cagr * 100, 2) if cagr is not None else None,
        "max_drawdown": round(mdd * 100, 2),
        "sharpe_ratio": round(sharpe, 2) if sharpe is not None else None,
        "calmar": round(cagr / abs(mdd), 2) if (cagr is not None and mdd < 0) else None,
        "profit_factor": ts["profit_factor"],
        "win_rate": ts["win_rate"],
        "trades": ts["trades"],
        "avg_hold_days": ts["avg_hold_days"],
        "wins": ts["wins"],
        "avg_trade": ts["avg_trade"],
        "best": ts["best"],
        "worst": ts["worst"],
        "longest_dd_bars": max_under,
        "max_consec_loss": ts["max_consec_loss"],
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
        def _apply_model(buy_raw):
            b = list(buy_raw)
            bl = ps = 0
            if model is not None:
                for i in range(split, n):
                    if not b[i]:
                        continue
                    f = _bt_feature_row(rows, i, rsi, atr, volma, ma200, frn)
                    if any(f[k] is None for k in used):
                        b[i] = False
                        bl += 1
                        continue
                    x = [(f[k] - model["means"][j]) / model["stds"][j] for j, k in enumerate(used)]
                    if _bt_prob(model["weights"], x) < BT_META_THR:
                        b[i] = False
                        bl += 1
                    else:
                        ps += 1
            return b, bl, ps

        buy_test, blocked, passed = _apply_model(buy)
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

        def _f(x, nd=2, sign=False):
            s = f"{x:+.{nd}f}" if sign else f"{x:.{nd}f}"
            return s.replace(".", ",")

        # 4b) Độ bền tham số: đổi mỗi tham số một nấc, xem tập Test còn lãi không
        sens = []
        for p in _bt_neighbors(rule, picked):
            nb, ns = _bt_signals(rows, rule, p)
            ntr_c, ntr_t, _x = _bt_simulate(rows, nb, ns, atr, 0, split - 1)
            ntr_m = _bt_metrics(ntr_c, ntr_t)
            nb_test = _apply_model(nb)[0] if filter_used else nb
            nte_c, nte_t, _y = _bt_simulate(rows, nb_test, ns, atr, split, n - 1)
            nte_m = _bt_metrics(nte_c, nte_t)
            sens.append({
                "params": p,
                "label": _bt_param_label(rule, p),
                "train_ret": ntr_m["total_ret"],
                "train_trades": ntr_m["trades"],
                "test_ret": nte_m["total_ret"],
                "test_trades": nte_m["trades"],
                "test_sharpe": nte_m["sharpe_ratio"],
                "test_max_drawdown": nte_m["max_drawdown"],
                "base": False,
            })
        sens_rows = [{
            "params": picked,
            "label": _bt_param_label(rule, picked),
            "train_ret": is_stats["total_ret"],
            "train_trades": is_stats["trades"],
            "test_ret": oos_stats["total_ret"],
            "test_trades": oos_stats["trades"],
            "test_sharpe": oos_stats["sharpe_ratio"],
            "test_max_drawdown": oos_stats["max_drawdown"],
            "base": True,
        }] + sens
        sens_traded = [r for r in sens if (r["test_trades"] or 0) >= 1 and r["test_ret"] is not None]
        sens_prof = [r for r in sens_traded if r["test_ret"] > 0]
        sens_vals = [r["test_ret"] for r in sens_traded]
        if not sens:
            sens_ok = None
            sens_verdict = "Luật này chỉ có một bộ tham số nên chưa thử được độ bền."
        elif not sens_traded:
            sens_ok = False
            sens_verdict = "Các bộ lân cận không vào lệnh nào trên tập Test."
        elif len(sens_prof) == len(sens_traded):
            sens_ok = True
            sens_verdict = "Bền — mọi bộ lân cận vẫn lãi trên tập Test."
        elif len(sens_prof) * 2 >= len(sens_traded):
            sens_ok = True
            sens_verdict = "Khá bền — phần lớn bộ lân cận vẫn lãi trên tập Test."
        elif sens_prof:
            sens_ok = False
            sens_verdict = "Mong manh — chỉ vài bộ lân cận còn lãi trên tập Test."
        else:
            sens_ok = False
            sens_verdict = "Không bền — đổi tham số một nấc là lỗ trên tập Test."
        sensitivity = {
            "rows": sens_rows,
            "neighbors": len(sens),
            "profitable": len(sens_prof),
            "traded": len(sens_traded),
            "median_ret": round(statistics.median(sens_vals), 2) if sens_vals else None,
            "best_ret": round(max(sens_vals), 2) if sens_vals else None,
            "worst_ret": round(min(sens_vals), 2) if sens_vals else None,
            "verdict": sens_verdict,
            "ok": sens_ok,
        }

        # 4c) Từng năm: cùng bộ tham số đã chọn, chạy trên cả dữ liệu (gồm cả phần học)
        def _year_ret(by_day):
            years, prev = {}, None
            for d in sorted(by_day):
                v = by_day[d]
                if v is None:
                    continue
                y = d[:4]
                if y not in years:
                    years[y] = [v if prev is None else prev, v]
                else:
                    years[y][1] = v
                prev = v
            if not years:
                return {}
            return {y: round((b / a - 1) * 100, 2) if a else None for y, (a, b) in years.items()}

        full_curve, _ft, _fm = _bt_simulate(rows, buy, sell, atr, 0, n - 1)
        strat_year = _year_ret({d: v for d, v in full_curve})
        bh_year = _year_ret({r["date"]: r["c"] for r in rows})
        vn_year = _year_ret(vn_by_day) if vn_by_day else {}
        yearly = [
            {"year": y, "strategy": strat_year.get(y), "bh": bh_year.get(y), "vn": vn_year.get(y)}
            for y in sorted(set(strat_year) | set(bh_year) | set(vn_year), reverse=True)
        ]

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

        vn_tot = ret_of("vn")
        bh_tot = ret_of("bh")
        oos_tot = oos_stats["total_ret"]

        # 4d) Bảng kiểm tra chất lượng: mỗi dòng là một tiêu chí, có đạt hay không
        checks = [{
            "key": "oos", "status": "ok",
            "label": "Có tập kiểm tra chưa thấy",
            "detail": f"{n - split} phiên cuối ({n - split}/{n}) chỉ dùng để kiểm tra, không dùng chọn tham số",
        }]
        nt = oos_stats["trades"] or 0
        checks.append({
            "key": "trades",
            "status": "ok" if nt >= 30 else ("warn" if nt >= 10 else "bad"),
            "label": "Đủ số lệnh trên tập Test",
            "detail": f"{nt} lệnh (nên từ 30 lệnh trở lên mới nói chuyện được)",
        })
        if vn_tot is not None and oos_tot is not None:
            diff = round(oos_tot - vn_tot, 2)
            checks.append({
                "key": "bench",
                "status": "ok" if diff > 0 else "bad",
                "label": "Vượt VN-Index trên tập Test",
                "detail": f"luật {_f(oos_tot, 2, True)}% · VN-Index {_f(vn_tot, 2, True)}% · chênh {_f(diff, 2, True)} điểm %",
            })
        if is_sh is not None and oos_sh is not None:
            good = oos_sh > 0 and oos_sh >= is_sh * 0.5
            checks.append({
                "key": "stability",
                "status": "ok" if good else ("warn" if oos_sh > 0 else "bad"),
                "label": "Giữ được lợi thế khi ra ngoài mẫu",
                "detail": f"Sharpe tập học {_f(is_sh)} → tập Test {_f(oos_sh)}",
            })
        if sens_ok is not None and sens_traded:
            checks.append({
                "key": "sensitivity",
                "status": "ok" if sens_ok else "bad",
                "label": "Bền khi đổi tham số một nấc",
                "detail": f"{len(sens_prof)}/{len(sens_traded)} bộ lân cận vẫn lãi trên tập Test",
            })
        mdd = oos_stats["max_drawdown"]
        if mdd is not None:
            checks.append({
                "key": "risk",
                "status": "ok" if mdd > -35 else ("warn" if mdd > -50 else "bad"),
                "label": "Lỗ sâu nhất ở mức chịu được",
                "detail": f"{_f(mdd)}% trên tập Test (nên không quá -35%)",
            })
        n_ok = sum(1 for c in checks if c["status"] == "ok")
        if n_ok == len(checks):
            q_label = f"Đạt cả {len(checks)} tiêu chí"
        elif n_ok * 5 >= len(checks) * 3:
            q_label = f"Đạt {n_ok}/{len(checks)} tiêu chí — xem kỹ mục cảnh báo"
        else:
            q_label = f"Chỉ đạt {n_ok}/{len(checks)} tiêu chí — kết quả chưa đáng tin"
        quality = {"passed": n_ok, "total": len(checks), "label": q_label, "checks": checks}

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
                "total_ret": bh_tot,
                "vnindex_total_ret": vn_tot,
                "excess_vs_bh": round(oos_tot - bh_tot, 2) if (oos_tot is not None and bh_tot is not None) else None,
                "excess_vs_vn": round(oos_tot - vn_tot, 2) if (oos_tot is not None and vn_tot is not None) else None,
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
            "sensitivity": sensitivity,
            "yearly": yearly,
            "quality": quality,
            "note": ("Học trên 70% đầu, kiểm tra trên 30% cuối. Tín hiệu tính ở giá đóng cửa, khớp ở giá mở cửa "
                     "phiên sau. T+2.5, phí mua 0,15%, phí và thuế bán 0,25%, bỏ phiên trần/sàn, "
                     "cắt lỗ 7%, trailing stop 2,5 ATR14. Kết quả quá khứ không lặp lại."),
        }
        return payload

    return cached(f"bt7_{symbol}_{rule}_{days}", ttl, fetch)


BT_BASKET_MAX = 30


def backtest_basket(rule: str = "breakout20", days: int = 1500, symbols: list[str] | None = None, ttl: int = 3600):
    """Chạy cùng luật trên cả giỏ mã: mỗi mã tự chọn tham số trên 70% đầu,
    kiểm tra trên 30% cuối, rồi gộp lệnh và vốn chia đều để xem lợi thế có
    lặp lại ở nhiều mã hay chỉ may mắn ở một mã."""
    rule = rule if rule in BT_RULES else "breakout20"
    syms = []
    for s in (symbols or VN30):
        s = str(s).strip().upper()
        if s and s not in syms and s in _UNIVERSE and s not in ETF_SYMBOLS and not _is_index(s):
            syms.append(s)
    syms = syms[:BT_BASKET_MAX]

    def fetch():
        if not syms:
            raise HttpError("Không có mã hợp lệ để chạy")
        grid = _bt_grid(rule)

        def load(sym):
            try:
                rows, _m = bars(sym, days)
                return sym, rows
            except (HttpError, OSError, TypeError, ValueError):
                return sym, []

        with ThreadPoolExecutor(max_workers=6) as ex:
            loaded = list(ex.map(load, syms))

        vn_by_day = {}
        try:
            vn, _v = bars("VNINDEX", days, True)
            vn_by_day = {r["date"]: r["c"] for r in vn if r.get("c")}
        except HttpError:
            pass

        per, skipped, all_trades, curves = [], [], [], []
        for sym, rows in loaded:
            n = len(rows)
            if n < BT_MIN_BARS:
                skipped.append({"symbol": sym, "reason": f"chưa đủ {BT_MIN_BARS} phiên"})
                continue
            atr = _atr_series(rows, 14)
            split = int(n * BT_TRAIN_FRAC)
            split = max(min(220, n - 80), min(n - 80, split))
            if split <= 0 or n - split < 60:
                skipped.append({"symbol": sym, "reason": "chuỗi giá quá ngắn"})
                continue
            # chọn tham số trên tập Train (cùng cách với backtest một mã)
            best = None
            for p in grid:
                b, s = _bt_signals(rows, rule, p)
                tr_curve, tr_trades, _mk = _bt_simulate(rows, b, s, atr, 0, split - 1)
                tm = _bt_metrics(tr_curve, tr_trades)
                if tm["trades"] >= BT_MIN_TRAIN_TRADES and tm["sharpe_ratio"] is not None:
                    if best is None or tm["sharpe_ratio"] > best[0]:
                        best = (tm["sharpe_ratio"], p)
            picked = best[1] if best else grid[0]
            buy, sell = _bt_signals(rows, rule, picked)
            te_curve, te_trades, _mk2 = _bt_simulate(rows, buy, sell, atr, split, n - 1)
            tm2 = _bt_metrics(te_curve, te_trades)
            all_trades.extend(te_trades)
            hold_base = rows[split]["c"]
            bh_ret = round((rows[-1]["c"] / hold_base - 1) * 100, 2) if hold_base else None
            test_dates = [d for d, _v in te_curve]
            vn_base = None
            for d in test_dates:
                if d in vn_by_day:
                    vn_base = vn_by_day[d]
                    break
            vn_ret = None
            if vn_base:
                for d in reversed(test_dates):
                    if d in vn_by_day:
                        vn_ret = round((vn_by_day[d] / vn_base - 1) * 100, 2)
                        break
            base = te_curve[0][1] if te_curve and te_curve[0][1] else 1.0
            vmap = {d: round(v / base * 100, 2) for d, v in te_curve}
            bmap = {}
            for k, (d, _v) in enumerate(te_curve):
                idx = split + k
                bmap[d] = round(rows[idx]["c"] / hold_base * 100, 2) if hold_base else None
            curves.append((sym, vmap, bmap))
            per.append({
                "symbol": sym,
                "bars": n,
                "split_date": rows[split]["date"],
                "test_bars": n - split,
                "params": picked,
                "params_label": _bt_param_label(rule, picked),
                "picked_on_train": best is not None,
                "total_ret": tm2["total_ret"],
                "trades": tm2["trades"],
                "wins": tm2["wins"],
                "win_rate": tm2["win_rate"],
                "profit_factor": tm2["profit_factor"],
                "avg_trade": tm2["avg_trade"],
                "sharpe": tm2["sharpe_ratio"],
                "max_drawdown": tm2["max_drawdown"],
                "avg_hold_days": tm2["avg_hold_days"],
                "bh_ret": bh_ret,
                "vn_ret": vn_ret,
                "excess_vs_vn": round(tm2["total_ret"] - vn_ret, 2) if (tm2["total_ret"] is not None and vn_ret is not None) else None,
                "excess_vs_bh": round(tm2["total_ret"] - bh_ret, 2) if (tm2["total_ret"] is not None and bh_ret is not None) else None,
            })

        if not per:
            raise HttpError("Không mã nào đủ dữ liệu để chạy")

        per.sort(key=lambda x: (x["total_ret"] is not None, x["total_ret"] or -999), reverse=True)
        stats = _bt_trade_stats(all_trades)

        # Đường vốn giỏ: trung bình cộng các mã đã bắt đầu có dữ liệu (vốn chia đều).
        all_dates = sorted({d for _s, vm, _b in curves for d in vm})
        first = {sym: min(vm) for sym, vm, _b in curves if vm}
        port, last_v, last_b = [], {}, {}
        vn_base = None
        vn_last = None
        for d in all_dates:
            tv = tb = 0.0
            cnt = 0
            for sym, vm, bm in curves:
                if d in vm:
                    last_v[sym] = vm[d]
                    last_b[sym] = bm.get(d)
                if first.get(sym, "9999") <= d and sym in last_v:
                    cnt += 1
                    tv += last_v[sym]
                    if last_b.get(sym) is not None:
                        tb += last_b[sym]
            if d in vn_by_day:
                if vn_base is None:
                    vn_base = vn_by_day[d]
                vn_last = round(vn_by_day[d] / vn_base * 100, 2) if vn_base else None
            port.append({
                "date": d,
                "v": round(tv / cnt, 2) if cnt else None,
                "bh": round(tb / cnt, 2) if cnt else None,
                "vn": vn_last,
            })
        thin = port if len(port) <= 400 else port[::max(1, len(port) // 400)] + [port[-1]]
        pm = _bt_metrics([(p["date"], p["v"]) for p in port if p["v"] is not None], [])
        last_p = port[-1] if port else {}

        tested = len(per)
        pos_syms = sum(1 for x in per if (x["total_ret"] or 0) > 0)
        beat_vn = sum(1 for x in per if (x["excess_vs_vn"] or 0) > 0)
        beat_bh = sum(1 for x in per if (x["excess_vs_bh"] or 0) > 0)
        if beat_vn * 5 >= tested * 3 and pos_syms * 5 >= tested * 3:
            verdict = "Ổn định — phần lớn mã vượt được VN-Index trên tập Test."
        elif beat_vn * 5 >= tested * 2:
            verdict = "Lưng chừng — chưa tới một nửa số mã vượt được VN-Index."
        else:
            verdict = "Yếu — phần lớn mã không vượt được VN-Index trên tập Test."

        return {
            "rule": rule,
            "rule_label": BT_RULES[rule],
            "days": days,
            "symbols": [x["symbol"] for x in per],
            "skipped": skipped,
            "per_symbol": per,
            "stats": {
                **stats,
                "symbols": tested,
                "positive_symbols": pos_syms,
                "beat_vn": beat_vn,
                "beat_bh": beat_bh,
                "portfolio_ret": pm["total_ret"],
                "portfolio_cagr": pm["cagr_pct"],
                "portfolio_sharpe": pm["sharpe_ratio"],
                "portfolio_max_drawdown": pm["max_drawdown"],
            },
            "benchmark": {
                "bh_total_ret": round(last_p.get("bh") - 100, 2) if last_p.get("bh") is not None else None,
                "vn_total_ret": round(last_p.get("vn") - 100, 2) if last_p.get("vn") is not None else None,
            },
            "equity": thin,
            "verdict": verdict,
            "costs": {"buy_pct": BT_BUY_COST * 100, "sell_pct": BT_SELL_COST * 100},
            "rules": {
                "hold_min": BT_HOLD_MIN,
                "stop_loss_pct": BT_STOP_LOSS * 100,
                "trailing_atr": BT_TS_ATR,
                "train_frac": BT_TRAIN_FRAC,
            },
            "note": ("Mỗi mã tự chọn tham số trên 70% đầu và kiểm tra trên 30% cuối; gộp mọi lệnh ở tập Test. "
                     "Đường vốn chia đều, mỗi mã tính từ 100 tại phiên đầu tập Test của mã đó. "
                     "Ở đây chưa lọc học máy để chạy nhanh. T+2.5, phí mua 0,15%, phí và thuế bán 0,25%, "
                     "cắt lỗ 7%, trailing stop 2,5 ATR14. Kết quả quá khứ không lặp lại."),
        }

    return cached(f"btb1_{rule}_{days}_{'-'.join(syms)}", ttl, fetch)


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

# Dòng "Lưu chuyển tiền thuần từ HĐKD trước những thay đổi của vốn lưu động" không phải
# tiền kinh doanh cuối cùng (ngân hàng có dòng này, không có dòng tổng) -> bỏ qua.
FIN_CFO_EXCLUDE = ("truoc nhung thay doi",)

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


def _fin_pick(report: dict, keys: tuple, exclude: tuple = ()):
    """Dòng chỉ tiêu khớp tên: đúng tên → bắt đầu bằng → có chứa (tên ngắn thắng)."""
    rows = (report or {}).get("rows") or []
    best = None
    best_rank = None
    for row in rows:
        name = _fin_key(row.get("name") or "")
        if not name:
            continue
        if exclude and any(x in name for x in exclude):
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
        "cfo": _fin_pick(lctt, FIN_KEYS["cfo"], exclude=FIN_CFO_EXCLUDE),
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


FIN_Q_NOTE = (
    "Bộ lọc 4 bước đọc báo cáo quý gần nhất từ CafeF, đơn vị tỷ đồng. "
    "Mỗi bước dùng số thật đã công bố; thiếu số thì ghi “chưa rõ”, không gán đạt. "
    "Ngân hàng, chứng khoán, bảo hiểm không có hàng tồn kho, giá vốn hay dòng tiền kinh doanh theo mẫu thường "
    "nên nhiều bước không tính được. Đây là bộ lọc dấu hiệu để đọc tiếp, không phải khuyến nghị mua/bán."
)

FIN_Q_KEYS = {
    "revenue": FIN_KEYS["revenue"],
    "profit": FIN_KEYS["profit"],
    "gross": FIN_KEYS["gross"],
    "cfo": FIN_KEYS["cfo"],
    "receivable": (
        "phai thu ngan han cua khach hang",
        "cac khoan phai thu ngan han",
    ),
    "inventory": FIN_KEYS["inventory"],
    "cash": ("tien va cac khoan tuong duong tien",),
    "short_invest": ("dau tu tai chinh ngan han", "dau tu ngan han"),
    "short_debt": (
        "vay va no thue tai chinh ngan han",
        "vay va no ngan han",
        "vay ngan han",
        "trai phieu ngan han",
    ),
    "selling": ("chi phi ban hang",),
    "admin": ("chi phi quan ly doanh nghiep",),
    "interest": ("chi phi lai vay",),
}

# Ngưỡng của bộ lọc 4 bước (ghi rõ để người đọc biết máy đang dùng mốc nào).
FIN_Q_RULE = {
    "cfo_ratio_min": 0.8,       # bước 1: tiền kinh doanh / lãi ròng 4 quý
    "rec_gap_bad": 25.0,        # bước 2: phải thu tăng nhanh hơn doanh thu (điểm %)
    "rec_gap_warn": 15.0,
    "rec_growth_min": 20.0,
    "inv_flat_pct": 3.0,        # bước 3: tồn kho coi như đi ngang trong ±3%
    "margin_flat_pp": 0.5,      # bước 3: biên gộp coi như đi ngang trong ±0,5 điểm %
    "revenue_drop": 0.20,       # bước 4: doanh thu tụt 20%
    "cover_months": 12.0,       # bước 4a: phải nuôi được ít nhất 12 tháng
    "debt_cover_years": 2.0,    # bước 4b: nợ ròng ngắn hạn / tiền kinh doanh 1 năm
}


def financial_quality(fin: dict) -> dict:
    """Bộ lọc 4 bước kiểm tra chất lượng lợi nhuận trên báo cáo quý (CafeF)."""
    out = {
        "available": False,
        "note": FIN_Q_NOTE,
        "period": None,
        "steps": [],
        "verdict": None,
        "input": {},
    }
    if not fin or not fin.get("reports"):
        return out
    reports = fin["reports"]
    kqkd = reports.get("KQKD") or {}
    cdkt = reports.get("CDKT") or {}
    lctt = reports.get("LCTT") or {}
    labels = list(kqkd.get("periods") or cdkt.get("periods") or [])
    if not labels:
        return out

    def pick(report, keys, exclude=()):
        vals = _fin_pick(report, keys, exclude=exclude)
        return list(vals) if vals else None

    series = {}
    for k, keys in FIN_Q_KEYS.items():
        if k == "cfo":
            series[k] = pick(lctt, keys, FIN_CFO_EXCLUDE)
        elif k in ("receivable", "inventory", "cash", "short_invest", "short_debt"):
            series[k] = pick(cdkt, keys)
        else:
            series[k] = pick(kqkd, keys)
    # Lưu chuyển tiền tệ quý của Việt Nam ghi luỹ kế từ đầu năm -> trừ dồn.
    series["cfo"] = _fin_decumulate(series.get("cfo"), labels)

    n = len(labels)
    last = n - 1
    step = 4  # so cùng kỳ năm trước

    def val(arr, i):
        if not arr or i < 0 or i >= len(arr):
            return None
        return arr[i]

    def pct(cur, base):
        if cur is None or base is None or base <= 0:
            return None
        return round((cur - base) / base * 100, 1)

    rev, pro, gross, cfo = (series.get(k) for k in ("revenue", "profit", "gross", "cfo"))
    rev_now, rev_prev = val(rev, last), val(rev, last - step)
    g_now, g_prev = val(gross, last), val(gross, last - step)

    # ---------- Bước 1: tiền kinh doanh 4 quý / lãi ròng 4 quý ----------
    q_idx = list(range(last - 3, last + 1))
    cfo_vals = [val(cfo, i) for i in q_idx]
    pro_vals = [val(pro, i) for i in q_idx]
    s1 = {
        "n": 1, "code": "cash_vs_profit",
        "title": "Lãi trên giấy hay tiền thật",
        "rule": "Tiền kinh doanh 4 quý / lãi ròng 4 quý ≥ 0,8",
        "status": "khong-ro", "detail": "", "values": {},
    }
    if n >= 4 and all(x is not None for x in cfo_vals) and all(x is not None for x in pro_vals):
        cfo_ttm = round(sum(cfo_vals), 3)
        pro_ttm = round(sum(pro_vals), 3)
        ratio = round(cfo_ttm / pro_ttm, 2) if pro_ttm > 0 else None
        s1["values"] = {
            "cfo_ttm": cfo_ttm, "profit_ttm": pro_ttm, "ratio": ratio,
            "quarters": [labels[i] for i in q_idx if 0 <= i < n],
        }
        if pro_ttm <= 0:
            s1["status"] = "khong-dat"
            s1["kind"] = "loss"
            s1["detail"] = (
                f"4 quý gần nhất lỗ {abs(pro_ttm):.1f} tỷ nên không có lãi thật để so với tiền. "
                f"Tiền kinh doanh 4 quý {cfo_ttm:.1f} tỷ."
            )
        elif ratio >= FIN_Q_RULE["cfo_ratio_min"]:
            s1["status"] = "dat"
            s1["detail"] = (
                f"Tiền kinh doanh 4 quý {cfo_ttm:.1f} tỷ / lãi ròng 4 quý {pro_ttm:.1f} tỷ "
                f"= {ratio:.2f} lần (≥ 0,8) — lãi có tiền thật."
            )
        else:
            s1["status"] = "khong-dat"
            s1["kind"] = "paper"
            s1["detail"] = (
                f"Lãi báo {pro_ttm:.1f} tỷ nhưng tiền kinh doanh chỉ {cfo_ttm:.1f} tỷ "
                f"({ratio:.2f} lần, dưới 0,8) — nghi lãi giấy; dừng ở bước 1."
            )
    else:
        s1["detail"] = "Thiếu số tiền kinh doanh hoặc lãi ròng của 4 quý gần nhất nên chưa tính được."

    steps = [s1]
    verdict = None

    if s1["status"] == "khong-dat":
        # Bước 1 không đạt: không đọc tiếp các bước sau.
        for code, n_step, title, rule in (
            ("receivable_growth", 2, "Khách nợ tiền so với tốc độ bán hàng",
             "Phải thu khách hàng tăng nhanh hơn doanh thu từ 25 điểm % là nặng"),
            ("inventory_margin", 3, "Kho hàng và lời trên mỗi đồng bán",
             "Kho giảm + lời tăng → ưu tiên; kho tăng + lời giảm → tránh xa; còn lại → chờ"),
            ("stress_20", 4, "Thử doanh thu tụt 20% và sức trả nợ ngắn hạn",
             "4a: tiền + đầu tư ngắn hạn đủ bù phần hụt 12 tháng khi doanh thu -20%. "
             "4b: nợ vay ngắn hạn trừ tiền + đầu tư ngắn hạn ≤ 2 năm tiền kinh doanh 4 quý"),
        ):
            steps.append({
                "n": n_step, "code": code, "title": title, "rule": rule,
                "status": "bo-qua", "detail": "Bước 1 chưa đạt nên không đọc tiếp.", "values": {},
            })
        verdict = {
            "code": "loai", "severity": "bad",
            "label": "Loại — 4 quý gần nhất bị lỗ" if s1.get("kind") == "loss" else "Loại — lãi giấy, không có tiền thật",
        }
        out.update({
            "available": True, "period": labels[last], "steps": steps, "verdict": verdict,
            "input": {"quarters": [labels[i] for i in q_idx if 0 <= i < n], "unit": "tỷ đồng"},
        })
        return out

    # ---------- Bước 2: tăng phải thu khách hàng so với tăng doanh thu ----------
    s2 = {
        "n": 2, "code": "receivable_growth",
        "title": "Khách nợ tiền so với tốc độ bán hàng",
        "rule": "Phải thu khách hàng tăng nhanh hơn doanh thu từ 25 điểm % (và phải thu tăng ≥ 20%) là không đạt",
        "status": "khong-ro", "detail": "", "values": {},
    }
    rec = series.get("receivable")
    rec_now = val(rec, last)
    rec_g = pct(rec_now, val(rec, last - step))
    rev_g = pct(rev_now, rev_prev)
    if rec_g is not None and rev_g is not None and last - step >= 0:
        gap = round(rec_g - rev_g, 1)
        s2["values"] = {
            "receivable": rec_now, "receivable_growth": rec_g,
            "revenue_growth": rev_g, "gap": gap,
            "period": labels[last], "base": labels[last - step],
        }
        if gap >= FIN_Q_RULE["rec_gap_bad"] and rec_g >= FIN_Q_RULE["rec_growth_min"]:
            s2["status"] = "khong-dat"
            s2["detail"] = (
                f"Phải thu khách hàng {labels[last]} tăng {rec_g:.1f}% so với {labels[last - step]} "
                f"trong khi doanh thu {rev_g:+.1f}% — lệch {gap:.1f} điểm %. "
                f"Khách nợ nhiều hơn mức bán ra: bán chịu dễ dãi có thể làm đẹp doanh số nhưng dễ bùng nợ quý sau."
            )
        elif gap >= FIN_Q_RULE["rec_gap_warn"]:
            s2["status"] = "canh-bao"
            s2["detail"] = (
                f"Phải thu tăng {rec_g:.1f}% còn doanh thu {rev_g:+.1f}% so với {labels[last - step]} — "
                f"lệch {gap:.1f} điểm %. Chưa tới ngưỡng nặng (25 điểm %) nhưng nên theo dõi quý sau."
            )
        else:
            s2["status"] = "dat"
            s2["detail"] = (
                f"Phải thu khách hàng tăng {rec_g:.1f}%, doanh thu {rev_g:+.1f}% so với {labels[last - step]} — "
                f"lệch {gap:+.1f} điểm %, khách nợ không nhanh hơn bán hàng."
            )
    else:
        s2["detail"] = "Thiếu số phải thu khách hàng hoặc doanh thu cùng kỳ năm trước nên chưa tính được."
    steps.append(s2)

    # ---------- Bước 3: hàng tồn kho và biên lợi nhuận gộp ----------
    s3 = {
        "n": 3, "code": "inventory_margin",
        "title": "Kho hàng và lời trên mỗi đồng bán",
        "rule": "Kho giảm + lời tăng → ưu tiên; kho tăng + lời giảm → tránh xa; còn lại → danh sách chờ",
        "status": "khong-ro", "detail": "", "values": {},
    }
    inv = series.get("inventory")
    inv_g = pct(val(inv, last), val(inv, last - step))
    m_now = round(g_now / rev_now * 100, 1) if (g_now is not None and rev_now) else None
    m_prev = round(g_prev / rev_prev * 100, 1) if (g_prev is not None and rev_prev) else None
    if inv_g is not None and m_now is not None and m_prev is not None and last - step >= 0:
        dm = round(m_now - m_prev, 1)
        inv_dir = "giam" if inv_g <= -FIN_Q_RULE["inv_flat_pct"] else ("tang" if inv_g >= FIN_Q_RULE["inv_flat_pct"] else "ngang")
        m_dir = "tang" if dm >= FIN_Q_RULE["margin_flat_pp"] else ("giam" if dm <= -FIN_Q_RULE["margin_flat_pp"] else "ngang")
        inv_txt = {"giam": f"giảm {abs(inv_g):.1f}%", "tang": f"tăng {inv_g:.1f}%", "ngang": f"đi ngang ({inv_g:+.1f}%)"}[inv_dir]
        m_txt = {"tang": f"tăng {dm:+.1f} điểm %", "giam": f"giảm {abs(dm):.1f} điểm %", "ngang": f"gần như không đổi ({dm:+.1f} điểm %)"}[m_dir]
        s3["values"] = {
            "inventory_growth": inv_g, "margin": m_now, "prev_margin": m_prev, "margin_change": dm,
            "inventory_dir": inv_dir, "margin_dir": m_dir,
            "period": labels[last], "base": labels[last - step],
        }
        if inv_dir == "giam" and m_dir == "tang":
            s3["status"] = "uu-tien"
            s3["detail"] = (
                f"Tồn kho {labels[last]} {inv_txt} so với {labels[last - step]}, biên gộp {m_txt} "
                f"(từ {m_prev:.1f}% lên {m_now:.1f}%) — hàng bán chạy, không phải giảm giá xả kho. "
                f"Đưa vào nhóm ưu tiên theo dõi."
            )
        elif inv_dir == "tang" and m_dir == "giam":
            s3["status"] = "tranh-xa"
            s3["detail"] = (
                f"Tồn kho {labels[last]} {inv_txt} so với {labels[last - step]}, biên gộp {m_txt} "
                f"(từ {m_prev:.1f}% xuống {m_now:.1f}%) — hàng ế, phải hạ giá để đẩy đi. "
                f"Đưa vào nhóm tránh xa."
            )
        else:
            s3["status"] = "cho"
            s3["detail"] = (
                f"Tồn kho {inv_txt}, biên gộp {m_txt} (từ {m_prev:.1f}% thành {m_now:.1f}%) so với {labels[last - step]} — "
                f"hai mũi tên chưa đủ rõ. Giữ ở danh sách chờ, đợi thêm một quý."
            )
    else:
        s3["detail"] = (
            "Thiếu hàng tồn kho hoặc lợi nhuận gộp nên chưa tính được "
            "(ngân hàng, chứng khoán, bảo hiểm thường không có các chỉ tiêu này)."
        )
    steps.append(s3)

    # ---------- Bước 4: thử doanh thu tụt 20% và sức trả nợ ngắn hạn ----------
    s4 = {
        "n": 4, "code": "stress_20",
        "title": "Thử doanh thu tụt 20% và sức trả nợ ngắn hạn",
        "rule": "4a: tiền + đầu tư ngắn hạn đủ bù phần hụt 12 tháng khi doanh thu -20%. "
                "4b: nợ vay ngắn hạn trừ tiền + đầu tư ngắn hạn ≤ 2 năm tiền kinh doanh 4 quý",
        "status": "khong-ro", "detail": "", "values": {}, "parts": [],
    }
    cash_v = val(series.get("cash"), last)
    inv_st = val(series.get("short_invest"), last)
    debt_v = val(series.get("short_debt"), last)
    sell_v = val(series.get("selling"), last) or 0.0
    admin_v = val(series.get("admin"), last) or 0.0
    int_v = val(series.get("interest"), last) or 0.0
    cfo_ttm = (s1.get("values") or {}).get("cfo_ttm")
    if rev_now is not None and rev_now > 0 and g_now is not None and cash_v is not None:
        drop = FIN_Q_RULE["revenue_drop"]
        months_need = FIN_Q_RULE["cover_months"]
        liquid = round(cash_v + (inv_st or 0.0), 3)
        debt = round(debt_v or 0.0, 3)
        fixed = round(sell_v + admin_v + int_v, 3)
        shortfall_q = max(0.0, fixed - (1 - drop) * g_now)
        burn_m = shortfall_q / 3
        need_12 = months_need * burn_m
        net_debt = round(debt - liquid, 3)
        cost_txt = (
            f"chi phí cố định {fixed:.1f} tỷ/quý (bán hàng {sell_v:.1f} + quản lý {admin_v:.1f} + lãi vay {int_v:.1f})"
        )
        # 4a: chịu sốc doanh thu -20%
        if shortfall_q <= 0:
            a_status = "dat"
            a_detail = (
                f"Doanh thu quý {labels[last]} {rev_now:.1f} tỷ; tụt 20% còn lãi gộp {(1 - drop) * g_now:.1f} tỷ, "
                f"vẫn đủ trả {cost_txt} → không hụt tiền."
            )
        elif liquid >= need_12:
            a_status = "dat"
            a_detail = (
                f"Doanh thu quý {labels[last]} {rev_now:.1f} tỷ; tụt 20% còn lãi gộp {(1 - drop) * g_now:.1f} tỷ, "
                f"không đủ trả {cost_txt} → hụt {shortfall_q:.1f} tỷ/quý (≈ {burn_m:.1f} tỷ/tháng). "
                f"Tiền + đầu tư ngắn hạn {liquid:.1f} tỷ nuôi được {liquid / burn_m:.1f} tháng (cần ≥ {months_need:.0f})."
            )
        else:
            a_status = "khong-dat"
            a_detail = (
                f"Doanh thu quý {labels[last]} {rev_now:.1f} tỷ; tụt 20% còn lãi gộp {(1 - drop) * g_now:.1f} tỷ, "
                f"không đủ trả {cost_txt} → hụt {shortfall_q:.1f} tỷ/quý (≈ {burn_m:.1f} tỷ/tháng). "
                f"{months_need:.0f} tháng cần {need_12:.1f} tỷ nhưng tiền + đầu tư ngắn hạn chỉ có {liquid:.1f} tỷ "
                f"(đủ {liquid / burn_m:.1f} tháng)."
            )
        # 4b: sức trả nợ vay ngắn hạn
        cover_years = None
        if net_debt <= 0:
            b_status = "dat"
            b_detail = (
                f"Nợ vay ngắn hạn {debt:.1f} tỷ, tiền + đầu tư ngắn hạn {liquid:.1f} tỷ — tiền đã phủ nợ, "
                f"không cần tiền kinh doanh trả."
            )
        elif cfo_ttm is None:
            b_status = "khong-ro"
            b_detail = (
                f"Nợ vay ngắn hạn {debt:.1f} tỷ, tiền + đầu tư ngắn hạn {liquid:.1f} tỷ → nợ ròng {net_debt:.1f} tỷ. "
                f"Thiếu tiền kinh doanh 4 quý nên chưa tính được số năm trả nợ."
            )
        elif cfo_ttm <= 0:
            b_status = "khong-dat"
            b_detail = (
                f"Nợ vay ngắn hạn {debt:.1f} tỷ, tiền + đầu tư ngắn hạn {liquid:.1f} tỷ → nợ ròng {net_debt:.1f} tỷ. "
                f"Tiền kinh doanh 4 quý {cfo_ttm:.1f} tỷ (không dương) nên không có tiền trả nợ."
            )
        else:
            cover_years = round(net_debt / cfo_ttm, 2)
            b_status = "dat" if cover_years <= FIN_Q_RULE["debt_cover_years"] else "khong-dat"
            b_detail = (
                f"Nợ vay ngắn hạn {debt:.1f} tỷ, tiền + đầu tư ngắn hạn {liquid:.1f} tỷ → nợ ròng {net_debt:.1f} tỷ. "
                f"Tiền kinh doanh 4 quý {cfo_ttm:.1f} tỷ/năm → trả nợ ròng trong {cover_years:.2f} năm "
                f"({'đạt' if b_status == 'dat' else 'quá'} ngưỡng {FIN_Q_RULE['debt_cover_years']:.0f} năm)."
            )
        s4["values"] = {
            "revenue": rev_now, "gross": g_now, "cash": cash_v, "short_invest": inv_st or 0.0,
            "liquid": liquid, "short_debt": debt, "net_debt": net_debt, "cfo_ttm": cfo_ttm,
            "debt_cover_years": cover_years, "selling": sell_v, "admin": admin_v, "interest": int_v,
            "fixed": fixed, "shortfall_q": round(shortfall_q, 1), "burn_month": round(burn_m, 1),
            "need_12m": round(need_12, 1),
        }
        s4["parts"] = [
            {"key": "shock_20", "label": "4a · Chịu sốc doanh thu -20%", "status": a_status, "detail": a_detail},
            {"key": "debt_cover", "label": "4b · Sức trả nợ vay ngắn hạn", "status": b_status, "detail": b_detail},
        ]
        s4["detail"] = (
            f"Kịch bản quý {labels[last]}: doanh thu {rev_now:.1f} tỷ tụt 20%; {cost_txt}. "
            f"Tiền + đầu tư ngắn hạn {liquid:.1f} tỷ; nợ vay ngắn hạn {debt:.1f} tỷ."
        )
        statuses = [a_status, b_status]
        if "khong-dat" in statuses:
            s4["status"] = "khong-dat"
            s4["kind"] = "shock" if a_status == "khong-dat" else "debt"
        elif "khong-ro" in statuses:
            s4["status"] = "khong-ro"
        else:
            s4["status"] = "dat"
    else:
        s4["detail"] = "Thiếu số tiền mặt, doanh thu hoặc lợi nhuận gộp của quý gần nhất nên chưa tính được."
    steps.append(s4)

    # ---------- Kết luận chung ----------
    if s4["status"] == "khong-dat":
        label = ("Loại — nợ ngắn hạn quá lớn so với tiền và dòng tiền kinh doanh"
                 if s4.get("kind") == "debt"
                 else "Loại — không đủ tiền chịu sốc doanh thu -20%")
        verdict = {"code": "loai", "severity": "bad", "label": label}
    elif s3["status"] == "tranh-xa":
        verdict = {"code": "tranh-xa", "severity": "bad", "label": "Tránh xa — hàng tồn tăng, lời giảm"}
    elif s2["status"] == "khong-dat":
        verdict = {"code": "canh-bao", "severity": "warn", "label": "Cảnh báo nặng — bán chịu nới nhanh hơn doanh thu"}
    elif s2["status"] == "canh-bao":
        verdict = {"code": "canh-bao", "severity": "warn", "label": "Qua vòng lọc — cảnh báo nhẹ: khách nợ tăng nhanh hơn doanh thu"}
    elif any(x["status"] == "khong-ro" for x in (s1, s2, s3, s4)):
        verdict = {"code": "chua-ro", "severity": "neutral", "label": "Chưa đủ dữ liệu để kết luận"}
    elif s3["status"] == "uu-tien":
        verdict = {"code": "qua", "severity": "good", "label": "Qua vòng lọc — ưu tiên theo dõi"}
    else:
        verdict = {"code": "qua", "severity": "good", "label": "Qua vòng lọc — danh sách chờ"}

    out.update({
        "available": True,
        "period": labels[last],
        "steps": steps,
        "verdict": verdict,
        "input": {"quarters": [labels[i] for i in q_idx if 0 <= i < n], "unit": "tỷ đồng"},
    })
    return out


# ==================================================================
# Watchlist: lọc cổ phiếu đáng chú ý bằng học không giám sát
# ==================================================================
"""Chọn mã đáng theo dõi từ dòng tiền thật + giá + định giá + BCTC + chu kỳ ngành.

Cách làm:
1. Lấy giá 250 phiên, dòng tiền 20 phiên (khối ngoại, tự doanh) và giao dịch thỏa thuận 60 phiên.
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

# Tín hiệu quan trọng nhất: giao dịch thỏa thuận có khối lượng bất thường.
WATCH_PT_WINDOW = 10          # số phiên gần nhất để soi thỏa thuận
WATCH_PT_RATIO = 3.0          # giá trị gấp >= 3 lần trung vị các phiên có thỏa thuận
WATCH_PT_BIG_RATIO = 1.5      # hoặc >= 20 tỷ nhưng cũng phải gấp >= 1,5 lần trung vị
WATCH_PT_SHARE = 0.40         # hoặc chiếm >= 40% giá trị khớp của phiên
WATCH_PT_VALUE = 20e9         # hoặc một phiên >= 20 tỷ
WATCH_PT_MIN = 1e9            # khối nhỏ hơn 1 tỷ không tính là bất thường
WATCH_PT_WEIGHT = 0.40        # trọng số của điểm thỏa thuận trong điểm cuối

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
    {"key": "pt", "label": "Thỏa thuận bất thường (quan trọng nhất)", "why": "Khối thỏa thuận trong 10 phiên gần nhất: giá trị gấp >= 3 lần trung vị các phiên có thỏa thuận, hoặc chiếm >= 40% giá trị khớp, hoặc >= 20 tỷ (khi đã gấp >= 1,5 lần bình thường). Giá thỏa thuận thấp hơn đóng cửa >= 1% tính là nghiêng BÁN, cao hơn >= 1% tính là nghiêng MUA. CafeF không ghi bên mua/bên bán nên chiều chỉ là suy luận."},
    {"key": "flow", "label": "Cường độ mua ròng", "why": "Khối ngoại và tự doanh ròng 20 phiên chia cho thanh khoản — so được giữa mã lớn và mã nhỏ."},
    {"key": "volume", "label": "Khối lượng tăng", "why": "Khối lượng 5 phiên so bình quân 50 phiên: tiền vào thường đi trước giá."},
    {"key": "range", "label": "Vị thế giá trong nền", "why": "Giá còn thấp trong nền 60 phiên mà tiền vào là dấu hiệu gom hàng; sát đỉnh thì dễ đuổi giá."},
    {"key": "trend", "label": "Xu hướng", "why": "Giá trên MA200, MA50 cắt lên MA200 và đà 3 tháng — tránh bắt dao rơi."},
    {"key": "ha", "label": "Heikin-Ashi xanh", "why": "Nến Heikin-Ashi làm mượt nhiễu giá: xanh nhiều phiên liền là xu hướng tăng thật, tránh bị rung lắc ngắn đánh lừa; đỏ nhiều phiên liền bị trừ điểm."},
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
    ha_s = ha_trend(rows)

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
        "ha_state": (ha_s or {}).get("state"),
        "ha_streak": (ha_s or {}).get("streak"),
        "ha_since": (ha_s or {}).get("since"),
    }


def _watch_pt(sym: str) -> dict:
    """Giao dịch thỏa thuận 60 phiên -> tìm khối bất thường, suy ra chiều mua/bán.

    CafeF chỉ có khối lượng và giá trị thỏa thuận từng phiên, không ghi bên mua hay
    bên bán. Chiều vì thế là suy luận từ giá thỏa thuận bình quân so với giá đóng cửa:
    thấp hơn từ 1% trở lên là nghiêng BÁN (bên bán nhường giá), cao hơn từ 1% trở lên
    là nghiêng MUA (bên mua trả cao). Sát giá đóng cửa thì không rõ chiều.
    """
    out = {"state": "none", "score": 50.0,
           "label": "10 phiên gần nhất không có khối thỏa thuận bất thường", "events": []}
    try:
        rows, _ = putthrough(sym, max_pages=2, key="_wt")
    except HttpError:
        out["label"] = "Chưa lấy được dữ liệu thỏa thuận"
        return out
    rows = [r for r in rows if r.get("date")]
    if not rows:
        return out
    with_pt = [r for r in rows if (r.get("pt_volume") or 0) > 0 and (r.get("pt_value") or 0) > 0]
    if not with_pt:
        out["label"] = "60 phiên gần nhất chưa có giao dịch thỏa thuận"
        return out
    recent = rows[-WATCH_PT_WINDOW:]
    cut = recent[0]["date"] if recent else ""
    prior = [r for r in with_pt if r.get("date", "") < cut][-40:]
    base = statistics.median([r["pt_value"] for r in prior]) if prior else None

    events = []
    for r in recent:
        pv = r.get("pt_value") or 0
        vol = r.get("pt_volume") or 0
        if vol <= 0 or pv < WATCH_PT_MIN:
            continue
        close = r.get("close")
        px = pv / vol
        if close and (px < close * 0.5 or px > close * 2):
            px = None
        disc = (px / close - 1) if (px and close) else None
        total_val = (r.get("value") or 0) + pv
        share = pv / total_val if total_val else None
        ratio = pv / base if base else None
        if base is not None:
            abnormal = (
                (ratio is not None and ratio >= WATCH_PT_RATIO)
                or (share is not None and share >= WATCH_PT_SHARE)
                or (pv >= WATCH_PT_VALUE and (ratio or 0) >= WATCH_PT_BIG_RATIO)
            )
        else:
            abnormal = (share is not None and share >= WATCH_PT_SHARE) or pv >= WATCH_PT_VALUE
        if not abnormal:
            continue
        if disc is None:
            side = "unknown"
        elif disc <= -0.01:
            side = "sell"
        elif disc >= 0.01:
            side = "buy"
        else:
            side = "flat"
        strength = 100.0 * (
            0.45 * min(1.0, math.log2((ratio or 0) + 1) / 3)
            + 0.35 * min(1.0, (share or 0) / 0.75)
            + 0.20 * min(1.0, pv / 50e9)
        )
        events.append({
            "date": r["date"],
            "value": round(pv, 0),
            "volume": round(vol, 0),
            "price": round(px, 0) if px else None,
            "disc": round(disc, 4) if disc is not None else None,
            "ratio": round(ratio, 2) if ratio is not None else None,
            "share": round(share, 3) if share is not None else None,
            "side": side,
            "strength": round(min(100.0, strength), 1),
        })
    if not events:
        return out
    last = events[-1]
    score = 50.0
    if last["side"] == "buy":
        score = 50.0 + 0.5 * last["strength"]
    elif last["side"] == "sell":
        score = 50.0 - 0.5 * last["strength"]
    out["state"] = last["side"]
    out["score"] = round(max(0.0, min(100.0, score)), 1)
    out["label"] = {
        "buy": "Có khối thỏa thuận bất thường, giá cao hơn đóng cửa — nghiêng MUA",
        "sell": "Có khối thỏa thuận bất thường, giá thấp hơn đóng cửa — nghiêng BÁN",
        "flat": "Có khối thỏa thuận bất thường nhưng giá sát đóng cửa — chưa rõ chiều",
        "unknown": "Có khối thỏa thuận bất thường nhưng thiếu giá để suy ra chiều",
    }.get(last["side"], out["label"])
    out["events"] = events[-3:]
    return out


def _watch_pt_reason(pt: dict) -> str | None:
    """Câu giải thích ngắn cho điểm thỏa thuận, để hiện đầu danh sách lý do."""
    events = pt.get("events") or []
    if not events:
        return None
    e = events[-1]
    side = e.get("side")
    d = e.get("date") or ""
    day = f"{d[8:10]}/{d[5:7]}" if len(d) >= 10 else d
    bits = [f"{e['value'] / 1e9:.1f} tỷ"]
    if e.get("ratio") and e["ratio"] >= 1.2:
        bits.append(f"gấp {e['ratio']:.1f} lần bình thường")
    if e.get("share") is not None:
        bits.append(f"{e['share'] * 100:.0f}% giá trị khớp")
    if e.get("disc") is not None and side in ("buy", "sell"):
        word = "chiết khấu" if side == "sell" else "cao hơn đóng cửa"
        bits.append(f"giá {word} {abs(e['disc']) * 100:.1f}%")
    head = {
        "buy": "Thỏa thuận bất thường — nghiêng MUA",
        "sell": "Thỏa thuận bất thường — nghiêng BÁN",
        "flat": "Thỏa thuận bất thường, giá sát đóng cửa — chưa rõ chiều",
        "unknown": "Thỏa thuận bất thường — chưa rõ chiều",
    }.get(side or "", "Thỏa thuận bất thường")
    return f"{head} ({day}): " + ", ".join(bits)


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

    ha = item.get("ha_state")
    if ha == "green":
        streak = item.get("ha_streak") or 0
        score += 6 if streak >= 3 else 3
        reasons.insert(0, f"Heikin-Ashi xanh {streak} phiên liền — xu hướng đã lọc nhiễu")
    elif ha == "red":
        score -= 4
        reasons.insert(0, f"Heikin-Ashi đỏ {item.get('ha_streak') or 0} phiên liền — xu hướng còn yếu")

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

        # Tín hiệu quan trọng nhất: giao dịch thỏa thuận bất thường.
        with ThreadPoolExecutor(max_workers=12) as ex:
            pts = list(ex.map(_watch_pt, [it["symbol"] for it in raw]))
        for item, pt in zip(raw, pts):
            item["pt"] = pt
            item["pt_score"] = pt.get("score", 50.0)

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
            pt_score = item.get("pt_score") if item.get("pt_score") is not None else 50.0
            item["score"] = round(
                WATCH_PT_WEIGHT * pt_score + 0.30 * item["accum"] + 0.15 * value + 0.15 * fin, 1
            )
            pt_reason = _watch_pt_reason(item["pt"])
            if pt_reason:
                item["reasons"].insert(0, pt_reason)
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
                "pt": item["pt"],
                "pt_score": item["pt_score"],
                "value_score": item["value_score"],
                "iforest": item["iforest"],
                "cluster": item["cluster"],
                "score": item["score"],
                "deep": item["symbol"] in enrich,
                "reasons": item["reasons"][:4],
                "zone_action": item.get("zone_action"),
                "zone_label": item.get("zone_label"),
                "zone_state": item.get("zone_state"),
                "ha_state": item.get("ha_state"),
                "ha_streak": item.get("ha_streak"),
                "ha_since": item.get("ha_since"),
            })
        items = items[:WATCH_MAX]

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
                {"key": "high", "label": "Ưu tiên cao", "note": "Điểm từ 65: thỏa thuận nghiêng mua, dòng tiền, kỹ thuật, định giá và BCTC cùng ủng hộ."},
                {"key": "watch", "label": "Đáng theo dõi", "note": "Điểm 55-65: có vài tín hiệu tốt, cần thêm 1-2 tuần xác nhận."},
                {"key": "rest", "label": "Tham khảo", "note": "Điểm dưới 55: tín hiệu chưa rõ hoặc đã nóng."},
            ],
            "items": items,
            "method": (
                "Giá 250 phiên, dòng tiền khối ngoại/tự doanh 20 phiên và giao dịch thỏa thuận 60 phiên "
                "(CafeF) từ nguồn công khai. Điểm thỏa thuận (0-100, quan trọng nhất) tìm khối bất thường "
                "trong 10 phiên: giá trị gấp >= 3 lần trung vị, hoặc >= 40% giá trị khớp, hoặc >= 20 tỷ (khi đã gấp >= 1,5 lần trung vị); "
                "giá thỏa thuận thấp hơn đóng cửa >= 1% là nghiêng BÁN, cao hơn >= 1% là nghiêng MUA. "
                "Chỉ số khác được chuẩn hoá, bỏ chỉ số trùng (tương quan > 0.85), gom 4 cụm bằng k-means "
                "và chấm bất thường bằng Isolation Forest. 16 mã điểm cao nhất được thêm P/E, P/B "
                "và điểm BCTC. Heikin-Ashi (nến làm mượt) được tính trong điểm gom hàng: xanh từ 3 phiên "
                "liền được cộng điểm, đỏ liền bị trừ. Điểm cuối = 40% thỏa thuận bất thường + 30% tín hiệu gom hàng "
                "+ 15% định giá + 15% BCTC."
            ),
            "caveats": [
                "Giao dịch thỏa thuận không ghi bên mua hay bên bán. Chiều MUA/BÁN được suy ra từ giá thỏa thuận bình quân so với giá đóng cửa, nên có thể sai — nhất là khi giá sát đóng cửa.",
                "Khối thỏa thuận bất thường chỉ cho biết có sang tay lớn. Muốn chắc ai mua, ai bán thì phải xem công bố của cổ đông lớn hoặc nội bộ.",
                "Dòng tiền khối ngoại/tự doanh là số đã khớp trong 20 phiên gần nhất, không phải lệnh đang chờ.",
                "P/E, P/B lấy bản mới nhất của VNDirect, có thể chậm vài tuần so với giá hôm nay.",
                "K-means và Isolation Forest chỉ xếp nhóm theo số liệu quá khứ; nhóm đẹp không bảo đảm giá tăng.",
                "Danh sách để đọc tiếp, không phải khuyến nghị mua bán.",
            ],
        }

    value, meta = cached("watchlist_v5", ttl, fetch)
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
# Watchlist ETF: xu hướng VN-Index quyết định thời điểm, vĩ mô quyết định kiểu quỹ
# ==================================================================
ETF_STYLE = {
    "E1VFVN30": "large",
    "FUESSV30": "large",
    "FUEMAV30": "large",
    "FUEKIV30": "large",
    "FUEVFVND": "diamond",
    "FUEVN100": "broad",
    "FUEDCMID": "mid",
    "FUESSVFL": "financial",
    "FUEKIVFS": "financial",
}

ETF_STYLE_LABEL = {
    "large": "VN30 · vốn hoá lớn",
    "diamond": "VN Diamond",
    "broad": "VN100 · rổ rộng",
    "mid": "VNMIDCAP · vốn hoá vừa",
    "financial": "VNFINLEAD · tài chính",
}

# Điểm phù hợp của từng kiểu quỹ theo trạng thái vĩ mô (0-100).
ETF_STYLE_FIT = {
    "risk-on": {"mid": 92, "diamond": 86, "financial": 76, "broad": 72, "large": 62},
    "neutral": {"broad": 78, "diamond": 74, "large": 72, "financial": 64, "mid": 62},
    "risk-off": {"large": 86, "broad": 72, "diamond": 60, "financial": 56, "mid": 42},
}

ETF_WATCH_WEIGHTS = {"index": 0.45, "macro": 0.20, "rs": 0.20, "quality": 0.15}


def _etf_macro_view() -> dict:
    """Đọc vĩ mô đã công bố -> điểm thuận lợi cho cổ phiếu và kiểu quỹ nên ưu tiên."""
    try:
        data, _ = snapshot()
        by_id = {i["id"]: i for i in data.get("indicators", []) if i.get("id")}
    except Exception:
        by_id = {}
    try:
        sdata, _ = macro_series()
        series = (sdata or {}).get("series") or {}
    except Exception:
        series = {}

    def sv(key: str):
        row = by_id.get(key) or {}
        if row.get("value") is not None:
            return row.get("value"), row.get("period")
        rows_k = [r for r in (series.get(key) or []) if r.get("value") is not None]
        if rows_k:
            return rows_k[-1]["value"], rows_k[-1].get("period")
        return None, None

    rows = []

    # 1. Tăng trưởng kinh tế
    gdp, gdp_p = sv("nso_gdp_growth_quarter_yoy")
    if gdp is not None:
        if gdp >= 7:
            gs = 90.0
        elif gdp >= 6:
            gs = 75.0
        elif gdp >= 5:
            gs = 58.0
        elif gdp >= 4:
            gs = 42.0
        else:
            gs = 28.0
        rows.append({
            "key": "gdp", "label": "Tăng trưởng GDP",
            "value": f"{_vnum(gdp, 2)}% · {gdp_p or ''}",
            "status": "ok" if gdp >= 6 else "warn" if gdp >= 4.5 else "bad",
            "score": round(gs, 1),
            "note": "GDP so cùng kỳ. Tăng trưởng tốt đỡ lợi nhuận doanh nghiệp.",
        })

    # 2. Lạm phát so mục tiêu 4,5%
    cpi_avg, cpi_p = sv("nso_cpi_average_ytd")
    cpi_yoy, _ = sv("nso_cpi_month_yoy")
    base_cpi = cpi_avg if cpi_avg is not None else cpi_yoy
    if base_cpi is not None:
        if base_cpi < 3.5:
            cs = 85.0
        elif base_cpi < 4.0:
            cs = 72.0
        elif base_cpi <= 4.5:
            cs = 54.0
        else:
            cs = 30.0
        bits = []
        if cpi_avg is not None:
            bits.append(f"bình quân {_vnum(cpi_avg, 2)}% ({cpi_p or ''})")
        if cpi_yoy is not None:
            bits.append(f"tháng gần nhất {_vnum(cpi_yoy, 2)}%")
        rows.append({
            "key": "cpi", "label": "Lạm phát",
            "value": " · ".join(bits) or (f"{_vnum(base_cpi, 2)}%"),
            "status": "ok" if cs >= 70 else "warn" if cs >= 50 else "bad",
            "score": round(cs, 1),
            "note": "Mục tiêu cả năm 4,5%. Lạm phát thấp còn chỗ nới tiền, thuận cho cổ phiếu.",
        })

    # 3. Thanh khoản liên ngân hàng: chênh lãi vay qua đêm VND - USD
    vnd, _ = sv("sbv_interbank_vnd_overnight")
    usd, _ = sv("sbv_interbank_usd_overnight")
    spread = vnd - usd if (vnd is not None and usd is not None) else None
    if spread is not None:
        if spread <= 0:
            ls = 82.0
        elif spread <= 0.75:
            ls = 62.0
        elif spread <= 1.5:
            ls = 45.0
        else:
            ls = 28.0
        rows.append({
            "key": "liq", "label": "Thanh khoản tiền đồng",
            "value": f"qua đêm VND {_vnum(vnd, 2)}% · USD {_vnum(usd, 2)}% · chênh {_vnum(spread, 2)} điểm %",
            "status": "ok" if spread <= 0.75 else "warn" if spread <= 1.5 else "bad",
            "score": round(ls, 1),
            "note": "Chênh dương nghĩa là tiền đồng căng hơn tiền đô. Căng quá thì khó bơm thêm vốn vào chứng khoán.",
        })

    # 4. Tỷ giá trung tâm: thay đổi 3 tháng
    fx_rows = [r for r in (series.get("sbv_usd_central_rate") or []) if r.get("value")]
    fx_chg = None
    if len(fx_rows) > 63 and fx_rows[-64].get("value"):
        fx_chg = (fx_rows[-1]["value"] / fx_rows[-64]["value"] - 1) * 100
    if fx_chg is not None:
        abs_fx = abs(fx_chg)
        if abs_fx < 1:
            xs = 82.0
        elif abs_fx < 2.5:
            xs = 58.0
        else:
            xs = 30.0
        rows.append({
            "key": "fx", "label": "Tỷ giá trung tâm",
            "value": f"{_vnum(fx_rows[-1]['value'], 0)} đ/USD · 3 tháng {'tăng' if fx_chg > 0 else 'giảm'} {_vnum(abs_fx, 2)}%",
            "status": "ok" if xs >= 70 else "warn" if xs >= 50 else "bad",
            "score": round(xs, 1),
            "note": "Tỷ giá ổn định giúp khối ngoại bớt rút vốn và NHNN không phải siết tiền đồng.",
        })

    # 5. Cán cân thương mại: 3 tháng gần nhất
    tb_m = [r["value"] for r in (series.get("customs_trade_balance_month") or []) if r.get("value") is not None][-3:]
    if tb_m:
        if all(v > 0 for v in tb_m):
            ts = 78.0
        elif sum(tb_m) > 0:
            ts = 56.0
        else:
            ts = 38.0
        rows.append({
            "key": "trade", "label": "Cán cân thương mại",
            "value": "3 tháng (tỷ USD): " + " · ".join(("+" if v > 0 else "") + _vnum(v / 1e9, 1) for v in tb_m),
            "status": "ok" if ts >= 70 else "warn" if ts >= 50 else "bad",
            "score": round(ts, 1),
            "note": "Thặng dư thương mại đưa ngoại tệ về, giảm áp lực tỷ giá.",
        })

    weight_of = {"gdp": 0.20, "cpi": 0.25, "liq": 0.20, "fx": 0.20, "trade": 0.15}
    wsum = sum(weight_of[r["key"]] for r in rows)
    score = round(sum(r["score"] * weight_of[r["key"]] for r in rows) / wsum, 1) if wsum else None

    if score is None:
        regime, regime_label = "neutral", "Trung tính"
    elif score >= 62:
        regime, regime_label = "risk-on", "Thuận lợi"
    elif score >= 45:
        regime, regime_label = "neutral", "Trung tính"
    else:
        regime, regime_label = "risk-off", "Thận trọng"

    fit = ETF_STYLE_FIT[regime]
    favored = sorted(fit, key=lambda k: fit[k], reverse=True)
    favored_label = " và ".join(ETF_STYLE_LABEL[k] for k in favored[:2])
    note = (
        f"Điểm vĩ mô {_vnum(score, 0)}/100 — {regime_label.lower()}. "
        f"Kiểu quỹ hợp nhất: {favored_label}."
        if score is not None
        else "Chưa đủ số vĩ mô để chấm; giữ trạng thái trung tính."
    )
    return {
        "score": score,
        "regime": regime,
        "regime_label": regime_label,
        "favored": favored,
        "favored_label": favored_label,
        "rows": rows,
        "note": note,
    }


def _etf_index_view(rows: list[dict]) -> dict:
    """Đọc xu hướng VN-Index: trên/dưới MA50, MA200 + RSI."""
    m = metrics(rows, True) or {}
    close, ma50, ma200, rsi = m.get("close"), m.get("ma50"), m.get("ma200"), m.get("rsi14")
    reasons: list[str] = []
    if close is None or not ma200:
        state, state_label, score = "unknown", "Chưa đủ dữ liệu", 50.0
        reasons.append("Chưa đủ dữ liệu VN-Index để đọc xu hướng.")
    else:
        above = close > ma200
        stack = bool(ma50 and ma50 > ma200)
        if above and stack:
            state, state_label, score = "uptrend", "Xu hướng tăng", 78.0
            reasons.append("VN-Index trên MA200 và MA50 trên MA200 — xu hướng tăng.")
        elif above:
            state, state_label, score = "recovering", "Trên MA200, chờ xác nhận", 60.0
            reasons.append("VN-Index trên MA200 nhưng MA50 còn dưới MA200 — cần thêm xác nhận.")
        elif stack:
            state, state_label, score = "correcting", "Điều chỉnh", 42.0
            reasons.append("VN-Index dưới MA200 dù MA50 còn trên — đang điều chỉnh.")
        else:
            state, state_label, score = "downtrend", "Xu hướng giảm", 25.0
            reasons.append("VN-Index dưới MA200 và MA50 dưới MA200 — xu hướng giảm.")
        if rsi is not None and rsi > 75:
            score -= 8
            reasons.append(f"RSI {rsi:.0f} — đã nóng, dễ có nhịp chỉnh.")
        elif rsi is not None and rsi < 30:
            score += 4
            reasons.append(f"RSI {rsi:.0f} — đã về vùng quá bán.")
        score = round(max(0.0, min(100.0, score)), 1)
    return {
        "symbol": "VNINDEX",
        "as_of": rows[-1]["date"] if rows else None,
        "close": close,
        "chg1d": m.get("chg1d"),
        "ret1m": m.get("ret1m"),
        "ret3m": m.get("ret3m"),
        "ytd": m.get("ytd"),
        "ma50": ma50,
        "ma200": ma200,
        "rsi14": rsi,
        "dist_ma200": round((close / ma200 - 1) * 100, 2) if (close and ma200) else None,
        "state": state,
        "state_label": state_label,
        "score": score,
        "reasons": reasons,
    }


def etf_watchlist(ttl: int = 1800):
    """Watchlist ETF: VN-Index quyết định thời điểm, vĩ mô quyết định kiểu quỹ."""

    def fetch():
        try:
            idx_rows, _ = bars("VNINDEX", 400, True, ttl=PRICE_TTL)
        except HttpError:
            idx_rows = []
        if len(idx_rows) < 30:
            raise HttpError("Không lấy được dữ liệu VN-Index cho watchlist ETF")
        index = _etf_index_view(idx_rows)
        macro = _etf_macro_view()

        try:
            rank, _ = etf_ranking(ttl)
            ranked = {it["symbol"]: it for it in rank.get("etfs") or []}
        except Exception:
            ranked = {}

        idx_ret1m, idx_ret3m = index.get("ret1m"), index.get("ret3m")
        items = []
        for etf in ETFS:
            sym = etf["symbol"]
            if sym in ETF_CLOSED:
                continue
            r = ranked.get(sym)
            if not r:
                continue
            style = ETF_STYLE.get(sym, "broad")
            fit = ETF_STYLE_FIT.get(macro["regime"], ETF_STYLE_FIT["neutral"]).get(style, 60)
            style_label = ETF_STYLE_LABEL.get(style, style)

            ex1 = (r["ret1m"] - idx_ret1m) if (r.get("ret1m") is not None and idx_ret1m is not None) else None
            ex3 = (r["ret3m"] - idx_ret3m) if (r.get("ret3m") is not None and idx_ret3m is not None) else None
            excess = None
            if ex3 is not None and ex1 is not None:
                excess = round(0.65 * ex3 + 0.35 * ex1, 2)
            elif ex3 is not None:
                excess = round(ex3, 2)
            elif ex1 is not None:
                excess = round(ex1, 2)
            if excess is None:
                rs_score = 50.0
            elif excess >= 5:
                rs_score = 90.0
            elif excess >= 2:
                rs_score = 75.0
            elif excess >= 0:
                rs_score = 60.0
            elif excess >= -2:
                rs_score = 45.0
            else:
                rs_score = 30.0

            quality_score = r.get("score")
            q = r.get("quality") or {}
            score = (
                ETF_WATCH_WEIGHTS["index"] * index["score"]
                + ETF_WATCH_WEIGHTS["macro"] * fit
                + ETF_WATCH_WEIGHTS["rs"] * rs_score
                + ETF_WATCH_WEIGHTS["quality"] * (quality_score if quality_score is not None else 50.0)
            )
            # Thời điểm thị trường chặn tín hiệu: xu hướng giảm thì không nâng lên mức mua.
            if index["state"] == "downtrend":
                score = min(score, 47.0)
            elif index["state"] == "correcting":
                score = min(score, 60.0)
            score = round(max(0.0, min(100.0, score)), 1)

            if score >= 68:
                signal_key, signal = "mua", "Mua"
            elif score >= 56:
                signal_key, signal = "mua-dan", "Mua dần"
            elif score >= 44:
                signal_key, signal = "cho", "Chờ"
            else:
                signal_key, signal = "giam", "Giảm tỷ trọng"

            reasons = list(index["reasons"][:1])
            if macro["score"] is not None:
                if fit >= 80:
                    fit_txt = "hợp giai đoạn này"
                elif fit >= 60:
                    fit_txt = "ở mức khá"
                else:
                    fit_txt = "kém hợp giai đoạn này"
                reasons.append(
                    f"Vĩ mô {macro['regime_label'].lower()} ({macro['score']:.0f}/100) — {style_label} {fit_txt} ({fit}/100)."
                )
            if excess is not None:
                if excess >= 0:
                    reasons.append(f"Mạnh hơn VN-Index: +{excess:.1f} điểm % (3 tháng và 1 tháng trộn lại).")
                else:
                    reasons.append(f"Yếu hơn VN-Index: {excess:.1f} điểm % (3 tháng và 1 tháng trộn lại).")
            if q.get("te") is not None:
                cost_txt = f"; phí {q['cost']:.2f}%/năm" if q.get("cost") is not None else ""
                qtxt = f"{quality_score:.0f}/100" if quality_score is not None else "–"
                reasons.append(f"Sai số bám chỉ số {q['te']:.2f}%/năm{cost_txt}; điểm chất lượng quỹ {qtxt}.")
            items.append({
                "symbol": sym,
                "name": etf["name"],
                "style": style,
                "style_label": style_label,
                "bench": r.get("bench") or etf.get("bench"),
                "close": r.get("close"),
                "chg1d": r.get("chg1d"),
                "ret1m": r.get("ret1m"),
                "ret3m": r.get("ret3m"),
                "ytd": r.get("ytd"),
                "excess": excess,
                "excess1m": round(ex1, 2) if ex1 is not None else None,
                "fit": fit,
                "quality_score": quality_score,
                "te": q.get("te"),
                "td": q.get("td"),
                "cost": q.get("cost"),
                "val20": r.get("val20"),
                "score": score,
                "signal_key": signal_key,
                "signal": signal,
                "reasons": reasons[:4],
            })
        if not items:
            raise HttpError("Không lấy được dữ liệu ETF cho watchlist")
        items.sort(key=lambda x: x["score"], reverse=True)
        for rank_i, it in enumerate(items, 1):
            it["rank"] = rank_i

        w = ETF_WATCH_WEIGHTS
        return {
            "as_of": index.get("as_of"),
            "index": index,
            "macro": macro,
            "items": items,
            "weights": {k: int(round(v * 100)) for k, v in w.items()},
            "signals": [
                {"key": "mua", "label": "Mua", "note": "Điểm từ 68: xu hướng VN-Index ủng hộ, vĩ mô hợp kiểu quỹ, quỹ mạnh hơn chỉ số."},
                {"key": "mua-dan", "label": "Mua dần", "note": "Điểm 56–68: giải ngân từng phần, chờ thêm xác nhận."},
                {"key": "cho", "label": "Chờ", "note": "Điểm 44–56: chưa vào mới; đang giữ thì giữ nguyên."},
                {"key": "giam", "label": "Giảm tỷ trọng", "note": "Điểm dưới 44: tín hiệu xấu, cân nhắc bán bớt."},
            ],
            "method": (
                "Hai lớp. (1) VN-Index quyết định thời điểm: so giá đóng cửa với MA50 và MA200, chỉnh nhẹ theo RSI. "
                "(2) Vĩ mô quyết định kiểu quỹ: GDP, lạm phát, thanh khoản liên ngân hàng, tỷ giá, cán cân thương mại, "
                "ra trạng thái thuận lợi / trung tính / thận trọng và kiểu quỹ hợp nhất. "
                f"Điểm = {int(round(w['index'] * 100))}% thời điểm VN-Index + {int(round(w['macro'] * 100))}% độ hợp vĩ mô "
                f"+ {int(round(w['rs'] * 100))}% sức mạnh so VN-Index + {int(round(w['quality'] * 100))}% chất lượng quỹ. "
                "Khi VN-Index dưới MA200, điểm bị chặn trên để không phát tín hiệu mua."
            ),
            "caveats": [
                "Tín hiệu là gợi ý theo quy tắc cố định từ số đã công bố, không phải khuyến nghị mua bán.",
                "Vĩ mô công bố chậm 1–2 tháng so với thực tế; GDP quý chỉ ra mỗi quý.",
                "Chưa có lãi suất điều hành và tăng trưởng tín dụng bằng nguồn mở; thanh khoản dùng lãi vay qua đêm liên ngân hàng làm đại diện.",
                "Kiểu quỹ (VN30, VN Diamond, VNMIDCAP…) xếp tay theo chỉ số quỹ theo dõi, không phải danh mục thật từng phiên.",
                "Quỹ đóng (FUCTVGF) không có trong watchlist ETF vì không phải ETF hoán đổi danh mục.",
            ],
            "generatedAt": datetime.now(VN_TZ).isoformat(timespec="seconds"),
        }

    value, meta = cached("etf_watch_v1", ttl, fetch)
    return value, meta


# ==== EMBED-STATIC START ==== (tools_embed_static.py sinh ra, đừng sửa tay)
_EMBED_STATIC_B64 = {
    "index.html": (
        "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"
    ),
    "styles.css": (
        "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"
        "pM+wukLwXLVcuKwTT1FT/uTjyf8CiVslQBClAAA="
    ),
    "app.js": (
        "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"
        "Fbk0R+OUYwpGQ3Kt27WD9gCjKcNVMLhdy0ejMcrGXGt0dcRz+4hf8iKNBfdbHh+lqaa8LHbEGzmPCTJx2k+7eg9alt7Jy044"
        "BR7Lco4ZfMz6PIq4gHKTxOEAg/MvQvMiGX5ZO2vt6rSOn9MqJyfPwwnF4bZ/U4VzU7lnk2Zs13NtwsmFCf11Z803xjsPnrx7"
        "f/fBh4/oiTEfowiZAg93EEsUcf9HpzkmUnwTlShEE9MFeg6WjeRXXOvdJ08+/L6pEaM06ZowPpNdA8ZpKnt0PIJDtfrJQUfv"
        "YnAkepou+s5gAmC/JqR1zB98ZMh3/4nBC00DtB8ouruHu3olPRyKEpASOb30hdB6lzjKwzUeG9hDDoa91nNjFUzJq3pemLmx"
        "lFXZcJx0ZsofcEoS9QNJ1FYluAPM4jylTKSc4IzARQ4RQZxtm+PpYN6z5OmmCDw1CrXc1lAmeua4Um/upCUnVCinlccZF2v0"
        "t1g5QOKc20pToJaB6yCvfOTX426GMkSYtKXSF9mdxUHx+JCTFkUCM881msEN/KjuHs5qBUK79+UXnw3lZmTTA4zhTvSbA1Sr"
        "cvyuqAjzmXWKz5FpxXOknXR7qTdAvLOIsOxZqfuo7NZEzP2yXrhP6Bp7znEsuKl4sPEriA2IppZX3ura2IEf+z4fL5nSGIoq"
        "mr0YiaF8NJRVfRTiuIws6lr007rCW6M6wjscOecYy/6h55C+mWmZyY4CugE/p8gFHbPFer39p0+GV/rnX8yiCcbVbZJenA1j"
        "2CAEU178lAwdPoVaEtgXAq0CxLWhjSuaZAz/x78FDmCo8Wr+Jbeu/1syF7jh/lLC/fYoJBeU+t8ZQTYh+b6FFfxV3peMiF+Q"
        "EWwxhkzHWD1f/fDnZHiPRvd/qYD9IzOGr374C2OW0Ea752fzJI6Q4naAqx0DF6LQdCjKDAfpaJOTKQchttYMla9yHLpkgKKq"
        "iKN3yMwB2LM7ZKdwm0qzK8A8WqDQrcm2O7oPbqz5i4cRlUfVgMbGfeEpwHAkZJDiuscWidgoJ60rclVpIb6l6AGLStfYokt7"
        "mrBo7avo9SddV/nKGs5HmmCxz4NSchIx0mEUzZ2AylF1Z9q3RqE2qsBiFxwyHiaWTCopqsBN+qt4nTTs68lKvlVyhZnuWtcY"
        "k+JANywNbtrRIDeBe64hQT4LtxhX3SgGJuQPchdJlFb6pOtjd7BsxtL7bCarqnPwvclINlmhRRX81q/ZggbN1MU9GAzvxGmO"
        "cAMUJOLuAwnnzbSIDY+EmYG88YQjhjJLgxfY3QfKi6ZDh6xP1nnH6aLmbOugMNKZiMPXnzOIuQDmXSmwUEiSUwxnAv+lK4sv"
        "UBsK5X5ylL6HCWuyavqAFxsL1QoVZcuLVO/MAa+rx5+4c8DXMjPIA5LPslUdkzX9vixMg6w8Y01RR525xAF5j8dK5gao1Vhz"
        "KRgelPrfGaA66+1/j6wHx1ZCAQvO1Vc//9i7BW96gl4hmszIEC1nHBEZGVqgscVdiMmRQI6cFS+u2A7uKhQROycRk63e6ncl"
        "/dngbDZtpTNUoFj67F6q5sztWVbMpYM7JZhTsxIoWHWubwdOeSl21XqMKS4hAgidpgmGgK3hvzVCZ7JZVUX/gHpk6zOomc+g"
        "quRJmkxHOYqOTcMKmPnvZC2/+HxBtoqfSbQaOlBti8P1eNv8/JcLH6vKGdkdrIcZ0sxlO9WWLAEzulVYD9SophO1Huqv0vWY"
        "ueuh4whjMTVti6Ganpk1YXiIdCq5j9y7v3tfDXPWuFjntXYC4Xtgi6ueMEcBG7LiRZBnG2hFUIznnlg5WLDpCMhgftaUkOn8"
        "WiiW+I0hvYrFwNMPLwzNwxerGsmnn7lB2DB/iPIWkCpQ2GaL2SDJkrNRb+COvBO9EZVgKN194IKWhV4j1Q8UHFbWTWvFqVDb"
        "rjgP8gUHIj8vMgdCXrC0RWneCNFp8YtVzCpC8fBptKCcVg8YFpr3o40utgw8jkJstpFzBCSWzo2ABEJswLuJVhHz24bjzcYR"
        "XzzwHineXvwI0YRnBHXiO+DvCnJP+xKo5M5nYdacl2xPkQWHKbdc0vHYPJ2NOsf1mWHBF8MmydW8OCKiLbNfBkj3K18GkKHk"
        "ZYCfGoHHACQHHwM2n216DX1tjwboQj8ZDQa7o/eyvEJmOMUyltCQP3IdyJbTDzLHG3XmGCTINeKsvwEDbfN4UNoL+wYrrO2/"
        "0YhphVjMh43ZvQNOtJ/m9bq1dPS4MF1u0JLjOwj4trzWuBPzxwf5bERC5udRO+0nJxnZ6kyHo9GsX2tG7cEIDW9qFMWgpuxQ"
        "17VMAY4vh9f1p/KAZe57Pfnxe3cfPDm4/+Gj90jaW4N3/Cc1Zc7ZjGon8LhPMEGZp8gNjKAJbJAiLgP0oK3dNPo4I0x+8u5H"
        "B+/cf+/g0Ye772IrMDKYoNFGHw7pTYra7WF4JTKGDjuvkO/Cs/n5J6Rw+PVNQfciO5kuigNUPCoVyTchRRQU6o7w56w/Nx4i"
        "hJDIkZEQgGtc3QscLbz4UTTyY4nmGegJMZ2l/cEn0efDtTrUS6gv38FauQPkOqFpaaB2K8KxqXybjdBRIMEVH8MoexuTUc1z"
        "NysUYYI2HSExzPtY2sEl41NwHw72tH46ScYPus1I7Kib0Sh/DAfHfiVjFuatObPxEaAvBHzBahpC9DK0CT87DLPJFp/k2y3L"
        "TmMa5KWQ9sCzjxhU6WA5h8qs1pQlhgUOyuGcqGOVRLwdpqIW+fRIuOumIU0ULc6pBtvgXBlAVhicd2j8bWXdzgtUb9vXg0WT"
        "V9EZB1yP702goXinfozuYWSDtoroeDqiyTx/L8kmmvbD4DqpS/U9qLvaEeRn04gibp0QaR+8jmu9fFl2Edbg/qXvjdvq5lDX"
        "qoCqUx919kYImM5xalD9hPGZbpLvArkmZFMWnJjrqxJAz7A06oWPaKTt809GCPs6imbnv8yU6pU9yok+Iqsj734e0/KrH/49"
        "Fv4HHV1uSBzNVuurH/7kagvL/WrhSxdpHEExTE1oJLWLuiFz6RaUcQFNHFoakZ3xFdIr5Qh6/b0nD+6PhuNRDi2oXltHRZbp"
        "Na3rKS54ZC/y7ah7y1/Gbqkqbc01UNZ6NOz1rfVWzCWjvEfAMySDwcLiLUK7ho5HmdpNRnmRw1P01WKltnaCspDiS4dwSNtO"
        "wSCOJ1lHh2RHP0gKiMbJBxSfdtnAdxQ+X5XLZxdFogcLFMhoV0Dt+/QaTGzWvTjgpLtOfDbgwv50HA3O/0DCf2VFqE5JLClo"
        "FDIy+PDoKeYYsByWkwH47xH0SjNXe90Yk+DdlnfSfcduyXLQR+QlDcc4AU73FF3K9FzKDwys2orfvGYK9jNdMDmDgv2s1y8r"
        "uRm3rlpuNKOpQYkKokK+eaMZ1esn0QZ0D0046/2MfuMYNhsS5LXBEi/t5kdelWTW4bpYFg3shkUDL95h6DQcj45VbODa6Oio"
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
    vn_rows: list[dict] = []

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
        m["ha"] = ha_trend(rows)
        if item["symbol"] == "VNINDEX":
            vn_rows.extend(rows)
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
    ha_index = None
    if vn_rows:
        mm = metrics(vn_rows, True) or {}
        ha_index = {
            **ha_trend(vn_rows), "symbol": "VNINDEX",
            "candles": heikin_ashi(vn_rows[-132:]), "raw": series(vn_rows[-132:]),
            "bars": len(vn_rows),
            "ma200": mm.get("ma200"), "ret3m": mm.get("ret3m"), "close_raw": mm.get("close"),
        }
    return {
        "indices": [i for i in indices if i],
        "market": market_snap,
        "marketMeta": market_meta,
        "ha": ha_index,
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
        "ha": ha_trend(rows),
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
    try:
        mv = market_view()
    except Exception:
        mv = None
    try:
        bn = benner_analysis()
    except Exception:
        bn = None
    return {**data, "fx": {"data": fx, "meta": fx_meta}, "forecast": forecast,
            "charts": charts, "market_view": mv, "benner": bn, "meta": meta}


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
    quality = None
    try:
        qdata = data if type == "QUY" else statements(symbol, "QUY")[0]
        quality = financial_quality(qdata)
    except HttpError:
        quality = None
    return {
        "symbol": symbol,
        "anomalies": financial_anomalies(data),
        "quality": quality,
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
    rule: str = Query("breakout20", pattern="^(breakout20|rsi30|cross|va|ha)$"),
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


@app.get("/api/backtest-basket")
def api_backtest_basket(
    rule: str = Query("breakout20", pattern="^(breakout20|rsi30|cross|va|ha)$"),
    days: int = Query(1500, ge=400, le=3000),
    symbols: str | None = Query(None, max_length=400),
):
    """Chạy một luật trên cả giỏ mã (mặc định VN30) để xem lợi thế có lặp lại không."""
    syms = [x.strip().upper() for x in (symbols or "").split(",") if x.strip()]
    syms = [x for x in syms if x in _UNIVERSE and x not in ETF_SYMBOLS and not _is_index(x)]
    if symbols and not syms:
        raise HTTPException(status_code=400, detail="Không có mã hợp lệ")
    try:
        data, meta = backtest_basket(rule, days, syms or None)
    except HttpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {**data, "meta": meta}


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


@app.get("/api/etf-watch")
def api_etf_watch():
    """Watchlist ETF: tín hiệu theo xu hướng VN-Index và trạng thái vĩ mô."""
    try:
        data, meta = etf_watchlist()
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


# ==================================================================
# Chu kỳ Benner + đọc chính sách qua giá thị trường
# ==================================================================
"""Benner: bản gốc là quy luật giá hàng hóa (sắt) năm 1875, sau này vẽ thành 3 hàng năm:
panic (cách 16-18-20 năm), đỉnh/bán (8-9-10 năm), đáy/mua (7-11-9 năm).
Phần dưới tự đo trên dữ liệu thật: VN-Index từ 2000, S&P 500 từ 2000 (và từ 1928 theo
tháng), tìm độ lệch năm hợp nhất với Việt Nam, và đo độ trễ Mỹ -> Việt Nam.
"""

BENNER_TTL = 6 * 3600
BENNER_STATS_TTL = 24 * 3600
YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC"


def benner_sets() -> tuple[set[int], set[int], set[int]]:
    """(panic, good, hard) theo thẻ Benner kéo dài từ các năm gốc."""
    panic: set[int] = set()
    for start in (1819, 1837, 1857):
        y = start
        while y <= 2060:
            panic.add(y)
            y += 54
    good: set[int] = set()
    y, seq_g = 1926, (9, 10, 8)
    for i in range(25):
        good.add(y)
        y += seq_g[i % 3]
    hard: set[int] = set()
    y, seq_h = 2005, (7, 11, 9)
    for i in range(25):
        hard.add(y)
        y += seq_h[i % 3]
    y = 2005
    for i in range(1, 25):
        y -= seq_h[(-i) % 3]
        hard.add(y)
    return panic, good, hard


def _yahoo_sp500(interval: str, start_year: int, ttl: int) -> list[dict]:
    """S&P 500 từ Yahoo Finance (ngày hoặc tháng), cache sqlite."""

    def fetch():
        p1 = int(datetime(start_year, 1, 1, tzinfo=timezone.utc).timestamp())
        p2 = int(time.time())
        r = requests.get(
            YAHOO_CHART,
            params={"period1": p1, "period2": p2, "interval": interval},
            headers={"User-Agent": UA},
            timeout=30,
        )
        if r.status_code != 200:
            raise HttpError(f"Yahoo trả HTTP {r.status_code}")
        res = ((r.json().get("chart") or {}).get("result") or [None])[0] or {}
        ts = res.get("timestamp") or []
        cl = ((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
        out = []
        for t, c in zip(ts, cl):
            if c is None:
                continue
            out.append({"date": _date(t), "c": round(float(c), 2)})
        out.sort(key=lambda x: x["date"])
        return out

    return cached(f"sp500_{interval}_{start_year}", ttl, fetch)[0]


def _annual_returns(rows: list[dict]) -> dict[int, float]:
    first, last = {}, {}
    for r in rows:
        try:
            y = int(str(r["date"])[:4])
        except (ValueError, TypeError):
            continue
        first.setdefault(y, r["c"])
        last[y] = r["c"]
    return {y: (last[y] / first[y] - 1) * 100 for y in sorted(last) if first.get(y)}


def _corr(a: list[float], b: list[float]) -> float | None:
    n = min(len(a), len(b))
    if n < 10:
        return None
    a, b = a[:n], b[:n]
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a) ** 0.5
    vb = sum((y - mb) ** 2 for y in b) ** 0.5
    if not va or not vb:
        return None
    return round(sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (va * vb), 3)


def _monthly_returns(rows: list[dict]) -> dict[str, float]:
    first, last = {}, {}
    for r in rows:
        key = str(r["date"])[:7]
        first.setdefault(key, r["c"])
        last[key] = r["c"]
    keys = sorted(last)
    return {keys[i]: last[keys[i]] / last[keys[i - 1]] - 1
            for i in range(1, len(keys)) if last.get(keys[i - 1])}


def _group_stats(annual: dict[int, float], years: set[int], shift: int = 0) -> dict:
    vals = [v for y, v in annual.items() if y in {x + shift for x in years}]
    if not vals:
        return {"n": 0, "mean": None, "median": None}
    return {"n": len(vals), "mean": round(statistics.mean(vals), 1),
            "median": round(statistics.median(vals), 1)}


def benner_analysis(ttl: int = BENNER_TTL) -> dict:
    """Đo Benner trên dữ liệu thật: lệch năm hợp VN nhất + độ trễ S&P 500 -> VN-Index."""

    def fetch():
        panic, good, hard = benner_sets()
        vn_rows, _ = bars("VNINDEX", 10000, True, ttl=ttl)
        sp_daily = _yahoo_sp500("1d", 2000, ttl)
        sp_month = _yahoo_sp500("1mo", 1928, BENNER_STATS_TTL)

        # 1) Lợi suất năm. Bỏ 2000 của VN vì dữ liệu chỉ có từ tháng 7.
        vn_year = {y: v for y, v in _annual_returns(vn_rows).items() if y >= 2001}
        sp_year = _annual_returns(sp_daily)
        sp_long = {y: v for y, v in _annual_returns(sp_month).items() if y >= 1928}

        # 2) Quét độ lệch năm: Benner lệch bao nhiêu năm thì hợp VN nhất.
        shifts = []
        for sh in range(-3, 4):
            g = _group_stats(vn_year, good, sh)
            h = _group_stats(vn_year, hard, sh)
            p = _group_stats(vn_year, panic, sh)
            spread = (g["mean"] - h["mean"]) if (g["mean"] is not None and h["mean"] is not None) else None
            shifts.append({"shift": sh, "good": g, "hard": h, "panic": p,
                           "spread": round(spread, 1) if spread is not None else None})
        eligible = [s for s in shifts if s["spread"] is not None
                    and s["good"]["n"] >= 2 and s["hard"]["n"] >= 2]
        best = max(eligible, key=lambda s: s["spread"]) if eligible else None
        best_shift = best["shift"] if best else 0

        # 3) Độ trễ Mỹ -> Việt Nam: lợi suất ngày / tháng / năm.
        vn_close = {r["date"]: r["c"] for r in vn_rows if r.get("c")}
        sp_close = {r["date"]: r["c"] for r in sp_daily if r.get("c")}
        sp_dates = sorted(sp_close)
        sp_before, j = {}, -1
        for d in sorted(vn_close):
            while j + 1 < len(sp_dates) and sp_dates[j + 1] < d:
                j += 1
            if j >= 0:
                sp_before[d] = sp_close[sp_dates[j]]
        both = sorted(set(vn_close) & set(sp_before))
        vn_ret = {both[i]: vn_close[both[i]] / vn_close[both[i - 1]] - 1
                  for i in range(1, len(both)) if vn_close.get(both[i - 1])}
        sp_ret = {both[i]: sp_before[both[i]] / sp_before[both[i - 1]] - 1
                  for i in range(1, len(both)) if sp_before.get(both[i - 1])}
        days = [d for d in both[1:] if d in vn_ret and d in sp_ret]
        daily = []
        for lag in range(0, 4):
            a = [vn_ret[days[i]] for i in range(lag, len(days))]
            b = [sp_ret[days[i - lag]] for i in range(lag, len(days))]
            daily.append({"lag": lag, "corr": _corr(a, b), "n": len(a)})
        vm, sm = _monthly_returns(vn_rows), _monthly_returns(sp_daily)
        common = sorted(set(vm) & set(sm))
        monthly = []
        for lag in range(0, 4):
            a = [vm[common[i]] for i in range(lag, len(common))]
            b = [sm[common[i - lag]] for i in range(lag, len(common))]
            monthly.append({"lag": lag, "corr": _corr(a, b), "n": len(a)})
        ys = [y for y in range(2001, max(vn_year) + 1)
              if y in vn_year and y in sp_year and (y - 1) in sp_year]
        annual = {
            "same": _corr([vn_year[y] for y in ys], [sp_year[y] for y in ys]),
            "prev": _corr([vn_year[y] for y in ys], [sp_year[y - 1] for y in ys]),
            "n": len(ys),
        }

        # 4) Thẻ Benner gốc trên S&P 500 dài (1928-nay) để xem có đúng ở Mỹ không.
        other = [v for y, v in sp_long.items() if y not in (panic | good | hard)]
        us_long = {
            "from": min(sp_long) if sp_long else None,
            "to": max(sp_long) if sp_long else None,
            "panic": _group_stats(sp_long, panic),
            "good": _group_stats(sp_long, good),
            "hard": _group_stats(sp_long, hard),
            "other": {"n": len(other),
                      "mean": round(statistics.mean(other), 1) if other else None,
                      "median": round(statistics.median(other), 1) if other else None},
        }

        # 5) Các đợt giảm sâu > 20% của VN-Index (chu kỳ thật không đều).
        ks = sorted(vn_close)
        bears = []
        if ks:
            peak, pk_date, in_dd, trough = vn_close[ks[0]], ks[0], False, None
            for d in ks:
                c = vn_close[d]
                if c > peak:
                    if in_dd and trough:
                        bears.append({"peak": pk_date, "trough": trough[0],
                                      "drop_pct": round((trough[1] / peak - 1) * 100, 1)})
                    peak, pk_date, in_dd = c, d, False
                elif c < peak * 0.8:
                    if not in_dd:
                        in_dd, trough = True, (d, c)
                    elif c < trough[1]:
                        trough = (d, c)
            if in_dd and trough:
                bears.append({"peak": pk_date, "trough": trough[0],
                              "drop_pct": round((trough[1] / peak - 1) * 100, 1)})

        # 6) Năm Benner cho biểu đồ: thẻ gốc và đã lệch cho VN.
        def year_marks(sets: dict[str, set[int]], shift: int = 0, lo: int = 1995, hi: int = 2045):
            out = []
            for kind, s in sets.items():
                for y in sorted(s):
                    yy = y + shift
                    if lo <= yy <= hi:
                        out.append({"year": yy, "kind": kind, "card_year": y})
            out.sort(key=lambda x: (x["year"], x["kind"]))
            return out

        kinds = {"panic": panic, "good": good, "hard": hard}
        return {
            "vn_annual": [{"year": y, "ret": round(v, 1)} for y, v in sorted(vn_year.items())],
            "sp_annual": [{"year": y, "ret": round(v, 1)} for y, v in sorted(sp_year.items())],
            "card_marks": year_marks(kinds, 0),
            "vn_marks": year_marks(kinds, best_shift),
            "shifts": shifts,
            "best": {"shift": best_shift,
                     **{k: (best or {}).get(k) for k in ("good", "hard", "panic", "spread")}},
            "lead_lag": {"daily": daily, "monthly": monthly, "annual": annual},
            "us_long": us_long,
            "vn_bears": bears,
            "vn_range": [min(vn_year) if vn_year else None, max(vn_year) if vn_year else None],
            "kinds": {"panic": "Năm panic", "good": "Năm đỉnh — bán", "hard": "Năm đáy — mua"},
            "methods": [
                "Thẻ Benner gốc: panic cách 16-18-20 năm, đỉnh/bán cách 8-9-10 năm, đáy/mua cách 7-11-9 năm. "
                "Các năm sau 1875 là kéo dài cơ học, không phải dự báo có cơ chế.",
                "Độ lệch VN chọn bằng cách thử lệch -3..+3 năm trên lợi suất năm VN-Index 2001-nay, "
                "lấy lệch làm 'năm tốt' cao hơn 'năm xấu' nhiều nhất. Đây là khớp quá khứ, mẫu rất nhỏ.",
                "Độ trễ Mỹ -> Việt Nam đo bằng tương quan lợi suất ngày / tháng / năm giữa S&P 500 và VN-Index. "
                "Lợi suất ngày lấy phiên Mỹ đóng trước phiên Việt Nam.",
            ],
            "caveats": [
                "Mỗi nhóm chỉ có 3 năm trong 26 năm VN-Index. Chênh lệch lớn có thể do vài năm đặc biệt "
                "(2006, 2015, 2025) chứ không phải quy luật.",
                "Benner là quy luật giá hàng hóa từ 1875, không phải công cụ dự báo chứng khoán. Trên S&P 500 "
                f"{us_long['from']}-{us_long['to']}, năm 'đỉnh/bán' không cao hơn năm thường còn năm 'panic' lại tăng trung bình khá.",
                "Không dùng chu kỳ Benner để mua bán một mình; chỉ xem như bối cảnh năm.",
            ],
        }

    return cached("benner_analysis_v1", ttl, fetch)[0]


MARKET_VIEW_TTL = 1800


def market_view(ttl: int = MARKET_VIEW_TTL) -> dict:
    """Đọc chính sách qua giá đang khớp — không dùng GDP, CPI hay số công bố."""

    def fetch():
        gauges, readings = [], []
        score = 50.0

        # 1) VN-Index
        vn_rows, _ = bars("VNINDEX", 800, True)
        vm = metrics(vn_rows, True) or {}
        close, ma200, r3, hi52 = vm.get("close"), vm.get("ma200"), vm.get("ret3m"), vm.get("high52")
        if close and ma200:
            dist = (close / ma200 - 1) * 100
            dd = (close / hi52 - 1) * 100 if hi52 else None
            if close > ma200 and (r3 or 0) > 0:
                st, score = "ok", score + 15
            elif close > ma200:
                st, score = "warn", score + 5
            elif (r3 or 0) > 0:
                st, score = "warn", score - 5
            else:
                st, score = "bad", score - 15
            note = (f"{'Trên' if dist >= 0 else 'Dưới'} MA200 {_vnum(abs(dist), 1)}% · "
                    f"3 tháng {_vnum(r3 or 0, 1)}%" +
                    (f" · cách đỉnh 52 tuần {_vnum(abs(dd), 1)}%" if dd is not None else ""))
            gauges.append({"key": "vn", "name": "VN-Index (giá đang khớp)",
                           "value": _vnum(close, 2) + " điểm", "status": st,
                           "note": note + ".", "source": "Entrade"})
            readings.append(
                f"VN-Index {'trên' if dist >= 0 else 'dưới'} MA200 {_vnum(abs(dist), 1)}% — "
                + ("xu hướng đang ủng hộ rủi ro thị trường." if dist >= 0 and (r3 or 0) > 0
                   else "thị trường còn yếu, chính sách khó tạo sóng ngay.")
            )

        # 2) Khối ngoại ròng 20 phiên toàn HOSE
        try:
            flows, _ = investor_flow("VNINDEX")
        except HttpError:
            flows = []
        if flows:
            f20 = sum(r.get("foreign_net") or 0 for r in flows[-20:])
            f5 = sum(r.get("foreign_net") or 0 for r in flows[-5:])
            st = "ok" if f20 > 0 else "bad" if f20 < -2000e9 else "warn"
            score += 10 if f20 > 0 else -10 if f20 < -2000e9 else 0
            gauges.append({"key": "foreign", "name": "Khối ngoại ròng 20 phiên",
                           "value": ("+" if f20 >= 0 else "") + _vnum(f20 / 1e9, 1) + " tỷ",
                           "status": st,
                           "note": f"5 phiên gần nhất {'+' if f5 >= 0 else ''}{_vnum(f5 / 1e9, 1)} tỷ đồng. "
                                   + ("Khối ngoại mua ròng — tiền ngoài vào." if f20 > 0
                                      else "Khối ngoại bán ròng — áp lực lên tỷ giá và thanh khoản."),
                           "source": "HOSE"})
            readings.append(
                f"Khối ngoại 20 phiên {'mua' if f20 > 0 else 'bán'} ròng {_vnum(abs(f20) / 1e9, 0)} tỷ."
            )

        # 3) Tỷ giá ngân hàng (giá bán Vietcombank) so với tỷ giá trung tâm
        fx_ok = False
        try:
            fx, _ = fx_rates()
            usd = next((r for r in (fx.get("rates") or []) if r.get("code") == "USD"), None)
            sell = usd.get("sell") if usd else None
        except HttpError:
            sell = None
        central = chg1m = None
        try:
            sd, _ = macro_series()
            rows = [r for r in ((sd.get("series") or {}).get("sbv_usd_central_rate") or [])
                    if r.get("value") is not None]
            if rows:
                central = rows[-1]["value"]
                if len(rows) > 21 and rows[-22].get("value"):
                    chg1m = (rows[-1]["value"] / rows[-22]["value"] - 1) * 100
        except (HttpError, ValueError, TypeError):
            pass
        if sell:
            band = (sell / central - 1) * 100 if central else None
            if band is None:
                st = "warn"
            elif band < 1 and abs(chg1m or 0) < 1:
                st, score = "ok", score + 10
            elif band < 2.5 and abs(chg1m or 0) < 2.5:
                st, score = "warn", score
            else:
                st, score = "bad", score - 10
            fx_ok = True
            note = "Giá bán USD/VND của Vietcombank"
            if band is not None:
                note += f" · cao hơn trung tâm {_vnum(band, 1)}%"
            if chg1m is not None:
                note += f" · trung tâm 1 tháng {_vnum(chg1m, 2)}%"
            gauges.append({"key": "fx", "name": "USD/VND ngân hàng",
                           "value": _vnum(sell, 0) + " đ/USD", "status": st,
                           "note": note + ". Tỷ giá là giá thật, không phải số ước lượng.",
                           "source": "Vietcombank · SBV"})
            if band is not None:
                readings.append(
                    f"Tỷ giá ngân hàng cao hơn trung tâm {_vnum(band, 1)}%"
                    + (" — còn chỗ nới." if band < 1 else " — NHNN khó nới tiền tệ.")
                )
            else:
                readings.append("Tỷ giá ngân hàng tính theo giá đang khớp.")

        # 4) S&P 500 — thị trường ngoài
        try:
            sp = _yahoo_sp500("1d", 2000, BENNER_TTL)
        except HttpError:
            sp = []
        if len(sp) > 200:
            sc = [r["c"] for r in sp]
            last, sma200 = sc[-1], sum(sc[-200:]) / 200
            sr3 = (sc[-1] / sc[-64] - 1) * 100 if len(sc) > 64 else None
            sd2 = (last / sma200 - 1) * 100
            st = "ok" if (last > sma200 and (sr3 or 0) > 0) else "warn" if last > sma200 else "bad"
            score += 5 if st == "ok" else -5 if st == "bad" else 0
            gauges.append({"key": "us", "name": "S&P 500 (thị trường ngoài)",
                           "value": _vnum(last, 0) + " điểm", "status": st,
                           "note": f"{'Trên' if sd2 >= 0 else 'Dưới'} MA200 {_vnum(abs(sd2), 1)}% · "
                                   f"3 tháng {_vnum(sr3 or 0, 1)}%",
                           "source": "Yahoo Finance"})
            readings.append(
                f"S&P 500 {'trên' if sd2 >= 0 else 'dưới'} MA200 {_vnum(abs(sd2), 1)}% — "
                + ("thị trường ngoài thuận." if sd2 >= 0 else "thị trường ngoài yếu, dễ kéo khối ngoại bán.")
            )

        # 5) Định giá thị trường (P/E, P/B ghép từ nhiều mã — chỉ tham khảo)
        pe = pb = None
        try:
            ov, _ = overview()
            pe = (ov.get("summary") or {}).get("pe")
            pb = (ov.get("summary") or {}).get("pb")
        except HttpError:
            pass
        if pe or pb:
            gauges.append({"key": "valuation", "name": "Định giá thị trường",
                           "value": (f"P/E {_vnum(pe, 1)}" if pe else "–") +
                                    (f" · P/B {_vnum(pb, 2)}" if pb else ""),
                           "status": "na",
                           "note": "P/E, P/B ghép từ nhiều mã, chỉ để tham khảo mức đắt/rẻ.",
                           "source": "Simplize"})

        score = max(0.0, min(100.0, score))
        label = ("Thị trường đang ủng hộ nới — rủi ro thấp" if score >= 62
                 else "Thị trường đang căng — chính sách khó nới" if score <= 38
                 else "Trung tính — chưa nghiêng rõ")
        if score <= 38:
            readings.append("Giá thị trường đang phản ánh kỳ vọng thắt chặt / rủi ro cao.")
        elif score >= 62:
            readings.append("Giá thị trường đang phản ánh kỳ vọng nới / tiền rẻ hơn.")
        else:
            readings.append("Giá thị trường chưa nghiêng rõ sang nới hay thắt.")

        return {
            "asOf": datetime.now(VN_TZ).isoformat(timespec="seconds"),
            "score": round(score, 0), "label": label,
            "gauges": gauges, "readings": readings,
            "method": ("Chỉ dùng giá đang khớp: VN-Index (so MA200, 3 tháng), khối ngoại ròng HOSE 20 phiên, "
                       "USD/VND ngân hàng so tỷ giá trung tâm, S&P 500. Không dùng GDP, CPI, ngân sách hay số công bố. "
                       "Điểm 0-100: trên 62 là thị trường ủng hộ nới, dưới 38 là đang căng."),
            "caveats": [
                "Giá thị trường phản ánh kỳ vọng, không phải quyết định chính sách.",
                "Khối ngoại và P/E lấy từ nguồn công khai, có thể chậm 1 phiên.",
            ],
        }

    return cached("market_view_v1", ttl, fetch)[0]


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
        "Số công bố có thể được điều chỉnh lại hoặc làm đẹp trước khi công bố. Tin chính sách chỉ là tiêu đề báo, không phải văn bản chính thức.",
        "Phần đọc theo giá thị trường và chu kỳ Benner không dùng GDP, CPI hay số công bố — chỉ dùng giá đang khớp.",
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
    try:
        mv = market_view()
    except Exception:
        mv = None
    try:
        bn = benner_analysis()
    except Exception:
        bn = None
    return {**policy_outlook(by_series, by_id), "market_view": mv, "benner": bn, "meta": meta}


@app.get("/api/benner")
def api_benner():
    """Chu kỳ Benner + độ lệch Việt Nam + độ trễ S&P 500 -> VN-Index (số đo thật)."""
    try:
        return benner_analysis()
    except HttpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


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
    # Model 3.x dùng thinkingLevel (Flash-Lite: "minimal"); model cũ dùng thinkingBudget 0.
    level = "minimal" if "flash-lite" in model else "low"
    try:
        payload["generationConfig"]["thinkingConfig"] = {"thinkingLevel": level}
        raw = post_json(url, payload, headers=headers, timeout=45)
    except HttpError as exc:
        if "HTTP 400" not in str(exc):
            raise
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
        "/api/etf, /api/etf/{symbol}, /api/etf-watch, /api/sectors, /api/sectors/{slug}, /api/macro, /api/search?q=",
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
    for fn in (overview, snapshot, fx_rates, market_snapshot, news, cycle_overview, macro_series,
               market_view, benner_analysis):
        try:
            fn()
        except Exception:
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
