"""Export the final PPTX directly through LibreOffice Impress."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import fitz
from PIL import Image, ImageDraw
from build_chart_screenshot_deck import build as build_chart_screenshot_deck

from build_presentation import HERE, STEM

FONT_CONFIG = """<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
 <include>/etc/fonts/fonts.conf</include>
 <cachedir>{cache}</cachedir>
 <alias binding="strong"><family>Microsoft YaHei</family><prefer><family>Noto Sans CJK SC</family></prefer></alias>
 <alias binding="strong"><family>微软雅黑</family><prefer><family>Noto Sans CJK SC</family></prefer></alias>
</fontconfig>"""


def export_pdf(pptx):
    import os
    with TemporaryDirectory(prefix="ppt-r1-") as temp:
        work = Path(temp)
        config = work/"fonts.conf"
        config.write_text(FONT_CONFIG.format(cache=work/"fonts"))
        env = {**os.environ,"FONTCONFIG_FILE":str(config)}
        base = ["soffice",f"-env:UserInstallation={(work/'office').as_uri()}","--headless"]
        engine = subprocess.run(["soffice","--version"],check=True,capture_output=True,text=True)
        print(engine.stdout.strip())
        result = subprocess.run([*base,"--convert-to","pdf:impress_pdf_Export","--outdir",temp,str(pptx)],
                                check=True,capture_output=True,text=True,env=env)
        print(result.stdout.strip())
        exported = (work / pptx.with_suffix(".pdf").name).read_bytes()
    target = pptx.with_suffix(".pdf")
    target.write_bytes(exported)
    return target


def render():
    qa = HERE/"qa"
    output = qa/"slides"
    output.mkdir(exist_ok=True)
    final = fitz.open(export_pdf(HERE/f"{STEM}.pptx"))
    assert len(final)==13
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
    export_pdf(build_chart_screenshot_deck())
    print("13 directly exported PDF pages and 13 PNGs. PowerPoint desktop not tested.")


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshot-pdf-only", action="store_true")
    if parser.parse_args().screenshot_pdf_only:
        export_pdf(HERE/f"{STEM}_截图版.pptx")
    else:
        render()
