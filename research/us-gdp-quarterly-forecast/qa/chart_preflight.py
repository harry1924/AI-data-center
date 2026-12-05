"""Chart producer checks for the final workbook and offline gallery.

An independent reviewer should repeat the checks on the released checksums.
Use a secure loopback fixture for actual browser clipboard permission.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import Thread
from zipfile import ZipFile

from lxml import etree
from openpyxl import load_workbook
from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = {"G01","G02","G03","G04","G05a","G05b","G05c","G06a","G06b"}
CHARTS = ORIGINAL | {"G03b","G07a","G07b","G07c","G08a","G08b","G08c","G08d"}
SEAMS = {"G01","G02","G03","G03b","G04","G05a","G06a","G06b","G07a","G07b","G07c"}


def inspect_workbook(file):
    parsed=load_workbook(file)
    chart_sheets={ws.title for ws in parsed if ws._charts}
    assert chart_sheets==CHARTS, chart_sheets
    for ws in parsed:
        assert ws.sheet_view.zoomScale==100 and ws.sheet_view.showGridLines is False, ws.title
    with ZipFile(file) as package:
        assert package.testzip() is None
        charts=[name for name in package.namelist() if name.startswith("xl/charts/chart") and name.endswith(".xml")]
        assert len(charts)==len(CHARTS)
        for name in charts:
            root=etree.fromstring(package.read(name))
            ticks=root.xpath('//*[local-name()="majorTickMark"]/@val')
            assert ticks==["out","out"], (name,ticks)
            assert root.xpath('//*[local-name()="custUnit"]/@val')==["1"],name
            refs=root.xpath('//*[local-name()="ser"]//*[local-name()="f"]/text()')
            sources={ref.split("!",1)[0].strip("'") for ref in refs}
            assert len(sources)==1 and next(iter(sources)) in CHARTS,(name,sources)
            source=next(iter(sources))
            types=[tag.tag.split("}")[-1] for tag in root.xpath('//*[local-name()="plotArea"]/*') if tag.tag.endswith("Chart")]
            if source=="G01":
                assert types==["areaChart","lineChart"],types
            if source in SEAMS:
                assert bool(root.xpath('//*[local-name()="errBars"]')),name
            if source in ORIGINAL:
                axis_formats=root.xpath('//*[local-name()="valAx"]/*[local-name()="numFmt"]')
                assert len(axis_formats)==1 and axis_formats[0].get("sourceLinked")=="0",name
                assert axis_formats[0].get("formatCode") in ("0","0.0"),name
            if source in ("G02","G03","G03b"):
                assert types==["barChart","lineChart"],types
                assert root.xpath('//*[local-name()="grouping"]/@val')[0]=="stacked",name
        for name in package.namelist():
            if not name.startswith("xl/drawings/drawing") or not name.endswith(".xml"):
                continue
            root=etree.fromstring(package.read(name))
            for draw in root.xpath('//*[local-name()="twoCellAnchor"]'):
                def position(end):
                    coordinates={e.tag.split("}")[-1]:int(e.text)
                                 for e in draw.xpath(f'./*[local-name()="{end}"]/*')}
                    return (coordinates["col"]*64*9525+coordinates["colOff"],
                            coordinates["row"]*20*9525+coordinates["rowOff"])
                low,high=position("from"),position("to")
                assert (high[0]-low[0],high[1]-low[1])==(4320000,2880000),name
    cached=load_workbook(file,data_only=True)
    assert any(cell.data_type=="e" and cell.value=="#N/A" for row in cached["G05a"].iter_rows() for cell in row)
    results=cached["组合核算"]
    max_residual=max(abs(row[4].value) for row in results.iter_rows(min_row=2))
    assert max_residual<3e-7
    print(f"原生图 {len(charts)} 张、实际锚点12×8厘米、同表公式来源、外向刻度、代数残差 {max_residual:.3g}")


def browser_checks(file,data_file,zip_file,chromium):
    body=file.read_bytes()
    class Fixture(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
        def log_message(self,*_):
            pass
    with ThreadingHTTPServer(("127.0.0.1",0),Fixture) as server:
        Thread(target=server.serve_forever,daemon=True).start()
        with sync_playwright() as engine:
            browser=engine.chromium.launch(executable_path=chromium,headless=True,args=["--no-sandbox"])
            context=browser.new_context(viewport={"width":1400,"height":850},accept_downloads=True,
                                       permissions=["clipboard-read","clipboard-write"])
            page=context.new_page()
            errors=[]
            requests=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.on("request",lambda r:requests.append(r.url))
            page.route("https://**/*",lambda route:route.abort())
            page.goto(f"http://127.0.0.1:{server.server_port}")
            page.evaluate("document.fonts.ready")
            figures=page.locator("article").evaluate_all("""cards=>cards.map(card=>{
              const svg=card.querySelector('svg');
              const title=svg.querySelector('[data-chart-role=title]');
              const axis=svg.querySelector('[data-chart-role=axis]');
              const clipped=[...svg.querySelectorAll('text')].filter(e=>{
                const b=e.getBBox();
                return b.x<-.25||b.y<-.25||b.x+b.width>600.25||b.y+b.height>400.25;
              }).map(x=>x.textContent);
              return {id:card.id,clipped,title:getComputedStyle(title).fontSize,axis:getComputedStyle(axis).stroke};
            })""")
            assert {f["id"] for f in figures}==CHARTS
            assert all(f["title"]=="16.93px" and f["axis"]=="rgb(91, 155, 213)" and not f["clipped"] for f in figures),figures
            assert page.locator('#G01 polygon[data-series="interval"]').count()>0
            assert page.locator('#G01 path[stroke-dasharray="8 4"]').count()>0
            assert page.locator('#G01 [data-chart-role=forecast-boundary]').count()==1
            assert page.locator("article").first.get_attribute("id")=="G03"
            for chart in ("G02","G03","G03b"):
                assert page.locator(f"#{chart} rect[data-series]").count()>0
                key="gdp_calendar_pct" if chart=="G03b" else "gdp_qoq_saar_pct"
                assert page.locator(f'#{chart} path[data-series="{key}"]').count()==2
            for chart in ("G07a","G07b"):
                control=page.locator(f"#{chart} [data-measure]")
                control.select_option("nominal")
                assert page.locator(f'#{chart} path[data-series*="_real_"]').count()==0
                assert page.locator(f'#{chart} path[data-series*="_nominal_"]').count()>0
                control.select_option("real")
                assert page.locator(f'#{chart} path[data-series*="_nominal_"]').count()==0
                control.select_option("both")
            first=page.locator("#G01")
            focus=first.locator("[data-focus]")
            assert first.locator('rect[aria-hidden="true"]').count()==32
            focus.click()
            assert first.locator('rect[aria-hidden="true"]').count()==16
            with page.expect_download() as focused:
                first.locator("[data-download]").click()
            zoomed=Path(focused.value.path()).read_bytes()
            focus.click()
            with page.expect_download() as downloaded:
                first.locator("[data-download]").click()
            single=Path(downloaded.value.path()).read_bytes()
            assert zoomed!=single
            first.locator("[data-copy]").click()
            first.get_by_text("已复制图片").wait_for()
            clipboard=page.evaluate("""async ()=>{
              const [item]=await navigator.clipboard.read(), blob=await item.getType('image/png');
              const bmp=await createImageBitmap(blob);
              const canvas=document.createElement('canvas');
              canvas.width=bmp.width;canvas.height=bmp.height;
              const ctx=canvas.getContext('2d');
              ctx.drawImage(bmp,0,0);
              const raw=await crypto.subtle.digest('SHA-256',ctx.getImageData(0,0,bmp.width,bmp.height).data);
              return {width:bmp.width,height:bmp.height,hash:[...new Uint8Array(raw)].map(i=>i.toString(16).padStart(2,'0')).join('')};
            }""")
            assert (clipboard["width"],clipboard["height"])==(1417,945)
            # Chromium may rewrite PNG metadata en route to the OS clipboard.
            with Image.open(BytesIO(single)) as downloaded_png:
                assert clipboard["hash"]==sha256(downloaded_png.convert("RGBA").tobytes()).hexdigest()
            with page.expect_download() as raw:
                page.locator("#csv").click()
            assert Path(raw.value.path()).read_text(encoding="utf-8-sig")==data_file.read_text(encoding="utf-8-sig")
            with page.expect_download() as ai_zip:
                page.locator("#ai-csv").click()
            with ZipFile(ai_zip.value.path()) as ai_tables:
                assert ai_tables.testzip() is None and len(ai_tables.namelist())==4
                for raw_file in ai_tables.namelist():
                    assert ai_tables.read(raw_file).decode("utf-8-sig")==data_file.with_name(raw_file).read_text(encoding="utf-8-sig")
            with page.expect_download() as all_items:
                page.locator("#all").click()
            package=Path(all_items.value.path()).read_bytes()
            margins={}
            with ZipFile(BytesIO(package)) as z:
                assert z.testzip() is None and len(z.namelist())==len(CHARTS)
                assert all('/' not in n and '\\' not in n for n in z.namelist())
                assert z.read(next(name for name in z.namelist() if name.startswith("G01 ")))==single
                for name in z.namelist():
                    with Image.open(BytesIO(z.read(name))) as im:
                        assert im.size==(1417,945)
                        assert all(abs(x-300)<.01 for x in im.info["dpi"])
                        rgb=im.convert("RGB")
                        b=ImageChops.difference(rgb,Image.new("RGB",rgb.size,"white")).getbbox()
                        margins[name.split()[0]]=(b[0],b[1],1417-b[2],945-b[3])
            page.locator("#layout").click()
            assert page.locator("body.single").count()==1
            page.set_viewport_size({"width":400,"height":850})
            assert page.evaluate("document.body.scrollWidth===window.innerWidth")
            assert not errors,errors
            assert all(url.startswith(f"http://127.0.0.1:{server.server_port}") for url in requests),requests
        server.shutdown()
    if zip_file:
        zip_file.write_bytes(package)
    print(f"SVG {len(figures)} 张、切换32/16季、价格口径切换、主及AI数据逐字一致、PNG 1417×945/300dpi、剪贴板真实PNG")
    print("逐图白边（左上右下像素）",margins)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html",type=Path,default=ROOT/"reports/美国季度实际GDP预测_图集.html")
    parser.add_argument("--xlsx",type=Path,default=ROOT/"reports/美国季度实际GDP预测_测算底稿.xlsx")
    parser.add_argument("--csv",type=Path,default=ROOT/"data/quarterly.csv")
    parser.add_argument("--png-zip",type=Path)
    parser.add_argument("--chromium",default="/usr/bin/chromium")
    args=parser.parse_args()
    inspect_workbook(args.xlsx)
    browser_checks(args.html,args.csv,args.png_zip,args.chromium)
