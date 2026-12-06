"""Actual offline Chromium checks for the two R5 graphs and their downloads."""
from csv import DictReader
import io
from math import isclose
from pathlib import Path
import sys
from zipfile import ZipFile

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

html, source, archive, dest=(Path(x) for x in sys.argv[1:5])
dest.mkdir(parents=True,exist_ok=True)
with (source/'capex_sensitivity_chart_annual.csv').open(encoding='utf-8-sig') as f:
    annual={r['ai_growth_2027_pct']:r for r in DictReader(f)}
fixture='http://127.0.0.1:45870/r5'
with sync_playwright() as pw:
    ctx=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox']).new_context(
        viewport={'width':1440,'height':1000},accept_downloads=True,permissions=['clipboard-read','clipboard-write'])
    page=ctx.new_page()
    errors=[]; requests=[]
    page.on('pageerror',lambda ex:errors.append(str(ex)))
    page.on('request',lambda req:requests.append(req.url))
    page.route('**/*',lambda route:route.abort())
    page.route(fixture,lambda route:route.fulfill(body=html.read_text(),content_type='text/html; charset=utf-8'))
    page.goto(fixture)
    page.evaluate('document.fonts.ready')
    chooser=page.locator('#capex-growth')
    default=chooser.input_value()
    assert float(default)==50
    assert set(chooser.locator('option').evaluate_all('opts=>opts.map(x=>x.value)'))==set(annual)
    pairs=[]
    for value,row in sorted(annual.items(),key=lambda v:float(v[0])):
        chooser.select_option(value)
        dots=page.locator('#G15a svg circle[data-capex-selected]')
        labels=page.locator('#G15a svg [data-capex-label]')
        assert dots.count()==labels.count()==2
        assert {float(d.get_attribute('data-capex-selected')) for d in dots.all()}=={float(value)}
        positions={float(d.get_attribute('cx')) for d in dots.all()}
        assert len(positions)==1
        pairs.append((float(value),positions.pop()))
        for year in ('2027','2028'):
            label=next(t for t in labels.all_text_contents() if year in t)
            assert f'{float(row[f"gdp_{year}"]):.3f}%' in label,(value,year,label)
        read=page.locator('#capex-readout').inner_text()
        for ym in ('2027','2028'):
            assert f'{float(row[f"gdp_{ym}"]):.3f}%' in read
            assert f'{float(row[f"diff_{ym}"]):+.6f}'.replace('+0.000000','0.000000') in read
        assert f'{float(row["ai_real_2027_bn"]):.2f}' in read
        bboxes=labels.evaluate_all("""a=>a.map(x=>{const b=x.getBBox();return [b.x,b.y,b.x+b.width,b.y+b.height]})""")
        assert all(x>=0 and y>=0 and r<=600 and b<=400 for x,y,r,b in bboxes),(value,bboxes)
        page.locator('#G15a').screenshot(path=dest/f'G15a-choice-{value}.png')
    slopes=[(x1-x0)/(g1-g0) for (g0,x0),(g1,x1) in zip(pairs,pairs[1:])]
    assert all(isclose(s,slopes[0],rel_tol=1e-10) for s in slopes),pairs
    assert '基准' in page.locator('#G15a svg').text_content()
    chooser.select_option(default)
    def download(button):
        with page.expect_download(timeout=45000) as pending:
            button.click()
        return Path(pending.value.path()).read_bytes()
    for ident in ('G15a','G15b'):
        chart=page.locator(f'#{ident}')
        svg=chart.locator('svg')
        assert svg.get_attribute('viewBox')=='0 0 600 400'
        chart.screenshot(path=dest/f'{ident}-desktop.png')
        png=download(chart.locator('[data-download]'))
        (dest/f'{ident}-published.png').write_bytes(png)
        with ZipFile(archive) as z:
            artifact=next(f for f in z.namelist() if f.startswith(ident+' '))
            assert z.read(artifact)==png
        with Image.open(io.BytesIO(png)) as img:
            assert img.size==(1417,945)
            assert all(abs(x-300)<.01 for x in img.info['dpi'])
            rgb=img.convert('RGB')
            box=ImageChops.difference(rgb,Image.new('RGB',img.size,'white')).getbbox()
            assert min(box[0],box[1],img.width-box[2],img.height-box[3])>=4
    for period in ('annual','quarterly'):
        name=f'capex_sensitivity_chart_{period}.csv'
        data=download(page.locator(f'[data-capex-csv="{name}"]'))
        assert data.decode('utf-8-sig').splitlines()==(source/name).read_text(encoding='utf-8-sig').splitlines()
    page.set_viewport_size({'width':420,'height':1000})
    assert page.evaluate('document.documentElement.scrollWidth')==420
    for ident in ('G15a','G15b'):
        page.locator(f'#{ident}').screenshot(path=dest/f'{ident}-mobile.png')
    assert requests==[fixture] and not errors,(requests,errors)
    print('Six choices preserve true spaced x coordinates and display both GDP rates, level bridge and scenario gaps.')
    print('Desktop and 420px mobile; two actual PNG downloads pixel source and bytes match release; two CSV downloads exact.')
