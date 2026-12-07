"""Check repaired geometry and compatibility output independently of the renderer."""
import csv
from hashlib import sha256
from math import isclose
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile

import fitz
from lxml import etree
from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries
from PIL import Image
from pptx import Presentation

from build_chart_workbook import HERE, PAGES, panel_set
from build_presentation import STEM, C
from chart_delivery import aligned_dual_scales
from temporal_charts import DUAL, IDS

XLSX = HERE/"AI投资与美国GDP_PPT图表底稿.xlsx"
values = load_workbook(XLSX,data_only=True)
panels, _ = panel_set()
charts = [cid for page in PAGES for cid in page]
coordinate_counts = signed_counts = 0


def series_values(series, tag, sheet):
    global coordinate_counts
    ref = series.find(C+tag+"/"+C+"numRef")
    assert ref is not None, (tag,sheet.title)
    tab, address = ref.findtext(C+"f").rsplit("!",1)
    assert tab.strip("'")==sheet.title
    first_col, first_row, last_col, last_row = range_boundaries(address)
    assert first_col==last_col
    cells = [sheet.cell(row,first_col).value for row in range(first_row,last_row+1)]
    cache = ref.find(C+"numCache")
    assert int(cache.find(C+"ptCount").get("val"))==len(cells)
    for point in cache.findall(C+"pt"):
        index = int(point.get("idx"))
        assert isclose(float(point.findtext(C+"v")),cells[index],abs_tol=1e-10)
        coordinate_counts+=1
    return cells


with ZipFile(HERE/f"{STEM}.pptx") as archive:
    for index,cid in enumerate(charts,1):
        root = etree.fromstring(archive.read(f"ppt/charts/chart{index}.xml"))
        errors = root.findall(".//"+C+"errBars")
        assert not root.findall(".//"+C+"numLit"), cid
        if cid not in IDS:
            assert not errors,cid
            continue
        spec = panels[cid][2]
        sheet = values[cid]
        scatter = root.findall(".//"+C+"scatterChart/"+C+"ser")
        numerical_columns = [s for s in spec["series"] if s["kind"]=="column"]
        assert len(errors)==len(numerical_columns), cid
        stacks = []
        for series,column in zip((s for s in scatter if s.find(C+"errBars") is not None),numerical_columns):
            x = series_values(series,"xVal",sheet)
            mid = series_values(series,"yVal",sheet)
            error = series.find(C+"errBars")
            plus = series_values(error,"plus",sheet)
            minus = series_values(error,"minus",sheet)
            assert plus==minus and len(plus)==len(mid)==len(x)==len(column["values"])
            assert error.find(C+"noEndCap").get("val")=="1"
            for i,(center,spread,original) in enumerate(zip(mid,plus,column["values"])):
                factor = 1
                if cid in DUAL:
                    (lo,hi,*_),(lo2,hi2,*_) = aligned_dual_scales(spec)
                    factor = (hi-lo)/(hi2-lo2)
                start = sum(prior[i] for prior in stacks if (prior[i]<0)==(original<0))
                a,b = sorted((start*factor,(start+original)*factor))
                assert isclose(center-spread,a,abs_tol=1e-10)
                assert isclose(center+spread,b,abs_tol=1e-10)
                signed_counts += 1
            stacks.append(column["values"])
        for series in (s for s in scatter if s.find(C+"errBars") is None):
            xs = series_values(series,"xVal",sheet)
            ys = series_values(series,"yVal",sheet)
            assert len(xs)==len(ys)
            name = series.findtext(".//"+C+"tx//"+C+"v") or ""
            if name in ("2026Q4","2027Q1","2027"):
                assert len(xs)==2 and xs[0]==xs[1] and ys[0]<ys[1],(cid,name)
            else:
                assert all(a<b for a,b in zip(xs,xs[1:])),(cid,name)
pdf = fitz.open(HERE/f"{STEM}.pdf")
snapshots = Presentation(HERE/f"{STEM}_截图版.pptx")
assert len(pdf)==len(snapshots.slides)==13
native = Presentation(HERE/f"{STEM}.pptx")
with (HERE/"qa"/"html-chart-screenshots.csv").open(encoding="utf-8-sig") as source_file:
    rows = list(csv.DictReader(source_file))
assert [row["chart_id"] for row in rows] == charts
manifest = {row["chart_id"]: row for row in rows}
for i,(page,slide) in enumerate(zip(pdf,snapshots.slides),1):
    source = native.slides[i-1]
    original_charts = [shape for shape in source.shapes if shape.has_chart]
    assert not any(shape.has_chart for shape in slide.shapes)
    images = [shape for shape in slide.shapes if shape.name.endswith(" 配图截图")]
    assert len(images) == (0 if i == 1 else 2)
    if i == 1:
        assert slide.shapes._spTree.xml == source.shapes._spTree.xml
    else:
        retained = {shape.name: shape for shape in slide.shapes if shape.has_text_frame}
        for shape in source.shapes:
            if shape.is_placeholder or shape.name == "文本框 2" or shape.name.endswith(" 预测口径"):
                assert retained[shape.name]._element.xml == shape._element.xml
    for frame, image in zip(original_charts, images):
        assert image.name == frame.name + " 配图截图"
        title = "\n".join(shape.text for shape in slide.shapes if shape.name == frame.name + " 图题")
        record = manifest[frame.name]
        assert title == record["title"] and record["slide"] == str(i)
        assert image.image.size == (1800,1200)
        assert image.crop_left == image.crop_right == image.crop_bottom == 0
        assert isclose(image.crop_top, 28.5 / 400, abs_tol=1e-5)
        assert isclose(image.width / image.height, 1.5 / (1 - image.crop_top), rel_tol=1e-5)
        assert sha256(image.image.blob).hexdigest() == record["png_sha256"]
# Use a fresh rendering context for the original 108 dpi proof pages.
with fitz.open(HERE/f"{STEM}.pdf") as proof:
    for i, page in enumerate(proof, 1):
        pixels = page.get_pixmap(matrix=fitz.Matrix(1.5,1.5),alpha=False)
        assert pixels.samples==Image.open(HERE/"qa/slides"/f"{i:02d}.png").convert("RGB").tobytes()
print(f"{signed_counts} signed column intervals; {coordinate_counts} native XY and error-bound cache points verified.")
print("No literal address error bars. 13 native PDF pages match their PNGs. All 24 embedded images match the Chromium HTML screenshots; slide copy and chart titles are editable.")
