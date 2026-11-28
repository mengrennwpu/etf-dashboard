const element = id => document.getElementById(id);
const sum = values => values.every(v => v != null) ? values.reduce((a, b) => a + b, 0) : null;
const format = (value, digits) => value.toLocaleString("zh-CN", {minimumFractionDigits: digits, maximumFractionDigits: digits});
const metric = (value, signed = false, digits = 2) => value == null ? '<span class="muted">—</span>' :
  '<span class="' + (signed && value ? (value > 0 ? "up" : "down") : "") + '">' +
  (signed && value > 0 ? "+" : "") + format(value, digits) + "</span>";
const row = cells => "<tr>" + cells.map((cell, i) =>
  i === 0 ? '<th scope="row">' + cell + "</th>" : '<td class="num">' + cell + "</td>").join("") + "</tr>";
const table = (head, rows) => "<thead><tr>" + head.map(label => '<th scope="col">' + label + "</th>").join("") +
  "</tr></thead><tbody>" + rows.join("") + "</tbody>";

async function start() {
  const response = await fetch("./data.json");
  if (!response.ok) throw new Error("HTTP " + response.status);
  const {days, funds, series, quotes, built} = await response.json();
  const date = element("public-date"), scope = element("public-scope");
  for (const day of [...days].reverse()) date.add(new Option(day, day));
  for (const [key, group] of Object.entries(series)) scope.add(new Option(group.label, key));

  const params = new URLSearchParams(location.search);
  if (days.includes(params.get("date"))) date.value = params.get("date");
  if (Object.hasOwn(series, params.get("scope"))) scope.value = params.get("scope");
  let overview = params.get("view") !== "detail";
  let history = [];
  const draw = mountTrend(() => history);

  function render() {
    const i = days.indexOf(date.value);
    const group = series[scope.value];
    const [shares, delta, flow, coverage] = group.points[i];
    const quote = (code, index) => quotes[code]?.[index];
    const marketValue = codes => sum(codes.map(code => {
      const value = quote(code, i);
      return value?.[1] == null ? null : value[0] * value[1];
    }));
    const window = (points, field, size) => i < size - 1 ? null : sum(points.slice(i - size + 1, i + 1).map(point => point[field]));
    const cards = [
      ["组合总份额", metric(shares), "亿份"], ["当日份额变化", metric(delta, true), "亿份"],
      ["当日估算净申赎", metric(flow, true), "亿元"], ["数据覆盖", coverage + " / " + group.codes.length, "只 ETF"],
    ];
    element("public-cards").innerHTML = cards.map(([label, value, unit]) =>
      '<div class="card"><span>' + label + "</span><strong>" + value + "</strong><small>" + unit + "</small></div>").join("");
    element("view-title").textContent = overview ? "整体统计" : "ETF 明细";
    element("overview-view").classList.toggle("active", overview);
    element("detail-view").classList.toggle("active", !overview);
    element("public-chart").hidden = !overview;

    if (overview) {
      const headings = ["组合", "覆盖", "总份额（亿份）", "当日份额变化", "近5日份额变化", "近20日份额变化",
        "当日估算净申赎（亿元）", "近5日估算净申赎", "近20日估算净申赎", "估算市值（亿元）"];
      element("public-table").innerHTML = table(headings, Object.entries(series).map(([key, item]) => {
        const [total, change, daily, present] = item.points[i];
        return row(['<button type="button" class="fund" data-scope="' + key + '">' + item.label + "</button>",
          present + " / " + item.codes.length, metric(total), metric(change, true),
          metric(window(item.points, 1, 5), true), metric(window(item.points, 1, 20), true), metric(daily, true),
          metric(window(item.points, 2, 5), true), metric(window(item.points, 2, 20), true), metric(marketValue(item.codes))]);
      }));
    } else {
      const year = Number(date.value.slice(0, 4)) - 1;
      const base = days.findLastIndex(day => day.startsWith(year + "-12-"));
      const headings = ["ETF", "指数专区", "代码", "最新份额（亿份）", "当日份额变化", "当日变动 %",
        "近5日变动", "近20日变动", "较年初变动", "为年初份额 %", "估算市值（亿元）", "收盘价", "份额来源"];
      element("public-table").innerHTML = table(headings, group.codes.map(code => {
        const {name, group: index} = funds[code];
        const [value, close, direct] = quote(code, i) ?? [];
        const old = quote(code, i - 1)?.[0], baseline = quote(code, base)?.[0];
        const change = j => {
          const previous = quote(code, j)?.[0];
          return value == null || previous == null ? null : value - previous;
        };
        return row([name, index, code, metric(value), metric(change(i - 1), true),
          metric(value != null && old ? (value - old) * 100 / old : null, true),
          metric(change(i - 5), true), metric(change(i - 20), true), metric(change(base), true),
          metric(value != null && baseline ? value * 100 / baseline : null),
          metric(marketValue([code])), metric(close, false, 3), value == null ? "—" : direct ? "交易所" : "参考站"]);
      }));
    }
    history = group.points.slice(0, i + 1).map(([shares, delta, flow, , linked], index) =>
      ({day: days[index], shares, delta, flow, linked}));
    if (overview) draw();
    params.set("view", overview ? "overview" : "detail");
    params.set("scope", scope.value);
    if (date.selectedIndex) params.set("date", date.value);
    else params.delete("date");
    windowHistory();
  }

  function windowHistory() { window.history.replaceState(null, "", "?" + params.toString()); }
  element("publication").textContent = "公开只读版 · 最新交易日 " + days.at(-1) + " · 发布 " + built.replace("T", " ");
  element("overview-view").onclick = () => { overview = true; render(); };
  element("detail-view").onclick = () => { overview = false; render(); };
  element("public-table").onclick = event => {
    const button = event.target.closest("[data-scope]");
    if (button) { scope.value = button.dataset.scope; render(); }
  };
  scope.onchange = date.onchange = render;
  render();
}
start().catch(error => {
  element("publication").textContent = "公开数据加载失败，请稍后刷新。";
  console.error(error);
});
