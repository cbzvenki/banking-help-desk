"""Word styles for the 12-page technical report (submission format), built from docs/reference.docx.

    python -m eval.report_style        # writes docs/report_reference.docx (committed; rerun after editing this file)

A4, 2 cm margins, Calibri 10 pt (Carlito, same metrics, under LibreOffice), Courier New 8.5 pt for code, navy numbered headings, ruled tables with a shaded header row, centred
figures with captions, and a running header and "Page X of Y" footer on every page except the title page.
The other reports keep using docs/reference.docx.
"""
from pathlib import Path
import re
import zipfile

DOCS = Path(__file__).resolve().parent.parent / "docs"
BASE = DOCS / "reference.docx"
OUT = DOCS / "report_reference.docx"

NAVY, GOLD, GREY, RULE, SHADE = "0B2A55", "B8892B", "55606E", "B7C2D0", "E6ECF5"
TEXT_WIDTH = 9638   # A4 (11906 twips) minus two 2 cm margins

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def _run(text, size=16, color=GREY, bold=False):
    return (f'<w:r><w:rPr>{"<w:b/>" if bold else ""}<w:color w:val="{color}"/><w:sz w:val="{size}"/></w:rPr>'
            f'<w:t xml:space="preserve">{text}</w:t></w:r>')


def _field(code, size=16):
    return (f'<w:r><w:rPr><w:sz w:val="{size}"/><w:color w:val="{GREY}"/></w:rPr><w:fldChar w:fldCharType="begin"/></w:r>'
            f'<w:r><w:rPr><w:sz w:val="{size}"/><w:color w:val="{GREY}"/></w:rPr><w:instrText xml:space="preserve"> {code} </w:instrText></w:r>'
            f'<w:r><w:rPr><w:sz w:val="{size}"/><w:color w:val="{GREY}"/></w:rPr><w:fldChar w:fldCharType="separate"/></w:r>'
            f'<w:r><w:rPr><w:sz w:val="{size}"/><w:color w:val="{GREY}"/></w:rPr><w:t>1</w:t></w:r>'
            f'<w:r><w:rPr><w:sz w:val="{size}"/><w:color w:val="{GREY}"/></w:rPr><w:fldChar w:fldCharType="end"/></w:r>')


TAB = f'<w:tabs><w:tab w:val="right" w:pos="{TEXT_WIDTH}"/></w:tabs>'
HEADER = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr {W}><w:p><w:pPr><w:pStyle w:val="Header"/>{TAB}'
          f'<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="2" w:color="{GOLD}"/></w:pBdr></w:pPr>'
          + _run("Banking Help Desk: Capstone Project Report") + '<w:r><w:tab/></w:r>'
          + _run("Executive PG Programme in Generative AI and Agentic AI, IIT Kharagpur") + '</w:p></w:hdr>')
FOOTER = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr {W}><w:p><w:pPr><w:pStyle w:val="Footer"/>{TAB}</w:pPr>'
          + _run("India National Bank (fictional demo bank) help desk") + '<w:r><w:tab/></w:r>'
          + _run("Page ") + _field("PAGE") + _run(" of ") + _field("NUMPAGES") + '</w:p></w:ftr>')
EMPTY_HEADER = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr {W}><w:p/></w:hdr>'
EMPTY_FOOTER = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr {W}><w:p/></w:ftr>'

SECT = ('<w:sectPr><w:headerReference w:type="default" r:id="rIdHdr1"/><w:headerReference w:type="first" r:id="rIdHdr2"/>'
        '<w:footerReference w:type="default" r:id="rIdFtr1"/><w:footerReference w:type="first" r:id="rIdFtr2"/>'
        '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1021" w:left="1134" '
        'w:header="567" w:footer="454" w:gutter="0"/><w:titlePg/></w:sectPr>')

RELS = ('<Relationship Id="rIdHdr1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>'
        '<Relationship Id="rIdHdr2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header2.xml"/>'
        '<Relationship Id="rIdFtr1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>'
        '<Relationship Id="rIdFtr2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer2.xml"/>')
TYPES = ''.join(f'<Override PartName="/word/{n}.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.{k}+xml"/>'
                for n, k in (("header1", "header"), ("header2", "header"), ("footer1", "footer"), ("footer2", "footer")))


def _style(sid, name, ppr="", rpr="", kind="paragraph", based="Normal", extra=""):
    return (f'<w:style w:type="{kind}" w:customStyle="1" w:styleId="{sid}"><w:name w:val="{name}"/>'
            + (f'<w:basedOn w:val="{based}"/>' if based else "") + f'<w:qFormat/>{extra}'
            + (f"<w:pPr>{ppr}</w:pPr>" if ppr else "") + (f"<w:rPr>{rpr}</w:rPr>" if rpr else "") + "</w:style>")


def _font(size, color=None, bold=False, italic=False):
    return ('<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/>' + ("<w:b/><w:bCs/>" if bold else "")
            + ("<w:i/>" if italic else "") + (f'<w:color w:val="{color}"/>' if color else "") + f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>')


def _sp(before=0, after=0, line=None):
    return f'<w:spacing w:before="{before}" w:after="{after}"' + (f' w:line="{line}" w:lineRule="auto"' if line else "") + "/>"


CENTER = '<w:jc w:val="center"/>'
KEEP = "<w:keepNext/><w:keepLines/>"
STYLES = {   # styleId -> (pPr, rPr); replaces pandoc's default definitions
    "Normal": (_sp(0, 60, 250), _font(20, "1D2733")),
    "BodyText": (_sp(0, 70, 250) + '<w:jc w:val="both"/>', ""),
    "FirstParagraph": (_sp(0, 70, 250) + '<w:jc w:val="both"/>', ""),
    "Compact": (_sp(0, 20, 240), ""),
    "Heading1": (KEEP + _sp(170, 60) + f'<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="{GOLD}"/></w:pBdr><w:outlineLvl w:val="0"/>',
                 _font(26, NAVY, bold=True)),
    "Heading2": (KEEP + _sp(100, 30) + '<w:outlineLvl w:val="1"/>', _font(21, NAVY, bold=True)),
    "Heading3": (KEEP + _sp(70, 20) + '<w:outlineLvl w:val="2"/>', _font(20, NAVY, bold=True, italic=True)),
    "BlockText": (_sp(40, 60) + f'<w:pBdr><w:left w:val="single" w:sz="12" w:space="6" w:color="{GOLD}"/></w:pBdr><w:ind w:left="170"/>', _font(18, GREY, italic=True)),
    "ImageCaption": (_sp(0, 80) + CENTER, _font(16, GREY, italic=True)),
    "TableCaption": (KEEP + _sp(60, 30), _font(16, GREY, italic=True)),
    "CaptionedFigure": (KEEP + _sp(40, 0) + CENTER, ""),
    "Figure": (_sp(40, 0) + CENTER, ""),
    # Courier New on Windows and Liberation Mono on Linux have the same metrics, so Word and LibreOffice paginate alike
    "VerbatimChar": ("", '<w:rFonts w:ascii="Courier New" w:hAnsi="Courier New" w:cs="Courier New"/><w:color w:val="243B5E"/><w:sz w:val="17"/><w:szCs w:val="17"/>'),
}
NEW = [   # styles the template's cover page and contents use (custom-style="...")
    _style("CoverInstitute", "Cover Institute", _sp(0, 40) + CENTER, _font(30, NAVY, bold=True)),
    _style("CoverProgramme", "Cover Programme", _sp(0, 30) + CENTER, _font(22, GREY)),
    _style("CoverKicker", "Cover Kicker", _sp(700, 60) + CENTER, _font(20, GOLD, bold=True)),
    _style("CoverTitle", "Cover Title", _sp(60, 80) + CENTER, _font(48, NAVY, bold=True)),
    _style("CoverSubtitle", "Cover Subtitle", _sp(0, 200) + CENTER, _font(26, "1D2733")),
    _style("CoverMeta", "Cover Meta", _sp(0, 40) + CENTER, _font(19, GREY)),
    _style("CoverHeading", "Cover Heading", KEEP + _sp(500, 80) + CENTER, _font(22, NAVY, bold=True)),
    _style("ContentsHeading", "Contents Heading", KEEP + _sp(0, 120) + f'<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="{GOLD}"/></w:pBdr>',
           _font(26, NAVY, bold=True)),
    _style("ContentsLine", "Contents Line", f'<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="{TEXT_WIDTH}"/></w:tabs>' + _sp(0, 50), _font(20)),
]
TABLE = (f'<w:style w:type="table" w:default="1" w:styleId="Table"><w:name w:val="Table"/><w:basedOn w:val="TableNormal"/><w:qFormat/>'
         f'<w:pPr>{_sp(0, 0, 228)}<w:jc w:val="left"/></w:pPr><w:rPr>{_font(17)}</w:rPr>'
         f'<w:tblPr><w:tblStyleRowBandSize w:val="1"/><w:tblBorders>'
         + "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="{RULE}"/>' for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
         + '</w:tblBorders><w:tblCellMar><w:top w:w="20" w:type="dxa"/><w:left w:w="70" w:type="dxa"/><w:bottom w:w="20" w:type="dxa"/>'
         '<w:right w:w="70" w:type="dxa"/></w:tblCellMar></w:tblPr>'
         f'<w:tblStylePr w:type="firstRow"><w:rPr><w:b/><w:bCs/><w:color w:val="{NAVY}"/></w:rPr>'
         f'<w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="{SHADE}"/></w:tcPr></w:tblStylePr></w:style>')


def build(out=OUT):
    with zipfile.ZipFile(BASE) as src:
        files = {n: src.read(n) for n in src.namelist()}
    styles = files["word/styles.xml"].decode("utf-8")
    styles = re.sub(r'<w:rPrDefault>.*?</w:rPrDefault>', f'<w:rPrDefault><w:rPr>{_font(20)}<w:lang w:val="en-GB"/></w:rPr></w:rPrDefault>', styles, flags=re.S)
    for sid, (ppr, rpr) in STYLES.items():
        m = re.search(rf'<w:style [^>]*w:styleId="{sid}".*?</w:style>', styles, flags=re.S)
        block = m.group(0)
        block = re.sub(r"<w:pPr>.*?</w:pPr>|<w:pPr\s*/>", "", block, flags=re.S)
        block = re.sub(r"<w:rPr>.*?</w:rPr>|<w:rPr\s*/>", "", block, flags=re.S)
        block = block.replace("</w:style>", (f"<w:pPr>{ppr}</w:pPr>" if ppr else "") + (f"<w:rPr>{rpr}</w:rPr>" if rpr else "") + "</w:style>")
        styles = styles.replace(m.group(0), block)
    styles = re.sub(r'<w:style [^>]*w:styleId="Table".*?</w:style>', lambda _: TABLE, styles, flags=re.S)
    styles = styles.replace("</w:styles>", "".join(NEW) + "</w:styles>")
    files["word/styles.xml"] = styles.encode("utf-8")
    doc = files["word/document.xml"].decode("utf-8")
    doc = re.sub(r"<w:sectPr.*?</w:sectPr>|<w:sectPr\s*/>", "", doc, flags=re.S).replace("</w:body>", SECT + "</w:body>")
    files["word/document.xml"] = doc.encode("utf-8")
    rels = files["word/_rels/document.xml.rels"].decode("utf-8")
    files["word/_rels/document.xml.rels"] = rels.replace("</Relationships>", RELS + "</Relationships>").encode("utf-8")
    types = files["[Content_Types].xml"].decode("utf-8")
    files["[Content_Types].xml"] = types.replace("</Types>", TYPES + "</Types>").encode("utf-8")
    for name, xml in (("header1", HEADER), ("header2", EMPTY_HEADER), ("footer1", FOOTER), ("footer2", EMPTY_FOOTER)):
        files[f"word/{name}.xml"] = xml.encode("utf-8")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for name, data in files.items():
            dst.writestr(name, data)
    return out


if __name__ == "__main__":
    print("written:", build())
