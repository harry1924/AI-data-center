"""Chart producer checks for the final workbook and offline gallery.

An independent reviewer should repeat the checks on the released checksums.
Use a secure loopback fixture for actual browser clipboard permission.
"""
from __future__ import annotations

import argparse
import csv
import json
from hashlib import sha256
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import Thread
from zipfile import ZipFile

from lxml import etree,html
from openpyxl import load_workbook
from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = {"G01","G02","G03","G04","G05a","G05b","G05c","G06a","G06b"}
CHARTS = ORIGINAL | {"G03b","G07a","G07b","G07c","G08a","G08b","G08c","G08d","G08e","G08f",
                     "G09a","G09b","G09c","G09d","G10a","G10b","G12a","G12b","G12c","G12d",
                     "G13a","G13b","G13c","G13e","G15a","G15b"}
SEAMS = {"G01","G02","G03","G03b","G04","G05a","G06a","G06b","G07a","G07b","G07c"}


def inspect_workbook(file,gallery):
    parsed=load_workbook(file)
    chart_sheets={ws.title for ws in parsed if ws._charts}
    assert chart_sheets==CHARTS|{"G13d"}, chart_sheets
    assert [ws.title for ws in parsed if ws._charts][:3]==["G03","G02","G03b"]
    for ws in parsed:
        assert ws.sheet_view.zoomScale==100 and ws.sheet_view.showGridLines is False, ws.title
    with ZipFile(file) as package:
        assert package.testzip() is None
        charts=[name for name in package.namelist() if name.startswith("xl/charts/chart") and name.endswith(".xml")]
        assert len(charts)==len(CHARTS)+1
        for name in charts:
            root=etree.fromstring(package.read(name))
            ticks=root.xpath('//*[local-name()="majorTickMark"]/@val')
            units=root.xpath('//*[local-name()="custUnit"]/@val')
            refs=root.xpath('//*[local-name()="ser"]//*[local-name()="f"]/text()')
            sources={ref.split("!",1)[0].strip("'") for ref in refs}
            assert len(sources)==1 and next(iter(sources)) in CHARTS|{"G13d"},(name,sources)
            source=next(iter(sources))
            if source in ("G13a","G13b","G13e"):
                assert ticks.count("out")>=3 and units==["1","1"],(name,ticks,units)
                assert root.xpath('//*[local-name()="valAx"]/*[local-name()="axPos"]/@val')==(["b","l","b","r"] if source=="G13e" else ["l","r"]),name
            else:
                assert ticks==["out","out"] and units==["1"],(name,ticks,units)
            types=[tag.tag.split("}")[-1] for tag in root.xpath('//*[local-name()="plotArea"]/*') if tag.tag.endswith("Chart")]
            if source=="G01":
                assert types==["areaChart","lineChart"],types
            if source in SEAMS:
                assert bool(root.xpath('//*[local-name()="errBars"]')),name
            if source in ORIGINAL:
                axis_formats=root.xpath('//*[local-name()="valAx"]/*[local-name()="numFmt"]')
                assert len(axis_formats)==1 and axis_formats[0].get("sourceLinked")=="0",name
                assert axis_formats[0].get("formatCode") in ("0","0.0",'0"%"','0.0"%"','0"pp"','0.0"pp"'),name
            if source in ("G10a","G10b","G13c","G13d","G15a"):
                assert types==["scatterChart"],types
            if source in ("G13a","G13b"):
                assert types==["lineChart","barChart"],types
            if source=="G13e":
                assert types==["scatterChart","scatterChart"],types
            if source in ("G02","G03","G03b","G07c","G09a"):
                assert types==["barChart","lineChart"],types
                assert root.xpath('//*[local-name()="grouping"]/@val')[0]=="stacked",name
            if source in ("G03","G03b","G07c"):
                bar_colors=root.xpath('//*[local-name()="barChart"]/*[local-name()="ser"]/*[local-name()="spPr"]/*[local-name()="solidFill"]/*[local-name()="srgbClr"]/@val')
                assert bar_colors==["E65F5F","00AAEB"]+(["B8BEC6"] if source!="G07c" else []),bar_colors
                assert not root.xpath('//*[local-name()="barChart"]//*[local-name()="alpha"]'),name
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
    dom=html.fromstring(gallery.read_text(encoding="utf-8"))
    payload=json.loads(dom.xpath('//script[@id="chart-data"]')[0].text)
    assert [plot["id"] for plot in payload["figures"][:3]]==["G03","G02","G03b"]
    history={plot["id"]:plot for plot in payload["figures"]}
    def series(fig,key):
        return next(series["values"] for series in history[fig]["series"] if series["key"]==key)
    assert series("G03","ai_wealth_pp")==series("G07c","ai_wealth_pp")==series("G12d","wealth_ai_gdp_growth_pp")==series("G13a","gdp_contribution_pp")
    assert "G14" not in history
    assert [p["id"] for p in payload["figures"] if p["group"]=="涨跌幅与财富效应"]==["G13a","G13e","G13b","G13c"]
    assert series("G12a","sp500_price_index")[20:]==[None]*12
    assert set(history["G12a"]["labels"])==set(history["G12d"]["labels"]) and len(history["G12a"]["labels"])==32
    checked=0
    for plot in payload["figures"]+[payload["all_response_chart"]]:
        ws=cached[plot["id"]]
        for column,series in enumerate(plot["series"],2):
            for row,point in enumerate(series["values"],2):
                cell_value=ws.cell(row,column)
                if point is None:
                    assert cell_value.data_type=="e" and cell_value.value=="#N/A",(plot["id"],cell_value.coordinate)
                else:
                    assert abs(cell_value.value-point)<=1e-10*max(1,abs(point)),(plot["id"],cell_value.coordinate,point)
                checked+=1
    results=cached["组合核算"]
    max_residual=max(abs(row[4].value) for row in results.iter_rows(min_row=2))
    assert max_residual<3e-7
    print(f"原生图 {len(charts)} 张、实际锚点12×8厘米、同表公式来源、外向刻度、代数残差 {max_residual:.3g}，HTML与Excel数据点逐项比对 {checked} 个")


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
            archive=page.locator("details").filter(has_text="补充情景")
            assert archive.count()==1 and archive.get_attribute("open") is None
            archive.locator("summary").click()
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
            assert all(f["title"]=="22.6667px" and f["axis"]=="rgb(91, 155, 213)" and not f["clipped"] for f in figures),figures
            assert page.locator('#G01 polygon[data-series="interval"]').count()>0
            assert page.locator('#G01 path[stroke-dasharray="8 4"]').count()>0
            assert page.locator('#G01 [data-chart-role=forecast-boundary]').count()==2
            assert '2026Q4即时估计' in page.locator("#G03").inner_text()
            assert '2027Q1预测' in page.locator("#G03").inner_text()
            assert any('历史AI研究估计' in text for text in page.locator("#G07a title").all_text_contents())
            assert page.locator("article").evaluate_all("els => els.slice(0,3).map(el=>el.id)")==["G03","G02","G03b"]
            assert page.locator("#G11a").count()==0
            for chart in ("G03","G03b","G07c"):
                for key,color in (("ai_direct_pp","#E65F5F"),("ai_wealth_pp","#00AAEB")):
                    bars=page.locator(f'#{chart} rect[data-series="{key}"]')
                    assert bars.count()>0
                    assert bars.evaluate_all("els=>els.every(el=>el.getAttribute('fill-opacity')==='1')")
                    assert bars.first.get_attribute("fill")==color
            bounds=[page.locator(f'#G12{suffix} [data-chart-role="axis"]').first.get_attribute('x1')
                    for suffix in "abcd"]
            assert len(set(bounds))==1,bounds
            assert any("标普为实际行情" in val for val in page.locator("#G12a title").all_text_contents())
            assert any("历史财富传导为研究估计" in val for val in page.locator("#G12b title").all_text_contents())
            zoom=page.locator("#G07c [data-focus]")
            zoom.click()
            assert page.locator('#G07c rect[aria-hidden="true"]').count()==16
            zoom.click()
            assert page.locator('#G07c rect[aria-hidden="true"]').count()==32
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
            period=page.locator("#wealth-bridge-year")
            period.select_option("2028")
            parent_bridge=page.locator('[data-bridge]').filter(has=period)
            assert parent_bridge.locator('[data-bridge-period="2028"]').is_visible()
            assert not parent_bridge.locator('[data-bridge-period="2027"]').is_visible()
            page.locator("#investment-bridge-year").select_option("2029")
            assert page.locator('[data-bridge-period="2029"]:visible').count()==1
            assert '2028年' in page.locator("#stress-matrix caption").inner_text()
            assert page.locator("#stress-matrix tbody tr").count()==6
            assert page.locator("#stress-matrix td[data-under]").count()>0
            page.locator("#stress-year").select_option("2029")
            page.locator("#stress-metric").select_option("cumulative_real_output_diff_bn")
            assert "累计实际产出差" in page.locator("#stress-matrix caption").inner_text()
            with data_file.with_name("ai_stress_annual.csv").open(encoding="utf-8-sig",newline="") as table:
                expected=min(float(row["cumulative_real_output_diff_bn"]) for row in csv.DictReader(table)
                             if row["year"]=="2029")
            assert f"{expected:.2f}" in page.locator("#stress-matrix").inner_text()
            assert page.locator("#G14").count()==0
            for shock in ("-20","-10","10","20"):
                page.locator("#us-wealth-shock").select_option(shock)
                assert page.locator(f'#G13e [data-selected-us-shock="{shock}"]').count()==3
                assert page.locator('#G13e [data-us-response-label]').count()==3
                assert "国内" in page.locator("#us-wealth-readout").inner_text()
            page.locator("#us-wealth-shock").select_option("10")
            for chart in ("G13a","G13b"):
                assert page.locator(f'#{chart} rect[data-axis="right"]').count()>24
                assert page.locator(f'#{chart} path[data-axis="left"]').count()>0
                assert page.locator(f'#{chart} [data-chart-role="axis"]').count()==3
            assert '2026Q3' in page.locator("#history-readout").inner_text()
            page.locator("#history-period").select_option("2024Q1")
            cap=page.locator("#history-readout").inner_text()
            with data_file.with_name("wealth_history_comparison.csv").open(encoding="utf-8-sig",newline="") as table:
                expected=next(float(r["price_return_pct"]) for r in csv.DictReader(table)
                              if r["scope"]=="ai_basket" and r["quarter"]=="2024Q1")
            assert '2024Q1' in cap and f'{expected:+.2f}' in cap,cap
            page.locator("#history-scope").select_option("all_listed")
            assert '上市' in page.locator("#history-readout").inner_text()
            page.locator("#history-period").select_option("2026Q3")
            page.locator("#history-scope").select_option("ai_basket")
            page.locator("#response-shock").select_option("20")
            assert '2027' in page.locator("#response-readout").inner_text()
            assert page.locator('#G13c [data-selected-shock="20"]').count()==2
            assert "+0.0266 pp" in page.locator("#G13c [data-response-label]").all_text_contents()[0]
            assert any("股价" in item for item in page.locator("#G13a [data-chart-role=point-label]").all_text_contents())
            page.locator("#response-scope").select_option("all_listed")
            assert "+0.1366 pp" in page.locator("#G13c [data-response-label]").all_text_contents()[0]
            assert "+0.2061 pp" in page.locator("#G13c [data-response-label]").all_text_contents()[1]
            assert "11.179" in page.locator("#response-readout").inner_text()
            page.locator("#response-shock").select_option("10")
            assert "+0.0683 pp" in page.locator("#G13c [data-response-label]").all_text_contents()[0]
            assert "5.589" in page.locator("#response-readout").inner_text()
            page.locator("#response-scope").select_option("ai_basket")
            page.locator("#response-shock").select_option("30")
            with page.expect_download() as positive_extreme:
                page.locator("#G13c [data-download]").click()
            with Image.open(positive_extreme.value.path()) as im:
                rgb=im.convert("RGB")
                extent=ImageChops.difference(rgb,Image.new("RGB",rgb.size,"white")).getbbox()
                assert rgb.width-extent[2]>=4,extent
            page.locator("#response-shock").select_option("10")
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
                assert ai_tables.testzip() is None and len(ai_tables.namelist())==21
                assert "q4_growth_bridge.csv" not in ai_tables.namelist()
                for raw_file in ai_tables.namelist():
                    assert ai_tables.read(raw_file).decode("utf-8-sig")==data_file.with_name(raw_file).read_text(encoding="utf-8-sig")
            with page.expect_download() as all_items:
                page.locator("#all").click()
            package=Path(all_items.value.path()).read_bytes()
            margins={}
            with ZipFile(BytesIO(package)) as z:
                assert z.testzip() is None and len(z.namelist())==len(CHARTS)+1
                assert any("全部上市股票" in name for name in z.namelist())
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
    print(f"SVG {len(figures)} 张、切换32/16季、价格/金额桥/压力矩阵切换、主及AI数据逐字一致、PNG 1417×945/300dpi、剪贴板真实PNG")
    print("逐图白边（左上右下像素）",margins)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html",type=Path,default=ROOT/"reports/美国季度实际GDP预测_图集.html")
    parser.add_argument("--xlsx",type=Path,default=ROOT/"reports/美国季度实际GDP预测_测算底稿.xlsx")
    parser.add_argument("--csv",type=Path,default=ROOT/"data/quarterly.csv")
    parser.add_argument("--png-zip",type=Path)
    parser.add_argument("--chromium",default="/usr/bin/chromium")
    args=parser.parse_args()
    inspect_workbook(args.xlsx,args.html)
    browser_checks(args.html,args.csv,args.png_zip,args.chromium)
