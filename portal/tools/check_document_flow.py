"""Offline round trip for all existing evaluation PDFs. Does not query or change the ERP."""
import argparse
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ["PORTAL_MODE"] = "local"
import django
django.setup()
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import load_workbook
from pypdf import PdfReader
from workspace import conversion
from workspace.table_pdf import render


def check():
    logging.getLogger("pdfminer").setLevel(logging.ERROR)
    started = perf_counter()
    total = grids = 0
    for manifest in sorted((ROOT.parent / "eval").rglob("answers.json")):
        for case in json.loads(manifest.read_text(encoding="utf8")):
            path = manifest.parent / "reports" / case["file"]
            source = SimpleUploadedFile(path.name, path.read_bytes())
            tables, _ = conversion.read_pdf(source, False, [])
            conversion.validate(tables)
            book = load_workbook(BytesIO(conversion.spreadsheet(tables)))
            if len(book.worksheets) != len(tables):
                raise ValueError(f"시트 수 불일치 · {path.name}")
            for group, sheet in zip(tables, book.worksheets):
                values = [["" if v is None else str(v) for v in row] for row in sheet.values]
                if values != group["rows"]:
                    raise ValueError(f"추출 결과와 저장 셀 불일치 · {path.name}")
            output = PdfReader(BytesIO(render(tables)))
            if not output.pages or not all(page.extract_text().strip() for page in output.pages):
                raise ValueError(f"출력 PDF 확인 필요 · {path.name}")
            total += 1
            grids += int(any(" 표 " in g["name"] for g in tables))
    if not total:
        raise ValueError("검증용 PDF가 없습니다.")
    print(f"PDF {total}개 · 표 인식 {grids}개 · 행 단위 {total-grids}개 · XLSX 셀 대조 및 PDF 재열기 완료 · {perf_counter()-started:.1f}초")


def ocr():
    import pypdfium2 as pdfium
    source = ROOT.parent / "backend" / "samples" / "QC-2412-003_재검사_불합격.pdf"
    with pdfium.PdfDocument(source.read_bytes()) as pdf:
        out = BytesIO()
        pdf[0].render(scale=3).to_pil().save(out, format="PNG")
    tables, _ = conversion.read_pdf(SimpleUploadedFile("scan.png", out.getvalue()), True, [])
    values = " ".join(row[-1] for row in tables[0]["rows"])
    for target in ("QC-2412-003", "RD-80", "R-2411-07", "1.4"):
        print(f"OCR {target} · " + ("일치" if target in values else "원본 대조 필요"))
    print(f"대조 권장 {len(tables[0]['review'])}행")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--ocr", action="store_true")
    check()
    if args.parse_args().ocr:
        ocr()
