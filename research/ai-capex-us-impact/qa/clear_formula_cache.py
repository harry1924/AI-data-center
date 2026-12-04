"""Create a scratch XLSX with every worksheet formula cache removed."""
from argparse import ArgumentParser
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import re

from lxml import etree

WORKSHEET = re.compile(r"xl/worksheets/sheet\d+\.xml")
NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
FORMULAS = etree.XPath(".//s:c[s:f]", namespaces=NS)
VALUES = etree.XPath("s:v | s:is", namespaces=NS)
VALUE_CELL = etree.XPath(".//s:c[@r=$address and not(s:f)]/s:v", namespaces=NS)

def clear(source, destination, changes=None):
    paths = {}
    if changes:
        with ZipFile(source) as workbook:
            contents = etree.fromstring(workbook.read("xl/workbook.xml"))
            relations = etree.fromstring(workbook.read("xl/_rels/workbook.xml.rels"))
            targets = {rel.get("Id"): rel.get("Target") for rel in relations}
            rel_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
            for sheet in contents.xpath("s:sheets/s:sheet", namespaces=NS):
                name = sheet.get("name")
                if name in changes:
                    target = targets[sheet.get(rel_ns + "id")]
                    paths[target.lstrip("/") if target.startswith("/") else "xl/" + target] = changes[name]
        if len(paths) != len(changes):
            raise KeyError("Missing worksheet for input edits")
    if source.resolve() == destination.resolve() or destination.exists():
        raise ValueError("Specify a new scratch XLSX path")
    formulas = removed = 0
    with ZipFile(source) as original, ZipFile(destination, "x", compression=ZIP_DEFLATED) as scratch:
        for name in original.namelist():
            raw = original.read(name)
            if WORKSHEET.fullmatch(name):
                sheet = etree.fromstring(raw)
                for address, value in paths.get(name, {}).items():
                    cells = VALUE_CELL(sheet, address=address)
                    if len(cells) != 1 or cells[0].getparent().get("t") not in (None, "n"):
                        raise ValueError(f"{address}: edit requires one numeric input cell")
                    cells[0].text = str(value)
                for cell in FORMULAS(sheet):
                    formulas += 1
                    for cached_value in VALUES(cell):
                        cell.remove(cached_value)
                        removed += 1
                    cell.attrib.pop("t", None)
                assert all(not VALUES(cell) for cell in FORMULAS(sheet)), name
                raw = etree.tostring(sheet)
            scratch.writestr(name, raw)
    print(f"Cleared worksheet formula caches: {removed}; formula cells: {formulas}; caches remaining: 0")

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    arguments = parser.parse_args()
    clear(arguments.source, arguments.destination)
