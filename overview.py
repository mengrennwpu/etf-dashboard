"""Render the portfolio statistics and share/flow history."""
from html import escape
import json
from urllib.parse import urlencode

from tracker import BASKET, DEMO_CODES, FUNDS, days_in, portfolio_series, report

SCOPES = {
    "all": ("全部监控 ETF", list(FUNDS)),
    "sh": ("沪市样本", [code for code in FUNDS if code.startswith("5")]),
    "sz": ("深市样本", [code for code in FUNDS if code.startswith("1")]),
    **{group: (group, [entry[0] for entry in entries]) for group, entries in BASKET.items()},
}


def metric(value, signed=False):
    if value is None:
        return '<span class="muted">—</span>'
    tone = ("up" if value > 0 else "down") if signed and value else ""
    text = f"{value:+,.2f}" if signed and value else f"{value:,.2f}"
    return f'<span class="{tone}">{text}</span>'


def window(points, length, field):
    values = [point[field] for point in points[-length:]]
    return sum(values) if len(values) == length and all(value is not None for value in values) else None


def overview_panel(data, day, query, demo, reference):
    if day is None:
        mode = urlencode({"view": "overview", "demo": 1})
        return f'<div class="empty"><h2>暂无统计数据</h2><p>更新或导入数据后可查看组合走势。</p><a href="?{mode}">查看样例</a></div>'

    scopes_available = {key: (name, [code for code in codes if not demo or code in DEMO_CODES])
                        for key, (name, codes) in SCOPES.items()}
    scopes_available = {key: entry for key, entry in scopes_available.items() if entry[1]}
    series = {key: portfolio_series(data, codes, day, None if demo else reference)
              for key, (_, codes) in scopes_available.items()}
    scope = query.get("scope", [""])[0]
    has_complete = lambda key: any(point["shares"] is not None for point in series[key])
    default_scope = next((key for key in ("all", "sh", "sz") if has_complete(key)), "all")
    if scope not in scopes_available:
        scope = default_scope
    label, codes = scopes_available[scope]
    points = series[scope]
    latest = points[-1]
    stats = [
        ("合计份额", metric(latest["shares"]), "亿份"),
        ("当日份额变化", metric(latest["delta"], True), "亿份"),
        ("当日估算净申赎", metric(latest["flow"], True), "亿元"),
        ("数据覆盖", f'{latest["coverage"]} / {len(codes)}', "只 ETF"),
    ]
    cards = "".join(f'<div class="card"><span>{title}</span><strong>{value}</strong><small>{unit}</small></div>'
                    for title, value, unit in stats)
    scopes = "".join(f'<option value="{key}" {"selected" if key == scope else ""}>{name}</option>'
                     for key, (name, _) in scopes_available.items())
    rows = []
    for key, (name, members) in scopes_available.items():
        history = series[key]
        point = history[-1]
        row = report(data, day, members)["total"]
        link = escape(urlencode({"view": "overview", "date": day, "demo": int(demo), "scope": key}))
        numbers = [metric(point["shares"]), metric(point["delta"], True), metric(window(history, 5, "delta"), True),
                   metric(window(history, 20, "delta"), True), metric(point["flow"], True),
                   metric(window(history, 5, "flow"), True), metric(window(history, 20, "flow"), True), metric(row["value"])]
        rows.append(f'<tr class="{"subtotal" if key == scope else ""}"><th scope="row"><a href="?{link}">{name}</a></th>'
                    f'<td class="num">{point["coverage"]} / {len(members)}</td>'
                    + "".join(f'<td class="num">{value}</td>' for value in numbers) + '</tr>')
    chart_data = [{key: float(value) if value is not None else None for key, value in point.items()
                   if key in {"shares", "delta", "flow"}} | {"day": point["day"], "linked": point["linked"]}
                  for point in points]
    selected = f"{label} · {day}"
    notice = (f"全组合历史份额尚未齐备，默认展示{SCOPES[default_scope][0]}。"
              if default_scope != "all" else "")
    flow_note = ("样例净申赎按份额变化乘以样例收盘价估算。" if demo else
                 "估算净申赎采用参考站按当日成交均价（VWAP）估算的逐只金额。新交易日未同步或份额基准不一致时显示「—」。")
    return f'''
    <section class="overview">
      <div class="overview-heading"><div><h2>整体统计</h2><p>{selected}</p></div>
        <form class="overview-controls" method="get">
          <input type="hidden" name="view" value="overview"><input type="hidden" name="demo" value="{int(demo)}">

          <label>组合 <select name="scope" id="scope">{scopes}</select></label>
          <label>截止日期 <select name="date" id="overview-date">{date_options(data, day)}</select></label>
          <noscript><button>查看</button></noscript>
        </form></div>
      {f'<p class="coverage-note">{notice}</p>' if notice else ''}
      <div class="cards">{cards}</div>
      <section class="chart-panel" aria-labelledby="trend-title">
        <div class="overview-heading"><h2 id="trend-title">组合变动曲线</h2><div class="overview-controls">
          <label>指标 <select id="trend-metric">
            <option value="shares">组合总份额</option><option value="delta">每日份额变化</option>
            <option value="flow">每日估算净申赎</option><option value="cumulative">累计估算净申赎</option>
          </select></label>
          <label>区间 <select id="trend-range"><option value="20">近20个交易日</option>
            <option value="60">近60个交易日</option><option value="all">全部历史</option></select></label>
        </div></div>
        <p id="trend-note" class="trend-note"></p>
        <canvas id="trend" role="img" aria-label="所选组合趋势图"></canvas>
        <p id="trend-readout" class="trend-note" aria-live="polite"></p>
        <script id="trend-data" type="application/json">{json.dumps(chart_data, separators=(",", ":"))}</script>
      </section>
      <h2>分组统计</h2>
      <div class="scroll" tabindex="0" aria-label="分组统计"><table><thead><tr>
        <th>组合</th><th class="num">覆盖</th><th class="num">总份额<small>亿份</small></th>
        <th class="num">当日份额变化<small>亿份</small></th>
        <th class="num">近5日份额变化<small>亿份</small></th><th class="num">近20日份额变化<small>亿份</small></th>
        <th class="num">当日估算净申赎<small>亿元</small></th><th class="num">近5日估算净申赎<small>亿元</small></th>
        <th class="num">近20日估算净申赎<small>亿元</small></th><th class="num">估算市值<small>亿元</small></th>
      </tr></thead><tbody>{"".join(rows)}</tbody></table></div>
      <p class="trend-note">{flow_note} 累计值在缺少完整数据后重新起算。</p>
    </section>'''


def date_options(data, day):

    return "".join(f'<option {"selected" if date == day else ""}>{date}</option>' for date in reversed(days_in(data)))

