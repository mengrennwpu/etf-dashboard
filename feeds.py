"""Exchange feeds and validated CSV input."""
import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import io
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from tracker import CHINA, FUNDS

SSE = "https://www.sse.com.cn/market/funddata/volumn/etfvolumn/"
SZSE = "https://www.szse.cn/market/fund/volume/etf/index.html"
REPORT = "https://www.szse.cn/api/report/ShowReport/data"


def get_json(url, params, referer):
    request = Request(url + "?" + urlencode(params), headers={
        "User-Agent": "Mozilla/5.0", "Referer": referer, "Accept": "application/json",
    })
    with urlopen(request, timeout=7) as response:
        return json.load(response)


def number(value, positive=False):
    amount = Decimal(str(value).strip().replace(",", ""))
    if not amount.is_finite() or amount < 0 or (positive and amount == 0) or amount > Decimal("1e18"):
        raise ValueError("数值超出有效范围")
    return amount


def sse_rows(day):
    result = get_json("https://query.sse.com.cn/commonQuery.do", {
        "sqlId": "COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L", "STAT_DATE": day,
        "isPagination": "false",
    }, SSE)
    return [(row["SEC_CODE"], day, number(row["TOT_VOL"]) / 10000)
            for row in result["result"]
            if row.get("SEC_CODE") in FUNDS and row.get("STAT_DATE") == day]


def sz_report(catalog, tab, **params):
    response = get_json(REPORT, {"SHOWTYPE": "JSON", "CATALOGID": catalog, "TABKEY": tab, **params}, SZSE)
    table = next((item for item in response if item.get("metadata", {}).get("tabkey") == tab), response[0])
    rows = table["data"]
    count = table.get("metadata", {}).get("recordcount")
    if count is not None and int(count) > len(rows):
        # The API is paginated. Read the remaining pages.
        for page in range(2, int(table["metadata"]["pagecount"]) + 1):
            extra = get_json(REPORT, {"SHOWTYPE": "JSON", "CATALOGID": catalog,
                                      "TABKEY": tab, "PAGENO": page, **params}, SZSE)
            rows.extend(next((item for item in extra if item.get("metadata", {}).get("tabkey") == tab), extra[0])["data"])
        if len(rows) != int(count):
            raise ValueError("深交所报表分页不完整")
    return rows


def sz_rows(code, start, end):
    rows = sz_report("scsj_fund_jjgm", "tab1", jjlb="ETF", txtDm=code, txtStart=start, txtEnd=end)
    return [(code, row["size_date"], number(row["current_size"]) / 10000)
            for row in rows if row.get("fund_code") == code and start <= row["size_date"] <= end]


def close_prices(code, first, last):
    if code.startswith("5"):
        result = get_json(f"https://yunhq.sse.com.cn:32042/v1/sh1/dayk/{code}",
                          {"begin": "-40", "end": "-1", "period": "day", "select": "date,close"}, SSE)
        return {datetime.strptime(str(day), "%Y%m%d").date().isoformat(): number(close, True)
                for day, close in result["kline"] if close not in (None, 0, "-")}
    rows = sz_report("1815_stock_snapshot", "tab2", txtDM=code, txtStart=first, txtEnd=last)
    return {date.fromisoformat(row["jyrq"]).isoformat(): number(row["ss"], True)
            for row in rows if row.get("ss") not in (None, "", "-", "--", "0")}


def fetch():
    today = datetime.now(CHINA).date()
    recent = today - timedelta(days=38)
    year_end = date(today.year - 1, 12, 31)
    ranges = [(recent, today)]
    if year_end >= recent:
        ranges[0] = (min(recent, year_end - timedelta(days=12)), today)
    else:
        ranges.append((year_end - timedelta(days=12), year_end))

    jobs = []
    for start, end in ranges:
        for offset in range((end - start).days + 1):
            day = start + timedelta(days=offset)
            if day.weekday() < 5:
                jobs.append((f"沪市 {day}", sse_rows, (day.isoformat(),)))
        jobs.extend((f"深市 {code}", sz_rows, (code, start.isoformat(), end.isoformat()))
                    for code in FUNDS if code.startswith("1"))

    errors, rows = {}, {}
    with ThreadPoolExecutor(max_workers=5) as executor:
        def collect(tasks):
            pending = [(label, executor.submit(fn, *args)) for label, fn, args in tasks]
            for label, future in pending:
                try:
                    yield label, future.result()
                except (OSError, ValueError, TypeError, KeyError, IndexError, InvalidOperation) as exc:
                    errors[label] = str(exc)

        for _, batch in collect(jobs):
            for code, day, shares in batch:
                rows[code, day] = (shares, None)
        if rows:
            last = max(day for _, day in rows)
            start = (date.fromisoformat(last) - timedelta(days=4)).isoformat()
            prices = [(code, close_prices, (code, start, last)) for code in FUNDS if (code, last) in rows]
            for code, quotes in collect(prices):
                for day, close in quotes.items():
                    if (code, day) in rows:
                        shares, _ = rows[code, day]
                        rows[code, day] = (shares, close)
    return [(code, day, shares, close) for (code, day), (shares, close) in rows.items()], errors


def parse_csv(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    if not {"date", "code", "shares_100m"} <= set(reader.fieldnames or []):
        raise ValueError("CSV 必须包含 date、code、shares_100m 列，可选 close")
    seen, records = set(), []
    for line, row in enumerate(reader, 2):
        try:
            code = row["code"].strip()
            day = date.fromisoformat(row["date"].strip()).isoformat()
            key = (code, day)
            if code not in FUNDS or key in seen:
                raise ValueError("代码超出跟踪篮子或代码与日期重复")
            shares = number(row["shares_100m"])
            close = (row.get("close") or "").strip()
            records.append((code, day, shares, number(close, True) if close else None))
            seen.add(key)
        except (ValueError, AttributeError, InvalidOperation) as exc:
            raise ValueError(f"第 {line} 行有误：{exc}") from exc
    if not records:
        raise ValueError("CSV 没有记录")
    return records
