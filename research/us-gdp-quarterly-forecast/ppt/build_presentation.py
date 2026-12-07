"""Apply the reviewed narrative and native charts to the supplied SWS template."""
import argparse
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile
from lxml import etree

from openpyxl import load_workbook
import xlsxwriter
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN
from pptx.opc.constants import CONTENT_TYPE, RELATIONSHIP_TYPE
from pptx.oxml.shapes.graphfrm import CT_GraphicalObjectFrame
from pptx.oxml.xmlchemy import OxmlElement
from pptx.parts.chart import ChartPart
from pptx.util import Inches, Pt

from build_chart_workbook import HERE, PAGES
from temporal_charts import DUAL, IDS as TEMPORAL
from build_chart_workbook import panel_set
from chart_delivery import aligned_dual_scales
from pptx.enum.shapes import MSO_CONNECTOR

TEMPLATE_HASH = "dd30ef9393d7ec72b3ad09013a4640422ee244554401ee532b77a53cc0fb2730"
STEM = "AI投资与美国GDP_研究路演"
FONT = "微软雅黑"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def text_run(paragraph, text, size, bold=False, color="003296"):
    for token in re.findall(r"[\x00-\x7f]+|[^\x00-\x7f]+",text):
        run = paragraph.add_run()
        run.text = token
        run.font.name = FONT
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = RGBColor.from_string(color)
        props = run._r.get_or_add_rPr()
        props.set("lang","en-US" if token.isascii() else "zh-CN")
        ea = OxmlElement("a:ea")
        ea.set("typeface", FONT)
        props.append(ea)


def native_bullet(paragraph):
    props = paragraph._p.get_or_add_pPr()
    props.set("marL", "285750")
    props.set("indent", "-247650")
    for tag, attr, val in (("buSzPct","val","83000"),("buFont","typeface","Arial"),("buChar","char","■")):
        element = OxmlElement(f"a:{tag}")
        element.set(attr,val)
        props.insert(len(props)-1,element)
    color = OxmlElement("a:buClr")
    srgb = OxmlElement("a:srgbClr")
    srgb.set("val","A6A6A6")
    color.append(srgb)
    props.insert(list(props).index(props.find(A+"buSzPct")),color)


def clear_slides(prs):
    for entry in list(prs.slides._sldIdLst)[1:]:
        prs.part.drop_rel(entry.rId)
        prs.slides._sldIdLst.remove(entry)


def clone_body(prs, layout, prototype, page):
    slide = prs.slides.add_slide(layout)
    tree = slide.shapes._spTree
    for shape in list(slide.shapes):
        tree.remove(shape.element)
    for element in prototype:
        tree.insert_element_before(deepcopy(element),"p:extLst")
    number = next(item for item in slide.shapes if item.name.startswith("灯片编号"))
    number.element.xpath(".//a:fld/a:t")[0].text = str(page)
    return slide


def populate_body(slide, title, paragraphs, footer):
    shapes = {shape.name:shape for shape in slide.shapes}
    title_frame = shapes["标题 4"].text_frame
    title_frame.clear()
    title_frame.auto_size = MSO_AUTO_SIZE.NONE
    text_run(title_frame.paragraphs[0],title,24,True)
    frame = shapes["内容占位符 5"].text_frame
    frame.clear()
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = True
    for index, (lead, rest) in enumerate(paragraphs):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.line_spacing = Pt(21)
        paragraph.space_before = Pt(0)
        paragraph.space_after = Pt(3)
        text_run(paragraph,lead,16,True)
        text_run(paragraph,rest,16)
        native_bullet(paragraph)
    source = shapes["文本框 2"].text_frame
    source.clear()
    paragraph = source.paragraphs[0]
    paragraph.alignment = PP_ALIGN.CENTER
    text_run(paragraph,footer,10.5,color="000000")


def embedded_sheet(sheet, formulas):
    stream = BytesIO()
    with xlsxwriter.Workbook(stream, {"strings_to_formulas":False,"strings_to_urls":False}) as book:
        ws = book.add_worksheet(sheet.title)
        ws.hide_gridlines(2)
        ws.set_column(0,sheet.max_column-1,19)
        date_style = book.add_format({"num_format":"yyyy-mm"})
        for row in sheet.iter_rows():
            for cell in row:
                if cell.value is None:
                    continue
                r,c = cell.row-1,cell.column-1
                source = formulas[cell.coordinate]
                is_local_formula = source.data_type=="f" and "!" not in source.value
                if is_local_formula or cell.data_type=="e":
                    ws.write_formula(r,c,source.value if is_local_formula else "=NA()",None,cell.value)
                elif cell.data_type=="d":
                    ws.write_datetime(r,c,cell.value,date_style)
                else:
                    ws.write(r,c,cell.value)
    return stream.getvalue()


def add_native_chart(slide, source_xml, sheet, formulas, side, spec):
    package = slide.part.package
    part = ChartPart.load(package.next_partname(ChartPart.partname_template),
                          CONTENT_TYPE.DML_CHART, package, source_xml)
    for node in part._element.iter():
        if node.tag in (A+"rPr", A+"defRPr", A+"endParaRPr") and node.get("sz"):
            size = int(node.get("sz"))
            node.set("sz", str(1700 if size >= 1700 else size))
    # An explicit gap also controls the Impress import of a sparse series.
    content = part._element.find(C+"chart")
    if content.find(C+"dispBlanksAs") is None:
        anchor = content.find(C+"plotVisOnly")
        element = etree.Element(C+"dispBlanksAs",val="gap")
        if anchor is None:
            content.append(element)
        else:
            anchor.addnext(element)
    if sheet.title == "G01":
        for line in content.findall(".//"+C+"lineChart"):
            for series in list(line.findall(C+"ser")):
                if series.find(C+"errBars") is not None:
                    line.remove(series)
                    continue
                if series.find(C+"smooth") is None:
                    etree.SubElement(series,C+"smooth",val="0")
        # Retain the native area band, and replace the corrupt forecast helper.
        # Date labels are native slide text on this chart's calibrated axis.
    for errors in content.findall(".//"+C+"errBars"):
        cap = errors.find(C+"noEndCap")
        if cap is None:
            cap = etree.Element(C+"noEndCap",val="1")
            errors.find(C+"errValType").addnext(cap)
        else:
            cap.set("val","1")
    for series in content.findall(".//"+C+"scatterChart/"+C+"ser"):
        smooth = series.find(C+"smooth")
        if smooth is None:
            etree.SubElement(series,C+"smooth",val="0")
        else:
            smooth.set("val","0")
    part.chart_workbook.update_from_xlsx_blob(embedded_sheet(sheet,formulas))
    rel = slide.part.relate_to(part, RELATIONSHIP_TYPE.CHART)
    frame = CT_GraphicalObjectFrame.new_chart_graphicFrame(
        slide.shapes._next_shape_id, sheet.title, rel,
        Inches(.72 if side==0 else 6.81), Inches(2.78), Inches(5.80), Inches(4.13))
    slide.shapes._spTree.insert_element_before(frame,"p:extLst")
    if sheet.title in {"P06R_US_GDP","G13c","G13d"}:
        axis = .3 if sheet.title=="P06R_US_GDP" else .4
        index = spec["labels"].index("10")
        for j,(series,ink) in enumerate(zip(spec["series"],("003296","E65F5F"))):
            value = series["values"][index]
            center_x = 316 if side == 0 else 754
            center_y = 392-value*76/axis
            box = slide.shapes.add_textbox(Inches((center_x+4)/72),
                    Inches((center_y+(3 if j==0 else -15))/72),Inches(.6),Inches(.18))
            box.name = f"{sheet.title} +10% {2027+j}"
            tf = box.text_frame
            tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = 0
            text_run(tf.paragraphs[0],f"{value:+.3f}",11,color=ink)
    if sheet.title in {"G03b","P08R_ANNUAL_CHANGE"}:
        years = list(map(int,spec["labels"]))
        left = (.72 if side==0 else 6.81)+5.80*.13
        width = 5.80*.83
        low,high = years[0]-.48,years[-1]+.48
        for year in years:
            x = left+width*(year-low)/(high-low)
            box = slide.shapes.add_textbox(Inches(x-.28),Inches(6.49),Inches(.56),Inches(.20))
            box.name = str(year)+" 年刻度"
            tf = box.text_frame
            tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = 0
            tf.paragraphs[0].alignment = PP_ALIGN.CENTER
            text_run(tf.paragraphs[0],str(year),12)
    if sheet.title=="G03b":
        # These two direct labels remain separate from LO's automatic scatter
        # label field, which also prints the auxiliary series name.
        for year, xpos in (("2026",279.3),("2027",329.0)):
            idx = spec["labels"].index(year)
            value = spec["annotation_ai_totals"][idx]
            box = slide.shapes.add_textbox(Inches((xpos-19)/72),Inches(407/72),Inches(38/72),Inches(.23))
            box.name = year+" AI合计"
            tf = box.text_frame
            tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = 0
            tf.paragraphs[0].alignment = PP_ALIGN.CENTER
            text_run(tf.paragraphs[0],f"{value:.2f}",12)
    if sheet.title=="G01":
        # Original native area/line plot uses category centers. Position
        # editable seam rules at the device-independent category coordinates.
        for index in (19,20):
            x = (127.02 + index*(454.79-127.02)/31)/72
            item = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Inches(x),Inches(311/72),Inches(x),Inches(468/72))
            item.name = ("2026Q4" if index==19 else "2027Q1")+"分界"
            item.line.color.rgb = RGBColor.from_string("5B9BD5")
            item.line.width = Pt(.65)
        for index,label in ((0,"2022"),(8,"2024"),(16,"2026"),(24,"2028"),(31,"29Q4")):
            x = (127.02 + index*(454.79-127.02)/31)/72
            box = slide.shapes.add_textbox(Inches(x-.31),Inches(6.56),Inches(.62),Inches(.22))
            tf = box.text_frame
            tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = 0
            tf.paragraphs[0].alignment = PP_ALIGN.CENTER
            text_run(tf.paragraphs[0],label,12)
    if sheet.title in DUAL:
        # Right-axis tick labels share the exact affine scale used for the
        # native scatter marks. Impress places a secondary scatter axis on
        # the left, so this scale uses editable native slide objects.
        _, (ymin,ymax,tick,digits) = aligned_dual_scales(spec)
        xaxis = (0.72 if side == 0 else 6.81) + 5.80*.86
        top, bottom = 2.78+4.13*.34, 2.78+4.13*.86

        def rule(x1,y1,x2,y2):
            connector = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Inches(x1),Inches(y1),Inches(x2),Inches(y2))
            connector.line.color.rgb = RGBColor.from_string("5B9BD5")
            connector.line.width = Pt(.7)

        rule(xaxis,top,xaxis,bottom)
        for i in range(round((ymax-ymin)/tick)+1):
            value = ymin+i*tick
            position = bottom-(bottom-top)*(value-ymin)/(ymax-ymin)
            rule(xaxis,position,xaxis+.04,position)
            box = slide.shapes.add_textbox(Inches(xaxis+.055),Inches(position-.10),Inches(.58),Inches(.20))
            box.name = sheet.title+" 右轴"
            tf = box.text_frame
            tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = 0
            text_run(tf.paragraphs[0],f"{value:.{digits}f}",12)
    if sheet.title in TEMPORAL or sheet.title=="G01":
        periods = [row[0].value for row in list(sheet.rows)[1:] if row[0].value]
        if "Q" not in str(periods[0]):
            caption = "2026年含Q4即时估计 · 2027年起条件预测"
        elif "2026Q4" in periods:
            caption = "2026Q4即时估计 · 2027Q1起条件预测"
        else:
            return
        box = slide.shapes.add_textbox(Inches(.72 if side==0 else 6.81), Inches(2.63), Inches(5.80), Inches(.17))
        box.name = sheet.title+" 预测口径"
        text = box.text_frame
        text.margin_top = text.margin_bottom = 0
        paragraph = text.paragraphs[0]
        paragraph.alignment = PP_ALIGN.CENTER
        text_run(paragraph,caption,10.5)



def main(template):
    assert sha256(template.read_bytes()).hexdigest() == TEMPLATE_HASH
    prs = Presentation(template)
    assert (len(prs.slides),prs.slide_width,prs.slide_height) == (4,12192000,6858000)
    props = prs.core_properties
    props.title = "AI投资温和降速对美国增长的拖累有限"
    props.author = ""
    props.last_modified_by = ""
    props.revision = 1
    props.created = props.modified = datetime(2026,12,6)
    for tag in ("lastPrinted","description","keywords"):
        for element in props._element.xpath(f"./*[local-name()='{tag}']"):
            props._element.remove(element)
    cover = prs.slides[0]
    content = prs.slides[2]
    layout = content.slide_layout
    prototype = [deepcopy(s.element) for s in content.shapes]
    clear_slides(prs)
    manuscript = (HERE/"AI投资与美国GDP_PPT文字与配图.md").read_text()
    cover_fields = re.search(r"主标题：(.+)\n副标题：(.+)\n日期：(.+)", manuscript).groups()
    cover_shapes = {shape.name:shape for shape in cover.shapes}
    title_frame = cover_shapes["标题 1"].text_frame
    title_frame.clear()
    p = title_frame.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    text_run(p,cover_fields[0],30,True)
    subtitle = cover_shapes["文本占位符 7"].text_frame
    subtitle.clear()
    for i, (text, size) in enumerate(zip(cover_fields[1:],(21,16))):
        p = subtitle.paragraphs[0] if i==0 else subtitle.add_paragraph()
        p.alignment = PP_ALIGN.CENTER
        text_run(p,text,size)
    sections = re.split(r"^### 正文页\d+｜", manuscript, flags=re.M)[1:]
    assert len(sections)==12
    path = HERE/"AI投资与美国GDP_PPT图表底稿.xlsx"
    values = load_workbook(path,data_only=True)
    formulas = load_workbook(path)
    specs, _ = panel_set()
    with ZipFile(path) as book:
        for i, (section, pair) in enumerate(zip(sections,PAGES)):
            title = section.splitlines()[0]
            paragraphs = [re.match(r"\*\*(.+?)\*\*\s*(.+)", row).groups()
                          for row in section.splitlines() if row.startswith("**")][:2]
            assert len(paragraphs)==2
            slide = clone_body(prs,layout,prototype,i+2)
            footer = "资料来源：BEA、美联储、申万宏源研究" if i in {4,5,6,9,10,11} else "资料来源：BEA、美国人口普查局、申万宏源研究"
            populate_body(slide,title,paragraphs,footer)
            for side, cid in enumerate(pair):
                add_native_chart(slide,book.read(f"xl/charts/chart{2*i+side+1}.xml"),values[cid],formulas[cid],side,specs[cid][2])
    prs.save(HERE/f"{STEM}.pptx")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template",type=Path)
    main(parser.parse_args().template)
