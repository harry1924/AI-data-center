"""Build the R4 refresh from the archived October index and adjudicated case records."""
from collections import defaultdict
from datetime import date, timedelta
from html import escape
import re

from openpyxl import load_workbook
from openpyxl.chart import BarChart, Reference, ScatterChart, Series
from openpyxl.utils.datetime import to_excel

import build_r3 as prior
from build_charts import _line, _rich, _text

R4 = prior.BASE / 'data/r4'
DATA = prior.BASE / 'data/r41'
VERSION = 'R4.1'
END = prior.END
ELECTION = date(2026, 11, 3)
START = date(2026, 9, 21)
NAVY, RED, TEAL, PURPLE = prior.COLORS[:4]
GRAY = '718298'
CFR = 'https://records.tceq.texas.gov/cs/idcplg?IdcService=TCEQ_EXTERNAL_SEARCH_GET_FILE&Rendition=Web&dID='
OCT = 'https://docs.google.com/spreadsheets/d/1O8F1erF3yiHnDjWpXgC5GI5bp66H-kAYqyXAatxw4lE/edit'


def write(name, rows):
    (DATA / f'{name}.csv').write_text(prior.csv_text(rows), encoding='utf-8-sig')


def source(did):
    return f'{CFR}{did}&searchType=External#page=1' if did else ''


def archive():
    book = load_workbook(R4 / 'october_source.xlsx', read_only=True, data_only=True)
    flat, fixed = [], []
    for tab, sheet in enumerate(book):
        for row, cells in enumerate(sheet.iter_rows(min_row=1, max_col=10, values_only=True), 1):
            if row == 1:
                continue
            vals = list(cells)
            vals[4] = vals[4].date().isoformat() if vals[4] else ''
            if isinstance(vals[6], float):
                vals[6] = str(int(vals[6]))
            flat.append([sheet.title,row,*vals])
            if (tab == 0 and (23 <= row <= 36 or 38 <= row <= 40)) or (tab == 1 and 12 <= row <= 16):
                if vals[6] == '185543':
                    continue
                fixed.append((row, tab, vals))
    return flat, fixed


def links(value):
    return ' | '.join(source(part) if part.isdecimal() else part for part in value.split(' | '))


META = ['关联等级','关联依据','关联依据链接','设施范围','许可动作证据']
WEEK = ['标准·案卷','标准·交叉','标准·计算','标准·候选','个案·交叉','PBR·案卷','PBR·交叉']
WEEK_COLORS = [NAVY,TEAL,PURPLE,GRAY,'5776B1','1B8055',RED]
DURATION_COLORS = {'前原件':NAVY,'前二手':GRAY,'后案卷':TEAL,'后交叉':'5776B1',
                   '后计算':PURPLE,'后候选':'6E788D','个案新源':'815AA5','后PBR':RED}


def tables():
    flat, cohort = archive()
    additions = prior.read('verified_additions', R4)
    new = {r['档案号'].split(' / ')[0]: r for r in additions}
    association = {r['档案主号']:r for r in prior.read('association',DATA)}
    reviews = {r['档案主号']:r for r in prior.read('cohort_review',DATA)}
    archive_links = {v[6].split(' / ')[0]:v[3] for _,_,v in cohort}
    def meta(permit):
        k=permit.split(' / ')[0]
        if k in association:
            m=association[k]
            return [m['关联等级'],m['关联依据'],links(m['关联依据链接']),m['设施范围'],links(m['许可动作证据'])]
        return ['选前索引',archive_links.get(k,'选前索引地点及园区说明'),OCT,'排放上限认证',OCT]

    decision_map = {'182467': ('2026-11-19', '签发或登记', source('10265120')),
                    **{k: (new[k]['决定日'], '签发或登记', source(new[k]['决定原件'])) for k in ('185498','185685')},
                    '182880': ('2026-11-24', '撤回／作废', source('10271952')),
                    '183570': ('2026-11-18', '撤回／作废', source('10261766'))}
    fixed = []
    for row, tab, v in cohort:
        permit = v[6].split(' / ')[0]
        d, status, link = decision_map.get(permit, ('', '结果待核', ''))
        recorded = re.search(r'IMS project (\d+)', v[9] or '')
        ims = recorded.group(1) if recorded else ''
        check=reviews[permit]
        m=meta(v[6]) if permit in association else [check['关联等级'],v[3],OCT,check['设施范围'],link or '最终动作待核']
        fixed.append([v[0],v[6],ims,v[4],v[5],d,status,link,
                      f'{tab+1} / {row}',f'https://www2.tceq.texas.gov/airperm/index.cfm?fuseaction=airpermits.project_report&proj_id={ims}' if ims else OCT,
                      check['复核结果'],*m,v[3],v[8],check['最后案卷日期'],links(check['核验材料']),
                      '2026-12-06',f'site:records.tceq.texas.gov "{permit}" 2026 final action approval withdrawal'])
    fixed.sort(key=lambda r: (not bool(r[5]),r[5],r[0]))
    events = []
    for r in prior.read('air'):
        if r['动作'] not in ('初次许可','替换扩建','PBR确认','委员会审批'):
            continue
        evidence = r['证据']
        if r['去重键'] in ('POOLSIDE','NOLAN'):
            continue
        kind = '标准许可' if r['类别']=='配套发电标准许可' else '按规则登记' if r['动作']=='PBR确认' else '个案新源'
        events.append([r['决定日'],r['项目'],r['去重键'],r['许可号'],kind,r['动作'],evidence,r['来源ID']])
    for r in additions:
        if r['动作'] in ('初次签发','登记确认'):
            events.append([r['决定日'],r['场址'],r['档案号'],r['档案号'],r['类别'],r['动作'],r['依据'],source(r['决定原件'])])
    for _, row, place, _, _, _, day, act, permit, _, _, _ in flat:
        if not day or not (3 <= row <= 9) or not act.startswith(('Emission-limit','Certification')):
            continue
        key = 'GALAXY' if place.startswith('Helios') else 'TAYLOR' if place.startswith('Taylor') else place
        events.append([day,place,key,permit,'排放上限认证','认证或替换','选前索引转录；不是发电许可证',OCT])
    events.sort()
    events=[r+meta(r[3]) for r in events]
    groups = {('标准许可','案卷直证'):0, ('标准许可','外部交叉'):1,
              ('标准许可','仅证实先进计算'):2, ('标准许可','关联候选'):3,
              ('个案新源','外部交叉'):4, ('按规则登记','案卷直证'):5,
              ('按规则登记','外部交叉'):6}
    weekly = []
    for i in range(11):
        a = START+timedelta(weeks=i)
        b = min(END,a+timedelta(days=6))
        rows = [r for r in events if a.isoformat()<=r[0]<=b.isoformat()]
        permits=[r for r in rows if r[4]!='排放上限认证']
        counts=[0]*len(WEEK)
        for r in permits:
            counts[groups[r[4],r[8]]]+=1
        cert=[r for r in rows if r[4]=='排放上限认证']
        main=[r for r in permits if r[8] in ('案卷直证','外部交叉')]
        weekly.append([a.strftime('%m-%d'),*[v or None for v in counts],
                       len({r[2] for r in main}) or None,len({r[2] for r in permits}) or None,
                       len(cert) or None,len({r[2] for r in cert}) or None,
                       a.isoformat(),b.isoformat(),'州级覆盖未知'])
    duration = []
    for p in prior.project_rows():
        group = ('前原件' if p['group']==0 else '前二手' if p['group']==1 else
                 {'案卷直证':'后案卷','外部交叉':'后交叉','仅证实先进计算':'后计算'}[meta(p['permit'])[0]] if p['group']==2 else '个案新源')
        duration.append([p['name'],p['permit'],p['received'].isoformat(),p['decided'].isoformat(),
                         p['days'],p['wait'],group,p['use'],p['rush'],p['evidence'],p['sources']])
    for key, group in [('185685','后候选'),('185498','后PBR')]:
        r=new[key]
        rec, dec = (date.fromisoformat(r[k]) for k in ('收件日','决定日'))
        duration.append([r['场址'],key,str(rec),str(dec),(dec-rec).days,(dec-prior.REOPEN).days,
                         group,meta(key)[3],r['加急'],r['依据'],source(r['决定原件'])])
    duration=[r[:7]+[meta(r[1])[3]]+r[8:]+meta(r[1]) for r in duration]
    duration.sort(key=lambda r:(r[3],r[0]))
    daily = []
    for i in range((END-ELECTION).days+1):
        day=ELECTION+timedelta(days=i)
        approved=sum(r[6]=='签发或登记' and r[5]<=day.isoformat() for r in fixed)
        withdrawn=sum(r[6]=='撤回／作废' and r[5]<=day.isoformat() for r in fixed)
        daily.append([day.isoformat(),approved,withdrawn,len(fixed)-approved-withdrawn])
    result = {
        'october_rows': [['源表','源行','场址','县','业主','关联','动作日','动作','许可号','类型','关联源','案卷'],*flat],
        'texas_actions': [['决定日','项目','去重键','档案号','类别','动作','证据','来源',*META],*events],
        'weekly': [['周起',*WEEK,'直证或交叉场址','全观察组去重场址','排放认证（独立）','排放认证场址','周起ISO','周末ISO','覆盖'],*weekly],
        'duration': [['场址','许可号','收件日','决定日','总历时/天','距通知/天','分组','用途','加急','证据','来源',*META],*duration],
        'cohort': [['场址','许可号','IMS申请号','选前记录日期','选前事件','最终动作日期','已核结果','原件','源表/行','查询','结果检索',*META,'原索引关联原文','原索引关联来源','最后可核状态日期','其他检索材料','本轮检索截点','复查检索词'],*fixed],
        'clearance': [['日期','累计确认签发或登记','累计确认撤回或作废','尚未确认结局'],*daily],
    }
    assert len(fixed)==21 and daily[-1][1:]==[3,2,16]
    assert sum(r[4]=='标准许可' and r[0]>='2026-11-04' for r in events)==6
    assert len({(r[0],r[3],r[5]) for r in events})==len(events)
    return result


def fill(x,y,w,h,color):
    return f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="#{color}"/>'


def segment(x1,y1,x2,y2,color,dash=''):
    return f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="#{color}" stroke-width="1.8"{dash}/>'


def dot(x,y,color,label,hollow=False):
    return (f'<g><title>{escape(label)}</title><circle cx="{x:.2f}" cy="{y:.2f}" r="4" '
            f'fill="#{"FFFFFF" if hollow else color}" stroke="#{color}" stroke-width="1.6"/></g>')


def chart_title(s):
    return [_text(300,26,s,'title')]


def grid(left,right,top,bottom,maximum,ticks):
    p=[]
    for val in ticks:
        y=bottom-val/maximum*(bottom-top)
        p.extend([segment(left,y,right,y,'DCE6EF'),_text(left-8,y+5,val,anchor='end')])
    p += [_line(left,top,left,bottom,'axis'),_line(left,bottom,right,bottom,'axis')]
    return p


def key(x,y,color,text):
    return [fill(x,y-8,11,8,color),_text(x+16,y,text,anchor='start')]


def weekly_svg(title,rows):
    p=chart_title(title)
    l,r,t,b=132,573,107,283
    dx=(r-l)/11
    day_x=lambda d:l+(r-l)*(d-START).days/77
    p.append(_text(300,53,'数字为已核件数；空白格表示覆盖未核'))
    for d,label,y in [(START,'09-21 暂停',93),(ELECTION,'11-03 中选',93),
                       (prior.REOPEN,'11-13 恢复通知',72)]:
        x=day_x(d)
        p.extend([segment(x,t-8,x,355,'ADB9C7',' stroke-dasharray="4 4"'),
                  _text(x+3,y,label,anchor='start')])
    for j,label in enumerate([*WEEK,'认证（独立）']):
        y=116+j*27+(11 if j==7 else 0)
        p.extend([_text(l-8,y+4,label,anchor='end'),segment(l,y+11,r,y+11,'E3EAF0')])
        for i,row in enumerate(rows):
            v=row[j+1] if j<7 else row[10]
            if v:
                x=l+(i+.5)*dx
                c=WEEK_COLORS[j] if j<7 else GRAY
                p.extend([fill(x-12,y-11,24,19,c),
                          f'<text x="{x:.2f}" y="{y+3:.2f}" text-anchor="middle" style="fill:white">{v}</text>'])
    for i,row in enumerate(rows):
        p.append(_text(l+(i+.5)*dx,365,row[0]))
    p.append(_text(300,390,'2026年周起｜直接或交叉关联场址：11-16周8处，11-23周1处'))
    return prior.wrap_svg(title,p)


def duration_svg(title,rows):
    p=chart_title(title)
    labels=['前原件','前二手','标准案卷','标准交叉','先进计算','候选','个案','PBR']
    for i,(group,label) in enumerate(zip(DURATION_COLORS,labels)):
        p+=key(38+(i%4)*137,50+(i//4)*20,DURATION_COLORS[group],label)
    l,r,t,b=52,566,105,237
    group_colors=DURATION_COLORS
    start=date(2025,3,1)
    def x(d,a,z,left=l,right=r):
        return left+(right-left)*(d-a).days/(z-a).days
    p += grid(l,r,t,b,360,[0,90,180,270,360])
    p.append(_text(58,91,'收件至决定（日）｜横轴为决定日',anchor='start'))
    for raw in rows:
        d=date.fromisoformat(raw[3]); y=b-raw[4]*(b-t)/360
        p.append(dot(x(d,start,END),y,group_colors[raw[6]],f'{raw[0]} {d} {raw[4]}天',raw[6] in ('前二手','后候选')))
    for d,label in [(start,'25-03'),(date(2025,7,1),'25-07'),(date(2025,11,1),'25-11'),
                    (date(2026,3,1),'26-03'),(date(2026,7,1),'26-07'),(END,'26-12')]:
        p.append(_text(x(d,start,END),255,label))
    p.append(_text(55,280,'恢复通知至决定（日）｜放大11月',anchor='start'))
    a,z=prior.REOPEN,date(2026,11,26)
    top,bot=293,349
    p+=grid(l,r,top,bot,12,[0,6,12])
    on_day=defaultdict(list)
    for row in rows:
        if row[5] is not None:
            on_day[row[5]].append(row)
    for delta,observed in on_day.items():
        for j,row in enumerate(observed):
            px=x(date.fromisoformat(row[3]),a,z)+(j-(len(observed)-1)/2)*10
            p.append(dot(px,bot-delta*(bot-top)/12,group_colors[row[6]],row[0]+f' {delta}天',row[6]=='后候选'))
    for i in (0,3,6,10,13):
        d=a+timedelta(days=i)
        p.append(_text(x(d,a,z),374,d.strftime('%m-%d')))
    p.append(_text(300,394,'标准许可直证＋交叉 n=4，中位89天｜扩展 n=6，中位77天'))
    return prior.wrap_svg(title,p)


def clearance_svg(title,rows):
    p=chart_title(title)
    p+=key(54,56,NAVY,'核实签发／登记')+key(214,56,RED,'核实撤回／作废')+key(337,56,GRAY,'结果待核')
    l,r,t,b=60,540,113,302
    p += [_text(56,92,'固定21件候选案卷｜10月已见在审或收件',anchor='start')]
    p+=grid(l,r,t,b,21,[0,3,6,9,12,15,18,21])
    def x(i):
        return l+(r-l)*i/(len(rows)-1)
    for j,c,offset in [(1,NAVY,-4),(2,RED,5),(3,GRAY,0)]:
        old=rows[0][j]
        scale=lambda v:b-v*(b-t)/21
        for i,row in enumerate(rows[1:],1):
            p.append(segment(x(i-1),scale(old),x(i),scale(old),c))
            if row[j]!=old:
                p.append(segment(x(i),scale(old),x(i),scale(row[j]),c))
                p.append(dot(x(i),scale(row[j]),c,f'{row[0]} {row[j]}'))
            old=row[j]
        p.append(_text(r+7,scale(old)+4+offset,old,anchor='start'))
    for i in (0,10,16,20,28,33):
        p.append(_text(x(i),328,rows[i][0][5:]))
    p.append(_text(300,364,'已确认结果的累积下限｜待核包含可能已办结案件'))
    return prior.wrap_svg(title,p)


def specs(data):
    shared=[('TCEQ案卷','https://records.tceq.texas.gov/'),('10月选前索引',OCT)]
    definitions = [
        ('weekly','得州空气许可周度动作｜按关联分层',weekly_svg,
         '11月16日当周记录9件许可动作，其中8件有直接或交叉关联。次周核实1件施工PBR及1件关联候选。',
         '标准许可按案卷直证、外部交叉、仅证实先进计算及候选分列；个案新源与PBR另列。排放上限认证独立展示。每周逐案去重，空白标示未核覆盖。'),
        ('duration','得州空气许可办理时间｜按关联分层',duration_svg,
         '后标准许可直证2件为93和106天；加交叉证据后4件，中位89天。再加先进计算与候选后6件，中位77天。',
         '收件至决定为日历天，可能含暂停及补件。距11月13日通知3–10天是另一观察。选前原件与二手资料分列；组别小且用途不同，无法确认等待缩短。'),
        ('clearance','得州选前候选档案｜已核结局',clearance_svg,
         '21件中核实3件签发或登记、2件撤回或作废、16件结局待核。',
         '固定组含关联未证实案、施工营地或混凝土等配套设施。已核结果为下限；待核结局不能当作在审存量，也无法据此计算实际完成率。'),
    ]
    for name,title,svg,finding,note in definitions:
        rows=data[name]
        yield dict(id=name,title=title,custom_svg=svg(title,rows[1:]),html_table=rows,
                   headers=rows[0],rows=rows[1:],finding=finding,note=note,source=shared)


def init_chart(chart,title,axis):
    chart.title=title
    chart.title.tx.rich=_rich(8.7,title,'ctr')
    chart.height=8
    chart.width=12
    chart.legend.position='b'
    chart.y_axis.title=axis
    chart.x_axis.majorTickMark='out'
    chart.y_axis.majorTickMark='out'
    chart.display_blanks='gap'


def native(book, data, items):
    names={'weekly':'得州周度已核决定','duration':'得州许可耗时','clearance':'得州固定组已核结局',
           'cohort':'固定组成员与检索','texas_actions':'得州逐件动作','october_rows':'十月索引原始行'}
    ordered = [(s['id'],data[s['id']]) for s in items]
    ordered += [(name,table) for name,table in data.items() if name not in {s['id'] for s in items}]
    for sheet_index,(name,table) in enumerate(ordered):
        sh=prior.book_tab(book,names[name],table)
        if name not in ('weekly','duration','clearance'):
            continue
        item=next(s for s in items if s['id']==name)
        count=sh.max_row
        xcol=15
        if name == 'weekly':
            chart=BarChart()
            chart.grouping='clustered'
            chart.add_data(Reference(sh,min_col=2,max_col=8,min_row=1,max_row=count),titles_from_data=True)
            chart.set_categories(Reference(sh,min_col=1,min_row=2,max_row=count))
            for s,c in zip(chart.series,WEEK_COLORS):
                s.graphicalProperties.solidFill=c
            chart.y_axis.scaling.max=3
            chart.y_axis.majorUnit=1
            xcol=18
        elif name == 'duration':
            chart=ScatterChart()
            chart.scatterStyle='marker'
            colors={**DURATION_COLORS,'距通知':RED}
            xcol=29
            sh.cell(1,17,'决定日（Excel日期）')
            for j, group in enumerate(colors,18):
                sh.cell(1,j,group)
                for row,r in enumerate(table[1:],2):
                    sh.cell(row,17,date.fromisoformat(r[3])).number_format='yy-mm'
                    v=r[5] if group=='距通知' else r[4] if r[6]==group else None
                    sh.cell(row,j,v if v is not None else prior.NA)
                s=Series(Reference(sh,min_col=j,min_row=1,max_row=count),
                         Reference(sh,min_col=17,min_row=2,max_row=count),title_from_data=True)
                s.marker.symbol='diamond' if group=='距通知' else 'circle'
                s.marker.size=5
                s.marker.graphicalProperties.solidFill=colors[group]
                s.marker.graphicalProperties.line.solidFill=colors[group]
                s.graphicalProperties.line.noFill=True
                chart.append(s)
            chart.x_axis.numFmt='yy-mm'
            chart.x_axis.scaling.min=to_excel(date(2025,3,1))
            chart.x_axis.scaling.max=to_excel(END)
            chart.x_axis.majorUnit=122
            chart.y_axis.scaling.min=0
            chart.y_axis.majorUnit=90
            chart.y_axis.scaling.max=360
        else:
            chart=ScatterChart()
            chart.scatterStyle='line'
            chart.x_axis.numFmt='mm-dd'
            chart.x_axis.scaling.min=to_excel(ELECTION)
            chart.x_axis.scaling.max=to_excel(END)
            chart.x_axis.majorUnit=7
            for j,value in enumerate(['阶梯绘图日期',*table[0][1:]],6):
                sh.cell(1,j,value)
            points=[table[1]]
            for old,new in zip(table[1:],table[2:]):
                if old[1:]!=new[1:]:
                    points.extend([[new[0],*old[1:]],new])
            points.append(table[-1])
            for i,(stamp,*vals) in enumerate(points,2):
                sh.cell(i,6,date.fromisoformat(stamp)).number_format='mm-dd'
                for j,value in enumerate(vals,7):
                    sh.cell(i,j,value)
            for j,c in enumerate([NAVY,RED,GRAY],7):
                series=Series(Reference(sh,min_col=j,min_row=1,max_row=len(points)+1),
                              Reference(sh,min_col=6,min_row=2,max_row=len(points)+1),
                              title_from_data=True)
                series.graphicalProperties.line.solidFill=c
                series.smooth=False
                chart.append(series)
            chart.y_axis.scaling.min=0
            chart.y_axis.majorUnit=3
            chart.y_axis.scaling.max=21
        init_chart(chart,item['title'],'天' if name=='duration' else '件／处' if name=='weekly' else '件')
        prior.format_tab(sh)
        col=prior.get_column_letter(xcol)
        end=prior.get_column_letter(xcol+8)
        for row,note in enumerate([item['finding'], '09-21 暂停指令 · 11-03 中选 · 11-13 恢复通知',
                                   '未核周保留 #N/A。排放认证单列于同页底稿。' if name=='weekly' else
                                   '菱形标记距恢复通知；HTML另有放大窗。' if name=='duration' else
                                   '21件固定组取自10月索引。待核包含可能已办结的案件。'],1):
            sh.merge_cells(f'{col}{row}:{end}{row}')
            c=sh[f'{col}{row}']; c.value=note
            c.font=prior.Font(name='微软雅黑',size=11,color='003296')
            c.alignment=prior.Alignment(wrap_text=True,vertical='center')
            sh.row_dimensions[row].height=24
        sh.add_chart(chart,f'{col}5')
        sh.print_area=f'{col}1:{end}22'
        book._sheets.remove(sh)
        book._sheets.insert(sheet_index+1,sh)
    for file,title in [('coverage','R4.1检索覆盖'),('pa_decisions','宾州决定与公告')]:
        rows=prior.read(file,DATA)
        prior.book_tab(book,title,[list(rows[0]),*[list(r.values()) for r in rows]])
    book.active.title='R4.1说明'
    for i,s in enumerate(items,book.active.max_row+1):
        book.active.append([s['title'],s['finding']+s['note']])
        book.active.row_dimensions[i].height=58
    prior.format_tab(book.active)
    book.active.column_dimensions['B'].width=86


def as_table(file, directory=DATA):
    rows=prior.read(file,directory)
    return [list(rows[0]),*[list(r.values()) for r in rows]]


def main():
    data=tables()
    for name,table in data.items():
        write(name,table)
    items=list(specs(data))
    aux=prior.figures()
    water,_=prior.supporting()
    actions=data['texas_actions']
    air=[actions[0],*[r for r in actions[1:] if r[0]>='2026-11-04']]
    evidence={r[1]:r[11:] for r in data['duration'][1:]}
    projects=aux[0]
    projects['custom_svg']=projects['custom_svg'].replace('恢复后5项标准许可于通知后3-7天作出决定','历史子集｜后标准5件，排除11-23新增案')
    projects['finding']='R3历史子集：原先五项标准许可含案卷直证、外部交叉及先进计算三档，排除后续新收录的SMS与Kilby。'
    projects['note']+=' R4.1主图按关联另分层，本图85天仅描述历史混合子集。'
    projects['html_table'][0].extend(META)
    for row in projects['html_table'][1:]:
        row.extend(evidence[row[1]])
    stage=aux[1]
    by_permit={r[3]:r[8:] for r in actions[1:]}
    capacity=prior.read('capacity')
    stage['note']+=' Atlas、AUS02有案卷关联；Boca、Evolve经外部交叉；Midas案卷仅证实先进计算。'
    stage['html_table']=[stage['headers']+META,
                         *[r+by_permit[c['许可号']] for r,c in zip(stage['rows'],capacity)]]
    def extend(book):
        native(book,data,items)
        for spec in (projects,stage):
            sh=book[spec['sheet']]
            column=sh.max_column+2
            for i,row in enumerate(spec['html_table'],1):
                for j,value in enumerate(row[-len(META):],column):
                    cell=sh.cell(i,j,value)
                    cell.font=prior.Font(name='微软雅黑',size=10,color='003296')
                    cell.alignment=prior.Alignment(wrap_text=True,vertical='center')
                    if isinstance(value,str) and value.startswith('https://'):
                        cell.hyperlink=value.split(' | ')[0]
                    sh.column_dimensions[cell.column_letter].width=32
        prior.book_tab(book,'R4.1新增原件核查',added)


    states=as_table('state_comparison')
    pa=as_table('pa_tracker_summary',prior.DATA)
    for row in pa[1:]:
        row[3:8]=map(int,row[3:8])
    raw=as_table('verified_additions',R4)
    aindex={r['档案主号']:r for r in prior.read('association',DATA)}
    added=[raw[0]+META]
    for row in raw[1:]:
        row[-2:]=[source(v) for v in row[-2:]]
        record=aindex.get(row[0].split(' / ')[0])
        fallback=next((r[11:16] for r in data['cohort'][1:] if r[1]==row[0]),None)
        added.append(row+([links(record[k]) for k in META] if record else fallback))
    prior.build_workbook(aux,water,air,states,pa,output=prior.OUT/f'{prior.STEM}_{VERSION}.xlsx',extend=extend)
    write('verified_additions',added)
    write('air_decisions',air)
    pa_note='DEP于11月10日签发Falls二期09-0261A；11月28日公报是同一决定。12月4日协议为另一个阶段。本轮对宾州及所列地方样本尚未取得州级连续可比系列。'
    prior.make_html(items+aux,water,air,states,pa,version=VERSION,tables=write,main_count=len(items),
                    aux_extra=[('得州固定组逐案追踪','10月19/21日索引；按档案号追踪；未核到的结果不填零。',data['cohort'],()),
                               ('得州新增原件与排除项','两件已核发证或登记及撤回、在审与排除项。',added,()),
                               ('宾州决定、公告与GRID签约',pa_note,as_table('pa_decisions'),()),
                               ('检索覆盖与数据缺口','连续全州序列与待审存量仍缺可对照的官方历史清单。',as_table('coverage'),())])


if __name__=='__main__':
    main()
