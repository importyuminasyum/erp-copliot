#!/usr/bin/env bash
# 백엔드 + 화면을 Docker 없이 한 번에 켠다 (16GB 맥용, DB는 SQLite 파일).
#   ./scripts/dev.sh        → http://localhost:5173
# Ctrl+C 로 둘 다 끔. ERPNext는 Docker로 따로 떠 있어야 함 (./erp/install.sh).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
[ -f .env ] || { echo "✖ .env 가 없어요. 먼저 ./erp/install.sh 를 실행하세요."; exit 1; }

if [ ! -x backend/.venv/bin/python ]; then
  echo "▶ 백엔드 준비 (처음 한 번)"
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install --quiet --disable-pip-version-check -r backend/requirements.txt
fi
if [ ! -d frontend/node_modules ]; then
  echo "▶ 화면 준비 (처음 한 번)"
  (cd frontend && npm install --no-audit --no-fund)
fi

if curl -s -m 2 http://localhost:11434/api/version >/dev/null; then
  echo "▶ LLM: Ollama 켜져 있음"
else
  echo "▶ LLM: Ollama 꺼짐 → 규칙 기반으로 동작 (켜려면 ./scripts/ollama_16gb.sh)"
fi

echo "▶ 백엔드 http://localhost:8001 · 화면 http://localhost:5173"
(cd backend && COPILOT_DEV=1 .venv/bin/python -m uvicorn app.main:app --port 8001 --reload --reload-dir app) &
BACK=$!
trap 'kill $BACK 2>/dev/null; exit 0' INT TERM EXIT
cd frontend && npm run dev
