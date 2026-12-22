"""Read-only demonstration projection. No changes to NIST measurements or ERPNext."""
import re

from django.conf import settings
from rest_framework.exceptions import NotFound

from .product_keys import LABELS, candidate
from .product_nist import evidence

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


def search(query):
    if not enabled():
        return None
    item = candidate(CODE, NAME, CODE, aliases(), query)
    if item:
        return {**item, "dataset": DATASET, "origin": "simulated"}


def history(code):
    if not enabled() or code != CODE:
        raise NotFound("시연 제품을 확인하세요.")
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
        components.append({"part": part, "code": item, "lot": lot(part), "quantity": 1, "origin": "simulated"})
    work = add(4, "WO-SIM-001", "작업 지시", "생산 적용", "2026-11-11",
               f"배포된 {ECN} · Rev.B 기준으로 3개 부품을 각 1개씩 투입.", [release, *accepted])
    add(4, SERIAL, "완제품 생산 실적", "조립 완료", "2026-11-12",
        f"{CODE} 1대 조립 · {', '.join(c['lot'] for c in components)}", [work], [["serial", SERIAL]])
    delivery = add(5, "DN-SIM-001", "출하 전표", "출하 완료", "2026-11-13",
                   f"{SERIAL} 1대 → {CUSTOMER}", [SERIAL])
    add(5, "CUST-SIM-001", "출하 고객", "인계 완료", "2026-11-13",
        f"{CUSTOMER} · {NAME} 1대 인수.", [delivery])
    docs[-1]["title"] = CUSTOMER

    # Real files are reference material by part family only. No serial, date or lot joins.
    stats = []
    for part in PARTS:
        rows = evidence(part)
        for row in rows:
            inspection = "group_id" in row
            node = {**row, "source_stage": row["stage"], "stage": QIF if inspection else MT,
                    "title": part + " · " + row["title"]}
            docs.append(node)
            link(row["id"], f"QI-SIM-{part.upper()}" if inspection else work,
                 "같은 부품 종류의 참고 자료", "reference")
        stats.append({"part": part, "measurements": sum(r.get("count", 0) for r in rows),
                      "failed": sum(r.get("failed", 0) for r in rows),
                      "flagged": sum(r.get("flagged", 0) for r in rows),
                      "groups": sum("group_id" in r for r in rows),
                      "files": sum("process" in r for r in rows),
                      "events": sum(r.get("events", 0) for r in rows)})
    missing = [r["part"] for r in stats if not r["groups"] or not r["files"]]
    return {"id": CODE, "name": NAME, "code": CODE, "dataset": DATASET,
            "origin": "simulated", "aliases": aliases(), "documents": docs,
            "chain": {"stages": STAGES, "components": components, "edges": edges, "stats": stats,
                      "customer": CUSTOMER, "serial": SERIAL, "ecn": ECN, "ecr": ECR,
                      "references": [QIF, MT]},
            "warning": ("일부 NIST 원본이 없습니다. 확인 필요 · " + ", ".join(missing)) if missing else ""}


def answer(text):
    """Use the same product and source records in chat, never a model-generated transaction."""
    if not enabled():
        return None
    keys = [NAME, CODE, ECN, ECR, SERIAL, *(lot(p) for p in PARTS), *(f"SIM-{p.upper()}" for p in PARTS)]
    if not any(re.search(r"(?<![A-Z0-9-])"+re.escape(key)+r"(?![A-Z0-9-])", text, re.I) for key in keys):
        return None
    product = history(CODE)
    result = [f"[가상] {NAME} · {CODE} · {ECR} → {ECN} 승인 및 배포 → 구매·입고 → 가상 검사 승인 → "
              f"{SERIAL} 생산 → {CUSTOMER} 1대 출하."]
    for row in product["chain"]["stats"]:
        result.append(f"[NIST 실측] {row['part']} · 측정 {row['measurements']:,}건 · "
                      f"원본 FAIL {row['failed']:,}건 · 가공 파일 {row['files']}개")
    result.append("실측은 부품 종류별 참고 자료입니다. 가상 LOT와 실제 시리얼의 대응은 확인되지 않았습니다.")
    if product["warning"]:
        result.append(product["warning"])
    return "\n".join(result)
