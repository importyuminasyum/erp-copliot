"""ERPNext 첫 설정을 API로 끝낸다 (install.sh가 호출).

1) ERPNext가 뜰 때까지 기다림
2) 기본 관리자 비밀번호로 로그인
3) 설치 마법사(회사·국가·통화)를 API로 완료 — 이미 끝났으면 건너뜀
4) 관리자 비밀번호를 새 값으로 바꾸고 .env의 ERP_PASSWORD에 저장

비밀번호는 화면·로그에 출력하지 않습니다.
"""
import datetime as dt
import getpass
import json
import os
import secrets
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
URL = os.environ.get("ERP_URL", "http://localhost:8080").rstrip("/")
DEFAULT_PW = os.environ.get("ERP_DEFAULT_PASSWORD", "admin")  # frappe_docker pwd.yml 기본값

s = requests.Session()
s.trust_env = False


def wait_ready(timeout=900):
    print(f"[1/4] ERPNext 응답 기다리는 중 ({URL}) — 처음엔 5~10분 걸릴 수 있어요")
    end = time.time() + timeout
    while time.time() < end:
        try:
            if s.get(f"{URL}/api/method/ping", timeout=5).json().get("message") == "pong":
                print("      준비됨")
                return
        except Exception:
            pass
        time.sleep(5)
    sys.exit("ERPNext가 응답하지 않아요. 'docker compose -p erpcopilot logs -f' 로 확인해 주세요.")


def read_env() -> dict:
    if not ENV_FILE.exists():
        ENV_FILE.write_text((ROOT / ".env.example").read_text(encoding="utf-8"), encoding="utf-8")
    out = {}
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def write_env(key: str, value: str):
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.startswith(f"{key}="):
            lines[i] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(ENV_FILE, 0o600)


def login() -> str:
    print("[2/4] 관리자 로그인")
    saved = read_env().get("ERP_PASSWORD")
    for pw in [p for p in (saved, DEFAULT_PW) if p]:
        if s.post(f"{URL}/api/method/login", data={"usr": "Administrator", "pwd": pw}).status_code == 200:
            return pw
    sys.exit("로그인 실패: .env의 ERP_PASSWORD 또는 기본 비밀번호(admin)가 맞지 않아요.")


def setup_wizard(pw: str):
    print("[3/4] 설치 마법사 (ETA Robotics · 한국 · KRW)")
    if s.get(f"{URL}/api/resource/Company").json().get("data"):
        print("      이미 완료됨 — 건너뜀")
        return
    year = dt.date.today().year
    args = {
        "language": "English", "country": "Korea, Republic of", "timezone": "Asia/Seoul", "currency": "KRW",
        "full_name": "ERP Copilot Admin", "email": "admin@eta-robotics.example", "password": pw,
        "company_name": "ETA Robotics", "company_abbr": "ETA", "chart_of_accounts": "Standard",
        "fy_start_date": f"{year}-01-01", "fy_end_date": f"{year}-12-31", "setup_demo": 0,
    }
    for attempt in range(1, 4):  # 사이트 생성 직후엔 실패할 수 있어 몇 번 다시 시도
        r = s.post(f"{URL}/api/method/frappe.desk.page.setup_wizard.setup_wizard.setup_complete",
                   data={"args": json.dumps(args)}, timeout=600)
        if s.get(f"{URL}/api/resource/Company").json().get("data"):
            break
        if attempt == 3:
            sys.exit(f"설치 마법사 실패 ({r.status_code}): {r.text[:300]}")
        print(f"      실패 ({r.status_code}) — 30초 뒤 다시 시도 ({attempt}/3)")
        time.sleep(30)
        s.post(f"{URL}/api/method/login", data={"usr": "Administrator", "pwd": pw})
    print("      완료")


def set_password(current: str):
    print("[4/4] 관리자 비밀번호")
    if current != DEFAULT_PW:
        print("      .env에 저장된 비밀번호 사용 중 — 그대로 둠")
        return
    new = os.environ.get("ERP_NEW_PASSWORD")
    if not new and sys.stdin.isatty():
        new = getpass.getpass("      새 관리자 비밀번호 (Enter = 자동 생성): ")
    new = new or secrets.token_urlsafe(12)
    # 설치 마법사가 세션을 끊으므로 다시 로그인
    s.post(f"{URL}/api/method/login", data={"usr": "Administrator", "pwd": current})
    r = s.put(f"{URL}/api/resource/User/Administrator", json={"new_password": new})
    if r.status_code != 200:
        sys.exit(f"비밀번호 변경 실패 ({r.status_code})")
    write_env("ERP_PASSWORD", new)
    write_env("ERP_URL", URL)
    print("      변경 완료 — .env 의 ERP_PASSWORD 에 저장했어요 (git에 올라가지 않음)")


if __name__ == "__main__":
    wait_ready()
    pw = login()
    setup_wizard(pw)
    set_password(pw)
