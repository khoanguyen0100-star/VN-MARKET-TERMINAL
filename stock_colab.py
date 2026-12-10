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
    STOCK_NO_PROMPT=1 GEMINI_API_KEY=AIza... python stock_colab.py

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
Cache trong thư mục ./data/cache, TTL 5 phút - 12 giờ tuỳ endpoint.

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
            r = session().get(url, params=params, timeout=timeout)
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
            r = session().post(url, json=payload, headers=headers, timeout=timeout)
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


def _path(key: str) -> str:
    return os.path.join(CACHE_DIR, key + ".json")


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
        "AAA="
    ),
    "styles.css": (
        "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"
    ),
    "app.js": (
        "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"
        "OlvpGP00AQA="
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
    """Ma trận đã chuẩn hoá (giá trị thiếu -> trung vị)."""
    cols = []
    for name in names:
        raw = [float(it[name]) if it.get(name) is not None else None for it in items]
        known = [v for v in raw if v is not None]
        med = statistics.median(known) if known else 0.0
        filled = [med if v is None else v for v in raw]
        mu = sum(filled) / len(filled)
        sd = statistics.pstdev(filled) or 1.0
        cols.append([(v - mu) / sd for v in filled])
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

    GEMINI_API_KEY = _ask("Gemini API key") or os.environ.get("GEMINI_API_KEY", "")
    OPENAI_API_KEY = _ask("OpenAI API key (tuỳ chọn)") or os.environ.get("OPENAI_API_KEY", "")
    LLM_MODEL = _ask("Model (trống = mặc định)")
    ngrok_token = _ask("ngrok authtoken (tuỳ chọn, để có link riêng)")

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
