"""시연 기본값은 유지하되 운영용 저장소와 ERP 주소는 별도로 받는다."""
import os
from pathlib import Path

ENV = os.getenv("COPILOT_ENV", "demo")
if ENV not in {"demo", "production"}:
    raise RuntimeError("COPILOT_ENV는 demo 또는 production으로 지정하세요.")
PRODUCTION = ENV == "production"


def _production_flag(name):
    value = os.getenv(name, "0")
    if value not in {"0", "1"}:
        raise RuntimeError(f"{name}는 0 또는 1로 지정하세요.")
    if value == "1" and not PRODUCTION:
        raise RuntimeError(f"{name}=1은 사내 운영 모드에서만 사용할 수 있습니다.")
    return value == "1"


ERP_READ_ONLY = _production_flag("COPILOT_ERP_READ_ONLY")
SEPARATE_APPROVAL = _production_flag("COPILOT_SEPARATE_APPROVAL")
SHOWCASE = os.getenv("COPILOT_SHOWCASE") == "1"
if SHOWCASE:
    _state = Path.home() / ".erp-copilot-showcase"
    _internal = _state / "internal"
    if (not PRODUCTION or os.getenv("ERP_URL") != "http://127.0.0.1:18348"
            or os.getenv("COPILOT_PRODUCTION_DB") or _state.is_symlink() or _internal.is_symlink()
            or os.getenv("COPILOT_PRODUCTION_DIR") != str(_internal.resolve())):
        raise RuntimeError("시연 모드에는 전용 로컬 ERP와 전용 데이터 경로가 필요합니다.")
TEAMS = {r.strip() for r in os.getenv("COPILOT_TEAM_ROLES", "").split(",") if r.strip()}
# 승인 기한을 명시한 회사만 달력일 기준으로 지연을 판정한다.
_approval_days = os.getenv("COPILOT_APPROVAL_DAYS", "").strip()
APPROVAL_DAYS = int(_approval_days) if _approval_days else None
if APPROVAL_DAYS is not None and not 0 <= APPROVAL_DAYS <= 3650:
    raise RuntimeError("COPILOT_APPROVAL_DAYS는 0~3650 사이의 일수로 지정하세요.")
RETENTION_DAYS = int(os.getenv("COPILOT_PDF_DAYS", "30"))
if PRODUCTION:
    if not os.environ.get("ERP_URL") or not TEAMS or RETENTION_DAYS < 1:
        raise RuntimeError("운영 모드에는 ERP_URL, COPILOT_TEAM_ROLES, 양수인 COPILOT_PDF_DAYS가 필요합니다.")
    if not os.getenv("COPILOT_PRODUCTION_DIR"):
        raise RuntimeError("COPILOT_PRODUCTION_DIR에 전용 데이터 경로가 필요합니다.")
    root = Path(os.environ["COPILOT_PRODUCTION_DIR"]).resolve()
    if not Path(os.environ["COPILOT_PRODUCTION_DIR"]).is_absolute() or root.is_relative_to(Path(__file__).resolve().parents[1] / "data"):
        raise RuntimeError("운영 데이터 전용 절대 경로를 지정하세요.")
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.environ["COPILOT_DATA_DIR"] = str(root)
    os.environ["DATABASE_URL"] = os.getenv("COPILOT_PRODUCTION_DB", "")
    os.environ["LLM_CACHE"] = "0"
    os.environ["LLM_SUMMARY"] = "0"
