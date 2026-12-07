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


# ==== EMBED-STATIC START ==== (tools_embed_static.py sinh ra, đừng sửa tay)
_EMBED_STATIC_B64 = {
    "index.html": (
        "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"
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
    return {
        "vn30": VN30,
        "extra": EXTRA,
        "etfs": ETFS,
        "indices": INDICES,
        "sectors": SECTOR_GROUPS,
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

    with ThreadPoolExecutor(max_workers=4) as ex:
        f_flow = ex.submit(investor_flow, symbol)
        f_pt = ex.submit(putthrough, symbol)
        f_fin = ex.submit(statements, symbol, "QUY") if (with_fin and not m["is_index"] and not is_etf) else None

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
        "meta": {"price": meta, "flow": flow_meta, "putthrough": pt_meta, "financials": fin_meta},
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
def api_search(q: str = Query("", min_length=0, max_length=12)):
    q = q.strip().upper()
    if not q:
        return {"results": []}
    pool = [{"symbol": s, "name": s, "kind": "ETF" if s in ETF_SYMBOLS else "Cổ phiếu",
             "index": s in VN30} for s in ALL_SYMBOLS]
    hits = [p for p in pool if p["symbol"].startswith(q)][:12]
    return {"results": hits}


@app.get("/api/health")
def api_health():
    return {"ok": True, "time": datetime.now(VN_TZ).isoformat(timespec="seconds")}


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
