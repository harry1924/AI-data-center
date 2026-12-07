"""Capture the actual HTML gallery in Chromium and keep slide copy editable."""
import argparse
from base64 import b64decode
import csv
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import shutil

from PIL import Image
from playwright.sync_api import sync_playwright
from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE
from pptx.util import Pt

from build_chart_workbook import HERE, PAGES, panel_set
from build_presentation import STEM, text_run

GALLERY = HERE.parent / "reports" / "美国季度实际GDP预测_图集.html"
MANIFEST = HERE / "qa" / "html-chart-screenshots.csv"
# HTML SVG title ends at y=28. The earliest legend text starts at y=29.
# Keep the complete original PNG within the file. PowerPoint crops just its
# header on display and a native text shape takes its place.
TITLE_STRIP = 28.5
VIEWBOX_HEIGHT = 400
VIEWS = {
    "G13a": "ai_basket, 2026Q3", "G13b": "all_listed, 2026Q3",
    "G13e": "us_listed, +10%", "G13c": "ai_basket, +10%, common GDP axis",
    "G13d": "all_listed, +10%, common GDP axis", "P06R_US_GDP": "us_listed, +10%",
    "G15a": "baseline growth minus 10pp", "G08e": "I/W/IW",
}


def screenshot(page, cdp, chart_id, specs):
    element_id = chart_id
    if chart_id in {"G13c", "G13d"}:
        # The gallery auto-ranges each standalone scope. The side-by-side
        # comparison uses the all-listed axis for both, including its ticks.
        element_id = "G13c"
        page.locator("#response-scope").select_option("all_listed")
        page.evaluate("""() => {
          const original = axisRange;
          const common = original(payload.figures.find(s => s.id === 'G13c'));
          window.restoreAxis = () => { axisRange = original; };
          axisRange = s => s.id === 'G13c' ? common : original(s);
        }""")
        scope = "ai_basket" if chart_id == "G13c" else "all_listed"
        page.locator("#response-scope").select_option(scope)
        page.evaluate("restoreAxis()")
    elif chart_id == "G15a":
        # The slide explains a ten-point slowdown. Select the corresponding
        # actual gallery option in its original, unrounded representation.
        target = page.locator("#capex-growth").evaluate("""select => {
          const options = Array.from(select.options, o => o.value);
          const maximum = Math.max(...options.map(Number));
          return options.find(v => Math.abs(maximum - Number(v) - 10) < 1e-7);
        }""")
        page.locator("#capex-growth").select_option(target)
    elif chart_id.startswith("P") or chart_id == "G08e":
        # Render the reviewed PPT-only series through the SAME live gallery
        # renderer and CSS. The US-listed response uses the existing +10%
        # callout behaviour. G08e displays the three requested shock paths.
        spec = dict(specs[chart_id][2])
        if chart_id == "P06R_US_GDP":
            spec.update(id="G13c", scopeCaption="仅美国上市股票", selectedShock=10)
        if chart_id == "P12R_CUMULATIVE_LOSS":
            spec["title"] = "投资与财富冲击的累计产出损失"
        element_id = spec["id"]
        page.evaluate("""spec => {
          if (!document.getElementById(spec.id)) {
            const article = document.createElement('article');
            article.id = spec.id;
            article.append(document.createElement('figure'));
            document.querySelector('.cards').append(article);
          }
          makeSVG(spec);
        }""", spec)

    svg = page.locator(f"#{element_id} figure > svg")
    # Some figures live in a closed supplement in the published document.
    svg.evaluate("""s => { for(let n=s.parentElement;n;n=n.parentElement)
                           if(n.tagName==='DETAILS') n.open=true; }""")
    svg.scroll_into_view_if_needed()
    page.mouse.move(0, 0)
    title = svg.locator('[data-chart-role="title"]').text_content()
    bounds = svg.evaluate("""s => {
      const title=s.querySelector('[data-chart-role="title"]').getBBox();
      const legend=s.querySelector('text[data-chart-role="legend"]').getBBox();
      return [title.y+title.height,legend.y];
    }""")
    assert bounds[0] < TITLE_STRIP < bounds[1], (chart_id, bounds)
    # CDP's explicit device-independent clip avoids the extra outer pixel that
    # a locator screenshot can acquire on cards with a subpixel page offset.
    rect = svg.evaluate("""s => {const r=s.getBoundingClientRect(); return {
      x:r.x+scrollX, y:r.y+scrollY, width:r.width, height:r.height, scale:1};}""")
    assert (rect["width"], rect["height"]) == (600, 400), (chart_id, rect)
    rect["scale"] = 3
    capture = cdp.send("Page.captureScreenshot", {"format":"png", "clip":rect,
                                                  "captureBeyondViewport":True})
    png = b64decode(capture["data"])
    assert Image.open(BytesIO(png)).size == (1800, 1200), (chart_id, Image.open(BytesIO(png)).size, rect)
    return title, png


def add_picture(slide, frame, title, png):
    width = frame.width.pt + 12
    left = frame.left.pt - 6
    top = 209
    ratio = width / 600
    # Place the live HTML chart at its native 3:2 ratio on the slide.
    picture = slide.shapes.add_picture(BytesIO(png), Pt(left), Pt(top + TITLE_STRIP * ratio),
                                       Pt(width), Pt((VIEWBOX_HEIGHT - TITLE_STRIP) * ratio))
    picture.crop_top = TITLE_STRIP / VIEWBOX_HEIGHT
    picture.name = frame.name + " 配图截图"
    picture._element.nvPicPr.cNvPr.set("descr", title)
    box = slide.shapes.add_textbox(Pt(left), Pt(top), Pt(width), Pt(TITLE_STRIP * ratio))
    box.name = frame.name + " 图题"
    tf = box.text_frame
    tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = 0
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.word_wrap = False
    para = tf.paragraphs[0]
    para.alignment = PP_ALIGN.CENTER
    text_run(para, title, round(17 * 96 / 72 * ratio, 1))


def build(folder=HERE, capture_dir=None):
    source = GALLERY.read_bytes()
    deck = Presentation(folder / f"{STEM}.pptx")
    assert len(deck.slides) == len(PAGES) + 1 == 13
    specs, _ = panel_set()
    if capture_dir:
        capture_dir.mkdir(parents=True, exist_ok=True)
    records = []
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 1278, "height": 940}, device_scale_factor=1)
        page.set_content(source.decode("utf-8"))
        page.evaluate("document.fonts.ready")
        cdp = page.context.new_cdp_session(page)
        for number, ids in enumerate(PAGES, 2):
            slide = deck.slides[number-1]
            frames = [s for s in slide.shapes if s.has_chart]
            assert [f.name for f in frames] == list(ids)
            for shape in list(slide.shapes):
                if shape.is_placeholder or shape.name == "文本框 2" or shape.name.endswith(" 预测口径"):
                    continue
                slide.shapes._spTree.remove(shape._element)
            for frame in frames:
                cid = frame.name
                title, png = screenshot(page, cdp, cid, specs)
                add_picture(slide, frame, title, png)
                if capture_dir:
                    (capture_dir / f"{cid}.png").write_bytes(png)
                records.append([number, cid, title,
                                "PPT专用HTML视图" if cid.startswith("P") else "正式HTML图卡",
                                VIEWS.get(cid, "default"), "1800x1200", sha256(png).hexdigest()])
            for rel in list(slide.part.rels.values()):
                if rel.reltype == RELATIONSHIP_TYPE.CHART:
                    slide.part.drop_rel(rel.rId)
        browser.close()
    target = folder / f"{STEM}_截图版.pptx"
    deck.save(target)
    with (folder / "qa" / MANIFEST.name).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["slide", "chart_id", "title", "html_source", "state", "pixels", "png_sha256"])
        writer.writerows(records)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--captures", type=Path, help="Also save the unmodified browser PNGs here")
    print(build(capture_dir=parser.parse_args().captures))
