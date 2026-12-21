#!/usr/bin/env bash
# ERP Copilot — ERPNext 한 번에 설치
#   사용법:  ./erp/install.sh
#   결과:    http://localhost:8080 에 ERPNext v16 + ETA 로보틱스(가상) 데이터
#   다시 실행해도 안전합니다 (이미 된 단계는 건너뜀).
#
#   SKIP_DOCKER=1   도커 단계 없이 설정·데이터만 (이미 떠 있는 ERPNext에)
#   ERP_URL=...     ERPNext 주소 (기본 http://localhost:8080)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FD_DIR="$ROOT/erp/.frappe_docker"           # .gitignore 대상
FD_COMMIT="5f553cca6b45e22c375e52dd7826e1b8a5252e86"  # frappe/erpnext:v16.63.0 을 쓰는 pwd.yml
export ERP_URL="${ERP_URL:-http://localhost:8080}"

say() { printf '\n\033[1m▶ %s\033[0m\n' "$1"; }
die() { printf '\n\033[31m✖ %s\033[0m\n' "$1" >&2; exit 1; }

if [ "${SKIP_DOCKER:-0}" != "1" ]; then
  say "도커 확인"
  command -v docker >/dev/null || die "Docker Desktop을 먼저 설치해 주세요: https://www.docker.com/products/docker-desktop/"
  docker info >/dev/null 2>&1 || die "Docker가 꺼져 있어요. Docker Desktop을 실행한 뒤 다시 해 주세요."
  docker compose version >/dev/null 2>&1 || die "docker compose 가 없어요. Docker Desktop을 최신으로 업데이트해 주세요."

  say "ERPNext 설치 파일 받기 (frappe_docker, 고정 버전)"
  if [ ! -d "$FD_DIR/.git" ]; then
    git clone --quiet https://github.com/frappe/frappe_docker.git "$FD_DIR"
  fi
  git -C "$FD_DIR" fetch --quiet origin "$FD_COMMIT" 2>/dev/null || true
  git -C "$FD_DIR" checkout --quiet "$FD_COMMIT"

  say "ERPNext 컨테이너 시작 (처음엔 이미지 내려받기로 몇 분 걸려요)"
  docker compose -p erpcopilot -f "$FD_DIR/pwd.yml" up -d

  # 웹서버는 사이트 생성(create-site: bench new-site)보다 먼저 켜진다.
  # 사이트 생성이 끝나기 전에 설정을 시작하면 충돌하므로 끝날 때까지 기다린다.
  say "ERPNext 사이트 만드는 중 (처음엔 5~10분)"
  CS=$(docker compose -p erpcopilot -f "$FD_DIR/pwd.yml" ps -a -q create-site)
  if [ -n "$CS" ]; then
    CODE=$(docker wait "$CS")
    if [ "$CODE" != "0" ]; then
      if docker logs "$CS" 2>&1 | grep -q "already exists"; then
        echo "  사이트가 이미 있어요 — 계속 진행"
      else
        docker logs --tail 30 "$CS"
        die "ERPNext 사이트 만들기 실패 (위 로그 참고)"
      fi
    fi
    echo "  사이트 준비 완료"
  fi
fi

say "파이썬 준비"
PY="$(command -v python3 || true)"; [ -n "$PY" ] || die "python3 가 필요해요."
VENV="$ROOT/erp/.venv"
[ -d "$VENV" ] || "$PY" -m venv "$VENV"
"$VENV/bin/pip" install --quiet --disable-pip-version-check -r "$ROOT/erp/requirements.txt"

say "첫 설정 (설치 마법사 · 관리자 비밀번호)"
"$VENV/bin/python" "$ROOT/erp/setup_site.py"

say "가상 데이터 넣기 (ETA 로보틱스)"
( cd "$ROOT" && "$VENV/bin/python" erp/seed/seed_erpnext.py )

say "ERPNext 안에 ERP Copilot 메뉴 만들기"
( cd "$ROOT" && "$VENV/bin/python" erp/setup_menu.py )

cat <<MSG

✔ 끝났어요.
  ERPNext 관리자 화면 : $ERP_URL   (아이디 Administrator, 비밀번호는 .env 의 ERP_PASSWORD)
  ERP Copilot 메뉴    : ERPNext 왼쪽 'Quality' 메뉴 아래, 또는 $ERP_URL/desk/erp-copilot
  멈추기              : docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml stop
  다시 켜기           : docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml start
  완전히 지우기       : docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml down -v
MSG
