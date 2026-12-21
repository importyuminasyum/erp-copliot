"""사용자 권한으로 다시 읽은 업무 흐름 안에서만 선택 항목 질문에 답한다."""
import re
from collections import defaultdict

WRITE = re.compile(r"(?:승인|반려|결재|거절|등록|차단|중지|해제|입고|출고|출하|삭제|발송|적용|변경|반영|수정|취소|처리)(?:을|를)?(?:해|시켜|부탁|하자|바람|해주세요)|바꿔|지워|보내줘")
CODE = re.compile(r"(?<![A-Z0-9_-])(?:[A-Z0-9]+-)+[A-Z0-9]*\d[A-Z0-9-]*(?![A-Z0-9-])", re.I)


def topic(q, classify):
    text = re.sub(r"\s+", "", q)
    if WRITE.search(text):
        return "change"
    if re.search("매출|원가|단가|급여|연락처|전화번호|불량률|이메일주소", text):
        return "unknown"
    if re.search("출하|출고|납품처|배송|어디로.*나갔", text):
        return "shipment"
    if re.search("불합격|재검사|판정|검사결과|검사이력|불량|위험|품질|문제|백래시", text):
        return "quality"
    if re.search("연결|관련.*(문서|서류)|앞뒤|역추적|이전단계|다음단계|추적", text):
        return "links"
    if re.search("고객|영향", text):
        return "shipment"
    if "경로" in text:
        return "links"
    if re.search("생산|작업지시|만들|만든|제조|제작", text):
        return "production"
    if re.search("재고|창고|수량|보관|위치", text):
        return "stock"
    if re.search("요약|내용|상태|담당|부서|판정|불합격|합격|검사|결과|근거|수치|기준|언제|설명|메모|어떤|뭐야|알려|품번|문서번호|승인", text):
        return "summary"
    # 모델은 의도만 고른다. 결과에는 모델이 작성한 문장이나 수치를 사용하지 않는다.
    return {"impact":"shipment", "flow":"links", "stock":"stock", "inspection":"summary",
            "change":"change"}.get(classify(q), "unknown")


def paths(trace, nodes, start, reverse=False):
    edges = defaultdict(list)
    src, dst = ("target", "source") if reverse else ("source", "target")
    for edge in trace.get("edges", []):
        edges[edge[src]].append(edge[dst])
    queue = list(start)
    seen = set(queue)
    for key in queue:
        for linked in edges[key]:
            if linked in nodes and linked not in seen:
                queue.append(linked)
                seen.add(linked)
                yield nodes[linked]


def mark_customers(trace, nodes, shipped_units, marked):
    customers = {unit["id"]: unit["shipped"].get("customer") for unit in shipped_units if unit.get("shipped")}
    for edge in trace.get("edges", []):
        target = nodes.get(edge["target"])
        if target and target["kind"] == "customer" and customers.get(edge["source"]) == target["label"]:
            marked.add(target["id"])


def answer(graph, focus, number, question, classify):
    docs = {d["id"]:d for d in graph["docs"]}
    trace = graph.get("trace") or {}
    nodes = {n["id"]:n for n in trace.get("nodes", [])}
    doc, node = docs.get(focus), nodes.get(focus)
    if (not doc and not node) or (number and (not doc or number not in doc.get("numbers", []))):
        raise KeyError(focus)
    lot = graph["lot"]
    allowed = [lot]
    if doc:
        allowed.extend([number] if number else doc.get("numbers", [doc["number"]]))
        allowed.extend([doc.get("serial"), doc.get("item_code"), doc.get("reference")])
    else:
        allowed.extend([node["label"], node.get("item_code"), node.get("made_by"),
                        (node.get("shipped") or {}).get("delivery_note")])
    codes = {c.upper() for value in allowed if value for c in CODE.findall(value)}
    if any(c.upper() not in codes for c in CODE.findall(question)):
        return {"text":"현재 선택과 다른 번호가 있습니다. 흐름도에서 해당 문서나 제품을 선택해 주세요.", "source":"선택 범위 확인"}
    kind = topic(question, classify)
    if kind == "change":
        return {"text":"읽기 전용입니다. 요청한 변경은 실행하지 않았습니다.", "source":"읽기 전용"}
    if kind == "unknown":
        return {"text":"선택 항목의 기록으로 확인하기 어렵습니다. 아래 추천 질문을 이용해 주세요.", "source":"조회 범위"}
    refs = []
    # 답변 근거는 표시 문자열이 아닌 현재 권한으로 조회한 그래프 ID로 전달한다.
    marked = {focus} if node else set()

    def cite(d, slip=None):
        ref = {"id":d["id"], "number":slip or d["number"]}
        if ref not in refs:
            refs.append(ref)

    if doc:
        lines = [f"{doc['label']} · {number or doc['number']}"]
        if kind == "links":
            for edge in graph["links"]:
                if focus not in (edge["source"],edge["target"]):
                    continue
                forward = focus == edge["source"]
                key = edge["target" if forward else "source"]
                other = docs.get(key)
                if other:
                    label = other["label"] + " " + other["number"]
                    cite(other)
                elif key == "stage:material":
                    label = "LOT " + lot
                    marked.update(n["id"] for n in nodes.values() if n["kind"] == "lot" and n["label"] == lot)
                else:
                    continue
                strength = "강한 연결" if edge["strength"] == "strong" else "약한 연결 · 확인 필요"
                lines.append(f"{'다음' if forward else '이전'} · {label} ({edge['via_label']}, {strength})")
            if len(lines) == 1:
                lines.append("조회 범위에서 직접 연결된 문서를 찾지 못했습니다.")
            elif number and doc.get("count",1)>1:
                lines.append("연결은 문서 묶음 기준입니다. 개별 전표의 연결은 원본에서 확인하세요.")
        elif not (number and doc.get("count",1)>1):
            for key,label in [("dept","담당 부서"),("date","기록일"),("status","상태"),("item_code","품번"),
                              ("reference","관리 번호"),("value","내용"),("note","메모")]:
                if value := doc.get(key):
                    lines.append(f"{label} · {value}")
        else:
            lines.append("묶음 문서의 공통 값 대신 선택한 전표와 연결된 생산·출하 기록을 확인합니다.")
        slips = [number] if number else doc.get("numbers", [doc["number"]])
        roots = [n for n in nodes.values() if n["kind"]=="unit" and (
            n["label"] == doc.get("serial") or n.get("made_by") in slips or
            (n.get("shipped") or {}).get("delivery_note") in slips)]
    else:
        lines = [f"{lot} · {node['label']}"]
        roots = [node]
        if kind == "links":
            for related in docs.values():
                if related.get("serial") == node["label"]:
                    lines.append(f"관련 문서 · {related['label']} {related['number']}")
                    cite(related)
            for reverse, label in [(True,"이전"), (False,"다음")]:
                for n in paths(trace,nodes,[focus],reverse):
                    lines.append(f"{label} · {n['label']}")
                    marked.add(n["id"])
        if node["kind"] == "customer":
            roots = [nodes[e["source"]] for e in trace.get("edges",[]) if e["target"]==focus and e["source"] in nodes]
        if node.get("item_code"):
            lines.append("품번 · " + node["item_code"])
        if node["kind"]=="lot" and kind in ("stock","summary"):
            if graph.get("lot_blocked") is not None:
                lines.append("ERP 사용 중지" if graph["lot_blocked"] else "ERP 중지 설정 없음")
            for key,label in [("received_qty","입고량"),("stock_qty","재고")]:
                if graph.get(key) is not None:
                    uom = (graph.get("received_uom") or "개") if key == "received_qty" else "개"
                    lines.append(f"{label} · {graph[key]}{uom}")

    if kind == "quality" and node:
        checks = [d for d in docs.values() if d.get("kind") in ("incoming_inspection","recheck_report")]
        if checks:
            for ancestor in paths(trace, nodes, [focus], reverse=True):
                marked.add(ancestor["id"])
            lines.append("자재 LOT 검사 이력입니다. 개별 제품의 불량 판정은 별도 확인이 필요합니다.")
            for check in checks:
                lines.append(" · ".join(filter(None, [check["label"],check["number"],check.get("date"),
                                                      check.get("status"),check.get("value")])))
                cite(check)
        else:
            lines.append("이 LOT의 검사 결과를 조회 범위에서 확인할 수 없습니다.")

    # 같은 LOT의 다른 완제품으로 거슬러 올라가지 않고 선택된 가지를 따라간다.
    units = [n for n in roots if n["kind"]=="unit"]
    descendants = list(paths(trace,nodes,[n["id"] for n in roots]))
    downstream = [n for n in descendants if n["kind"]=="unit"]
    by_slip = {num:d for d in docs.values() for num in d.get("numbers", [])}
    if kind == "production" or (kind in ("summary","links") and units):
        for n in units or downstream:
            if slip := n.get("made_by"):
                marked.add(n["id"])
                lines.append(f"{n['label']} · 생산 전표 {slip} " + (n.get("made_at") or "")[:16])
                if slip in by_slip:
                    cite(by_slip[slip], slip)
    if kind == "stock" and not doc and node["kind"] != "lot":
        for n in units:
            if n.get("warehouse"):
                lines.append(f"{n['label']} · 기록 창고 {n['warehouse']} (실물 위치는 확인 필요)")
        lines.append("시리얼 기록만으로 현재 가용 재고 수량을 확정할 수 없습니다.")
    elif kind == "stock" and doc:
        lines.append("문서의 수량은 현재 가용 재고와 다를 수 있습니다. LOT를 선택해 재고를 확인하세요.")
    if doc and kind == "summary" and doc.get("kind") in ("delivery", "customer_claim"):
        marked.update(n["id"] for n in units)
        mark_customers(trace, nodes, units, marked)
    if kind == "shipment" or (not doc and kind in ("summary","links")):
        shipments = []
        sent = []
        restricted = []
        for n in units + downstream:
            if n.get("shipping_status") == "restricted":
                restricted.append(n["id"])
                continue
            shipped = n.get("shipped")
            if not shipped:
                continue
            sent.append(n)
            slip = shipped.get("delivery_note")
            shipments.append(" · ".join(filter(None, [n["label"],shipped.get("customer"),slip,(shipped.get("date") or "")[:10]])))
            if slip in by_slip:
                cite(by_slip[slip], slip)
        if shipments:
            # 선택한 가지와 출하 시리얼의 선행 경로가 만나는 지점만 표시한다.
            reachable = {n["id"] for n in roots + downstream}
            sent_ids = [n["id"] for n in sent]
            marked.update(sent_ids)
            marked.update(n["id"] for n in paths(trace, nodes, sent_ids, reverse=True) if n["id"] in reachable)
            mark_customers(trace, nodes, sent, marked)
            lines.append("출하 기록 · 시리얼 " + str(len(shipments)) + "개")
            lines.extend(shipments)
        if restricted:
            marked.update(restricted)
            lines.append(f"출하 조회 제한 · 시리얼 {len(restricted)}개는 출하 여부 확인 불가")
        elif not roots:
            lines.append("이 문서와 직접 연결된 출하 시리얼을 확인할 수 없습니다. LOT 전체로 확대 해석하지 마세요.")
        elif not shipments:
            marked.update(n["id"] for n in units)
            lines.append("연결된 출하 기록 미확인 · 실물 위치는 별도 확인하세요.")
    if kind=="production" and not any(n.get("made_by") for n in (units or downstream)):
        lines.append("선택한 항목과 연결된 생산 전표를 확인할 수 없습니다.")
    if doc and len(lines)==1:
        lines.append("표시할 상세 기록이 없습니다. 원본을 확인해 주세요.")
    if graph.get("unavailable"):
        lines.append("조회 제한 · " + ", ".join(m["label"] for m in graph["unavailable"]))
    source = doc.get("where_label") if doc else None
    return {"text": "\n".join(lines), "source": (source or "ERPNext") + " · 업무 흐름",
            "lot": lot, "references": refs[:10], "answer_nodes": sorted(marked)}
