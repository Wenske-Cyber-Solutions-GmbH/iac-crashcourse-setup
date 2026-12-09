"""Build a 16:9 PPTX whose slides are vector SVG pictures (PowerPoint 2016+ /
Microsoft 365) with the 4K PNG as fallback, the headline as alt text and the
speaker notes as PowerPoint notes.
Usage: make_pptx.py DECK_ROOT DECK.pdf PNG_DIR OUT.pptx LANG TITLE"""
import html
import re
import sys
from pathlib import Path

import pymupdf
from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.util import Inches

SVG_EXT_URI = "{96DAC541-7B7A-43D3-8B79-37D633B846F1}"
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_ASVG = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"

root, pdf_path, png_dir, out, lang, title = sys.argv[1:7]
root, png_dir, out = Path(root), Path(png_dir), Path(out)
page_html = (root / "dist" / "deck.html").read_text(encoding="utf-8")


def leaf_sections(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    leaves, stack = [], []
    for m in re.finditer(r"<(/?)section\b[^>]*>", text):
        if m.group(1):
            start, leaf = stack.pop()
            if leaf:
                leaves.append(text[start:m.start()])
        else:
            if stack:
                stack[-1][1] = False
            stack.append([m.end(), True])
    return leaves


def plain(fragment):
    fragment = re.sub(r"<[^>]+>", " ", fragment)
    return " ".join(html.unescape(fragment).split())


slides = leaf_sections(page_html)
pngs = sorted(png_dir.glob("slide-*.png"))
doc = pymupdf.open(pdf_path)
if not (len(slides) == len(pngs) == len(doc)):
    sys.exit(f"{len(slides)} slides in deck.html, {len(pngs)} PNGs, {len(doc)} PDF pages")

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
blank = prs.slide_layouts[6]
prs.core_properties.title = title
prs.core_properties.language = lang
prs.core_properties.author = "WCS"
prs.core_properties.last_modified_by = "WCS"  # the python-pptx template has a name here

svg_bytes_total = 0
for number, (inner, png, page) in enumerate(zip(slides, pngs, doc), start=1):
    h1 = re.search(r"<h1>(.*?)</h1>", inner, flags=re.S)
    headline = plain(h1.group(1)) if h1 else ""
    notes = re.search(r'<aside class="notes">(.*?)</aside>', inner, flags=re.S)
    figure_alts = [html.unescape(a) for a in re.findall(r'aria-label="([^"]*)"', inner)]
    figure_alts += [html.unescape(a) for a in re.findall(r'<img\b[^>]*\balt="([^"]*)"', inner)]

    slide = prs.slides.add_slide(blank)
    pic = slide.shapes.add_picture(str(png), 0, 0, width=prs.slide_width, height=prs.slide_height)
    pic.name = f"Slide {number:02d}"
    descr = headline + ("" if not figure_alts else " " + " ".join(figure_alts))
    pic._element.nvPicPr.cNvPr.set("descr", descr or title)

    # Vector version of the slide; text as outlines so no font is needed.
    svg = page.get_svg_image(text_as_path=True).encode("utf-8")
    svg_bytes_total += len(svg)
    svg_part = Part(PackURI(f"/ppt/media/slide-svg-{number:02d}.svg"), "image/svg+xml",
                    slide.part.package, svg)
    rid = slide.part.relate_to(svg_part, RT.IMAGE)
    blip = pic._element.find(f".//{{{NS_A}}}blip")
    ext_lst = blip.find(f"{{{NS_A}}}extLst")
    if ext_lst is None:
        ext_lst = etree.SubElement(blip, f"{{{NS_A}}}extLst")
    ext = etree.SubElement(ext_lst, f"{{{NS_A}}}ext", uri=SVG_EXT_URI)
    svg_blip = etree.SubElement(ext, f"{{{NS_ASVG}}}svgBlip", nsmap={"asvg": NS_ASVG})
    svg_blip.set(f"{{{NS_R}}}embed", rid)

    if notes:
        slide.notes_slide.notes_text_frame.text = plain(notes.group(1))

out.parent.mkdir(parents=True, exist_ok=True)
prs.save(out)
print("wrote", out, len(slides), "slides, svg MB", round(svg_bytes_total / 1e6, 1))
