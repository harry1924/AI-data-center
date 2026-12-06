"""Render the template presentation, with vector charts from its companion workbook.

Impress imports several Office chart types with different handling of negative
stacks and sparse series. Calc renders the source charts directly. The reading
PDF uses Impress for the slide and Calc for the same data chart vectors.
"""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import fitz
from openpyxl import load_workbook
from PIL import Image, ImageDraw

from build_presentation import HERE, PAGES, STEM

FONT_CONFIG = """<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
 <include>/etc/fonts/fonts.conf</include>
 <cachedir>{cache}</cachedir>
 <alias binding="strong"><family>Microsoft YaHei</family><prefer><family>Noto Sans CJK SC</family></prefer></alias>
 <alias binding="strong"><family>微软雅黑</family><prefer><family>Noto Sans CJK SC</family></prefer></alias>
</fontconfig>"""


def render():
    import os
    qa = HERE/"qa"
    output = qa/"slides"
    output.mkdir(exist_ok=True)
    xlsx = HERE/"AI投资与美国GDP_PPT图表底稿.xlsx"
    pptx = HERE/f"{STEM}.pptx"
    with TemporaryDirectory(prefix="ppt-r1-") as temp:
        work = Path(temp)
        config = work/"fonts.conf"
        config.write_text(FONT_CONFIG.format(cache=work/"fonts"))
        env = {**os.environ,"FONTCONFIG_FILE":str(config)}
        base = ["soffice",f"-env:UserInstallation={(work/'office').as_uri()}","--headless"]
        for source, filters in [
            (pptx, "pdf:impress_pdf_Export"),
            (xlsx, 'pdf:calc_pdf_Export:{"SinglePageSheets":{"type":"boolean","value":"true"}}'),
        ]:
            result = subprocess.run([*base,"--convert-to",filters,"--outdir",temp,str(source)],
                                    check=True,capture_output=True,text=True,env=env)
            print(source.name, result.stdout.partition(" as a ")[-1].split(" document")[0])
        slides = fitz.open(work/f"{STEM}.pdf")
        charts = fitz.open(work/f"{xlsx.stem}.pdf")
        worksheets = load_workbook(xlsx,read_only=True).sheetnames
        assert len(slides)==13 and len(charts)==len(worksheets)
        final = fitz.open()
        final.insert_pdf(slides,from_page=0,to_page=0)
        for index, pair in enumerate(PAGES,1):
            original = slides[index]
            page = final.new_page(width=original.rect.width,height=original.rect.height)
            # These slices preserve the actual Impress rendering of the original
            # template and native text while removing the mismatched chart view.
            for region in (fitz.Rect(0,0,960,200),fitz.Rect(0,510,960,540)):
                page.show_pdf_page(region,slides,index,clip=region)
            for left, cid in zip((49,490),pair):
                source_page = worksheets.index(cid)
                vectors = charts[source_page].get_drawings()
                bounds = max((obj["rect"] for obj in vectors
                              if obj.get("fill")== (1,1,1) and 310 < obj["rect"].width < 375
                              and 195 < obj["rect"].height < 275),
                             key=lambda box: box.get_area())
                destination = fitz.Rect(left,202,left+421,505)
                crop = fitz.Rect(bounds.x0+(2 if cid in {"G13a","G13b"} else 0), bounds.y0+3, min(bounds.x0+349, charts[source_page].rect.x1), bounds.y1+1)
                page.show_pdf_page(destination,charts,source_page,clip=crop)
                print(f"Slide {index+1:02d} {cid} from Calc page {source_page+1}")
        final.set_metadata({"title": "AI投资温和降速对美国增长的拖累有限"})
        final.save(HERE/f"{STEM}.pdf",garbage=4,deflate=True)
    montage = Image.new("RGB",(1200,788),"white")
    caption = ImageDraw.Draw(montage)
    for index,page in enumerate(final,1):
        image = page.get_pixmap(matrix=fitz.Matrix(1.5,1.5),alpha=False)
        image.save(output/f"{index:02d}.png")
        thumb = Image.frombytes("RGB",(image.width,image.height),image.samples)
        thumb.thumbnail((292,165))
        x,y = ((index-1)%4)*300,((index-1)//4)*195
        montage.paste(thumb,(x,y+20))
        caption.text((x+6,y+4),str(index),fill="#003296")
    montage.save(qa/"slide-overview.png")
    print("13 reading PDF pages and 13 PNGs. PowerPoint desktop not tested.")


if __name__=="__main__":
    render()
