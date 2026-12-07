"""Test producer-generated forecast UI from an offline loopback fixture."""
from pathlib import Path
import csv,io,json,sys
import zipfile
from playwright.sync_api import sync_playwright

file=Path(sys.argv[1]); dest=Path(sys.argv[2]); dest.mkdir(exist_ok=True,parents=True)
html=file.read_text(); url='http://127.0.0.1:45764/research'
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    p=b.new_page(accept_downloads=True,viewport={'width':1440,'height':900})
    p.route('**/*',lambda r:r.abort())
    p.route(url,lambda r:r.fulfill(body=html,content_type='text/html; charset=utf-8'))
    errors=[]
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.goto(url)
    p.evaluate('document.fonts.ready')
    payload=json.loads(p.locator('#chart-data').text_content())
    for panel in payload['figures']:
        if panel['id'] not in ('G02','G03'):
            continue
        positions=[i for i,x in enumerate(panel['labels']) if 'Q' in x]
        for i in positions:
            cols=[x['values'][i] for x in panel['series'] if x['kind']=='column']
            line=next(x['values'][i] for x in panel['series'] if x['kind']=='line')
            assert abs(sum(cols)-line)<3e-7,(panel['id'],panel['labels'][i],cols,line)
        print(panel['id'],len(positions),'stacked panel data points close')
    focus=p.locator('#G01 [data-focus]')
    if focus.count():
        titles=p.locator('#G01 svg rect title')
        initial=titles.all_text_contents()
        focus.click()
        limited=titles.all_text_contents()
        assert len(initial)==32 and len(limited)==16 and initial[-1]==limited[-1]
        assert initial[0].startswith('2022Q1') and limited[0].startswith('2026Q1')
        with p.expect_download(timeout=30000) as downloaded:
            p.locator('#G01 [data-download]').click()
        zoom_png=Path(downloaded.value.path()).read_bytes()
        with p.expect_download(timeout=30000) as downloaded:
            p.locator('#all').click()
        with zipfile.ZipFile(io.BytesIO(Path(downloaded.value.path()).read_bytes())) as bundle:
            chosen=next(i for i in bundle.namelist() if i.startswith('G01 '))
            assert zoom_png==bundle.read(chosen)
        focus.click()
        assert titles.all_text_contents()==initial
        print('G01 full 32-quarter and focused 16-quarter views, focus state export and batch agree')
    for panel in ('G07a','G07b'):
        measure=p.locator(f'#{panel} [data-measure]')
        svg=p.locator(f'#{panel} svg')
        for name,wanted,excluded in (('real','实际投资','名义投资'),('nominal','名义投资','实际投资')):
            measure.select_option(name)
            assert wanted in svg.text_content() and excluded not in svg.text_content()
        measure.select_option('both')
        assert '实际投资' in svg.text_content() and '名义投资' in svg.text_content()
    print('AI investment size and growth selectors show real, nominal and both measures.')
    for link in p.locator('header nav a').all():
        assert p.locator(link.get_attribute('href')).count()==1
    print('Gallery navigation anchors resolve.')
    buttons=p.locator('button,a').filter(has_text='季度原始数据')
    if not buttons.count():
        buttons=p.locator('button,a').filter(has_text='季度数据')
    if buttons.count():
        with p.expect_download(timeout=30000) as downloaded:
            buttons.first.click()
        csv_blob=Path(downloaded.value.path()).read_text(encoding='utf-8-sig')
        rows=list(csv.DictReader(io.StringIO(csv_blob)))
        assert rows
        print('Downloaded original quarterly data rows:',len(rows))
    else:
        print('Quarterly data button label needs separate locator')
    assert not errors,errors
