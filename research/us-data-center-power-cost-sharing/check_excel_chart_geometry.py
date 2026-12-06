"""Project fallback for the macro skill's unavailable workbook geometry checker."""
import argparse
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET

NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
      "c": "http://schemas.openxmlformats.org/drawingml/2006/chart"}


def verify(path, expected):
    chart_count = 0
    with ZipFile(path) as archive:
        sheets = [name for name in archive.namelist()
                  if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")]
        for name in sheets:
            view = ET.fromstring(archive.read(name)).find(".//s:sheetView", NS)
            assert view is not None and view.get("zoomScale") == "100", name
            assert view.get("showGridLines") == "0", name
        for name in archive.namelist():
            if not name.startswith("xl/drawings/drawing") or not name.endswith(".xml"):
                continue
            drawing = ET.fromstring(archive.read(name))
            for anchor in drawing:
                if anchor.find(".//c:chart", NS) is None:
                    continue
                extent = anchor.find("xdr:ext", NS)
                assert extent is not None, (name, "chart needs a physical object extent")
                width, height = (int(extent.get(axis)) / 360000 for axis in ("cx", "cy"))
                assert abs(width - 12) <= .05 and abs(height - 8) <= .05, (name, width, height)
                chart_count += 1
                print(f"{name} · {width:g} × {height:g} cm")
        assert chart_count > 0 and (expected is None or chart_count == expected), chart_count
    print(f"{chart_count} × 12 × 8 cm · {len(sheets)} 工作表显式100%且无网格线")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--expected-charts", type=int)
    arguments = parser.parse_args()
    verify(arguments.workbook, arguments.expected_charts)
