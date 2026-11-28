function mountTrend(getHistory) {
  const canvas = document.getElementById("trend");
  const context = canvas.getContext("2d");
  const metric = document.getElementById("trend-metric");
  const range = document.getElementById("trend-range");
  const note = document.getElementById("trend-note");
  const readout = document.getElementById("trend-readout");
  let plotted = [];
  let positions = [];
  let unit = "";
  function draw() {
    const history = getHistory();
    const points = range.value === "all" ? history : history.slice(-Number(range.value));
    const mode = metric.value;
    const bars = mode === "flow" || mode === "delta";
    unit = mode === "shares" || mode === "delta" ? "亿份" : "亿元";
    const width = canvas.clientWidth, height = canvas.clientHeight;
    canvas.width = width * devicePixelRatio;
    canvas.height = height * devicePixelRatio;
    context.scale(devicePixelRatio, devicePixelRatio);
    const left = width < 480 ? 59 : 78;
    const right = width - 16, top = 18, bottom = height - 32;
    let cumulative = 0;
    plotted = points.map(point => {
      let value = point[mode];
      if (mode === "cumulative") {
        cumulative = point.flow == null ? 0 : cumulative + point.flow;
        value = point.flow == null ? null : cumulative;
      }
      return {...point, value};
    });
    const values = plotted.flatMap(point => point.value == null ? [] : [point.value]);
    const dateLabel = point => point.day.slice(5);
    note.textContent = points.length ? points[0].day + " 至 " + points.at(-1).day + " · " + unit +
      " · " + values.length + " / " + points.length + " 个日期可计算" : "";
    canvas.setAttribute("aria-label", metric.selectedOptions[0].textContent + "，" + note.textContent);
    readout.textContent = "";
    positions = [];
    context.font = "12px sans-serif";
    context.fillStyle = "#526578";
    if (!values.length) {
      context.textAlign = "center";
      context.fillText("所选组合与区间暂无完整数据", width / 2, height / 2);
      return;
    }
    let min = Math.min(...values), max = Math.max(...values);
    if (mode !== "shares") {
      min = Math.min(min, 0);
      max = Math.max(max, 0);
    }
    if (min === max) {
      min -= 1;
      max += 1;
    }
    const y = value => bottom - (value - min) * (bottom - top) / (max - min);
    const step = (right - left) / points.length;
    const x = index => left + (index + 0.5) * step;

    const format = value => value.toLocaleString("zh-CN", {maximumFractionDigits: 2});
    context.textAlign = "right";
    for (let i = 0; i <= 4; i++) {
      const value = min + (max - min) * (i / 4);
      const grid = y(value);
      context.fillText(format(value), left - 8, grid + 4);
      context.strokeStyle = "#dce5ec";
      context.beginPath();
      context.moveTo(left, grid);
      context.lineTo(right, grid);
      context.stroke();
    }
    context.textAlign = "center";
    const tickCount = Math.min(points.length, width < 480 ? 4 : 8);
    for (let i = 0; i < tickCount; i++) {
      const index = tickCount === 1 ? 0 : Math.round(i * (points.length - 1) / (tickCount - 1));
      context.fillText(dateLabel(points[index]), x(index), bottom + 22);
    }

    context.strokeStyle = "#174d69";
    context.lineWidth = 2;
    let previous = null;
    plotted.forEach((point, index) => {
      const px = x(index);
      positions.push(px);
      if (point.value == null) {
        previous = null;
        return;
      }
      const py = y(point.value);
      if (bars) {
        const bar = Math.min(22, step * 0.7);
        context.fillStyle = point.value >= 0 ? "#ba2e39" : "#09704e";
        context.fillRect(px - bar / 2, Math.min(py, y(0)), bar, Math.max(1, Math.abs(py - y(0))));
      } else {
        if (previous && point.linked) {
          context.beginPath();
          context.moveTo(previous[0], previous[1]);
          context.lineTo(px, py);
          context.stroke();
        }
        context.fillStyle = "#174d69";
        context.fillRect(px - 2, py - 2, 4, 4);
        previous = [px, py];
      }
    });
  }
  canvas.addEventListener("pointermove", event => {
    if (!positions.length) return;
    const x = event.clientX - canvas.getBoundingClientRect().left;
    const index = positions.reduce((best, position, i) =>
      Math.abs(position - x) < Math.abs(positions[best] - x) ? i : best, 0);
    const point = plotted[index];
    readout.textContent = point.day + " · " + (point.value == null ? "数据缺失" :
      point.value.toLocaleString("zh-CN", {minimumFractionDigits: 2, maximumFractionDigits: 2}) + " " + unit);
  });
  metric.addEventListener("change", draw);
  range.addEventListener("change", draw);
  new ResizeObserver(draw).observe(canvas);
  draw();
  return draw;
}

const trendData = document.getElementById("trend-data");
if (trendData) {
  const history = JSON.parse(trendData.textContent);
  mountTrend(() => history);
  for (const id of ["scope", "overview-date"]) {
    document.getElementById(id).addEventListener("change", event => event.target.form.submit());
  }
}
