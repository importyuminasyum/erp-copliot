"""Print reviewed values as paginated Korean tables, with no markup interpretation."""
import io
import os
from pathlib import Path
from threading import RLock

from rest_framework.exceptions import ValidationError

LOCK = RLock()


def local_font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont, TTFError
    name = "CopilotKorean"
    if name in pdfmetrics.getRegisteredFontNames():
        return name
    candidates = [os.getenv("COPILOT_PDF_FONT"), "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
                  "/Library/Fonts/Arial Unicode.ttf", "C:/Windows/Fonts/malgun.ttf",
                  "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"]
    for filename in candidates:
        if not filename or not Path(filename).is_file():
            continue
        try:
            font = TTFont(name, filename)
            if font.face.charToGlyph.get(ord("한")):
                pdfmetrics.registerFont(font)
                return name
        except (OSError, TTFError):
            continue
    raise ValidationError("한글 PDF 글꼴을 찾지 못했습니다. 서버의 COPILOT_PDF_FONT에 한글 TTF 경로를 지정하세요.")


def wrap(text, font, size, limit):
    from reportlab.pdfbase.pdfmetrics import stringWidth
    lines, line, used = [], "", 0
    for char in text.expandtabs(4):
        unit = stringWidth(char, font, size)
        if char == "\n" or used + unit > limit:
            lines.append(line)
            line, used = "", 0
            if char == "\n":
                continue
        line += char
        used += unit
    return lines + [line]


def render(tables):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.pdfbase.pdfmetrics import stringWidth, getFont
    # ReportLab shares the embedded font registry across requests.
    with LOCK:
        font = local_font()
        output = io.BytesIO()
        w, h = landscape(A4)
        doc = Canvas(output, pagesize=(w, h), pageCompression=1)
        doc.setTitle("ERP Copilot | 검토용 표")
        margin, size, available = 36, 10, w-72
        navy, teal, muted = "#142F46", "#00695F", "#486372"

        def label(x, y, text, pt=size, color=navy):
            doc.setFillColor(color)
            doc.setFont(font, pt)
            doc.drawString(x, y, text)

        def draw(row, y, index):
            height = max(29, max(map(len, row))*14 + 14)
            if y-height < 52:
                return None
            doc.setFillColor(navy if index == 0 else "#EDF6F4" if index%2 else "#F7F9FC")
            doc.rect(margin, y-height, available, height, fill=1, stroke=0)
            x = margin
            for j, lines in enumerate(row):
                for n, line in enumerate(lines):
                    label(x+8, y-17-n*14, line, color="#FFFFFF" if index == 0 else navy)
                x += widths[j]
                if j+1 < len(row):
                    doc.setStrokeColor("#486372" if index == 0 else "#D8E4E9")
                    doc.line(x, y-height, x, y)
            return y-height

        def start():
            if doc.getPageNumber() > 100:
                raise ValidationError("PDF가 100쪽을 넘습니다. 표를 나누어 변환하세요.")
            doc.setFillColor(teal)
            doc.rect(margin, h-29, 26, 3, fill=1, stroke=0)
            label(margin+35, h-31, "ERP COPILOT   /   문서 변환", 10, teal)
            title = group["name"]
            pt = min(18, 590/max(1, stringWidth(title, font, 1)))
            label(margin, h-64, title, pt)
            label(w-169, h-62, f"{len(rows)}행   /   {col+1}–{col+count}열", 10, muted)
            label(margin, 26, "변환본   ·   문서의 값과 단위는 원본을 기준으로 확인하세요.", 9, muted)
            label(w-91, 26, f"{doc.getPageNumber():02d}   /   PDF", 9, teal)
            return draw(prepared[0], h-83, 0)

        for group in tables:
            values = group["rows"]
            chars = set(group["name"]).union(*(set(v) for r in values for v in r))
            if any(ord(c) > 127 and not getFont(font).face.charToGlyph.get(ord(c)) for c in chars):
                raise ValidationError("현재 한글 글꼴에 없는 기호가 있습니다. 값을 확인하거나 XLSX로 저장하세요.")
            for col in range(0, len(values[0]), 8):
                rows = [r[col:col+8] for r in values]
                count = len(rows[0])
                weights = [max(36, min(290, max(stringWidth(v, font, size) for v in column)))
                           for column in zip(*rows)]
                widths = [54 + (available-54*count)*v/sum(weights) for v in weights]
                prepared = [[wrap(s, font, size, widths[i]-16) for i,s in enumerate(row)] for row in rows]
                y = start()
                if y is None:
                    raise ValidationError("첫 행이 PDF 한 쪽을 넘습니다. 긴 문장을 나눠 주세요.")
                for i, row in enumerate(prepared[1:], 1):
                    y = draw(row, y, i)
                    if y is None:
                        doc.showPage()
                        y = draw(row, start(), i)
                        if y is None:
                            raise ValidationError(f"{i+1}행이 너무 깁니다. 값을 나누거나 XLSX로 저장하세요.")
                doc.showPage()
        doc.save()
        return output.getvalue()
