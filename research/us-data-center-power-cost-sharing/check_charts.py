"""Verify editable and linked R4 chart data against the shared model."""
import json
import math
import re
import sys
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_from_string

from chart_presentation import styled_charts
from check_excel_chart_geometry import verify


def check(directory, model_file):
    workbook_file = directory / "模型.xlsx"
    charts = styled_charts(json.loads(model_file.read_text(encoding="utf-8")))
    html = (directory / "图集.html").read_text(encoding="utf-8")
    embedded = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)
    assert json.loads(embedded[1]) == charts
    verify(workbook_file, len(charts))
    workbook = load_workbook(workbook_file)
    cached = load_workbook(workbook_file, data_only=True)
    assert sum(len(sheet._charts) for sheet in workbook) == len(charts)

    for spec in charts:
        chart_id = spec["id"]
        sheet = workbook[chart_id]
        assert sheet.sheet_state == "visible"
        assert len(sheet._charts) == 1
        chart = sheet._charts[0]
        assert chart.x_axis.title is None and chart.y_axis.title is None
        assert chart.x_axis.majorTickMark == chart.y_axis.majorTickMark == "out"
        assert chart.x_axis.tickLblPos == "low"
        assert chart.x_axis.majorGridlines is None and chart.y_axis.majorGridlines is None
        assert chart.y_axis.dispUnits.custUnit == 1
        unit_runs = chart.y_axis.dispUnits.dispUnitsLbl.tx.rich.p
        assert "".join(run.t for paragraph in unit_runs for run in paragraph.r) == spec["display_unit"]
        assert len(chart.series) == len(spec["series"])
        last_row = len(spec["labels"]) + 1
        for col, (series, displayed) in enumerate(zip(chart.series, spec["series"]), 2):
            letters = sheet.cell(1, col).column_letter
            assert series.tx.strRef.f.replace("'", "") == f"{chart_id}!{'$'+letters+'$1'}"
            assert series.val.numRef.f.replace("'", "") == f"{chart_id}!${letters}$2:${letters}${last_row}"
            cat = series.cat.strRef or series.cat.numRef
            sheet_ref, cell_range = cat.f.replace("'", "").split("!")
            first_cell, last_cell = cell_range.replace("$", "").split(":")
            x_column, first_index = coordinate_from_string(first_cell)
            last_column, last_index = coordinate_from_string(last_cell)
            assert sheet_ref == chart_id and x_column == last_column and first_index == 2 and last_index == last_row
            points = {point.idx: point.v for point in series.val.numRef.numCache.pt}
            seen_labels = spec.get("tick_labels", spec["labels"])
            step = spec.get("tick_step", 1)
            for index, (label, value) in enumerate(zip(seen_labels, displayed["values"])):
                assert cached[chart_id].cell(index + 2, 1).value in (label, spec["labels"][index])
                if x_column != "A":
                    x_label = cached[chart_id][f"{x_column}{index + 2}"].value
                    if index % step == 0 or index == last_row-2:
                        allowed = (label,) if spec.get("tick_suffix") else (label, spec["labels"][index])
                        assert x_label in allowed, (chart_id, index, x_label)
                    else:
                        assert x_label in (None, ""), (chart_id, index, x_label)
                cell = cached[chart_id].cell(index + 2, col)
                if value is None:
                    assert cell.value == "#N/A" and cell.data_type == "e"
                    assert index not in points, (chart_id, index, points)
                else:
                    assert math.isclose(cell.value, value, rel_tol=1e-12, abs_tol=1e-12)
                    assert math.isclose(points[index], value, rel_tol=1e-12, abs_tol=1e-12)
        print(f"{chart_id} · 无轴标题或网格线 · 原生单位标签 · 本表数据与HTML相符")


if __name__ == "__main__":
    check(Path(sys.argv[1]), Path(sys.argv[2]))
