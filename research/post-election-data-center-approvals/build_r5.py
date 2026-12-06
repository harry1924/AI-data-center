"""Rebuild the R5 HTML gallery, daily TCEQ series and native workbook."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from html import escape

from openpyxl.chart import BarChart, LineChart, Reference, ScatterChart, Series
from openpyxl.chart.axis import DateAxis, DisplayUnitsLabel, DisplayUnitsLabelList
from openpyxl.chart.data_source import AxDataSource, NumData, NumRef, NumVal, StrData, StrRef, StrVal
from openpyxl.chart.error_bar import ErrorBars
from openpyxl.chart.label import DataLabel, DataLabelList
from openpyxl.chart.layout import Layout, ManualLayout
from openpyxl.chart.legend import LegendEntry
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import Text
from openpyxl.utils.datetime import to_excel

import build_r3 as prior
from build_charts import _rich

DATA = prior.BASE / 'data/r5'
R41 = prior.BASE / 'data/r41'
BLUE, RED, SKY, PINK, CYAN, DARK_RED, GRAY = ('003296','E65F5F','64D7FF','FAD5D5','00AAEB','9E0000','B8BEC6')
AXIS = '5B9BD5'
RESTORE = date(2026,11,13)
END = date(2026,11,23)
TCEQ = 'https://records.tceq.texas.gov/cs/idcplg?IdcService=TCEQ_EXTERNAL_SEARCH_GET_FILE&Rendition=Web&dID='
TRIBUNE = 'https://www.texastribune.org/2026/11/17/tceq-environmental-data-center-permits-resume/'
GROUPS = ('供电空气许可','园区设备PBR登记','施工配套PBR登记')
COLORS = (BLUE,RED,SKY)
CLASSIFICATION = dict(zip(GROUPS,COLORS))


@dataclass
class Figure:
    key: str
    sheet: str
    title: str
    unit: str
    series: tuple
    palette: tuple
    data: list
    svg: str
    finding: str
    note: str
    sources: tuple


def write(name, rows):
    (DATA/f'{name}.csv').write_text(prior.csv_text(rows),encoding='utf-8-sig')


def table(name, location=R41):
    rows=prior.read(name,location)
    return [list(rows[0]),*[list(r.values()) for r in rows]]


def src(did):
    return f'{TCEQ}{did}&searchType=External#page=1'


def evidence():
    checks={r['主许可号']:r for r in prior.read('permit_review',DATA)}
    raw=prior.read('air_decisions',R41)
    results=[]
    for r in raw:
        m=checks[r['档案号'].split(' / ')[0]]
        results.append([r['决定日'],r['项目'],m['申请人'],r['档案号'],m['动作分类'],m['关联等级'],
                        m['关联依据'],m['原件范围'],r['许可动作证据'],
                        {'178644':src('10263225'),'182467':src('10265116').replace('#page=1','#page=6'),
                         '179065':src('10269078')}.get(m['主许可号'],r['关联依据链接'])])
    header=['决定日','项目','申请人','档案号','动作分类','关联等级','关联依据','许可范围','动作原件','交叉依据']
    return [header,*results]


def daily_rows(ev):
    result=[]
    for i in range((END-RESTORE).days+1):
        d=RESTORE+timedelta(days=i)
        cases=[r for r in ev[1:] if r[0]==str(d) and r[4] in GROUPS]
        counts=[sum(r[4]==g for r in cases) or None for g in GROUPS]
        result.append([str(d),*counts,len(cases) or None,'已核正值；全量覆盖待核' if cases else '未取得全量台账'])
    assert [r[4] for r in result if r[4]]==[3,1,1,1,2,1]
    return result


def text(x,y,value,anchor='middle',role='label'):
    return f'<text x="{x:.2f}" y="{y:.2f}" text-anchor="{anchor}" data-chart-role="{role}">{escape(str(value))}</text>'


def line(x,y,xx,yy,color=AXIS,width=1.32,role='axis',extra=''):
    return (f'<line x1="{x:.2f}" y1="{y:.2f}" x2="{xx:.2f}" y2="{yy:.2f}" '
            f'stroke="#{color}" stroke-width="{width}" data-chart-role="{role}" {extra}/>')


def rect(x,y,w,h,color):
    return f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="#{color}"/>'


def point(x,y,c,tip,open_=False):
    return (f'<g><title>{escape(tip)}</title><circle cx="{x:.2f}" cy="{y:.2f}" r="4.1" '
            f'fill="#{"FFFFFF" if open_ else c}" stroke="#{c}" stroke-width="1.6"/></g>')


def svg(title,body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400" data-report-chart="" '
            f'aria-label="{escape(title,quote=True)}">'+text(300,18,title,role='title')+''.join(body)+'</svg>')


def legend(names,palette,kind='bar',coverage=False):
    if coverage:
        names=(*names,'覆盖待核')
        palette=(*palette,None)
    spans=[24+sum(14.11 if ord(c)>127 else 7.8 for c in x) for x in names]
    x=(600-sum(spans)-10*(len(spans)-1))/2
    body=[]
    for name,c,w in zip(names,palette,spans):
        if c is None:
            body.append(text(x+8,50,'×'))
        elif kind=='line':
            body.append(line(x,46,x+17,46,c,2.65,'series'))
        elif kind=='point':
            body.append(point(x+8,46,c,name))
        else:
            body.append(rect(x,42,16,8,c))
        body.append(text(x+20,50,name,'start'))
        x+=w+10
    return body


def axes(l,r,t,b,ticks,upper,unit):
    parts=[line(l,t,l,b),line(l,b,r,b)]
    label_w=max(len(str(v)) for v in ticks)*7.85
    parts.append(text(l-8-label_w/2,t-19,unit))
    for v in ticks:
        y=b-(b-t)*v/upper
        parts += [line(l-5,y,l,y,role='tick'),text(l-8,y+4,v,'end')]
    return parts


def daily_svg(title,rows):
    l,r,t,b=22.5,596,85,373
    step=(r-l)/len(rows)
    cx=lambda i:l+(i+.5)*step
    body=legend(('已核供电空气许可','园区设备PBR登记','施工配套PBR登记'),COLORS,coverage=True)
    body+=axes(l,r,t,b,range(4),3.5,'件')
    px=cx(0)
    body.extend([line(px,t,px,b,GRAY,1.32,'event','stroke-dasharray="4 4"'),
                 text(px+7,t+17,'恢复通知','start')])
    for i,(stamp,*row) in enumerate(rows):
        x=cx(i)
        body.extend([line(x,b,x,b+5,role='tick'),text(x,396,stamp[5:])])
        if row[3] is None:
            body.append(text(x,b-8,'×'))
            continue
        bars=[]
        h=0
        for n,c in zip(row,COLORS):
            if n:
                bars.append(rect(x-16,b-(h+n)*(b-t)/3.5,32,n*(b-t)/3.5,c))
                h+=n
        bars.append(text(x,b-h*(b-t)/3.5-7,h))
        body.append(f'<a href="#permit-{stamp}" data-permit-date="{stamp}" aria-label="{stamp} 已核 {h} 件">' +
                    f'<title>{stamp} 已核 {h} 件，打开原件索引</title>'+''.join(bars)+'</a>')
    return svg(title,body)


def time_axis(body,ticks,x,b):
    for d,label in ticks:
        px=x(d)
        body += [line(px,b,px,b+5,role='tick'),text(px,396,label)]


def trace(points,c):
    coords=' '.join(f'{x:.2f},{y:.2f}' for x,y in points)
    return f'<polyline points="{coords}" fill="none" stroke="#{c}" stroke-width="2.65"/>'


def datetime_scale(start,end,left,right):
    return lambda d:left+(right-left)*(d-start).days/(end-start).days


def duration_svg(title,rows,series,palette):
    l,r,t,b=35,579,86,373
    start=date(2025,3,1); end=date(2026,12,6)
    x=datetime_scale(start,end,l,r)
    y=lambda v:b-v*(b-t)/360
    body=legend(series,palette,'point')+axes(l,r,t,b,range(0,361,90),360,'日')
    for d,name,v,j in rows:
        body.append(point(x(d),y(v),palette[j],f'{name} {d} {v}日'))
    body.append(text(x(date(2026,11,19))-9,y(342)+4,342,'end'))
    time_axis(body,[(date(2025,3,1),'25-03'),(date(2025,7,1),'25-07'),(date(2025,11,1),'25-11'),
                    (date(2026,3,1),'26-03'),(date(2026,7,1),'26-07'),(end,'26-12')],x,b)
    return svg(title,body)


def clearance_svg(title,rows,series,palette):
    l,r,t,b=27.5,573,87,373
    x=datetime_scale(rows[0][0],rows[-1][0],l,r)
    y=lambda v:b-v*(b-t)/21
    body=legend(series,palette,'line')+axes(l,r,t,b,range(0,22,3),21,'件')
    for j,c in enumerate(palette,1):
        steps=[(x(rows[0][0]),y(rows[0][j]))]
        for a,q in zip(rows,rows[1:]):
            if a[j]!=q[j]:
                steps.extend([(x(q[0]),y(a[j])),(x(q[0]),y(q[j]))])
        steps.append((x(rows[-1][0]),y(rows[-1][j])))
        body.append(trace(steps,c))
        body.append(text(r+8,y(rows[-1][j])+4,rows[-1][j],'start'))
    time_axis(body,[(rows[i][0],str(rows[i][0])[5:]) for i in (0,7,14,21,28,33)],x,b)
    return svg(title,body)


def power_svg(title,rows,series,palette):
    l,r,t,b=50,560,87,373
    x=lambda i:l+(r-l)*i/(len(rows)-1)
    y=lambda v:b-v*(b-t)/10000
    body=legend(series,palette,'line')+axes(l,r,t,b,range(0,10001,2000),10000,'兆瓦')
    for j,c in enumerate(palette,1):
        body.append(trace([(x(i),y(row[j])) for i,row in enumerate(rows)],c))
        body.append(text(r+5,y(rows[-1][j])+4,rows[-1][j],'start'))
    time_axis(body,[(i,rows[i][0].strftime('%y-%m')) for i in range(0,len(rows),3)],x,b)
    return svg(title,body)


def capacity_svg(title,rows,series,palette):
    l,r,t,b=55,581,80,373
    x=lambda v:l+v*(r-l)/3000
    h=(b-t)/len(rows)
    body=legend(series,palette)
    body.extend([line(l,t,l,b),line(l,b,r,b),text(l-27,t-9,'兆瓦')])
    for i,row in enumerate(rows):
        yy=t+(i+.5)*h
        body.append(text(l-7,yy+5,row[0],'end'))
        marks=[(v,c) for v,c in zip(row[1:],palette) if v is not None]
        for j,(v,c) in enumerate(marks):
            cy=yy+(j-(len(marks)-1)/2)*11
            if v:
                body.append(rect(l,cy-4.5,x(v)-l,9,c))
            if j==0 or row[0] in ('ABI-1','Evolve') and j==len(marks)-1:
                body.append(text(x(v)+6,cy+4,f'{v:g}','start'))
    for v in range(0,3001,600):
        px=x(v)
        body.extend([line(px,b,px,b+5,role='tick'),text(px,396,v)])
    return svg(title,body)


def projects_svg(title,rows,series,palette):
    l,r,t,b=76,596,82,373
    start=date(2025,2,1); end=date(2026,12,6)
    x=datetime_scale(start,end,l,r)
    body=legend(series,palette)+[line(l,t,l,b),line(l,b,r,b)]
    for i,(name,a,z,j) in enumerate(rows):
        y=t+(i+.5)*(b-t)/len(rows)
        c=palette[j]
        body.extend([text(l-7,y+4,name,'end'),
                     f'<g><title>{escape(f"{name} 收件 {a}，决定 {z}")}</title>'
                     +rect(x(a),y-5,max(x(z)-x(a),1),10,c)+'</g>'])
    time_axis(body,[(start,'25-02'),(date(2025,5,1),'25-05'),(date(2025,8,1),'25-08'),(date(2025,11,1),'25-11'),
                    (date(2026,2,1),'26-02'),(date(2026,5,1),'26-05'),(date(2026,8,1),'26-08'),(date(2026,11,1),'26-11')],x,b)
    return svg(title,body)


def figures(events):
    dailies=daily_rows(events)
    duration=prior.read('duration',R41)
    seq=[]
    for a in duration:
        stamp=date.fromisoformat(a['决定日'])
        grade=a['关联等级']
        j=0 if stamp<RESTORE else 1 if grade in ('案卷直证','外部交叉') else 2
        seq.append((stamp,a['场址'],int(a['总历时/天']),j))
    clear=[[date.fromisoformat(row[0]),*map(int,row[1:])] for row in table('clearance')[1:]]
    power=[[date.fromisoformat(row[0]+'-01'),*map(int,row[1:])] for row in table('chart_energization')[1:]]
    cap=[]
    for a in prior.read('capacity'):
        label=a['图轴标签'].split('（')[0]
        cap.append([label,*[float(a[k]) if a[k] else None for k in ('案卷主值MW','既有授权MW','核实净增MW','工况或外送上限MW')]])
    names=['Helios','Poolside II','Nolan','Burr','Atlas','Boca','Evolve','Midas','ABI-1','AUS02']
    projects=[[name,date.fromisoformat(row[3]),date.fromisoformat(row[4]),int(row[4]>='2026-11-13')]
              for name,row in zip(names,table('chart_projects')[1:])]
    configs=[
        ('daily','得州日度许可','得州11月恢复数据中心相关许可发放','件',
         ('已核供电空气许可',*GROUPS[1:]),COLORS,dailies,daily_svg,
         'TCEQ已恢复正常环境许可审查，11月16日起已有正式发证，11月16-23日六个决定日合计核实9件。',
         '11月13日为州长办公室通知。×表示没有得到可核覆盖的日期，不能读为零。点击日期柱打开当日许可原件。资料检索截点12月6日。Midas与SMS另列。',
         (('TCEQ决定原件',src('10260134')),('机构恢复声明报道',TRIBUNE))),
        ('duration','得州许可历时','得州许可收件至决定历时','日',
         ('选前样本','恢复后已核关联','恢复后补充'),(GRAY,BLUE,RED),seq,duration_svg,
         '选后标准许可案卷直证2件为93、106天。加入两件交叉关联后，中位数89天。',
         '12件含个案新源及施工登记。补充组是Midas先进计算、SMS关联候选，扩展标准许可6件中位77天。距11月13日通知的天数在底稿单列；收件至决定是日历历时。选前二手与原件的区别保留在底稿。',
         (('TCEQ案卷',src('10265120')),)),
        ('clearance','得州候选结局','得州21件候选许可档案结局','件',
         ('签发或登记','撤回或作废','结局待核'),(BLUE,RED,GRAY),clear,clearance_svg,
         '已核签发或登记3件、撤回或作废2件，结局待核16件。',
         '固定组沿用10月索引。累计数字为可核下限，待核包含可能已办结的案件。各许可范围与申请状态见固定组底稿。',
         (('10月选前索引','https://fractracker.org/2026/10/texas-data-center-permits-after-governor-halt/'),)),
        ('projects','得州历史区间','得州空气许可历史子集的申请区间','日期',
         ('恢复前作出决定','恢复后作出决定'),(GRAY,BLUE),projects,projects_svg,
         '相同历时可以由不同的收件时间形成；这十件可定位到实际收件日和决定日。',
         'R3历史十案。恢复后的标准许可五件涵盖不同关联等级。11月23日新纳入的SMS与Kilby见主耗时图；两个历史二手转录见底稿。',
         (('TCEQ标准许可',src('10260134')),)),
        ('capacity','得州许可容量','得州配套发电许可容量','兆瓦',
         ('案卷主值','既有授权','核实净增','工况或净送上限'),(BLUE,RED,SKY,CYAN),cap,capacity_svg,
         'ABI-1净增1873兆瓦，Evolve为绿地授权1605兆瓦。',
         '不同口径主值不加总。Atlas为最大同时运行名义值，AUS02为潜在值；工况或净送上限另列。发电容量与园区IT负荷、实际通电为不同指标。',
         (('ABI-1技术审查',src('10265116')),('Evolve技术审查',src('10259815')))),
        ('energization','ERCOT通电序列','ERCOT大负荷通电与用电截至2026年10月','兆瓦',
         ('已获准通电','个体非同时峰值合计'),(BLUE,RED),power,power_svg,
         '2026年10月获准容量9456兆瓦，个体非同时峰值之和5115兆瓦。',
         '22个月原报告序列含非数据中心大负荷。11月17日发布，最新观测月为10月。非同时峰值之和不表示系统同时峰值。该图为选前背景。',
         (('ERCOT大负荷工作组','https://www.ercot.com/committees/tac/llwg'),)),
    ]
    return [Figure(key,sheet,title,unit,series,palette,rows,
                   draw(title,rows) if key=='daily' else draw(title,rows,series,palette),
                   finding,note,sources)
            for key,sheet,title,unit,series,palette,rows,draw,finding,note,sources in configs]


def chart_table(f):
    if f.key=='daily':
        return [['日期',*f.series,'已核合计','覆盖'],*f.data]
    if f.key=='duration':
        return [['决定日','场址','总历时（日）','分组'],
                *[[a,b,c,f.series[j]] for a,b,c,j in f.data]]
    if f.key=='projects':
        return [['项目','收件日','决定日','分组'],*[[a,b,c,f.series[j]] for a,b,c,j in f.data]]
    return [[('日期' if f.key!='capacity' else '项目'),*f.series],*f.data]


def numref(sheet,col,values):
    ran=Reference(sheet,min_col=col,min_row=2,max_row=len(values)+1)
    return NumRef(f=str(ran),numCache=NumData(formatCode='0.##',ptCount=len(values),
                   pt=[NumVal(idx=i,v=to_excel(v) if isinstance(v,date) else v)
                       for i,v in enumerate(values) if v is not None]))


def labels(**kwargs):
    return DataLabelList(showVal=True,showCatName=False,showSerName=False,showLegendKey=False,
                         showPercent=False,showBubbleSize=False,showLeaderLines=False,
                         numFmt='0.##',txPr=_rich(8),**kwargs)


def endpoint(index):
    return labels(dLblPos='t',dLbl=[DataLabel(idx=index,showVal=True,dLblPos='t',txPr=_rich(8),
                  showCatName=False,showSerName=False,showLegendKey=False,numFmt='0') ])


def axis_style(axis):
    axis.title=None
    axis.majorTickMark='out'
    axis.minorTickMark='none'
    axis.tickLblPos='low'
    axis.majorGridlines=None
    axis.txPr=_rich(8)
    axis.spPr=GraphicalProperties()
    axis.spPr.line.solidFill=AXIS
    axis.spPr.line.w=9525


def unit_label(chart,unit):
    chart.y_axis.dispUnits=DisplayUnitsLabelList(custUnit=1,dispUnitsLbl=DisplayUnitsLabel(
        tx=Text(rich=_rich(8,unit,'ctr')),txPr=_rich(8),layout=Layout(manualLayout=ManualLayout(x=.006,y=.20))))


def default_chart(chart,f):
    chart.title=f.title
    chart.title.tx.rich=_rich(9.6,f.title,'ctr')
    chart.width,chart.height=12,8
    chart.graphical_properties=GraphicalProperties(noFill=True)
    chart.graphical_properties.line.noFill=True
    chart.legend.position='t'
    chart.legend.txPr=_rich(8)
    chart.display_blanks='gap'
    chart.visible_cells_only=True
    for a in (chart.x_axis,chart.y_axis):
        axis_style(a)
    chart.y_axis.numFmt='0'
    unit_label(chart,f.unit)


def native_category(chart,sh,rows,n,calendar=None):
    chart.add_data(Reference(sh,min_col=2,max_col=n+1,min_row=1,max_row=len(rows)+1),titles_from_data=True)
    categories=[row[0] for row in rows]
    if calendar:
        old=chart.x_axis
        chart.x_axis=DateAxis(axId=old.axId,crossAx=old.crossAx,axPos='b',numFmt=calendar[0],
                             baseTimeUnit=calendar[1],majorTimeUnit=calendar[1],majorUnit=calendar[2])
        chart.x_axis.scaling.min=to_excel(categories[0])
        chart.x_axis.scaling.max=to_excel(categories[-1])
    for j,s in enumerate(chart.series,1):
        s.val.numRef=numref(sh,j+1,[row[j] for row in rows])
        if calendar:
            s.cat=AxDataSource(numRef=numref(sh,1,categories))
        else:
            s.cat=AxDataSource(strRef=StrRef(f=str(Reference(sh,min_col=1,min_row=2,max_row=len(rows)+1)),
                strCache=StrData(ptCount=len(rows),pt=[StrVal(idx=i,v=v) for i,v in enumerate(categories)])))


def colored_bar(series,c):
    series.graphicalProperties=GraphicalProperties(solidFill=c)
    series.graphicalProperties.line.noFill=True


def styled_line(series,c):
    series.graphicalProperties.line.solidFill=c
    series.graphicalProperties.line.w=19050
    series.marker.symbol='none'
    series.smooth=False


def scatter(sh,rows,columns,palette,markers):
    chart=ScatterChart()
    chart.scatterStyle='marker' if markers else 'line'
    for j,c in zip(columns,palette):
        s=Series(Reference(sh,min_col=j,min_row=1,max_row=len(rows)+1),
                 Reference(sh,min_col=1,min_row=2,max_row=len(rows)+1),title_from_data=True)
        s.xVal.numRef=numref(sh,1,[r[0] for r in rows])
        s.yVal.numRef=numref(sh,j,[r[j-1] for r in rows])
        styled_line(s,c)
        if markers:
            s.graphicalProperties=GraphicalProperties()
            s.graphicalProperties.line.noFill=True
            s.marker.symbol='circle'
            s.marker.size=4
            s.marker.graphicalProperties=GraphicalProperties(solidFill=c)
            s.marker.graphicalProperties.line.solidFill=c
        chart.append(s)
    return chart


def set_range(chart,maximum,step):
    chart.y_axis.scaling.min=0
    chart.y_axis.scaling.max=maximum
    chart.y_axis.majorUnit=step


def add_native(book,f):
    if f.key=='daily':
        rows=[[date.fromisoformat(a),*r] for a,*r in f.data]
        headers=['日期',*f.series,'已核合计','覆盖','恢复通知','覆盖待核']
        rows=[[*row,3.34 if row[0]==RESTORE else None,.06 if row[4] is None else None] for row in rows]
    elif f.key=='duration':
        headers=['决定日',*f.series,'场址','总历时']
        rows=[[stamp,*[v if i==j else None for i in range(3)],name,v] for stamp,name,v,j in f.data]
    elif f.key=='clearance':
        headers=chart_table(f)[0]
        rows=[f.data[0]]
        for a,b in zip(f.data,f.data[1:]):
            if a[1:]!=b[1:]:
                rows.extend([[b[0],*a[1:]],b])
        rows.append(f.data[-1])
    elif f.key=='projects':
        headers=['项目',' ',*f.series,'决定日']
        rows=[[name,to_excel(a),*[ (b-a).days if i==j else None for i in range(2)],b]
              for name,a,b,j in f.data]
    else:
        headers=chart_table(f)[0]
        rows=f.data
    if f.key in ('projects','capacity'):
        rows=list(reversed(rows))
    sh=prior.book_tab(book,f.sheet,[headers,*rows])
    for i,row in enumerate(rows,2):
        if isinstance(row[0],date):
            sh.cell(i,1).number_format='mm-dd' if f.key in ('daily','clearance') else 'yy-mm'
        if f.key=='projects':
            sh.cell(i,2).number_format='yyyy-mm-dd'
            sh.cell(i,5).number_format='yyyy-mm-dd'
    if f.key=='daily':
        chart=BarChart()
        chart.grouping='stacked'; chart.overlap=100; chart.gapWidth=55
        native_category(chart,sh,rows,3,('mm-dd','days',1))
        for s,c in zip(chart.series,f.palette):
            colored_bar(s,c)
        over=LineChart()
        over.x_axis=chart.x_axis; over.y_axis=chart.y_axis
        over.add_data(Reference(sh,min_col=5,min_row=1,max_row=len(rows)+1),titles_from_data=True)
        over.add_data(Reference(sh,min_col=7,max_col=8,min_row=1,max_row=len(rows)+1),titles_from_data=True)
        for s,j in zip(over.series,(5,7,8)):
            s.cat=chart.series[0].cat
            s.val.numRef=numref(sh,j,[r[j-1] for r in rows])
            s.graphicalProperties.line.noFill=True
            s.marker.symbol='none'
        over.series[0].dLbls=labels(dLblPos='t',dLbl=[DataLabel(
            idx=i,showVal=True,dLblPos='t',showCatName=False,showSerName=False,showLegendKey=False,
            txPr=_rich(8),numFmt='0') for i,row in enumerate(rows) if row[4]])
        over.series[0].dLbls.showVal=False
        ep=GraphicalProperties()
        ep.line.solidFill=GRAY
        ep.line.prstDash='dash'
        over.series[1].errBars=ErrorBars(errDir='y',errBarType='minus',errValType='fixedVal',
                                          noEndCap=True,val=3.34,spPr=ep)
        over.series[1].dLbls=labels(dLblPos='r')
        over.series[1].dLbls.showVal=False
        over.series[1].dLbls.showSerName=True
        missing=over.series[2].marker
        missing.symbol='x'
        missing.size=3.5
        missing.graphicalProperties.line.solidFill=BLUE
        chart+=over
        set_range(chart,3.5,1)
        chart.legend.legendEntry=[LegendEntry(idx=3,delete=True),LegendEntry(idx=4,delete=True)]
    elif f.key in ('duration','clearance'):
        chart=scatter(sh,rows,(2,3,4),f.palette,f.key=='duration')
        if f.key=='duration':
            start,end=date(2025,3,1),date(2026,12,6)
            chart.x_axis.numFmt='yy-mm'; chart.x_axis.majorUnit=122
            set_range(chart,360,90)
            abi=next(i for i,row in enumerate(rows) if row[-2]=='ABI-1 EGU')
            chart.series[1].dLbls=endpoint(abi)
            chart.series[1].dLbls.showVal=False
            chart.series[1].dLbls.dLbl[0].dLblPos='l'
        else:
            start,end=rows[0][0],rows[-1][0]
            chart.x_axis.numFmt='mm-dd'; chart.x_axis.majorUnit=7
            set_range(chart,21,3)
            for ser in chart.series:
                ser.dLbls=endpoint(len(rows)-1)
                ser.dLbls.showVal=False
                ser.dLbls.dLbl[0].dLblPos='l'
        chart.x_axis.scaling.min=to_excel(start)
        chart.x_axis.scaling.max=to_excel(end)
    elif f.key=='energization':
        chart=LineChart()
        native_category(chart,sh,rows,2,('yy-mm','months',3))
        for j,(s,c) in enumerate(zip(chart.series,f.palette),1):
            styled_line(s,c)
            s.dLbls=endpoint(len(rows)-1)
            s.dLbls.showVal=False
        set_range(chart,10000,2000)
    else:
        chart=BarChart()
        chart.type='bar'
        chart.grouping='stacked' if f.key=='projects' else 'clustered'
        chart.gapWidth=65
        chart.overlap=100 if f.key=='projects' else 0
        native_category(chart,sh,rows,3 if f.key=='projects' else 4)
        chart.x_axis.scaling.orientation='minMax'
        chart.y_axis.crosses='min'
        chart.y_axis.axPos='b'
        if f.key=='projects':
            base=GraphicalProperties(noFill=True)
            base.line.noFill=True
            chart.series[0].graphicalProperties=base
            for s,c in zip(chart.series[1:],f.palette):
                colored_bar(s,c)
        else:
            for s,c in zip(chart.series,f.palette):
                colored_bar(s,c)
            for j,ser in enumerate(chart.series):
                if j==0:
                    ser.dLbls=labels(dLblPos='outEnd')
                elif j==2:
                    ser.dLbls=labels(dLblPos='outEnd')
            set_range(chart,3000,600)
    default_chart(chart,f)
    if f.key=='projects':
        chart.y_axis.dispUnits=None
        chart.y_axis.numFmt='yy-mm'
        chart.y_axis.scaling.min=to_excel(date(2025,2,1))
        chart.y_axis.scaling.max=to_excel(date(2026,12,6))
        chart.y_axis.majorUnit=91
    if f.key in ('daily','energization'):
        chart.x_axis.numFmt='mm-dd' if f.key=='daily' else 'yy-mm'
    col=prior.get_column_letter(len(headers)+3)
    right=prior.get_column_letter(len(headers)+11)
    sh.add_chart(chart,f'{col}2')
    sh.print_area=f'{col}1:{right}19'
    return sh


CSS = '''
:root{color:#003296;background:#f4f6fa;font:14px/1.65 "Microsoft YaHei","Noto Sans CJK SC",Arial,sans-serif}
body{max-width:1100px;padding:0 26px;margin:22px auto}
h1{font-size:28px;font-weight:500;line-height:1.4;margin:0}
header{margin-bottom:14px}
p{margin:6px 0}
nav{position:sticky;top:0;z-index:2;background:#f4f6fa;
    display:flex;gap:12px;align-items:center;overflow:auto;white-space:nowrap;padding:8px 0}
nav a,a{color:#003296}
nav .tools{display:flex;gap:6px;margin-left:auto}
main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
main.single{grid-template-columns:minmax(0,720px);justify-content:center}
.card{background:#fff;border:1px solid #e0e4ec;border-radius:4px;padding:5px;min-width:0;scroll-margin-top:65px}
[data-report-chart]{display:block;width:100%;height:auto;background:white;font:14.11px Arial,"Liberation Sans","Microsoft YaHei","Noto Sans CJK SC","PingFang SC",sans-serif;font-variant-numeric:tabular-nums}
[data-report-chart] text{fill:#003296;font-weight:400}
[data-report-chart] [data-chart-role=title]{font-size:16.93px}
[data-report-chart] [data-chart-role=axis],[data-report-chart] [data-chart-role=tick]{stroke:#5b9bd5;stroke-width:1.32}
[data-permit-date]{cursor:pointer}
.source-line,.actions,.card details{margin:7px 5px}
.source-line{font-size:12px;color:#666}
summary{cursor:pointer}
button{font:inherit;font-size:13px;padding:3px 8px;color:#003296;background:white;border:1px solid #8fa3c5;border-radius:3px;cursor:pointer}
button[data-action=download]{background:#003296;color:white}
output{font-size:12px;margin-left:5px}
.aux{background:white;padding:8px 12px;margin:10px 0;border-radius:4px}
.scroll{overflow:auto}
table{border-collapse:collapse;font-size:12px}
th,td{padding:5px 8px;text-align:left;border-bottom:1px solid #e3e8ef}
th{background:#eaf0f8}
.case-day{scroll-margin-top:75px}
@media(max-width:780px){body{padding:0 12px}main{grid-template-columns:1fr}}
'''


def html_gallery(figs,events,water,states,pa, *, version="R5", first_table=None, write_chart=write, evidence_title="逐日原件与全部11件对账", extra=""):
    template=(prior.BASE/'gallery_template.html').read_text()
    start=template.index('<style>')
    end=template.index('</style>',start)
    template=template[:start]+'<style>'+CSS+template[end:]
    template=template.replace('美国数据中心选后审批变化图集',f'美国数据中心选后审批变化 {version}')
    template=template.replace('2026-11-04至2026-12-06 · 北京时间',
        'TCEQ已恢复正常环境许可审查，11月16日起已有正式签发。资料截至2026-12-06。')
    cards=[]
    for f in figs:
        rows=first_table if first_table is not None and f is figs[0] else chart_table(f)
        write_chart(f'chart_{f.key}',rows)
        sources=' · '.join(f'<a href="{escape(url,quote=True)}">{escape(name)}</a>' for name,url in f.sources)
        panel=(f'<article class="card" data-chart-spacing="compact" id="{f.key}">{f.svg}'
               f'<div class="source-line">{sources} · 申万宏源研究</div>'
               '<div class="actions"><button data-action="download">下载 PNG</button> '
               '<button data-action="copy">复制图片</button> <button data-action="data">下载 CSV</button>'
               '<output aria-live="polite"></output></div>'
               f'<details><summary>结论与口径</summary><p>{escape(f.finding)}</p><p>{escape(f.note)}</p>'
               f'{prior.html_table(rows)}</details>'
               f'<script type="text/plain" class="csv">{escape(prior.csv_text(rows),quote=False)}</script></article>')
        cards.append(panel)
    cases=[]
    for day in dict.fromkeys(r[0] for r in events[1:]):
        cases.append(f'<details class="case-day" id="permit-{day}"><summary>{day}</summary>'+
                     prior.html_table([events[0],*[r for r in events[1:] if r[0]==day]])+'</details>')
    aux=f'<details class="aux" id="permit-evidence"><summary>{escape(evidence_title)}</summary>'+''.join(cases)+'</details>'+extra
    for title,info,rows in [
        ('历史耗时与关联依据','实际收件、决定与距恢复通知日历天数分列。',table('duration')),
        ('21件固定候选档案','待核结局不能直接解释为在审存量。',table('cohort')),
        ('水务快照','暂停和已有效仅为两个观察截面。',water),
        ('州外复核','宾州Falls二期11月10日已签发；12月4日GRID协议独立记录。',states),
        ('宾州签发与当地事件','09-0261A为一份空气许可，具体耗时见E46。',table('pa_decisions')),
        ('宾州跟踪器','DEP 12月3日的75条事项原样保留。',pa),
        ('覆盖与检索','本轮未取得可用于补零的全州连续台账。',table('coverage')),
    ]:
        aux+=f'<details class="aux"><summary>{title}</summary><p>{info}</p>{prior.html_table(rows)}</details>'
    template=template.replace('%%CARDS%%','\n'.join(cards)).replace('</main>','</main>'+aux)
    marker="  card.querySelector('[data-action=download]').onclick"
    template=template.replace(marker,
        '''  card.querySelector('[data-action=data]').onclick = () => {
    const v = document.createElement('textarea');
    v.innerHTML = card.querySelector('.csv').textContent;
    save(new Blob(['\\uFEFF',v.value],{type:'text/csv;charset=utf-8'}),card.id+'.csv');
  };
'''+marker)
    template=template.replace('</script></body>', '''document.querySelectorAll('[data-permit-date]').forEach(a => {
  a.addEventListener('click', () => {
    document.getElementById('permit-evidence').open=true;
    document.getElementById('permit-'+a.dataset.permitDate).open=true;
  });
});
</script></body>''')
    # Some gallery template revisions end with a line break before </body>.
    if "permit-'+a.dataset" not in template:
        template=template.replace('</body>',"""<script>
document.querySelectorAll('[data-permit-date]').forEach(a=>a.addEventListener('click',()=>{
 document.getElementById('permit-evidence').open=true;
 document.getElementById('permit-'+a.dataset.permitDate).open=true;
}));
</script></body>""")
    (prior.OUT/f'{prior.STEM}.html').write_text(template,encoding='utf-8')


def main():
    ev=evidence()
    write('air_decisions',ev)
    fs=figures(ev)
    water,_=prior.supporting()
    states=table('state_comparison')
    pa=table('pa_tracker_summary',prior.DATA)
    for r in pa[1:]:
        r[3:8]=map(int,r[3:8])
    def extend(book):
        info=book.active
        info.title='R5说明'
        for i,f in enumerate(fs,1):
            sh=add_native(book,f)
            book._sheets.remove(sh)
            book._sheets.insert(i,sh)
            info.append([f.title,f.finding+' '+f.note])
        for name,title in [('duration','历时原始资料'),('cohort','候选组案卷'),('pa_decisions','宾州决定与公告'),('coverage','资料覆盖')]:
            prior.book_tab(book,title,table(name))
        sh=book['得州日度许可']
        sh['A15']='11-13为恢复通知。表中#N/A表示未观察到可核动作或该类别不适用。'
        sh['A16']='审核附表含11件原始动作；图中采用有直接或交叉关联的9件。'
        prior.format_tab(info)
        info.column_dimensions['B'].width=90
        for i in range(2,info.max_row+1):
            info.row_dimensions[i].height=66
    prior.build_workbook([],water,ev,states,pa,output=prior.OUT/f'{prior.STEM}_R5.xlsx',extend=extend)
    html_gallery(fs,ev,water,states,pa)
    write('chart_manifest', [['ID','Excel工作表','题名','单位','系列','色值','数据CSV','图型'],
                            *[[f.key,f.sheet,f.title,f.unit,' / '.join(f.series),' / '.join(f.palette),
                               f'chart_{f.key}.csv',kind] for f,kind in zip(fs,('日度堆积柱','散点','阶梯','项目区间','横条','月度折线'))]])


if __name__=='__main__':
    main()
