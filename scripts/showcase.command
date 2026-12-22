#!/bin/sh
# 설치되지 않은 폴더에서만 프로젝트 전용 의존성을 준비한다.
set -eu
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
if [ ! -x backend/.venv/bin/python ] || [ ! -d frontend/node_modules ]; then
    if ! command -v python3.12 >/dev/null 2>&1; then
        echo 'Python 3.12와 Node.js 24를 설치하고 Docker Desktop을 켠 뒤 다시 실행하세요.'
        exit 1
    fi
    echo '첫 실행 준비 · 이 폴더에 없는 Python 환경과 화면 의존성만 설치합니다.'
    python3.12 -B scripts/showcase_setup.py --install
fi
exec backend/.venv/bin/python -u scripts/showcase.py run --open
