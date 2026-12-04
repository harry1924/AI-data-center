"""Test three supported live edits on cache-free scratch workbooks."""
from argparse import ArgumentParser
import math
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from openpyxl import load_workbook

from clear_formula_cache import clear

EDITS = {
    "base2026": ("baseline_ai_2026", {"B": 500}),
    "wealth_double": ("mpc_wealth", {"B": lambda x: 2*x, "C": lambda x: 2*x}),
    "equipment_va": ("domestic_va", {"C": .25}),
}

def prepare(source, destination, scenario):
    key, changes = EDITS[scenario]
    book = load_workbook(source, read_only=True, data_only=True)
    try:
        row = next(i for i, cells in enumerate(book["参数"].values, 1) if cells[0] == key)
        changes = {
            f"{col}{row}": fn(book["参数"][f"{col}{row}"].value) if callable(fn) else fn
            for col, fn in changes.items()
        }
        print(f"{scenario}: {key}, parameter cells {changes}")
        clear(source, destination, changes={"参数": changes})
    finally:
        book.close()

def result(sheet, key, columns):
    for row in sheet.values:
        if row[:columns] == key:
            return row
    raise KeyError(key)

def plotted_value(path, sheet, coordinate):
    chart_ns = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
    with ZipFile(path) as book:
        for name in book.namelist():
            if not name.startswith("xl/charts/chart") or not name.endswith(".xml"):
                continue
            chart = ElementTree.fromstring(book.read(name))
            for ref in chart.iter(chart_ns+"numRef"):
                formula = ref.findtext(chart_ns+"f", "")
                if formula.replace("'", "").replace("$", "").startswith(f"{sheet}!{coordinate}:"):
                    points = ref.findall(f"{chart_ns}numCache/{chart_ns}pt")
                    return float(next(point.findtext(chart_ns+"v") for point in points if point.get("idx")=="0"))
    raise KeyError((sheet, coordinate))


def verify(before_path, folder):
    original = load_workbook(before_path, data_only=True, read_only=True)
    originals = {"annual": original["年度"], "th": original["反向阈值"]}
    a0 = {"rate": result(originals["annual"], ("rate_recover", "fixed", 2027), 3),
          "finance": result(originals["annual"], ("finance", "fixed", 2027), 3),
          "standard": result(originals["annual"], ("std_recover", "fixed", 2027), 3)}
    for scenario in EDITS:
        changed = load_workbook(folder / f"{scenario}.xlsx", read_only=True, data_only=True)
        try:
            annual, threshold = changed["年度"], changed["反向阈值"]
            print(scenario)
            if scenario == "base2026":
                rate = result(annual, ("rate_recover", "fixed", 2027), 3)
                ratio = 500 / abs(a0["rate"][3] / .1)
                chart0, chart1 = original["F04d"]["B2"].value, changed["F04d"]["B2"].value
                print("2027 investment, annual GDP growth gap, F04d B2:",
                      (a0["rate"][3], a0["rate"][11], chart0), "->", (rate[3], rate[11], chart1))
                assert math.isclose(rate[3],-50,abs_tol=1e-9)
                assert math.isclose(rate[11],ratio*a0["rate"][11],rel_tol=1e-8)
                assert math.isclose(chart1,ratio*chart0,rel_tol=1e-8)
                cache=plotted_value(folder/f"{scenario}.xlsx","F04d","B2")
                assert math.isclose(cache,chart1,rel_tol=1e-12)
                print("F04d actual regenerated chart series cache:",cache)
            if scenario in ("wealth_double", "equipment_va"):
                row = result(annual, ({"wealth_double": "finance", "equipment_va": "std_recover"}[scenario], "fixed", 2027), 3)
                a = a0["finance" if scenario=="wealth_double" else "standard"]
                cv = {"wealth_double": 5, "equipment_va": 4}[scenario]
                print("2027 first round / wealth contribution, annual GDP growth gap:",
                      (a[cv], a[11]), "->", (row[cv], row[11]))
                if scenario=="wealth_double":
                    assert math.isclose(row[cv],2*a[cv],rel_tol=1e-8)
                    assert row[11]<a[11]
                else:
                    assert row[cv]>a[cv]
                    assert row[11]>a[11]
                    before_q, after_q = original["季度"], changed["季度"]
                    key = ("std_recover", "fixed", "2027Q1")
                    values0, values1 = result(before_q, key, 3), result(after_q, key, 3)
                    labels = next(before_q.values)
                    for label, compare in (("隐含进口及边界差", lambda a,b:b<a),
                                           ("首轮劳动报酬", lambda a,b:b>a),
                                           ("首轮就业（千人）", lambda a,b:b>a)):
                        pos = labels.index(label)
                        a_value,b_value = values0[pos],values1[pos]
                        print("2027Q1",label,a_value,"->",b_value)
                        assert compare(a_value,b_value)
                coord, thcoord = ("C2", "E23") if scenario=="wealth_double" else ("B2","E2")
                old, new = original["F13a"][coord].value, changed["F13a"][coord].value
                print(f"F13a {coord} and 阈值 {thcoord}:", old, "->", new)
                assert math.isclose(new,threshold[thcoord].value,rel_tol=1e-12)
                assert (new<old if scenario=="wealth_double" else new>old)
                cache=plotted_value(folder/f"{scenario}.xlsx","F13a",coord)
                assert math.isclose(cache,new,rel_tol=1e-12)
                print("F13a actual regenerated chart series cache:",cache)
            for name in ("F08a","F14a"):
                assert math.isclose(changed[name]["B2"].value, original[name]["B2"].value, rel_tol=1e-13)
                assert any("静态快照" in str(x) for x in next(changed[name].values)), name
            print("F08a and F14a intentionally unchanged and marked as static")
        finally:
            changed.close()
    original.close()

if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("prepare","verify"))
    p.add_argument("source",type=Path)
    p.add_argument("folder",type=Path)
    a=p.parse_args()
    if a.action=="prepare":
        a.folder.mkdir(parents=True,exist_ok=True)
        for edit in EDITS:
            prepare(a.source,a.folder/f"{edit}.xlsx",edit)
    else:
        verify(a.source,a.folder)
