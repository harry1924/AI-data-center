"""Check final workbook dimensions, sources, cached chart values, and HTML IDs."""
import json
import math
import re
import sys
from pathlib import Path

from openpyxl import load_workbook

directory = Path(sys.argv[1])
workbook_file = directory / "模型.xlsx"
model_file = Path(sys.argv[2])
model = json.loads(model_file.read_text(encoding="utf-8"))
html = (directory / "图集.html").read_text(encoding="utf-8")
embedded = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)
assert json.loads(embedded[1]) == model["charts"]
workbook = load_workbook(workbook_file)
cached = load_workbook(workbook_file, data_only=True)

for sheet in workbook:
    assert sheet.sheet_view.zoomScale == 100
    assert not sheet.sheet_view.showGridLines
assert sum(len(sheet._charts) for sheet in workbook) == len(model["charts"])

for spec in model["charts"]:
    chart_id = spec["id"]
    sheet = workbook[chart_id]
    assert len(sheet._charts) == 1
    chart = sheet._charts[0]
    assert (chart.anchor.ext.cx, chart.anchor.ext.cy) == (4320000, 2880000)
    if spec.get("x_title"):
        paragraphs = chart.x_axis.title.tx.rich.p
        assert "".join(run.t for paragraph in paragraphs for run in paragraph.r) == spec["x_title"]
    assert chart.x_axis.majorTickMark == chart.y_axis.majorTickMark == "out"
    assert len(chart.series) == len(spec["series"])
    last_col = len(spec["labels"]) + 1
    for col, (series, series_spec) in enumerate(zip(chart.series, spec["series"]), 2):
        column = sheet.cell(1, col).column_letter
        assert series.val.numRef.f.replace("'", "") == f"{chart_id}!${column}$2:${column}${last_col}"
        for row, (label, value) in enumerate(zip(spec["labels"], series_spec["values"]), 2):
            assert cached[chart_id].cell(row, 1).value == label
            cell = cached[chart_id].cell(row, col)
            if value is None:
                assert cell.value == "#N/A" and cell.data_type == "e"
            else:
                assert math.isclose(cell.value, value, rel_tol=1e-12, abs_tol=1e-12)
    print(f"{chart_id} | 12 × 8 cm | 轴刻度外侧 | 本表数据与HTML相符")
print(f"全工作表 {len(workbook.worksheets)} 张，缩放100%，无网格线。")
