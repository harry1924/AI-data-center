import json,math,posixpath,re,sys,zipfile
from pathlib import Path
from lxml import etree
import openpyxl
from openpyxl.utils import range_boundaries
p=Path(sys.argv[1])
ws=openpyxl.load_workbook(p,data_only=True)
ns=dict(m='http://schemas.openxmlformats.org/spreadsheetml/2006/main',
        c='http://schemas.openxmlformats.org/drawingml/2006/chart',
        a='http://schemas.openxmlformats.org/drawingml/2006/main',
        xdr='http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing',
        r='http://schemas.openxmlformats.org/officeDocument/2006/relationships',
        p='http://schemas.openxmlformats.org/package/2006/relationships')
def xt(doc,path):
    return doc.xpath(path,namespaces=ns)
def one(doc,path,*default):
    a=xt(doc,path)
    return a[0] if a else default[0]
def refpath(fn):
    return posixpath.join(posixpath.dirname(fn),'_rels',posixpath.basename(fn)+'.rels')
def relative_target(fn,target):
    return target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join(posixpath.dirname(fn),target))
with zipfile.ZipFile(p) as z:
    def get(fn):
        return etree.fromstring(z.read(fn))
    def child(fn,rel):
        return relative_target(fn,one(get(refpath(fn)),f"p:Relationship[@Id='{rel}']/@Target"))
    assert z.testzip() is None
    book='xl/workbook.xml'
    report={'sheets':0,'charts':[],'worksheet_grid':[],'cache_numeric_error':[]}
    for s in xt(get(book),'m:sheets/m:sheet'):
        name=s.get('name')
        fil=child(book,one(s,'@r:id'))
        e=get(fil)
        report['sheets']+=1
        if one(e,'m:sheetViews/m:sheetView/@showGridLines','1')!='0' or one(e,'m:sheetViews/m:sheetView/@zoomScale','100')!='100':
            report['worksheet_grid'].append(name)
        for win in xt(e,'m:drawing/@r:id'):
            draw=child(fil,win)
            for anchor in xt(get(draw),'xdr:twoCellAnchor'):
                cols=xt(e,'m:cols/m:col')
                def getwidth(i):
                    for c in cols:
                        if int(c.get('min'))<=i+1<=int(c.get('max')):
                            return (0 if c.get('hidden')=='1' else int(float(c.get('width'))*7+0.5))
                    return 64
                def getheight(i):
                    val=one(e,f'm:sheetData/m:row[@r="{i+1}"]/@ht','15')
                    return int(float(val)/.75+0.5)
                def eval_axis(names,size):
                    index,offset=names
                    idx=[int(one(anchor,f'xdr:{k}/xdr:{index}/text()')) for k in ['from','to']]
                    off=[int(one(anchor,f'xdr:{k}/xdr:{offset}/text()')) for k in ['from','to']]
                    return (sum(size(i) for i in range(*idx))*9525+off[1]-off[0])/360000
                dims=[eval_axis(('col','colOff'),getwidth),eval_axis(('row','rowOff'),getheight)]
                ch=child(draw,one(anchor,'.//c:chart/@r:id'))
                c=get(ch)
                cur={'id':name,'title':''.join(xt(c,'c:chart/c:title//a:t/text()')),
                     'size_cm':dims,
                     'types':[etree.QName(n).localname for n in xt(c,'c:chart/c:plotArea/*[contains(local-name(),"Chart")]')],
                     'major_ticks':xt(c,'.//c:majorTickMark/@val'),
                     'unit':xt(c,'.//c:dispUnits/c:dispUnitsLbl//a:t/text()'),
                     'unit_custom_scale':xt(c,'.//c:dispUnits/c:custUnit/@val'),
                     'missing_observations_as_error':0,
                     'series':[],
                     'cross_sheet':[],
                     'raw_file':ch}
                for j,ser in enumerate(xt(c,'.//c:ser')):
                    dat_x=one(ser,'c:cat//c:f/text()|c:xVal//c:f/text()')
                    dat_y=one(ser,'c:val//c:f/text()|c:yVal//c:f/text()')
                    nam=one(ser,'c:tx//c:f/text()')
                    def parse_ref(ref):
                        sh,rn=ref.split('!',1)
                        sh=sh.strip("'").replace("''","'")
                        if sh!=name:cur['cross_sheet'].append(ref)
                        return sh,range_boundaries(rn)
                    series= {'references': [nam,dat_x,dat_y],
                              'dash':xt(ser,'c:spPr/a:ln/a:prstDash/@val'),
                              'color':xt(ser,'c:spPr//a:srgbClr/@val')}
                    for ref,cache,typ in [(nam,'c:tx//c:pt','name'),(dat_x,'c:cat//c:pt|c:xVal//c:pt','x'),(dat_y,'c:val//c:pt|c:yVal//c:pt','y')]:
                        sh,(c1,r1,c2,r2)=parse_ref(ref)
                        cells=[ws[sh].cell(r,c1) for r in range(r1,r2+1)]
                        if typ=='name':
                            series['label']=cells[0].value
                        if typ=='y':
                            cur['missing_observations_as_error']+=sum(m.data_type=='e' and m.value=='#N/A' for m in cells)
                        points=xt(ser,cache)
                        for point in points:
                            ix=int(point.get('idx'))
                            value=one(point,'c:v/text()','')
                            if ix>=len(cells):
                                report['cache_numeric_error'].append([name,j,typ,ix,value,'cache beyond reference'])
                                continue
                            cell=cells[ix]
                            if cell.value is None and value in ('','None'):
                                continue
                            if cell.data_type=='e' and value in ('','#N/A'):
                                continue
                            if isinstance(cell.value,(float,int)):
                                if not math.isclose(float(value),cell.value,rel_tol=1e-10,abs_tol=1e-10):
                                    report['cache_numeric_error'].append([name,j,typ,ix,value,cell.value])
                            elif value!=str(cell.value):
                                report['cache_numeric_error'].append([name,j,typ,ix,value,cell.value])
                    cur['series'].append(series)
                report['charts'].append(cur)
    print('Workbook sheets:',report['sheets'], 'charts:',len(report['charts']))
    print('Grid/zoom exceptions:',report['worksheet_grid'])
    for x in report['charts']:
        print(x['id'],x['title'],[s['label'] for s in x['series']], x['size_cm'], x['major_ticks'], x['unit'], x['unit_custom_scale'],'NA',x['missing_observations_as_error'],'cross',x['cross_sheet'])
    print('Cache exceptions:',len(report['cache_numeric_error']), report['cache_numeric_error'][:12])
    if len(sys.argv)>2:
        Path(sys.argv[2]).write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
