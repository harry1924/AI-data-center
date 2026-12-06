"""Build R3 HTML, native Excel and CSV. R1 PowerPoint is outside this build."""
from copy import deepcopy
from datetime import date
from html import escape
import csv
from urllib.parse import urlsplit

from openpyxl import Workbook
from openpyxl.chart.label import DataLabel, DataLabelList
from openpyxl.chart.axis import DateAxis
from openpyxl.chart.data_source import AxDataSource, NumData, NumRef, NumVal, StrRef, StrData, StrVal
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import to_excel

from build import worksheet
from build_r2 import (BASE, OUT, STEM, NA, COLORS, add_chart, csv_text, format_tab,
                      legend, specs as r2_specs, svg as r2_svg)
from build_charts import _line, _text, _rich

DATA = BASE / 'data/r3'
OLD = BASE / 'data/r2'
PAUSE = date(2026,9,21)
REOPEN = date(2026,11,13)
START = date(2025,1,1)
END = date(2026,12,6)
VERSION = 'R3.1'
OUTPUT_XLSX = OUT / f'{STEM}_{VERSION}.xlsx'
INTERVAL_NOTE = '分组中位数仅描述样本；阴影为政策节点区间，未逐案确认全程停办。'
PA_NOTE = '保留官方原始记录，空ID待提交事项存在相同字段行；记录数不等于独立许可证数，不据此计算审批完成率。'
VALUE_ONLY = dict(showCatName=False, showSerName=False, showLegendKey=False, showPercent=False,
                  showBubbleSize=False, showLeaderLines=False)
WATER = '11月2日快照仍为暂停的15项施工雨水和2项废水授权，截至11月13日均恢复有效。'

def read(name, parent=DATA):
    with (parent/f'{name}.csv').open(encoding='utf-8-sig', newline='') as file:
        return list(csv.DictReader(file))

def write(name, rows):
    (DATA/f'{name}.csv').write_text(csv_text(rows), encoding='utf-8-sig')

def number(cell):
    return float(cell) if cell else None

def project_rows():
    records={r['去重键']:r for r in read('air')}
    rows=[]
    for extra in read('project_review'):
        r=records[extra['项目键']]
        received=date.fromisoformat(r['收件日'])
        decided=date.fromisoformat(r['决定日'])
        days=(decided-received).days
        wait=(decided-REOPEN).days if decided>=REOPEN else None
        group=0 if extra['项目键'] in ('GALAXY','BURR11') else 1 if extra['项目键'] in ('POOLSIDE','NOLAN') else 3 if extra['项目键']=='TX-ABI1' else 2
        rows.append(dict(label=extra['图轴标签'],name=r['项目'], received=received,decided=decided,
                         days=days,wait=wait,group=group,kind=r['类别'],permit=r['许可号'],
                         use=extra['用途或范围'],evidence=extra['证据层级'],rush=extra['加急状态'],sources=r['来源ID']))
    return rows

def interval_svg(projects):
    left,right,top,bottom=124,547,133,346
    def x(d):
        return left+(d-START).days/(END-START).days*(right-left)
    items=[_text(300,23,'得州发电空气许可收件至决定｜已核样本','title'),
           *legend(zip(['前原件 n=2 中位20.5','前辅助 n=2 中位3.5','后标准 n=5 中位85','个案扩建 n=1'],COLORS)),
           _text(left,118,'空心收件 · 实心决定 · 右端为日历天',anchor='start'),
           f'<rect x="{x(PAUSE):.2f}" y="{top}" width="{x(REOPEN)-x(PAUSE):.2f}" height="{bottom-top}" fill="#F9EBDF"/>',
           _text(x(PAUSE)-4,102,'09-21暂停指令',anchor='end'),
           _text(x(REOPEN)+4,119,'11-13恢复通知',anchor='end')]
    for i,d in enumerate((PAUSE,REOPEN)):
        pos=x(d)
        items.append(f'<line x1="{pos:.2f}" x2="{pos:.2f}" y1="{top-8}" y2="{bottom}" stroke="#{COLORS[i+1]}" stroke-dasharray="3 3"/>')
    items += [_line(left,bottom,right,bottom,'axis'),_line(left,top,left,bottom,'axis')]
    for i,p in enumerate(projects):
        y=top+(i+0.5)*(bottom-top)/len(projects)
        l,r=x(p['received']),x(p['decided'])
        col=COLORS[p['group']]
        detail=f'{p["name"]} {p["received"]}至{p["decided"]}，用途：{p["use"]}，证据：{p["evidence"]}，加急：{p["rush"]}'
        items.append(_text(left-7,y+4.5,p['label'],anchor='end'))
        items.append(f'<g><title>{escape(detail)}</title><line x1="{l:.2f}" x2="{r:.2f}" y1="{y:.2f}" y2="{y:.2f}" stroke="#{col}" stroke-width="3"/>'
                     f'<circle cx="{l:.2f}" cy="{y:.2f}" r="3" fill="white" stroke="#{col}"/>'
                     f'<circle cx="{r:.2f}" cy="{y:.2f}" r="3" fill="#{col}"/></g>')
        items.append(_text(r+5,y+4.5,p['days'],anchor='start'))
    for d in (START,date(2025,4,1),date(2025,7,1),date(2025,10,1),date(2026,1,1),date(2026,4,1),date(2026,7,1),END):
        a=x(d)
        items.extend([_line(a,bottom,a,bottom+5),_text(a,368,d.strftime('%y-%m'))])
    items.append(_text(184,72,'恢复后5项标准许可于通知后3-7天作出决定',anchor='start'))
    items.append(_text(300,392,INTERVAL_NOTE))
    return wrap_svg('得州发电空气许可收件至决定｜已核样本',items)

def wrap_svg(title,items):
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400" data-report-chart="" aria-label="'+escape(title,quote=True)+'">'+''.join(items)+'</svg>'

def figures():
    pp=project_rows()
    pp_headers=['项目','许可号','许可类型','收件日','决定日','总历时（天）','距恢复通知（天）','用途','证据层级','加急状态','来源ID']
    pp_table=[[p['name'],p['permit'],p['kind'],str(p['received']),str(p['decided']),p['days'],p['wait'],p['use'],p['evidence'],p['rush'],p['sources']] for p in pp]
    pp_xlsx=[]
    for p in pp:
        group=[None]*4
        group[p['group']]=p['days']
        pp_xlsx.append([f"{p['label']} {p['days']}天",to_excel(p['received']),*group,*[p[k] for k in ('received','decided','days','wait','kind','use','evidence','rush','sources')]])
    cap=read('capacity')
    cap_rows=[[r['图轴标签'],*[number(r[key]) for key in ('案卷主值MW','既有授权MW','核实净增MW','工况或外送上限MW')],
              *[r[k] for k in ('决定日','容量定义','项目阶段','来源ID')]] for r in cap]
    capacity=dict(id='capacity',sheet='得州发电容量',title='得州配套发电容量｜七件案卷',unit='兆瓦',kind='bar',max=3000,step=600,
                  headers=['项目及主值定义','案卷主值','既有授权','核实净增','工况或净送上限','决定日','容量定义','项目阶段','来源ID'],rows=cap_rows,series=4,
                  finding='ABI-1同址净增1873兆瓦；Evolve同一绿地场址净增1605兆瓦。其余主值按案卷定义呈现，跨项目不加总。',
                  note='Atlas 439为最大同时运行名义值，386为净外送上限；Boca为全场额定汇总；AUS02的516与350分别为潜在与文件列示的工况最大。发电侧指标均不代表园区IT负荷、实测负荷或已通电情况。',
                  source=[('ABI-1技术审查','https://records.tceq.texas.gov/cs/idcplg?IdcService=TCEQ_EXTERNAL_SEARCH_GET_FILE&Rendition=Web&dID=10265116&searchType=External#page=1'),
                          ('Evolve绿地技术审查',read('technical_sources')[4]['URL'])])
    power=deepcopy(r2_specs()[-1])
    power.update(sheet='ERCOT大负荷',title='ERCOT大负荷通电与用电｜截至2026年10月',subtitle='原报告11月17日发布；观测期截至选前10月',
                 finding='8-10月获准负荷均为9456兆瓦；10月各大负荷非同时月内峰值合计5115兆瓦，较9月增加983兆瓦。',
                 headers=['观测月','已获准通电','各负荷非同时峰值之和'])
    projects=dict(id='projects',sheet='得州许可区间',title='得州发电空气许可收件至决定｜已核样本',unit='天',kind='bar',
                  headers=['项目及总历时','收件日（日期轴定位）','恢复前原件','恢复前辅助','恢复后标准','个案扩建',
                           '收件日','决定日','总历时（天）','距恢复通知（天）','许可类型','用途','证据层级','加急状态','来源ID'],
                  rows=pp_xlsx,series=5,max=to_excel(END),step=90,custom_svg=interval_svg(pp),html_table=[pp_headers,*pp_table],
                  finding='恢复后五项标准许可为此前积压案件，距11月13日恢复通知3至7天发出决定，全程63至106天。',
                  note='三组历时中位数依次为20.5、3.5、85天，仅描述样本。Galaxy为柴油备用，Boca及Evolve为连续供电，二手案例的加急状态未核。总历时含暂停期及其他等待。阴影标示政策节点之间的区间；项目个别审查是否全程停办尚未逐案确认。',
                  source=[('TCEQ空气许可查询','https://www.tceq.texas.gov/permitting/air/air_status_permits.html'),
                          ('恢复通知','https://www.texastribune.org/2026/11/17/tceq-environmental-data-center-permits-resume/')])
    return [projects,capacity,power]

def attach_chart(book,s):
    sheet=add_chart(book,s)
    sheet.title=s['sheet']
    chart=sheet._charts[0]
    full_title=s['title']+f'（{s["unit"]}）'
    if s['id']=='energization':
        full_title='ERCOT大负荷（兆瓦）｜截至2026年10月'
    chart.title.tx.rich=_rich(8.7, full_title,'ctr')
    # Retarget formula references after assigning the user-visible tab name.
    label_col=len(s['headers'])+1 if s['id']=='energization' else 1
    labels=[(row[0][2:] if s['id']=='energization' else row[0]) for row in s['rows']]
    if s['id']=='energization':
        dates=[date.fromisoformat(row[0]+'-01') for row in s['rows']]
        sheet.cell(1,label_col,'图轴月份（日期）')
        for i,month in enumerate(dates,2):
            sheet.cell(i,label_col,month).number_format='yy-mm'
        previous=chart.x_axis
        chart.x_axis=DateAxis(axId=previous.axId,crossAx=previous.crossAx,axPos='b',
                              scaling=previous.scaling,spPr=previous.spPr,txPr=previous.txPr,
                              majorTickMark='out',minorTickMark='none',numFmt='yy-mm',
                              baseTimeUnit='months',majorTimeUnit='months',majorUnit=3)
        chart.x_axis.scaling.min=to_excel(dates[0])
        chart.x_axis.scaling.max=to_excel(dates[-1])
    last=len(labels)+1
    label_letter=get_column_letter(label_col)
    prefix=f"'{sheet.title}'!"
    for j,ser in enumerate(chart.series):
        letter=get_column_letter(j+2)
        category_ref=f'{prefix}${label_letter}$2:${label_letter}${last}'
        if s['id']=='energization':
            ser.cat=AxDataSource(numRef=NumRef(f=category_ref,numCache=NumData(
                formatCode='yy-mm',ptCount=len(dates),
                pt=[NumVal(idx=i,v=to_excel(month)) for i,month in enumerate(dates)])))
        else:
            ser.cat=AxDataSource(strRef=StrRef(f=category_ref,strCache=StrData(
                ptCount=len(labels),pt=[StrVal(idx=i,v=label) for i,label in enumerate(labels)])))
        ser.val.numRef.f=f'{prefix}${letter}$2:${letter}${last}'
        ser.tx.strRef.f=f'{prefix}${letter}$1'
        ser.tx.strRef.strCache=StrData(ptCount=1,pt=[StrVal(idx=0,v=s['headers'][j+1])])
    for ser in chart.series:
        ser.val.numRef.numCache.formatCode='General' if s['id']=='capacity' else '0'
    if s['id']=='projects':
        chart.grouping='stacked'
        chart.overlap=100
        chart.y_axis.scaling.min=to_excel(START)
        chart.y_axis.numFmt='yy-mm'
        chart.y_axis.dispUnits=None
        # Renderers disagree about deleted native legend entries for stacked bars.
        # Four adjacent sheet cells supply the legend without a spacer entry.
        chart.legend=None
        first=chart.series[0]
        first.graphicalProperties=GraphicalProperties(noFill=True)
        first.graphicalProperties.line.noFill=True
        for j,ser in enumerate(chart.series[1:]):
            ser.graphicalProperties.solidFill=COLORS[j]
        for row in range(2,last+1):
            sheet.cell(row,2,f'=G{row}').number_format='yyyy-mm-dd'
            sheet.cell(row,9,f'=H{row}-G{row}')
            for j,value in enumerate(s['rows'][row-2][2:6],3):
                if value is not None:
                    sheet.cell(row,j,f'=I{row}')
            if s['rows'][row-2][9] is not None:
                sheet.cell(row,10,f'=H{row}-DATE(2026,11,13)')
    if s['id']=='capacity':
        for i,row in enumerate(s['rows'],2):
            if row[3] is not None:
                sheet.cell(i,4,f'=B{i}-C{i}')
        chart.dataLabels=DataLabelList(showVal=True,dLblPos='outEnd',numFmt='General',**VALUE_ONLY)
    if s['id']=='energization':
        for ser in chart.series:
            ser.dLbls=DataLabelList(showVal=False,**VALUE_ONLY,
                                    dLbl=[DataLabel(idx=last-2,showVal=True,dLblPos='t',numFmt='0',**VALUE_ONLY)])
    format_tab(sheet)
    chart_y=6 if s['id']=='projects' else 5
    chart_x=len(s['headers'])+3
    col=get_column_letter(chart_x)
    note_right=get_column_letter(chart_x+7)
    chart.anchor=f'{col}{chart_y}'
    notes={
        'projects':['R3历史子集 · 9月21日暂停指令 · 11月13日恢复通知（2026年）',
                    '历时中位数：恢复前原件20.5天，辅助3.5天，恢复后标准85天',
                    '历史五案含不同关联等级；不含后增SMS与Kilby。通知至决定3–7天。','分组中位数仅描述样本；HTML阴影对应两项政策节点，未逐案确认全程停办。'],
        'capacity':['单位兆瓦 · 主值定义与阶段见同表明细','ABI-1：2582 − 709 = 1873；Evolve：1605 − 0 = 1605',
                    'Atlas净外送386；AUS02工况最大350'],
        'energization':['单位兆瓦 · 报告于11月17日发布；最新观测为2026年10月',
                        '10月末值：已获准通电9456；各负荷非同时峰值之和5115',
                        '大负荷含非数据中心；各个峰值相加未要求同时发生'],
    }
    for i,note in enumerate(notes[s['id']],1):
        sheet.merge_cells(f'{col}{i}:{note_right}{i}')
        cell=sheet[f'{col}{i}']
        cell.value=note
        cell.font=Font(name='微软雅黑',size=10,color='003296',bold=i==1)
        cell.alignment=Alignment(vertical='center',wrap_text=True)
        cell.fill=PatternFill('solid',fgColor='EEF4FA')
        sheet.row_dimensions[i].height=23
    if s['id']=='projects':
        for j,name in enumerate(s['headers'][2:6]):
            start=chart_x+j*2
            sheet.merge_cells(start_row=5,start_column=start,end_row=5,end_column=start+1)
            cell=sheet.cell(5,start,f'■ {name}')
            cell.font=Font(name='微软雅黑',size=10,bold=True,color=COLORS[j])
    # Keep printed chart and its annotations together at readable scale.
    sheet.print_area=f'{col}1:{note_right}20'
    return sheet

def supporting():
    water=read('water',OLD)
    wet=[]
    for r in water:
        kind='混凝土生产相关一般许可（废水）' if r['授权号'].startswith('TXG') else '施工雨水'
        wet.append([r['授权号'],kind,r['原覆盖始日'],r['授权地点名'],r['RN'],r['去重键'],r['暂停快照'],'SUSPENDED',r['有效快照'],'ACTIVE',None,
                    r['暂停快照页'],r['有效快照页'],'R3-01 R3-02 R3-03'])
    water_table=[['授权号','类别','原覆盖始日','场址','RN','去重键','暂停快照日','暂停快照状态','已有效快照日','已有效快照状态','精确恢复日','暂停快照页','已有效快照页','来源ID'],*wet]
    air_rows=[]
    for r in read('air'):
        if r['决定日'] and '2026-11-04'<=r['决定日']<='2026-12-06' and r['动作']!='加密电源许可':
            air_rows.append([r['决定日'],r['项目'],r['许可号'],r['类别'],r['动作'],r['来源ID']])
    air_table=[['决定日','项目','许可号','类别','动作','来源ID'],*sorted(air_rows)]
    write('water_states',water_table)
    write('air_decisions',air_table)
    return water_table,air_table

def book_tab(book,title,rows):
    s=book.create_sheet(title)
    for row in rows:
        s.append([x if x is not None and x!='' else NA for x in row])
    format_tab(s)
    return s

def build_workbook(items,water,air,others,pa, output=None, extend=None):
    book=Workbook()
    info=book.active
    info.title='R3说明'
    info.append(['图表和表格','核查口径'])
    for s in items:
        info.append([s['title'],s['finding']+s['note']])
        attach_chart(book,s)
    info.append(['水务快照',WATER+'两项废水属于混凝土生产一般许可。精确恢复日留缺。'])
    info.append(['宾州GRID快照',PA_NOTE])
    format_tab(info)
    info.column_dimensions['B'].width=86
    for i in range(2,7):
        info.row_dimensions[i].height=56
    book_tab(book,'水务快照R3',water)
    book_tab(book,'空气决定R3',air)
    book_tab(book,'其他州复核R3',others)
    pa_sheet=book_tab(book,'宾州GRID快照',pa)
    note_row=len(pa)+2
    pa_sheet.merge_cells(start_row=note_row,start_column=1,end_row=note_row,end_column=len(pa[0]))
    pa_cell=pa_sheet.cell(note_row,1,PA_NOTE)
    pa_cell.font=Font(name='微软雅黑',size=10,color='003296')
    pa_cell.alignment=Alignment(wrap_text=True,vertical='center')
    pa_sheet.row_dimensions[note_row].height=28
    padata=read('pa_tracker_permits')
    book_tab(book,'宾州跟踪器事项', [list(padata[0]),*[list(r.values()) for r in padata]])
    combined=[['来源ID','机构','文件','URL','定位']]
    for name,parent in [('来源',BASE/'data'),('sources',OLD),('technical_sources',DATA)]:
        for record in read(name,parent):
            combined.append([record[k] for k in combined[0]])
    write('source_index',combined)
    book_tab(book,'R3来源索引',combined)
    for name,title,parent in [('air','空气案卷R3',DATA),('technical_sources','技术及快照源R3',DATA),
                              ('ercot','ERCOT原始R3',DATA),('sources','既有R2来源',OLD)]:
        recs=read(name,parent)
        book_tab(book,title,[list(recs[0]),*[list(r.values()) for r in recs]])
    for name in ('50州','事件','项目','来源','检索结果','ERCOT问卷'):
        s=worksheet(book,name)
        s.sheet_view.zoomScale=100
        s.sheet_view.showGridLines=False
    if extend: extend(book)
    book.save(output or OUTPUT_XLSX)

def html_table(rows):
    def cell(value):
        if value is None or value=='':
            return '缺失'
        value=str(value)
        if value.startswith(('http://','https://')):
            return ' · '.join(
                f'<a href="{escape(u,quote=True)}">{escape(urlsplit(u).netloc)}</a>'
                for u in value.split(' | ')
            )
        return escape(value)
    head=''.join(f'<th>{cell(c)}</th>' for c in rows[0])
    body=''.join('<tr>'+''.join(f'<td>{cell(c)}</td>' for c in row)+'</tr>' for row in rows[1:])
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'

def make_html(items,water,air,others,pa, version=VERSION, tables=None, aux_extra=(), main_count=None):
    template=(BASE/'gallery_template.html').read_text()
    template=template.replace('美国数据中心选后审批变化图集',f'美国数据中心选后审批变化 {version}')
    template=template.replace('2026-11-04至2026-12-06 · 北京时间','得州优先 · 2026-11-04至2026-12-06（北京时间截点）')
    template=template.replace('</style>','.scroll{overflow:auto} table{border-collapse:collapse;width:100%;background:white} th,td{padding:6px 9px;text-align:left;border-bottom:1px solid #dce6ef} th{background:#e9f0fb;color:#003296} .aux{margin:18px 0} .card:first-child{grid-column:1/-1; max-width:1060px; width:calc(100% - 14px); justify-self:center} </style>')
    cards=[]
    for s in items:
        table=s.get('html_table',[s['headers'],*s['rows']])
        (tables or write)(f'chart_{s["id"]}',table)
        csv_data=csv_text(table)
        graphic=s.get('custom_svg') or r2_svg(s)
        if s['id']=='energization':
            subtitle=_text(300,79,'含非数据中心；11月17日发布，观测截至选前10月')
            graphic=graphic.replace('</svg>',subtitle+'</svg>')
        elif s['id']=='capacity':
            caption=_text(582,393,'Atlas为净送；AUS02为工况',anchor='end')
            graphic=graphic.replace('</svg>',caption+'</svg>')
        links=' · '.join(f'<a href="{escape(url,quote=True)}">{escape(label)}</a>' for label,url in s['source'])
        cards.append(f'<article class="card" id="{s["id"]}">{graphic}<div class="actions"><button data-action="download">下载 PNG</button> <button data-action="copy">复制图片</button> <button data-action="data">下载 CSV</button><output aria-live="polite"></output></div><details><summary>结论、来源与口径</summary><p>{escape(s["finding"])}</p><p>{escape(s["note"])}</p><p>{links} · 申万宏源研究</p>{html_table(table)}</details><script type="text/plain" class="csv">{escape(csv_data,quote=False)}</script></article>')
    aux=[
        ('水务授权的两次快照',WATER+' 10月19日或21日为有关暂停函日期；确切恢复日待核。两项废水均为混凝土生产相关一般许可。',water,('暂停函','11月2日快照','11月13日快照')),
        ('得州空气许可逐日决定','仅列有明确日期的空气决定。分列许可类别；若有分级字段，关联依据与动作原件分别提供。',air,()),
        ('其他州复核','宾州12月4日首批4项有约束力GRID协议落地。既有地方批准与有条件进入滚动审查分别记载。州外进展不能换算成同口径审批提速。',others,()),
        ('宾州四个签约场址的既有审查阶段','DEP 12月3日跟踪器的六个项目或分期合计75条事项记录，包括40条Issued、12条Pending、22条Not Yet Submitted与1条On Hold。这些是签约前的状态。重复许可号可能对应不同申请动作，实际决定日和签约后的变化未覆盖。'+PA_NOTE,pa,()),
    ]
    aux.extend(aux_extra)
    technical=read('technical_sources')
    blocks=[]
    for title,detail,table,labels in aux:
        cites=' · '.join(f'<a href="{escape(row["URL"],quote=True)}">{label}</a>' for label,row in zip(labels,technical))
        if title.startswith('其他州'):
            if 'URL' in table[0] or '来源' in table[0]:
                cites=' · '.join(f'<a href="{escape(str(r[-1]),quote=True)}">{escape(str(r[0]))}</a>' for r in table[1:] if str(r[-1]).startswith('https://'))
        if title.startswith('宾州'):
            cites='<a href="https://gis.dep.pa.gov/DataCenterPermitTracker/">PA DEP跟踪器</a>'
        blocks.append(f'<details class="aux"><summary>{title}</summary><p>{detail} {cites}</p>{html_table(table)}</details>')
    if main_count is not None:
        extra_cards = '<details open class="aux"><summary>辅助图｜项目区间、发电容量与选前通电背景</summary><section class="secondary">' + ''.join(cards[main_count:]) + '</section></details>'
        template=template.replace('</main>', '</main>'+extra_cards)
        template=template.replace('</style>', '.secondary{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(390px,100%),1fr))}</style>')
        template=template.replace('cards = [...main.querySelectorAll(".card")]', 'cards = [...document.querySelectorAll(".card")]')
        cards=cards[:main_count]
    template=template.replace('</main>','</main>'+''.join(blocks)).replace('%%CARDS%%','\n'.join(cards))
    template=template.replace("  card.querySelector('[data-action=download]').onclick",'''  card.querySelector('[data-action=data]').onclick = () => {
    const value = document.createElement("textarea");
    value.innerHTML = card.querySelector(".csv").textContent;
    save(new Blob(["\\uFEFF",value.value],{type:"text/csv;charset=utf-8"}),card.id+".csv");
  };
  card.querySelector('[data-action=download]').onclick''')
    (OUT/f'{STEM}.html').write_text(template,encoding='utf-8')

if __name__=='__main__':
    items=figures()
    water,air=supporting()
    records=read('other_states') if (DATA/'other_states.csv').exists() else read('other_states',OLD)
    states=[list(records[0]),*[list(r.values()) for r in records]]
    pa_rows=read('pa_tracker_summary')
    pa=[list(pa_rows[0]),*[[int(v) if k in ('事项记录','Issued','Pending','Not Yet Submitted','On Hold') else v
                          for k,v in row.items()] for row in pa_rows]]
    build_workbook(items,water,air,states,pa)
    make_html(items,water,air,states,pa)
