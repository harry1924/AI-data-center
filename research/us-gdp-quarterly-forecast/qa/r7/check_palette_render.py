"""Render the five review panels before and after R7 in three layouts."""
from io import BytesIO
from pathlib import Path
from subprocess import check_output

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[2]
path = root / "reports/美国季度实际GDP预测_图集.html"
baseline = "fa7a6424b1283bdf0a30711466e1156101960eed"
repo_path = f"research/{root.name}/{path.relative_to(root)}"
versions = [("R6", check_output(["git", "show", f"{baseline}:{repo_path}"], cwd=root)),
            ("R7", path.read_bytes())]
ids = ["G03", "G02", "G01", "G13b", "G13e"]
url = "http://127.0.0.1:45617/gallery"
with sync_playwright() as engine:
    browser = engine.chromium.launch(executable_path="/usr/bin/chromium", args=["--no-sandbox"])
    for mode, width in [("desktop-double", 1400), ("desktop-single", 1400), ("mobile", 420)]:
        sheet = Image.new("RGB", (1120, 1960), "white")
        draw = ImageDraw.Draw(sheet)
        for column, (label, html) in enumerate(versions):
            page = browser.new_page(viewport={"width": width, "height": 950})
            page.route(url, lambda route: route.fulfill(body=html, content_type="text/html; charset=utf-8"))
            page.goto(url)
            page.evaluate("document.fonts.ready")
            if mode == "desktop-single":
                page.locator("#layout").click()
            grid = page.locator("#G03").evaluate("(el)=>getComputedStyle(el.parentElement).gridTemplateColumns")
            print(mode, label, width, grid)
            assert len(grid.split()) == (2 if mode == "desktop-double" else 1), grid
            for row, chart in enumerate(ids):
                locator = page.locator(f"#{chart} svg[data-report-chart]")
                photo = Image.open(BytesIO(locator.screenshot())).convert("RGB")
                photo.thumbnail((544, 356))
                x, y = 12 + column * 560, 12 + row * 390
                draw.text((x, y), f"{mode} | {label} | {chart}", fill="#003296")
                sheet.paste(photo, (x, y + 20))
            if label == "R7":
                for spec in page.locator("article svg").evaluate_all("""svg=>svg.map(s=>({
                    id:s.closest('article').id, title:getComputedStyle(s.querySelector('[data-chart-role=title]')).fontSize,
                    axis:getComputedStyle(s.querySelector('[data-chart-role=axis]')).stroke,
                    ink:getComputedStyle(s.querySelector('[data-chart-role=title]')).fill,
                    background:getComputedStyle(s.querySelector('rect')).fill
                }))"""):
                    assert spec["ink"] == "rgb(0, 50, 150)" and spec["background"] == "rgb(255, 255, 255)", spec
                    assert spec["axis"] == "rgb(91, 155, 213)" and spec["title"] == "22.6667px", spec
                band = page.locator("#G01 svg [fill-opacity='0.18']").first
                assert band.evaluate("(el)=>getComputedStyle(el).fill") == "rgb(0, 50, 150)"
                print("All 35 SVG title/axis/background computed styles checked, G01 alpha=0.18")
            page.close()
        sheet.save(Path(__file__).parent / f"{mode}.png")
