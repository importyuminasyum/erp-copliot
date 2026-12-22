"""ERP Copilot 백엔드 진입점.

화면과 AI 에이전트는 이 서버를 통해서만 ERP 데이터를 읽고,
ERP 변경 요청은 승인 후 반영하고, 본인 배정은 개별 확인 후에만 완료합니다.
"""
import os
from contextvars import copy_context
import httpx
import threading
import uuid
from pathlib import Path
from typing import Annotated, Literal

from dotenv import load_dotenv

if os.getenv("COPILOT_ENV", "demo") == "demo":
    load_dotenv()  # 운영 서버는 프로세스 환경으로만 설정한다.

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402
from sqlalchemy import String, case, cast, func, or_  # noqa: E402

from . import settings, auth, access, changes, home, assignment_actions, assignment_history, pilot_report, workcase_original  # noqa: E402
from .agent import chat, engineering_intent, graph, llm, purchase, scans  # noqa: E402
from .bom import build_bom_tree  # noqa: E402
from .db import log, now, RunAccess, DATA_DIR, AuditLog, ChangeRequest, SessionLocal, init_db  # noqa: E402
from .erp import ERPError, ERPPermissionError, ERPSessionExpired, get_erp  # noqa: E402
from .trace import TraceConflict, build_impact  # noqa: E402
from .flow_progress import request_day, with_progress  # noqa: E402
from .flow import workcases  # noqa: E402

init_db()
SAMPLES = Path(__file__).resolve().parent.parent / "samples"
UPLOADS = access.UPLOADS
UPLOADS.mkdir(mode=0o700, exist_ok=True)

app = FastAPI(title="ERP Copilot API", version="0.3.0", lifespan=access.lifespan)
app.middleware("http")(access.protect)
app.include_router(assignment_actions.router)
app.include_router(assignment_history.router)
app.include_router(pilot_report.router)
app.include_router(workcase_original.router)


@app.exception_handler(ERPSessionExpired)
async def erp_session_ended(request, exc):
    return JSONResponse({"detail": "ERP 세션이 종료됐습니다. 다시 로그인해 주세요."}, 401)


@app.exception_handler(ERPPermissionError)
async def erp_forbidden(request, exc):
    return JSONResponse({"detail": "현재 ERP 계정에 이 작업의 권한이 없습니다."}, 403)


@app.exception_handler(ERPError)
@app.exception_handler(httpx.HTTPError)
async def erp_unavailable(request, exc):
    return JSONResponse({"detail": "ERP 조회 권한과 연결 상태를 확인하세요."}, 502)


app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


def _erp_call(fn):
    try:
        return fn()
    except TraceConflict as e:
        raise HTTPException(409, str(e))
    except KeyError:
        raise HTTPException(404, "ERPNext에 없는 항목입니다")
    except (ERPPermissionError, ERPSessionExpired):
        raise
    except ERPError as e:
        raise HTTPException(502, "ERP 조회 권한과 연결 상태를 확인하세요." if settings.PRODUCTION else str(e))


@app.get("/home/inbox")
def home_inbox(response: Response):
    """배정 업무와 작성 중인 문서를 현재 ERP 계정에서 다시 읽는다."""
    response.headers["Cache-Control"] = "private, no-store"
    return home.inbox(get_erp())


@app.get("/home/inbox/page")
def home_inbox_page(response: Response, query: Annotated[home.InboxPage, Query()]):
    response.headers["Cache-Control"] = "private, no-store"
    return home.inbox_page(get_erp(), query)


@app.get("/workcases/documents")
def workcase_documents(team: workcases.Team, q: Annotated[str, Query(max_length=100)] = "",
                       offset: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0):
    return _erp_call(lambda: workcases.documents(get_erp(), team, q.strip(), offset))


@app.get("/workcases/flow")
def workcase_flow(ref: Annotated[workcases.CaseRef, Query()]):
    def run():
        erp = get_erp()
        return with_progress(erp, workcases.workflow(erp, ref))
    return _erp_call(run)


@app.get("/quality/inspections")
def quality_inspections() -> list[dict]:
    """입고 검사 이력 (공급사·품목·LOT별 품질 이력 화면)."""
    from . import quality
    return _erp_call(lambda: quality.inspections(get_erp()))


@app.get("/batches")
def list_batches(disabled: bool = True, limit: int = 20) -> list[dict]:
    """사용 중지된 LOT 목록 (대시보드). disabled=false 면 사용 가능한 LOT."""
    def run():
        rows = get_erp().get_list("Batch", filters=[["disabled", "=", 1 if disabled else 0]],
                                  fields=["name", "item", "batch_qty", "modified"], limit=limit)
        rows.sort(key=lambda r: r.get("modified") or "", reverse=True)
        return [{"batch_no": r["name"], "item_code": r["item"], "qty": r.get("batch_qty"),
                 "changed_at": r.get("modified")} for r in rows]
    return _erp_call(run)


@app.get("/batches/{batch_no}")
def get_batch(batch_no: str) -> dict:
    def run():
        b = get_erp().get_doc("Batch", batch_no)
        return {"batch_no": b["name"], "item_code": b["item"], "disabled": bool(b.get("disabled")),
                "qty": b.get("batch_qty"), "date": b.get("manufacturing_date")}
    return _erp_call(run)


@app.get("/batches/{batch_no}/impact")
def get_batch_impact(batch_no: str) -> dict:
    """LOT가 들어간 모듈·로봇·출하 고객 (중복 제거된 그래프)."""
    def run():
        erp = get_erp()
        b = erp.get_doc("Batch", batch_no)
        rows = erp.trace_forward(b["item"], batch_no)
        g = build_impact(rows, batch_no, b["item"])
        if settings.PRODUCTION:
            from .flow.erpnext import visible_deliveries
            visible_deliveries(erp, g)
        g["batch_disabled"] = bool(b.get("disabled"))
        return g
    return _erp_call(run)


@app.get("/batches/{batch_no}/flow")
def batch_flow_view(batch_no: str):
    return with_progress(get_erp(), get_batch_flow(batch_no))


def get_batch_flow(batch_no: str) -> dict:
    """업무 흐름: LOT 하나를 따라 부서별 서류와 서류 사이 연결(강함·약함), 빠진 서류. ERP는 읽기만."""
    from .agent.recommend import recommend
    from .flow import erpnext as flow_erp
    from .flow.builder import build_flow, verified_failures
    from .trace import summarize

    def run():
        facts = flow_erp.collect(get_erp(), batch_no)
        with SessionLocal() as db:
            crs = [c.to_dict() for c in access.visible(db.query(ChangeRequest).filter_by(
                target=f"Batch/{batch_no}")).order_by(ChangeRequest.id)]
        for cr in crs:
            cr["created_at"] = request_day(cr["created_at"])
        supplier = next((r["supplier"] for r in facts["receipts"] if r.get("supplier")), "")
        # LOT 중지나 본문 언급만으로 불합격을 추정하지 않는다.
        failed = [check for cr in crs for check in verified_failures(cr, facts["lot"])]
        actions = []
        if failed or any(q.get("result") == "불합격" for q in facts["inspections"]):
            actions = recommend(batch_no, facts["lot"]["item_code"], facts["lot"].get("qty"), supplier,
                                summarize(facts["impact"]), failed)
        return build_flow(facts, crs, actions)
    return _erp_call(run)


@app.get("/batches/{batch_no}/flow/original")
def flow_original(batch_no: str, doc_id: str, number: str) -> Response:
    """파일 경로나 ERP 문서 종류를 클라이언트에서 받지 않고 현재 흐름에서 확인한다."""
    import httpx
    from .flow.original import read_original

    doc = next((d for d in get_batch_flow(batch_no)["docs"] if d["id"] == doc_id), None)
    if not doc:
        raise HTTPException(404, "이 LOT에 연결된 문서가 없습니다.")
    try:
        mime, content = read_original(get_erp(), doc, number)
    except KeyError:
        raise HTTPException(404, "연결된 원본을 찾을 수 없습니다.")
    except ValueError:
        raise HTTPException(415, "PDF, PNG, JPEG 첨부만 볼 수 있습니다.")
    except (ERPError, httpx.HTTPError):
        raise HTTPException(502, "ERP 원본을 불러오지 못했습니다.")
    headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
    if mime == "print":
        return JSONResponse({"print": content}, headers=headers)
    return Response(content, media_type=mime, headers=headers)


@app.post("/dev/flow-mock")
def save_flow_mock() -> dict:
    """(개발용, dev.sh에서만) 업무 흐름 실제 결과를 화면의 예시 데이터로 저장 — scripts/save_flow_mock.py와 같은 일."""
    if settings.PRODUCTION or os.environ.get("COPILOT_DEV") != "1":
        raise HTTPException(404, "개발 모드에서만 써요")
    import json
    out = Path(__file__).resolve().parents[2] / "frontend" / "src" / "mock"
    saved = {}
    for lot in ("R-2411-07", "R-2412-03"):
        flow = get_batch_flow(lot)
        flow["_note"] = "예시 데이터: 백엔드가 없을 때 보여 줌. 실제 ERPNext 결과를 저장 (POST /dev/flow-mock 또는 scripts/save_flow_mock.py)"
        (out / f"flow_{lot}.json").write_text(json.dumps(flow, ensure_ascii=False, indent=1), encoding="utf-8")
        saved[lot] = flow["summary"]
    return saved


@app.get("/boms/{item_code}")
def get_bom(item_code: str) -> dict:
    """품목의 기본 BOM을 끝까지 펼친 트리 (재고·LOT 상태 포함)."""
    return _erp_call(lambda: build_bom_tree(get_erp(), item_code))


# ---------------- AI 에이전트 ----------------

@app.post("/agent/scan")
def scan_document(file: UploadFile = File(...)):
    from .agent.business_document import DocumentError, MAX_BYTES
    try:
        result = scans.recognize(file.file.read(MAX_BYTES + 1))
    except DocumentError as exc:
        raise HTTPException(422, str(exc))
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    if settings.PRODUCTION:
        with SessionLocal() as db:
            log(db, auth.current()["usr"], "스캔 문서 인식", "OCR", pages=len(result["pages"]))
            db.commit()
    return JSONResponse(result, headers={"Cache-Control":"private, no-store"})


@app.post("/agent/scan/review")
def scan_review(body: scans.Review):
    from .agent.business_document import DocumentError
    from .agent.compare import compare_document
    try:
        result = scans.inspect(body)
        if result is None:
            table = scans.to_table(body.pages)
            result = {"comparison":_erp_call(lambda: compare_document(get_erp(), "검토.csv", table, body.kind, body.number))}
    except DocumentError as exc:
        raise HTTPException(422, str(exc))
    if settings.PRODUCTION:
        with SessionLocal() as db:
            log(db, auth.current()["usr"], "스캔 문서 검토", "OCR/" + body.kind,
                pages=len(body.pages), counts=result.get("comparison", {}).get("counts", {}))
            db.commit()
    return JSONResponse(result, headers={"Cache-Control":"private, no-store"})


@app.post("/agent/compare")
def agent_compare(file: UploadFile = File(...), kind: str = Form(""), number: str = Form("")):
    """원본은 요청 동안만 읽는다. 검사 그래프·변경 요청·ERP 쓰기와 연결하지 않는다."""
    from .agent.business_document import DocumentError, MAX_BYTES
    from .agent.compare import compare_document

    try:
        data = file.file.read(MAX_BYTES + 1)
        result = _erp_call(lambda: compare_document(get_erp(), file.filename or "", data, kind, number))
    except DocumentError as e:
        raise HTTPException(422, str(e))
    if settings.PRODUCTION:
        with SessionLocal() as db:
            log(db, auth.current()["usr"], "구매 문서 대조", (result["target"] + "/" + result["number"])[:140],
                status=result["status"], counts=dict(result["counts"]))
            db.commit()
    return JSONResponse(result, headers={"Cache-Control": "private, no-store"})


if not settings.PRODUCTION:
    @app.post("/agent/engineering/intent")
    def classify_engineering(body: engineering_intent.EngineeringQuestion):
        intent = engineering_intent.classify(body.question)
        return JSONResponse({"intent": intent}, headers={"Cache-Control": "no-store"})


@app.post("/agent/chat")
def agent_chat(body: chat.Question):
    if body.run_id:
        access.require_run(body.run_id)
    stream = chat.stream(body, batch=get_batch, impact=get_batch_impact, flow=get_batch_flow,
                         quality=quality_inspections, snapshot=graph.snapshot, origins=trace_origins, case_erp=get_erp,
                         buyer=lambda name, draft: purchase.brief(get_erp(), name, draft))
    return StreamingResponse(stream, media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


@app.get("/agent/status")
def agent_status() -> dict:
    on = llm.available()
    return {"llm": on, "model": llm.MODEL if on else None, "base_url": None if settings.PRODUCTION else llm.BASE_URL, "kind": llm.kind() if on else None,
            "extractor": f"LLM ({llm.MODEL})" if on else "규칙 기반 (LLM 꺼짐)"}


@app.get("/agent/samples")
def agent_samples() -> list[str]:
    return [] if settings.PRODUCTION else sorted(p.name for p in SAMPLES.glob("*.pdf"))


# 실행 상태 (메모리). 단계별 결과는 LangGraph 체크포인트에 저장돼서 서버를 다시 켜도 남는다.
RUNS: dict[str, dict] = {}


def _work(run_id: str, name: str, path: str) -> None:
    try:
        graph.start(run_id, name, path)
        RUNS[run_id]["status"] = "done"
    except Exception as e:  # ERP·LLM 오류를 화면에 보여 줌
        RUNS[run_id].update(status="error", error="검사 중 오류가 발생했습니다. ERP 권한과 문서를 확인하세요." if settings.PRODUCTION else str(e)[:300])


@app.post("/agent/runs")
def agent_run(file: UploadFile | None = File(None), sample: str | None = Form(None),
              wait: bool = Form(False)) -> dict:
    """성적서를 넣으면 에이전트가 승인 대기(또는 종료)까지 진행한다.

    기본은 바로 run_id를 돌려주고 뒤에서 진행 → 화면이 GET /agent/runs/{id}로 단계를 실시간으로 본다.
    wait=true 이면 끝날 때까지 기다렸다가 결과를 돌려준다.
    """
    run_id = uuid.uuid4().hex[:12]
    if file is not None:
        if not (file.filename or "").lower().endswith(".pdf"):
            raise HTTPException(400, "PDF만 올릴 수 있어요")
        path = UPLOADS / f"{run_id}.pdf"
        limit = 20 * 1024 * 1024
        data = file.file.read(limit + 1) if settings.PRODUCTION else file.file.read()
        if settings.PRODUCTION and (len(data) > limit or not data.startswith(b"%PDF-")):
            raise HTTPException(400, "20MB 이하 PDF만 등록할 수 있습니다.")
        name = Path(file.filename).name
        with path.open("xb") as out:
            out.write(data)
        if settings.PRODUCTION:
            try:
                access.register(run_id, name)
            except Exception:
                path.unlink(missing_ok=True)
                raise
    elif sample and not settings.PRODUCTION:
        path = SAMPLES / Path(sample).name
        if not path.exists():
            raise HTTPException(404, "예시 문서가 없어요")
        name = path.name
    else:
        raise HTTPException(400, "file 또는 sample 이 필요해요")
    RUNS[run_id] = {"status": "running", "error": None, "file_name": name}
    if wait:
        _work(run_id, name, str(path))
        if RUNS[run_id]["status"] == "error":
            raise HTTPException(502, RUNS[run_id]["error"])
        return agent_run_get(run_id)
    threading.Thread(target=copy_context().run, args=(_work, run_id, name, str(path)), daemon=True).start()
    return agent_run_get(run_id)


@app.get("/agent/runs/{run_id}")
def agent_run_get(run_id: str) -> dict:
    access.require_run(run_id)
    info = RUNS.get(run_id)
    snap = graph.snapshot(run_id)
    if not snap and not info:
        raise HTTPException(404, "실행 기록이 없어요")
    base = dict(snap) if snap else {"run_id": run_id, "file_name": info["file_name"], "steps": [], "waiting_for_approval": False}
    base.setdefault("run_id", run_id)  # 그래프가 막 시작돼 상태가 비어 있을 때도 화면이 run_id로 이어서 조회하게
    base.setdefault("file_name", info["file_name"] if info else "")
    base.setdefault("steps", [])
    base["status"] = info["status"] if info else "done"  # 재시작 후엔 기록이 있으면 끝난 것
    base["error"] = info.get("error") if info else None
    if settings.SEPARATE_APPROVAL and base.get("change_request_id"):
        with SessionLocal() as db:
            requests = db.query(ChangeRequest).filter_by(run_id=run_id, id=base["change_request_id"])
            if access.decision_restrictions(db, requests):
                base["decision_restricted"] = True
    return base


@app.get("/agent/runs/{run_id}/document")
def agent_run_document(run_id: str) -> FileResponse:
    """실행에 쓴 원본 PDF (화면에서 근거 옆에 띄움)."""
    access.require_run(run_id)
    if settings.PRODUCTION:
        with SessionLocal() as db:
            record = db.get(RunAccess, run_id)
            if record.deleted_at or (record.expires_at.replace(tzinfo=now().tzinfo) <= now() and not access.held(db, run_id)):
                raise HTTPException(410, "원본이 삭제되었거나 보관 기간이 만료됐습니다.")
            path = UPLOADS / f"{run_id}.pdf"
            log(db, auth.current()["usr"], "원본 열람 요청", run_id)
            db.commit()
    else:
        path = graph.document_path(run_id)
    if not path or not path.exists():
        raise HTTPException(404, "원본 문서가 없어요")
    return FileResponse(path, media_type="application/pdf",
                        headers={"Content-Disposition": "inline"})


@app.delete("/agent/runs/{run_id}/document")
def delete_pdf(run_id: str):
    if not settings.PRODUCTION:
        raise HTTPException(404)
    with _decision_lock, SessionLocal() as db:
        record = db.get(RunAccess, run_id)
        if not record or record.owner != auth.current()["usr"] or record.deleted_at:
            raise HTTPException(404, "삭제 가능한 원본이 없습니다.")
        if RUNS.get(run_id, {}).get("status") == "running" or access.held(db, run_id):
            raise HTTPException(409, "검사·승인·반영 확인 중인 원본은 보존됩니다.")
        access.remove(db, record, auth.current()["usr"])
    return {"deleted": True}


@app.get("/agent/recent")
def recent():
    if not settings.PRODUCTION:
        return []
    with SessionLocal() as db:
        records = db.query(RunAccess).filter_by(owner=auth.current()["usr"]).order_by(RunAccess.created_at.desc()).limit(10).all()
        requests = db.query(ChangeRequest).filter(ChangeRequest.run_id.in_([r.run_id for r in records]))
        hidden = {cr.run_id for cr in requests} - {cr.run_id for cr in access.visible(requests)}
        return [{"run_id": r.run_id, "file": r.filename, "created_at": r.created_at,
                 "expires_at": r.expires_at, "deleted": bool(r.deleted_at)} for r in records if r.run_id not in hidden]


# ---------------- 변경 요청 (사람의 승인) ----------------

class Decision(BaseModel):
    review_version: int = 0
    by: str = ""  # AUTH_MODE=off 일 때만 씀. 켜져 있으면 로그인한 ERPNext 사용자 이름
    reason: str = ""


class Login(BaseModel):
    usr: str
    pwd: str


@app.get("/auth/mode")
def auth_mode() -> dict:
    config = {"mode": auth.MODE, "roles": auth.ROLES, "environment": settings.ENV}
    if settings.SHOWCASE:
        config["showcase"] = True
    if settings.ERP_READ_ONLY:
        config["erp_read_only"] = True
    if settings.SEPARATE_APPROVAL:
        config["separate_approval"] = True
    return config


@app.get("/auth/me")
def me():
    if not settings.PRODUCTION:
        raise HTTPException(404)
    return auth.current()


@app.post("/auth/logout")
def logout(request: Request):
    if settings.PRODUCTION:
        auth.expire_sessions(request.state.token)
    return {"ok": True}


@app.post("/auth/login")
def auth_login(body: Login) -> dict:
    """ERPNext 계정으로 로그인 (AUTH_MODE=erpnext 일 때)."""
    if auth.MODE != "erpnext":
        raise HTTPException(400, "로그인 기능이 꺼져 있어요 (AUTH_MODE=erpnext 로 켜기)")
    try:
        return auth.login(body.usr.strip(), body.pwd)
    except auth.AuthError as e:
        raise HTTPException(e.status, str(e))
    except ERPError as e:
        raise HTTPException(502, str(e))


MAX_DB_INTEGER = 2**63 - 1
REQUEST_STATES = {
    "pending": ("대기",),
    "recovery": ("부분 반영", "반영 확인 필요"),
    "applied": ("승인·반영",),
}


def _request_views(db, requests):
    restricted = access.decision_restrictions(db, requests)
    return [{**cr.to_dict(), "decision_restricted": True} if cr.id in restricted else cr.to_dict()
            for cr in requests]


@app.get("/change-requests")
def list_change_requests(
    status: Annotated[Literal["pending", "applied", "recovery"] | None, Query(alias="filter")] = None,
    q: str = "",
    offset: Annotated[int, Query(ge=0, le=MAX_DB_INTEGER)] = 0,
    limit: Annotated[int, Query(ge=1, le=101)] = 100,
    target: str | None = None,
) -> list[dict]:
    """q는 대상·제목·문서 번호의 일부 또는 #요청번호로 검색하고 target은 대상 전체가 일치해야 한다."""
    with SessionLocal() as db:
        rows = db.query(ChangeRequest)
        if status:
            rows = rows.filter(ChangeRequest.status.in_(REQUEST_STATES[status]))
        if target is not None:
            rows = rows.filter(ChangeRequest.target == target)
        term = q.strip()
        if term.startswith("#") and term[1:].isdecimal():
            rows = rows.filter(cast(ChangeRequest.id, String) == term[1:])
        elif term:
            rows = rows.filter(or_(
                ChangeRequest.target.icontains(term, autoescape=True),
                ChangeRequest.title.icontains(term, autoescape=True),
                ChangeRequest.evidence["document"]["doc_no"].as_string().icontains(term, autoescape=True),
            ))
        # 권한을 대조한 결과에서 페이지를 나눠야 숨겨진 요청이 목록의 자리를 차지하지 않는다.
        active_first = case((ChangeRequest.status.in_(access.ACTIVE), 0), else_=1)
        rows = access.visible(rows).order_by(active_first, ChangeRequest.id.desc())
        return _request_views(db, rows.offset(offset).limit(limit).all())


@app.get("/change-requests/summary")
def change_request_summary() -> dict[str, int]:
    """현재 계정이 열람 가능한 전체 요청을 목록 필터와 동일한 기준으로 집계한다."""
    with SessionLocal() as db:
        rows = access.visible(db.query(ChangeRequest))
        counts = dict(rows.with_entities(ChangeRequest.status, func.count(ChangeRequest.id))
                      .group_by(ChangeRequest.status).all())
        return {key: sum(counts.get(state, 0) for state in states) for key, states in REQUEST_STATES.items()}


@app.get("/change-requests/{cr_id}")
def get_change_request(cr_id: int) -> dict:
    if not 1 <= cr_id <= MAX_DB_INTEGER:
        raise HTTPException(404, "변경 요청이 없어요")
    with SessionLocal() as db:
        cr = access.visible(db.query(ChangeRequest).filter_by(id=cr_id)).first()
        if not cr:
            raise HTTPException(404, "변경 요청이 없어요")
        return _request_views(db, [cr])[0]


_decision_lock = threading.Lock()


def _decide(cr_id: int, approved: bool, d: Decision, authorization: str | None) -> dict:
    with _decision_lock:
        return _decide_once(cr_id, approved, d, authorization)


def _decide_once(cr_id: int, approved: bool, d: Decision, authorization: str | None) -> dict:
    try:
        auth.require_erp_write("변경 요청 승인" if approved else "변경 요청 거절")
        user = auth.approver_from(authorization)
    except auth.AuthError as e:
        raise HTTPException(e.status, str(e))
    if user:
        d.by = f"{user['name']} ({user['usr']})"
    with SessionLocal() as db:
        cr = access.visible(db.query(ChangeRequest).filter_by(id=cr_id)).first()
        if not cr:
            raise HTTPException(404, "변경 요청이 없어요")
        if cr.status != "대기":
            raise HTTPException(409, f"이미 처리된 요청이에요 ({cr.status})")
        access.require_separate_approval(db, cr, "승인" if approved else "거절")
        if approved and cr.kind == "lot_block":
            version = (cr.evidence or {}).get("review", {}).get("version", 0)
            if version != d.review_version:
                raise HTTPException(409, "다른 화면에서 영향 범위를 갱신했습니다. 새로고침 후 다시 확인하세요.")
            doc_no = ((cr.evidence or {}).get("document") or {}).get("doc_no")
            if doc_no:
                applied = db.query(ChangeRequest).filter_by(target=cr.target, kind=cr.kind).filter(
                    ChangeRequest.status.in_(("승인·반영", "부분 반영", "반영 확인 필요")))
                for prior in applied:
                    if ((prior.evidence or {}).get("document") or {}).get("doc_no") == doc_no:
                        raise HTTPException(409, f"같은 LOT와 문서 번호로 이미 반영한 요청 #{prior.id}이 있습니다.")
        run_id = cr.run_id
    if not d.by.strip():
        raise HTTPException(400, "승인자 이름이 필요해요")
    if not approved and not d.reason.strip():
        raise HTTPException(400, "거절 사유를 적어 주세요")
    graph.decide(run_id, approved, d.by.strip(), d.reason.strip())
    with SessionLocal() as db:
        return db.get(ChangeRequest, cr_id).to_dict()


@app.post("/change-requests/{cr_id}/approve")
def approve(cr_id: int, d: Decision, authorization: str | None = Header(None)) -> dict:
    return _decide(cr_id, True, d, authorization)


@app.post("/change-requests/{cr_id}/reject")
def reject(cr_id: int, d: Decision, authorization: str | None = Header(None)) -> dict:
    return _decide(cr_id, False, d, authorization)


@app.post("/change-requests/{cr_id}/recover")
def recover(cr_id: int, d: Decision, authorization: str | None = Header(None)) -> dict:
    try:
        auth.require_erp_write("ERP 반영 재처리")
        user = auth.approver_from(authorization)
    except auth.AuthError as e:
        raise HTTPException(e.status, str(e))
    actor = f"{user['name']} ({user['usr']})" if user else d.by.strip()
    if not actor or not d.reason.strip():
        raise HTTPException(400, "처리자와 재처리 사유가 필요합니다.")
    with _decision_lock, SessionLocal() as db:
        cr = access.visible(db.query(ChangeRequest).filter_by(id=cr_id)).first()
        if not cr or cr.status not in ("부분 반영", "반영 확인 필요"):
            raise HTTPException(409, "재처리 대상이 아닙니다.")
        access.require_separate_approval(db, cr, "재반영")
        log(db, actor, "ERP 재확인 요청", cr.target, change_request_id=cr.id, reason=d.reason, before=cr.erp_result)
        db.commit()
        try:
            rows = changes.recover(get_erp(), cr)
        except Exception as e:
            message = str(e) if type(e) is ValueError else "ERP 조회 실패로 중단했습니다. 권한 및 연결을 확인하세요."
            log(db, actor, "ERP 재확인 보류", cr.target, change_request_id=cr.id, reason=message)
            db.commit()
            raise HTTPException(409, message)
        cr.erp_result = rows
        if all(r["ok"] for r in rows):
            cr.status = "승인·반영"
        elif len(rows) == 2:
            cr.status = "부분 반영" if rows[0]["ok"] else "반영 실패"
        log(db, actor, "ERP 재확인 결과", cr.target, change_request_id=cr.id, status=cr.status, results=rows)
        db.commit()
        return cr.to_dict()


EVAL_DIR = Path(os.environ.get("EVAL_DIR") or Path(__file__).resolve().parents[2] / "eval")


@app.get("/eval/results")
def eval_results() -> list[dict]:
    """scripts/evaluate.py 가 저장한 평가 결과 (방식별 최신 1개씩)."""
    import json
    out = []
    for f in sorted(EVAL_DIR.glob("results_*.json")):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except ValueError:
            pass
    return out


@app.get("/eval/validation")
def eval_validation() -> dict | None:
    """전체 검증이 끝나고 별도로 생성한 요약만 표시한다."""
    import json
    file = EVAL_DIR / "validation.json"
    return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else None


@app.get("/eval/history")
def eval_history() -> list[dict]:
    """추출기를 고칠 때마다 남긴 세트별 최종 판정 점수 (eval/history.json)."""
    import json
    f = EVAL_DIR / "history.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


@app.get("/audit-logs")
def audit_logs(request_id: int | None = None) -> list[dict]:
    if settings.PRODUCTION and not auth.current().get("can_audit"):
        raise HTTPException(403, "감사 기록 관리자만 열람할 수 있습니다.")
    with SessionLocal() as db:
        rows = db.query(AuditLog)
        if request_id is not None:
            if not 1 <= request_id <= MAX_DB_INTEGER:
                return []
            # 감사 권한은 요청 열람 권한과 별개다. 동일 LOT의 다른 요청과 이력을 섞지 않는다.
            run_id = db.query(ChangeRequest.run_id).filter_by(id=request_id).scalar()
            if run_id is None:
                return []
            rows = rows.filter(or_(
                AuditLog.detail["change_request_id"].as_integer() == request_id,
                (AuditLog.target == run_id) & AuditLog.action.in_(("원본 등록", "원본 열람 요청", "원본 PDF 삭제")),
            ))
        return [a.to_dict() for a in rows.order_by(AuditLog.id.desc()).limit(200)]


@app.get("/search")
def search(q: str, team: workcases.Team | None = None):
    from .search import find
    q = q.strip()
    if not 2 <= len(q) <= 80 or "%" in q:
        raise HTTPException(400, "검색어를 2~80자로 입력하세요. % 문자는 사용할 수 없습니다.")
    return _erp_call(lambda: find(get_erp(), q, team))



@app.get("/trace/origins")
def trace_origins(kind: str, name: str):
    from .flow.origins import Lookup, TYPES
    name = name.strip()
    if kind not in TYPES or not 1 <= len(name) <= 140 or name in (".", "..") or any(ch in name for ch in "/?#"):
        raise HTTPException(400, "검색 결과에서 추적할 문서를 선택하세요.")
    return _erp_call(lambda: Lookup(get_erp()).find(kind, name))
