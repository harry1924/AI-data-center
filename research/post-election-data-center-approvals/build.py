"""Regenerate the deliverables using the supplied, separately held template."""
from copy import deepcopy
from datetime import date
from pathlib import Path
import argparse
import csv
import json
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_TICK_MARK
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from build_charts import CHARTS, DATA, add_policy_matrix, add_workbook_charts, build_gallery

BASE = Path(__file__).resolve().parent
STEM = '选后审批变化_20261206'
BLUE, DARK, AXIS = '003296', '182E50', '5B9BD5'
FONT = '微软雅黑'
BODY_TABLE_IDS = ('P01','P02','P04','P05','P06')

def csv_rows(name):
    with (BASE/'data'/f'{name}.csv').open(encoding='utf-8-sig') as file:
        return list(csv.reader(file))

def rgb(hex_code):
    return RGBColor.from_string(hex_code)

def text_run(run, size=None, bold=False, color=DARK):
    run.font.name = FONT
    run.font.bold = bold
    if size:
        run.font.size = Pt(size)
    run.font.color.rgb = rgb(color)
    properties = run._r.get_or_add_rPr()
    properties.set('lang','zh-CN')
    properties.set('altLang','en-US')
    east_asian = OxmlElement('a:ea')
    east_asian.set('typeface',FONT)
    properties.append(east_asian)

def set_body(shape, paragraphs):
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    for i, (lead, tail) in enumerate(paragraphs):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        pp = para._p.get_or_add_pPr()
        pp.set('marL','325000')
        pp.set('algn','l')
        pp.set('eaLnBrk','0')
        pp.set('hangingPunct','0')
        pp.set('indent','-290000')
        for tag, attrs in [('buClr',{}),('buSzPct',{'val':'85000'}),('buFont',{'typeface':'Arial'}),('buChar',{'char':'■'})]:
            elt = OxmlElement('a:'+tag)
            for key,value in attrs.items():
                elt.set(key,value)
            if tag == 'buClr':
                color = OxmlElement('a:srgbClr')
                color.set('val','A6A6A6')
                elt.append(color)
            pp.append(elt)
        lead_run=para.add_run()
        lead_run.text=lead+' '
        text_run(lead_run,16,True)
        for chunk in re.findall(r'[^。；，、]+[。；，、]?|[。；，、]',tail):
            run=para.add_run()
            run.text=chunk
            text_run(run,16)

def label(slide, x, y, w, h, contents, size, center=False):
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = shape.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    if center:
        p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = contents
    text_run(r,size,True,BLUE)

def add_table(slide, caption, headers, rows, appendix=False):
    if caption:
        label(slide,.82,2.82,11.84,.36,caption,16)
    n = len(headers)
    y = 3.20 if caption else 2.85
    height = 3.53 if appendix else 3.50
    table = slide.shapes.add_table(len(rows)+1,n, Inches(.82),Inches(y),Inches(11.8),Inches(height)).table
    table.first_row = False
    widths = [2.55,4.60,4.65] if n==3 else [2.20,3.70,5.90]
    for index, width in enumerate(widths[:n]):
        table.columns[index].width = Inches(width)
    for i, row in enumerate([headers,*rows]):
        table.rows[i].height = Inches(.35 if appendix else (.45 if i==0 else (height-.45)/len(rows)))
        for j, value in enumerate(row):
            cell = table.cell(i,j)
            cell.margin_top = cell.margin_bottom = Inches(.035)
            cell.margin_left = cell.margin_right = Inches(.11)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(BLUE if i==0 else ('EAF0F9' if i%2 else 'F7F9FC'))
            p=cell.text_frame.paragraphs[0]
            r=p.add_run()
            r.text=str(value)
            text_run(r,11.5 if appendix else 14,i==0 or j==0,'FFFFFF' if i==0 else DARK)

def native_charts(slide):
    for index,spec in enumerate(CHARTS):
        x=.86+6.02*index
        label(slide,x,2.82,5.67,.42,spec['title'],16,True)
        label(slide,x+.14,3.25,.8,.22,spec['unit'],10)
        d=CategoryChartData()
        d.categories=[row[0] for row in DATA]
        d.add_series(spec['unit'],[row[spec['column']] for row in DATA])
        chart=slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,Inches(x),Inches(3.48),Inches(5.65),Inches(3.12),d).chart
        chart.has_legend=False
        chart.has_title=False
        chart.plots[0].gap_width=42
        chart.series[0].format.fill.solid()
        chart.series[0].format.fill.fore_color.rgb=rgb(BLUE)
        chart.series[0].format.line.fill.background()
        for axis in (chart.category_axis,chart.value_axis):
            axis.major_tick_mark=XL_TICK_MARK.OUTSIDE
            axis.minor_tick_mark=XL_TICK_MARK.NONE
            axis.format.line.color.rgb=rgb(AXIS)
            axis.tick_labels.font.name='Arial'
            axis.tick_labels.font.size=Pt(10)
            axis.tick_labels.font.color.rgb=rgb(DARK)
        chart.value_axis.minimum_scale=0
        chart.value_axis.maximum_scale=spec['upper']
        chart.value_axis.major_unit=spec['step']
        chart.value_axis.has_major_gridlines=False
        chart.value_axis.tick_labels.number_format='0'
        label(slide,x,6.66,5.67,.20,'申请接入峰值分档（兆瓦）',10,True)

def set_source(shape, source):
    p=shape.text_frame.paragraphs[0]
    sample=deepcopy(p.runs[0]._r)
    for r in p.runs:
        p._p.remove(r._r)
    sample.find('{http://schemas.openxmlformats.org/drawingml/2006/main}t').text=f'资料来源：{source}、申万宏源研究'
    p._p.append(sample)
    shape.left=Inches(3.75)
    shape.width=Inches(6.9)

def deck(template, pages, out):
    prs=Presentation(template)
    reference=prs.slides[2]
    layout=reference.slide_layout
    original_shapes=[deepcopy(s.element) for s in reference.shapes]
    for sid in list(prs.slides._sldIdLst):
        prs.part.drop_rel(sid.rId)
        prs.slides._sldIdLst.remove(sid)
    for i,item in enumerate(pages,1):
        slide=prs.slides.add_slide(layout)
        for shp in list(slide.shapes):
            element=shp.element
            element.getparent().remove(element)
        for element in original_shapes:
            slide.shapes._spTree.insert_element_before(deepcopy(element),'p:extLst')
        shape=slide.shapes.title
        title=shape.text_frame.paragraphs[0].add_run()
        title.text=item['title']
        text_run(title,27,True,BLUE)
        set_body(slide.placeholders[1],item['body'])
        set_source(slide.shapes[3],item['source'])
        for node in slide.shapes[0].element.xpath('.//a:t'):
            node.text=str(i)
        if item['id']=='P03':
            native_charts(slide)
        else:
            add_table(slide,item['caption'],item['headers'],item['rows'],item['id'].startswith('A'))
    prs.core_properties.title='美国数据中心选后审批变化'
    prs.core_properties.subject='2026年11月4日-12月6日'
    prs.core_properties.author='研究工作稿'
    prs.save(out)

def worksheet(wb, name):
    ws=wb.create_sheet(name)
    rows=csv_rows(name)
    for i,row in enumerate(rows):
        values=list(row)
        for j,value in enumerate(values):
            if i and name=='得州样本':
                if j in (6,7,8,10) and value:
                    values[j]=date.fromisoformat(value)
                elif j in (12,13,14,15) and value:
                    values[j]=float(value)
                elif j in (6,7,8,10,12,13,14,15) and not value:
                    values[j]='=NA()'
            if i and name=='项目' and 7 <= j <= 10:
                values[j]=float(value) if value else '=NA()'
            if i and name=='ERCOT问卷' and j in (1,2):
                values[j]=float(value)
        if name=='得州样本':
            values+=['收件至决定（天）','完整至决定（天）','净增授权（兆瓦）'] if i==0 else [f'=IFERROR(K{i+1}-G{i+1},NA())',f'=IFERROR(K{i+1}-H{i+1},NA())',f'=IFERROR(N{i+1}-M{i+1},NA())']
        ws.append(values)
    ws.freeze_panes='C2'
    ws.auto_filter.ref=ws.dimensions
    for ci in range(1,ws.max_column+1):
        span=max((len(str(ws.cell(ri,ci).value or '')) for ri in range(1,ws.max_row+1)),default=10)
        ws.column_dimensions[get_column_letter(ci)].width=min(58,max(15,int(span*1.35)+2))
    for i,row in enumerate(ws,1):
        ws.row_dimensions[i].height=27 if i==1 else (33 if name in ['事件','来源','得州样本','项目','50州','检索结果'] else 19)
        for cell in row:
            cell.font=Font(name=FONT,size=10,bold=i==1,color='FFFFFF' if i==1 else DARK)
            cell.fill=PatternFill('solid',fgColor=BLUE if i==1 else ('EBF2FA' if i%2==0 else 'FFFFFF'))
            cell.alignment=Alignment(vertical='center',wrap_text=True)
            if i>1 and str(cell.value).startswith('https://'):
                cell.hyperlink=cell.value
    return ws

def workbook(out, slides):
    wb=Workbook()
    ws=wb.active
    ws.title='阅读说明'
    for row in [
        ['研究窗口','2026年11月4日-12月6日（各发布机构所在地事件日期），12月6日北京时点'],
        ['覆盖','两轮州名检索，重点州追案。公开检索结果有限，县市层级无法保证穷尽。'],
        ['数据缺口','原始表空缺代表未核实，Excel数值或日期空缺为真实#N/A。'],
        ['比较','同一许可类别独立比较。收件至决定与完整至决定分别计算。合计仅基于可获样本。'],
        ['报告定位','ERCOT申请结构见同名原生图表及ERCOT问卷。配图索引可定位PPT和HTML。'],
    ]:
        ws.append(row)
    ws.column_dimensions['A'].width=22
    ws.column_dimensions['B'].width=95
    for row in ws:
        for cell in row:
            cell.font=Font(name=FONT,size=11)
            cell.alignment=Alignment(wrap_text=True,vertical='center')
        ws.row_dimensions[row[0].row].height=28
    for name in ['50州','事件','得州样本','项目','ERCOT问卷','水务','来源','检索结果','配图索引']:
        worksheet(wb,name)
    add_workbook_charts(wb)
    add_policy_matrix(wb, slides)
    for sheet in wb:
        sheet.sheet_view.zoomScale=100
        sheet.sheet_view.showGridLines=False
    wb.save(out)

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('template',type=Path)
    cli.add_argument('--out',type=Path,default=BASE/'成品')
    args=cli.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    slides=json.loads((BASE/'slides.json').read_text())
    rows=csv_rows('50州')[1:]
    pages=list(slides)
    for i in range(0,50,10):
        pages.append(dict(id=f'A{i//10+1}', title=f'50州核查记录（{i+1}-{i+10}州）',
            body=[['扫描覆盖50州。','州级规则、监管决定和地方项目交叉检索，结果按事件日纳入窗口。'],
            ['核查结果对应公开证据覆盖。','见底稿中逐州检索式、候选链接、事项索引及证据局限。']],
            source='底稿所列州及地方公开资料',caption='',headers=['州','核查结果','核查备注'],
            rows=[[r[0]+' '+r[1],(r[4][:27]+'等' if len(r[4])>37 else r[4]),r[5]] for r in rows[i:i+10]]))
    deck(args.template,pages,args.out/(STEM+'.pptx'))
    workbook(args.out/(STEM+'.xlsx'),slides)
    notes={
        'P01':'矩阵按审批环节和辖区登记，各项适用范围以事件底稿为准。窗口中的旧数据发布另外登记。',
        'P02':'个案NSR、EGU标准许可、按规则登记和运行许可程序不可混比。收到至决定耗时有别于材料完整至决定。',
        'P04':'以官方动作和豁免为依据。劳登33项中含变电站，丹顿签署刊登文本待核。',
        'P05':'本表分别呈现提案、地方程序票及公用事业决定，逐项目过渡条款见原文。',
        'P06':'此为阶段暴露与条件分析。具体投运年份、用电负荷及付款安排尚待原始项目材料。',
    }
    cards=[dict(id=s['id'],title=s['caption'],headers=s['headers'],rows=s['rows'],source=s['source'],note=notes[s['id']]) for s in slides if s['id'] in BODY_TABLE_IDS]
    build_gallery(args.out/(STEM+'.html'),policy_cards=cards)

if __name__=='__main__':
    main()
