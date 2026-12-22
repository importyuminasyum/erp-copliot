"""사내 모드의 요청별 ERP 세션, 검사 기록 공유 범위 및 PDF 보존 정책."""
import datetime as dt
import threading
from contextlib import asynccontextmanager

import httpx
from sqlalchemy.exc import SQLAlchemyError

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import auth, settings
from .db import DATA_DIR, ChangeRequest, RunAccess, SessionLocal, log, now
from .erp import ERPError, active_client, get_erp

UPLOADS = DATA_DIR / "uploads"
ACTIVE = ("대기", "부분 반영", "반영 확인 필요")
PUBLIC = {"/health", "/auth/mode", "/auth/login"}


async def protect(request, call_next):
    path = request.url.path.rstrip("/")
    if request.method == "OPTIONS":
        return await call_next(request)
    requested = request.headers.get("x-copilot-environment")
    if requested and requested != settings.ENV:
        return JSONResponse({"detail": "화면과 API의 운영 환경이 일치하지 않습니다."}, 409)
    if not settings.PRODUCTION:
        return await call_next(request)
    if path in PUBLIC:
        response = await call_next(request)
    else:
        if path.startswith(("/dev/", "/eval/")) or path in {"/docs", "/openapi.json", "/redoc"}:
            return JSONResponse({"detail": "운영 환경에서 제공하지 않습니다."}, 404)
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        try:
            client, user = await run_in_threadpool(auth.resolve, token if scheme.lower() == "bearer" else "")
        except auth.AuthError as e:
            return JSONResponse({"detail": str(e)}, e.status)
        request.state.token = token
        identity, erp = auth.identity.set(user), active_client.set(client)
        try:
            response = await call_next(request)
        finally:
            auth.identity.reset(identity)
            active_client.reset(erp)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _readable(doctype, ids):
    names = sorted(set(ids))
    allowed = set()
    for i in range(0, len(names), 50):
        rows = get_erp().get_list(doctype, filters=[["name", "in", names[i:i+50]]], fields=["name"], limit=50)
        allowed.update(r["name"] for r in rows)
    return allowed


def _readable_impact(lot, item, impact):
    """이전 버전이나 중복 실행의 고객 정보는 현재 조회 권한과 다시 대조한다."""
    try:
        if not lot or lot not in _readable("Batch", [lot]):
            return False
        if "shipments" in impact:
            notes = {s["delivery_note"] for s in impact["shipments"]}
            return notes <= _readable("Delivery Note", notes)
        # 예전 저장본에는 전표 번호가 없어 시리얼과 고객을 함께 대조해야 한다.
        from .flow.erpnext import visible_deliveries
        from .trace import build_impact
        if not item:
            return False
        erp = get_erp()
        g = build_impact(erp.trace_forward(item, lot), lot, item)
        visible_deliveries(erp, g)
        live = {(n["label"], n["shipped"]["customer"]) for n in g["nodes"] if n.get("shipped")}
        return all((r["serial"], r["shipped_to"]) in live for r in impact["robots"] if r.get("shipped_to"))
    except (KeyError, ValueError, ERPError, httpx.HTTPError):
        return False


def visible(query):
    """저장된 고객 정보도 현재 계정이 출하 전표와 LOT를 읽을 수 있을 때만 공유한다."""
    if not settings.PRODUCTION:
        return query
    user = auth.current()
    records = query.join(RunAccess, RunAccess.run_id == ChangeRequest.run_id).with_entities(
        ChangeRequest.id, ChangeRequest.target, RunAccess.owner, RunAccess.teams, ChangeRequest.evidence)
    targets, required = {}, {}
    for cid, target, owner, teams, evidence in records:
        if not target.startswith("Batch/") or not (owner == user["usr"] or (
                user["can_approve"] and set(teams).intersection(user["teams"]))):
            continue
        impact = evidence.get("impact") or {}
        before = (evidence.get("review") or {}).get("before") or {}
        if "shipments" not in impact and any(r.get("shipped_to") for r in impact.get("robots", [])):
            if not _readable_impact(target[6:], (evidence.get("document") or {}).get("item_code"), impact):
                continue
        targets[cid] = target[6:]
        required[cid] = {s["delivery_note"] for snapshot in (impact, before)
                         for s in (snapshot.get("shipments") or [])}
    allowed = _readable("Batch", targets.values())
    ids = [cid for cid, lot in targets.items() if lot in allowed]
    try:
        deliveries = _readable("Delivery Note", (dn for cid in ids for dn in required[cid]))
    except (KeyError, ERPError, httpx.HTTPError):
        deliveries = set()
    return query.filter(ChangeRequest.id.in_([cid for cid in ids if required[cid] <= deliveries]))


def decision_restrictions(db, requests):
    """열람을 허용한 요청만 대상으로 실제 등록자와 현재 계정을 대조한다."""
    if not settings.SEPARATE_APPROVAL:
        return {}
    active = {cr.id: cr.run_id for cr in requests if cr.status in ACTIVE}
    if not active:
        return {}
    owners = dict(db.query(RunAccess.run_id, RunAccess.owner).filter(
        RunAccess.run_id.in_(set(active.values()))).all())
    uid = auth.current()["usr"]
    restricted = {}
    for request_id, run_id in active.items():
        owner = owners.get(run_id)
        if (not isinstance(owner, str) or not owner or owner != owner.strip()
                or not owner.isprintable() or owner.casefold() == "guest"):
            restricted[request_id] = "등록자 확인 불가"
        elif owner.casefold() == uid.casefold():
            restricted[request_id] = "등록자와 승인자 동일"
    return restricted


def require_separate_approval(db, cr, operation):
    reason = decision_restrictions(db, [cr]).get(cr.id)
    if not reason:
        return
    message = "등록자와 다른 승인자가 처리해야 합니다. 등록자를 확인할 수 없는 요청은 관리자에게 문의하세요."
    try:
        log(db, auth.current()["usr"], "변경 요청 결재 차단", cr.target, change_request_id=cr.id,
            operation=operation, reason=reason)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        message += " 차단 기록을 저장하지 못했습니다."
    raise HTTPException(403, message)


def require_run(run_id):
    if not settings.PRODUCTION:
        return
    with SessionLocal() as db:
        record = db.get(RunAccess, run_id)
        requests = db.query(ChangeRequest).filter_by(run_id=run_id)
        if record and requests.first():
            if visible(requests).first():
                return
        elif record and record.owner == auth.current()["usr"]:
            # 중복 제안 보류 등 요청이 생성되지 않은 실행에도 과거 추적 결과가 있을 수 있다.
            from .agent.graph import snapshot
            state = snapshot(run_id) or {}
            batch = state.get("erp") or {}
            if not state.get("impact") or _readable_impact(batch.get("batch_no"), batch.get("item_code"), state["impact"]):
                return
    raise HTTPException(404, "조회 가능한 실행 기록이 없습니다.")


def register(run_id, name):
    user = auth.current()
    with SessionLocal() as db:
        db.add(RunAccess(run_id=run_id, owner=user["usr"], teams=user["teams"], filename=name,
                         expires_at=now() + dt.timedelta(days=settings.RETENTION_DAYS)))
        log(db, user["usr"], "원본 등록", run_id)
        db.commit()


def held(db, run_id):
    return db.query(ChangeRequest).filter_by(run_id=run_id).filter(ChangeRequest.status.in_(ACTIVE)).first() is not None


def remove(db, record, actor):
    (UPLOADS / f"{record.run_id}.pdf").unlink(missing_ok=True)
    record.deleted_at = now()
    log(db, actor, "원본 PDF 삭제", record.run_id)
    db.commit()


def purge():
    with SessionLocal() as db:
        for record in db.query(RunAccess).filter(RunAccess.deleted_at.is_(None), RunAccess.expires_at <= now()):
            if not held(db, record.run_id):
                remove(db, record, "보관 기간 만료")


@asynccontextmanager
async def lifespan(app):
    stop = threading.Event()
    def maintain():
        import logging
        while not stop.wait(900):
            try:
                auth.expire_sessions()
                purge()
            except Exception:
                logging.exception("세션 및 원본 정리 실패")
    if settings.PRODUCTION:
        purge()
        threading.Thread(target=maintain, daemon=True).start()
    try:
        yield
    finally:
        stop.set()
