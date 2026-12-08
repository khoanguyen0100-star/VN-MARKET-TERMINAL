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
        "H4sIAP2fF2sC/7UbXW/cxvE9v2JzQAoZOd5JcmoEinRpLH+i1kWpFCN53COpIyt+mVzKujy5MNq0CILYtYMiSINaFlxHTYzY"
        "VQojOqQBQtX/4/xLOjO7vCPveDqepPhBJpc7s7PzPbN7i68avi46gcks4TqNVxbxP+Zwr71U2bIrOGByA/5zTcGZbvEwMsVS"
        "JRYb2psVVk8/eNw1EcC8GfihqDDd94TpwcSbtiGsJcPcsnVTo5cqsz1b2NzRIp075tKcRCNs4ZiN6022wsNNU7B1M3Rtjzvs"
        "5a37bLnX/ZwFlt07+ClmPz9nF9cv4X/NdvLAs/Dp+uEec5PvF+sSzSuLju1tstB0liqR6DhmZJkmkGWF5sZSpR4JLmy9Lr/U"
        "9CiSJER6aAeCRaG+VLGECKKFel03vNrvI8N07K2w5pmi7gVuHdkgYPg3b9TeqM3VDTsSaix2jRqQDd8qjcW6RAiY64qJLd/o"
        "KJaaIdMdHkVLFeEHLR4CqxlbNOytdLgVcs+gURiPAu6lHxy/7VeAU4AfRtUEAJRP8GzNNYaYCATM9T8HjfLsDBT6usKvHoZI"
        "jUwe6lZKq+0FsWC2kY5rNFBhqGX9uSxwuG5avgOMWKqsJ9+6sOAus/zewXOdieRfsN3ke68NUAvs0up6lQkr2QuqzGsnDz1m"
        "AaXtl7f+WWE8Fr7uu4FjCsDub2yQLFOeZMkIzSh2BMg6R3U6zCzbMEwPxXb0XkF34qhILoYPm6T1aIqG742ckGh2ZoYwt2HK"
        "4R2wNrYJwhDM63Xv2rCvAZiiQqqQGQI9ix7vUyN4S9Ky2IqF8L3MOOO6sLfMCjO44BqaJrBnywzxqdJYBxWAVW/E3FusS9hi"
        "NDn4ls9D0MnzvYNdAD68a/e6H08DH4GsNis5/ZsC2hQblQbo6jQLmrrwwbakak8B6HI9RCtLDaE0oGfeBIms2x4Tve6ePoBc"
        "rIPcUHwutyWiVzWNLQ3/YyCZ+83L7L3332kWfNU0AsV92b5UJlxX60s2pQtfUhXI2IP6anuGua21Q9uQKpt5bwz0Pg8jbvqa"
        "7juVviPJfNNJL9SH0U8aKm/mOzqp+ca6xcHdbKLN7wK7rF73EybCF0973a+8Nij8fA4ga2puLExFuUueTgMJmHlry/mtUbLQ"
        "BKMcCjnSOAKGfLzW8rdhls69LR4RvByWWBBefsojyjL1FFinXLU4vA12WGdtMKVd8KC9gx3U8omca7wGIMkOm0N3+qBThm3S"
        "kaI1aS4q28CPqtfC/Q5vfezGJ20bN62MEbbZ/dJmntU7eCTymy3a6m973X0WgV9lDrorCniHd3vdL0DXet0/qjDTggl5NuS3"
        "kyGPXANoC8T2VH8GA43RjeODslcZTYrtHpzqQ7D7wztXe90/TWP60iln7b7A4Kdmdt7Hs+vNs7MTeU00ETkaZoXD9jiWo+BD"
        "HcgOQx5kUdAo4Mga7aYJcd730qApgEgbZJcllaInLpRfLsiRyuQSng9eI7MkvTeK0p4SAoSodp+tXrnaO/jv+1OIT8bESeKz"
        "7EAL/ZtpggEgGo5F4931jRg2Q5JlJPwMZE7cxfxdBm/8qYem9oWgzAxN5jbbNl0oAmwmMHaLPqsn2jnY3pap0ZPKs6TnRKY7"
        "gxCVByQY3HSxd6TPGEwrY70dTRG8LVfrvzUO75L2hD78hTwEss1hF4hxfgAUhFC+VBovb92DeD66Wn+ebrUrQ+5nipCUMSK5"
        "N2VDxW71aNhUkydK59Sj+mUMLL/ibvAWhHZMZ5mDIX23IKSPhFbh+06Uwzjez0hVJskUepvRNVrCgxTHj5WXCbY1KLHa5vCC"
        "gxSP0jooT+bnK425lX4qN/z53LlK4+z4z3NnAfzc+O/zv0b0H479PttXqTSdW8fIx3Rwe9nENEN/Xscm8+Ej33eP5sJHmCNC"
        "DYfl9VJl1Ur20YAgQ369mG6Y71PRJwHWrRgDdvczMKI//7Uk1cOmUiIxY4I7TlF2piy4ODkrQmbZHji+gboBl3AIPGMMPhEU"
        "0orJN0q/GKQMgWRMpHvFTGMz2fNZCwLT7Zim3lMABiS7uoVYOvDqlTPycvYIRkgUbzj+TY34X2lcSP6N5AEdf/DIDIsyJShY"
        "ZGp0D22VbOlEPEcCJuTDv6xnku6I+ym3scT4jKOAegdPxvJBilvkncpxq4JAHFPpsEgG9drCRgdzkgdYTmLFTnk7Zq6fDG2H"
        "GmWbFmWzgUWJkdPrPtMBH6+3kh2vdspK1lhP9l1Mwb4TzBjRr1KVF6loUd1VtnwYZBEgsMhue9yZKstdTvZBOQ4exZCWUHHw"
        "8tbfI8oNeOflra/enlxe6CCEvyijFhZ3Megd7PrVIVHI9o6jFO/orFjpX7qdIxPg5IlnFWW8Jbm2xZ2YYz46FdcO74D6QfmJ"
        "uliuKOivM11hkFGVAYZUXybVBWMKgSONrr+R1fpFtiSNDfJdjqa0izWnNDWomw9vu+jfV+vnc/My5hlhlytKdnRqqZ6/vrqW"
        "zhz5LtNsPdMWq/UpWcPSVWCxGzDrxQ5GnhdPsRUPhqezsHfQlcNo/krZIp9tUY1s+Nhh8dqk3FABJT8AczzqHdSObWkb9nTa"
        "cj7Z8WFp+COSBzYQjjo7pDYZNIBeo7am9BDpW8k8mOZDFpl21CdmPwTQCcx8HptNZWTf+r33PxzNwyzTZzfi5Ec28yb9f6Yo"
        "sylA1nxnRUGTHs3MzdJDAfiwHx0015HwDdsRZnhka/0a1HE6k15KQKUTU9e8PtlkEX/s2dSgRv0CjfpkgRXkCNNW90qk42v7"
        "Zang5Jq736m2TW2ciytZneMZR/miHFvNp91RwZJ6D+xPyuIGpI8/EFUixNOOK++uXSznS4E2rWV6eOByTAkghrLdlamDyxQs"
        "6ROjqj+Zq16RkTiKqcrp+7LrTe0qdqknh+TXMCyCV3X+t9cpyaHJySwdPhRlctOpYfNycqt5ZZr2kDzBOH1ljCEn6e6raFBO"
        "8/SO7pjTRXAJEsWuy8NOFks6dCpxnDCC2/OyK9B7o7RRSKCTmMVol1HiHHQZM++DLiOSBSy1nSgFbjt+FBFzMiKR/MKDu2+o"
        "bESnIYVHod9L9m1IE0wKtaD8Bva2LSo8QVQKOBMQnXwnRjRW8LgKnFGM3fDkW0A7PzurumNsZuUdeIP4BBNzcIbs9xzepfoX"
        "MpgnXEFDPHzoZXG0ewePPdW2ZzPq2KfNIPYJC8qT9pkaU7hkcw5hXCLKSx50YJI6GaJqaBsydnz/EqfiKchbzKB3e+SzPBzB"
        "+GGM7hkPTGT+NHT+xGZ+t1a437OKXLUf2PnDTioIeR7j0bkWIU2dFmtBFeohH2L2Wk3mdEDvC8SzpM5tJAQ8PxfY0n5GoQKk"
        "UWXJQxdmdei4HicV7uVaLkN9Q+UlFyHrvLa+UriTPETEY1lK/oRifMxTFFmxVWXBMRDO3+xc1loduGsFLfn5pU4aUmOHd5Bb"
        "KCE6kYHB3cwBDAgaz/1hqSfuQChQwgqkak5LWV+4f9Sden5LM5DFj9fZLOFFSb5MyjEvq6lyYG4ec+nDPU47aGGLB4ZUNqRq"
        "QKi2oTxIx0YwAsMQ41u5jH6g2v10vkaVhVAqAlnXM8Dy4ik89zkMf+8St7qPkZv/YPD0XTyGN9wGmnzUMzYTWFg+SP9fyJ5V"
        "wPRIR3z37AVV3ECBLzWwOrQpkiEpfo2tIBkh9sfaC9SfZBYsLMsONWVZStcBUnK4de4PY1aGy9ZitH4/QYAhpOmUwzsA1ua4"
        "7BAOpb0vnqYFOYrmc7uQTYAFROiyWW1udraIMerWBDBmNxjyMclOFaUA3kpZM8hp2KVsgdbkyCPCaUmd+jzABPUEXN0hB5Ac"
        "MDCj0d7ONnj5NEeSbgdpGLMtOu20PeTek07RxpY5di5Bo77h1MFE3axiDHnGlbGTvSpPrsx2vwo23qEjWeX/cIOYt8vj1pwg"
        "LN5RO6ixdan7YMzfSpPHY6VM86RwF02cCHbnsjaAzaAjUk2bQh1eATs0SPh11oRS2UVdgWqijhrYvSuQvK9seEXu7FFZ7GN5"
        "WmdUlxnJf2ziept2ASKQYXUbIhxQ8aMMtbh9QXW4tAKLvqJqV0dbcR8Dg9A7pL04I1flOZlUSmYDp3x6nm3aqPMZGV2l9kif"
        "D47mm36LoFxSqC4FDPK5kq0dCTa4gpIdKMyvp99/WmJEcUthVyWGuj6hkxrOj22I5w5BPQvbnUrRAyt5oiyjqEF8VJ6ZIaZE"
        "ESwpUC2bE5bA61ebeLvo6+Upyg+6znT6xQc2iiHdQB9GdzFA51SekB4WSgObRhGRVM12A66nvXuRddeCEmdcET1hC71JmjH+"
        "/FyuRlPAbvd5mRZtZr0+h9TySolPUFufmMd4Ay17UQY3ucw3zEtTMLNcpdef7tjRgBODkRPyoZRqXz/8mq0k96dQbHnB77Q1"
        "ew2CAaka8D3qHfxIofQnLGD8t8sxfsMPTZ1Hol8llvKmKVQexzHPDopRazp3WBGhOh1S/AL3vTBifarLcmohLQspdmMysY3H"
        "NiWZKm9obYRmZFUalJzk75CV66LZjhll8cmB022hnf4lS2zYqlOHmKT+0C17t3JjW3Xmiu9XHPdMdGO7xKnwKWz9WoJnITJF"
        "dmzVL0kvj0NpfqEsH0IuzF+EE4g4OsER+fRRoa8N121T6L7b4t5mSce0rcUBXrM1jt13BhSn13bOt8xc8EYDTqT9rg9MOqBW"
        "l2WypyAqAxYhFmtt6itgBRlj2Z49dhjpnfVDnvQBdJIUHdFmnOI4fTItY/JUh+oc+PsIC2WZ2lLxke3dTL7IMJKp+nGo0xVC"
        "R1jH74nmBDgobTJxfbEu78S/srjhQ9QLB6EHf0IBc5uSGQvM9ETIDZPNkA7T5WX2OvMgxuKhLGTlB+JMleFR60z+VugCifqx"
        "V4+APfX15Somf1iOvbx1DwsygILsKNm7BJVl7lpFVTZf6CS1ys4vI6hIb/fjWs0LNgRC6mjSbTeoI7EAZOfSxicshf1AddKb"
        "7FaxmwTLrtbPA/wapIyO/RFsSea6MNS80mzWL6+9W7+y9gHL5bAzW/IKNK47sF8gOTXrM3ise2GgMkrl3X68P/KOAl5GQk56"
        "bWpcQGZ+8DjGJlQNRCRFg0LK/k4q/S0VD4KRHz2pXzvV5S/L/g82WL2majYAAA=="
    ),
    "styles.css": (
        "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"
        "ykz/A4p9BZbYXAAA"
    ),
    "app.js": (
        "H4sIAP2fF2sC/+19a28c15Xgd/2KckWOu+1mkU2JskxJFGRKdjSWFEdilAm4XLK6u7q7wu6qVlV1kx1OAw6CmWARLCae7Mxg"
        "kAnGipHJOhMjycSDINIOAgwd/w/6l+x53Gc9mk1a2c0s1oDFrvs893Ve99xzll91Hj9w7vvJfpA5W0EyDCN/4Hz+3v9wukkc"
        "ZUHUcV5dvtCOozRz0szPAueGc3TBcYZB5q870XgwaMBXOh224sG647717paLCd0wehiM4iSDtHe+9s5tmbg1HQWQ9LWvf5NS"
        "gqz7SFa903z81uMHl1YoIw3aWZw8Gox7upN230+ydN05muHXIPY7QUd9+Wl2D1Lkd8tPoOT2Dv4eHUIqAo/QrDQcGBP8dWac"
        "J/vnXmbXLojBXoSB1tJgUHdubDiduD0eBlHmPRkHyfRRMCDwKPuaKB8MsELYscv3guzOIMCfb07vdjAbOlh+1Vma85/TjZOh"
        "n80voxYl6mK/HfhnlbqOggPnbpQNvAfjYStI3qK2au4kXHr8wG3ARMAKh8Px8K3Eb2dhHN0OeyHOaqfhDP3D0hxnhlB3xxEl"
        "O91hVps0HNElboaw69Qmzo0bN2gWnb/4C4e/xlEngEUPOpjE8Hhh+sB/UJvU604SZOMkctzP3/uhew1aEd9Rt9apezwHUO7a"
        "hZnuOg170JrqveGk4243PITfrvtHAGXv4tHE2YC9ctNxX3Md2KTu7OKRHH8dfnP/sz0LyvYghVZfADjdgZ+Z8ChgxiOEZuJc"
        "589OfBAReKKCAcuonV8sObbr6chHWP00veFePGKgZ+4GDErPcsNxX3brs+vLWHjDHmY2NUf50sT58pcBpJdgdCvFGeXN2gIw"
        "Js6y0wzeuCbq3fezvue30lqr7mzccJorK7o2znQLi0NiA+F/zXGdqNc//gX0fvL8t+bcUNmG0+RCItdcFH90z28Fg1orMoBu"
        "RQg1/FsBtviGAgI2mG7qKVJgNYtgwVJwoQa2WQ6P34trWWqAgh+ye2PKUpgymiM4nTXojn4nMWyg2m1Ax14UH9TqAhhnyYFW"
        "6nJqU9gfV4xBTU6e/4vvHMZRzzWLXLpiTDlseaOHFBqGFmbOqH/8LHOy5LNfnTz/UXvPrH71yuW59an5mdMLT57/2G6hsgo3"
        "OYM5Pf5gatYx5i9I27XU2tGPsiSMetDAzZuIDrwkGA38dlBb3v7y9Q13Z7nXcGptwpG1I8f9sgvn5cv+cHQNsKJ7nb4GGX1s"
        "0EePPl5xX8GPJ+MYPp3ZdnunnkNJQfYI6OI4rWXBYdZw9sOoY+Aj2HBuSvlLmA9g4Z9NIq0ZlMMvvdidGNOMOpDg0nrCD4/O"
        "6gN/iDTYxRzYWjXqDwbs4Bd9IJoiGC/46TRqO3rLjcLaCGaaIeMekwA3mH/gh5nTDbJ2n0vIBX4J8r14n2sAmQUmYZj2oMbe"
        "vZPnfx86F4+wAAM7o0V1YL2morjs5FuqCyz9rTSOavVrogT28i2vA+xECLSWG5ffXGYGZxcAc2q7AMaMu+gn8QGRujtJAoQY"
        "qlGDM70bzJ5mp9NcZi5OpbmbWAyg6/rjQZZ67XgQJ7gaX7ra8ldaV+Bc5Uq04qQTJJuyXNJr+bVLlxuXrzauXGp4r9eLNbqw"
        "N7yuPwwHU6jxigvEPEjchvso6MWB8/W7biOdplkwXBqHjdSP0qU0SMLuK+XtpOG3cbc0myYB7yT+AbAiDVydbtgzt0Obtx/x"
        "KWIHtOXZVoce2UCPJ2w77OzUnXwKAJFmSTzlVc7nQhe4cgRura2goGXSx2oELCkBicML0tOARDr6Ehc1fnqDIOrhhtcj4Ca6"
        "YZLiUeNi2ys7XltnIjOp86yWAMM2rbJyB1AdoBHcMJzHL60GneYba0SWv9TtrrWvtN0/1gzyacuYtx4AW0E8NCANH5l0eRYH"
        "SP6AnxMDGvqjWi0hfJh4UDKoN0RBrAZoDRloWVe2VVa3rSoC3623+zrPTT7vG2En6687Te+KzhnFYZQ99DvhOEUOXaUDjkxh"
        "M0Cat7qmk7vhABj2LBkHRuN+e79HFMTsHGlv86ori812+NeM/8Qj3GqpniHAGSNICCeBaB5YYoAM/r+VjoDlf+hDBaDt/iCF"
        "PB/4aEyIZIpoZQRSS0jNAr7skbRx5HTCFKjRVBQFCJwsjgdZOMLMIPJbAxRmRKYEEFa+7Q8CauqwvJVpWbKuH7DwwcDAxsC/"
        "vA5/BnP+KJsOcMvQvLm6Hv2ZLYY4I38S9mgaTkWe5VLUrQGQOy/zWy5x/Xd8oEG1VhbR7sKVgd+e3+ncmUDVeyGgvihIam57"
        "ELb3gUDXVDnHOUsHVK3FNBVb9bK41xsENReFnwmcIGRWgSlESASxmtf8JAwOzPYn1P5kXvsTL+xQFy5WXkL6jUMVp49alD2j"
        "sPsYvmuFAtfkSlkimipPZbQkAl/cYzwJEgIZ2d+XGL+wRO3JrDq18lXxVVO4VjfSiv2k43K5N/F3WaE0i2Gdit1QOtd9hD8F"
        "UmRNQkk7QdYVXd3JuqUd0WqU9UQZoiv6nZbVH/rtJC6pTulc+z7+LKsL2DgtqYrJXPMB/JrPiaCI8Gvn0/dPnv9D1HPaJ88+"
        "HjlRH/6UKwK0AuDhnbce3nn0ld37j1A148jlAxR7dYUEFFom+FyjL5p3nQnTuu5cWuEPnin9TUNfd94QnzgcmenMpOKjPU4S"
        "OBSPaTLEcazQl9Ap9MQBqN+0djJSbb0tzc2cBF1AzP1N7qemt7PqpR92OkFUpPK8QCaEvHic2/NHkKmnbxuL76D0wEOUy2yI"
        "WUuSdkt9k6gDsIMIdB2bzHNLJWcud7KQ0ix0uioK8gmrOkoNp6KafaCq2uZDZR+eirJ8gMyTUlGQTotxLkQxOBuwGYjdnfiD"
        "mr3sDV4UKKZWvUgTJmEatsJBmE2BV4p6gUUeiE8s2TL25hKY9DSqlwZ+AiLJYio6Lnw3Go2VdEcpSyEmuUqFyKlvxod2KYAP"
        "GXosh/IXp26FwwD5TlQrXcOJU12UzAv3Y05GewAVsI14nNWMFo3j8YRYYN0srMk48EDGHmoM+NITKRkq2A2KB4DUXJ5oVxAy"
        "fTZmF5zcUGDxJUQsuJqkvShUIvJQciWKtu4y/LvMbd58cgPpaRC1407w9Yd3N+MhcHa4wk/qluj5EjbjiSlW4oJme/W4wgjm"
        "8itb9++h9Hu9E06k7qwfZu4GadM23ukffwLYOzv+xRBk1JNnP506w+MPHffiEaorntRnrtCkXV+GBjb2JCQzWG9g3E7r1oRV"
        "FXUckx0vQEaVlgAXoJIvEUhhJgG+3towUq8vtzYcSy84HGdBB3WCCH/iRah8AGSXeKhpUHpB+WdOzeCQjySheRdVpwkMrRMc"
        "ku7iP37rkOqfVaz2HNXNkX4LuNaa66olnF3Iz5fefkkwBJSb34GWNmFO7ZLNi50Byw2kU6IJXXEOgxroU0cbF1YFDzjQwqQX"
        "oFYnTkHYA+IIGdtytXZcfcgg3aQqC0FbOLmkkzLUitMhpEDLighDipJPp0OP7kvSb4RZv+beaQK6hoXLp7/19TtVGW5dYQYi"
        "RuqmBw8691TFUNdeQTaBZwKJxg0iVTuv1D2aUsY+1okx6d152mcKmuvBMQnqdCj0S7Tsc0hQyarTGhqLFpNEmdbkDqgj4yg/"
        "SBFtLF59keVeiGRJ9uNUopXTGlq8ShoOWG9JkiYvcan0gKpNIOtqD3PFuqEudT/9gY+48uTZhyEyv38LH0/GfvT5e//MW1ij"
        "/LkIX7NVksQAWkkUxFhL5NismwmqZvFESQ3l7ZPnvwTR+eT598akYqUGAePihSlxsITSKLGHWwASOrfgNME+CFBf31yp1xvA"
        "/O27Yt8K9BMkiaadqjfSqq5TR1DAGwZp6vcCqA9frtyCFm9cHKyBanoJipjETBCyXcIEbgd/FYkLlAK4mbgQWREYshYydRGf"
        "JpHhhtvIrG4oVF0skMUjI59LmN9ldZDcSBISEvFBkrNARcJ4WBOvYUJGsXiBtFjtdr/n8IUYVO33mh3rWkykNfD6kS7HHCD6"
        "Qyfyp0jGvrl12zGKTjMo2FS3aLnOiwkGLExAYdNOB8ENF+8JlvwBtLuehL1+pqdFbkGkqtdbycb9W6srjhz50F+lK6p83/nP"
        "whyQ/hW4hLYfTfzUCTuAJTFp6eJRaDARy5y/YbUnCDd9MfW26La50bTChDcYq31FV3gKQiXGwC9MRfZN7e+h3Ld8HnEajmbX"
        "xLULpy3h/BSuXYY8bcB7jPrh8c8jOnEicd0ilKPsUd9PAqozxKMbdHaZoN50akNvlImv5Xx+3XkVL+WcdcGjW0AhKgKO3jqA"
        "2zRVRw5I5+7bW85+/+T5j0bOADBP1Ed10TreuOY7AaF93ew5HgBlEpeUhWS8eL2i70gTxmqb7zLfJbV/CgLgYJ//tQ9/xifP"
        "Po4MEOSguXc5Qy+JS27uXKTK3l521JDKensHct4PnagXnzx7GjrJ8b9GPe6w7J56iNsmgLOwGwH5pMNJcFmp8s6aYITT5NMa"
        "W+Va42ndhmMLlTCd2I/6p8MwSuJRDgCdNKd3KqS73tHIFi808zw87hQ4aEbKPiEjb1+caTNrwlmTkqyUs1JGFbKAyWIbhxRP"
        "KV4SuXTnsMSb1s1dNLT8ZO49wzatqrmF3a38jnIf5Fa8uAI7C1xLbOfPhdDIkKVBwzqn+QxjzxQrieU0M3Z4pVi/a9xbT+r1"
        "ObcR2+6XLrff8LtdHOKXrvqvd+hnaf8bN9iqo+wGqQyseeV38tcv8pblyqJ3IkQObh2GuI2n6iblTDcl574XafuDAU4l18Ft"
        "tS6v8BHFtD3Yo5aJhfPp+3SNUXmBglwPtczLkr+PXau7BEIo+pQAQLcT1e2Eupyp2xfZZvEWpnCfogkXMp94877teR6zlKxq"
        "S296wCnhym7vAHot5rbiLIuHosCOJCucvcTN5ugKJwrdBsFzU6RdsDQIBh9ShoioimsL+ZFkQ1LFnRU1AYSU0A4pldxUaSlH"
        "aQxU2V1gn+o5dYCCUusFFOKilPUc2NzqZv+zX/lO+/g3Tsdg6NHAJOp7Shuj1ifMgmGqmYt2Et/0OI0mXlNzyAFinoSj3KRT"
        "YXvOKal6ysOSKafm0WDPreZZ98/IIU90ecKIW8AY4aiYYaQkZJVPbQcIyv7J8984srFRkIQx2bOR9RTwxcAOZ8nJ8790kGcc"
        "+L3b/pSNczBfWPdU8MRfbJlZpvz0fbQb+rBtrfjk04+c4fEneskXuOIk9cCpYrO2NOuHo4d0XaAFsYOELhvYsgdaW8JCqaHj"
        "YdkUrWpxBrG4Uswkgd+ZmgqgYi4qd5quyjM3om7Ym0SXVkqYjdYYMIo6hwgYMAqkqbf0KqinE1c3rKazVYspy0ioQ6T2SrgK"
        "Ad1CShPTYrBEVYZQSoGfDfnMCRIdlVzTcj0tdTAxac+7pm3zNXC9oBRqmaozfRF7oUyBotRIJMqUaVHEZRopSTtObu5JKUQ/"
        "tTmIqe6yMswL1pwaRjQv7U2EQTbuHrTIJqFHbl42Oqu88P6SsY2dc02rOXu82/jqt17QGfF+0GenD1s+h25tlnkfIIUt6G6Y"
        "KiZBqLiT2efv/bOlg6/QSyHTLib6NcRb/+wqO7MF1VME8nLFZYQ5ZLWuYt2wvVK9lSyQV1qxLoh3mqH1optSErnT3SDrKm0V"
        "mjQGNzGVWDytDae7oXuwSnQxoy31cAFQzbM0ENe385Xl9pUGaYex0Zpxwy/193ry994Oj5+iAoU1DPY9+MUjNJplkgz47CYw"
        "wmEbhjAeodwOnMLeKYq282wheaVjkxR7M62Lb0NlJ8lncXstqOKrMhNoAR377pgMBX7o9GC21tE49zcIYgwSCohWOF3P/9o5"
        "lU7xfnkX59CiVfh2QiEg+lA8D6NaP6k2rMvizEekZBTCTLq4xC1QZs0MDI64sh4d8jVCQ7Sz5Kzx4cD6ARnWqhpUoqFb4+Zf"
        "c9YajmoMqmh8gvWXBBQb3EG9FCguyAU0Wh0dkn2FgA/LzIzrFFT3ymGz7lcXNC5VoYfHhLRVf8DhU3mmydIsaVJHxUlBEKcN"
        "r+TwCvO+YmtV1n2KtTqyjQelrOXiaYRPYftXbLhdb9gmf4aYmzP3e72RN/MzzfuasGpTlDLv3iY5UwtwBnCkcFCwvXNvHmQ4"
        "gQUpnMW91680mmuXG6traw1vdbXumj1PFOASzlUNyv8R68EQ7R/4AQ4KlUMgGQAXoWiAjXJR2NMCc0G6VhM3R8rWJpYLSdua"
        "WFM6m3HAAiBT+M49RmZKIic9ySUpl+8Tt/g2ISqrGGkGDUm9KLIrIA/nidmGuA7naQt/3wuHIczQVbN5h4X1UZyGPLcu69Eb"
        "C+kEzHYmRSjo7dS6PN2vOpcLwyqqAPphJM1BRodL+KXFAfySRAt/57TXe0Agccuj3TKe7Znz+V/9jSMT+TSY9spcBsQxUURk"
        "zpYvHhGWw/cdpAWHIu0xWqABH4h/M6Iz33W+HcfDhrN//FEsEkCk+j4QVyg1hc9or3gzhVWYtnR9tr87KhAJTWIMUsGPYRg7"
        "56mLjX5VC6NDw3g7iHBWNa7XWRFKugbqbZoEyCQnrNHDll51BPR1A4m3AzyF3DuRHCy57Kye8mgHezGaF60sMVhQva6pHibV"
        "K2gPoDvxhjGFrqnyjF/TGOQ8Z0wfZJT+ELl/YKCm6QtZDZ5qbE68S1PDxLSGJLHr/KNqNHLM0JoYF6ecNqgW4ESygN8CFJZa"
        "HIy4tOLDZVJO48EAFbHGRCke3bd57XGS8ouNXuK3XD62XKAovh70g2CQF18Nqb6CYQJ+FDjYANu6zY82JK+tz07gdYJB5n9T"
        "vPRb8a46SExX15hRxPecI2BYieYIfMg4Bhkm4Bx6ykRsDvxEl4OEXhGeYxSiG9KwBmhBAY3/eUNt1hxjBy2sWwwan1OjDK+8"
        "XhDYvAzgpj+CXnFSBMR3O3W7aMnawTbh526z+iKTgFrO0knAUdrjFpodZHDQyJQb5uET14Nsc9MsmvbDrkJAjARqNWzXO4RJ"
        "UFOHFw3UKt4gUjbMWd1saO6JPRUHUZMSdRFMGvGo7iyRtBr9yPJyzXLnVc26eD8ej5SJ8JG1PeefPsFpn7J045FL5s2jhRYa"
        "8tt0akUNodEFUoynD8XbF6CnYlUYmxp9e2eewkofea1W+jbzWWHk0tF/nY7+ZWNaBcAJovX0jwByMhfkXO8lSiJuy1QMHRIU"
        "h/MUQ4e2vs2mXfxU2pijpK7mQ0xIN4yWUGCYPx/CwvQ8s4KNz50YcUhZs6ZBxQRdibOVklWo4uyG8lo63YI90D/S1KtO8HXS"
        "eRRuaozug1v3SVhoHT+NnTb+E3363SGJBjrpyfj4392CZm4By9890rQBqHCmQ6CCwNeWKdvMByazmwjcDYZxtqeUXIzA3lJN"
        "mZq0MpXSuWapXKekJuJ0ddJMK5tz6hyh/jO5ITTk7rC6zzBrQZT+xBtHaIyKK/Tp+6hYGrrCfOOJNpoSr9lVirhv/fR9V90+"
        "VurULuRvjQiMpSzMYK42SqzJYHnk/VRHrdXFo47UXt50XrGuDTO/527c2XpLXBK+Ii2ITXMks/lxSzZfMXh3s3/y/L856cnz"
        "95XkCmMlDVv75PnHvrjZko2QbkWkPCFaLKUpAwjzZwVkPDHMpuId6GH1ILiotlJ7UmKlhmmIMcnqzalZ6Zb1Wr0aTLu/YZAB"
        "cKlatYtHWn+07TadrH/8lEw4VE+AyppDZf7WcESKYZOw7V4qr3epUO+SXe+bW7fNKqadHVaAb6v4w0d3m5ehAm/kJA2bl1H/"
        "0CDuwyqJ5nOqoDSfKy23ZpZbW5nTnt1gVcm3t5bpStTFAUz8wSpy/Nm0Jj7wHNLNaa7qjn2lXNvebziThpP4BzvFG+UnwxJb"
        "olJLInza7x8YRl240yClLi7/oN6kzIrIuvObGdtqT1FoRhe01XFX+QXrvL211QNhwvjEG8QHa6tkw+jA6FVyP+z1ZTo+H4gH"
        "ZPYIkxXzzHEx/irRSNEdtHnlL9TenZzK21CDs3rXfsQtHQjRFZ3CWJZduiqiC1Qz1ybHbjD2wJqvrqGGgDhvM2NWsIY3hfNy"
        "Xcdc8cvqd54cUA0qChCVoBalev0qH9aa14B/qUXQ2VtIOYRkj9+ClCjBXpWp6+L53XUb7cqcDFD+dyLcT9iXVIkJ3L1nPCIk"
        "UUvY/5zizOcm56w7r9WEmxvY2vFb4SEgqVWeS1Odjz2f1aqOoaWT3mWTJCJB4tJhrX6Knl9qz/N2d9xZoXF8iNe17CrL9OqF"
        "ajW7Us5QjRSsl680VlfeaDQvv9HwrtbpSFI6quXfWG00V65Ser2eV8hfsu8G5IBKLDfnjkmZalZfFDQvXW00V9f4puD1tbo7"
        "B5T/e54F5MbAh/2H8rqFnv0efiVAFTd+srnaYsr+PeAqbH0/XXBaivsZmdvtLWRrt7jCXsI5feGmetVq+FFGCGcE8lIftkCv"
        "b1t4jbJyEjXKJFa7iRNmNrCbjodDP5l6IDri/VZqqteBGImP3smzn0V0tf3TjGSlWmkjZJC1C+R/todnZJ9Fh5whm5vHLKMz"
        "W+vCgOiMjGjyRqcjFX30ykzFuRO70ddqI9NePo8dK88hnr/m61cal1YJJZScwj9Rvx6L2a+aLsv+HzhQXU3B5Sa232UQ2a5+"
        "ALFt0yZnTRwYWHc4I93UJCy7a7Br8kliM+TbUSevtCE4YIWWVldUU3nqUoRK0hMJkv6ubqQIkqol4TESZDt79rgAM6cK1RCl"
        "VUxMfqB8IWONk5JUywUIF2icIDRa1t964BZ2yA+7DO3d1HjPEncKbQlkireW74eId0obI+9MN6s6o2z9qKVEzjLfaMyVrype"
        "a7xQCct+pyF4aTWoR7CqwODwzQhnPoZhEUKjVEt8UbrFG8IGkJxndTytS6uXqMTMbGlBC+vy7DlIaP+YkgbQn37+3o/XnTYr"
        "U8ZTmC/EcP9CJkvL+/zcZ0CaLyxuLWrDEVRu1CcN2f7Js9+DQEN5XpkJU3HwpjmT8qcAtDylAsY9IORqnav2isdySK3IF9Rh"
        "7IMsSJT7K3y8K/xnaZnhIMz67yKbgA3latQS2mr8IkswxsAXQzMix3imAhkaVG4056OgVfBMMJIbTA13CWhdErsbV8p5j+ut"
        "jbayju+Ffixv9+1VQecAnvOO5j/kIp48/xG0dfyBtA3YJ10aEFqf/Ahz28IbQgf+HTt9tsV+MvadfQCnj7Wn3vXlkdRvmm4i"
        "8m7ZeBq2rdkgMwfjgh4VlcIpG2styepRmjyqFHkzipelJNsqRCCf0VmYAXiWXAH9tm952SFNIRq8fz83c1rFOzj+ACcGUKuz"
        "0lhp8puVCFdETCab7uHsYhPfxVODB8aZHH8Clf/dE3sBgIX9wuPAjQPf18Xnq86Kt4aDg7QNlQbsFY9QXQazJj1M0Zme2dxN"
        "/FoWHzCtaowFe4EaTYa5XV8TafYuNi4AxUtKbqE4u5y+ngNylIR0GShWPHf++M3mdW6LjqHgWpdWza79Cd41UlOacefPJOiM"
        "oXwtBaTOj1BxIPmz2OAXYFYLeUgTxLJ4MwGdFUeHqYXJrNA6qUyhdNq2FSzNHc1SyUkKJuVlVwtlO/50s9/j0l4blx5rw6+b"
        "To2TlmXKEnKn8h1rTZ8g1CHjUw4cjTHLrG27oY8aJVj5D8UccVF0vgs9TqBr/rssMvJTO5erlOY92Rpuyzw/qDenxZblN2cX"
        "xIPHvLE1+KSF5fqvOmtWX18J/MmUPDFCt9cFBpeNCFsY9GuM+XV2Dcl5eEJX1nCEVPOGAzsVRCFjU3RCXHc+nIo7cMfRfiQc"
        "PVMW1oSWmpiXBoOBykA9i0hvjaemY2ijgy02hjpysCophIg09PAaChkzqGmmDsc+KrGhGXqtS0QgOf43fC9w8vw7Y8gT4K3j"
        "DQpifCQGP7OEVGe2DR3vWGA8iJVLeUeCwojURqFEP0ZO/7OnEWNE80qG6EwL0SgCT0zH99EMGrHuj6EQVvCE9MvjKuuiDZTv"
        "tPbxIa9oHjD9sw+xkmxZTE5Z0+nx06zYrOJz2v1YEkjqhYhpfhSyGz3PytvQx0BCFY2hblrHv4C0J+PjnyD1wQsWEOwipybI"
        "DGQ8FbSmD7LEb9vQfQhc1phq17kruVqG/tXv0ZtFZQvOCE9ysMgJUQJswFX8sjEgpK7BPhdrTY0Be5X2a/z0+sBPSCDQr8GJ"
        "s0Ceft3ZqyauPdoY5MgIJVSCgFVUA+RyyKcRT0emNoSSQLw9YUoxkz7l8AAZA7JO2lol8C2/I2AnQNs0mxlSdeB3xBC2jC1s"
        "7S4Fu8IZ2KvAuzSUl2kUuAujHo0hnLfT82NKref5MChOIDTxhdZpk4aJrq5QYtzHrfShXLA3T579GgBSY+M+xZBW5JCE35ee"
        "Xl3h9gBm5md+1SIpMmKMSaWho3bvKq0d0zlzNTnlOvl6X2Af3mOHjBm+unj2exBMCFBxarNPv8tqZhjtOzmBJrcpJXCn7EvR"
        "/sUjCSfry3vQ+YdsLIHgfAS9zso2DVWq6w1TmDdJtRbYxlLH8Br7pWSdAO05pV2HYa+VChS6WAmUTA7FG3upSC6FtvQoCtq2"
        "ppFNKfapHGEvju2TKpG+dcVPo3M3FRuucP+n76N024uHTv/4A/iFRxLxrxRpUJCR++MQz77nqlFpNjFM8f0WwybZWXmZs083"
        "iQxnPf+ChhkfhX2xHRjtpbrMQZM5mPIHTJRtaUuQgXb/+JkDkgTtvwc4rsNgCBIHQtyCTWxJgHwK4d+/xepYhKU96ZIfhorE"
        "ZErIDvfm96O+J8xCQHxQQKJ6YTUPJU7v5PiD0AKT4drqBwDD8b+FaB3w86HT/Py9H67KvcZSJkItRKMPnLw+AQUoOGW/Rd8T"
        "sIurQGpaICE8AFbTnjbc079T6LdtsDZC2jWVE3Y/vMBpPAzM5b2hl9fq/h1LnIZ+JF4s3aIEDUAbSQZN7UmENa9BsUYk9qUC"
        "NbcqleJ6iw63JqLA/tFquddMGT0LBEuH/DzJZpLA0Adubpkj3sVbCrRRttSN48zdeFco9sQZtAm+wjXrjGE6w2lNC4Dkx/Ba"
        "9e6wcLpgnzLccWKDDWEJQkM7wu1LqLl5z3ynbnsMekLvDwrmZ3RLJN81mocsAmhCPHv/UDxpeywWFLQ8bFdRreqRVkOtja2C"
        "Ege1EE7fDxmrEXpHPuL9rDBROHk8i2JG/HEDeNkPIqHXg73HbzMjuR3FtouOfxM60AOgzIbjM7NCsybg2jx+2pY1D48/AkmA"
        "8Akawx3/ZFrQFxIgFpPREBDwGYSsIfFaH8bzdIc57aQnjFNGRYsnup1w9KzybUWpQVmZwrdMBNh6s8Jdz+hQekw6NG3rlI1K"
        "qSsfsVNLdr5WFy8K7aNYrG9BQClXWlt0mbXWzK8qtXWuhLDSolTJ07Kp1vxBioYMEVjoEi2BR8vDzC0d/wS9gpWyx1pCFnGT"
        "PvvVZ0gTbxBtVwIdzX25yOaea4ZL+eQq700lvrRyvDP50zplg6RyUas47C+0U3J8a8VQbP6Mh6LEMxzE8d+fMoosGZNGAnvT"
        "N+dFmlAYTIUlI5zoSZB0wnamD7NpTQr8by+gLZ5I/9eoVzFCbKkc0qyoUFxuFIyzxB/I/U/qFem5RvY04iykj+Spr9xfriDH"
        "2u3NqDik8cCkl8hmGGaZzHYYBi971wdhrnzOj0/m01Wft0/gd73MctFDSR0N0CDc2KurWyhUj72yUA/E9GwU9o7RUcXtQiMn"
        "UAMN+gmwJf40R8pz9MszIX5F2iKOBzxVF48kszIr2yfMhYhJvY/XixF3g046Tp79si3o2zJimvU8E50JETGMKnnoZYPwS7p4"
        "3Xf6SdC94fazbJSuLy8fHBx4MG09fBQTD7Vz64tHT2auw68Ubri7rYEf7btOEgxuuFEcj/Ctg7uxRW6oEzwym343eOv6sr/h"
        "2RaZVY4GkAf6qO3cWpcSLwnlTREHzJL25nk+v3f38Z1dK0DB6hp51kdpZiBdTGg35kYIPdsHhXKkqypJCY9KKqfxOlt4ayn0"
        "Id6plvhoMb1TGI57RYK+kio4/ijx+oH93uSqN87g+wOroebXfExFYHUqfVoIfTTz3HjLiW0s4bf5RAW/61QqZ8cklLUDYvdt"
        "HaK96AWPFVXOaAW81nPMRHqhNfyHGE8xk479EDPpnOLGW1xE0fsxNWZ8CsCOg/1ebpTo6XZXmDEg0mYxHjhlYhTJFIGQeC9G"
        "eVSkyKassGuqJ3IFnGvWibkdV73OouLi7WkOJqSGHXZhQmYL+MN52UG1/So0UnxlQW21+z3baoZNusSNjGCVBDbBMHji57qz"
        "55Q4seyUvBzo5F8ICCxa6hhesRmWbMoqnw4sXZd0fZCrI0gagyk3/o4Il188qtGl2G4WDqV/W3Gz1wTusXlFOBgjLn9w/Ax9"
        "smBQLPSKU0O7snsxWk/h4ReBAUUM1Ppszwz11auOrwgAQD4sMJTtpMoJ5JWVur2+fNjmbDkp6L5tHCup4Mzj04bwmSa4xB7R"
        "KVJZ0oVOEzcYJMyAaeKc15ymjM+oVoNktFrUA7L1wwiNN0HyjMdJO5jVPefTH6CMNZCyHazchwKovPAk8k+e/TZTpM6TIi+a"
        "IeFp4cCOpkCLsmBKVJBoD/bEayrpB1vrWDpem6ZUgL6Xe9ae9ymkQ1vk3Bfl0bsH4n5UM+NLmITCjEJilhE+tMxoMqysEzGO"
        "0MagOiSNrG9geiNgEHwaG0bVQ7sCCyutyyXqnTz/70I9Ji051SDzkZTopXiOFpsOy05zgNfinUivpL4XnceBPAewOdV7PMW8"
        "OaPreBu4au/xJVRahNgxKbCEoFPqekvmlrve4kF2Cj7k8S7EAJE39TkIknhlBnjVfLAwPP5wEb9XBPpZHikKP1Uv3rOV9uCA"
        "IL17mI+VzEYFVaF4hRXqxCKV14rtPsqCUc2Mr6vD6+6VUTLoxqRRqiiq/ySgKVNp1gDaguNEeptPPbYNIsJnxk3OwbeJxn4a"
        "vIRtFI23JWiY0i1Oh7rJ51rtIBwAcWMrNBmEUiXraphgVOsO4jgxKl3HSpRo9gSfRh0B4A2GTJeDD3OBJBhiAFpEJhG67M2q"
        "PDdmWFr5ECix3gHpjVzKOpTQ3JKTxWwDaj1N53JDimfbXEOi95OpK/W61gnUlK2SdLk2mGWsATW9t5VQrWVnaxP+eYQEOzv+"
        "BE7zB2NWRj8ZTx2+ZVkn1dTPSFU9JOhR39kWN/YTuoiCVCL6h37U94DZe417+fy9f7w/9un+5NLn7/2YaPElIdxpwo7T8X6m"
        "GBCo9Caqz+bVIv2aMMqQ9Whm2KqAVMtSqTso0cFDngHmgyK5J5bv8buP3Jm4eFlM3duny6gIw3EDM+Lt2ctRiv5YIqYsdZxj"
        "M5zF9QyfNm9czxIjYkLW37h//OH1ZfiLvw3WTqX9x69fVr/fuWfmms0ox6tLdEY3eGPIijoXj9nG1mYxg8/pBm6hQuMbtPoK"
        "Cvxatb4uFavw2qtS9Llqf5bU2vTR/SDbOJi58DvZwAScQjWhrbgz1fUvHuExz0e0sjwPq/BWWaJGjq4caEGrYlxZLWC3nZKA"
        "VwBbp6SkUgUdLgkCwBgbo16YNIHRXX2RpljmSkpkrqQoc5W2RLBbMR7UpwxHX3jjegpQctuZI5LU4/S6tCnNqkgZTq8mtqxZ"
        "kYlPadWLR9t8ZbAqnO9LV9m6yRSovWqPSD802Qo7gnbUt8Md0bahuZy9oH78dP9M/RjtKa2vngh82Ayy7bJj7bH4oGxu6HDt"
        "GUmlwdJm+ijqcwcfeHY2KjBkHNHxQmvIoo+ULCl1kpIl+fBlwtUJnF3USbJviiwp+k2WUsinPyATAuHX9N3lOw34582G8yYQ"
        "ggbrUDOkQg2Uc9+PnP7xb3xD3GRKzrT58YPbYRK0M3Rb9z+H7Gyci7E1YtlDAvOhxBz91UQWM5VR+pmBypaPnAyzUa2m06WY"
        "lbHUYfQKw3qaoCxoic1RlVWtCVu4Gz5+qxz85tRrpwZpXFgdh6PF/YLvY9CVXvrFnsfQ+xd/UBnKpCyQybWSu/JtJcjVXNhR"
        "whXDxBuRb4wGmlcB6V5GrfyHeJ3N17VNdlAjHj7K2m/q2i27tnG/luI2TY+ftvt2ddzEFPa5NRml5q0momnhZIUzzXtg6EI3"
        "CGDRIRgx72e3v6mOB/UCE7I7DYNBp7IrVYK8vNClIvRGbxLSMelhymbhsTp51A3Hhtlt+6PdVlTZlVXKCtnhyjnUxp3fF/ZF"
        "eGNLXe9YTuRLtNgTwMG7cVfq2YxjLq7IRQF0JTNBNweDQMadbKNsTqZt8bqJH1gv1v7DR8LbPcveE6mMMg0/ihKN8ViqG0YV"
        "gQAMp0GmTruV2vlmlABIItQAf+EgjuIko2Pw0ldb3wJU5+0HU+pQ5tVzj4WwNetssNlKSdSACp0AiLhhdNMDeZ5ikaiHFKgi"
        "wH45Q6wWzhjaOGlLZbzX0+6eMhSs2n26zEcLaIyUSg+BXFvDkENHjJLjToDzVDlwaVYnXtvqrO32jghVoQZg4F5sFiaiPRjD"
        "D/1G7iHVrRt+8zkF/f5hle2VHb4tyM0vt0e8RLs02gKwhLYTMNEubM6yWAvYHlWaSS9GuZHRI+O6GYTBOjoE4FzSfrr7M4Rh"
        "rvuz4hxpH2hY2VSZ5Q6KYAYuFF2f4Th52SgBcb8MWSDPCrpzKt4mfPoDNJ0DduH76zJEEIqaPeEOt/gKUroqa64Q8rOle1yN"
        "q+SozE6f7V0rcT+3iFs25Uq72i2b7UKuxGmc+XYENoOYLrktcuthvL8Q50CEIYLy8mTseOiXNEmDmvVAZsBub+UwOQEGY4aG"
        "ppuXA3TWadcWGh3spORR5EuicdJ7YRgbuxl9JLmcGHERbRmyfIn0TnIqKRKy8PjnYxJTLx6JMZueCvauUw4esBHx3X2Lnz+/"
        "TCuGe2Rx8crPjFoJntH8Muj/lHaSBtWx4jMLOYGYp9QMVrbHJQ0PNjkqLQJF5oQXljHM/mdfQMqw9k0chSIoOl+zVOCEBW4o"
        "7my9dZ5riTtZ9/RLCWSoz3YlAdCcNYothji2LiK4Vx0EhOcGAN7CCZ0T1pYrzoloi3NlqT5RYY+RNcyYBBRlA5oSO4gJRSDi"
        "boiAG3wjaoW3Vc7NfRU9ixqBhezoVmToGoXIVHRog6z00T2zWCTy81wrK1t13QGl/rQuO8rWz3ylLqerFUTtPrLLttMMHA9l"
        "FSnc4wdLdymSuhV7tmXHnkVyJ330mYVsH32ajFXO33wMm9ePokoQVcFPxifPf2cpS9XHy83bxu/7+jcMp6hmfBQ7cry6OeE4"
        "z1C2Ggln0kOqHTtfGRksqowMTldGBqYy0im3CaRdmQuxV6khRFweaGeds4W0kkGJVjJYUCuZb4n2VK4lsc/O2BLF/7PaoU19"
        "xlYm6S7Ln7m2VDq36IxGczWv2RTrkCvGOaUCywFhcIoDwj+uSs88xCbXP6nQ6E0WVum9lCU2028h6koVXzkJFtjdsOHIYXor"
        "yJkcGDu6Eu7/SgJkiJcWyiZGoo29Ra0DoJPF4nYJ9Vcw6N4n4R7NkOAXOrCFtN0U+MvAYi+32b1Wwxkxo7djt8QuudgrgKQG"
        "XrGVkfY6Yjv/Ql6ioXhMK7LPBTNqrhEphnpsWFF1874DDWd7Mo4dN8OVGbJOxh4UeC482EuUJD0FFKIFiZC1hWhBV0+NFoRI"
        "8G1/lLJHL9MnoOkVUC668kh22pTKuNY5OK+2/JXWlSKcl2XKbT+FhG0A7PLOKbCbsO4Uot8UnJe9KPdl5w8tdBbHg6uW48HV"
        "F+B3UKBr4SxNov6c68EX4Cvt6gt0lTYRTzRmJQGOZpV8a567RDni3IHidPRS0j6cRzp6xDGHT5eQRBdnE5I49u5Z5SQRB9m1"
        "Yx4KQA2hCCHbnLYHSnTOB1GUIM8RlB4QhOWykhGFUIYfXCT4IIdpxu31pyWXWDNoiCVKiiv15CeGI/JKqbCHhyRAp+jmxQVK"
        "I8YNHhx8f3QPTzzGfaY7ApZY3l2+40izKryvacrkN3UyXcRowaV6imkc6F5ylF7I8/W1XsllFbeE91+SqQc0iGxlz8NfJk9v"
        "1Ytc9W4Gl603JzY2s6i9Eua7V2GGnQuYbHacxAeyZ31JI6uhqKFmuadmmc0WFmkS14Ln3mwSF6Fnro1K4nVZvH0S90TDJdOz"
        "m5cFVKqWXgudmY90S8IRF/fLXN24vAcuhiM2t4rJJeefNpR1WRKl2GruHMGKqVszXvG4JQ843eYq5hx28Xzu3KhJhWk+aAzj"
        "loDyfNFB7Cgfi7DjAvNXsuQInhG4xACwVETo0KmkiwSN5386clbd0jYqVSF5ZUhB4cytK92EeTKFJRcBeAMvp6HVnvAf45de"
        "SMMKk7mfsLzjj+Tk2XMXz2exxTetFssvqTfoSCsNjGPrUl6WWiOdwg+z0RDwZ2OCSmU9uoe3ePxZom8palwcYQvdGacZMuOW"
        "KFxUvACiVjY5SV7+VhI4haM3VOEV5RQ2DA1sWF0c0VooMd0CBSX+qyhoo7iwhAKEi6hfqtq6tFLSGCSer7UC8g3LkG/1lISS"
        "DUBJcI5ZWl73YWs/SvQfOQ1ITgdSyYadB3ktxIotxJG3+2Nn/+T5bwQLfB7WXLC2NKZFkGcby9tMMzfRmcuvUrU/gh5dt615"
        "x6JdQhmjKqE2eNQhYXPW5OV9Ak4wCMbQm0Qk5drcKwNQ/gbNcFsnVykjLRKiKzIlIcpBO3mePTkWz7LB7pANNy6tyKda6DgH"
        "ivwTukmNesaLNMRb5Ht2AASeHcbiL+l9lpQVbFmVKgqWyus6OIp1BZg9zvKJLgZowgg/ZUrot0MfX/mhV6gob6WjGUKrJncs"
        "39Tjjhh6oz5wHnVlviASdjmssITcYHYthm4BOCXpe9OPYSXwltd5Wa4g+7fN+/bjR2ps3G77Gyh1l+tuPCIzd25SUFTdgul4"
        "T7dgcsxDr5UATcz6u34rngS7FBJI48WXzz9mdRFEHoP8qeU0ce4AW8ZsuRuqnTRebFQ2xZhEnjEyi2zYWZWM+xnG/OkP2Nsw"
        "vkL8pS9sP9F0g9anQS43es7KUnNlBflP6ZoYZwFtQpwaZdXtBRoGndCPdtN2nAR6ZZah4NkB3bh98uxfIvSk9MvM7IXOOez/"
        "AewFIIznmQMy4O/wa4Fiw63xdJdwiNHynnYKToj03YEf4SNk+FO30UXpm9btoYfpDcfzPHwn7E8CP5OmzzvSpOPNOIZBRRIn"
        "OW6u6XNcKxb5aMXiAib6aduBf38YOsvOfUSpCUaw7sHXJqLiIfsAw0c2YzwS8TF9wF6ATeILH27sTYz0UsDtfgykEBsS71QJ"
        "RdsYUHG8D8QLV6h+/Is8cFvsewWA+3DkHI4d8nnxI+GNhd7LwNkaYnt9cnFkcfwVe5c+8x3JKGoCU7EXJUm30E0h+m6C34QJ"
        "1PG2T/19hoOK5PC7c6kgAxSlgrIypnAgYaWXMn1+SZrRygC6Wl4YVdmeBq0RPDoNXdmA3LPkq8tFqy59dyQylds7JCDa7pwt"
        "RZXzD/JNhfuuuaSi222UdXYeAfCaBgqLm5OUN52la/Zlu+MaVKrn+5Vbq3/8yRD4j6nugjxV2nyNnAO9I6E0l5NZlfJf8b69"
        "JjWxEosUDKbSSoMpeqrtsXIl1axdvlibXF2nHmHzXfgqLRRHXSqFP8JOEPEDtPIWAzTfhrLwt9ieaZpVeeUPnE+qJNS5t/5o"
        "T4rG+6dd+5/CeGFkZWLDdbuUsKsMRs/aOntG083TZ32mCLOdsUsvH9iLAzHM5LhH+Md59vFUigw4/UASJxYzCNuE0oFtSkUY"
        "EmSFlfWx69RIKSTri3IGT0zX7nVXeyizYKtkPismw6TMPBe4tex3DRhuaeN66FBA6xsuxfNev3gk4heL3VjniCqAuq4vh4JE"
        "0wYR+QblXsjUAU5DuksetiyuSyef0XQCxLdm7p3asDlf4i9r41K+jUtnb6O5WgBk9YytpJVsaVrFlS7UKqKBXhIfZP1cozpD"
        "twlbjx5/6Hfe8tuMIui6RY8tAi3ULjFzOzXuRgN+MjKTbOxeJegGpVmcjuRuYHB7joJdZT2DLy4qMJist2ua2tRnhxJOGa13"
        "gXkGRMvTS/jcmD/5bc2fMGuVd8f9XoUl1Isybq1QVBB/PSqPRsOoA1nvqnA0Im1UFetFvt4oeyAB3D8SqRGKAfmwEngHQNFM"
        "oYzAomWuWNsjvqLA14lQ8kKVWrbWajhh8foMqrfNV9TFyx8okcWjnGgDiQk6M0OtIfm2MWUbRNstg3Dmax4QsN4BmR+gKF12"
        "ZVYCxkF/6qrm4aM+O72Oedt2/EEs+pKNgMCUnLWZTUNGlO2kMEOLNJPBjKG9pfE2HhEEtCA1r6YCiRVL2ENWr1vPdbRaq9Cn"
        "eZlmq2ZNY3HTK25+PwTDUTZ1hYthIZ6owEE/Y/8o3xlTAKHvsb9tdsUrJbQOyjD8EA79AfzYcjPgGSKueGuFOtAbTm3k0S+L"
        "bajY8BQffJPa3icxEL0wPc0EDdZuF6Eoytbkv5Varz4dB8oHo97DB4sxfwc55o8m4uLRgdjgBD82eWDseGgQdYsm9LiyAtXK"
        "dmmPO5//1d/QLGMFmZMlYa8X0Ets9PN4ymqPB6UukP1JHHZ46vnnwnO/lRyjFLosXRIPMNhB8QkoIpd+OEp5AaiPXBhsX0x7"
        "DkNgLTFWv4pp9Xl65Cr4YrF01Hff4hy1m5fTTwRPUoU7Z3t8KDhZLofLb9Dx7NMFJ6sicDmNkzXn6h1nPPMjDjdPL108/pZs"
        "eslN+oXSZvzBIG4LtwgjLzgcxekYRK1RW25I0/SDUd1//NZE6yOv7ad9o4KIzTxEVyPlXl0BtY28ns9ChcJrvVIyhMXkIHtq"
        "RfLv8xEMQLa7I7z/L+5OyGpKRP3ZL8f0gihi+b+ZJ1G6ocXOuVE+d+DVljOKsAWfGgcfbDEEIu1wyhElwR86GLO9hZ7QDP12"
        "Ep96FyX8et56e/fe3ft3tyiCUMcPB8COrjWcgyDYx5/NKw1nGEdZHz8uQ8aTsZ9kQUJ5qytopBiN/QHkra7Qgz9xczVEL/S1"
        "MI2V0K/NkIQXP8gUG9TwObT8X/9L5+jybAn+XRX/Xlz2MjTOSOscoTcVzgOvAg8LrOCyTgHwXufouilM1DUBiw1KzepBNK0h"
        "qotOjBSr8eWyLJiGyyKqL8VyzL8hBgEQjkWGTnwLjpFqXXTe1KWndPUif0dRrGQZNIyMOn5SN1Us5qNUqVzR14cC2Db77JfO"
        "F0eDMKu5S/BTPUsTZ2jZVQ/ULMdZ2MA0nQnvCxGq6Oko1HhTd0BkETSNhHdxWgQ/PrMsdpg9Uc/IxOSU66kN/2goDAyPn06l"
        "m3+0XChT2mHzfGXXocAl7IJYuGBE3Wzqh1SRlAhmGAjjzbibBy+n5TbgEjTQeiNY9UJQrAuqsRKvE/bCjO7Rm9cKZQYYWU3o"
        "GNBpCBYTjwnrxdJA9Y3S8DW3NGGvG1hpCfop5gPWR60YlmL36ugahSMKYQX0nImZGNbo6gpy9hjkbW3FbEjtHQP1dttzJIhu"
        "e4lIsKteQCqKPJdhhnoAmZRQBZgNmGKoabDfiYdvijU9XESagKZbfqQvqG7TpYKK6CgjqQ9i7g62/w9FUj8USWWdF98PCWD4"
        "j1I0DYJutn7xSD3la0qXpkM4RG+soGl6Wq9LlVNOFj5tYHgPApRUh6ek46TsAOWY6IijedDvI50pR0eZ5dN7WvdowapWBj7m"
        "1gwyoEqpUXtIOrrCLPK1+MYmSRWEJGBORWK+8Ej13o8PdO+jwjxy5yXCk97tsxJmsUxsEoxCRUw96REN4TYFIAtHtjHire2X"
        "gEIU7j0CgXNEe5OQGAlb68RFDARdKtNs3EdGYSscBEVzYa3dIG4COFMoVa3eEJWmd5HmsK6dDauBCwrbvnEtoI0gWdNwRO2F"
        "XtipU/1t/LkDrYTXhIG9VP776CNDGP+Kr3zoTHysQUR1P5gytQfKSEW3IUWEz6x7XK5uMZzb/I6nzaGga8gL0TcAYXrGGfnJ"
        "voycp4WkBLA/hZsMu12MnxhmDYc8Kyr8z2Gwul1L4aUStMYLfYAwIvfC9K0QWgqoXl17aXStt0pTMprBhkQojM//7l85vAEk"
        "XZdJ/4sfqv3dB5aiKSdUZeiT2hH+pLFPLU4pFaM4NugbjDSk0+HMKYS8g6qkHbx4hFMxM71xGquFWwonLS6y+phVGqQlM/RM"
        "4gjHJUbZKos9AszD+3brgpbETEdm1vSMXdVsCTHBSjh9pi8jFcgh9mjj5IWRbImSYTxtP5r4qRN2UHIVpdE/3TJnbGgJIUZX"
        "2kYojlyDFbcVioqsGkSEgpBQe5qOFEWR/BQRn0bDjSj8RV6oM9Q2sHmHhcPSHiGzQkfdjdJ4F753ScLYncZTVwWkhGTbMT6+"
        "x+ODWyupZz2765C+VLCNG+RdFkorFma0vbLjtY3AtA5DytHlcO/VJNOGWwum4t7Js6dDtPd6SlfJ7ePfAS+Jhn/qHR5vtHUQ"
        "NhByse/qMpd6Zt8MChD2OoU7aZ38NUnWvd9bZ4RS6zTIcRTdzbqN/IigJxoIPR1k0UO2QdtnPV/BpeSl4RKAwBdosjwu5Lox"
        "RddvOJe9NayyZV/m/7TN/jacy421l4WJDt5le9TepgxvNrekfDtlWNebgNYFjuXF2LaAhjnYyYfg63VG1naCb3FVsytEVb2v"
        "RI03qipMs47egJAuN+Apu2OL7DL4muWf4Nfbt98t7Ashh0GjNk5CXy0DH2RIkMZwud2yPYO15u0ZOMHrji6Fb5RXZdBRa4n3"
        "vlZmGaG388UjmBy8BAIZavCHj6YUdKtgJO68Jp6GvKGhmr0scIa3Zy2wsVLdQzXvaWuyO047u21UrvsDvNIM9Mx3D6tPfmlN"
        "6/B3w4Siy4+EK6dc0PnR9igfal71085u5zEHyt3YIMfU5jD0ML8yzYqqvTA62ULvRcLgcExxf38yLOwYdHbWPZyDSSBTTP+K"
        "3hTCJ9Ly1x/dtlEKD87wF4NHlvEMZjXYZxx1SmMjtLIoRukeliEUq0vFI9+kZxo/iUTczQd9DCogrHEMKb7PUWdJ3+C5qjZG"
        "38XtyM7gDFBnUk4pRFJzBPlD3gRBqiNbxOhNnoTPfoV4lq3IcCQEueCnpNXVybPf0SA5hqtIYJfG0hGVUHZW94dWZDK6Zr6f"
        "KT2nQzCGFAkJw3uymyphVzYQtqkqL3/WFkem3cNSXIqHyTqj9JIYhOD93UnU2Y0nQRLh7YRrho0O5h/WqiZOI9jY8heh2Mcg"
        "q0/8KeorUUP08+IBc7MxLT9anOCWESiaOrZxtNCXLbsoOoxq9bLTqOG1kfQy+V08M3XvnJ+8E0osOY48J8IfZJviNhrnEOcK"
        "w0LqCeOQuLT70e+32Nxyr7cpA8n9uUk6AVq2D4NDTdPb4zSLh+kuXkYkIrA18316F0Je9Sac04C1B0dJMCluQ4tcrO5YW9Cm"
        "GlgdqAX+ZWIBHSp6LFLPRy7+nJcM74I/Gks7xBLGEzusJhcmOCJks9ql5E7vnCQDNyqO7kwEA4Ap3aLvhOjgF/Bdu+8cWsPm"
        "XYqv7RqOiCnjfIU0crBhz78HEZCyLTgat9QWHMbdXfgehG3AZpMgzTAuzG4nTFvjJA3ow2ZgoPCCrOPboXxB/5NIslgZUCMi"
        "hEWM1Wzml99YYOhVIiBjaV9mHo7uj9t9m2XUNexV4JeNeXBY0d4zIVZqAbMPcsRaxuzPygLg8gSZIQirlWbsbkDFNiNV1+TT"
        "j5zh8SemykystFI0bYeAa9lFCGt3qEBNp9brldox8mhTVI8too0ifpezvDK2VbO7iDeI12P9lXXFbiO21vQ202il4bKvfIZK"
        "/UYWC9XKr4I2bhtmY7IjVHLDbVLBTaQKzlAZDcWVjokC0TLphoBNs+hJ0A0StL/dxQibeQ87g7k1KFqn7UonjGjcdC3QYH8e"
        "Dbp1aTioe2t6V4Tm7oLhCUc6i+FylisY0QJ6++hRlLBcuuke5kCdxJw7GPr+CnI1MvGS5SNmNe/exvQcYvv6IZ7s7K5+4OzL"
        "jSMVmbyKyEF0NEKucgWEXdTcLUMOcdwvXW6/4XfR9VC+bbVHJqThaxQawocsk+MPYmpG+QSqABH2BW406VOopDmKUZH41Fq3"
        "u9a+0q5uDfdMRXP/6ZzzmBMx303PiuWmp7li+9JxvpjHHlJYsbseDv63Zzdf5rXH6PsL+e8x2nkhnnyEY9SVesUQZvbRpHuX"
        "Q+GbrPxpqZBBDz0KX6duAEUiLJryo6E2rAz1peMXGQL7Xo4H6QTdVLm9ny+Qwfn4mhZ09NETG7+scvMACwJDQVKQeeznVRqK"
        "SoILoWPZWlldmVfpElW6ZFeis0yVdkxrMz8cUPieGzR65Vt4e1/cyyiKVkHPcn7AVYOl1NQnKoRO3h4FmXQbpKto2ih6V33L"
        "5TSoJ5eAFikOAyDeckdw6BQYCu14KQgjtRIygJxBek5KYPhvg01Yivr16Bh37jcck6LuVJgs2HwFSwjVc3EKJ2FwE/ZrIItk"
        "W87oqLWhid0bVs1zU3ZgG+yWXhCFFzjFvCX+/zToi9IgVDOTPuU/Pxlq1rVjucWIESKGBcgRL9D2yo5Fj0SqOFOG/luSKCtn"
        "hmrG99uYI+Z7XrRtkpNOdy3HVoln8ywnhLuzupajrmwfGQxkta9tCd0cJ3KPGZgX6UWObSvYk9k8txz8/OJ8jjperHs5Yx5p"
        "HDkLR5oGaa5i2E3AnCi/bRjSHifoFpq9q0DP+by6oSEjHZ+ari4gyT6+BLTc3h7g6tUiOmNCkxsBc+B3HiFzhvfe7oprHCer"
        "rZKwjg7BjHF9lTnGA/9BDRLRFyoGGK7V68alxp5USlnb4+IRACYrcUBrsiE1Uu+jKrKG6KBJdxVG1lficZJijXW7RhiNgUnA"
        "DDJ2/MNHIYhuPzfUMUJ1g1d6e8bViTu/qGmO5MpHSOWWQtfsHFNLklOA8I44vEmY3XbbAuy1OCvFkOqHyjX9TcctnDgjW1ri"
        "iwbP7ZIgpgfsGYzdjKqofm9iOMrn342kKakVRfEsz6QBdGLxSl5J24E0tl1SyDruna8/xD9/9u438c/bb76LfzYf0Netr1OR"
        "dx5+A/88evu2u6MjbCQUpKVerwhdoWJOiEiKWPg0+/akxHW59pWV4Bs17SzLzEDPC2k3SMpzUXQ3cugp37le7104Fa/WDOeR"
        "BTPqOT4kjSZNb5H9SwXfkJBU+kyDWyC7ftf2m9bzSAtadJkmbeRy5otSIzakV1HKhH879ACfPRkHUXtKjPKVlWulNTlsFhrF"
        "AwHs3fanZIUMkvGGaBTmJUSpFggFh9KhGm6+tTIrXz1Kt8SHmFmwzbZchUKFYjixbsEdXMFSVM6mDAr2im3c5vecAz8Bgtn+"
        "w0di+74C2MMeJxDs0pq9OIbxkFmlUVebSM21vS0ZkrAz4xGRCn4L8B/OO/ucUxeJlSPNNUgsYdl8vIOIXfZkXGvyA3n9LMXY"
        "O8qyrZWUtbipL+nRA+FfOugVzthHwpcWvxSA9iVhlP0YUYEZiMXmsGB3W3jjW+FVblEvotIfJoGHj7YGeEV4dkpCo1X0AYMA"
        "PyU/j8dPQ+1ekUJP5wIYYcY9upIenDz7KXq4Ec6uPjF8sbzdp1Brz87kmgNRHg+owjmHHRSjX+mZUftl7It1fCA8l8nvu515"
        "MRX6Zzht8b5x1OyKI2A3QjhCc045G0pgMGnlVAnbKRZv4eO8ATLDsthc+BFTb8Zj4FLmO0BUEwUzhVLGo3G7DSz2raxg+LUl"
        "DL/0Y6LmlfqpPguE8yxh54nc05I/CHvROr4bcNUiCbZeG6v+caJULPAqDT2EUEzLBV+m3b778M7m1t2vPqCXaeMRXlPTU9j2"
        "yfNf4zUARqHHRDIzlIlRMMYLNkwXVxofo6mNegx26+HDr35Dt4jG0qolNJM2W0BzaXrTViL0PggOFnCnDtJNekaRV03TWYVe"
        "7MsOPCV615GncjKvyM+LvMzX0wBNeVmBu7elVjIn61QIwoLKUE4WA3We4Sj3FpCPEUJ+nv0n5WNdz41xJeyHUtoZDIY3vSDC"
        "s4Hiy96tu+KNGlpcSidmYj6gLEbaRtt/nhVkK27dXXf4YRp6MkbbB/TmsR9MlaRDE1OpBrIn2qTBm343eIuXww9nImrqIku4"
        "Z1hwh8OR386UP3ny+rQrEtUDRgUlZ+QWkBPtF3ScVv38viQKMVchbhMZP69DgaJhoWZznpqF7eIjgnSOZ3fpfclu/uIRoZJt"
        "I3UHxXeFtuycxZ6cAWjsqlB6pGHnQrYzGkoTXlBOa43ZQoR9POLNYOBQETjTQ/QnMjUulZkCHc4cA5+ex6EEnLCypSNvUsrI"
        "g84HcDMxwgA/U3TGKpxI1FqfPR0uk8vVBB92NtBE9Kkz0EZtmPL874kpJfcZeGZYWgdcWldOzRpO6o/Z8dtQqUB+H7GZ8z5a"
        "GF0TE4F3c98R7017ZAgPtT4JSQuI2PoaNvA9yOSCLfIxKMIQk1Hp5+/9I/YV9dkdhnDtp8fw+Xs/1uYsUP2v0ZjJcxDBtoHP"
        "G/WPP5YKGrxUF9Z4LfLqw69gjQXDyLvCYUCHLLplE55zm9AIyPk3Sb6/QbXZdd/YIcNToHvkPlTCMMf9x0Lv2IRB74DGxrDw"
        "FKDdIbkMi3raZufCfHQvnpLRa5LCy+cwK7GD4d1FT8HCzJNfOd7XFLHtl1ASr7CLidA7CHx8vOPiX5eERgMV2C4nQuG0DF8/"
        "6YoljtKET9ecKzMp31rd3sRCjG7CEqRS5q3imjUd0nMMT4ftRyY3HVlpdGOukouIR05n9Pj/PBg6KpVeWr+5ubUpB5ZZsYyr"
        "AVY6BWTx2yDICwiYlsAWqIjVEYVLeFVm4f3rvpHLvjWcPlBbtVZAgcJon8ZAgSBuuLutAfosAjAGUCuOR6iRVouDcwet4FB8"
        "W4UDWTKwSu5NFnQNOUYTolyZ24fyYQkcLqp3A81SIbWGJDJOTPuYTpAAKwKCkVMhV926a6sw8p5Fqh2N4FDCTpDTXimH8IVx"
        "ixwEXgaPWXDM4sSS7yh9eF8pU0wyo3Qo8cr3EfcKB7NKnKseICwk77ONUl8Fhl7ARE5zg4tk5ZFFeAaqgvDZsUVw2z3K4vZ+"
        "LTPj7zVIkjDifCi+VFeQEd3SdhIPBlvxW2E0L94T1jEkFM5Mi7H6OnF7jJaudpCT2iswzhaPaRIGB8CMY4Puzit1j2aIZQqK"
        "P2JABzxrP4hqtdz7WAPkOjtWA75uCXhjjMDNmXejLH4MHdWOnFbQ9ych3cGmwzjO+hjTbRDjVatLBjmuDNC1WODhFrRxqmha"
        "y4mCWEk472+FUYfuQbbiGHi3nOjGE4tHuey+khh5YS8CNOehFsZw6r46CRKc3doi8cbe6ZN6Dg1yM/TT8b5hMHvr3bunyTp1"
        "7OR/A1Qlcq9LDAEA"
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
