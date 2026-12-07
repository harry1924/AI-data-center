"""Verify the R9 display order and reuse the approved R8 PNG bytes."""
import io
import json
import re
import subprocess
from pathlib import Path
from zipfile import ZipFile

from lxml import html
from openpyxl import load_workbook
from playwright.sync_api import sync_playwright

BASE = "f79b2f9944c27ed79483b4a332500379ebc081c2"
ORDER = """G03 G02 G03b G09a G07c G13a G13e G13b G13c G07a G07b G09d G15a G15b
G09b G09c G10a G10b G08b G08e G08d G08f G01 G04 G05a G05b G05c G06a G06b G12a
G12b G12c G12d G08a G08c""".split()
EXCEL = ORDER[:9] + ["G13d"] + ORDER[9:]
PNG = ORDER[:9] + ["G13c"] + ORDER[9:]


def original(path):
    return subprocess.check_output(["git", "show", f"{BASE}:research/us-gdp-quarterly-forecast/{path}"])


gallery = next(Path("reports").glob("*.html"))
before, after = (html.fromstring(content) for content in (original(gallery), gallery.read_bytes()))
assert after.xpath("//article/@id") == ORDER
original_order = before.xpath("//article/@id")
assert [name for name in original_order if name != "G03b"] == [name for name in ORDER if name != "G03b"]
old_group, new_group = (tree.xpath('//article[@id="G03b"]/ancestor::section[1]')[0]
                        for tree in (before, after))
assert new_group.xpath(".//article/@id") == ["G03b"]
old_tables, new_tables = ([html.tostring(table) for table in group.xpath(".//table")]
                          for group in (old_group, new_group))
assert old_tables and old_tables == new_tables
assert any("年度核算贡献".encode("utf-8") in table
           for table in [html.tostring(item, encoding="utf-8") for item in new_group.xpath(".//caption")])
print("Annual contribution table moved with the unchanged G03b section.")

def payload(tree):
    content = json.loads(tree.xpath('//script[@id="chart-data"]/text()')[0])
    figures = content.pop("figures")
    return content, {figure["id"]: figure for figure in figures}

assert payload(before) == payload(after)
print("35 HTML cards in order and all chart payloads unchanged.")

book = next(Path("reports").glob("*.xlsx"))
old, new = (load_workbook(io.BytesIO(content)) for content in (original(book), book.read_bytes()))
assert [ws.title for ws in new if ws._charts] == EXCEL
for data_only in (False, True):
    old_read = load_workbook(io.BytesIO(original(book)), data_only=data_only, read_only=True)
    new_read = load_workbook(book, data_only=data_only, read_only=True)
    for name in old.sheetnames:
        left, right = list(old_read[name].values), list(new_read[name].values)
        if name == "图表来源":
            assert right[1:37] == sorted(left[1:37], key=lambda row: EXCEL.index(row[0]))
            assert left[:1] == right[:1] and left[37:] == right[37:]
        else:
            assert left == right, name
def normalize_axes(chart):
    ids = {}
    return re.sub(rb'(<c:(?:axId|crossAx) val=")(\d+)(")',
                  lambda m: m[1] + ids.setdefault(m[2], str(len(ids)).encode()) + m[3], chart)


with ZipFile(io.BytesIO(original(book))) as left, ZipFile(book) as right:
    old_ids = [sheet.title for sheet in old if sheet._charts]
    for i, name in enumerate(EXCEL, 1):
        old_index = old_ids.index(name) + 1
        assert normalize_axes(left.read(f"xl/charts/chart{old_index}.xml")) == normalize_axes(right.read(f"xl/charts/chart{i}.xml")), name
print("36 native chart sheets in order and worksheet cells, formulas and caches unchanged.")

archive = next(Path("reports").glob("*.zip"))
with ZipFile(io.BytesIO(original(archive))) as previous:
    entries = {item.filename: (item, previous.read(item)) for item in previous.infolist()}
    rank = {name: index for index, name in enumerate(ORDER)}
    names = sorted(entries, key=lambda name: rank[name.split()[0]])
    with ZipFile(archive, "w") as target:
        for name in names:
            target.writestr(*entries[name])
with ZipFile(archive) as target:
    assert [name.split()[0] for name in target.namelist()] == PNG
    assert all(target.read(name) == data for name, (_, data) in entries.items())
print("36 static PNG entries reordered with all image bytes unchanged.")

out = Path("/tmp/gdp-r9")
out.mkdir(exist_ok=True)
url = "http://127.0.0.1:45619/gallery"
with sync_playwright() as engine:
    browser = engine.chromium.launch(executable_path="/usr/bin/chromium", args=["--no-sandbox"])
    page = browser.new_page(viewport={"width": 1440, "height": 1080}, accept_downloads=True)
    page.route(url, lambda route: route.fulfill(body=gallery.read_bytes(), content_type="text/html; charset=utf-8"))
    page.goto(url)
    page.evaluate("document.fonts.ready")
    assert page.locator("article").evaluate_all("(cards)=>cards.map(card=>card.id)") == ORDER
    nav = page.locator("nav a").evaluate_all("(links)=>links.map(link=>link.hash)")
    assert nav == page.locator("main section[id]").evaluate_all("(sections)=>sections.map(s=>'#'+s.id)")
    anchor = new_group.get("id")
    link = page.locator(f'nav a[href="#{anchor}"]')
    assert link.inner_text() == "AI与GDP增长"
    link.click()
    assert page.evaluate("location.hash") == f"#{anchor}"
    page.locator(f"#{anchor}").screenshot(path=out / "annual-section.png")
    with page.expect_download() as result:
        page.locator("#all").click()
    with ZipFile(result.value.path()) as downloaded:
        assert downloaded.namelist() == names
        assert all(downloaded.read(name) == data for name, (_, data) in entries.items())
print("Annual-section navigation verified in Chromium. All 36 live PNG entries match the static archive.")
