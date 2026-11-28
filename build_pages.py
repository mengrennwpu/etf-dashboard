"""Export a read-only dashboard for GitHub Pages."""
import argparse
from contextlib import closing
import json
from pathlib import Path
from shutil import copyfile

from feeds import SSE, SZSE
from overview import SCOPES
from reference_data import URL, load_reference, merge_reference
from tracker import FUNDS, ROOT, connect, days_in, load, now, portfolio_series


def number(value):
    return float(value) if value is not None else None


def build(db, output):
    direct = load(db)
    direct_keys = {(code, day) for code, records in direct.items() for day in records}
    reference = load_reference(db)
    data = merge_reference(direct, reference)
    days = days_in(data)
    if not days:
        raise ValueError("没有可发布的数据")
    series = {key: portfolio_series(data, codes, days[-1], reference)
              for key, (_, codes) in SCOPES.items()}
    latest = next((point["day"] for point in reversed(series["all"]) if point["shares"] is not None), None)
    if latest != days[-1]:
        raise ValueError(f"最新交易日 {days[-1]} 的全组合份额未齐备，保留上一版")
    output.mkdir(parents=True, exist_ok=True)
    indexes = {day: i for i, day in enumerate(days)}
    scope_data = {}
    for key, (label, codes) in SCOPES.items():
        points = series[key]
        scope_data[key] = {
            "label": label, "codes": codes,
            "points": [[number(p["shares"]), number(p["delta"]), number(p["flow"]),
                        p["coverage"], p["linked"]] for p in points],
        }
    data_file = {
        "built": now(), "days": days,
        "funds": {code: {"group": group, "name": name, "short": short}
                  for code, (group, name, short) in FUNDS.items()},
        "series": scope_data,
        "quotes": {code: {indexes[day]: [number(shares), number(close), (code, day) in direct_keys]
                          for day, (shares, close) in records.items()}
                   for code, records in data.items() if code in FUNDS},
    }
    (output / "data.json").write_text(json.dumps(data_file, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    template = (ROOT / "dashboard.html").read_text(encoding="utf-8-sig")
    styles = template.split("<style>", 1)[1].split("</style>", 1)[0]
    public = (ROOT / "public.html").read_text(encoding="utf-8-sig")
    for key, value in {"styles": styles, "sse": SSE, "szse": SZSE, "reference_url": URL}.items():
        public = public.replace("{{" + key + "}}", value)
    (output / "index.html").write_text(public, encoding="utf-8")
    for script in ("overview.js", "public.js"):
        copyfile(ROOT / script, output / script)
    print(f"Published snapshot {latest}: {len(FUNDS)}/{len(FUNDS)} ETFs, {len(days)} dates")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "_site")
    args = parser.parse_args()
    with closing(connect()) as database:
        build(database, args.output)

