"""ETF basket, storage and same-session share calculations."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parent
CHINA = timezone(timedelta(hours=8))
BASKET = {
    "上证50": [("510050", "上证50ETF华夏", "50ETF")],
    "沪深300": [("510300", "沪深300ETF华泰柏瑞", "300ETF"), ("510310", "沪深300ETF易方达", "HS300ETF"),
               ("510330", "沪深300ETF华夏", "华夏300"), ("159919", "沪深300ETF嘉实", "沪深300ETF嘉实")],
    "上证180": [("510180", "上证180ETF华安", "上证180ETF华安")],
    "中证500": [("159922", "中证500ETF嘉实", "中证500ETF嘉实"), ("510500", "中证500ETF南方", "500ETF"),
               ("512500", "中证500ETF华夏", "中证500")],
    "中证1000": [("159845", "中证1000ETF华夏", "中证1000ETF华夏"), ("512100", "中证1000ETF南方", "1000ETF"),
                ("560010", "中证1000ETF广发", "1000基金"), ("159629", "中证1000ETF富国", "中证1000ETF富国")],
    "创业板": [("159915", "创业板ETF易方达", "创业板ETF易方达"), ("159952", "创业板ETF广发", "创业板ETF广发"),
               ("159977", "创业板ETF天弘", "创业板ETF天弘")],
    "科创50": [("588000", "科创50ETF华夏", "科创50"), ("588080", "科创50ETF易方达", "科创板50")],
}
FUNDS = {code: (group, name, short) for group, entries in BASKET.items() for code, name, short in entries}
REFERENCE_ONLY = {"159919", "510180", "159629", "159977"}
DEMO_CODES = [code for code in FUNDS if code not in REFERENCE_ONLY]


def now():
    return datetime.now(CHINA).isoformat(timespec="seconds")


def connect(path=ROOT / "etf.sqlite3"):
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE IF NOT EXISTS snapshots (
        code TEXT, day TEXT, shares TEXT NOT NULL, close TEXT, imported_at TEXT NOT NULL,
        PRIMARY KEY (code, day))""")
    return db


def load(db):
    data = {}
    for code, day, shares, close in db.execute("SELECT code, day, shares, close FROM snapshots"):
        data.setdefault(code, {})[day] = (Decimal(shares), None if close is None else Decimal(close))
    return data


def save(db, rows):
    timestamp = now()
    values = [(code, day, str(shares), None if close is None else str(close), timestamp)
              for code, day, shares, close in rows]
    with db:
        db.executemany("""INSERT INTO snapshots VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(code, day) DO UPDATE SET shares=excluded.shares,
            close=coalesce(excluded.close, snapshots.close), imported_at=excluded.imported_at""", values)
    return len(values)


def days_in(data):
    return sorted({day for series in data.values() for day in series})


def report(data, day, codes):
    days = [entry for entry in days_in(data) if entry <= day]
    previous_year = str(date.fromisoformat(day).year - 1)
    baseline = next((entry for entry in reversed(days) if entry.startswith(previous_year + "-12-")), None)
    dates = {key: days[-1-offset] if len(days) > offset and days[-1] == day else None
             for key, offset in (("day", 1), ("d5", 5), ("d20", 20))}
    dates["year"] = baseline

    def snapshot(members, on):
        points = [data.get(code, {}).get(on, (None, None)) for code in members]
        present = sum(shares is not None for shares, _ in points)
        shares = sum(shares for shares, _ in points) if present == len(members) else None
        has_value = shares is not None and all(close is not None for _, close in points)
        value = sum(shares * close for shares, close in points) if has_value else None
        return shares, value, present

    def summarize(members):
        shares, value, coverage = snapshot(members, day)
        row = {"shares": shares, "value": value, "coverage": coverage, "count": len(members)}
        for key, on in dates.items():
            old, _, _ = snapshot(members, on)
            delta = shares - old if shares is not None and old is not None else None
            row[key] = delta
            if key == "day":
                row["day_pct"] = delta * 100 / old if delta is not None and old else None
            if key == "year":
                row["year_ratio"] = shares * 100 / old if delta is not None and old else None
        return row

    rows = []
    for code in codes:
        row = summarize([code])
        row["code"] = code
        row["close"] = data.get(code, {}).get(day, (None, None))[1]
        rows.append(row)
    return {"rows": rows, "total": summarize(codes), "baseline": baseline}


def portfolio_series(data, codes, end, reference=None):
    """Build a fixed-composition series on the observed market calendar."""
    points = []
    reference_days = set(days_in(reference)) if reference else set()
    previous, previous_day = {}, None
    for day in days_in(data):
        if day > end:
            break
        current = {code: data[code][day] for code in codes if day in data.get(code, {})}
        complete = len(current) == len(codes)
        shares = sum(point[0] for point in current.values()) if complete else None
        linked = previous_day is not None and (
            (previous_day in reference_days and day in reference_days)
            or (date.fromisoformat(day) - date.fromisoformat(previous_day)).days <= 10
        )
        delta = flow = None
        if complete and linked and len(previous) == len(codes):
            changes = {code: point[0] - previous[code][0] for code, point in current.items()}
            delta = sum(changes.values())
            if reference is not None:
                values = []
                for code in codes:
                    quote = reference.get(code, {}).get(day)
                    prior = reference.get(code, {}).get(previous_day)
                    if (quote and prior and quote[2] is not None
                            and abs(quote[0] - current[code][0]) <= Decimal("0.0001")
                            and abs(prior[0] - previous[code][0]) <= Decimal("0.0001")):
                        values.append(quote[2])
                if len(values) == len(codes):
                    flow = sum(values)
            elif all(point[1] is not None for point in current.values()):
                flow = sum(changes[code] * point[1] for code, point in current.items())
        points.append(dict(day=day, shares=shares, delta=delta, flow=flow, coverage=len(current), linked=linked))
        previous, previous_day = current, day
    return points


def demo_data():
    # Latest shares and close transcribed from the reference. Earlier sessions are illustrative.
    latest = [("254.18", "2.857"), ("559.25", "3.970"), ("308.20", "3.858"), ("234.38", "4.136"),
              ("31.29", "2.403"), ("136.70", "5.922"), ("20.08", "3.354"), ("23.79", "2.311"),
              ("261.87", "2.254"), ("25.51", "2.304"), ("548.86", "2.199"), ("149.20", "1.336"),
              ("1053.30", "1.254"), ("504.59", "1.212")]
    dates = [date(2026, 11, 25) - timedelta(days=i) for i in range(32)]
    days = [d.isoformat() for d in dates if d.weekday() < 5]
    data = {}
    for i, (code, (shares, price)) in enumerate(zip(DEMO_CODES, latest, strict=True)):
        shares, price = Decimal(shares), Decimal(price)
        drift = shares * Decimal((i % 5) - 1) / 200
        data[code] = {day: (shares - drift * offset, price) for offset, day in enumerate(days)}
        data[code]["2025-12-31"] = (shares / Decimal("1.6"), price)
    return data

