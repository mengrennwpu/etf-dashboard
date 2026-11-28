"""Read the reference dashboard's public ETF series as a secondary source."""
from datetime import date
from decimal import Decimal, InvalidOperation
import json
import re
from urllib.request import urlopen

from feeds import number
from tracker import FUNDS

URL = "https://brfg.github.io/etf-tracker/%E5%9B%BD%E5%AE%B6%E9%98%9F%E7%AB%99/"


def parse_reference(html):
    match = re.search(r'<script\b[^>]*\bid="data-json"[^>]*>(.*?)</script>', html, re.DOTALL)
    if not match:
        raise ValueError("参考站未返回图表数据")
    result = json.loads(match[1], parse_float=Decimal)
    dates = result["dates"]
    if dates != sorted(set(dates)) or any(date.fromisoformat(day).isoformat() != day for day in dates):
        raise ValueError("参考站交易日期格式有误")
    records = []
    for code in FUNDS:
        series = result["series"][code]
        shares, closes, flows = (series[key] for key in ("shares", "close", "flow"))
        for day, share, close, flow in zip(dates, shares, closes, flows, strict=True):
            if share is not None:
                amount = Decimal(str(flow)) if flow is not None else None
                if amount is not None and not amount.is_finite():
                    raise ValueError("参考站净申赎值有误")
                records.append((code, day, number(share), number(close, True) if close else None, amount))
    if not records:
        raise ValueError("参考站未返回有效份额")
    return records


def refresh_reference(db):
    with urlopen(URL, timeout=12) as response:
        payload = response.read(2_000_001)
    if len(payload) > 2_000_000:
        raise ValueError("参考站页面超出大小限制")
    records = parse_reference(payload.decode("utf-8"))
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS reference_history (
            code TEXT, day TEXT, shares TEXT NOT NULL, close TEXT, flow TEXT,
            PRIMARY KEY (code, day))""")
        db.executemany("""INSERT INTO reference_history VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(code, day) DO UPDATE SET shares=excluded.shares, close=excluded.close, flow=excluded.flow""",
            [(code, day, str(shares), None if close is None else str(close), None if flow is None else str(flow))
             for code, day, shares, close, flow in records])
    return len(records)


def load_reference(db):
    result = {}
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='reference_history' AND type='table'").fetchone()
    if exists:
        for code, day, shares, close, flow in db.execute("SELECT code, day, shares, close, flow FROM reference_history"):
            result.setdefault(code, {})[day] = (Decimal(shares), None if close is None else Decimal(close),
                                               None if flow is None else Decimal(flow))
    return result


def merge_reference(official, reference):
    for code, records in reference.items():
        data = official.setdefault(code, {})
        for day, (shares, close, _) in records.items():
            if day not in data:
                data[day] = (shares, close)
            elif data[day][1] is None:
                data[day] = (data[day][0], close)
    return official
