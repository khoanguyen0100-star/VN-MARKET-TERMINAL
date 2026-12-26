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


# ==== EMBED-STATIC START ==== (tools_embed_static.py sinh ra, đừng sửa tay)
_EMBED_STATIC_B64 = {
    "index.html": (
        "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"
        "76yq32I1+v2JH02Vv5ba4F+m/V8nYiIHqnYAAA=="
    ),
    "styles.css": (
        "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"
    ),
    "app.js": (
        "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"
        "1A0JKKcfdIGJWpdzTGmt+ETOyCpOyMk7JFFfd1aBNZyiRXrcz8IhFm37/X4L8Ey6rldJitCABlPXLVvMrWs2qQ3U8bEmCfex"
        "ZRPEFP3fU6sn+E83CQnITpgO+/5Ej8nJQtH7wD/Zxt8Pw0EIsN5gWCdm7bZY/6Tb8mvNG1eBolqDrdlcgXX31uqu1Z4c2rq0"
        "rRuL0EUWpOLHtJJxzrO3LKSdx+LO9XlCDyQvI8J5SjXT+WIc0cXFJDkRufu7qDCHu0pdS+FNAmpIbRCyrUm7rzQvc2IcBXK1"
        "JMcVDgktcQ2uRoXAZgGtOO51CTfZfyzBiDWDhmBE0biFWOTGcERe6V3s4SEB7DK1LHKQLDJM0+D4+8OHeO5rqcfGLywzeX/5"
        "vlBSSqV3OE6+q5PJwkiLTqqnmMaRdw4qqe1uiRUWt2S60QVkiAxj18NfVf5z08jNu920mPFieJJuCUPdrQhPMsOfAj4xyydG"
        "NbmmJwc1y101y9pT6LwmcS147s0mcRG65tqopJZSs1usfRIziYZLpmcvLylQqaa+RCtvzTrX5a29X2Y7vRUGjkW/t+ZWMVnM"
        "fMifsi6LNgZ2c9rSgC/L9ixLAzaToW4NRPh01JIHnMwUFWcLu1iytuU0ulGTCtN80BhGLQHlBcS8Bvq/iDsqC/NXEuYIXt2Y"
        "ZA1gKaPQ8ZT/UI3ngQVedUvbqBTG5q0VCvYK3LrpfVadTE6SWmt4wDZEKNxe6JdaWpaqrSXnz1+4ptNa3eJdq8Vy68tNOtJK"
        "8uto6axIYLm1TuHXZfTe9PORLe19+hDN0/izRFZblNYKJbioM0ozJMktSVJRFw614ZQyXF6uZSmVmZYUFeUUNgwNbFhdnHSO"
        "ZvkozRVsVTpPLVPiKrkBwkVEqlVtXV0paQwSX661AvINy5Bv9ZSEkgxAfnCGH9G83pKtuVQiPMyJD3MCxEoy7GWQ10Kk2EIU"
        "ufRvLUjglyHNBWlLY1oEebaxvE00cxOdmfQqVfs9POTptjXtWDS4LSNUJdQGjToQZhJoOp23oRijn/eBN45yFhYagHJDig4K"
        "24SFs1iljGRJFaYVHF3aZBQGxMFh8Szr7w3YIvnqigxhhgHlB6SMg96TDbNIxFvkew2NdAjX1aTri5x6TKpusFSK9uAo1hVg"
        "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"
        "z5Oy5sFUgV+pbMFnTWzkfwCydiC+rwsCAA=="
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


@app.get("/api/backtest-basket")
def api_backtest_basket(
    rule: str = Query("breakout20", pattern="^(breakout20|rsi30|cross|va)$"),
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
