"""Build R6's auditable year-to-date series on the R5 report and workbook styles."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, timedelta
from html import escape
import json

from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.label import DataLabel
from openpyxl.chart.legend import LegendEntry
from openpyxl.utils.datetime import to_excel

import build_r5 as r5

p = r5.prior
DATA = p.BASE/'data/r6'
START = date(2026,1,1)
END = date(2026,12,6)
PAUSE = date(2026,9,21)
ELECTION = date(2026,11,3)
RESTORE = date(2026,11,13)
GROUPS = r5.GROUPS
GRADES = ('案卷直证','外部交叉')
SERIES = ('已核供电空气许可',*GROUPS[1:])
FIELDS = ['决定日','项目','申请人','档案号','动作分类','关联等级','关联依据','许可范围','动作原件','交叉依据',
          'RN','项目号','决定动作','收件日','发函日','归档日','公告日','去重键','来源批次']


def write(name, rows):
    (DATA/f'{name}.csv').write_text(p.csv_text(rows), encoding='utf-8-sig')


def table(file):
    records=r5.prior.read(file,DATA)
    return [list(records[0]),*[list(r.values()) for r in records]]


def evidence():
    inherited={x['主许可号']:x for x in p.read('november_metadata',DATA)}
    rows=[]
    for old in r5.evidence()[1:]:
        a=inherited[old[3].split(' / ')[0]]
        row=dict(zip(FIELDS,old))
        row.update(a)
        row['来源批次']='R5原11件'
        rows.append(row)
    rows.extend({**a,'来源批次':'R6新增核验'} for a in p.read('new_actions',DATA))
    seen=set()
    for row in rows:
        # Where the official PDF does not expose internal identifiers, use the permit
        # group as a fallback. It never turns a multi-permit decision into several rows.
        facility=row.get('RN') or row['项目']
        case=row.get('项目号') or row['档案号']
        key=' / '.join((facility,case,row['决定动作'],row['决定日']))
        assert key not in seen,key
        seen.add(key)
        row['去重键']=key
        for key in ('决定日','收件日','发函日','归档日','公告日'):
            if row.get(key):
                date.fromisoformat(row[key])
    rows.sort(key=lambda r:(r['决定日'],r['档案号']))
    assert sum(r['来源批次']=='R5原11件' and r['动作分类'] in GROUPS for r in rows)==9
    return rows


def selected(row,grade):
    return row['动作分类'] in GROUPS and row['关联等级'] in GRADES and (grade=='all' or grade==row['关联等级'])


def periods(mode):
    if mode in ('daily','annual_daily'):
        start,end=(RESTORE,r5.END) if mode=='daily' else (START,END)
        return [(d,d) for d in (start+timedelta(days=i) for i in range((end-start).days+1))]
    a=START
    result=[]
    while a<=END:
        if mode=='weekly':
            next_=a+timedelta(days=7-a.weekday())
        else:
            next_=date(a.year+(a.month==12),a.month%12+1,1)
        result.append((a,min(END,next_-timedelta(days=1))))
        a=next_
    return result


def summarize(records,mode,grade):
    result=[]
    for a,b in periods(mode):
        matches=[r for r in records if str(a)<=r['决定日']<=str(b) and selected(r,grade)]
        counts=Counter(r['动作分类'] for r in matches)
        result.append([str(a),str(b),*[counts[g] or None for g in GROUPS],len(matches) or None,
                       '已见决定；全量未知' if matches else '覆盖待核',
                       ' | '.join(r['去重键'] for r in matches)])
    return [['期初','期末',*SERIES,'已核合计','覆盖','逐案去重键'],*result]


def year_svg(title, rows, mode, grade, upper):
    if mode=='daily':
        return r5.daily_svg(title,[[a,*d[:3],d[3],d[4]] for a,_,*d in rows])
    l,r,t,b=27,594,86,373
    span=(END-START).days+1
    def x(d):
        return l+(r-l)*(d-START).days/span
    def ypos(v):
        return b-(b-t)*v/upper
    legend=(SERIES if grade=='all' else (f'{grade}供电许可',*SERIES[1:]))
    body=r5.legend(legend,r5.COLORS,coverage=True)
    max_tick=int(upper)
    step=2 if max_tick>6 else 1
    body+=r5.axes(l,r,t,b,range(0,max_tick+1,step),upper,'件')
    for d,label,dy,dx,align in [(PAUSE,'9-21 暂停',14,-5,'end'),
                                 (ELECTION,'11-03 中选',14,-4,'end'),
                                 (RESTORE,'11-13 通知',37,-4,'end')]:
        xx=x(d)
        label_x=xx+dx
        if mode=='monthly' and d==RESTORE:
            # The line stays on the actual notification day. Keep its caption
            # to the left of the whole November bar, independent of the filter.
            label_x=x(date(2026,11,1))-3
        body.extend([r5.line(xx,t,xx,b,r5.GRAY,1.32,'event','stroke-dasharray="4 4"'),
                     r5.text(label_x,t+dy,label,align)])
    for a,z,*vals in rows:
        lo,hi=map(date.fromisoformat,(a,z))
        left,right=x(lo),x(hi+timedelta(days=1))
        mid=(left+right)/2
        if vals[3] is None:
            item=r5.text(mid,b-7,'×') if mode=='monthly' else (
                f'<path data-chart-role="coverage" d="M{mid-1.6:.2f} {b-10}l3.2 3.2m0 -3.2l-3.2 3.2" stroke="#{r5.BLUE}" stroke-width="1.15"><title>{a} 至 {z} 覆盖待核</title></path>')
            body.append(item)
            continue
        shapes=[]
        h=0
        for value,color in zip(vals,r5.COLORS):
            if value:
                width=(right-left)*.68
                shapes.append(r5.rect(mid-width/2,ypos(h+value),width,ypos(h)-ypos(h+value),color))
                h+=value
        shapes.append(r5.text(mid,ypos(h)-6,h))
        body.append(f'<a href="#period-{mode}-{a}" data-period="{mode}-{a}"><title>{a} 至 {z} 已核 {h} 件</title>'
                    +''.join(shapes)+'</a>')
    # Month text is centered in the observed part of each month; ticks are month boundaries.
    for a,z in periods('monthly'):
        p0=x(a)
        center=(p0+x(z+timedelta(days=1)))/2
        body.extend([r5.line(p0,b,p0,b+5,role='tick'),r5.text(center,396,f'{a.month:02d}')])
    return r5.svg(title,body)


def views(records, *, case_distribution=False):
    result={}
    for mode,desc in (('weekly','周度'),('monthly','月度'),('daily','11月日度')):
        maximum=max(row[5] or 0 for row in summarize(records,mode,'all')[1:])
        upper=max(2,maximum)+0.9
        for grade in ('all',*GRADES):
            title=f'2026年得州已核数据中心许可及登记（{desc}）'
            # The local daily frame is the full underlying 11/13–23 slice.
            display='得州11月恢复后已核许可及登记' if mode=='daily' else title
            if case_distribution and mode=='daily':
                display='得州11月恢复后已核许可及登记案例'
            if case_distribution and mode!='daily':
                display=f'2026年得州已核许可案例时间分布（{desc}）'
            if grade!='all':
                display+=f' · {grade}'
            data=summarize(records,mode,grade)
            graphic=year_svg(display,data[1:],mode,grade,upper)
            result[mode,grade]=(display,data,graphic)
    return result


def html(records, charts, figs, water, states, pa, *, version="R6", write_chart=write, summary="", coverage_extra=""):
    name,weekly,svg=charts['weekly','all']
    note='周一为周起。首周从1月1日截断，末周截至12月6日。计数口径为新增/修订授权及登记确认，纯文书更正另列。柱为已核下限，×代表无可核正值且覆盖待核。11月3日为选举；11月13日为恢复通知。各类与证据可切换，下载反映当前视图。11月日度仅涵盖11月13-23日；全年逐日底表为 annual_daily.csv。'
    total=sum(selected(r,'all') for r in records)
    finding=summary or f'2026年截至12月6日核实{total}次签发或登记，其中原11月九件可单独对账。'
    first=r5.Figure('annual','得州全年周度',name,'件',SERIES,r5.COLORS,weekly[1:],svg,
                   finding,note,
                   (('TCEQ历史状态','https://www.tceq.texas.gov/permitting/air/air_status_permits.html'),
                    ('TCEQ案卷','https://records.tceq.texas.gov/'),('恢复审查',r5.TRIBUNE)))
    controls='<div class="annual-controls"><label>频率 <select id="annual-frequency"><option value="weekly">全年周度</option><option value="monthly">全年月度</option><option value="daily">11月日度</option></select></label> <label>关联证据 <select id="annual-grade"><option value="all">全部已核</option><option>案卷直证</option><option>外部交叉</option></select></label></div>'
    details=[]
    for mode in ('weekly','monthly'):
        for a,b in periods(mode):
            raw=[r for r in records if str(a)<=r['决定日']<=str(b) and selected(r,'all')]
            if raw:
                details.append(f'<details class="case-day" id="period-{mode}-{a}"><summary>{a} 至 {b}</summary>'
                               +p.html_table([FIELDS,*[[r.get(k,'') for k in FIELDS] for r in raw]])+'</details>')
    extra='<details class="aux" id="annual-evidence"><summary>按周或月核对决定原件</summary>'+''.join(details)+'</details>'
    for title,file in [('年度检索日志','search_log'),('边界和待核案卷','excluded')]:
        extra+=f'<details class="aux"><summary>{title}</summary>'+p.html_table(table(file))+'</details>'
    extra+=coverage_extra
    raw=[FIELDS,*[[r.get(k,'') for k in FIELDS] for r in records]]
    r5.html_gallery([first,*figs],raw,water,states,pa,version=version,first_table=weekly,
                    write_chart=lambda key,rows:write_chart(key,rows) if key=='chart_annual' else None,
                    evidence_title='逐日决定原件及R5原11件对账',extra=extra)
    path=p.OUT/f'{p.STEM}.html'
    payload={f'{mode}:{grade}':{'svg':sv,'csv':p.csv_text(rows),'table':p.html_table(rows)} for (mode,grade),(_,rows,sv) in charts.items()}
    src=path.read_text()
    src=src.replace('id="annual">','id="annual">'+controls,1)
    if summary:
        src=src.replace('</header>',f'<p class="case-coverage">{escape(summary)}</p></header>',1)
    src=src.replace('await figurePng(svg), card.dataset.filename','await figurePng(card.querySelector("svg")), card.dataset.filename')
    src=src.replace('"image/png":figurePng(svg)','"image/png":figurePng(card.querySelector("svg"))')
    src=src.replace('</style>','.annual-controls{display:flex;gap:12px;padding:4px 4px 2px;flex-wrap:wrap}.annual-controls select{font:inherit;color:#003296} .case-day{scroll-margin-top:75px}</style>')
    js="""<script>
const annualViews=VIEW_PAYLOAD;
const annual=document.getElementById('annual');
const frequency=document.getElementById('annual-frequency'), grade=document.getElementById('annual-grade');
function refreshAnnual(){
  const view=annualViews[frequency.value+':'+grade.value];
  annual.querySelector('svg').outerHTML=view.svg;
  annual.querySelector('details .scroll').outerHTML=view.table;
  document.querySelectorAll('#annual-evidence tbody tr, #permit-evidence tbody tr').forEach(row=>{
    row.hidden=grade.value!=='all' && row.cells[5].textContent!==grade.value;
  });
  annual.querySelector('.csv').textContent=view.csv.replaceAll('&','&amp;').replaceAll('<','&lt;');
}
frequency.addEventListener('change',refreshAnnual); grade.addEventListener('change',refreshAnnual);
annual.addEventListener('click',e=>{
 const a=e.target.closest('[data-period],[data-permit-date]');
 if(!a)return;
 const whole=document.getElementById(a.dataset.period?'annual-evidence':'permit-evidence');
 const detail=document.getElementById(a.dataset.period?'period-'+a.dataset.period:'permit-'+a.dataset.permitDate);
 if(detail){whole.open=true;detail.open=true;}
});
</script>"""
    src=src.replace('</body>',js.replace('VIEW_PAYLOAD',json.dumps(payload,ensure_ascii=False).replace('</','<\\/'))+'</body>')
    path.write_text(src,encoding='utf-8')


def add_year(book, table_, mode, title):
    """Excel selects weekly or monthly through separate paired worksheets."""
    from openpyxl.chart.error_bar import ErrorBars
    from openpyxl.chart.shapes import GraphicalProperties
    name='得州全年周度' if mode=='weekly' else '得州全年月度'
    data=table_[1:]
    events=((PAUSE,'9-21暂停'),(ELECTION,'11-03中选'),(RESTORE,'11-13通知')) if mode=='weekly' else (
        (PAUSE,'9-21暂停'),(None,'11-03中选'),(RESTORE,'11-03中选、11-13通知'))
    maximum=max(row[5] or 0 for row in data)
    upper=max(2,maximum)+0.9
    headers=['横轴标签',*SERIES,'已核合计','覆盖待核',*[label for _,label in events],'期初','期末','覆盖','逐案去重键']
    rows=[]
    for start,end,*vals in data:
        a,b=map(date.fromisoformat,(start,end))
        label=a if mode=='weekly' else a.strftime('%m')
        heights=[upper*factor if d is not None and a<=d<=b else None for factor,(d,_) in zip((.91,.99,.73),events)]
        rows.append([label,*vals[:4],.06 if vals[3] is None else None,*heights,a,b,*vals[4:]])
    sh=p.book_tab(book,name,[headers,*rows])
    for i,row in enumerate(rows,2):
        sh.cell(i,1).number_format='yyyy-mm-dd' if mode=='weekly' else '@'
        for j in (10,11):
            sh.cell(i,j).number_format='yyyy-mm-dd'
    chart=BarChart()
    chart.grouping='stacked';chart.overlap=100;chart.gapWidth=45
    r5.native_category(chart,sh,rows,3,('mm','days',1) if mode=='weekly' else None)
    if mode=='weekly':
        chart.x_axis.majorTimeUnit='months'
        chart.x_axis.scaling.max=to_excel(END)
    for ser,color in zip(chart.series,r5.COLORS):
        r5.colored_bar(ser,color)
    overlay=LineChart()
    overlay.x_axis=chart.x_axis;overlay.y_axis=chart.y_axis
    overlay.add_data(Reference(sh,min_col=5,max_col=9,min_row=1,max_row=len(rows)+1),titles_from_data=True)
    for s,j in zip(overlay.series,range(5,10)):
        s.cat=chart.series[0].cat
        s.val.numRef=r5.numref(sh,j,[r[j-1] for r in rows])
        s.graphicalProperties.line.noFill=True
        s.marker.symbol='none'
    vals=overlay.series[0]
    vals.dLbls=r5.labels(dLblPos='t',dLbl=[DataLabel(idx=i,showVal=True,dLblPos='t',showCatName=False,
                            showSerName=False,showLegendKey=False,numFmt='0',txPr=r5._rich(8))
                            for i,row in enumerate(rows) if row[4]])
    vals.dLbls.showVal=False
    marker=overlay.series[1].marker
    marker.symbol='x';marker.size=2.5 if mode=='weekly' else 3.5
    marker.graphicalProperties.line.solidFill=r5.BLUE
    for i,series in enumerate(overlay.series[2:]):
        ep=GraphicalProperties()
        ep.line.solidFill=r5.GRAY
        ep.line.prstDash='dash'
        height=upper*(.91,.99,.73)[i]
        series.errBars=ErrorBars(errDir='y',errBarType='minus',errValType='fixedVal',noEndCap=True,val=height,spPr=ep)
        series.dLbls=r5.labels(dLblPos='l')
        series.dLbls.showVal=False
        series.dLbls.showSerName=True
    chart+=overlay
    fake=r5.Figure('annual',name,title,'件',SERIES,r5.COLORS,[],'','','',())
    r5.default_chart(chart,fake)
    r5.set_range(chart,upper,2 if maximum>6 else 1)
    chart.legend.legendEntry=[LegendEntry(idx=i,delete=True) for i in (3,5,6,7)]
    sh.add_chart(chart,'Q2')
    sh.print_area='Q1:Y19'
    return sh


def sheets(records, charts, figs, water, states, pa, *, version="R6", supplements=(), summary=""):
    raw=[FIELDS,*[[r.get(k,'') for k in FIELDS] for r in records]]
    annual_days=summarize(records,'annual_daily','all')
    daily=figs[0]
    _,dr,_=charts['daily','all']
    daily.data=[[a,*d[:3],d[3],d[4]] for a,_,*d in dr[1:]]
    daily.title=charts['daily','all'][0]
    def extend(book):
        info=book.active
        info.title=f'{version}说明'
        ordered=[add_year(book,charts[m,'all'][1],m,charts[m,'all'][0]) for m in ('weekly','monthly')]
        ordered.extend(r5.add_native(book,f) for f in figs)
        for i,sh in enumerate(ordered,1):
            book._sheets.remove(sh)
            book._sheets.insert(i,sh)
        day_rows=[[date.fromisoformat(a),*d] for a,_,*d in annual_days[1:]]
        sh=p.book_tab(book,'年度日底表',[['日期',*annual_days[0][2:]],*day_rows])
        for row in sh.iter_rows(min_row=2,min_col=1,max_col=1):
            row[0].number_format='yyyy-mm-dd'
        sh.auto_filter.ref=sh.dimensions
        for file,title in [('registry_candidates','TCEQ公开登记候选'),('search_log','全年检索日志'),('excluded','未纳入案卷')]:
            p.book_tab(book,title,table(file))
        for file,title in [('duration','历时原始资料'),('cohort','候选组案卷'),('pa_decisions','宾州决定与公告')]:
            p.book_tab(book,title,r5.table(file))
        info.append(['全年周度／月度','日期为当地正式决定日。周一为周起，首尾按研究起点与截点截断。Excel事件就近置于所在周期，HTML以事件实际日定位。'])
        info.append(['主表口径','本轮采用所有已核关联；案卷直证与外部交叉可在事实底表筛选，HTML图例上方可直接切换。没有完备全量决定清单；空期真实值待核。'])
        info.append(['R5原始十一件','R5原9件保留于全年及11月日度主统计。Midas、SMS在逐案对账仍保留；本轮另增核实冬季案卷。'])
        for title,data in supplements:
            sh=p.book_tab(book,title,data)
            sh.auto_filter.ref=sh.dimensions
        if summary:
            info.append(['覆盖验收',summary])
        for f in figs[1:]:
            info.append([f.title,f.finding+' '+f.note])
        p.format_tab(info)
        info.column_dimensions['B'].width=91
        for i in range(2,info.max_row+1):
            info.row_dimensions[i].height=58
        book['空气决定R3'].title='2026决定及原11件对账'
        book['2026决定及原11件对账'].auto_filter.ref=book['2026决定及原11件对账'].dimensions
    p.build_workbook([],water,raw,states,pa,output=p.OUT/f'{p.STEM}_{version}.xlsx',extend=extend)


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('--html-only',action='store_true')
    opts=cli.parse_args()
    records=evidence()
    charts=views(records)
    assert (END-START).days+1==340 and len(periods('weekly'))==49 and len(periods('monthly'))==12
    annual_days=summarize(records,'annual_daily','all')
    write('annual_daily',[['日期',*annual_days[0][2:]],*[[a,*d] for a,_,*d in annual_days[1:]]])
    write('air_decisions',[FIELDS,*[[r.get(k,'') for k in FIELDS] for r in records]])
    for (mode,grade),(_,rows,_) in charts.items():
        suffix={'all':'','案卷直证':'_direct','外部交叉':'_cross'}[grade]
        write(f'{mode}{suffix}',rows)
    write('source_index',[['去重键','决定原件','关联依据链接'],
                          *[[r['去重键'],r['动作原件'],r['交叉依据']] for r in records]])
    write('chart_manifest',[['图表ID','视图','CSV','Excel图表或说明'],
                           ['annual','默认全年周度','weekly.csv','得州全年周度'],
                           ['annual','全年月度','monthly.csv','得州全年月度'],
                           ['annual','11月13-23日局部日度','daily.csv','得州日度许可'],
                           ['年度日底表','2026-01-01至12-06的340行日期底稿','annual_daily.csv','年度日底表'],
                           *[[k,'R5沿用',f'../r5/chart_{k}.csv',sheet]
                             for k,sheet in [('duration','得州许可历时'),('clearance','得州候选结局'),
                                             ('projects','得州历史区间'),('capacity','得州许可容量'),
                                             ('energization','ERCOT通电序列')]]])
    water,_=p.supporting()
    states=r5.table('state_comparison')
    pa=r5.table('pa_tracker_summary',p.DATA)
    for row in pa[1:]:
        row[3:8]=map(int,row[3:8])
    figs=r5.figures(r5.evidence())
    html(records,charts,figs[1:],water,states,pa)
    if not opts.html_only:
        sheets(records,charts,figs,water,states,pa)


if __name__=='__main__':
    main()
