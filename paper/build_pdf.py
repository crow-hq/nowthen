# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Typeset paper/nowthen-paper.md into paper/nowthen-paper.pdf (A4, single column, serif).

Requires reportlab and pypdf (pip install reportlab pypdf). Fonts: Times New Roman, DejaVu Serif and Consolas,
read from C:/Windows/Fonts or from the directory in the NOWTHEN_FONT_DIR environment variable. Usage:

    python paper/build_pdf.py [--md paper/nowthen-paper.md] [--out paper/nowthen-paper.pdf]

The Markdown subset understood here is the one the paper uses: a front matter block, ## and ### headings,
paragraphs with **bold**, *italic* and inline code, numbered and bulleted lists, pipe tables preceded by a
"**Table N.**" caption line, fenced blocks (math or text), and a reference list of "[n] ..." entries.
"""
from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus.doctemplate import FrameBreak
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Frame, HRFlowable, KeepTogether, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle, XPreformatted)

HERE = Path(__file__).resolve().parent
FONT_DIR = Path(os.environ.get("NOWTHEN_FONT_DIR", "C:/Windows/Fonts"))
RUNNING_TITLE = "NowThen: A Document-Lifecycle Benchmark for Memory Brains"
VERSION_TAG = "Version 1.1"
TICK = "\x60"
FENCE = TICK * 3
COMPONENTS = ("UH_xdoc", "S_Rtr_norm", "G_live", "C_norm")
COVER: dict[str, set[int]] = {}

# ---- fonts -----------------------------------------------------------------------------------------------------------


def register_fonts() -> dict[str, set[int]]:
    files = {
        "Serif": "times.ttf", "Serif-Bold": "timesbd.ttf", "Serif-Italic": "timesi.ttf", "Serif-BoldItalic": "timesbi.ttf",
        "Fallback": "DejaVuSerif.ttf", "Fallback-Bold": "DejaVuSerif-Bold.ttf", "Fallback-Italic": "DejaVuSerif-Italic.ttf",
        "Fallback-BoldItalic": "DejaVuSerif-BoldItalic.ttf",
        "Mono": "consola.ttf", "Mono-Bold": "consolab.ttf", "Mono-Italic": "consolai.ttf", "Mono-BoldItalic": "consolaz.ttf",
    }
    cover = {}
    for name, fn in files.items():
        f = TTFont(name, str(FONT_DIR / fn))
        pdfmetrics.registerFont(f)
        cover[name] = set(f.face.charToGlyph.keys())
    for fam in ("Serif", "Fallback", "Mono"):
        pdfmetrics.registerFontFamily(fam, normal=fam, bold=f"{fam}-Bold", italic=f"{fam}-Italic", boldItalic=f"{fam}-BoldItalic")
    return cover

# ---- styles ----------------------------------------------------------------------------------------------------------


BODY = 10
st = {
    "body": ParagraphStyle("body", fontName="Serif", fontSize=BODY, leading=12.6, alignment=TA_JUSTIFY),
    "abstract": ParagraphStyle("abstract", fontName="Serif", fontSize=9.4, leading=11.6, alignment=TA_JUSTIFY,
                               leftIndent=1.3 * cm, rightIndent=1.3 * cm),
    "h1": ParagraphStyle("h1", fontName="Serif-Bold", fontSize=12.5, leading=15, spaceBefore=12, spaceAfter=5, keepWithNext=1),
    "h2": ParagraphStyle("h2", fontName="Serif-Bold", fontSize=10.6, leading=13, spaceBefore=8, spaceAfter=3, keepWithNext=1),
    "title": ParagraphStyle("title", fontName="Serif-Bold", fontSize=16.5, leading=20, alignment=TA_CENTER),
    "center": ParagraphStyle("center", fontName="Serif", fontSize=10, leading=13, alignment=TA_CENTER),
    "authors": ParagraphStyle("authors", fontName="Serif-Bold", fontSize=11.5, leading=14, alignment=TA_CENTER),
    "caption": ParagraphStyle("caption", fontName="Serif", fontSize=9, leading=11, alignment=TA_JUSTIFY, spaceBefore=6, spaceAfter=4),
    "cell": ParagraphStyle("cell", fontName="Serif", fontSize=8.4, leading=10.2, alignment=TA_LEFT),
    "cellr": ParagraphStyle("cellr", fontName="Serif", fontSize=8.4, leading=10.2, alignment=TA_RIGHT),
    "cellh": ParagraphStyle("cellh", fontName="Serif-Bold", fontSize=8.4, leading=10.2, alignment=TA_LEFT),
    "cellhr": ParagraphStyle("cellhr", fontName="Serif-Bold", fontSize=8.4, leading=10.2, alignment=TA_RIGHT),
    "ref": ParagraphStyle("ref", fontName="Serif", fontSize=9, leading=11, alignment=TA_LEFT, leftIndent=22, firstLineIndent=-22,
                          spaceAfter=2.5),
    "item": ParagraphStyle("item", fontName="Serif", fontSize=BODY, leading=12.6, alignment=TA_JUSTIFY, leftIndent=20,
                           bulletIndent=6, spaceAfter=1.5, bulletFontName="Serif", bulletFontSize=BODY),
    "math": ParagraphStyle("math", fontName="Serif", fontSize=9.8, leading=16, alignment=TA_LEFT, leftIndent=28),
    "code": ParagraphStyle("code", fontName="Mono", fontSize=8, leading=9.8, leftIndent=18),
}

# ---- inline markup ---------------------------------------------------------------------------------------------------


def fallback(s: str, base: str = "Serif") -> str:
    """Wrap characters missing from the base font in a font tag for the fallback font (outside tags)."""
    out = []
    for part in re.split(r"(<[^>]+>)", s):
        if part.startswith("<") and part.endswith(">"):
            out.append(part)
            continue
        out.append("".join(f'<font name="Fallback">{ch}</font>' if ord(ch) > 127 and ord(ch) not in COVER.get(base, set()) else ch
                           for ch in part))
    return "".join(out)


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def inline(s: str) -> str:
    codes: list[str] = []

    def keep_code(m):
        codes.append(m.group(1))
        return f"\x00{len(codes) - 1}\x00"

    s = re.sub(TICK + "([^" + TICK + "]+)" + TICK, keep_code, s)
    s = smart_quotes(esc(s))
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", s)
    s = re.sub(r"\b(" + "|".join(COMPONENTS) + r")\b", r'<font name="Mono" size="8.6">\1</font>', s)
    s = re.sub(r"Σ_\{([^}]*)\}", r"Σ<sub>\1</sub>", s)
    s = re.sub(r"(?<![\w>])([nrc])_([A-Za-z])\b", r"<i>\1</i><sub>\2</sub>", s)
    s = re.sub(r"\bk1\b", r"<i>k</i><sub>1</sub>", s)
    s = re.sub(r"(https?://[^\s<)]+[^\s<).,;])", r'<link href="\1" color="#1a4f8b">\1</link>', s)
    s = re.sub("\x00(\\d+)\x00", lambda m: f'<font name="Mono" size="8.6">{esc(codes[int(m.group(1))])}</font>', s)
    return fallback(s)


def smart_quotes(s: str) -> str:
    """Typographic quotes for running text (code spans are protected before this is called)."""
    s = re.sub(r'(^|[\s(\[{—/-])"', r"\1“", s)
    s = s.replace('"', "”")
    s = re.sub(r"(\w)'(\w)", r"\1’\2", s)
    s = re.sub(r"(^|\s)'", r"\1‘", s)
    return s.replace("'", "’")


def small_caps(text: str, size: float) -> str:
    return "".join(f'<font size="{size * 0.78:.2f}">{esc(ch.upper())}</font>' if ch.isalpha() and ch.islower() else esc(ch)
                   for ch in text)

# ---- tables ----------------------------------------------------------------------------------------------------------


def parse_row(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def make_table(lines: list[str], width: float) -> Table:
    header = parse_row(lines[0])
    aligns = ["r" if c.strip().endswith(":") else "l" for c in parse_row(lines[1])]
    rows = [parse_row(x) for x in lines[2:]]
    ncol = len(header)
    def sw(text: str, bold: bool = False) -> float:
        plain = re.sub(r"[*\x60]", "", text)
        width_ = 0.0
        for tok in re.split(r"(" + "|".join(COMPONENTS) + r")", plain):
            if tok in COMPONENTS:
                width_ += pdfmetrics.stringWidth(tok, "Mono", 8.6)
            else:
                width_ += pdfmetrics.stringWidth(tok, "Serif-Bold" if bold else "Serif", 8.4)
        return width_ * 1.04
    pad = 7.5
    natural, minimum = [], []
    for j in range(ncol):
        col = [(header[j], True)] + [((r[j] if j < len(r) else ""), False) for r in rows]
        natural.append(max(sw(t, b) for t, b in col) + pad)
        minimum.append(max(sw(w, b) for t, b in col for w in (t.split() or [""])) + pad)
    if sum(natural) <= width:
        widths = natural
    else:
        extra = width - sum(minimum)
        slack = [n - m for n, m in zip(natural, minimum)]
        widths = [m + extra * s / sum(slack) for m, s in zip(minimum, slack)] if extra > 0 else [width * m / sum(minimum) for m in minimum]
    data = []
    for i, r in enumerate([header] + rows):
        row = []
        for j in range(ncol):
            txt = r[j] if j < len(r) else ""
            if i == 0:
                style = st["cellhr"] if aligns[j] == "r" else st["cellh"]
            else:
                style = st["cellr"] if aligns[j] == "r" else st["cell"]
            row.append(Paragraph(inline(txt), style))
        data.append(row)
    t = Table(data, colWidths=widths, repeatRows=1, hAlign="CENTER")
    t.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (-1, 0), 1.0, colors.black),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
        ("LINEBELOW", (0, -1), (-1, -1), 1.0, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
        ("TOPPADDING", (0, 0), (-1, -1), 1.8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8),
    ]))
    return t

# ---- document --------------------------------------------------------------------------------------------------------


class FloatBlock(KeepTogether):
    """A caption and its table. When it does not fit in the rest of a page it floats: the text that follows is set
    first, and the block is placed as soon as it fits, at the latest at the top of the next page."""
    forced = False

    def split(self, aW, aH):
        # never split a caption from its table: if the block does not fit, move it whole to the next page
        self.wrap(aW, aH)
        return list(self._content) if self._H <= aH + 0.01 else []


def is_heading(f) -> bool:
    return isinstance(f, Paragraph) and getattr(f.style, "name", "") in ("h1", "h2")


class EndMarker(Spacer):
    def __init__(self):
        super().__init__(0, 0)



class Doc(BaseDocTemplate):
    def __init__(self, path: str):
        super().__init__(path, pagesize=A4, leftMargin=2.3 * cm, rightMargin=2.3 * cm, topMargin=2.4 * cm, bottomMargin=2.2 * cm,
                         title=RUNNING_TITLE, author="Marco Sassarini, Federico Cesarini",
                         subject="NowThen 1.1, December 2026", keywords="benchmark; memory brains; RAG; document lifecycle")
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="f",
                      leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=self.decorate)])
        self.pending: list[FloatBlock] = []

    def handle_flowable(self, flowables):
        fr = getattr(self, "frame", None)
        if fr is None or not flowables:
            return super().handle_flowable(flowables)
        avail = fr._y - fr._y1p
        at_top = getattr(fr, "_atTop", 0)
        f = flowables[0]
        if self.pending:
            if is_heading(f) or isinstance(f, (CondPageBreak, EndMarker)):
                # a float never crosses a section heading or the end of the document
                for blk in self.pending:
                    blk.forced = True
                flowables[0:0] = self.pending
                self.pending = []
                return super().handle_flowable(flowables)
            first = self.pending[0]
            first.wrapOn(self.canv, fr._aW, avail)
            if at_top or first._H <= avail:
                first.forced = True
                flowables.insert(0, self.pending.pop(0))
                f = first
        if is_heading(f) and len(flowables) > 1 and isinstance(flowables[1], FloatBlock) and not at_top:
            # a heading followed by a table: keep them on the same page
            _w, hh = f.wrapOn(self.canv, fr._aW, avail)
            nxt = flowables[1]
            nxt.wrapOn(self.canv, fr._aW, avail)
            if hh + f.getSpaceBefore() + nxt._H + 30 > avail:
                flowables.insert(0, FrameBreak())
                return super().handle_flowable(flowables)
        if isinstance(f, FloatBlock) and not f.forced:
            f.wrapOn(self.canv, fr._aW, avail)
            if self.pending or (f._H > avail and not at_top):
                self.pending.append(flowables.pop(0))
                return
        super().handle_flowable(flowables)

    def decorate(self, canvas, doc):
        canvas.saveState()
        w, h = A4
        if doc.page > 1:
            y = h - 1.55 * cm
            p = Paragraph(fallback(small_caps(RUNNING_TITLE, 8.6)), ParagraphStyle("rh", fontName="Serif", fontSize=8.6, leading=10))
            p.wrap(self.width * 0.8, 20)
            p.drawOn(canvas, self.leftMargin, y)
            q = Paragraph(small_caps(VERSION_TAG, 8.6), ParagraphStyle("rv", fontName="Serif", fontSize=8.6, leading=10, alignment=TA_RIGHT))
            q.wrap(self.width * 0.3, 20)
            q.drawOn(canvas, self.leftMargin + self.width * 0.7, y)
            canvas.setLineWidth(0.4)
            canvas.line(self.leftMargin, y - 3, self.leftMargin + self.width, y - 3)
        canvas.setFont("Serif", 9)
        canvas.drawCentredString(w / 2, 1.25 * cm, str(doc.page))
        canvas.restoreState()


def title_markup(title: str, width: float) -> str:
    """Break a title that does not fit on one line before its last 'for', or at the space nearest the middle."""
    style = st["title"]
    if pdfmetrics.stringWidth(title, style.fontName, style.fontSize) <= width:
        return inline(title)
    k = title.rfind(" for ")
    if k < 0:
        spaces = [i for i, c in enumerate(title) if c == " "]
        k = min(spaces, key=lambda i: abs(i - len(title) / 2))
    return inline(title[:k]) + "<br/>" + inline(title[k + 1:])


def front_matter(lines: list[str], W: float) -> tuple[list, int]:
    version, doi = lines[0].strip(), lines[1].strip()
    i = 2
    while not lines[i].startswith("# "):
        i += 1
    title = lines[i][2:].strip()
    i += 1
    while not lines[i].startswith("**"):
        i += 1
    authors = lines[i].strip("* ").split(", ")
    while not lines[i].startswith("## Abstract"):
        i += 1
    i += 1
    abstract = []
    while not lines[i].startswith("**Keywords**"):
        if lines[i].strip():
            abstract.append(lines[i].strip())
        i += 1
    keywords = lines[i].replace("**Keywords**", "").strip()
    i += 1
    vline = " · ".join(small_caps(x.strip().title() if x.strip().isupper() else x.strip(), 10.5) for x in version.split("·"))
    story = [Spacer(1, 0.2 * cm), Paragraph(fallback(vline), ParagraphStyle("v", parent=st["center"], fontSize=10.5)),
             Spacer(1, 2), Paragraph(inline(doi), st["center"]), Spacer(1, 0.35 * cm),
             HRFlowable(width="100%", thickness=1.6, color=colors.black, spaceAfter=7),
             Paragraph(title_markup(title, W), st["title"]), Spacer(1, 3),
             HRFlowable(width="100%", thickness=0.6, color=colors.black, spaceBefore=4, spaceAfter=10),
             Paragraph(("&nbsp;" * 12).join(inline(a) for a in authors), st["authors"]),
             Spacer(1, 0.3 * cm), Paragraph(small_caps("Abstract", 11), ParagraphStyle("ah", parent=st["center"], fontSize=11)),
             Spacer(1, 3)]
    story += [Paragraph(inline(p), st["abstract"]) for p in abstract]
    story += [Spacer(1, 5), Paragraph("<b><i>Keywords</i></b>&nbsp; " + inline(keywords), st["abstract"]), Spacer(1, 0.3 * cm)]
    return story, i


def build(md_path: Path, out_path: Path) -> None:
    global COVER
    COVER = register_fonts()
    lines = md_path.read_text(encoding="utf-8").splitlines()
    doc = Doc(str(out_path))
    W = doc.width
    story, i = front_matter(lines, W)
    prev, in_refs = "heading", False
    block_start = re.compile(r"^(#|\||" + re.escape(FENCE) + r"|\*\*Table|\d+\.\s|- )")
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s.startswith(FENCE):
            kind = s[3:].strip()
            block = []
            i += 1
            while not lines[i].strip().startswith(FENCE):
                block.append(lines[i])
                i += 1
            i += 1
            story.append(Spacer(1, 3))
            if kind == "math":
                story += [Paragraph(inline(b.strip()), st["math"]) for b in block]
            else:
                story.append(XPreformatted(esc("\n".join(block)), st["code"]))
            story.append(Spacer(1, 5))
            prev = "block"
            continue
        if s.startswith("## ") or s.startswith("### "):
            lvl = "h1" if s.startswith("## ") else "h2"
            head = s.lstrip("#").strip()
            if head == "References" or head.startswith("Appendix A"):
                story.append(CondPageBreak(8 * cm))
            in_refs = head == "References"
            story.append(Paragraph(inline(head), st[lvl]))
            prev = "heading"
            i += 1
            continue
        if s.startswith("**Table"):
            j = i + 1
            while not lines[j].strip():
                j += 1
            tbl = []
            while j < len(lines) and lines[j].strip().startswith("|"):
                tbl.append(lines[j])
                j += 1
            story.append(FloatBlock([Paragraph(inline(s), st["caption"]), make_table(tbl, W), Spacer(1, 8)]))
            i = j
            prev = "block"
            continue
        if in_refs and re.match(r"^\[\d+\]", s):
            m = re.match(r"^\[(\d+)\]\s*(.*)$", s)
            story.append(Paragraph(f"[{m.group(1)}]&nbsp;&nbsp;" + inline(m.group(2)), st["ref"]))
            i += 1
            continue
        m = re.match(r"^(\d+)\.\s+(.*)$", s)
        if m or s.startswith("- "):
            bullet, txt = (m.group(1) + ".", m.group(2)) if m else ("•", s[2:])
            story.append(Paragraph(inline(txt), st["item"], bulletText=bullet))
            i += 1
            prev = "list"
            continue
        para = [s]
        i += 1
        while i < len(lines) and lines[i].strip() and not block_start.match(lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        if prev == "para":
            style = ParagraphStyle("bi", parent=st["body"], firstLineIndent=14)
        else:
            style = ParagraphStyle("b0", parent=st["body"], spaceBefore=3 if prev in ("block", "list") else 0)
        story.append(Paragraph(inline(" ".join(para)), style))
        prev = "para"
    story.append(EndMarker())
    doc.build(story)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", default=str(HERE / "nowthen-paper.md"))
    ap.add_argument("--out", default=str(HERE / "nowthen-paper.pdf"))
    a = ap.parse_args()
    build(Path(a.md), Path(a.out))
    try:
        from pypdf import PdfReader
        print(f"{a.out}: {len(PdfReader(a.out).pages)} pages")
    except ImportError:
        print(a.out)


if __name__ == "__main__":
    main()
