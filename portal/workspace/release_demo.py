"""Read-only, isolated approval, mail and production examples for the showcase."""
import json
from datetime import datetime
from pathlib import Path

from django.conf import settings

from app.flow.engineering import compare_production, released

ZONE = "Asia/Seoul"
SCENARIO = json.loads(Path(__file__).with_name("showcase_drawing.json").read_text(encoding="utf-8"))


def enabled(item):
    return settings.MODE == "showcase" and not settings.NIST_ONLY and item == SCENARIO["item"]


def request_link(scenario, target):
    change = scenario.get("ecr") or {}
    if (change.get("item") != scenario["item"] or change.get("ecn") != target["ecn"]
            or not change.get("number") or not target["approved_at"]):
        return None
    try:
        if datetime.fromisoformat(change["requested_at"]) > datetime.fromisoformat(target["approved_at"]):
            return None
    except (KeyError, ValueError, TypeError):
        return None
    return dict(change, origin="simulated")


def evaluate(scenario, assembly=()):
    now = datetime.fromisoformat(scenario["as_of"])
    code = scenario["item"]
    changes = [dict(row, item=code, approved=bool(row["approved_at"]),
                    sent=bool(row["sent_at"] and row["mail"])) for row in scenario["changes"]]
    revisions = {r["ecn"]:r["revision"] for r in changes}
    current, _ = released(changes, now, zone=ZONE, strict=True)
    rows = []
    for run in scenario["runs"]:
        check = compare_production(changes, code, run["started_at"], run["applied"],
                                   zone=ZONE, now=now, include_release=True)
        visible = [p for p in assembly if p.get("tracking") == code and p.get("serial")
                   and set(run["parts"]).issubset(p.get("parts", []))]
        result = {"id":run["id"], "started_at":run["started_at"], "status":check["status"],
                  "applied":run["applied"], "applied_revision":revisions.get(run["applied"], "미확인"),
                  "expected":check["expected"], "expected_revision":revisions.get(check["expected"], "미확인"),
                  "approved_at":check["approved_at"], "sent_at":check["sent_at"]}
        # No ERP serial, customer or transaction is published by the fixture itself.
        if len(visible) == 1:
            path = visible[0]
            result["output"] = path["serial"]
            result["product"] = path.get("product", "")
            result["entry"] = path.get("entry", "")
            result["delivery"] = path.get("delivery")
        rows.append(result)
    counts = {label:sum(r["status"] == label for r in rows) for label in ("적용","미적용","확인 필요")}
    target = next(r for r in changes if r["ecn"] == scenario["file_ecn"])
    proof, _ = released([target], now, zone=ZONE, strict=True)
    return {"origin":"showcase", "as_of":scenario["as_of"][:10], "item":code, "drawing":scenario["drawing"],
            "file":scenario["file"], "ecr":request_link(scenario, target), "target":target, "released":bool(proof), "runs":rows,
            "latest":revisions[current["number"]] if current else "미확인",
            "pending":[r for r in changes if r["approved"] and not r["sent"]], "counts":counts}


def for_file(code, file, ecn, assembly=(), *, access=None):
    if (enabled(code) and file.get("attached_to_doctype") == "Item" and file.get("attached_to_name") == code
            and file.get("file_name") == SCENARIO["file"] and ecn == SCENARIO["file_ecn"]):
        if access is not None:
            from .shipments import component
            assembly = component(access, code)
        return evaluate(SCENARIO, assembly)
    return None


def from_history(access, code, history, *, trace=False):
    if not enabled(code):
        return None
    from .design_chat import reference
    for row in history["documents"]:
        if row["title"] == SCENARIO["file"] and row.get("preview") and row["id"].startswith("File:"):
            file = access.get("File", row["number"])
            if file:
                ecn, _ = reference(access.erp, file)
                return for_file(code, file, ecn, history.get("assembly", []), access=access if trace else None)
    return None


def describe(demo, focus=""):
    target, counts = demo["target"], demo["counts"]
    state = "출도 완료" if demo["released"] else "출도 미확인"
    lines = [f"가상 시연 · {demo['drawing']} {target['revision']} · {state} · {target['ecn']}",
             f"설계 승인 {target['approved_at']} → 배포 메일 발송 {target['sent_at'] or '미확인'}",
             f"최신 출도본 {demo['latest']} · 착수 시점 기준 적용 {counts['적용']}건 · 미적용 {counts['미적용']}건"]
    if demo.get("ecr"):
        req = demo["ecr"]
        lines.insert(0, f"가상 ECR 요청 · {req['number']} · {req['from_team']} → {req['to_team']} · {req['requested_at']}\n{req['reason']}")
    for run in demo["runs"]:
        if focus and run["id"] != focus:
            continue
        if run["status"] == "미적용":
            lines.append(f"{run['id']} · {run['applied_revision']} 사용 · 기준 {run['expected_revision']}. "
                         "생산팀에서 작업 도면과 재검사 필요 여부를 확인하세요.")
        elif run["status"] == "확인 필요":
            lines.append(f"{run['id']} · 착수 시점과 적용 도면을 확인하세요.")
        elif focus:
            lines.append(f"{run['id']} · {run['started_at']} 착수 · {run['applied_revision']} 적용 확인")
        if run.get("output"):
            note = run.get("delivery")
            destination = (f"{note['customer'] or '고객 미기재'} · {note['number']} · {note['date']}"
                           if note else "출하 고객 미확인")
            lines.append(f"{run['id']} · {run['applied_revision']} {run['status']} → "
                         f"{run['product']} {run['output']} → {destination}")
    if not any(r.get("output") for r in demo["runs"] if not focus or r["id"] == focus):
        lines.append("현재 열람 범위에서 일치하는 제조 전표와 출하 고객을 확인하지 못했습니다.")
    else:
        lines.append("완제품과 출하 고객은 시연 ERP 전표 기준입니다. 미확인은 미출하를 뜻하지 않습니다.")
    for row in demo["pending"]:
        lines.append(f"{row['revision']} · 승인 후 메일 발송 대기 중으로 생산 기준에서 제외했습니다.")
    return "\n".join(lines)
