"""Render the frozen local HTML, exercise UI, and check released PNGs and CSVs."""
import base64
import csv
import io
import json
from pathlib import Path
import sys
import zipfile

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright


html, data, release_zip, dest = (Path(x) for x in sys.argv[1:5])
dest.mkdir(exist_ok=True,parents=True)
origin='http://127.0.0.1:45861/study'
errors=[]
requests=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,
                              args=['--no-sandbox','--disable-dev-shm-usage'])
    page=browser.new_context(accept_downloads=True,viewport={'width':1440,'height':1000},
                             permissions=['clipboard-read','clipboard-write']).new_page()
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.on('request',lambda request:requests.append(request.url))
    page.route('**/*',lambda route:route.abort())
    page.route(origin,lambda route:route.fulfill(body=html.read_text(),content_type='text/html; charset=utf-8'))
    page.goto(origin)
    page.evaluate('document.fonts.ready')
    payload=json.loads(page.locator('#chart-data').text_content())
    cards=page.locator('article:has(svg[data-report-chart])')
    identifiers=cards.evaluate_all('nodes=>nodes.map(x=>x.id)')
    assert set(identifiers)=={r['id'] for r in payload['figures']}
    assert identifiers[0]=='G03' and len(set(identifiers))==len(identifiers)
    for link in page.locator('header nav a').all():
        assert page.locator(link.get_attribute('href')).count()==1
    page.screenshot(path=dest/'desktop-home.png')
    page.set_viewport_size({'width':420,'height':1000})
    assert page.evaluate('document.documentElement.scrollWidth')==420
    page.screenshot(path=dest/'mobile-home.png')
    page.set_viewport_size({'width':1440,'height':1000})
    details=page.locator('details')
    details.evaluate_all('nodes=>nodes.forEach(x=>x.open=true)')
    errors_style=cards.evaluate_all("""cards=>cards.flatMap(c=>{
      const s=c.querySelector('svg'), frame=s.getBoundingClientRect();
      return Array.from(s.querySelectorAll('text')).filter(t=>{
        let v=t.getBoundingClientRect();
        return v.x<frame.x-1||v.right>frame.right+1||v.top<frame.top-1||v.bottom>frame.bottom+1;
      }).map(t=>[c.id,t.textContent]);
    })""")
    assert not errors_style,errors_style
    for ident in identifiers:
        page.locator(f'#{ident}').screenshot(path=dest/f'{ident}-screen.png')
    selected=page.locator('#G03')
    def get(selector):
        with page.expect_download(timeout=70000) as event:
            selector.click()
        return Path(event.value.path()).read_bytes()
    one=get(selected.locator('[data-download]'))
    selected.locator('[data-copy]').click()
    page.wait_for_function("""()=>document.querySelector('#G03 [role=status]').textContent.includes('已复制')""")
    png64=page.evaluate("""async()=> {
      const [m]=await navigator.clipboard.read();
      const blob=await m.getType('image/png');
      return await new Promise((resolve,reject)=>{
        const r=new FileReader(); r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(blob);
      });
    }""")
    clip=base64.b64decode(png64.split(',',1)[1])
    def convert(buf):
        with Image.open(io.BytesIO(buf)) as pic:
            return pic.convert('RGB')
    assert ImageChops.difference(convert(one),convert(clip)).getbbox() is None
    downloads=get(page.locator('#all'))
    archived=release_zip.read_bytes() if release_zip.exists() else downloads
    with zipfile.ZipFile(io.BytesIO(downloads)) as measured, zipfile.ZipFile(io.BytesIO(archived)) as expected:
        assert measured.testzip() is None and expected.testzip() is None
        assert len(measured.namelist())==len(expected.namelist())==len(identifiers)
        assert {x.split(' ',1)[0] for x in measured.namelist()}==set(identifiers)
        assert measured.namelist()==expected.namelist()
        margins={}
        for x in measured.namelist():
            png=measured.read(x)
            assert png==expected.read(x),x
            with Image.open(io.BytesIO(png)) as pic:
                assert pic.size==(1417,945) and all(abs(dpi-300)<.01 for dpi in pic.info['dpi'])
            im=convert(png)
            bbox=ImageChops.difference(im,Image.new('RGB',im.size,'white')).getbbox()
            margin=(bbox[0],bbox[1],im.width-bbox[2],im.height-bbox[3])
            assert min(margin)>=2,(x,margin)
            margins[x.split(' ',1)[0]]=margin
            if x.startswith('G03 '):
                assert one==png
            (dest/x).write_bytes(png)
    print(len(identifiers),'cards, offline render, real clipboard pixels and exact released 300dpi PNGs; margins',margins)
    for ident in ('G07a','G07b'):
        control=page.locator(f'#{ident} [data-measure]')
        svg=page.locator(f'#{ident} svg')
        for mode,want,absent in [('real','实际投资','名义投资'),('nominal','名义投资','实际投资')]:
            control.select_option(mode)
            rendered=svg.text_content()
            assert want in rendered and absent not in rendered,(ident,mode)
        control.select_option('both')
    focus=page.locator('#G01 [data-focus]')
    if focus.count():
        before=len(page.locator('#G01 svg rect title').all())
        focus.click()
        after=len(page.locator('#G01 svg rect title').all())
        assert (before,after)==(32,16),(before,after)
        focus.click()
    bridges=page.locator('[data-bridge]')
    assert bridges.count()>=2
    for bridge in bridges.all():
        control=bridge.locator('[data-bridge-select]')
        for y in ('2027','2028','2029'):
            control.select_option(y)
            assert bridge.locator('[data-bridge-period]:visible').count()==1
            assert bridge.locator('[data-bridge-period]:visible').get_attribute('data-bridge-period')==y
        control.select_option('2027')
    stress=page.locator('#stress-matrix')
    for y in ('2027','2028','2029'):
        page.locator('#stress-year').select_option(y)
        for mode in page.locator('#stress-metric option').evaluate_all('x=>x.map(a=>a.value)'):
            page.locator('#stress-metric').select_option(mode)
            assert stress.locator('tbody tr').count()==6
            assert stress.locator('tbody td').count()==24
            originals=[r for r in payload['stress_grid'] if r['year']==y]
            originals.sort(key=lambda r:(-float(r['ai_investment_growth_2027_pct']),float(r['stock_drop_pct'])))
            for shown,r in zip(stress.locator('tbody td').all_text_contents(),originals):
                v=float(r[mode])
                assert abs(float(shown)-v)<(.005000001 if mode=='cumulative_real_output_diff_bn' else .000500001)
            highlights=sum(float(r[mode])<2 for r in originals) if mode=='gdp_calendar_pct' else 0
            assert stress.locator('td[data-under=true]').count()==highlights
    print(bridges.count(),'amount bridge selectors and all stress year/metric toggles checked.')
    quarterly=get(page.locator('#csv'))
    def parsed(buf):
        return list(csv.reader(io.StringIO(buf.decode('utf-8-sig'))))
    assert parsed(quarterly)==parsed((data/'quarterly.csv').read_bytes())
    z=get(page.locator('#ai-csv'))
    with zipfile.ZipFile(io.BytesIO(z)) as table_zip:
        assert table_zip.testzip() is None and len(table_zip.namelist()) >= 4
        for f in table_zip.namelist():
            assert parsed(table_zip.read(f))==parsed((data/f).read_bytes()),f
        print(len(table_zip.namelist()),'downloaded AI CSV tables match canonical files; quarterly download matched.')
    assert requests==[origin],requests
    assert not errors,errors
    print('Navigation, real/nominal switches, forecast focus and 420 px mobile checked. No browser exceptions or network access.')
