"""Change the input in temporary workbook copies and recalculate them in Calc."""
import csv
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
BOOK = HERE / "AI投资与美国GDP_PPT图表底稿.xlsx"
SHEET = "投资增速测算"


def create_cases(path, inputs):
    # A single Calc session evaluates the exact published worksheet formulas for
    # every input. Excel formulas on this sheet reference only the sheet itself.
    # openpyxl clears cached formula values so Calc evaluates every test case.
    book = load_workbook(BOOK)
    original = book[SHEET]
    for i, value in enumerate(inputs):
        ws = original if i == 0 else book.copy_worksheet(original)
        ws.title = f"case-{i:02}"
        ws["B4"] = value
        assert all("!" not in cell.value for row in ws.iter_rows() for cell in row
                   if cell.data_type == "f")
    book.save(path)
    book.close()


with (HERE.parent / "data/ai_stress_annual.csv").open() as stream:
    rows = [r for r in csv.DictReader(stream) if float(r["stock_drop_pct"]) == 0]
by_year = {}
for row in rows:
    by_year.setdefault(int(row["year"]), {})[round(float(row["ai_investment_growth_2027_pct"])/100, 8)] = row
anchors = sorted(by_year[2027])
book = load_workbook(BOOK, read_only=False)
assert book["按页查阅"]["B3"].hyperlink.location == f"'{SHEET}'!B4"
assert any("B4" in v.sqref for v in book[SHEET].data_validations.dataValidation)
book.close()

with TemporaryDirectory() as temporary:
    folder = Path(temporary)
    out = folder/"calc"
    out.mkdir()
    inputs = [*anchors, -.10, .125, .30, .65, .80, float(by_year[2027][anchors[-1]]["ai_investment_growth_2027_pct"])/100,
              None, "无效输入", -.25, .90]
    path = folder/"edited-inputs.xlsx"
    create_cases(path, inputs)
    run = subprocess.run(["soffice", f"-env:UserInstallation={(folder/'profile').as_uri()}",
                          "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
                          "--outdir", str(out), str(path)], text=True, capture_output=True, check=True, timeout=240)
    print(subprocess.check_output(["soffice", "--version"], text=True).strip())
    destination = out/path.name
    assert destination.is_file(), run.stdout+run.stderr
    rep = load_workbook(destination, data_only=True, read_only=True)
    for i, raw in enumerate(inputs):
        ws = rep[f"case-{i:02}"]
        block = list(ws.iter_rows(min_row=5, max_row=10, max_col=6, values_only=True))
        mode = block[0][1]
        picked = round(raw, 8) if isinstance(raw, (float,int)) else None
        if picked is None or picked < anchors[0] or picked > anchors[-1]:
            assert all(v in ("",None) for r in block[3:] for v in r[2:]), (raw, block)
            assert mode == ("请输入百分比，例如 30%" if picked is None else "超出模型覆盖范围")
        else:
            assert mode == ("完整模型已运行档位" if picked in anchors else "相邻档位之间的插值估算")
            lower = max(x for x in anchors if x <= picked)
            upper = min(x for x in anchors if x >= picked)
            fraction = (picked-lower)/(upper-lower) if upper != lower else 0
            prior = float(by_year[2026][lower]["gdp_level_bn"])
            for year, r in zip(range(2027, 2030), block[3:]):
                reference = by_year[year][anchors[-1]]
                base_level = float(reference["gdp_level_bn"])
                base_rate = float(reference["gdp_calendar_pct"])/100
                lo = float(by_year[year][lower]["gdp_level_bn"])
                hi = float(by_year[year][upper]["gdp_level_bn"])
                level = lo*(1-fraction) + hi*fraction
                rate = level/prior - 1
                expected = [base_rate, rate, (rate-base_rate)*100, level/base_level-1, level-base_level]
                assert r[0] == year and all(math.isclose(a,b,abs_tol=1e-8,rel_tol=0)
                                             for a,b in zip(r[1:], expected)), (raw, r, expected)
                if picked in anchors:
                    source = by_year[year][picked]
                    assert math.isclose(r[3],float(source["gdp_growth_diff_pp"]),abs_tol=1e-8)
                    assert math.isclose(r[5],float(source["gdp_level_diff_bn"]),abs_tol=1e-8)
                prior = level
            if picked in (.30,anchors[-2]):
                print(f"{picked:.6%} 2027/28/29 GDP growth and pp changes: " +
                      ", ".join(f"{r[2]*100:.6f}% ({r[3]:+.6f} pp)" for r in block[3:]))
    rep.close()
    print(f"PASS: {len(inputs)} edited inputs; six anchors, five interior cases, full-precision baseline, blank, text and both bounds.")
