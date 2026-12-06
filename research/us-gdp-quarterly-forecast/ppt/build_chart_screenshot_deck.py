"""Keep slide copy editable and rasterize just the two chart panels on each body slide."""
from io import BytesIO
from pathlib import Path

import fitz
from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE
from pptx.util import Pt

from build_presentation import HERE, STEM, text_run

# In the approved direct export the chart titles have one line, with a second
# units line in G13e. Match each title to its actual position, rather than
# cropping at a fixed height and risking a missing legend.
def find_title_lines(page, frame):
    left, right = frame.left.pt, (frame.left + frame.width) / 12700
    area = fitz.Rect(left, frame.top.pt, right, frame.top.pt + 85)
    spans = [span for block in page.get_text("dict", clip=area)["blocks"]
             for line in block.get("lines", []) for span in line["spans"]]
    lines = []
    for title in frame.chart.chart_title.text_frame.text.splitlines():
        matches = [span for span in spans
                   if "".join(span["text"].split()) == "".join(title.split())]
        if len(matches) != 1:
            raise ValueError(f"{frame.name}: could not locate title {title!r} in the rendered PDF")
        lines.append((title, matches[0]))
    return lines


def add_title(slide, frame, title, span):
    size = round(span["size"])
    box = slide.shapes.add_textbox(frame.left, Pt(span["bbox"][1] + size * 0.11),
                                   frame.width, Pt(size * 1.50))
    box.name = frame.name + " 图题"
    tf = box.text_frame
    tf.margin_bottom = tf.margin_left = tf.margin_right = tf.margin_top = 0
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.word_wrap = False
    para = tf.paragraphs[0]
    para.alignment = PP_ALIGN.CENTER
    text_run(para, title, size, color=f'{span["color"]:06X}')


def convert_slide(slide, page):
    frames = [shape for shape in slide.shapes if shape.has_chart]
    if len(frames) != 2:
        raise ValueError(f"Slide {page.number + 1} requires two chart frames")
    # The source deck draws some axis ticks, seams and point labels as slide
    # objects. These belong to the chart screenshot. Keep the template copy
    # and the forecast-status captions in their original native shapes.
    template_names = {"标题 4", "内容占位符 5", "文本框 2"}
    for shape in list(slide.shapes):
        if shape.name in template_names or shape.is_placeholder or shape.name.endswith(" 预测口径"):
            continue
        slide.shapes._spTree.remove(shape._element)
    for frame in frames:
        lines = find_title_lines(page, frame)
        for title, span in lines:
            add_title(slide, frame, title, span)
        bottom_of_title = max(span["bbox"][3] for _, span in lines)
        crop = fitz.Rect(frame.left.pt, bottom_of_title + 0.5,
                         frame.left.pt + frame.width.pt, frame.top.pt + frame.height.pt)
        # Four pixels per PDF point gives 288 dpi on the original slide.
        matrix = fitz.Matrix(4, 4)
        pixels = page.get_pixmap(matrix=matrix, clip=crop, alpha=False)
        bounds = fitz.Rect(pixels.irect) / matrix
        picture = slide.shapes.add_picture(BytesIO(pixels.tobytes("png")),
                                           Pt(bounds.x0), Pt(bounds.y0),
                                           Pt(bounds.width), Pt(bounds.height))
        picture.name = frame.name + " 配图截图"
        picture._element.nvPicPr.cNvPr.set("descr", frame.chart.chart_title.text_frame.text)
    for rel in list(slide.part.rels.values()):
        if rel.reltype == RELATIONSHIP_TYPE.CHART:
            slide.part.drop_rel(rel.rId)


def build(folder: Path = HERE):
    deck = Presentation(folder / f"{STEM}.pptx")
    with fitz.open(folder / f"{STEM}.pdf") as direct_render:
        if len(deck.slides) != 13 or len(direct_render) != len(deck.slides):
            raise ValueError("Expected the matching 13-slide native deck and direct export")
        for index in range(1, len(deck.slides)):
            convert_slide(deck.slides[index], direct_render[index])
    target = folder / f"{STEM}_截图版.pptx"
    deck.save(target)
    return target


if __name__ == "__main__":
    print(build())
