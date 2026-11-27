"""Markdown report -> Word (.docx) -> PDF, with no system tools to install.

* Word: pandoc, bundled with the `pypandoc_binary` pip package (in requirements.txt). A pandoc already on
  PATH is used if the package is missing.
* PDF, first choice: Microsoft Word on Windows (through pywin32, also in requirements.txt). Word opens the
  .docx and saves it as PDF, so the PDF looks exactly like the Word file.
* PDF, otherwise: LibreOffice if it happens to be installed, else a pure-Python renderer (pandoc HTML ->
  xhtml2pdf, from requirements-dev.txt).

    python -m eval.export_docs deliverables/final/technical_report.md   # one file by hand
"""
from pathlib import Path
import re
import shutil
import subprocess
import sys


def _pandoc(md, fmt, out, extra=()):
    try:
        import pypandoc

        pypandoc.convert_file(str(md), fmt, outputfile=str(out), extra_args=["--resource-path", str(md.parent), *extra])
        return True
    except ImportError:
        pass
    exe = shutil.which("pandoc")
    if not exe:
        return False
    subprocess.run([exe, md.name, "-t", fmt, "-o", out.name, "--resource-path", ".", *extra], cwd=md.parent, check=True,
                   capture_output=True, timeout=180)
    return True


def _pdf_with_word(docx, pdf):
    if sys.platform != "win32":
        return False
    try:
        import win32com.client
    except ImportError:
        return False
    word = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        doc = word.Documents.Open(str(docx.resolve()), ReadOnly=True, AddToRecentFiles=False)
        doc.SaveAs2(str(pdf.resolve()), FileFormat=17)   # 17 = wdFormatPDF
        doc.Close(SaveChanges=0)
        return pdf.exists()
    except Exception as error:   # Word not installed, or busy with a dialog
        print(f"  (Microsoft Word PDF export failed: {type(error).__name__}; trying the next option)")
        return False
    finally:
        if word is not None:
            try:
                word.Quit()
            except Exception:
                pass


def _pdf_with_libreoffice(docx, pdf):
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if not office:
        return False
    subprocess.run([office, "--headless", "--convert-to", "pdf", docx.name], cwd=docx.parent, check=True, capture_output=True, timeout=240)
    return pdf.exists()


CSS = """@page { size: A4; margin: 2cm 1.8cm; }
body { font-family: Helvetica; font-size: 9.5pt; line-height: 1.35; color: #1d2733; }
h1 { font-size: 17pt; color: #0b2a55; } h2 { font-size: 13pt; color: #0b2a55; margin-top: 14pt; } h3 { font-size: 11pt; color: #0b2a55; }
table { width: 100%; border-collapse: collapse; margin: 6pt 0; } th { background: #e9eef6; text-align: left; }
th, td { border-bottom: 0.5pt solid #c8d1dd; padding: 3pt 4pt; font-size: 8.5pt; vertical-align: top; }
code { font-family: Courier; font-size: 8.5pt; } blockquote { color: #445; border-left: 2pt solid #c8d1dd; padding-left: 6pt; }
p.caption { font-size: 8.5pt; color: #556; }"""


def _pdf_with_python(md, pdf):
    try:
        from xhtml2pdf import pisa
    except ImportError:
        return False
    html = md.with_suffix(".tmp.html")
    if not _pandoc(md, "html", html, ("--standalone", "--metadata", "pagetitle=report")):
        return False
    text = html.read_text(encoding="utf-8").replace("</head>", f"<style>{CSS}</style></head>")
    html.unlink()
    # xhtml2pdf ignores percentage widths: give every picture a fixed width in points
    text = re.sub(r'<img([^>]*?)\s+style="[^"]*"', r'<img\1', text)
    text = re.sub(r'<img ', '<img width="420" ', text)
    with open(pdf, "wb") as out:
        result = pisa.CreatePDF(text, dest=out, link_callback=lambda uri, rel: str((md.parent / uri).resolve()) if not uri.startswith(("http", "data:")) else uri)
    return not result.err and pdf.exists()


REFERENCE = Path(__file__).resolve().parent.parent / "docs" / "reference.docx"   # fixed Word styles, same look on every pandoc version


def to_word_and_pdf(md, reference=None):
    """Write <name>.docx and <name>.pdf next to <name>.md. Returns the names written.
    reference: Word styles to use instead of docs/reference.docx (the technical report has its own)."""
    md = Path(md)
    if reference is None:
        from eval import submission

        if md.stem in submission.REPORTS:   # evaluation, summary, error and audit reports: title page, contents, numbered sections
            return submission.build(md)
    reference = Path(reference) if reference else REFERENCE
    docx, pdf = md.with_suffix(".docx"), md.with_suffix(".pdf")
    made = []
    try:
        if not _pandoc(md, "docx", docx, ("--reference-doc", str(reference)) if reference.exists() else ()):
            print("  (Word/PDF skipped: install the requirements, which include pypandoc_binary)")
            return made
        made.append(docx.name)
        if pdf.exists():
            pdf.unlink()
        for how, convert in (("Microsoft Word", lambda: _pdf_with_word(docx, pdf)), ("LibreOffice", lambda: _pdf_with_libreoffice(docx, pdf)),
                             ("built-in renderer", lambda: _pdf_with_python(md, pdf))):
            if convert():
                made.append(f"{pdf.name} ({how})")
                break
        else:
            print(f"  ({pdf.name} skipped: no Microsoft Word, LibreOffice or xhtml2pdf available; the .docx is up to date)")
    except Exception as error:
        print(f"  ({md.stem} Word/PDF export failed: {type(error).__name__}: {error})")
    return made


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(", ".join(to_word_and_pdf(arg)) or "nothing written")
