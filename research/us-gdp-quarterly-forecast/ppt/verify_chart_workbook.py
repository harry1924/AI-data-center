"""Verify the workbook data and native chart caches against the R9 inputs."""
import csv
from decimal import Decimal, ROUND_HALF_UP
from math import isclose
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile

from lxml import etree
from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries

from build_chart_workbook import DATA, HERE, PAGES, ROOT, TEMPORAL, panel_set

BASE = "dbed7567fe54ea0dad9e2f3653dced6dafc76771"
chart_ns = {"c":"http://schemas.openxmlformats.org/drawingml/2006/chart"}
book = HERE / "AI投资与美国GDP_PPT图表底稿.xlsx"
values = load_workbook(book, data_only=True, read_only=True)
pairs, _ = panel_set()
slots = [chart for pair in PAGES for chart in pair]
points = 0
for cid in slots:
    _, _, spec = pairs[cid]
    rows = list(values[cid].values)
    assert [str(row[0]) for row in rows[1 : len(spec["labels"])+1]] == [str(label) for label in spec["labels"]], cid
    for j, series in enumerate(spec["series"], 1):
        for row, expected in zip(rows[1:], series["values"]):
            actual = row[j]
            assert actual == "#N/A" if expected is None else isclose(actual, expected, abs_tol=1e-12), cid
            points += 1

with ZipFile(book) as archive:
    require_xy = {"P06R_US_GDP","G13e","G13c","G13d","G15a","G10a","G10b"}
    axis_ranges = {}
    cached_points = 0
    for i, cid in enumerate(slots, 1):
        xml = etree.fromstring(archive.read(f"xl/charts/chart{i}.xml"))
        assert all(tick == "out" for tick in xml.xpath("//c:majorTickMark/@val", namespaces=chart_ns)), cid
        assert bool(xml.xpath("//c:scatterChart", namespaces=chart_ns)) == (cid in require_xy or cid in TEMPORAL), cid
        for series in xml.xpath("//c:ser", namespaces=chart_ns):
            for reference in series.xpath("./*/c:numRef", namespaces=chart_ns):
                ref = reference.findtext("c:f", namespaces=chart_ns)
                tab, address = ref.rsplit("!", 1)
                assert tab.strip("'") == cid, (cid, ref)
                c1, r1, c2, r2 = range_boundaries(address)
                assert c1 == c2
                source = list(values[cid].iter_rows(min_row=r1,max_row=r2,min_col=c1,max_col=c2,values_only=True))
                for point in reference.xpath("c:numCache/c:pt", namespaces=chart_ns):
                    actual = float(point.findtext("c:v", namespaces=chart_ns))
                    expected = source[int(point.get("idx"))][0]
                    if isinstance(expected, (int,float)):
                        assert isclose(actual, expected, abs_tol=1e-12), (cid, ref, expected, actual)
                        cached_points += 1
        if cid in {"G13c","G13d"}:
            axis_ranges[cid] = [
                (x.tag, x.attrib) for x in xml.xpath("//c:valAx/c:scaling/*|//c:valAx/c:majorUnit", namespaces=chart_ns)]
    assert axis_ranges["G13c"] == axis_ranges["G13d"]
    drawings = [name for name in archive.namelist() if re.fullmatch(r"xl/drawings/drawing\d+\.xml", name)]
    assert len(drawings) == 24
    for name in drawings:
        xml = etree.fromstring(archive.read(name))
        anchor, = xml.xpath('//*[local-name()="twoCellAnchor"]')
        bounds = []
        for end in ("from","to"):
            coords = {node.tag.rsplit("}",1)[-1]:int(node.text)
                      for node in anchor.xpath(f'./*[local-name()="{end}"]/*')}
            bounds.append((coords["col"]*64*9525+coords["colOff"],
                           coords["row"]*20*9525+coords["rowOff"]))
        assert tuple(stop-start for start,stop in zip(*bounds)) == (4320000,2880000), name
    for name in archive.namelist():
        if re.fullmatch(r"xl/worksheets/sheet\d+\.xml",name):
            xml = etree.fromstring(archive.read(name))
            view = xml.xpath('//*[local-name()="sheetView"]')[0]
            assert view.get("zoomScale") == "100" and view.get("showGridLines") == "0"

us = pairs["P06R_US_GDP"][2]
annual = pairs["P08R_ANNUAL_CHANGE"][2]
loss = pairs["P12R_CUMULATIVE_LOSS"][2]
assert len(us["labels"]) == 13 and len(annual["labels"]) == 6 and len(loss["labels"]) == 13
i = us["labels"].index("10")
a, b = [series["values"][i] for series in us["series"]]
assert round(a,6) == .058182 and round(b,6) == .087986
i = annual["labels"].index("2028")
annual_2028 = [series["values"][i] for series in annual["series"]]
assert all(round(a,3)==b for a,b in zip(annual_2028,[-.194,-.563,-.757]))
assert round(loss["series"][2]["values"][-1],6) == 88.288884
frozen = [*DATA.rglob("*.csv"), *(ROOT/"reports").glob("*.html"),
          *(ROOT/"reports").glob("*.xlsx"), *(ROOT/"reports").glob("*.zip")]
assert len(list(DATA.rglob("*.csv"))) == 141
for path in frozen:
    rel = path.relative_to(ROOT)
    baseline = subprocess.check_output(["git","show",f"{BASE}:research/{ROOT.name}/{rel}"],cwd=ROOT)
    assert path.read_bytes() == baseline, rel
assert not subprocess.check_output(["git","diff",BASE,"--name-only","--","data","scripts","rebuild.py"],cwd=ROOT)
print(f"24 native charts (12 × 8 cm, outward ticks), {points} table cells and {cached_points} numeric chart-cache points checked.")
print(f"US-listed +10% GDP effects: {a:.9f}, {b:.9f} pp (2027, 2028).")
print("2028 change bridge:", *(f"{x:.9f}" for x in annual_2028))
print(f"2029Q4 cumulative IW output loss: {loss['series'][2]['values'][-1]:.9f} billion.")
print("141 calculation CSVs, research HTML/XLSX/PNG, model and parameters match R9.")

# Check the reader's entry points against the actual presentation order,
# including the labels and selection used in the browser screenshots.
with (HERE/"qa"/"html-chart-screenshots.csv").open(encoding="utf-8-sig") as stream:
    screenshots = list(csv.DictReader(stream))
assert values.active.title == "按页查阅"
guide = list(values["按页查阅"].values)[4:]
assert [(r[0],r[2],r[3]) for r in guide] == [
    (int(s["slide"]), ("左图","右图")[i % 2], s["title"]) for i,s in enumerate(screenshots)]
claims = list(values["正文数字"].iter_rows(min_row=5))
for line in claims:
    rounded, computed = line[4], line[6].value
    digits = len(rounded.number_format.partition(".")[2])
    quantum = Decimal(1).scaleb(-digits)
    assert Decimal(str(computed)).quantize(quantum, rounding=ROUND_HALF_UP) == Decimal(str(rounded.value))
rows = list(values["配图数据"].values)[4:]
assert {r[1] for r in rows} == set(slots)
assert [r[4] for r in rows if r[1]=="G15a" and r[7]=="图中读数"] == [
    float(row[k]) for row in csv.DictReader((DATA/"capex_sensitivity_chart_annual.csv").read_text().splitlines())
    if abs(float(row["ai_growth_2027_pct"])-77.287731)<1e-6 for k in ("gdp_2027","gdp_2028")]
with ZipFile(book) as archive:
    chart = etree.fromstring(archive.read(f"xl/charts/chart{slots.index('G15a')+1}.xml"))
    label_indices = chart.xpath("//c:dLbl[c:showVal/@val='1']/c:idx/@val",namespaces=chart_ns)
    assert label_indices == ["4","4"]
print(f"{len(guide)} slide positions, {len(claims)} printed figures, {len(rows)} chart data rows "
      f"({sum(r[4]=='#N/A' for r in rows)} missing) and {sum(r[7]=='图中读数' for r in rows)} slide callouts verified.")
