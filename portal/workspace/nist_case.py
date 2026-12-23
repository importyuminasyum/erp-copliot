"""Product and failure projections shared by the agent and both flow views."""
import re

from django.conf import settings
from rest_framework.exceptions import NotFound

from .product_keys import LABELS, candidate
from .product_nist import evidence
from . import nist_erp

DATASET = "nist-case"
CODE = "SIM-CASE-01"
NAME = "정밀 제어함"
ECN, ECR = "ECN-SIM-001", "ECR-SIM-001"
SERIAL = "SN-SIM-001"
CUSTOMER = "다온자동화(가상)"
PARTS = ("Box", "Plate", "Cover")
STAGES = ("설계 변경", "구매", "입고", "품질", "생산", "출하·고객")
QIF, MT = "QIF 실측", "MTConnect 가공"


def enabled():
    return settings.MODE == "showcase" and not settings.NIST_ONLY


def lot(part):
    return f"LOT-SIM-{part.upper()}-01"


def aliases():
    return {"name": [NAME, *PARTS, *(LABELS[p] for p in PARTS)],
            "code": [CODE, *(f"SIM-{p.upper()}" for p in PARTS)],
            "ecn": [ECN], "ecr": [ECR], "lot": [lot(p) for p in PARTS], "serial": [SERIAL]}


def search(query, request=None):
    if not enabled():
        return None
    if nist_erp.active():
        if not candidate(CODE,NAME,CODE,aliases(),query):
            return None
        case = nist_erp.scenario(request)
        item = candidate(CODE, case["name"], CODE, case["aliases"], query)
    else:
        item = candidate(CODE, NAME, CODE, aliases(), query)
    if item:
        return {**item, "dataset": DATASET, "origin": "simulated"}


def template():
    """Seed only, also used for offline demonstrations without a published site."""
    docs, edges, components = [], [], []

    def link(start, end, relation, basis="simulated"):
        edges.append({"source": start, "target": end, "relation": relation, "basis": basis})

    def add(stage, number, label, status, date, note, parents=(), refs=(), part=""):
        docs.append({"id": number, "origin": "simulated", "stage": STAGES[stage],
                     "label": label, "number": number, "title": number, "status": status,
                     "date": date, "note": note, "part": part, "refs": list(refs)})
        for parent in parents:
            link(parent, number, label)
        return number

    add(0, ECR, "영업 → 설계 · 변경 요청", "접수", "2026-11-02", "제어함 덮개 체결 위치 변경 요청.",
        refs=[["ecr", ECR], ["name", NAME]])
    add(0, ECN, "설계 변경 통지", "승인", "2026-11-03", "체결 위치와 조립 기준을 Rev.B로 변경.",
        [ECR], [["ecn", ECN]])
    release = add(0, "MAIL-SIM-001", "배포 메일", "발송 완료", "2026-11-04",
                  f"구매·품질·생산에 {ECN} 배포. 실제 메일은 발송하지 않았습니다.", [ECN])
    bom = add(0, "BOM-SIM-001", "자재 명세서", "Rev.B", "2026-11-04",
              "제어함 1대당 Box 본체, Plate 장착판, Cover 덮개 각 1개.", [release], [["code", CODE]])
    accepted = []
    for part in PARTS:
        suffix = part.upper()
        item = f"SIM-{suffix}"
        refs = [["code", item], ["name", part], ["name", LABELS[part]]]
        order = add(1, f"PO-SIM-{suffix}", "발주서", "발주 완료", "2026-11-05",
                    f"한결가공(가상) · {item} 1개 발주 · {ECN} 적용.", [bom], refs, part)
        receipt = add(2, f"GR-SIM-{suffix}", "입고 전표", "입고 완료", "2026-11-09",
                      f"{item} 1개 입고 · {lot(part)}", [order], [["lot", lot(part)]], part)
        check = add(3, f"QI-SIM-{suffix}", "입고 검사", "가상 승인", "2026-11-10",
                    f"{lot(part)} 1개 투입 승인. 시연용 판정이며 NIST의 개별 검사 결과는 그대로 보존합니다.",
                    [receipt], part=part)
        accepted.append(check)
        components.append({"part": part, "code": item, "lot": lot(part), "quantity": 1, "origin": "simulated",
                           "receipt": receipt, "inspection": check})
    work = add(4, "WO-SIM-001", "작업 지시", "생산 적용", "2026-11-11",
               f"배포된 {ECN} · Rev.B 기준으로 3개 부품을 각 1개씩 투입.", [release, *accepted])
    add(4, SERIAL, "완제품 생산 실적", "조립 완료", "2026-11-12",
        f"{CODE} 1대 조립 · {', '.join(c['lot'] for c in components)}", [work], [["serial", SERIAL]])
    delivery = add(5, "DN-SIM-001", "출하 전표", "출하 완료", "2026-11-13",
                   f"{SERIAL} 1대 → {CUSTOMER}", [SERIAL])
    customer_id = add(5, "CUST-SIM-001", "출하 고객", "인계 완료", "2026-11-13",
        f"{CUSTOMER} · {NAME} 1대 인수.", [delivery])
    docs[-1]["title"] = CUSTOMER

    return {"id":CODE,"name":NAME,"code":CODE,"dataset":DATASET,"origin":"simulated",
            "aliases":aliases(),"documents":docs,"provider":"local",
            "chain":{"stages":STAGES,"components":components,"edges":edges,"work":work,
                     "delivery":delivery,"customer_id":customer_id,"customer":CUSTOMER,
                     "serial":SERIAL,"ecn":ECN,"ecr":ECR,"references":[QIF,MT]}}


def history(code, request=None):
    if not enabled() or code!=CODE:
        raise NotFound("시연 제품을 확인하세요.")
    from copy import deepcopy
    live = nist_erp.active()
    product = deepcopy(nist_erp.scenario(request)) if live else template()
    chain = product["chain"]
    stats = []
    for component in chain["components"]:
        part = component["part"]
        rows = list(nist_erp.evidence(request,part)) if live else evidence(part)
        for row in rows:
            inspection = "group_id" in row
            product["documents"].append({**row,"source_stage":row["stage"],"stage":QIF if inspection else MT,
                                         "title":part+" · "+row["title"]})
            chain["edges"].append({"source":row["id"],"target":component["inspection"] if inspection else chain["work"],
                                   "basis":"reference","relation":"같은 부품 종류의 참고 자료"})
        stats.append({"part":part,"measurements":sum(r.get("count",0) for r in rows),
                      "failed":sum(r.get("failed",0) for r in rows),"flagged":sum(r.get("flagged",0) for r in rows),
                      "groups":sum("group_id" in r for r in rows),"files":sum("process" in r for r in rows),
                      "events":sum(r.get("events",0) for r in rows)})
    chain["stats"] = stats
    missing = [r["part"] for r in stats if not r["groups"] or not r["files"]]
    product["warning"] = ("일부 NIST 원본이 없습니다. 확인 필요 · "+", ".join(missing)) if missing else ""
    return product


def failure_path(row, request=None):
    """Project only the selected QIF record and its explicitly linked demonstration branch."""
    unavailable = "이 측정값에 연결된 시연 경로가 없습니다."
    if not enabled() or row.characteristic_status != "FAIL" or row.part not in PARTS:
        raise NotFound(unavailable)
    product = history(CODE,request)
    chain = product["chain"]
    component = next((c for c in chain["components"] if c["part"] == row.part), None)
    docs = {d["id"]: d for d in product["documents"]}
    group = docs.get("qif:" + row.group.group_key)
    if (not component or not group or group["part"] != row.part or group["group_id"] != row.group_id
            or group["source"] != row.group.source_file or group["origin"] != "nist"):
        raise NotFound(unavailable)
    receipt, check = component["receipt"], component["inspection"]
    work, serial = chain["work"], chain["serial"]
    delivery, customer = chain["delivery"], chain["customer_id"]
    links = {(e["source"], e["target"], e["basis"]) for e in chain["edges"]}
    path = [receipt, check, work, serial, delivery, customer]
    if (any(docs.get(key, {}).get("origin") != "simulated" for key in path)
            or (group["id"], check, "reference") not in links
            or any((a, b, "simulated") not in links for a, b in zip(path, path[1:]))
            or docs[check]["part"] != row.part or docs[receipt]["part"] != row.part
            or ["lot", component["lot"]] not in docs[receipt]["refs"]):
        raise NotFound(unavailable)
    nodes = [
        {"id":"fail", "origin":"nist", "label":"원본 불합격",
         "title":row.characteristic_name or row.characteristic_type, "detail":row.measured_value or "미기재"},
        {"id":"part", "origin":"nist", "label":"검사 부품", "title":row.part,
         "detail":group["source_stage"]+" · 그룹 "+group["number"]},
        {"id":"lot", "origin":"simulated", "label":"가상 부품 LOT", "title":component["lot"],
         "detail":component["code"], "docs":[docs[receipt], docs[check]]},
        {"id":"unit", "origin":"simulated", "label":"가상 완제품", "title":serial,
         "detail":product["name"]+" · "+product["code"], "docs":[docs[work], docs[serial]]},
        {"id":"customer", "origin":"simulated", "label":"가상 출하 고객", "title":docs[customer]["title"],
         "detail":delivery, "docs":[docs[delivery], docs[customer]]},
    ]
    edges = [{"source":a["id"], "target":b["id"], "basis":basis}
             for a, b, basis in zip(nodes, nodes[1:], ["nist", "reference", "simulated", "simulated"])]
    return {"dataset": DATASET, "provider":product["provider"], "erp_group":group.get("erp_id"), "product": product["code"], "nodes":nodes, "edges":edges,
            "group":group["id"], "basis":"부품 종류만 일치합니다. 실제 LOT 투입이나 고객 출하를 확인한 기록은 없습니다."}


def answer(text, request=None):
    """Use the same product and source records in chat, never a model-generated transaction."""
    if not enabled():
        return None
    keys = [NAME,CODE,ECN,ECR,SERIAL,*(lot(p) for p in PARTS),*(f"SIM-{p.upper()}" for p in PARTS)]
    text = re.sub(r"정밀\s+제어함",NAME,text)
    if not any(re.search(r"(?<![A-Z0-9-])"+re.escape(key)+r"(?![A-Z0-9-])", text, re.I) for key in keys):
        return None
    product = history(CODE,request)
    chain = product["chain"]
    docs = {d["id"]:d for d in product["documents"] if d["origin"]=="simulated"}
    result = [f"[가상] {product['name']} · {product['code']} · {chain['ecr']} → {chain['ecn']} "
              f"{docs[chain['ecn']]['status']} → {chain['serial']} {docs[chain['serial']]['status']} → "
              f"{chain['customer']} · {chain['delivery']} {docs[chain['delivery']]['status']}"]
    if product["provider"]=="ERPNext":
        stats = chain["stats"]
        result.append(f"[NIST 실측] 측정 {sum(r['measurements'] for r in stats):,}건 · "
                      f"원본 FAIL {sum(r['failed'] for r in stats):,}건 · 가공 파일 {sum(r['files'] for r in stats):,}개")
    if re.search("구성|부품|bom|구매|발주|입고|lot",text,re.I):
        result.extend(f"[가상] {c['code']} · {c['quantity']}개 · {c['receipt']} → {c['lot']} → {c['inspection']}"
                      for c in chain["components"])
    for row in product["chain"]["stats"]:
        result.append(f"[NIST 실측] {row['part']} · 측정 {row['measurements']:,}건 · "
                      f"원본 FAIL {row['failed']:,}건 · 가공 파일 {row['files']}개")
    result.append("실측은 부품 종류별 참고 자료입니다. 가상 LOT와 실제 시리얼의 대응은 확인되지 않았습니다.")
    if product["warning"]:
        result.append(product["warning"])
    return "\n".join(result)
