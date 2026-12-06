"""Validate editable objects, embedded workbooks, the template and the reading PDF."""
import argparse
from hashlib import sha256
from io import BytesIO
import re
from pathlib import Path
from zipfile import ZipFile

import fitz
from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries
from pptx import Presentation

from build_presentation import HERE, PAGES, STEM, TEMPLATE_HASH, A, C


def tidy(text):
    return re.sub(r"\s+","",text)


def main(template):
    assert template.stat().st_size==2431749
    assert sha256(template.read_bytes()).hexdigest()==TEMPLATE_HASH
    pptx = HERE/f"{STEM}.pptx"
    pdf = fitz.open(HERE/f"{STEM}.pdf")
    original, deck = map(Presentation,(template,pptx))
    assert len(original.slides)==4 and len(deck.slides)==len(pdf)==13
    assert (deck.slide_width,deck.slide_height)==(original.slide_width,original.slide_height)
    assert all(not slide.has_notes_slide for slide in deck.slides)
    assert deck.slides[0].slide_layout._element.xml==original.slides[0].slide_layout._element.xml
    assert all(slide.slide_layout._element.xml==original.slides[2].slide_layout._element.xml
               for slide in list(deck.slides)[1:])
    data = load_workbook(HERE/"AI投资与美国GDP_PPT图表底稿.xlsx",data_only=True,read_only=True)
    charts = points = 0
    for number, (slide, pair) in enumerate(zip(list(deck.slides)[1:],PAGES),2):
        by_name = {shape.name:shape for shape in slide.shapes}
        title, body = by_name["标题 4"],by_name["内容占位符 5"]
        source = by_name["文本框 2"]
        assert source.top==6595138 and source.text.startswith("资料来源：")
        paragraphs = list(body.text_frame.paragraphs)
        assert len(paragraphs)==2
        for paragraph in paragraphs:
            assert paragraph._p.find(A+"pPr/"+A+"buChar").get("char")=="■"
            found_regular = False
            for run in paragraph.runs:
                assert run.font.size.pt==16 and run.font.name=="微软雅黑"
                if not run.font.bold:
                    found_regular = True
                assert not (found_regular and run.font.bold)
            assert paragraphs[0].runs[0].font.bold and found_regular
        body_text = pdf[number-1].get_text(clip=fitz.Rect(48,83,932,189),sort=True)
        assert len([line for line in body_text.splitlines() if line.strip()])<=4, (number,body_text)
        assert tidy(title.text) in tidy(pdf[number-1].get_text(clip=fitz.Rect(44,14,820,70))),number
        assert all(tidy(paragraph.text) in tidy(body_text).replace("■","") for paragraph in paragraphs), (number,body_text)
        for cid, shape in zip(pair,[obj for obj in slide.shapes if obj.has_chart],strict=True):
            assert shape.name==cid
            part = shape.chart.part
            embedded = load_workbook(BytesIO(part.chart_workbook.xlsx_part.blob),data_only=True,read_only=True)
            assert embedded.sheetnames==[cid]
            def visible_cells(sheet):
                return {(r,c): value for r,row in enumerate(sheet.values,1)
                        for c,value in enumerate(row,1) if value is not None}
            source, copied = map(visible_cells, (data[cid],embedded[cid]))
            assert source.keys()==copied.keys(), cid
            for key, value in source.items():
                other = copied[key]
                assert (abs(value-other)<1e-9 if isinstance(value,(int,float))
                        else value==other), (cid,key,value,other)
            for series in part._element.findall(".//"+C+"ser"):
                for ref in series.findall(".//"+C+"numRef"):
                    source_ref = ref.findtext(C+"f")
                    if not source_ref:
                        continue
                    tab, address = source_ref.rsplit("!",1)
                    assert tab.strip("'")==cid
                    c1,r1,c2,r2 = range_boundaries(address)
                    cells = tuple(embedded[cid].iter_rows(min_row=r1,max_row=r2,min_col=c1,max_col=c2))
                    for item in ref.findall(C+"numCache/"+C+"pt"):
                        index = int(item.get("idx"))
                        raw = item.findtext(C+"v")
                        value = cells[index][0].value
                        if isinstance(value,(int,float)):
                            assert abs(float(raw)-value)<1e-9, (cid,address,index,raw,value)
                        points+=1
            charts+=1
        print(f"Slide {number:02d}: 2 native charts, source below rule, all text in 4 lines or fewer.")
    assert charts==24
    assert len(list((HERE/"qa/slides").glob("*.png")))==13
    print(f"{len(deck.slides)} slides, {charts} editable charts, {charts} embedded visible workbooks, {points} cache entries cross-checked.")
    print(f"Template 2431749 bytes, 4 original pages, SHA-256 {TEMPLATE_HASH}.")
    print("No notes. Original cover and body layouts retained. Microsoft desktop PowerPoint not tested.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template",type=Path)
    main(parser.parse_args().template)
