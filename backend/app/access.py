"""사내 모드의 요청별 ERP 세션, 검사 기록 공유 범위 및 PDF 보존 정책."""
import datetime as dt
import threading
from contextlib import asynccontextmanager

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import auth, settings
from .db import DATA_DIR, ChangeRequest, RunAccess, SessionLocal, log, now
from .erp import active_client, get_erp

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


def visible(query):
    """제출자 또는 같은 부서 승인자이면서 현재 ERP에서 해당 LOT를 읽을 수 있어야 한다."""
    if not settings.PRODUCTION:
        return query
    user = auth.current()
    records = query.join(RunAccess, RunAccess.run_id == ChangeRequest.run_id).with_entities(
        ChangeRequest.id, ChangeRequest.target, RunAccess.owner, RunAccess.teams)
    targets = {cid: target[6:] for cid, target, owner, teams in records
               if target.startswith("Batch/") and (owner == user["usr"] or (
                   user["can_approve"] and set(teams).intersection(user["teams"])))}
    lots = sorted(set(targets.values()))
    allowed = set()
    for i in range(0, len(lots), 50):
        rows = get_erp().get_list("Batch", filters=[["name", "in", lots[i:i+50]]], fields=["name"], limit=50)
        allowed.update(r["name"] for r in rows)
    return query.filter(ChangeRequest.id.in_([key for key, lot in targets.items() if lot in allowed]))


def require_run(run_id):
    if not settings.PRODUCTION:
        return
    with SessionLocal() as db:
        record = db.get(RunAccess, run_id)
        requests = db.query(ChangeRequest).filter_by(run_id=run_id)
        if record and (visible(requests).first() if requests.first() else record.owner == auth.current()["usr"]):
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
