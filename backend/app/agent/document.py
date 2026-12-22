"""문서 → 텍스트(페이지별).

기본은 pypdf(가볍고 설치가 쉬움). DOCLING=1 이고 docling이 설치돼 있으면 Docling으로
표 구조를 살린 마크다운을 만든다. 우리 성적서는 글자가 들어 있는 PDF라 OCR은 끈다(메모리 절약).
"""
import os
from pathlib import Path


def read_pdf(path: Path) -> dict:
    if os.environ.get("DOCLING") == "1":
        try:
            return _docling(path)
        except ImportError:
            pass  # 설치 안 됐으면 pypdf로
    return _pypdf(path)


def page_text(reader) -> list[str]:
    # 일부 PDF 글꼴은 띄어쓰기를 제어 문자로 추출한다. 값 사이 경계를 보존한다.
    return [(p.extract_text() or "").replace("\x01", " ") for p in reader.pages]


def _pypdf(path: Path) -> dict:
    from pypdf import PdfReader

    pages = page_text(PdfReader(str(path)))
    return {"engine": "pypdf", "pages": pages}


def _docling(path: Path) -> dict:  # 맥에서 확인 필요 (작업 공간에서는 모델 다운로드가 막혀 미확인)
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    opts = PdfPipelineOptions(do_ocr=False)
    conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    doc = conv.convert(str(path)).document
    pages = [doc.export_to_markdown(page_no=i) for i in sorted(doc.pages)]
    return {"engine": "docling", "pages": pages}
