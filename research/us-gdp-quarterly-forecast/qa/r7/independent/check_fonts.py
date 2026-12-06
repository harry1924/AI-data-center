"""Record actual platform fonts used by Chromium for representative Chinese and Latin text."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
h=Path(sys.argv[1])
url='http://127.0.0.1:45621/font-check'
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
    page=b.new_page(viewport={'width':1440,'height':1000})
    page.route(url,lambda r:r.fulfill(body=h.read_text(),content_type='text/html; charset=utf-8'))
    page.goto(url);page.evaluate('document.fonts.ready')
    c=b.contexts[0].new_cdp_session(page)
    c.send('DOM.enable');c.send('CSS.enable')
    rt=c.send('DOM.getDocument')['root']['nodeId']
    for css in ('#G03 [data-chart-role=title]','#G02 [data-chart-role=title]','#G13b [data-chart-role=title]','#G01 [data-chart-role=title]','#G13e [data-chart-role=title]'):
        n=c.send('DOM.querySelector',{'nodeId':rt,'selector':css})['nodeId']
        used=c.send('CSS.getPlatformFontsForNode',{'nodeId':n})['fonts']
        if not used:
            # Foldout content first needs to be visible in Chromium.
            page.locator('details').evaluate_all('nodes=>nodes.forEach(x=>x.open=true)')
            used=c.send('CSS.getPlatformFontsForNode',{'nodeId':n})['fonts']
        assert sum(f['glyphCount'] for f in used)>0,(css,used)
        print(css,[(i['familyName'],i['glyphCount']) for i in used])
