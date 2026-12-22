"""사내 배포 전 읽기 전용 점검. 앱을 import하거나 .env를 로드하지 않는다."""
import argparse
import http.client
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
COMMON = {"All", "Guest", "Desk User", "*"}
POLICIES = {
    "COPILOT_ERP_READ_ONLY": ("erp_read_only", "ERP 조회 전용"),
    "COPILOT_SEPARATE_APPROVAL": ("separate_approval", "승인자 분리"),
}


def _url(value, *, origin=False):
    try:
        parts = urlsplit(value)
        return (parts.scheme in {"http", "https"} and bool(parts.hostname) and parts.port != 0
                and not any(ch in value for ch in "@?#*\\") and not re.search(r"\s", value)
                and (not origin or not parts.path))
    except ValueError:
        return False


def _roles(text):
    return {role.strip() for role in text.split(",") if role.strip()}


def _storage(value, frontend):
    try:
        path = Path(value)
        if not path.is_absolute():
            return False
        path = path.resolve()
        for root in (ROOT / "backend/data", ROOT / "frontend/public", frontend):
            if path.is_relative_to(root.resolve()):
                return False
        # settings.py는 기동 시 폴더를 만든다. 여기서는 가장 가까운 기존 상위 폴더만 확인한다.
        while not path.exists() and path != path.parent:
            path = path.parent
        return path.is_dir() and os.access(path, os.W_OK | os.X_OK)
    except (OSError, RuntimeError, ValueError):
        return False


def _internal_build(directory):
    try:
        html = (directory / "index.html").read_text(encoding="utf-8")
        match = re.search(r'''src=["']/?(assets/index-[\w-]+\.js)["']''', html)
        if not match or (directory / "demo").exists():
            return False
        script = directory / match[1]
        if not script.resolve().is_relative_to(directory.resolve()):
            return False
        code = script.read_text(encoding="utf-8")
        return ("erp-internal-session" in code and "X-Copilot-Environment" in code
                and "erp-showcase-session" not in code and "erp-copilot-session" not in code)
    except (OSError, RuntimeError, ValueError):
        return False


def local(env, frontend):
    errors, warnings = [], []
    if env.get("COPILOT_ENV") != "production":
        errors.append("COPILOT_ENV를 production으로 지정한 프로세스 환경에서 점검하세요.")
    if env.get("COPILOT_SHOWCASE") == "1":
        errors.append("COPILOT_SHOWCASE를 해제하세요. 시연 전용 환경은 사내 배포에 사용할 수 없습니다.")
    for name in POLICIES:
        if env.get(name, "0") not in ("0", "1"):
            errors.append(f"{name}에는 공백 없이 0 또는 1만 지정하세요.")
    if not _url(env.get("ERP_URL", "")):
        errors.append("ERP_URL에 계정 정보가 없는 회사 ERP의 HTTP 또는 HTTPS 주소를 지정하세요.")
    if not _storage(env.get("COPILOT_PRODUCTION_DIR", ""), frontend):
        errors.append("COPILOT_PRODUCTION_DIR에 시연 데이터와 웹 공개 폴더 밖의 쓰기 가능한 전용 절대 경로를 지정하세요.")
    try:
        if int(env.get("COPILOT_PDF_DAYS", "30")) < 1:
            raise ValueError
    except ValueError:
        errors.append("COPILOT_PDF_DAYS를 1 이상의 정수로 지정하거나 기본 보존 기간을 사용하세요.")
    teams = _roles(env.get("COPILOT_TEAM_ROLES", ""))
    if not teams or teams & COMMON:
        errors.append("COPILOT_TEAM_ROLES에 공통 역할을 제외한 실제 부서 역할을 쉼표로 구분해 지정하세요.")
    approvers = _roles(env.get("APPROVER_ROLES", ""))
    if not env.get("APPROVER_ROLES"):
        warnings.append("기본 승인 역할이 적용됩니다. APPROVER_ROLES로 승인 대상 역할을 명시하고 감사 겸임 여부를 확인하세요.")
    elif not approvers or approvers & COMMON:
        errors.append("APPROVER_ROLES에 공통 역할을 제외한 승인 담당 역할을 지정하세요.")
    if teams & approvers:
        warnings.append("부서 역할과 승인 역할이 겹칩니다. 부서 전체에 승인 권한이 필요한지 확인하세요.")
    if not env.get("CORS_ORIGINS"):
        warnings.append("CORS_ORIGINS가 개발 기본값을 사용합니다. 사내 화면의 허용 출처를 명시하세요.")
    elif not all(_url(value, origin=True) for value in env["CORS_ORIGINS"].split(",")):
        errors.append("CORS_ORIGINS에 경로·공백·와일드카드 없이 허용 출처만 쉼표로 구분해 지정하세요.")
    if env.get("COPILOT_DEV") == "1" or "ERP_USER" in env or "ERP_PASSWORD" in env or env.get("AUTH_MODE") == "off":
        warnings.append("시연용 계정 또는 개발 설정을 운영 환경에서 제거하세요. 사내 로그인에는 개인 계정을 사용합니다.")
    db = env.get("COPILOT_PRODUCTION_DB", "")
    if db and db == env.get("DATABASE_URL"):
        warnings.append("COPILOT_PRODUCTION_DB와 DATABASE_URL이 같습니다. 운영 전용 DB와 시연 DB의 분리를 확인하세요.")
    sqlite = re.fullmatch(r"sqlite(?:\+\w+)?:///(.+)", db)
    if sqlite:
        file = Path(sqlite[1].split("?")[0])
        if not _storage(str(file.parent), frontend):
            errors.append("COPILOT_PRODUCTION_DB의 SQLite 파일에 별도 저장소의 절대 경로를 사용하세요.")
    if not _internal_build(frontend):
        errors.append("사내 화면 빌드를 확인할 수 없습니다. frontend에서 npm run build:internal 후 dist-internal을 지정하세요.")
    return errors, warnings


def _get(base, endpoint):
    """고정된 두 경로에만 인증 없이 GET을 보낸다. 리디렉션이나 시스템 프록시를 따라가지 않는다."""
    target = urlsplit(base)
    connection = http.client.HTTPSConnection if target.scheme == "https" else http.client.HTTPConnection
    client = connection(target.hostname, target.port, timeout=5)
    try:
        client.request("GET", target.path.rstrip("/") + endpoint)
        response = client.getresponse()
        if response.status == 200:
            body = response.read(65537)
            if len(body) <= 65536:
                data = json.loads(body)
                if isinstance(data, dict):
                    return data
    finally:
        client.close()
    return {}


def online(base, roles, read_only=False, separate_approval=False):
    if not _url(base):
        return ["--api-url에 계정 정보와 쿼리가 없는 사내 API 기본 주소를 지정하세요."]
    errors = []
    for endpoint in ("/health", "/auth/mode"):
        try:
            data = _get(base, endpoint)
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            data = {}
        if endpoint == "/health":
            if data.get("status") != "ok":
                errors.append("/health 응답을 확인할 수 없습니다. API 경로와 서버 기동 상태를 확인하세요.")
        elif data.get("environment") != "production" or data.get("mode") != "erpnext":
            errors.append("/auth/mode에서 사내 로그인 모드를 확인하지 못했습니다. 운영 환경과 프록시 연결을 확인하세요.")
        elif data.get("showcase", False) is not False:
            errors.append("/auth/mode에서 시연 환경을 배제할 수 없습니다. 사내 전용 API 주소와 COPILOT_SHOWCASE를 확인하세요.")
        else:
            expected = {"erp_read_only": read_only, "separate_approval": separate_approval}
            for name, (field, label) in POLICIES.items():
                if data.get(field, False) is not expected[field]:
                    errors.append(f"서버의 {label} 상태가 {name} 설정과 일치하지 않습니다. 실행 환경과 API 주소를 확인하세요.")
            if roles and (not isinstance(data.get("roles"), list) or
                          not all(isinstance(r, str) for r in data["roles"]) or set(data["roles"]) != roles):
                errors.append("서버의 승인 역할과 APPROVER_ROLES가 일치하지 않습니다. 배포한 설정을 확인하세요.")
    return errors


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # 잘못 전달한 인자에 비밀값이 있어도 출력하지 않는다.
        self.exit(2, "실행 인자를 확인하세요. --help에서 사용법을 확인할 수 있습니다.\n")


def main(argv=None):
    parser = Parser(description="사내 배포 준비 점검. 기본은 네트워크에 연결하지 않습니다.", allow_abbrev=False)
    parser.add_argument("--frontend", type=Path, default=ROOT / "frontend/dist-internal", help="사내 빌드 폴더")
    parser.add_argument("--api-url", help="선택한 사내 API의 상태와 로그인 모드만 추가 확인")
    args = parser.parse_args(argv)
    errors, warnings = local(os.environ, args.frontend)
    flags = {name: os.getenv(name, "0") for name in POLICIES}
    if all(v in ("0", "1") for v in flags.values()) and os.getenv("COPILOT_SHOWCASE") != "1":
        for name, (_, label) in POLICIES.items():
            print(f"[로컬 설정] {label} " + ("켜짐" if flags[name] == "1" else "꺼짐"))
        if args.api_url is not None:
            errors.extend(online(args.api_url, _roles(os.getenv("APPROVER_ROLES", "")),
                                 read_only=flags["COPILOT_ERP_READ_ONLY"] == "1",
                                 separate_approval=flags["COPILOT_SEPARATE_APPROVAL"] == "1"))
    for note in warnings:
        print("[확인 권장]", note)
    for problem in errors:
        print("[수정 필요]", problem)
    if not errors:
        print("필수 항목 점검을 통과했습니다." if args.api_url is not None else "오프라인 필수 항목 점검을 통과했습니다.")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
