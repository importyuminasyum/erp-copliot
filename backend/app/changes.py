"""승인된 변경 요청을 ERPNext에 반영한다. ERP 쓰기는 이 파일에서만 일어난다."""
from .erp import ERPClient

# 변경 요청 종류별로 허용된 ERP 동작 (여기 없는 동작은 실행하지 않음)
ALLOWED = {"block_batch", "comment"}


def lot_block_actions(batch_no: str, doc_no: str, reason: str, already_blocked: bool = False) -> list[dict]:
    block = [] if already_blocked else [
        {"type": "block_batch", "batch_no": batch_no,
         "label": f"ERPNext에서 LOT {batch_no} 사용 중지 (이후 생산·출하에 쓸 수 없음)"}]
    return block + [
        {"type": "comment", "doctype": "Batch", "name": batch_no,
         "text": f"[ERP Copilot] 불합격 처리 — 근거 문서 {doc_no}. {reason}",
         "label": f"LOT {batch_no}에 불합격 기록 남기기 (근거 문서 {doc_no})"},
    ]


def marker(run_id: str) -> str:
    return f"[Copilot-{run_id}]"


def apply(erp: ERPClient, actions: list[dict], run_id: str, save) -> list[dict]:
    """외부 쓰기마다 결과를 확정한다. 응답이 불명확하면 후속 쓰기를 멈춘다."""
    results = []
    for a in actions:
        row = {"action": a["label"], "ok": False, "detail": "앞 단계 미확인으로 보류"}
        if results and not results[-1]["ok"]:
            results.append(row)
            continue
        try:
            if a["type"] not in ALLOWED:
                row.update(detail="허용되지 않은 동작")
            elif a["type"] == "block_batch":
                b = erp.set_batch_disabled(a["batch_no"], True)
                if b.get("disabled") == 1:
                    row.update(ok=True, detail="Batch.disabled = 1")
                else:
                    row.update(detail="LOT 사용 중지 미확인")
            else:
                c = erp.add_comment(a["doctype"], a["name"], a["text"] + " " + marker(run_id))
                row.update(ok=bool(c.get("name")), detail=f"Comment {c.get('name') or '등록 미확인'}")
        except Exception:
            row.update(detail="ERP 응답 미확인 · 실제 반영 여부 조회 필요")
        results.append(row)
        save(list(results))
    return results


def recover(erp: ERPClient, cr) -> list[dict]:
    """LOT를 다시 차단하거나 해제하지 않는다. 연결된 코멘트를 대조한 후 누락분만 제출."""
    lot = cr.target.removeprefix("Batch/")
    item = cr.evidence["document"]["item_code"]
    if cr.kind != "lot_block" or [a["type"] for a in cr.actions] not in (
        ["block_batch", "comment"], ["comment"]
    ):
        raise ValueError("복구할 수 없는 변경 유형입니다.")
    action = cr.actions[-1]
    if (action.get("doctype"), action.get("name")) != ("Batch", lot):
        raise ValueError("요청 대상이 일치하지 않습니다.")
    batch = erp.get_doc("Batch", lot)
    if not item or batch.get("name") != lot or batch.get("item") != item:
        raise ValueError("LOT·품목·사용 중지 상태가 일치하지 않아 중단했습니다. ERP에서 확인하세요.")
    tag = marker(cr.run_id)
    found = erp.get_list("Comment", filters=[
        ["reference_doctype", "=", "Batch"], ["reference_name", "=", lot],
        ["comment_type", "=", "Comment"], ["content", "like", f"%{tag}%"],
    ], fields=["name", "content"], limit=2)
    if batch.get("disabled") != 1:
        if (batch.get("disabled") == 0 and len(cr.actions) == 2 and not found
                and not any(r["ok"] for r in cr.erp_result or [])):
            return [{"action": a["label"], "ok": False, "detail": "미반영 확인 · 새 검사와 승인이 필요합니다."}
                    for a in cr.actions]
        raise ValueError("ERP 사용 중지 상태가 일치하지 않아 중단했습니다.")
    rows = []
    if len(cr.actions) == 2:
        rows.append({"action": cr.actions[0]["label"], "ok": True, "detail": "Batch.disabled = 1 재확인"})
    if found:
        if len(found) != 1 or tag not in found[0]["content"]:
            raise ValueError("기존 기록을 식별할 수 없습니다. ERP에서 확인하세요.")
        return rows + [{"action": action["label"], "ok": True, "detail": f"Comment {found[0]['name']} 재확인"}]
    return rows + apply(erp, [action], cr.run_id, lambda _: None)
