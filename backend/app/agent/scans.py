"""스캔 문서를 서버 안에서 읽고 사람이 확인한 내용만 읽기 전용으로 대조한다."""
import csv
import io
import json
import re
import subprocess
from pathlib import Path
from threading import BoundedSemaphore
from typing import Literal

from pydantic import BaseModel, Field

from . import rules
from .business_document import DocumentError, MAX_BYTES
from .extract import _ground
from .judge import judge

ENGINE = Path(__file__).resolve().parents[2] / ".venv/bin/copilot-ocr"
SLOTS = BoundedSemaphore(1)


class Review(BaseModel):
    kind: Literal["inspection", "order", "receipt"]
    pages: list[str] = Field(min_length=1, max_length=5)
    number: str = Field(default="", max_length=140)
    confirmed: bool = False


def group_lines(items):
    """표 안에서 같은 높이에 있는 칸을 한 행으로 합치고 원본 좌표를 보존한다."""
    rows = []
    def middle(item):
        return item["rect"][1] + item["rect"][3] / 2

    for item in sorted(items, key=middle):
        if not rows or abs(middle(rows[-1][0])-middle(item)) > min(rows[-1][0]["rect"][3], item["rect"][3]) * .55:
            rows.append([])
        rows[-1].append(item)
    result = []
    for row in rows:
        row.sort(key=lambda entry: entry["rect"][0])
        result.append({"text": " ".join(x["text"] for x in row),
                       "boxes": [x["rect"] for x in row], "uncertain": min(x["confidence"] for x in row) < .8})
    return result


CODE = re.compile(r"(?<![A-Za-z0-9-])[A-Z]{1,8}(?:-[A-Z]{1,8})?-\d{2,8}(?:-\d{2,10})?[A-Z]?(?![A-Za-z0-9-])", re.I)


def flag_code_differences(lines, codes):
    """영문 판독과 국문 판독이 같은 위치의 코드에서만 다르면 원본 확인을 돕는다."""
    for item in codes:
        candidates = CODE.findall(item["text"])
        if not candidates:
            continue
        x, y, w, h = item["rect"]
        matching = [line for line in lines if any(
            abs(y + h/2 - b - d/2) <= min(h,d)*.55 and x < a+c and a < x+w
            for a,b,c,d in line["boxes"])]
        if len(matching) != 1:
            continue
        row = matching[0]
        current = {v.upper() for v in CODE.findall(row["text"])}
        for code in candidates:
            if code.upper() not in current:
                row["uncertain"] = True
                options = row.setdefault("alternatives", [])
                if code not in options and len(options) < 5:
                    options.append(code)


def recognize(data, *, engine=None):
    engine = engine or ENGINE
    if not data or len(data) > MAX_BYTES or not data.startswith((b"%PDF-", b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
        raise DocumentError("8MB 이하의 PDF, PNG 또는 JPEG를 선택하세요.")
    if not engine.is_file():
        raise RuntimeError("이 서버에는 문서 인식기가 설치되지 않았습니다. 관리자에게 문의하세요.")
    if not SLOTS.acquire(blocking=False):
        raise RuntimeError("다른 문서를 인식 중입니다. 잠시 후 다시 시도하세요.")
    try:
        proc = subprocess.run([str(engine)], input=data, capture_output=True, timeout=60, check=False)
        if proc.returncode == 3:
            raise DocumentError("PDF는 5쪽, 단일 이미지는 4천만 화소 이하로 준비하세요.")
        if proc.returncode == 4:
            raise RuntimeError("서버에서 한국어 인식을 지원하지 않습니다.")
        if proc.returncode:
            raise DocumentError("문서를 읽지 못했습니다. 암호, 파일 형식과 해상도를 확인하세요.")
        pages = json.loads(proc.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        raise RuntimeError("인식기가 응답하지 않습니다. 파일 크기를 줄여 다시 시도하세요.") from exc
    finally:
        SLOTS.release()
    for page in pages:
        page["lines"] = group_lines(page["lines"])
        flag_code_differences(page["lines"], page.pop("codes", []))
    text = "\n".join(line["text"] for page in pages for line in page["lines"])
    if not text.strip():
        raise DocumentError("인식할 글자가 없습니다. 원본을 더 선명하게 촬영하세요.")
    compact = re.sub(r"\s+", "", text)
    kind = ("receipt" if re.search("거래명세|납품명세|입고번호", compact) else
            "order" if re.search("발주서|발주번호", compact) else
            "inspection" if re.search("성적서|백래시|Backlash|검사표", compact, re.I) else "")
    return {"kind": kind, "pages": pages, "engine":"Apple Vision"}


def inspect(review: Review):
    if not review.confirmed or any(not page.strip() for page in review.pages):
        raise DocumentError("모든 쪽을 원본과 대조하고 확인란을 선택하세요.")
    if sum(map(len, review.pages)) > 50000 or any(len(line) > 2000 for p in review.pages for line in p.splitlines()):
        raise DocumentError("확인한 문자는 문서당 5만 자, 한 줄에 2천 자 이내여야 합니다.")
    if review.kind == "inspection":
        fields = rules.extract(review.pages)
        judgment = judge(fields, _ground(fields, review.pages))
        return {"report": {k: fields[k] for k in ("doc_no", "item_code", "lot_no")},
                "checks": judgment["checks"], "missing": judgment["missing_required"],
                "warnings": list(dict.fromkeys(judgment["review_reasons"] + [
                    r["review"] for r in fields["measurements"] if r.get("review")]))}
    return None


def to_table(pages):
    # OCR 미리보기의 한 행이 대조 결과의 한 행과 일치하도록 줄을 보존한다.
    output = io.StringIO()
    writer = csv.writer(output)
    in_table = False
    for line in "\n".join(pages).split("\n"):
        cells = line.split()
        if any(c in ("품목코드", "품번", "item_code") for c in cells):
            in_table = True
        writer.writerow(cells if in_table else [line])
    return output.getvalue().encode()
