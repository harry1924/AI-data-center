"""Compare direct Impress output from the R1 baseline and final R2."""
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import fitz
from PIL import Image, ImageDraw

from build_presentation import HERE
from render_presentation import FONT_CONFIG

BASE = "72949444402b212619627839bbdcb22809d812b2"
name = "AI投资与美国GDP_研究路演"
area = "research/us-gdp-quarterly-forecast/ppt"
with TemporaryDirectory(prefix="ppt-r2-compare-") as folder:
    directory = Path(folder)
    ppt = directory/"R1.pptx"
    ppt.write_bytes(subprocess.check_output(["git","show",f"{BASE}:{area}/{name}.pptx"]))
    config = directory/"fonts.conf"
    config.write_text(FONT_CONFIG.format(cache=directory/"fonts"))
    subprocess.run(["soffice",f"-env:UserInstallation={(directory/'office').as_uri()}","--headless",
                    "--convert-to","pdf:impress_pdf_Export","--outdir",folder,str(ppt)],
                   env={**os.environ,"FONTCONFIG_FILE":str(config)},capture_output=True,check=True)
    with fitz.open(directory/"R1.pdf") as original, fitz.open(HERE/f"{name}.pdf") as updated:
        for number in (2,4,9):
            view = Image.new("RGB",(1480,445),"white")
            draw = ImageDraw.Draw(view)
            for col, (version, doc) in enumerate((("R1",original),("R2",updated))):
                pix = doc[number-1].get_pixmap(matrix=fitz.Matrix(.75,.75),alpha=False)
                draw.text((col*740+9,8),f"{version} / slide {number} / direct LibreOffice Impress",fill="#003296")
                view.paste(Image.frombytes("RGB",(pix.width,pix.height),pix.samples),(col*740,30))
            view.save(HERE/"qa"/f"r2-compare-slide-{number:02d}.png")
