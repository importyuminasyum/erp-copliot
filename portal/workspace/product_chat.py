"""Read-only product follow-ups. The conversation supplies a lookup key, never evidence."""
import re

from app.flow.workcase_model import valid_number
from . import delivery, release_demo, shipments
from .events import record
from .product_erp import Access, STATUS

LABELS = {"ecr":"ECR 번호", "bom":"BOM", "lot":"LOT", "production":"생산 이력", "customer":"출하 고객"}
FIELDS = re.compile(
    r"(?:(?P<ecr>ECR|설계변경요청서?)|(?P<bom>BOM|자재명세서|부품구성)|(?P<lot>LOT|로트|랏)|"
    r"(?P<production>생산(?:이력|기록|내역|현황|진행상황)|제조(?:이력|기록|내역)|작업지시서?)|"
    r"(?P<customer>(?:출하|납품|출고)?고객사?|납품처|출하처|어디(?:에|로)?(?:납품|출하)(?:했어|됐어)?))"
    r"(?:NO\.?|번호|넘버)?(?:리스트|목록|내역|정보|구성|상세)?(?:은|는|이|가|을|를|도|까지)?(?:좀)?"
    r"(?:뭐(?:야|지|예요|에요|인가요)?|몇번(?:이야|인가요)?|누구(?:야|지|인가요)?|어디(?:야|지|인가요)?|"
    r"확인|검색|조회|찾아|보여|알려|보고싶어)?(?:해)?(?:줘|주세요|줄래요?|요)?[?.!~]*", re.I)
PREFIX = re.compile(r"^(?:그럼|그러면|그래서|다음은|그리고|그)?(?:이|해당|같은|위|방금본)?(?:제품|품목|품번|부품|도면)?(?:의|관련|에대한|에연결된)?")
# A field followed by a value (LOT R-..., ECR No. 123) is still a product search.
CODE = re.compile(r"^(?:품번\s*)?([A-Z0-9]+(?:[-_./][A-Z0-9]+)+|[A-Z]*\d[A-Z0-9]*)(?:의|은|는)?\s+", re.I)


# Accept a source qualifier on either side of a BOM request. Never strip
# ERP from item codes (e.g. ERP-42) or change the other product intents.
BOM_SOURCE = re.compile(
    r"(?<![A-Z0-9_./-])ERP(?:\s*NEXT)?(?:\s*서버)?(?![A-Z0-9_./-])"
    r"(?:에\s*있는|에\s*등록된|에서|상의|의|기준)?", re.I)
BOM_LIST = re.compile(r"(?:전체|모든|전부)?(?:BOM|자재명세서|부품구성)(?:전체|목록|리스트|일람)?"
                      r"(?:을|를)?(?:좀)?(?:확인|조회|검색|보여|알려|찾아)?(?:해)?(?:줘|주세요|줄래요?|요)?[?.!~]*", re.I)


def intent(text, previous_item=""):
    scenario = release_demo.SCENARIO
    if release_demo.enabled(scenario["item"]):
        compact = re.sub(r"\s+", "", text.upper())
        if re.fullmatch(re.escape(scenario["ecr"]["number"]) + r"(?:조회|경로|이력|흐름|알려줘|보여줘)?[?.!]*", compact):
            return "ecr", scenario["item"]
        if re.fullmatch(r"(?:그럼)?(?:JM-3(?:의)?)?ECR(?:요청)?(?:부터|에서|→)(?:ECN|승인|도면|출도|생산|적용|출하|고객|까지|,|→|전체|경로|이력|흐름|알려줘|보여줘|조회|확인|해줘|[?.!])+", compact):
            return "ecr", scenario["item"] if scenario["item"] in compact else ""
    start = re.sub(r"^(?:그럼|그러면|그리고)\s*", "", text)
    if re.search(r"BOM|자재\s*명세서|부품\s*구성", start, re.I):
        cleaned = BOM_SOURCE.sub(" ", start).strip()
        request = re.sub(r"\s+", "", cleaned)
        if re.fullmatch(r"BOM(?:은|이)?뭐야[?]*", request, re.I):
            return "", ""  # Let the ERP guide explain the term.
        if BOM_LIST.fullmatch(request):
            if not previous_item or re.search("전체|모든|전부|목록|리스트|일람", request):
                return "bom_list", ""
            return "bom", ""
        # Both 'JM-3 BOM' and 'BOM JM-3' override an earlier selection.
        parts = re.split(r"^(BOM|자재명세서|부품구성)\s+", cleaned, flags=re.I)
        if len(parts) == 3:
            _, field, tail = parts
            item = CODE.match(tail + " ")
            if item and BOM_LIST.fullmatch(field + re.sub(r"\s+", "", tail[item.end():])):
                return "bom", item[1].upper()
        item = CODE.match(cleaned)
        rest = re.sub(r"\s+", "", cleaned[item.end():] if item else cleaned)
        match = FIELDS.fullmatch(rest) or FIELDS.fullmatch(PREFIX.sub("", rest))
        if match and match.lastgroup == "bom":
            return "bom", item[1].upper() if item else ""
    code = CODE.match(start)
    query = start[code.end():] if code else start
    compact = re.sub(r"\s+", "", query)
    match = FIELDS.fullmatch(compact) or FIELDS.fullmatch(PREFIX.sub("", compact))
    if not match:
        return "", ""
    return match.lastgroup, code[1].upper() if code else ""


def references(history, field):
    result = {}
    for doc in history["documents"]:
        for kind, value in doc["refs"]:
            if kind == field:
                result.setdefault(value, f"{doc['label']} · {doc['title']}")
    for value in history["aliases"].get(field, []):
        result.setdefault(value, "공유 대응표")
    return [f"{value} · {origin}" for value, origin in result.items()]


def lot_rows(access, key):
    rows = [f"자체 LOT · {row}" for row in references(access.history(key, focus="lot"), "lot")]
    # A component batch belongs to the material, not to the serialised assembly.
    inputs = {}
    for doc in shipments.parents(access, "Stock Entry Detail", "Stock Entry", key):
        if doc.get("purpose") != "Manufacture" or doc.get("status") == "Cancelled":
            continue
        lines = [r for r in doc.get("items") or [] if shipments.positive(r)]
        outputs = [r for r in lines if r.get("is_finished_item") == 1 and r.get("t_warehouse")]
        if len(outputs) != 1 or outputs[0].get("item_code") != key:
            continue
        for line in lines:
            part = line.get("item_code")
            if (not part or part == key or not line.get("s_warehouse") or line.get("t_warehouse")
                    or line.get("is_finished_item") or not access.get("Item", part)):
                continue
            batches = [line["batch_no"]] if line.get("batch_no") else [
                r.get("batch_no") for r in shipments.bundle_entries(access, "Stock Entry", doc, line)]
            for lot in filter(None, batches):
                inputs.setdefault((part, lot), set()).add(doc["name"])
    for (part, lot), entries in sorted(inputs.items()):
        sample = sorted(entries)[0]
        rows.append(f"투입 부품 {part} · LOT {lot} · 제조 전표 {len(entries)}건 ({sample})")
    return rows


def bom_rows(access, key):
    rows = []
    for bom in access.rows("BOM", [["item", "=", key]]):
        if bom.get("item") != key or bom.get("docstatus") == 2:
            continue
        components = list(dict.fromkeys(r["item_code"] for r in bom.get("items") or []
                                        if r.get("item_code") and shipments.positive(r)))
        state = "작성 중" if bom.get("docstatus") != 1 else ("비활성" if bom.get("is_active") == 0 else "제출")
        detail = " · ".join(components[:8])
        if len(components) > 8:
            detail += f" 외 {len(components)-8}개"
        rows.append(f"{bom['name']} · {state}" + (f" · 구성품 {detail}" if detail else ""))
    for bom in shipments.parents(access, "BOM Item", "BOM", key):
        if bom.get("item") and any(r.get("item_code") == key and shipments.positive(r) for r in bom.get("items") or []):
            rows.append(f"{bom['name']} · 상위 품번 {bom['item']} · 구성에 포함")
    return rows


def production_rows(access, key):
    rows = []
    for order in access.rows("Work Order", [["production_item", "=", key]]):
        if order.get("production_item") != key:
            continue
        state = order.get("status") or {0:"작성 중", 1:"제출", 2:"취소"}.get(order.get("docstatus"), "")
        rows.append(f"작업 지시 {order['name']} · {STATUS.get(state, state)}")
    entries = list(shipments.parents(access, "Stock Entry Detail", "Stock Entry", key))
    paths = [p for finished in (True, False)
             for p in shipments.build_paths(access, key, finished=finished, entries=entries)]
    builds = []
    for path in sorted(paths, key=lambda p:(p["date"],p["entry"],p["serial"]), reverse=True):
        target = "생산" if path["product"] == key else f"투입 → {path['product']} 생산"
        builds.append(" · ".join(filter(None, (path["date"], target, path["serial"], path["entry"], path["order"]))))
    return builds + rows


def customers(request, key):
    data = delivery.answer(request, "출하 고객", key)
    direct = data.get("deliveries", [])
    assembled = [p["delivery"] for p in data.get("assembly", []) if p["delivery"]]
    lines = []
    for label, notes in (("직접 출하", direct), ("완제품 출하", assembled)):
        names = list(dict.fromkeys(n["customer"] for n in notes if n.get("customer")))
        if names:
            lines.append(f"{label} 고객 · " + ", ".join(names))
    if not lines:
        lines.append("출하 고객 미확인")
    detail = data["text"].removeprefix(f"{key} · ")
    data["text"] = "\n".join([f"{key} · " + lines[0], *lines[1:], detail])
    data["source"] = "ERPNext · 출하 고객"
    return data


def answer(request, field, key):
    label = LABELS[field]
    if not valid_number(key):
        return {"source":"조회 대상 확인", "text":f"{label} 조회를 위해 먼저 품번 하나를 선택하거나 입력하세요."}
    if field == "customer":
        return customers(request, key)
    access = Access(request)
    rows = []
    demo = None
    if access.item(key):
        if field == "ecr":
            history = access.history(key, focus=field)
            rows = references(history, field)
            demo = release_demo.from_history(access, key, history, trace=True)
        elif field == "lot":
            rows = lot_rows(access, key)
        elif field == "bom":
            rows = bom_rows(access, key)
        else:
            rows = production_rows(access, key)
    lines = [f"{key} · {label} {len(rows)}건", *rows[:10]] if rows else [
        f"{key} · 현재 열람 범위에서 {label} 자료를 확인하지 못했습니다."]
    if demo and demo.get("ecr"):
        lines = (lines if rows else []) + [f"{key} · " + release_demo.describe(demo)]
    elif not rows and field == "ecr":
        lines.append("설계 변경 요청 대장과 품번에 연결된 첨부 파일명을 확인하세요.")
    if len(rows) > 10:
        lines.append("10건까지 표시했습니다. 제품 이력에서 관련 문서를 확인하세요.")
    if rows and field == "bom":
        lines.append("실제 투입 여부는 생산 이력에서 확인하세요.")
    if access.notice():
        lines.append(access.notice())
    result = {"source":"ERPNext · " + label, "text":"\n".join(lines), "product_item":key}
    if field == "bom":
        result["query_choices"] = ["전체 BOM 목록"]
    if demo and demo.get("ecr"):
        result["ecr_path"] = demo
        result["source"] += " · 가상 시연 포함"
    record(request, "제품 후속 조회", f"{label} {len(rows)}건" + (" · 가상 ECR 연결" if "ecr_path" in result else ""))
    return result
