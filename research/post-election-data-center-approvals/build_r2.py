"""Build the R2 HTML and Excel from evidence tables. Does not open the deck."""
from collections import defaultdict
from datetime import date
from html import escape
from io import StringIO
from pathlib import Path
import csv

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.data_source import (AxDataSource, NumData, NumVal, StrData,
                                         StrRef, StrVal)
from openpyxl.chart.axis import DisplayUnitsLabelList, DisplayUnitsLabel
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from build_charts import _line, _text, _rich
from build import worksheet

BASE = Path(__file__).resolve().parent
DATA = BASE / 'data/r2'
OUT = BASE / '成品'
STEM = '选后审批变化_20261206'
COLORS = ('003296', 'E65F5F', '00867D', '7753A2', '476D93', 'BB782B')
NA = '#N/A'

def read(name):
    with (DATA/f'{name}.csv').open(encoding='utf-8-sig', newline='') as file:
        return list(csv.DictReader(file))

def csv_text(rows):
    file = StringIO()
    csv.writer(file, lineterminator='\n').writerows(rows)
    return file.getvalue()

def num(value):
    return float(value) if value else None

def weeks():
    return ['11-13','11-14','11-15','11-16','11-17','11-18','11-19','11-20']

def specs():
    air, water, ercot = map(read, ['air','water','ercot'])
    grouped = defaultdict(list)
    for record in air:
        day=record['决定日']
        if day and record['动作'] in ('初次许可','替换扩建','委员会审批','PBR确认'):
            kind='PBR确认' if record['动作']=='PBR确认' else '空气批准'
            grouped[day[:7]].append((kind,record['去重键']))
    for record in water:
        grouped[record['原覆盖始日'][:7]].append((record['类别'],record['去重键']))
    month_names=[f'{year}-{month:02d}' for year in (2025,2026) for month in range(1,13)]
    monthly=[]
    for month in month_names:
        pairs=grouped[month]
        monthly.append([month, *[sum(kind==c for kind,_ in pairs) or None for c in ('空气批准','PBR确认','施工雨水','废水')],
                        len({key for _,key in pairs}) or None])
    daily=[]
    for short in weeks():
        records=[r for r in air if r['决定日']==f'2026-{short}']
        daily.append([short,
                      sum(r['动作']=='初次许可' for r in records) or None,
                      sum(r['动作']=='替换扩建' for r in records) or None,
                      sum(r['动作']=='PBR确认' for r in records) or None,
                      sum(r['类别']=='施工雨水' and r['有效快照']==f'2026-{short}' for r in water) or None,
                      sum(r['类别']=='废水' and r['有效快照']==f'2026-{short}' for r in water) or None])
    capacities=[]
    durs=[]
    for r in air:
        if r['动作'] in ('初次许可','替换扩建') and r['总授权MW']:
            old,new=num(r['旧授权MW']),num(r['总授权MW'])
            names={'Burr PCXAUS-11':'Burr','Prime AUS02':'Prime AUS02','Evolve / CloudBurst':'Evolve','ABI-1 EGU':'ABI-1',
                   'SpaceX Boca Chica':'Boca Chica','Atlas':'Atlas','Midas':'Midas'}
            capacities.append([r['决定日'][5:]+' '+names.get(r['项目'],r['项目']),new,old,new-old if old is not None else None,None,r['决定日']])
        if r['类别']=='配套发电标准许可' and r['动作']=='初次许可' and r['收件日'] and r['决定日']:
            delta=(date.fromisoformat(r['决定日'])-date.fromisoformat(r['收件日'])).days
            if r['决定日']<'2026-11-04':
                cohort=1 if r['去重键'] in ('POOLSIDE','NOLAN') else 0
            else:
                cohort=2
            names={'Burr PCXAUS-11':'Burr','Galaxy Helios':'Galaxy','Evolve / CloudBurst':'Evolve','SpaceX Boca Chica':'Boca Chica'}
            values=[None]*3
            values[cohort]=delta
            durs.append([names.get(r['项目'],r['项目']),*values,r['收件日'],r['决定日']])
    capacities.sort(key=lambda row:(row[5],row[0]))
    durs.sort(key=lambda row:row[-1])
    s1='https://www.texastribune.org/2026/11/17/tceq-environmental-data-center-permits-resume/'
    s2='https://fractracker.org/2026/11/texas-regulator-restarts-data-center-permitting/'
    s3='https://www.ercot.com/files/docs/2026/11/17/ERCOT-Monthly-Operational-Overview-October-2026.pdf#page=9'
    return [
        dict(id='monthly', title='得州空气发证与水务原覆盖起始月',kind='col',unit='件／个',max=12,step=2,
             headers=['月份','空气批准','按规则确认','施工雨水','废水','去重项目'],rows=monthly,
             source=[('空气案卷及恢复声明',s1),('水务原系统存档',s2)],
             finding='在可核样本内，11月集中出现空气批准，雨水与废水恢复授权的原覆盖起始日主要在更早月份。',
             note='2025年1月至2026年12月按月排列。12月为部分月。空白为该月该类缺少已验证记录，不能当成零。雨水与废水仅统计已恢复的17个授权之原覆盖起始日。去重按月按案卷项目键，已并两条Kilby及Royse相同项目身份；未彻底识别的相邻场址保留独立。空气包括已确认的个案决定、签发及标准许可登记，另列按规则确认。市级建设审批缺少统一可比台账。'),
        dict(id='resumption', title='得州恢复窗口内的环保许可动作',kind='col',unit='件',max=16,step=4,
             headers=['日期','配套发电初次许可','替换扩建','按规则确认','施工雨水恢复','废水恢复'],rows=daily,
             source=[('TCEQ记录及水务存档',s2)],
             finding='11月13日快照确认17个水务授权恢复，随后11月16日至20日的空气样本集中出现新增决定。',
             note='11月13日为已恢复有效快照日，水务原始覆盖日与该日分别登记。按许可动作计，初次配套发电只纳入可核五案。11月14-15日及类别空白为样本无可验证记录。加密项目、运行续期草案、在审加急申请另列原始案卷。图示窗口集中期；完整研究仍至12月6日。'),
        dict(id='capacity', title='配套发电总授权与可核净增容量',kind='bar',unit='兆瓦',max=3000,step=500,
             headers=['项目','总授权','旧授权','净增已核','园区负荷', '决定日'],rows=capacities,series=3,
             source=[('ABI-1技术审查','https://records.tceq.texas.gov/cs/idcplg?IdcService=TCEQ_EXTERNAL_SEARCH_GET_FILE&Rendition=Web&dID=10265116&searchType=External#page=1')],
             finding='在有容量证据的项目中，ABI-1总授权2582兆瓦，扣除随新证撤销的709兆瓦，净增1873兆瓦。',
             note='按决定日排序。其他项目为原文件可核总额或额定上限，旧授权缺失时净增保留缺失。Atlas为最大名义发电量439兆瓦，技术审查列净送出不超过386兆瓦；Boca Chica为全址额定容量，不能计作同时出力。园区总用电及IT负荷缺少可核同口径值，底稿另列#N/A。'),
        dict(id='duration', title='得州配套发电标准许可办理时间',kind='bar',unit='天',max=120,step=20,
             headers=['项目','恢复前原件 n=2','恢复前辅助 n=2','恢复后积压 n=5','收件日','决定日'],rows=durs,series=3,
             source=[('TCEQ空气许可档案','https://www.tceq.texas.gov/permitting/air/nav/air_status_permits.html')],
             finding='已核恢复后5个结案为63至106天，中位85天。恢复前4个对照中位8天，原件可核的2个对照为12和29天。观测差异尚不足以归因。',
             note='时间按收到至决定的日历日计算。恢复后5案均是恢复前收件积压。恢复前辅助两案为Poolside、Nolan Ranch的二手文件转录。没有可靠材料完整至决定序列，且付费加急、停表和在审案件不能纳入已结中位数。另有个案新源许可GW Ranch、Fermi、ABI-1，程序异质，详见案卷。'),
        dict(id='energization', title='ERCOT通电批准与各负荷月内峰值之和',kind='line',unit='兆瓦',max=10000,step=2000,
             headers=['观测月','已获通电批准','各负荷月内峰值之和'],rows=[[r['month'],int(r['approved_mw']),int(r['actual_mw'])] for r in ercot],
             source=[('2026年10月报告p.9',s3),('2025年12月报告p.10','https://www.ercot.com/files/docs/2026/01/15/ERCOT-Monthly-Operational-Overview-December-2025.pdf#page=10')],
             finding='2025年1月至2026年10月，已获通电批准量由6306增至9456兆瓦，2026年8月至10月持平；10月各负荷月内峰值之和较9月增加983兆瓦至5115兆瓦。',
             note='2025年1月至2026年10月共22个月。2025年1月、2月分别使用2025年10月、11月月报，2025年3-11月使用同年12月月报，2025年12月起统一使用2026年11月17日发布的10月报告。每月来源见ERCOT原始表；历史值可修订。观测期在选前，11月同口径数据未获。批准负荷范围含数据中心以外负荷，各项目峰值非同时发生，不能换算利用率。申请队列另见R1问卷底稿。'),
    ]

def nseries(spec):
    return spec.get('series',len(spec['headers'])-1)

def legend(items, wide=False):
    x=43
    y=50
    for label,color in items:
        width=43+sum(14 if ord(c)>255 else 7 for c in label)
        if x+width>585:
            x=43
            y+=22
        yield f'<rect x="{x}" y="{y-11}" width="13" height="9" fill="#{color}"/>'
        yield _text(x+19,y,label,anchor='start')
        x+=width

def axis_labels(spec):
    rows=spec['rows']
    if spec['id']=='monthly':
        return [row[0][2:]+('*' if i==23 else '') if i in (0,3,6,9,12,15,18,20,23) else ''
                for i,row in enumerate(rows)]
    if spec['id']=='energization':
        return [row[0][2:] if i%3==0 or i==len(rows)-1 else '' for i,row in enumerate(rows)]
    return [row[0] for row in rows]

def svg(spec):
    kind=spec['kind']
    series=nseries(spec)
    rows=spec['rows']
    limit,step=spec['max'],spec['step']
    left=141 if kind=='bar' else 56
    top,bottom,right=93,351,589
    dx=(right-left)/len(rows)
    dy=(bottom-top)/len(rows)
    def xpos(i):return left+(i+.5)*dx
    def ypos(v):return bottom-(bottom-top)*v/limit
    def hpos(v):return left+(right-left)*v/limit
    items=[_text(300,23,spec['title'],'title'),*legend(zip(spec['headers'][1:series+1],COLORS)),_text(left-7 if kind!='bar' else 588,83,spec['unit'],anchor='end')]
    items += [_line(left,top,left,bottom,'axis'),_line(left,bottom,right,bottom,'axis')]
    if kind=='bar':
        for v in range(0,limit+1,step):
            x=hpos(v)
            items += [_line(x,bottom,x,bottom+5),_text(min(x,576),bottom+25,v)]
        for i,row in enumerate(rows):
            y=top+(i+.5)*dy
            items.append(_text(left-7,y+5,row[0],anchor='end'))
            marks=[(j,v) for j,v in enumerate(row[1:series+1]) if v is not None]
            for k,(j,v) in enumerate(marks):
                h=min(17,dy/(len(marks)+.5))
                yy=y+(k-(len(marks)-1)/2)*h-h*.43
                items.append(f'<rect x="{left}" y="{yy}" width="{hpos(v)-left}" height="{h*.84}" fill="#{COLORS[j]}"/>')
                items.append(_text(hpos(v)+6,yy+h*.75,f'{v:g}',anchor='start'))
    else:
        for v in range(0,limit+1,step):
            y=ypos(v)
            items += [_line(left-5,y,left,y),_text(left-9,y+5,v,anchor='end')]
        if spec['id']=='monthly':
            for i,label,color in [(20,'9-21暂停','BB782B'),(22,'11-13恢复','00867D')]:
                x=xpos(i)
                items.append(f'<line x1="{x}" y1="{top}" x2="{x}" y2="{bottom}" stroke="#{color}" stroke-dasharray="4 4"/>')
                items.append(_text(x-4,top+16+(i==22)*21,label,anchor='end'))
        for j in range(series):
            points=[]
            for i,row in enumerate(rows):
                v=row[1+j]
                if v is None:
                    continue
                x,y=xpos(i),ypos(v)
                if kind=='line':
                    points.append(f'{x},{y}')
                    items.append(f'<circle cx="{x}" cy="{y}" r="3.5" fill="#{COLORS[j]}"><title>{row[0]} {v}</title></circle>')
                elif spec['id']=='resumption':
                    active=[k for k in range(series) if row[1+k] is not None]
                    rank=active.index(j)
                    w=min(19,dx/max(len(active),2)*.7)
                    xx=x+(rank-(len(active)-1)/2)*(w+3)
                    items.append(f'<rect x="{xx-w/2}" y="{y}" width="{w}" height="{bottom-y}" fill="#{COLORS[j]}"><title>{row[0]} {v}</title></rect>')
                    items.append(_text(xx,y-5,v))
                else:
                    mm=6.3
                    xx=x+(j-2)*3.45
                    marker=(f'<circle cx="{xx}" cy="{y}" r="{mm/2}" fill="white" stroke="#{COLORS[j]}" stroke-width="1.8">'
                            if j==4 else f'<rect x="{xx-mm/2}" y="{y-mm/2}" width="{mm}" height="{mm}" fill="#{COLORS[j]}">')
                    items.append(marker+f'<title>{row[0]} {spec["headers"][j+1]} {v}</title>'+('</circle>' if j==4 else '</rect>'))
            if points:
                items.insert(-len(points),f'<polyline points="{" ".join(points)}" fill="none" stroke="#{COLORS[j]}" stroke-width="2.2"/>')
        if spec['id']=='energization':
            n=len(rows)-1
            for j, value in enumerate(rows[-1][1:3]):
                items.append(_text(right-1,ypos(value)-10,f'{value}',anchor='end'))
        for i,label in enumerate(axis_labels(spec)):
            if label:
                x=xpos(i)
                items += [_line(x,bottom,x,bottom+5),_text(x,bottom+24,label)]
        if spec['id']=='monthly':
            items.append(_text(587,393,'* 12月为部分月',anchor='end'))
        if kind=='line':
            items.append(_text(588,393,'观测月',anchor='end'))
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400" data-report-chart="" aria-label="'+escape(spec['title'],quote=True)+'">'+''.join(items)+'</svg>'

def add_chart(book,spec):
    sheet=book.create_sheet({'monthly':'月度发证样本','resumption':'恢复日动作','capacity':'发电容量','duration':'办理耗时','energization':'ERCOT通电'}[spec['id']])
    sheet.append(spec['headers'])
    for row in spec['rows']:
        sheet.append([v if v is not None else NA for v in row])
    if spec['id']=='duration':
        last=len(spec['rows'])+1
        groups=[[f'{col}{i}' for i,row in enumerate(spec['rows'],2) if row[j] is not None]
                for j,col in enumerate('BCD',1)]
        sheet.append(['中位数',*[f'=MEDIAN({chr(44).join(group)})' for group in groups]])
        sheet.append(['样本量',*[f'=COUNT({col}2:{col}{last})' for col in 'BCD']])
    if spec['id']=='capacity':
        for i,row in enumerate(spec['rows'],2):
            if row[3] is not None:
                sheet.cell(i,4,f'=B{i}-C{i}')
    count=nseries(spec)
    kind=spec['kind']
    chart=LineChart() if kind=='line' or spec['id']=='monthly' else BarChart()
    if kind!='line' and spec['id']!='monthly':
        chart.type='bar' if kind=='bar' else 'col'
        chart.grouping='clustered'
        chart.overlap=-5
        chart.gapWidth=62 if spec['id']!='monthly' else 14
    chart.title=spec['title']
    chart.title.tx.rich=_rich(9.6,spec['title'],'ctr')
    chart.width,chart.height=12,8
    chart.legend.position='t'
    chart.legend.txPr=_rich(8)
    chart.display_blanks='gap'
    chart.add_data(Reference(sheet,min_row=1,min_col=2,max_col=count+1,max_row=len(spec['rows'])+1),titles_from_data=True)
    label_col=1
    labels=[row[0] for row in spec['rows']]
    if spec['id'] in ('monthly','energization'):
        label_col=len(spec['headers'])+1
        labels=axis_labels(spec)
        sheet.cell(1,label_col,'图轴标签')
        for i,label in enumerate(labels,2):
            sheet.cell(i,label_col,label or '\u00a0')
    cats=Reference(sheet,min_col=label_col,min_row=2,max_row=len(spec['rows'])+1)
    for j,ser in enumerate(chart.series):
        r=spec['rows']
        ser.cat=AxDataSource(strRef=StrRef(f=str(cats),strCache=StrData(ptCount=len(r),pt=[StrVal(idx=i,v=label or '\u00a0') for i,label in enumerate(labels)])))
        ser.val.numRef.numCache=NumData(formatCode='0.##',ptCount=len(r),pt=[NumVal(idx=i,v=row[j+1]) for i,row in enumerate(r) if row[j+1] is not None])
        if kind=='line' or spec['id']=='monthly':
            ser.graphicalProperties.line.solidFill=COLORS[j]
            if spec['id']=='monthly':
                ser.graphicalProperties.line.noFill=True
            ser.graphicalProperties.line.width=22000
            ser.marker.symbol='square' if spec['id']=='monthly' and j<4 else 'circle'
            ser.marker.size=4
            ser.marker.graphicalProperties.solidFill='FFFFFF' if spec['id']=='monthly' and j==4 else COLORS[j]
            ser.marker.graphicalProperties.line.solidFill=COLORS[j]
        else:
            ser.graphicalProperties.solidFill=COLORS[j]
            ser.graphicalProperties.line.noFill=True
    for axis in (chart.x_axis,chart.y_axis):
        axis.majorTickMark='out'
        axis.minorTickMark='none'
        axis.txPr=_rich(8)
        axis.spPr=GraphicalProperties()
        axis.spPr.line.solidFill='5B9BD5'
        axis.majorGridlines=None
    chart.y_axis.numFmt='0'
    chart.y_axis.scaling.min=0
    chart.y_axis.scaling.max=spec['max']
    chart.y_axis.majorUnit=spec['step']
    chart.y_axis.dispUnits=DisplayUnitsLabelList(custUnit=1,dispUnitsLbl=DisplayUnitsLabel(tx=_chart_text(spec['unit'])))
    if kind=='line' or spec['id']=='monthly':
        chart.smooth=False
        for ser in chart.series:
            ser.smooth=False
    if kind=='bar':
        chart.x_axis.scaling.orientation='maxMin'
        chart.y_axis.crosses='max'
    sheet.add_chart(chart,f'{get_column_letter(len(spec["headers"])+2)}2')
    return sheet

def _chart_text(value):
    from openpyxl.chart.text import Text
    return Text(rich=_rich(8,value,'ctr'))

def format_tab(sheet):
    sheet.sheet_view.zoomScale=100
    sheet.sheet_view.showGridLines=False
    sheet.freeze_panes='B2'
    sheet.print_options.horizontalCentered=True
    sheet.page_setup.orientation='landscape'
    sheet.sheet_properties.pageSetUpPr.fitToPage=True
    sheet.page_setup.fitToWidth=1
    sheet.page_setup.fitToHeight=1
    for row in sheet:
        for cell in row:
            cell.font=Font(name='微软雅黑',size=10,color='FFFFFF' if cell.row==1 else '183954',bold=cell.row==1)
            cell.alignment=Alignment(wrap_text=True,vertical='center')
            if cell.row==1:
                cell.fill=PatternFill('solid',fgColor='003296')
            if isinstance(cell.value,str) and cell.value.startswith('https://'):
                cell.hyperlink=cell.value
    for col in sheet.columns:
        size=max(len(str(c.value or '')) for c in col)
        sheet.column_dimensions[col[0].column_letter].width=max(16,min(48,size+4))

def html_table(rows):
    return '<div class="scroll"><table><thead><tr>'+''.join(f'<th>{escape(str(v))}</th>' for v in rows[0])+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{escape(str(v)) if v is not None else "缺失"}</td>' for v in r)+'</tr>' for r in rows[1:])+'</tbody></table></div>'

def workbook(spec_list):
    book=Workbook()
    info=book.active
    info.title='R2说明'
    info.append(['对象','口径'])
    for s in spec_list:
        info.append([s['title'],s['note']])
        format_tab(add_chart(book,s))
    format_tab(info)
    info.column_dimensions['B'].width=86
    for idx in range(2,7):
        info.row_dimensions[idx].height=46
    for tab,name in [('空气案卷R2','air'),('水务快照R2','water'),('ERCOT原始R2','ercot'),('其他州复核','other_states'),('来源R2','sources')]:
        page=book.create_sheet(tab)
        records=read(name)
        page.append(list(records[0]))
        for record in records:
            values=[]
            for key,v in record.items():
                if key in ('旧授权MW','总授权MW','approved_mw','actual_mw'):
                    values.append(float(v) if v else NA)
                else:
                    values.append(v if v else NA)
            page.append(values)
        format_tab(page)
        if name=='air':
            for i,r in enumerate(records,2):
                for column in 'EFG':
                    cell=page[f'{column}{i}']
                    if cell.value != NA:
                        cell.value=date.fromisoformat(cell.value)
                for column,text,formula in [('N','收件至决定（天）',f'=IFERROR(G{i}-E{i},NA())'),('O','完整至决定（天）',f'=IFERROR(G{i}-F{i},NA())'),('P','净增（MW）',f'=IFERROR(J{i}-I{i},NA())')]:
                    page[f'{column}1']=text
                    page[f'{column}{i}']=formula
            format_tab(page)
    for name in ('50州','事件','项目','来源','检索结果','ERCOT问卷'):
        sheet=worksheet(book,name)
        sheet.sheet_view.zoomScale=100
        sheet.sheet_view.showGridLines=False
    book.save(OUT/f'{STEM}_R2.xlsx')

def gallery(spec_list):
    template=(BASE/'gallery_template.html').read_text()
    template=template.replace('<title>美国数据中心选后审批变化图集</title>','<title>美国数据中心选后审批变化 R2</title>')
    template=template.replace('<h1>美国数据中心选后审批变化图集</h1>','<h1>美国数据中心选后审批变化 R2</h1>')
    template=template.replace('<p>2026-11-04至2026-12-06 · 北京时间</p>','<p>得州优先 · 2026-11-04至2026-12-06（北京时间截点）</p>')
    template=template.replace('.source,.finding,.actions,details { margin:8px }','.source,.finding,.actions,details { margin:8px } .scroll{overflow:auto} table{border-collapse:collapse;width:100%;background:white} th,td{padding:6px 9px;text-align:left;border-bottom:1px solid #dce6ef} th{background:#e9f0fb;color:#003296} .aux{margin:18px 0} [data-chart-role=title]{line-height:1.1}')
    # Font sizes are expressed in 600×400 design pixels and retain the prior 12×8cm export convention.
    cards=[]
    for s in spec_list:
        csv_data=csv_text([s['headers'],*s['rows']])
        (DATA/f'chart_{s["id"]}.csv').write_text(csv_data,encoding='utf-8-sig')
        links=' · '.join(f'<a href="{escape(url,quote=True)}">{escape(label)}</a>' for label,url in s['source'])
        detail_rows=[[v if v is not None else '缺失' for v in row] for row in s['rows']]
        details=html_table([s['headers'],*detail_rows])
        cards.append(f'<article class="card" id="{s["id"]}">{svg(s)}<div class="actions"><button data-action="download">下载 PNG</button> <button data-action="copy">复制图片</button> <button data-action="data">下载 CSV</button><output aria-live="polite"></output></div><details><summary>结论、来源与口径</summary><p>{escape(s["finding"])}</p><p>{escape(s["note"])}</p><p>{links} · 申万宏源研究</p>{details}</details><script type="text/plain" class="csv">{escape(csv_data,quote=False)}</script></article>')
    states=read('other_states')
    values=[[r[k] for k in list(r)[:-1]] for r in states]
    links=' · '.join(f'<a href="{escape(r["来源"],quote=True)}">{escape(r["辖区"])}</a>' for r in states)
    aux='<details class="aux" id="states"><summary>其他州复核 · 地方恢复、个案和电网程序</summary><p>已核实南卡Sumter县三读撤销暂停，明尼阿波利斯和纳什维尔的地方暂停届满，北卡Mount Airy通过新分区后恢复。在可核样本内，其他州缺少同口径州级审批耗时序列，逐案结果无法量化为州级提速。</p>'+html_table([list(states[0])[:-1],*values])+f'<p>{links}</p></details>'
    template=template.replace('</main>','</main>'+aux).replace('%%CARDS%%','\n'.join(cards))
    template=template.replace('  card.querySelector(\'[data-action=download]\').onclick', '''  card.querySelector('[data-action=data]').onclick = () => {
    const text = document.createElement('textarea');
    text.innerHTML = card.querySelector('.csv').textContent;
    save(new Blob(["\\uFEFF",text.value],{type:"text/csv;charset=utf-8"}),card.id+".csv");
  };
  card.querySelector('[data-action=download]').onclick''')
    (OUT/f'{STEM}.html').write_text(template,encoding='utf-8')

if __name__=='__main__':
    charts=specs()
    workbook(charts)
    gallery(charts)
