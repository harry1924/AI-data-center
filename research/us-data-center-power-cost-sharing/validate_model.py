"""Audit a generated baseline or build a temporary non-default clone."""
import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from xml.etree import ElementTree as ET

import openpyxl
from pptx import Presentation

from chart_presentation import styled_charts


def assert_close(expected, value):
    assert isinstance(value, (float, int)) and math.isclose(expected, value, abs_tol=1e-8), (expected, value)


def strip_caches(source, target):
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with ZipFile(source) as original, ZipFile(target, "w") as empty:
        for name in original.namelist():
            payload = original.read(name)
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"):
                node = ET.fromstring(payload)
                for cell in node.iter(ns + "c"):
                    if cell.find(ns + "f") is not None:
                        cached = cell.find(ns + "v")
                        if cached is not None:
                            cell.remove(cached)
                        cell.attrib.pop("t", None)
                payload = ET.tostring(node)
            empty.writestr(name, payload)


def recheck(root, directory):
    before = openpyxl.load_workbook(directory / "模型.xlsx", data_only=True)
    links = openpyxl.load_workbook(directory / "模型.xlsx")
    path = root / "uncached.xlsx"
    strip_caches(directory / "模型.xlsx", path)
    calculated = root / "recheck"
    subprocess.run(["soffice", f"-env:UserInstallation={(root/'lo').as_uri()}", "--headless", "--convert-to", "xlsx",
                    "--outdir", str(calculated), str(path)], check=True, capture_output=True, timeout=100)
    after = openpyxl.load_workbook(calculated / "uncached.xlsx", data_only=True)
    count = 0
    for sheet in links:
        for row in sheet:
            for cell in row:
                if cell.data_type == "f":
                    expected = before[sheet.title][cell.coordinate].value
                    actual = after[sheet.title][cell.coordinate].value
                    if isinstance(expected, (float, int)):
                        assert_close(expected, actual)
                    else:
                        assert expected == actual, (sheet.title, cell.coordinate, expected, actual)
                    count += 1
    return before, count


def audit(root, directory, variant):
    captured, count = recheck(root, directory)
    inputs = captured["Inputs"]
    peak = max(inputs["B13"].value, inputs["B14"].value)
    annual_extra = inputs["B2"].value*inputs["B3"].value*12000*peak*inputs["B12"].value/1e6
    assert_close(12.96 if variant else 11.52, annual_extra)
    assert_close(annual_extra, captured["Bridge"]["B7"].value)
    ledger = captured["Cash_Ledger"]
    rent = inputs["B8"].value*inputs["B9"].value + inputs["B31"].value
    transfer = annual_extra*inputs["B23"].value
    assert_close(rent, ledger["B3"].value)
    assert_close(-rent, ledger["C3"].value)
    assert_close(transfer, ledger["E8"].value)
    assert_close(-transfer, ledger["F8"].value)
    assert_close(0, ledger["G13"].value)
    assert_close(ledger["D10"].value - annual_extra - captured["Bridge"]["B13"].value, ledger["G10"].value)
    assert_close(ledger["F12"].value, captured["GPU"]["D6"].value)
    assert_close(annual_extra, captured["Power_Bridge"]["G3"].value)
    quarters = captured["Quarter"]
    live = {}
    for row in list(quarters.values)[1:]:
        if row[20] > 0:
            live.setdefault(row[0], {})[round(row[20]*100)] = row
    for case, stages in live.items():
        assert set(stages) == {25, 50, 75, 100}, case
        for stage, load in ((25,.375),(50,.5),(75,.625),(100,.75)):
            row = stages[stage]
            assert_close(stage/100*inputs["B27"].value, row[31])
            assert_close(load, row[32])
            assert_close(load*120*8760*50/4/1e6, row[33])
            assert_close(rent/4, row[26])
            assert_close(120, row[11])
            assert_close(inputs["B24"].value, row[38])
        steady = stages[100]
        old = case in {"基准", "仅提速"}
        assert_close(ledger["D10" if old else "G10"].value, steady[23]*4)
        assert_close(ledger["B10" if old else "E10"].value, steady[10]*4)
        assert_close(ledger["C10" if old else "F10"].value, steady[22]*4)
    gpu = captured["GPU"]
    assert_close(gpu["C8"].value-gpu["G8"].value, gpu["D8"].value-gpu["F8"].value)
    assert_close(transfer, (gpu["G8"].value-gpu["F8"].value)*inputs["B24"].value/100)
    model = json.loads((directory/"model.json").read_text())
    chart = next(c for c in model["charts"] if c["id"]=="P03")
    assert_close(annual_extra, chart["series"][3]["values"][1])
    gpu_spec = next(c for c in model["charts"] if c["id"]=="P07")
    assert f'{inputs["B32"].value:g}年' in gpu_spec["title"]
    assert f'残值{inputs["B33"].value:.0%}' in gpu_spec["title"]
    assert f'降价{inputs["B34"].value:.0%}' in gpu_spec["series"][2]["name"]
    subprocess.run([sys.executable, "check_charts.py", ".", "model.json"], cwd=directory, check=True)
    deck = Presentation(directory / "presentation.pptx")
    charts = {shape.name: shape.chart for slide in deck.slides for shape in slide.shapes if shape.has_chart}
    assert {"P03", "P06", "P07", "P08", "P09"} <= charts.keys()
    for spec in styled_charts(model):
        if spec["id"] not in charts:
            continue
        native = charts[spec["id"]]
        assert len(native.series) == len(spec["series"])
        if spec.get("tick_suffix"):
            assert [category.label for category in native.plots[0].categories] == spec["tick_labels"]
        for series, shared in zip(native.series, spec["series"]):
            for native_value, expected in zip(series.values, shared["values"], strict=True):
                if expected is None:
                    assert native_value is None
                else:
                    assert_close(expected, native_value)
    print(json.dumps({
        "recalculated_formula_cells": count,
        "editable_ppt_charts": len(charts),
        "tariff_usd_per_kw_month": inputs["B12"].value,
        "cash_capex_m": inputs["B8"].value,
        "pass_through": inputs["B23"].value,
        "new_fee_m": annual_extra,
        "facility_rent_m": rent,
        "gpu_operating_cash_m": ledger["F10"].value,
        "developer_return_pct": captured["Bridge"]["B18"].value,
    }, ensure_ascii=False))


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, help="Build and test the non-default clone")
    args = parser.parse_args()
    source = Path(__file__).resolve().parent
    with TemporaryDirectory(prefix="power-model-test-") as temp:
        root = Path(temp)
        directory = source
        if args.template:
            directory = root/"case"
            shutil.copytree(source, directory, ignore=shutil.ignore_patterns("*.pptx", "*.xlsx", "图集.html", "model.json", "__pycache__", "*.pdf"))
            parameters = directory/"parameters.json"
            specs = json.loads(parameters.read_text())
            for row, value in {"12":9, "8":1250, "23":.65, "32":5, "33":.15, "34":.12}.items():
                specs[row]["value"] = value
            parameters.write_text(json.dumps(specs, ensure_ascii=False))
            for script in [
                ["model.py", "base.json"],
                ["merge_cornell.py", "base.json", "data/cornell_margins.csv", "model.json"],
                ["build_charts.py", "model.json"],
                ["build_deck.py", str(args.template.resolve()), "model.json", "presentation.pptx"],
            ]:
                subprocess.run([sys.executable, *script], cwd=directory, check=True, timeout=120)
        audit(root, directory, bool(args.template))


if __name__ == "__main__":
    run()
