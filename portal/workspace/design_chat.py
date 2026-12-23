"""Read design directories and verify release evidence for a particular drawing."""
from datetime import datetime, timezone
from io import BytesIO
from itertools import islice
import re

import httpx
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.erp import ERPError, ERPSessionExpired
from app.flow.engineering import REF, identity, released
from app.flow.engineering_cases import is_drawing
from app.flow.release_log import read_log
from . import drawings, release_demo
from .events import record
from .product_erp import Access

LIST = re.compile(r"리스트|목록|명단|일람|모두|전부|전체")
RELEASE = re.compile(r"출도|도면.*(?:배포|발송|승인|적용|생산|구버전)|(?:배포|발송|적용|구버전).*도면|최신(?:개정|ECN).*적용", re.I)
FOLLOW_RELEASE = re.compile(r"^(?:그럼|그래서)?(?:최신본|최신버전|생산에|생산적용|미적용|구버전|배포메일|메일발송|어떤작업|어느작업)")
# Match a request for the field, leaving actual values like "ECN No. 155" to product search.
ECN_QUESTION = re.compile(
    r"ECN(?:NO\.?|번호|넘버|#)?(?:은|는|이|가|을|를)?(?:좀)?"
    r"(?:뭐(?:야|지|예요|에요|인가요)?|몇번(?:이야|인가요)?|얼마야|확인|검색|조회|찾아|보여|알려)?"
    r"(?:해)?(?:줘|주세요|줄래|줄래요|요)?[?.!~]*$", re.I)
LIMIT = 100


def intent(compact):
    if re.search(r"사용법|방법|절차|뜻|이란|삭제|그려|만들어|수정해|변경해|등록해", compact):
        return ""
    if RELEASE.search(compact) or re.search(r"최신도면(?:이뭐|뭐|이맞|맞|기준)|SIM-JM-\d+.*(?:적용|착수|도면|생산)", compact, re.I):
        return "release"
    if ECN_QUESTION.search(compact) and not re.fullmatch(r"ECN(?:이|은)?뭐.*", compact, re.I):
        return "ecn"
    if LIST.search(compact):
        if drawings.TERM.search(compact):
            return "drawings"
        if re.search(r"설계(?:팀|부서|부|실|과)?(?:의)?(?:자료|문서|파일|품목|품번|리스트|목록)", compact):
            return "design"
    return ""


def bounded(access, kind, filters):
    hits = list(islice(access.listing(kind, filters), LIMIT + 1))
    access.limited |= len(hits) > LIMIT
    for hit in hits[:LIMIT]:
        doc = access.get(kind, hit["name"], listed=True)
        if doc:
            yield doc


def bom_catalog(access, key=""):
    for bom in bounded(access, "BOM", []):
        code = bom.get("item")
        if access.get("Item", code) and (not key or key in (code.upper(), bom["name"].upper())):
            yield {"kind":"BOM", "title":bom["name"], "item":code, "open":True,
                   "document":"BOM:" + bom["name"], "status":{0:"작성 중", 1:"제출", 2:"취소"}.get(bom.get("docstatus"), "")}


def bom_list(request):
    access = Access(request)
    catalog = []
    for row in bom_catalog(access):
        if row["status"] == "취소":
            continue
        catalog.append(row)
        if len(catalog) == 10:
            break
    if catalog:
        text = f"현재 계정에서 열 수 있는 BOM {len(catalog)}건을 표시합니다. 품번별 구성과 상위 품목은 ‘구성 보기’에서 확인하세요."
        if len(catalog) == 10:
            text += "\n최대 10건까지 표시합니다. 다른 품번은 ‘품번 BOM’으로 검색하세요."
    else:
        text = "현재 열람 범위에서 BOM을 확인하지 못했습니다. 품번을 입력해 다시 조회하거나 설계 담당자에게 BOM 열람 권한을 확인하세요."
    if access.notice():
        text += "\n" + access.notice()
    record(request, "BOM 목록 조회", f"표시 {len(catalog)}건")
    return {"source":"ERPNext · BOM 목록", "text":text, "catalog":catalog, "bom_list":True}


def reference(erp, file):
    """A single ECN in a readable drawing is a reference, never evidence of mail by itself."""
    if not file.get("file_url") or not file["file_name"].lower().endswith(".pdf"):
        return "", ""
    try:
        mime, raw = drawings.content(erp, file)
        if mime != "application/pdf" or len(raw) > 12_000_000:
            return "", ""
        pdf = PdfReader(BytesIO(raw))
        if pdf.is_encrypted or len(pdf.pages) > 10:
            return "", ""
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    except ERPSessionExpired:
        raise
    except (ERPError, httpx.HTTPError, ValueError, KeyError, TypeError, PyPdfError, OSError, IndexError):
        return "", ""
    refs = {ref.upper() for ref in REF.findall(text) if ref.upper().startswith("ECN-")}
    approval = "도면 승인란 기재" if re.search(r"승인[ \t]*[:：][ \t]*[가-힣A-Za-z]", text) else ""
    return (next(iter(refs)) if len(refs) == 1 else ""), approval


def release_status(erp, file, code, log):
    ecn, approval = reference(erp, file)
    details = [v for v in (approval, f"도면 본문 {ecn}" if ecn else "") if v]
    status = "출도 미확인"
    if not ecn:
        details.append("도면과 연결된 ECN을 하나로 특정할 수 없습니다.")
    elif log["state"] == "unconfigured":
        details.append("승인·배포 메일 발송 대장이 연결되지 않았습니다.")
    elif log["state"] != "ready":
        details.append("현재 계정의 ECN 대장 조회 권한과 설정을 확인하세요.")
    else:
        rows = [r for r in log["rows"] if r["item"] == code and r["ecn"].upper() == ecn]
        proof, reason = released(rows, datetime.now(timezone.utc), zone=log["timezone"], strict=True)
        if proof:
            status = "연결 ECN 배포 확인"
            details.extend([f"승인 {proof['approved_at']}", f"배포 메일 발송 {proof['sent_at']}"])
        elif any(r["approved"] for r in rows) and not any(r["sent"] for r in rows):
            details.append("ECN 승인 기록은 있으나 배포 메일 발송 근거가 없습니다.")
        else:
            details.append(reason)
    return {"status": status, "evidence": " · ".join(details), "ecn": ecn}


def ecn_answer(erp, files):
    """Report references per readable drawing without assuming which revision is effective."""
    for row, file in files:
        row["drawing_ecn"], _ = reference(erp, file)
    if len(files) > 1:
        return "도면별 ECN 번호를 확인하세요. 생산 적용 기준은 각 도면의 출도 확인에서 볼 수 있습니다."
    row = files[0][0]
    if not row["drawing_ecn"]:
        return f"{row['item']} 도면 본문에서 ECN 번호를 하나로 확인할 수 없습니다. 원본을 확인하세요."
    return f"{row['item']} 도면의 ECN 번호는 {row['drawing_ecn']}입니다. 도면 본문 기준이며 출도 여부는 별도로 확인하세요."


def answer(request, text, scope, previous, drawing_name="", previous_drawing=""):
    access = Access(request)
    match = drawings.CODE.search(text)
    key = match[0].upper() if match else ""
    scenario = release_demo.SCENARIO
    focus = ""
    if scope == "release" and release_demo.enabled(scenario["item"]):
        focus = next((r["id"] for r in scenario["runs"] if r["id"] == key), "")
        if focus:
            key = scenario["item"]
    if not key and scope == "release" and previous and not LIST.search(text):
        key = previous.upper()
    if scope == "ecn":
        codes = {code.upper() for code in drawings.CODE.findall(text)}
        if not codes:
            key = previous.upper()
            drawing_name = drawing_name or previous_drawing
        if not key or len(codes) > 1:
            return {"source":"조회 대상 확인", "text":"ECN 번호를 확인할 품번 하나를 지정하거나 도면 목록에서 ‘ECN 번호’를 선택하세요."}
    mine = bool(re.search(r"내가|제가|본인|(?:^|\s)(?:내|제)\s", text))
    filters = [["attached_to_doctype", "in", list(drawings.PARENTS)]]
    if scope in ("release", "ecn") and drawing_name:
        filters.append(["file_name", "=", drawing_name])
    if mine:
        filters.append(["modified_by", "=", request.employee["usr"]])
    files, catalog = [], []
    for file in bounded(access, "File", filters):
        title = file.get("file_name") or ""
        kind, parent = file.get("attached_to_doctype"), file.get("attached_to_name")
        if kind not in drawings.PARENTS or file.get("is_folder") or not title:
            continue
        if mine and file.get("modified_by") != request.employee["usr"]:
            continue
        if scope in ("release", "ecn") and drawing_name and title != drawing_name:
            continue
        drawing = is_drawing(title)
        if not drawing and (scope != "design" or kind == "Work Order"):
            continue
        doc = access.get(kind, parent)
        if not doc:
            continue
        code = parent if kind == "Item" else doc.get("item" if kind == "BOM" else "production_item")
        item = access.get("Item", code)
        if scope == "ecn" and (not item or code.upper() != key):
            continue
        if (not item or (key and key not in (code.upper(), parent.upper()) and key not in title.upper()
                          and not (scope == "release" and release_demo.enabled(code)
                                   and key == release_demo.SCENARIO["file_ecn"]))):
            continue
        if drawing:
            files.append((drawings.describe(request, file, code, item.get("item_name") or ""), file))
        else:
            ref = identity(title)
            catalog.append({"kind": ref[:3] if ref else "첨부", "title": title, "item": code, "open": True,
                            "document": "File:" + file["name"]})
    files.sort(key=lambda pair: pair[0]["modified"], reverse=True)
    if scope == "design" and not mine:
        catalog.extend(bom_catalog(access, key))
        items = {doc["name"]:doc for doc in bounded(access, "Item", [])}
        codes = set(items) | {name for team, name in access.shared if team == "설계"}
        for code in sorted(codes):
            if not key or code.upper() == key:
                catalog.append({"kind":"품목", "title":items.get(code, {}).get("item_name") or code,
                                "item":code, "open":code in items, "document":"Item:" + code})
    if scope == "ecn":
        label = "도면 ECN 번호"
        access.limited |= len(files) > drawings.RESULT_LIMIT
        files = files[:drawings.RESULT_LIMIT]
        message = ecn_answer(request.erp, files) if files else ""
    elif scope == "release":
        access.limited |= len(files) > 5
        files = files[:5]
        log = read_log(request.erp, sorted({r["item"] for r, _ in files}), {})
        for row, file in files:
            row["release"] = release_status(request.erp, file, row["item"], log)
            demo = release_demo.for_file(row["item"], file, row["release"]["ecn"], access=access)
            if demo:
                row["drawing_demo"] = demo
                row["focus_run"] = focus
        label = "도면 출도 확인"
        message = "승인 후 배포 메일 발송까지 확인한 ECN만 배포로 표시합니다. 도면 첨부일은 출도일과 다릅니다."
        if len(files) == 1:
            state = files[0][0]["release"]
            message = state["status"] + " · " + state["evidence"]
        if len(files) == 1 and files[0][0].get("drawing_demo"):
            message = release_demo.describe(files[0][0]["drawing_demo"], focus)
        if any(row["release"]["status"] == "출도 미확인" and not row.get("drawing_demo") for row, _ in files):
            message += "\n설계팀에 해당 개정의 승인 시각과 배포 메일 발송 이력을 확인하세요."
    elif scope == "design":
        label = "설계팀 자료 목록"
        counts = {kind:sum(row["kind"] == kind for row in catalog) for kind in ("ECN","ECR","BOM","품목","첨부")}
        message = f"도면 {len(files)}건 · " + " · ".join(f"{kind} {n}건" for kind,n in counts.items() if n or kind in ("ECN","ECR"))
        message += "\n현재 계정에서 볼 수 있는 설계 자료와 공통 품목입니다."
    else:
        label = "도면 목록"
        message = f"조회된 도면 {len(files)}건 · 첨부 파일 수정일 순입니다. 출도 여부는 별도로 확인하세요."
    if not files and not catalog:
        message = "현재 조회 범위에서 해당 자료를 찾지 못했습니다. 품번과 첨부 열람 권한을 확인하세요."
    if access.limited:
        message += "\n권한 또는 조회 한도에 따라 일부 자료가 제외됐습니다. 종류별 최대 100건을 확인하며 ECN·출도 대조는 최근 도면 5건까지입니다."
    if any(row.get("drawing_demo") for row, _ in files):
        label = "가상 시연 · 도면 출도 및 생산 적용"
    record(request, label, f"도면 {len(files)}건 · 관련 자료 {len(catalog)}건")
    result = {"source":"ERPNext · " + label, "text":message, "drawings":[r for r,_ in files], "catalog":catalog}
    if scope == "ecn" and not files:
        result["product_item"] = key
    return result
