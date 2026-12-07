"""Offline browser acceptance of the R6 complete default/variant gallery and downloads."""
import base64
import io
import json
from math import isclose
from pathlib import Path
import sys
from zipfile import ZipFile

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

p,data,archive,dest=(Path(x) for x in sys.argv[1:5])
dest.mkdir(parents=True,exist_ok=True)
origin='http://127.0.0.1:45616/r6'
stale={'D55E00','7B2CBF','007D72','123B6D','64788B','B7BDC8'}
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
    page=browser.new_context(viewport={'width':1440,'height':1000},accept_downloads=True,
                             permissions=['clipboard-read','clipboard-write']).new_page()
    errors=[]; requests=[]
    page.on('pageerror',lambda ex:errors.append(str(ex)))
    page.on('request',lambda req:requests.append(req.url))
    page.route('**/*',lambda route:route.abort())
    page.route(origin,lambda route:route.fulfill(body=p.read_text(),content_type='text/html; charset=utf-8'))
    page.goto(origin)
    page.evaluate('document.fonts.ready')
    payload=json.loads(page.locator('#chart-data').text_content())
    specs={r['id']:r for r in payload['figures']}
    alternate=payload['all_response_chart']
    gallery=page.locator('article:has(svg[data-report-chart])')
    ids=gallery.evaluate_all('nodes=>nodes.map(x=>x.id)')
    j=ids.index('G13e')
    assert ids[j-1:j+2]==['G13a','G13e','G13b'] and 'G14' not in ids
    assert set(specs)==set(ids)
    visible_selectors=['history-period','history-scope','response-shock','response-scope','capex-growth','us-wealth-shock']
    initial={name:page.locator('#'+name).input_value() for name in visible_selectors}
    assert float(initial['us-wealth-shock'])==10.
    page.locator('details').evaluate_all('nodes=>nodes.forEach(x=>x.open=true)')
    def actual_color(id,spec):
        for curve in spec['series']:
            nodes=page.locator(f'#{id} svg [data-series="{curve["key"]}"]')
            assert nodes.count(),(id,curve)
            attrs=nodes.evaluate_all("""nodes=>nodes.map(x=>x.tagName==='path'?x.getAttribute('stroke'):x.getAttribute('fill'))""")
            assert all(x and x.upper()==curve['color'].upper() for x in attrs),(id,curve,attrs)
        svg=page.locator(f'#{id} svg')
        assert svg.get_attribute('viewBox')=='0 0 600 400'
        title=svg.locator('[data-chart-role=title]').evaluate("n=>getComputedStyle(n).fontSize")
        assert abs(float(title.removesuffix('px'))-22.6667)<.01,(id,title)
        out=svg.locator('text').evaluate_all("""nodes=>nodes.map(t=>[t.textContent,t.getBBox().x,t.getBBox().y,
                                     t.getBBox().x+t.getBBox().width,t.getBBox().y+t.getBBox().height])""")
        assert all(a>=-.1 and b>=-.1 and c<=600.1 and d<=400.1 for _,a,b,c,d in out),(id,[r for r in out if r[1]<-.1 or r[2]<-.1 or r[3]>600.1 or r[4]>400.1])
        visible=svg.evaluate("""node=>[...node.querySelectorAll('[stroke],[fill]')].map(n=>[n.getAttribute('stroke'),n.getAttribute('fill')]).flat()""")
        assert not {v.lstrip('#').upper() for v in visible if v}&stale,id
    computed=[]
    for ident in ids:
        actual_color(ident,specs[ident])
        svg=page.locator(f'#{ident} svg')
        styles=svg.evaluate("""node=>{const stat=(target,k)=>getComputedStyle(target)[k];
          const get=(role,keys)=>[...node.querySelectorAll('[data-chart-role='+role+']')]
            .map(e=>keys.map(k=>stat(e,k)));
          return {bg:stat(node,'backgroundColor'), title:get('title',['fill','fontSize','fontWeight','fontFamily']),
            ticks:get('tick',['stroke','strokeWidth']), axes:get('axis',['stroke','strokeWidth']),
            legends:[...node.querySelectorAll('text[data-chart-role=legend],text[data-chart-role=unit]')]
              .map(e=>stat(e,'fill')), ordinary:[...node.querySelectorAll('text[data-chart-role=point-label]')]
              .map(e=>stat(e,'fill'))};}""")
        assert styles['bg']=='rgb(255, 255, 255)'
        assert len(styles['title'])==1 and styles['title'][0][:3]==['rgb(0, 50, 150)','22.6667px','400'],(ident,styles)
        assert all(row==['rgb(91, 155, 213)','1.32px'] for row in styles['ticks']+styles['axes']),(ident,styles)
        assert set(styles['legends'])<={'rgb(0, 50, 150)'},(ident,styles)
        computed.append((ident,styles['title'],styles['ticks'][0],styles['axes'][0],sorted(set(styles['ordinary']))))
    (dest/'computed_styles.json').write_text(json.dumps(computed,ensure_ascii=False,indent=2))
    band=page.locator('#G01 [data-series=interval]')
    assert band.count()==1
    band_style=band.evaluate("""e=>{const c=getComputedStyle(e);return [c.fill,Number(c.fillOpacity)*Number(c.opacity)]}""")
    assert band_style[0]=='rgb(0, 50, 150)' and .15<=band_style[1]<=.20,band_style
    g02=page.locator('#G02 svg rect[data-series]')
    bars=g02.evaluate_all("""nodes=>nodes.map(n=>{let c=getComputedStyle(n);return [n.getAttribute('data-series'),c.fill,c.opacity,c.fillOpacity,c.stroke]})""")
    assert len(bars)>32 and all(r[2:]==['1','1','none'] for r in bars),bars
    for ident,key in [('G07a','ai_real_bn'),('G07b','ai_real_yoy_pct'),('G09b','wealth_gap_real_trn')]:
        baseline_colors={s['key']:s['color'] for s in specs[ident]['series']}
        actual=baseline_colors[key]
        nominal=next(color for k,color in baseline_colors.items() if 'nominal' in k)
        if ident=='G07a': pair=(actual,nominal)
        else: assert (actual,nominal)==pair,(ident,actual,nominal,pair)
    print('35 canvas styles, G01 opacity, G02 full-opacity unoutlined bars, and actual/nominal mapping verified.',band_style,pair)
    choice=page.locator('#us-wealth-shock')
    expected={str(float(r['price_shock_pct'])):r for r in payload['us_wealth']}
    opts=choice.locator('option').evaluate_all('opts=>opts.map(x=>x.value)')
    assert set(map(float,opts))==set(range(-30,31,5))
    def displayed(v):
        return f'{float(v):+,.2f}'.replace('+0.00','0.00')
    def no_overlap(labels, expected, item):
        boxes=labels.evaluate_all("nodes=>nodes.map(n=>{const b=n.getBBox();return [n.textContent,b.x,b.y,b.x+b.width,b.y+b.height]})")
        assert len(boxes)==expected,(item,boxes)
        for i,a in enumerate(boxes):
            for b in boxes[i+1:]:
                assert a[3]+1<=b[1] or b[3]+1<=a[1] or a[4]+1<=b[2] or b[4]+1<=a[2],(item,boxes)
    def check_units():
        units=page.locator('#G13e svg text[data-chart-role=unit]').filter(has_text='美元')
        boxes=units.evaluate_all("nodes=>nodes.map(n=>{const b=n.getBBox();return [n.textContent,b.x,b.y,b.x+b.width,b.y+b.height]})")
        assert len(boxes)==2,boxes
        a,b=sorted(boxes,key=lambda x:x[1])
        assert "财富" in a[0] and "万亿美元" in a[0],a
        assert "消费" in b[0] and "十亿美元" in b[0],b
        gx=b[1]-a[3]
        gy=max(a[2]-b[4],b[2]-a[4])
        assert gx>=12 or gy>=5,(gx,gy,boxes)
        return gx,gy,[a,b]
    units_geometry=check_units()
    print('G13e documented SVG layout',units_geometry)
    readout=page.locator('#us-wealth-readout').inner_text()
    assert '含进口' in readout and '扣进口' in readout
    assert '模型条件估计' in page.locator('#G13e svg').text_content()
    x_range=[]
    for value in opts:
        choice.select_option(value)
        scenario=expected[str(float(value))]
        g=page.locator('#G13e svg')
        selected=g.locator('[data-selected-us-shock]')
        labels=g.locator('[data-us-response-label]')
        assert selected.count()==labels.count()==3
        no_overlap(labels,3,value)
        assert check_units()==units_geometry
        assert {float(v) for v in selected.evaluate_all('nodes=>nodes.map(x=>x.dataset.selectedUsShock)')}=={float(value)}
        coords={float(x) for x in selected.evaluate_all('a=>a.map(x=>x.getAttribute("cx"))')}
        assert len(coords)==1
        x_range.append((float(value),coords.pop()))
        assert any(node.get_attribute('fill').lower() in ('#fff','#ffffff','white') for node in selected.all())
        for node in labels.all():
            outline=node.evaluate('n=>getComputedStyle(n).stroke')
            assert outline in ('rgb(255, 255, 255)','#fff','#ffffff','white'),outline
        text=page.locator('#us-wealth-readout').inner_text()
        for k in ('wealth_trillion','pce_2027','pce_2028','domestic_2027','domestic_2028'):
            assert displayed(scenario[k]) in text,(value,k,text)
        for k,axis in [('wealth_trillion','left'),('pce_2027','right'),('pce_2028','right')]:
            assert g.locator(f'path[data-series="{k}"][data-axis="{axis}"]').count()
        if float(value) in (-30,-20,-10,10,20,30):
            actual_color('G13e',specs['G13e'])
            page.locator('#G13e').screenshot(path=dest/f'G13e-{value}.png')
    x_range.sort()
    gradients=[(x1-x0)/(v1-v0) for (v0,x0),(v1,x1) in zip(x_range,x_range[1:])]
    assert all(isclose(n,gradients[0],abs_tol=1e-10) for n in gradients)
    for ident in ('G07a','G07b'):
        pick=page.locator(f'#{ident} [data-measure]')
        base=pick.input_value()
        for opt in ('real','nominal'):
            pick.select_option(opt)
            spec={**specs[ident],'series':[s for s in specs[ident]['series'] if f'_{opt}_' in s['key']]}
            actual_color(ident,spec)
        pick.select_option(base)
    for ident in ('G01','G07c'):
        toggle=page.locator(f'#{ident} [data-focus]')
        toggle.click()
        assert page.locator(f'#{ident} svg rect title').count()==16
        actual_color(ident,specs[ident])
        boundaries=page.locator(f'#{ident} svg [data-chart-role=boundary-label]').evaluate_all(
            "nodes=>nodes.map(n=>{const b=n.getBBox();return [b.x,b.y,b.x+b.width,b.y+b.height]})")
        assert len(boundaries)==2
        a,b=boundaries
        assert a[2]<=b[0] or b[2]<=a[0] or a[3]<=b[1] or b[3]<=a[1],(ident,boundaries)
        toggle.click()
        assert page.locator(f'#{ident} svg rect title').count()==32
    for variant,scope in ((specs['G13c'],'ai_basket'),(alternate,'all_listed')):
        page.locator('#response-scope').select_option(scope)
        for shock in map(str,range(-30,31,5)):
            page.locator('#response-shock').select_option(shock)
            actual_color('G13c',variant)
            assert page.locator('#G13c svg [data-selected-shock]').count()==2
            labels=page.locator('#G13c svg [data-response-label]')
            no_overlap(labels,2,(scope,shock))
            expected_values={series['label']:series['values'][variant['labels'].index(shock)] for series in variant['series']}
            for label in labels.all():
                val=expected_values[label.get_attribute('data-response-label')]
                label_text=label.text_content().replace('−','-')
                assert any(v in label_text for v in (f'{val:+.4f}',f'{val:+.4f}'.replace('+0.0000','0.0000'))),(scope,shock,label_text,val)
    for scope in ('ai_basket','all_listed'):
        page.locator('#history-scope').select_option(scope)
        for quarter in ('2026Q3','2026Q4','2027Q1'):
            page.locator('#history-period').select_option(quarter)
            for fig in ('G13a','G13b'):
                actual_color(fig,specs[fig])
    capex=page.locator('#capex-growth')
    for v in capex.locator('option').evaluate_all('a=>a.map(x=>x.value)'):
        capex.select_option(v)
        actual_color('G15a',specs['G15a'])
        assert page.locator('#G15a svg [data-capex-selected]').count()==2
    for name,value in initial.items():
        page.locator('#'+name).select_option(value)
    def get(button):
        with page.expect_download(timeout=90000) as pending:
            button.click()
        return Path(pending.value.path()).read_bytes()
    def png_pair(figure):
        selected=page.locator('#'+figure)
        single=get(selected.locator('[data-download]'))
        selected.locator('[data-copy]').click()
        page.wait_for_function("id=>document.querySelector('#'+id+' [role=status]').textContent.includes('已复制')",arg=figure)
        encoded=page.evaluate("""async()=>{const [entry]=await navigator.clipboard.read(),b=await entry.getType('image/png');
      return await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(b);})}""")
        clip=base64.b64decode(encoded.split(',',1)[1])
        with Image.open(io.BytesIO(single)) as a, Image.open(io.BytesIO(clip)) as b:
            assert ImageChops.difference(a.convert('RGB'),b.convert('RGB')).getbbox() is None
        return single
    cases=set()
    for case in ('-20','-10','10','20'):
        page.locator('#us-wealth-shock').select_option(case)
        png=png_pair('G13e')
        cases.add(png)
        (dest/f'G13e-{case}-download.png').write_bytes(png)
    assert len(cases)==4
    for scope in ('ai_basket','all_listed'):
        page.locator('#response-scope').select_option(scope)
        cases=set()
        for case in ('-30','-20','-10','0','10','20','30'):
            page.locator('#response-shock').select_option(case)
            png=png_pair('G13c')
            cases.add(png)
            (dest/f'G13c-{scope}-{case}-download.png').write_bytes(png)
        assert len(cases)==7
    for name,value in initial.items():
        page.locator('#'+name).select_option(value)
    single=png_pair('G13e')
    print('G13c 26 non-overlapping label states, 14 clipboard/PNG states; G13e 13 non-overlapping label states and 4 signed clipboard/PNG states.')
    with Image.open(io.BytesIO(single)) as png:
        png=png.convert('RGB')
        w,h=png.size
        gx,gy,heading=units_geometry
        if gx>=12:
            rows=range(round(min(v[2] for v in heading)*h/400),round(max(v[4] for v in heading)*h/400))
            cx=round((heading[0][3]+heading[1][1])*w/1200)
            ink=lambda x:any(min(png.getpixel((x,y)))<200 for y in rows)
            L=max(x for x in range(cx) if ink(x))
            R=min(x for x in range(cx,w) if ink(x))
            print('Actual exported PNG blank horizontal gap:',R-L-1,'px')
            assert R-L-1>=20,(L,R,heading)
    def sample_alpha(png):
        with Image.open(io.BytesIO(png)) as image:
            ab=[(n,rgb) for n,rgb in image.convert('RGB').getcolors(image.width*image.height) if n>100 and rgb[2]>245 and rgb[0]>200]
            candidates=[(n,rgb) for n,rgb in ab if rgb!=(255,255,255)]
            return sorted(candidates,reverse=True)[:5]
    g01=get(page.locator('#G01 [data-download]'))
    with Image.open(io.BytesIO(g01)) as img:
        hist={rgb:n for n,rgb in img.convert('RGB').getcolors(img.width*img.height)}
        opacity=band_style[1]
        expected=tuple(round(base*opacity+255*(1-opacity)) for base in (0,50,150))
        near=sum(n for rgb,n in hist.items() if max(abs(x-y) for x,y in zip(rgb,expected))<=2)
        assert near>1000,(expected,near,sample_alpha(g01))
        print('G01 actual white composited fill:',expected,near,'raster pixels')
    raw=get(page.locator('#all'))
    with ZipFile(io.BytesIO(raw)) as output, ZipFile(archive) as expected_zip:
        assert output.namelist()==expected_zip.namelist()
        assert len(output.namelist())==len(ids)+1
        for filename in output.namelist():
            png=output.read(filename)
            assert png==expected_zip.read(filename),filename
            with Image.open(io.BytesIO(png)) as image:
                assert image.size==(1417,945) and all(abs(x-300)<.02 for x in image.info['dpi'])
                count={tuple(rgb):n for n,rgb in image.convert('RGB').getcolors(1417*945)}
                for color in stale:
                    rgb=tuple(int(color[i:i+2],16) for i in (0,2,4))
                    assert count.get(rgb,0)<20,(filename,color,count[rgb])
                bbox=ImageChops.difference(image.convert('RGB'),Image.new('RGB',image.size,'white')).getbbox()
                assert min(bbox[0],bbox[1],1417-bbox[2],945-bbox[3])>=2,(filename,bbox)
            (dest/filename).write_bytes(png)
            if filename.startswith('G13e '):
                assert png==single
    ai_csv=get(page.locator('#ai-csv'))
    with ZipFile(io.BytesIO(ai_csv)) as output:
        assert {'wealth_response_us_listed_annual.csv','wealth_response_us_listed_quarterly.csv'}<=set(output.namelist())
        for name in output.namelist():
            assert output.read(name).decode('utf-8-sig').splitlines()==(data/name).read_text(encoding='utf-8-sig').splitlines(),name
        print(len(output.namelist()),'downloaded CSVs match frozen local tables')
    page.set_viewport_size({'width':420,'height':950})
    assert page.evaluate('document.documentElement.scrollWidth')==420
    page.locator('#G13e').screenshot(path=dest/'G13e-mobile.png')
    assert requests==[origin] and not errors,(requests,errors)
    print(len(ids),'rendered cards plus alternative G13c; browser pixels and clipboard verified.')
    print('All 13 new selectors, old scope switches, investment selectors and both zoom figures passed.')
