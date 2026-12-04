import base64, json, sys, hashlib, zipfile
from pathlib import Path
from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright
html=Path(sys.argv[1]).resolve()
dest=Path(sys.argv[2]).resolve()
dest.mkdir(parents=True, exist_ok=True)
with sync_playwright() as w:
    b=w.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    ctx=b.new_context(viewport={'width':1400,'height':850},accept_downloads=True, permissions=['clipboard-read','clipboard-write'])
    page=ctx.new_page()
    # Ensure offline rendering. There are no remote scripts, fonts, or CSS.
    req=[]
    page.on('request',lambda r:req.append((r.url,r.resource_type)))
    page.route('https://**/*',lambda x:x.abort())
    page.route('http://**/*',lambda x:x.abort())
    page_errors=[]
    page.on('pageerror',lambda ex:page_errors.append(str(ex)))
    fixture = 'http://127.0.0.1:45794/gallery'
    # Supply the test fixture in-process. No listening server or external request.
    page.route(fixture,lambda route:route.fulfill(body=html.read_text(encoding='utf8'),content_type='text/html; charset=utf-8'))
    page.goto(fixture)
    page.evaluate('document.fonts.ready')
    cards=page.locator('article[data-chart],article:has(svg)')
    print('num cards',cards.count())
    style_results=cards.evaluate_all("""cards=>cards.map(card=>{
      const svg=card.querySelector('svg'), title=svg.querySelector('[data-chart-role=title]');
      const b=svg.getBoundingClientRect(), ac=card.getBoundingClientRect(), cs=getComputedStyle(title);
      const out=[...svg.querySelectorAll('text')].map(t=>({w:t.getBBox().width,x:t.getBBox().x,text:t.textContent}));
      const off=out.filter(o=>o.x<0||o.x+o.w>600);
      return {id:card.id,title:title.textContent, viewBox:svg.getAttribute('viewBox'), cssFont:cs.fontFamily, cssSize:cs.fontSize,
        cssWeight:cs.fontWeight, titleFill:cs.fill,axisStroke:getComputedStyle(svg.querySelector('[data-chart-role=axis]')).stroke,
        axisWidth:getComputedStyle(svg.querySelector('[data-chart-role=axis]')).strokeWidth, gapL:b.left-ac.left,gapR:ac.right-b.right,off};
    })""")
    print('draw sections',[(r['id'],r['title']) for r in style_results])
    residuals=[r for r in style_results if r['off'] or r['viewBox']!='0 0 600 400' or r['axisWidth']!='1.32px']
    print('box/style residuals', residuals)
    for mode,width in [('single',1400),('mobile',420)]:
        if mode=='single':page.locator('#layout').click()
        page.set_viewport_size({'width':width,'height':850})
        widths=cards.evaluate_all("""cards=>cards.map(c=>{let b=c.getBoundingClientRect(), s=c.querySelector('svg').getBoundingClientRect();return [s.left-b.left,b.right-s.right]})""")
        print(mode,'padding', min(x[0] for x in widths),max(x[1] for x in widths),
            'canvas width',page.evaluate('document.body.scrollWidth'))
    page.set_viewport_size({'width':1400,'height':850})
    page.locator('#layout').click()
    first=cards.first
    with page.expect_download(timeout=30000) as d:
        first.locator('[data-download]').click()
    single=dest/'single.png'
    d.value.save_as(single)
    first.locator('[data-copy]').click()
    page.wait_for_function("""() => [...document.querySelectorAll('article [role=status]')].some(x => x.textContent.includes('复制'))""")
    clipboard_status=first.locator('[role=status]').inner_text()
    print('clipboard',clipboard_status)
    if '已复制' in clipboard_status:
        clipboard_dim=page.evaluate("""async()=>{
            const [entry]=await navigator.clipboard.read(); const blob=await entry.getType('image/png');
            const img=await createImageBitmap(blob);return [img.width,img.height,blob.size,entry.types];
        }""")
        print('clipboard real MIME:',clipboard_dim)
        clip_svg=page.evaluate("""async()=>{
            const [entry]=await navigator.clipboard.read(); const blob=await entry.getType('image/png');
            return [...new Uint8Array(await crypto.subtle.digest('SHA-256',await blob.arrayBuffer()))].map(x=>x.toString(16).padStart(2,'0')).join('');
        }""")
        print('Clipboard PNG byte SHA matches',clip_svg==hashlib.sha256(single.read_bytes()).hexdigest())
        encoded=page.evaluate("""async()=>{
            const [entry]=await navigator.clipboard.read(); const blob=await entry.getType('image/png');
            return await new Promise((res,rej)=>{let f=new FileReader();f.onload=()=>res(f.result);f.onerror=rej;f.readAsDataURL(blob)});
        }""")
        clipboard_png=dest/'clipboard.png'
        clipboard_png.write_bytes(base64.b64decode(encoded.split(',',1)[1]))
        assert ImageChops.difference(Image.open(single).convert('RGB'),Image.open(clipboard_png).convert('RGB')).getbbox() is None
        print('Clipboard and single PNG pixels match')
    with page.expect_download(timeout=45000) as d:
        page.locator('#all').click()
    bundle=dest/'all.zip'
    d.value.save_as(bundle)
    with zipfile.ZipFile(bundle) as z:
        assert z.testzip() is None
        assert len(z.namelist()) == len(style_results)
        assert z.read(z.namelist()[0])==single.read_bytes()
        z.extractall(dest/'all')
    for file in (dest/'all').glob('*.png'):
        image=Image.open(file).convert('RGB')
        b=image.getbbox()
        bbox=ImageChops.difference(image,Image.new('RGB',image.size,'white')).getbbox()
        with Image.open(file) as detail:
            assert detail.size==(1417,945)
            assert all(abs(x-300)<.01 for x in detail.info['dpi'])
        print('PNG margins LTRB:', file.name.split(' ')[0],bbox[0],bbox[1],1417-bbox[2],945-bbox[3])
    print('offline request types:',{(r.split(':')[0],t) for r,t in req}, 'page errors:', page_errors)
    (dest/'style.json').write_text(json.dumps(style_results,indent=2,ensure_ascii=False))
