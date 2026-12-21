"""ERP Copilot 자체 DB: 변경 요청과 감사 기록.

ERPNext에는 '승인된 결과'만 들어가고, AI가 만든 제안·근거·승인 이력은 여기에 남습니다.
DATABASE_URL이 없으면 로컬 개발용 SQLite 파일(backend/data/copilot.db)을 씁니다.
"""
import datetime as dt
import os
from pathlib import Path

from sqlalchemy import JSON, DateTime, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

# COPILOT_DATA_DIR: 테스트는 임시 폴더를 써서 개발용 기록(변경 요청·감사 로그)을 더럽히지 않는다
DATA_DIR = Path(os.environ.get("COPILOT_DATA_DIR") or Path(__file__).resolve().parent.parent / "data")
DATA_DIR.mkdir(exist_ok=True)
DATABASE_URL = os.environ.get("DATABASE_URL") or f"sqlite:///{DATA_DIR / 'copilot.db'}"

engine = create_engine(DATABASE_URL, future=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class Base(DeclarativeBase):
    pass


class RunAccess(Base):
    __tablename__ = "run_access"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner: Mapped[str] = mapped_column(String(140), index=True)
    teams: Mapped[list] = mapped_column(JSON)
    filename: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), index=True)
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ChangeRequest(Base):
    """AI가 제안하고 사람이 승인·거절하는 ERP 변경 한 건."""
    __tablename__ = "change_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)  # 에이전트 실행(=LangGraph thread) id
    kind: Mapped[str] = mapped_column(String(40))  # 예: lot_block
    target: Mapped[str] = mapped_column(String(140))  # 예: Batch/R-2411-07
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text)  # 사람이 읽는 설명
    evidence: Mapped[dict] = mapped_column(JSON)  # 문서 근거, 판정, 영향 요약
    actions: Mapped[list] = mapped_column(JSON)  # 승인 시 ERP에 할 일 목록
    status: Mapped[str] = mapped_column(String(20), default="대기")  # 대기 / 승인·반영 / 거절 / 반영 실패
    decided_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    erp_result: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    decided_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def to_dict(self) -> dict:
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}


class AuditLog(Base):
    """누가 언제 무엇을 했는지 (AI 포함)."""
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    actor: Mapped[str] = mapped_column(String(80))  # 'AI 에이전트' 또는 사람 이름
    action: Mapped[str] = mapped_column(String(80))
    target: Mapped[str] = mapped_column(String(140))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)

    def to_dict(self) -> dict:
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}


def init_db() -> None:
    Base.metadata.create_all(engine)


def log(db: Session, actor: str, action: str, target: str, **detail) -> None:
    db.add(AuditLog(actor=actor, action=action, target=target, detail=detail))
