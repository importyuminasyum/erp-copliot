"""Read-only drawing impact. ERP-dependent fields stay in the current user's response."""
from django.core import signing
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from . import release_demo, shipments
from .approvals import Conflict
from .design_chat import reference
from .events import record
from .product_erp import Access
from .views import employee_view

SALT = "workspace.drawing-impact.v1"


def source(run_id):
    scenario = release_demo.SCENARIO
    if not release_demo.enabled(scenario["item"]):
        raise NotFound()
    demo = release_demo.evaluate(scenario)
    run = next((r for r in demo["runs"] if r["id"] == run_id and r["status"] == "미적용"), None)
    if not run:
        raise NotFound("현재 미적용으로 확인된 생산 건만 인계할 수 있습니다.")
    return {"origin":"drawing", "impact_origin":"simulated", "run":run_id, "part":demo["item"],
            "drawing":demo["drawing"], "file":demo["file"], "started_at":run["started_at"],
            "expected":run["expected"], "applied":run["applied"], "sent_at":run["sent_at"],
            "reason":f"{run_id} · {demo['item']} · 기준 {run['expected_revision']} → 사용 {run['applied_revision']} · 미적용"}


def trace(run_id, paths):
    # A single consumed component is sufficient. Never join on product name or date.
    run = next(r for r in release_demo.SCENARIO["runs"] if r["id"] == run_id)
    rows = []
    for path in paths:
        if path["tracking"] != release_demo.SCENARIO["item"]:
            continue
        parts = sorted(set(run["parts"]).intersection(path["parts"]))
        if not parts:
            continue
        note = path.get("delivery") if path["serial"] else None
        progress = path.get("progress") or {}
        rows.append({"parts":parts, "entry":path["entry"], "product":path["product"],
                     "serial":path["serial"], "delivery":note, "stage":progress.get("stage",""),
                     "gap":progress.get("gap","")})
    return rows


def inspect_run(request, run_id):
    evidence = source(run_id)
    access = Access(request)
    item = evidence["part"]
    filters = [["attached_to_doctype","=","Item"], ["attached_to_name","=",item],
               ["file_name","=",evidence["file"]]]
    if not access.get("Item", item):
        raise NotFound("도면 품번을 현재 권한으로 확인할 수 없습니다.")
    for file in access.rows("File", filters):
        if (file.get("attached_to_name") == item and file.get("attached_to_doctype") == "Item"
                and file.get("file_name") == evidence["file"] and not file.get("is_folder")):
            ecn, _ = reference(request.erp, file)
            if release_demo.for_file(item, file, ecn):
                break
    else:
        raise NotFound("원본 도면과 ECN 연결 또는 열람 권한을 확인하세요.")
    rows = trace(run_id, shipments.component(access, item))
    shipped = sum(bool(r["delivery"]) for r in rows)
    if rows:
        summary = f"제조 전표 기준 영향 경로 {len(rows)}건 · 출하 확인 {shipped}건 · 미확인 {len(rows)-shipped}건"
    else:
        summary = "현재 계정에서 일치하는 제조 전표를 확인하지 못했습니다. 완제품과 출하 고객은 미확인입니다."
    if access.limited:
        summary += " 일부 기록은 권한 또는 조회 범위 제한으로 제외됐습니다."
    hold = ("이미 출하된 건은 고객 대응 필요성을 확인하고 추가 출하 예정분의 보류를 검토해 주세요."
            if shipped else "대상 완제품과 출하 전표를 대조하고 출하 예정분의 보류를 검토해 주세요.")
    return {"run":run_id, "evidence":evidence, "paths":rows, "summary":summary,
            "steps":[f"{run_id} 기준 도면과 사용 도면의 차이를 검토하고 영향 부품과 완제품을 재검사해 주세요.",
                     f"{run_id} {hold}"]}


def reviewed(request, run_id, ticket):
    try:
        previous = signing.loads(ticket, salt=SALT, max_age=1800)
    except signing.BadSignature:
        raise Conflict("영향 분석을 새로 조회한 뒤 다시 확인하세요.")
    report = inspect_run(request, run_id)
    if previous != [request.user.pk, report]:
        raise Conflict("조회한 도면이나 영향 경로가 달라졌습니다. 다시 조회하세요.")
    # Only simulated design evidence is shared. The recipient queries ERP with their own account.
    return report["evidence"]


@api_view(["GET"])
@employee_view
def impact(request):
    report = inspect_run(request, request.query_params.get("run"))
    ticket = signing.dumps([request.user.pk, report], salt=SALT, compress=True)
    record(request, "도면 미적용 영향 조회", "시연", drawing_run=report["run"], simulated=True)
    return Response(dict(report, ticket=ticket), headers={"Cache-Control":"private, no-store"})
