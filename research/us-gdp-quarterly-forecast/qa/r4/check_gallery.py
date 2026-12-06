"""Render the frozen local HTML, exercise UI, and check released PNGs and CSVs."""
import base64
import csv
import io
import json
import re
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
    assert identifiers[:4]==['G03','G02','G03b','G14'] and len(set(identifiers))==len(identifiers)==33
    assert 'G11a' not in identifiers and 'G11a' not in html.read_text()
    colors={'ai_direct_pp':'#D55E00','ai_wealth_pp':'#7B2CBF','non_ai_pp':'#B7BDC8',
            'gdp_qoq_saar_pct':'#123B6D','gdp_calendar_pct':'#123B6D','ai_total_pp':'#123B6D'}
    for ident in ('G03','G03b','G07c'):
        chart=next(p for p in payload['figures'] if p['id']==ident)
        assert chart['mode']=='stack'
        for curve in chart['series']:
            assert curve['color'].upper()==colors[curve['key']], (ident,curve)
        assert [s['key'] for s in chart['series'] if s['kind']=='column'] == (
            ['ai_direct_pp','ai_wealth_pp'] if ident=='G07c' else ['ai_direct_pp','ai_wealth_pp','non_ai_pp'])
        if ident=='G07c':
            bars=page.locator('#G07c svg rect[data-series=ai_wealth_pp]')
            assert bars.count()>20
            y0=float(page.locator('#G07c svg [data-chart-role=zero]').first.get_attribute('y1'))
            assert any(float(b.get_attribute('y'))>=y0-1e-8 for b in bars.all())
            assert any(float(b.get_attribute('y'))<y0-1e-8 for b in bars.all())
        for key,value in colors.items():
            nodes=page.locator(f'#{ident} svg [data-series="{key}"]')
            for item in nodes.all():
                found=item.get_attribute('fill') if item.evaluate("x=>x.tagName")=='rect' else item.get_attribute('stroke')
                assert found.upper()==value, (ident,key,found)
    timelines=('G12a','G12b','G12c','G12d')
    assert identifiers.index('G13c')<identifiers.index('G09b')
    assert [identifiers.index(x) for x in timelines]==list(range(
        identifiers.index(timelines[0]),identifiers.index(timelines[0])+4))
    page.locator('details').evaluate_all('nodes=>nodes.forEach(x=>x.open=true)')
    align=[]
    for ident in timelines:
        figure=page.locator(f'#{ident} svg')
        assert figure.get_attribute('viewBox')=='0 0 600 400'
        align.append(figure.locator('[data-chart-role=axis]').first.evaluate("e=>[e.getAttribute('x1'),e.getAttribute('x2')]"))
        assert figure.locator('[data-chart-role=forecast-boundary]').count()==2
        labels=figure.locator('rect title').all_text_contents()
        assert len(labels)==32 and labels[0].startswith('2022Q1') and labels[-1].startswith('2029Q4')
        assert ('未完季' if ident=='G12a' else '即时') in labels[19] and '预测' in labels[20],(ident,labels[19:21])
        if ident!='G12a':
            assert '估计' in labels[0],(ident,labels[0])
    assert all(pair==align[0] for pair in align),align
    print('Homepage chart order, removed card, exact R3 colors, signed bars, aligned wealth history and forecast labels checked.')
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
    def number(text):
        return float(text.replace(',','').replace('−','-').replace('%','').strip())
    picker=page.locator('#history-scope')
    initial_scope=picker.input_value()
    initial_period=page.locator('#history-period').input_value()
    initial_response=page.locator('#response-shock').input_value()
    for ident in identifiers:
        if ident in ('G13a','G13b'):
            picker.select_option('ai_basket' if ident=='G13a' else 'all_listed')
        page.locator(f'#{ident}').screenshot(path=dest/f'{ident}-screen.png')
    picker.select_option('ai_basket')
    selections={k:None for k in ('ai_basket','all_listed')}
    for scope in selections:
        picker.select_option(scope)
        for q in ('2022Q1','2026Q3','2026Q4','2027Q1','2029Q4'):
            page.locator('#history-period').select_option(q)
            t=page.locator('#history-readout').inner_text()
            assert t and 'GDP' in t,(scope,q,t)
            fields=('price_return_pct','resident_holdings_nominal_bn','price_mark_nominal_bn',
                    'valuation_gain_nominal_bn','pce_gross_real_saar_bn','pce_domestic_real_saar_bn','gdp_contribution_pp')
            expected=next(r for r in payload['wealth_history'] if r['scope']==scope and r['quarter']==q)
            observed=page.locator('#history-readout td').all_text_contents()
            assert len(observed)==7
            for i,(f,x) in enumerate(zip(fields,observed)):
                assert abs(number(x)-float(expected[f])) < (.00050001 if i==6 else .00500001),(f,x,expected[f])
            ident='G13a' if scope=='ai_basket' else 'G13b'
            assert page.locator(f'#{ident} svg [data-selected-period="{q}"]').count()==2
            selections[scope]=t
    assert selections['ai_basket']!=selections['all_listed']
    picker.select_option('ai_basket')
    print('Selected historical quarterly readouts and dual-axis scope switch render distinct data.')
    response=page.locator('#response-shock')
    for value in ('-30','0','10','20','30'):
        response.select_option(value)
        r=page.locator('#response-readout').inner_text()
        assert '2027' in r and '2028' in r and 'GDP' in r,(value,r)
        wanted=[r for r in payload['wealth_response'] if r['scope']=='ai_basket' and float(r['price_shock_pct'])==float(value)]
        shown=page.locator('#response-readout tbody tr')
        assert len(wanted)==shown.count()==3
        for entry,rendered in zip(wanted,shown.all()):
            assert rendered.locator('th').inner_text()==entry['year']
            for ix,(f,v) in enumerate(zip(('wealth_pce_gross_change_bn','wealth_pce_domestic_change_bn',
                                          'gdp_level_change_bn','gdp_growth_change_pp'),
                                         rendered.locator('td').all_text_contents())):
                assert abs(number(v)-float(entry[f]))<(.000500001 if ix==3 else .005000001),(value,f,v,entry[f])
        assert page.locator(f'#G13c svg [data-selected-shock="{value}"]').count()==2
        page.locator('#response-readout').screenshot(path=dest/f'response-{value}.png')
    picker.select_option(initial_scope)
    page.locator('#history-period').select_option(initial_period)
    response.select_option(initial_response)
    print('Signed response readout switches at -30, 0, +10, +20 and +30 percent.')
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
    archived=release_zip.read_bytes()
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
            if x.split(' ',1)[0] in ('G03','G03b','G07c'):
                exact=set(im.getdata())
                expected_colors={'#D55E00','#7B2CBF','#123B6D'}
                if x.split(' ',1)[0]!='G07c':
                    expected_colors.add('#B7BDC8')
                for c in expected_colors:
                    rgb=tuple(int(c[j:j+2],16) for j in (1,3,5))
                    assert rgb in exact,(x,c)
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
    for ident in ('G01','G07c'):
        focus=page.locator(f'#{ident} [data-focus]')
        assert focus.count()==1,ident
        before=len(page.locator(f'#{ident} svg rect title').all())
        focus.click()
        after=len(page.locator(f'#{ident} svg rect title').all())
        assert (before,after)==(32,16),(ident,before,after)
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
        assert table_zip.testzip() is None
        assert {'wealth_history_comparison.csv','wealth_response_annual.csv','wealth_response_quarterly.csv',
                'q4_growth_bridge.csv'} <= set(table_zip.namelist())
        for f in table_zip.namelist():
            assert parsed(table_zip.read(f))==parsed((data/f).read_bytes()),f
        print(len(table_zip.namelist()),'downloaded AI CSV tables match canonical files; quarterly download matched.')
    assert requests==[origin],requests
    assert not errors,errors
    print('Navigation, real/nominal switches, forecast focus and 420 px mobile checked. No browser exceptions or network access.')
