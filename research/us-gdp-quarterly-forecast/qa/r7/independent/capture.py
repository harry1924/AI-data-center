"""Capture real Chromium chart and responsive screenshots for independently selected IDs."""
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright

source,output=map(Path,sys.argv[1:3])
output.mkdir(parents=True,exist_ok=True)
url='http://127.0.0.1:45619/r7'
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
    page=b.new_page(viewport={'width':1440,'height':1024})
    page.route('**/*',lambda route:route.abort())
    page.route(url,lambda route:route.fulfill(body=source.read_text(),content_type='text/html; charset=utf-8'))
    page.goto(url)
    page.evaluate('document.fonts.ready')
    for mode in ('desktop','single','mobile'):
        if mode=='single': page.locator('#layout').click()
        if mode=='mobile':
            page.locator('#layout').click()
            page.set_viewport_size({'width':420,'height':1000})
        g03=page.locator('#G03').bounding_box()
        g02=page.locator('#G02').bounding_box()
        assert (abs(g03['y']-g02['y'])<1)==(mode=='desktop'),(mode,g03,g02)
        assert page.evaluate('document.documentElement.scrollWidth')==page.viewport_size['width']
        page.evaluate('window.scrollTo(0,0)')
        page.screenshot(path=str(output/f'{mode}.png'))
    page.set_viewport_size({'width':1440,'height':1024})
    page.locator('details').evaluate_all('nodes=>nodes.forEach(x=>x.open=true)')
    for ident in ('G01','G02','G03','G03b','G07a','G07b','G09b','G10a','G10b','G13b','G13e'):
        page.locator('#'+ident+' svg').screenshot(path=str(output/f'{ident}.png'))
