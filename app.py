"""Local ETF monitoring dashboard. Start with: python app.py"""
import argparse
from contextlib import closing
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Lock
from urllib.parse import parse_qs, urlencode, urlsplit

from feeds import SSE, SZSE, fetch, parse_csv
from overview import overview_panel
from reference_data import URL, load_reference, merge_reference, refresh_reference
from tracker import BASKET, DEMO_CODES, FUNDS, ROOT, connect, days_in, demo_data, load, report, save

SYNC = Lock()
COLUMNS = [
    ("shares", "最新份额", "亿份"), ("day", "当日变动", "亿份"), ("day_pct", "当日变动", "%"),
    ("d5", "近5日变动", "亿份"), ("d20", "近20日变动", "亿份"), ("year", "较年初变动", "亿份"),
    ("year_ratio", "为年初份额", "%"), ("value", "估算市值", "亿元"), ("close", "收盘价", "元"),
]
CHANGES = {"day", "day_pct", "d5", "d20", "year"}


def format_value(key, value):
    if value is None:
        return "—"
    digits = 3 if key == "close" else 2
    sign = "+" if key in CHANGES and value > 0 else ""
    suffix = "%" if key in {"day_pct", "year_ratio"} else ""
    return f"{sign}{value:,.{digits}f}{suffix}"


def td(key, row):
    value = row.get(key)
    tone = " muted" if value is None else ""
    if key in CHANGES and value:
        tone = " up" if value > 0 else " down"
    return f'<td class="num{tone}">{format_value(key, value)}</td>'


def sync_data():
    rows, errors = fetch()
    with closing(connect()) as db:
        direct = save(db, rows) if rows else 0
        try:
            secondary = refresh_reference(db)
        except (OSError, ValueError, KeyError, TypeError, IndexError, ArithmeticError) as exc:
            errors["参考站历史"] = str(exc)
            secondary = 0
        data = merge_reference(load(db), load_reference(db))
    latest = max(days_in(data), default=None)
    coverage = sum(latest in records for records in data.values()) if latest else 0
    count = direct + secondary
    message = f"交易所写入 {direct} 条，参考站历史写入 {secondary} 条" if count else "数据源未返回可写入的份额记录"
    if errors:
        message += f"。{len(errors)} 项请求失败，已有数据已保留。"
    return {"message": message, "count": count, "errors": errors, "latest_date": latest,
            "coverage": coverage, "tracked": len(FUNDS)}


def page(query):
    with closing(connect()) as db:
        data = load(db)
        reference = load_reference(db)
        updated = db.execute("SELECT max(imported_at) FROM snapshots").fetchone()[0]
    demo = query.get("demo", ["0"])[0] == "1"
    overview = query.get("view", [""])[0] == "overview"
    if demo:
        data = demo_data()
    else:
        direct_keys = {(code, date) for code, records in data.items() for date in records}
        data = merge_reference(data, reference)
    days = days_in(data)
    day = query.get("date", [""])[0]
    if day not in days:
        day = days[-1] if days else None
    group = query.get("group", [""])[0]
    basket = {name: [entry for entry in entries if not demo or entry[0] in DEMO_CODES]
              for name, entries in BASKET.items()}
    basket = {name: entries for name, entries in basket.items() if entries}
    if group not in basket:
        group = ""
    groups = [group] if group else list(basket)
    selected = [code for name in groups for code, *_ in basket[name]]
    total = report(data, day, selected) if day and not overview else None

    def href(name):
        return "?" + escape(urlencode({"group": name, "date": day or "", "demo": int(demo)}))

    filters = "".join(f'<a class="tab {"active" if name == group else ""}" href="{href(name)}">{name or "全部 ETF"}</a>'
                      for name in ["", *basket])
    dates = "".join(f'<option {"selected" if d == day else ""}>{d}</option>' for d in reversed(days))
    date_control = (f'<form method="get" class="date"><input type="hidden" name="group" value="{group}">'
                    f'<input type="hidden" name="demo" value="{int(demo)}"><label for="date">数据日期</label>'
                    f'<select name="date" id="date">{dates}</select><noscript><button>查看</button></noscript></form>') if dates else ""
    headings = "".join(f'<th scope="col" class="num">{label}<small>{unit}</small></th>' for _, label, unit in COLUMNS)
    rows = []
    if total:
        for name in groups:
            entries = basket[name]
            section = report(data, day, [code for code, *_ in entries])
            for row in section["rows"]:
                code = row["code"]
                _, label, short = FUNDS[code]
                history = escape(json.dumps([[d, float(p[0])] for d, p in sorted(data.get(code, {}).items()) if d <= day]))
                cells = "".join(td(key, row) for key, *_ in COLUMNS)
                source = ' · 参考站' if not demo and row["coverage"] and (code, day) not in direct_keys else ""
                rows.append(f'<tr><td>{name}</td><th scope="row"><button class="fund" data-history="{history}">{label}</button>'
                            f'<small>{short}{source}</small></th><td class="code">{code}</td>{cells}'
                            f'<td class="date-cell">{day if row["coverage"] else "—"}</td></tr>')
            subtotal = section["total"]
            cells = "".join(td(key, subtotal) for key, *_ in COLUMNS)
            rows.append(f'<tr class="subtotal"><th scope="row" colspan="3">{name}小计 '
                        f'<small>{subtotal["coverage"]}/{subtotal["count"]} 只有数据</small></th>{cells}<td>{day}</td></tr>')
        summary = total["total"]
        cells = "".join(td(key, summary) for key, *_ in COLUMNS)
        rows.append(f'<tr class="total"><th scope="row" colspan="3">当前范围合计</th>{cells}<td>{day}</td></tr>')
        sheet = f'''<div class="scroll" tabindex="0" aria-label="ETF 份额监控表">
            <table><thead><tr><th scope="col">专区</th><th scope="col">ETF / 场内简称</th><th scope="col">代码</th>
            {headings}<th scope="col">数据日期</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'''
        metrics = [("最新份额", "shares", "亿份"), ("当日净份额变动", "day", "亿份"),
                   ("估算市值", "value", "亿元")]
        cards = "".join(f'<div class="card"><span>{label}</span><strong>{format_value(key, summary[key])}'
                        f'</strong><small>{unit}</small></div>' for label, key, unit in metrics)
        cards += f'<div class="card"><span>数据覆盖</span><strong>{summary["coverage"]} / {summary["count"]}</strong><small>只 ETF</small></div>'
        baseline = total["baseline"] or "暂缺"
    else:
        sheet = '<div class="empty"><h2>还没有正式数据</h2><p>点击「立即更新」从交易所采集，或导入 CSV。</p><a href="?demo=1">查看截图样例 →</a></div>'
        cards = ""
        baseline = "暂缺"

    replacements = {
        "mode": "样例数据 · 含模拟历史" if demo else "正式数据",
        "meta": "最新份额及收盘价取自参考截图，其余历史为模拟数据。" if demo else
                ("最近写入 " + escape(updated.replace("T", " ")) if updated else "等待首次采集"),
        "mode_link": f'<a href="?view={"overview" if overview else "detail"}&amp;demo={int(not demo)}">'
                     f'{"返回正式数据" if demo else "截图样例"}</a>',
        "filters": filters, "date": date_control, "sheet": sheet,
        "cards": f'<section class="cards" aria-label="总览">{cards}</section>' if cards else "",
        "baseline": baseline, "sse": SSE, "szse": SZSE, "reference_url": URL,
    }
    navigation = (f'<nav class="views" aria-label="看板页面"><a class="tab {"active" if overview else ""}" '
                  f'href="?view=overview&amp;demo={int(demo)}&amp;date={day or ""}">整体统计</a>'
                  f'<a class="tab {"" if overview else "active"}" href="?demo={int(demo)}&amp;date={day or ""}">ETF 明细</a></nav>')
    replacements["views"] = navigation
    if overview:
        replacements.update(cards="", filters="", date="", sheet=overview_panel(data, day, query, demo, reference))
    html = (ROOT / "dashboard.html").read_text(encoding="utf-8-sig")
    for key, value in replacements.items():
        html = html.replace("{{" + key + "}}", value)
    return html


class Handler(BaseHTTPRequestHandler):
    def reply(self, payload, content_type, status=200):
        content = payload.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, payload, status=200):
        self.reply(json.dumps(payload, ensure_ascii=False), "application/json", status)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/":
            self.reply(page(parse_qs(url.query)), "text/html")
        elif url.path == "/overview.js":
            self.reply((ROOT / "overview.js").read_text(encoding="utf-8-sig"), "application/javascript")
        else:
            self.send_error(404)

    def do_POST(self):
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin", "")
        if host not in {f"localhost:{self.server.server_port}", f"127.0.0.1:{self.server.server_port}"} or (
            origin and origin != f"http://{host}"
        ):
            return self.send_json({"message": "仅允许从本地看板提交"}, 403)
        if self.path == "/import":
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 2_000_000:
                    return self.send_json({"message": "请选择 2 MB 以内的 UTF-8 CSV 文件"}, 400)
                rows = parse_csv(self.rfile.read(size))
                with closing(connect()) as db:
                    count = save(db, rows)
                return self.send_json({"message": f"已写入 {count} 条记录", "count": count})
            except (ValueError, UnicodeError) as exc:
                return self.send_json({"message": str(exc)}, 400)
        if self.path != "/sync":
            return self.send_error(404)
        if not SYNC.acquire(blocking=False):
            return self.send_json({"message": "正在采集，请等待当前更新完成"}, 409)
        try:
            result = sync_data()
        finally:
            SYNC.release()
        return self.send_json(result, 502 if result["errors"] and not result["count"] else 200)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="本地宽基 ETF 份额监控")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--sync", action="store_true", help="更新本地数据后退出")
    args = parser.parse_args()
    if args.sync:
        result = sync_data()
        print(json.dumps(result, ensure_ascii=True))
        raise SystemExit(0 if result["count"] else 1)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"ETF dashboard: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
