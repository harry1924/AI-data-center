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

from openpyxl import Workbook, load_workbook
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN
from pptx.opc.constants import CONTENT_TYPE, RELATIONSHIP_TYPE
from pptx.oxml.shapes.graphfrm import CT_GraphicalObjectFrame
from pptx.oxml.xmlchemy import OxmlElement
from pptx.parts.chart import ChartPart
from pptx.util import Inches, Pt

from build_chart_workbook import HERE, PAGES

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


def embedded_sheet(sheet):
    book = Workbook()
    ws = book.active
    ws.title = sheet.title
    ws.sheet_view.showGridLines = False
    for row in sheet.iter_rows():
        for cell in row:
            if cell.value is not None:
                out = ws.cell(cell.row, cell.column, cell.value)
                out.number_format = cell.number_format
    for col in range(1, 12):
        from openpyxl.utils.cell import get_column_letter
        ws.column_dimensions[get_column_letter(col)].width = 19
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def add_native_chart(slide, source_xml, sheet, side):
    package = slide.part.package
    part = ChartPart.load(package.next_partname(ChartPart.partname_template),
                          CONTENT_TYPE.DML_CHART, package, source_xml)
    for node in part._element.iter():
        if node.tag in (A+"rPr", A+"defRPr", A+"endParaRPr") and node.get("sz"):
            size = int(node.get("sz"))
            node.set("sz", str(1700 if size >= 1700 else size))
    # PowerPoint chart defaults differ from the Excel host. Make them explicit.
    for line in part._element.findall(".//"+C+"lineChart"):
        for series in line.findall(C+"ser"):
            etree.SubElement(series,C+"smooth",val="0")
    for series in part._element.findall(".//"+C+"barChart/"+C+"ser"):
        props = series.find(C+"spPr")
        if props is not None:
            props.addnext(etree.Element(C+"invertIfNegative",val="0"))
    for axis in part._element.findall(".//"+C+"valAx")+part._element.findall(".//"+C+"catAx")+part._element.findall(".//"+C+"dateAx"):
        major = axis.find(C+"majorTickMark")
        if major is not None:
            major.addnext(etree.Element(C+"minorTickMark",val="none"))
    if sheet.title == "P06R_US_GDP":
        first_axis = part._element.find(".//"+C+"valAx")
        axis_title = first_axis.find(C+"title")
        if axis_title is not None:
            first_axis.remove(axis_title)
        first_axis.find(C+"numFmt").set("formatCode",'0"%"')
    part.chart_workbook.update_from_xlsx_blob(embedded_sheet(sheet))
    rel = slide.part.relate_to(part, RELATIONSHIP_TYPE.CHART)
    frame = CT_GraphicalObjectFrame.new_chart_graphicFrame(
        slide.shapes._next_shape_id, sheet.title, rel,
        Inches(.72 if side==0 else 6.81), Inches(2.78), Inches(5.80), Inches(4.13))
    slide.shapes._spTree.insert_element_before(frame,"p:extLst")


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
                add_native_chart(slide,book.read(f"xl/charts/chart{2*i+side+1}.xml"),values[cid],side)
    prs.save(HERE/f"{STEM}.pptx")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template",type=Path)
    main(parser.parse_args().template)
