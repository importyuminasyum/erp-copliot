"""시연 기본값은 유지하되 운영용 저장소와 ERP 주소는 별도로 받는다."""
import os
from pathlib import Path

ENV = os.getenv("COPILOT_ENV", "demo")
if ENV not in {"demo", "production"}:
    raise RuntimeError("COPILOT_ENV는 demo 또는 production으로 지정하세요.")
PRODUCTION = ENV == "production"
TEAMS = {r.strip() for r in os.getenv("COPILOT_TEAM_ROLES", "").split(",") if r.strip()}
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
