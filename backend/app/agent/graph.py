"""ERP Copilot 에이전트 흐름 (LangGraph).

순서가 고정된 그래프입니다. AI가 다음 행동을 마음대로 고르지 않습니다.

  문서 읽기 → 값 추출(LLM/규칙) → 판정(코드) → ERP 조회·영향 분석 → 변경 요청 만들기
           → [사람 승인 대기: interrupt] → ERP 반영 또는 거절

승인 대기 상태는 체크포인트(SQLite 파일)에 저장돼서, 서버를 껐다 켜도 이어서 승인할 수 있습니다.
"""
import os
import operator
import re
import sqlite3
from threading import Lock
from pathlib import Path
from typing import Annotated, TypedDict

import httpx
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .. import access, changes, settings
from ..db import DATA_DIR, ChangeRequest, SessionLocal, log, now
from ..erp import ERPError, get_erp
from ..trace import TraceConflict, build_impact, summarize
from . import llm
from .document import read_pdf
from .extract import extract
from .judge import judge_extraction
from .recommend import recommend

AI = "AI 에이전트"


class State(TypedDict, total=False):
    run_id: str
    file_name: str
    file_path: str
    pages: list[str]
    engine: str
    extraction: dict
    judgment: dict
    erp: dict
    impact: dict
    change_request_id: int
    existing_request_id: int
    decision: dict
    recheck: bool
    erp_result: list
    outcome: str
    steps: Annotated[list[dict], operator.add]


def step(name: str, status: str, detail: str) -> dict:
    return {"steps": [{"name": name, "status": status, "detail": detail, "at": now().isoformat()}]}


# ---------- 노드 ----------

def read_document(s: State) -> dict:
    doc = read_pdf(Path(s["file_path"]))
    chars = sum(len(p) for p in doc["pages"])
    return {"pages": doc["pages"], "engine": doc["engine"],
            **step("문서 읽기", "완료", f"{s['file_name']} · {len(doc['pages'])}쪽 · {chars}자 ({doc['engine']})")}


def extract_fields(s: State) -> dict:
    ex = extract(s["pages"])
    f = ex["fields"]
    n = len(f.get("measurements", []))
    return {"extraction": ex,
            **step("값 추출", "완료", f"{f.get('doc_no') or '문서번호 없음'} · LOT {f.get('lot_no') or '?'} · 측정 {n}건 — {ex['extracted_by']}")}


def judge_doc(s: State) -> dict:
    j = judge_extraction(s["extraction"])
    detail = "; ".join(c["reason"] for c in j["failed"]) or f"숫자 기준 {len(j['checks'])}건 모두 기준 이내"
    if j.get("review_reasons"):
        detail = " · ".join(j["review_reasons"])
    elif j["verdict"] in ("판정 불가", "확인 필요"):
        detail = "필수 측정값이나 근거를 확인해 주세요."
    cc = j.get("cross_check")
    if cc:
        detail += " · 교차 확인: " + ("AI·규칙 일치" if cc["agree"] else "다름 — " + ", ".join(cc["conflicts"]))
    if cc and cc.get("aligned"):
        detail += " · 원문 구조 대조: " + ", ".join(cc["aligned"])
    return {"judgment": j, **step("판정 (코드)", j["verdict"], detail)}


def _hold(reason: str) -> dict:
    return {"outcome": "사람 확인 필요", **step("ERP 조회·영향 분석", "확인 필요", reason)}


def _review_reason(s: State) -> str | None:
    ex, j = s["extraction"], s["judgment"]
    f = ex["fields"]
    # 판정 결과는 보존하고, 대상이나 근거가 불확실하면 제안 전에 멈춘다.
    for key, label in (("lot_no", "LOT"), ("item_code", "품목"), ("doc_no", "문서 번호")):
        quote = (ex["evidence"].get(key) or {}).get("quote", "")
        code = f.get(key, "")
        if not code or not re.search(rf"(?<![A-Za-z0-9_-]){re.escape(code)}(?![A-Za-z0-9_-])", quote):
            return f"원본에서 {label} 근거를 확인할 수 없습니다."
        other = (ex.get("cross_check") or {}).get("rules", {}).get(key)
        if other and other != f[key]:
            return f"{label} 불일치 — AI {f[key]} / 규칙 {other}"
    if j.get("unit_conflicts"):
        return "측정값과 기준의 단위를 확인하세요. " + ", ".join(j["unit_conflicts"])
    for source in (f, (ex.get("cross_check") or {}).get("rules", {})):
        for m in source.get("measurements", []):
            if m.get("review"):
                return f"{m['name']} · {m['review']}"
        if any(m.get("ambiguous_number") for m in source.get("measurements", [])):
            return "소수점과 자릿수 구분이 모호한 수치가 있습니다. 원본을 확인하세요."
    cc = j.get("cross_check")
    if cc and not cc["agree"]:
        return "AI와 규칙의 결과가 다릅니다. " + ", ".join(cc["conflicts"] + j.get("review_reasons", []))
    if j.get("review_reasons"):
        return " · ".join(j["review_reasons"])
    if j["agrees_with_doc"] is False and j["verdict"] in ("합격", "불합격"):
        return f"문서 종합 판정({j['doc_overall']})과 수치 판정({j['verdict']})이 다릅니다."
    return None


def _approval_impact(erp, batch: dict) -> dict:
    lot, item = batch["name"], batch["item"]
    rows = erp.trace_forward(item, lot)
    if not isinstance(rows, list):
        raise TraceConflict("ERP 추적 결과를 확인할 수 없습니다.")
    g = build_impact(rows, lot, item)
    if settings.PRODUCTION:
        from ..flow.erpnext import visible_deliveries
        visible_deliveries(erp, g)
        if g["summary"].get("shipping_restricted"):
            raise TraceConflict("출하 전표 열람이 제한되어 영향 범위를 확정할 수 없습니다.")
    impact = summarize(g)
    # 정렬된 원본 연결까지 보관한다. 출하 건수가 같아도 고객·전표·투입 관계가 바뀔 수 있다.
    impact["shipments"] = [{"serial": n["label"], **n["shipped"]} for n in g["nodes"] if n.get("shipped")]
    impact["paths"] = g["edges"]
    return impact


def look_up_erp(s: State) -> dict:
    reason = _review_reason(s)
    if reason:
        return _hold(reason)
    f = s["extraction"]["fields"]
    lot = f["lot_no"]
    erp = get_erp()
    try:
        b = erp.get_doc("Batch", lot)
    except KeyError:
        return {"erp": {"found": False}, "outcome": "LOT 없음",
                **step("ERP 조회·영향 분석", "실패", f"ERPNext에 LOT {lot}이(가) 없습니다. LOT 번호를 확인해 주세요")}
    info = {"found": True, "batch_no": b["name"], "item_code": b["item"], "disabled": bool(b.get("disabled")),
            "qty": b.get("batch_qty"), "item_matches": b["item"] == f.get("item_code")}
    if not info["item_matches"] or b["name"] != lot:
        return {"erp": info, **_hold(f"대상 불일치 — 문서 {lot} · {f['item_code']} / ERP {b['name']} · {b['item']}")}
    out: dict = {"erp": info}
    if s["judgment"]["verdict"] == "불합격":
        try:
            out["impact"] = _approval_impact(erp, b)
        except TraceConflict as e:
            return {"erp": info, **_hold(str(e))}
        sm = out["impact"]["summary"]
        detail = f"LOT {lot} ({b['item']}, 재고 {b.get('batch_qty')}) → 중간품 {sm['intermediate']}개 · 완제품 {sm['finished']}개 · 출하 기록 {sm['shipped']}개"
    else:
        detail = f"LOT {lot} ({b['item']}) 확인 — 불합격이 아니라 영향 분석은 생략"
    return {**out, **step("ERP 조회·영향 분석", "완료", detail)}


# 단일 시연 서버에서 동시에 들어온 검사도 조회와 생성을 한 번에 처리한다.
_proposal_lock = Lock()


def _summary(lot, doc_no, reason, imp, disabled):
    shipped = [r for r in imp["robots"] if r["shipped_to"]]
    summary = (
        f"{doc_no}에서 {reason}. 이 LOT는 관절 모듈 {imp['summary']['intermediate']}개, 로봇 {imp['summary']['finished']}대에 "
        f"들어갔고 그중 {len(shipped)}대는 이미 출하됐습니다"
        + (f" ({', '.join(r['serial'] + '→' + r['shipped_to'] for r in shipped)})" if shipped else "")
        + (f". LOT {lot}는 이미 사용 중지 상태라, 이번 문서를 근거로 불합격 기록만 추가합니다." if disabled
           else f". 남은 재고 사용을 막기 위해 LOT {lot} 사용 중지를 제안합니다.")
    )
    if settings.PRODUCTION:
        sm = imp["summary"]
        summary = (f"{doc_no}에서 {reason}. LOT {lot}의 추적 결과는 중간품 {sm['intermediate']}개, "
                   f"완제품 {sm['finished']}개, 출하 기록 {sm['shipped']}개입니다. "
                   + ("기존 사용 중지 LOT에 검사 기록만 추가합니다." if disabled else "LOT 사용 중지를 제안합니다."))
    return summary


def propose(s: State) -> dict:
    f, j, imp = s["extraction"]["fields"], s["judgment"], s["impact"]
    lot, doc_no = f["lot_no"], f.get("doc_no", "")
    reason = "; ".join(c["reason"] for c in j["failed"])
    summary = _summary(lot, doc_no, reason, imp, s["erp"]["disabled"])
    cc = j.get("cross_check")
    if os.getenv("LLM_SUMMARY", "0") == "1" and llm.available():  # 선택: 문장만 다듬음 (느려짐). 숫자·판정은 코드가 정한 값
        try:
            candidate = llm.chat_text(
                "너는 품질 담당자에게 보고하는 비서다. 주어진 사실만 써서 3문장 이내 한국어로 다듬어라. 숫자를 바꾸지 마라.",
                summary)
            # 승인 문구의 대상·판정·수량·조치는 모델이 추가하거나 생략할 수 없다.
            if candidate.split() == summary.split():
                summary = candidate
        except Exception:
            pass
    with _proposal_lock, SessionLocal() as db:
        existing = db.query(ChangeRequest).filter_by(
            kind="lot_block", target=f"Batch/{lot}"
        ).filter(ChangeRequest.status.in_(("대기", "승인·반영", "부분 반영", "반영 확인 필요"))).order_by(
            (ChangeRequest.status == "승인·반영").desc(), ChangeRequest.id.desc()
        )
        for previous in existing:
            doc = (previous.evidence or {}).get("document") or {}
            if doc_no and doc.get("doc_no") == doc_no and doc.get("item_code") == f["item_code"]:
                log(db, AI, "중복 요청 보류", previous.target, change_request_id=previous.id,
                    run_id=s["run_id"], doc_no=doc_no)
                db.commit()
                if not access.visible(db.query(ChangeRequest).filter_by(id=previous.id)).first():
                    return _hold("중복 처리 여부를 담당 부서에서 확인해야 합니다.")
                return {"existing_request_id": previous.id, "outcome": "기존 요청 확인",
                        **step("변경 요청", "기존 요청 확인", f"같은 문서 번호의 요청 #{previous.id}({previous.status})이 있습니다. 원본과 근거를 대조하세요.")}
        cr = ChangeRequest(
            run_id=s["run_id"], kind="lot_block", target=f"Batch/{lot}",
            title=(f"LOT {lot} 불합격 기록 추가 (이미 사용 중지)" if s["erp"].get("disabled")
                   else f"LOT {lot} 사용 중지 ({f.get('item_code')})"), summary=summary,
            evidence={"document": {"file": s["file_name"], "doc_no": doc_no, "item_code": f["item_code"], "inspected_at": f.get("inspected_at"),
                                   "quotes": [c["evidence"] for c in j["failed"]]},
                      "stock_qty": s["erp"].get("qty"), "checked_at": now().isoformat(),
                      "failed_checks": j["failed"], "cross_check": cc, "impact": imp, "extracted_by": s["extraction"]["extracted_by"],
                      "recommendations": recommend(lot, f.get("item_code", ""), s["erp"].get("qty"), f.get("supplier", ""), imp, j["failed"])},
            actions=changes.lot_block_actions(lot, doc_no, reason, already_blocked=s["erp"].get("disabled", False)),
        )
        db.add(cr)
        db.flush()
        log(db, AI, "변경 요청 생성", cr.target, change_request_id=cr.id, doc_no=doc_no)
        db.commit()
        cr_id, title = cr.id, cr.title
    return {"change_request_id": cr_id, **step("변경 요청", "승인 대기", f"#{cr_id} {title} — 사람의 승인이 필요합니다")}


def wait_for_approval(s: State) -> dict:
    decision = interrupt({"change_request_id": s["change_request_id"]})  # 여기서 멈춤
    return {"decision": decision}


def _request_review(db, cr, s, impact, qty):
    old = cr.evidence
    f, failed = s["extraction"]["fields"], s["judgment"]["failed"]
    lot, item = f["lot_no"], f["item_code"]
    previous_qty = old.get("stock_qty", s["erp"].get("qty"))
    version = old.get("review", {}).get("version", 0) + 1
    before = old["impact"]
    checked = now().isoformat()
    def paths(snapshot):
        return {(e["source"], e["target"]) for e in snapshot.get("paths", [])}

    def describe(pairs):
        return [a.partition(":")[2] + " → " + b.partition(":")[2] for a, b in sorted(pairs)]

    review = {"version": version, "previous_qty": previous_qty,
              "added_paths": describe(paths(impact) - paths(before)),
              "removed_paths": describe(paths(before) - paths(impact)),
              "before": {key: before.get(key) for key in ("summary", "shipments")},
              "previous_at": old.get("checked_at") or cr.created_at.isoformat()}
    cr.evidence = {**old, "review": review, "impact": impact, "stock_qty": qty, "checked_at": checked,
                   "recommendations": recommend(lot, item, qty, f.get("supplier", ""), impact, failed)}
    cr.summary = _summary(lot, f["doc_no"], "; ".join(c["reason"] for c in failed), impact, s["erp"]["disabled"])
    log(db, s["decision"]["by"], "영향 변경 재확인 요청", cr.target, change_request_id=cr.id,
        version=version, stock_before=previous_qty, stock_after=qty,
        shipped_before=before["summary"]["shipped"], shipped_after=impact["summary"]["shipped"])
    db.commit()
    return {"impact": impact, "erp": {**s["erp"], "qty": qty}, "recheck": True,
            **step("승인 전 재조회", "확인 필요", "재고 또는 영향 경로가 달라져 ERP 반영을 보류했습니다. 변경 내용을 확인하세요.")}


def apply_or_reject(s: State) -> dict:
    d = s["decision"]
    with SessionLocal() as db:
        cr = db.get(ChangeRequest, s["change_request_id"])
        if not d.get("approved"):
            cr.decided_by, cr.decision_reason, cr.decided_at = d.get("by"), d.get("reason"), now()
            cr.status = "거절"
            log(db, d.get("by") or "?", "변경 요청 거절", cr.target, change_request_id=cr.id, reason=d.get("reason"))
            db.commit()
            return {"recheck": False, "outcome": "거절", **step("결정", "거절", f"{d.get('by')}: {d.get('reason')}")}
        reason = _review_reason(s)
        f = s["extraction"]["fields"]
        if not reason:
            try:
                erp = get_erp()
                current = erp.get_doc("Batch", f["lot_no"])
                if current.get("name") != f["lot_no"] or current.get("item") != f["item_code"]:
                    reason = "승인 시점의 ERP LOT·품목이 문서와 다릅니다."
                elif current.get("disabled") and any(a["type"] == "block_batch" for a in cr.actions):
                    reason = "이미 사용 중지된 LOT입니다. 기존 처리 내역을 확인하세요."
                elif not current.get("disabled") and not any(a["type"] == "block_batch" for a in cr.actions):
                    reason = "승인 시점에 LOT 사용 중지가 해제되었습니다."
            except (KeyError, ERPError, httpx.HTTPError):
                reason = "승인 시점에 ERP LOT를 확인할 수 없습니다."
        if not reason:
            try:
                impact = _approval_impact(erp, current)
            except (KeyError, TraceConflict, ERPError, httpx.HTTPError):
                reason = "승인 시점의 ERP 출하·영향 범위를 확인할 수 없습니다. 권한과 전표를 확인하세요."
            else:
                if impact != cr.evidence.get("impact") or current.get("batch_qty") != cr.evidence.get("stock_qty"):
                    return _request_review(db, cr, s, impact, current.get("batch_qty"))
                cr.evidence = {**cr.evidence, "checked_at": now().isoformat()}
        cr.decided_by, cr.decision_reason, cr.decided_at = d.get("by"), d.get("reason"), now()
        log(db, d.get("by") or "?", "변경 요청 승인", cr.target, change_request_id=cr.id,
            reason=cr.decision_reason, review_version=cr.evidence.get("review", {}).get("version", 0))

        def save_progress(rows):
            cr.status = "부분 반영" if any(r["ok"] for r in rows) else "반영 확인 필요"
            cr.erp_result = rows
            db.commit()

        if reason:
            results = [{"action": a["label"], "ok": False, "detail": reason} for a in cr.actions]
            cr.status = "반영 실패"
        else:
            save_progress([])
            results = changes.apply(erp, cr.actions, cr.run_id, save_progress)
        ok = bool(results) and all(r["ok"] for r in results)
        cr.status, cr.erp_result = ("승인·반영" if ok else cr.status), results
        log(db, AI, "ERP 반영" if ok else "ERP " + cr.status, cr.target, change_request_id=cr.id, results=results)
        db.commit()
    return {"recheck": False, "erp_result": results, "outcome": cr.status,
            **step("ERP 반영", "완료" if ok else "실패", " / ".join(("✓ " if r["ok"] else "✗ ") + r["action"] for r in results))}


def finish_pass(s: State) -> dict:
    if s["judgment"]["verdict"] == "확인 필요":
        cc = s["judgment"].get("cross_check") or {}
        return {"outcome": "사람 확인 필요",
                **step("결과", "확인 필요", "AI와 규칙의 결과가 달라 자동으로 처리하지 않았습니다: " + ", ".join(cc.get("conflicts", [])))}
    if s["judgment"]["verdict"] == "판정 불가":
        return {"outcome": "사람 확인 필요",
                **step("결과", "확인 필요", "문서에서 근거를 찾은 숫자 기준이 없어 판정하지 않았습니다. 담당자가 직접 확인해 주세요")}
    if s["erp"].get("disabled"):
        return {"outcome": "조치 없음", **step("결과", "확인 필요",
                f"합격 문서지만 ERP에서 LOT {s['erp']['batch_no']}는 이미 사용 중지 상태입니다. 해제 여부는 담당자가 판단하세요")}
    return {"outcome": "조치 없음", **step("결과", "조치 없음", "합격 문서라 ERP 변경이 필요하지 않습니다")}


# ---------- 연결 ----------

def after_lookup(s: State) -> str:
    if s.get("outcome") or not s["erp"].get("found"):
        return END
    return "propose" if s["judgment"]["verdict"] == "불합격" else "finish_pass"


def build():
    g = StateGraph(State)
    g.add_node("read_document", read_document)
    g.add_node("extract", extract_fields)
    g.add_node("judge", judge_doc)
    g.add_node("look_up_erp", look_up_erp)
    g.add_node("propose", propose)
    g.add_node("wait_for_approval", wait_for_approval)
    g.add_node("apply_or_reject", apply_or_reject)
    g.add_node("finish_pass", finish_pass)
    g.add_edge(START, "read_document")
    g.add_edge("read_document", "extract")
    g.add_edge("extract", "judge")
    g.add_edge("judge", "look_up_erp")
    g.add_conditional_edges("look_up_erp", after_lookup, ["propose", "finish_pass", END])
    g.add_conditional_edges("propose", lambda s: END if s.get("existing_request_id") or s.get("outcome") else "wait_for_approval",
                            ["wait_for_approval", END])
    g.add_edge("wait_for_approval", "apply_or_reject")
    g.add_conditional_edges("apply_or_reject", lambda s: "wait_for_approval" if s.get("recheck") else END,
                            ["wait_for_approval", END])
    g.add_edge("finish_pass", END)
    saver = SqliteSaver(sqlite3.connect(DATA_DIR / "agent_checkpoints.db", check_same_thread=False))
    return g.compile(checkpointer=saver)


GRAPH = build()


def _cfg(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}}


def start(run_id: str, file_name: str, file_path: str) -> dict:
    GRAPH.invoke({"run_id": run_id, "file_name": file_name, "file_path": file_path, "steps": []}, _cfg(run_id))
    return snapshot(run_id)


def decide(run_id: str, approved: bool, by: str, reason: str) -> dict:
    GRAPH.invoke(Command(resume={"approved": approved, "by": by, "reason": reason}), _cfg(run_id))
    return snapshot(run_id)


def snapshot(run_id: str) -> dict | None:
    st = GRAPH.get_state(_cfg(run_id))
    if not st.values:
        return None
    v = dict(st.values)
    if v.get("change_request_id"):
        with SessionLocal() as db:
            cr = db.get(ChangeRequest, v["change_request_id"])
            if cr and cr.run_id == run_id and cr.erp_result is not None:
                if v.get("outcome") != cr.status:
                    stage = "완료" if cr.status == "승인·반영" else "실패" if cr.status == "반영 실패" else "확인 필요"
                    details = " / ".join(r["detail"] for r in cr.erp_result) or "ERP 상태를 재확인하세요."
                    v["steps"] = [s for s in v["steps"] if s["name"] != "ERP 반영"] + [
                        {"name": "ERP 반영", "status": stage, "detail": details, "at": None}]
                v.update(outcome=cr.status, erp_result=cr.erp_result)
    v.pop("pages", None)
    v.pop("file_path", None)
    v["waiting_for_approval"] = bool(st.next) and "wait_for_approval" in st.next
    return v


def document_path(run_id: str) -> Path | None:
    st = GRAPH.get_state(_cfg(run_id))
    p = (st.values or {}).get("file_path")
    return Path(p) if p else None
