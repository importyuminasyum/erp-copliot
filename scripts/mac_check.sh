#!/bin/bash
# 맥 한 번에 점검: 자동으로 확인할 수 있는 것을 모두 돌리고 결과를 mac_check_result.txt 한 파일로 남긴다.
#   ./scripts/mac_check.sh          # 규칙 + (Ollama가 켜져 있으면) LLM까지
#   ./scripts/mac_check.sh --quick  # LLM 평가는 어려운 세트만 (빨리)
# 결과 파일 내용을 그대로 붙여 넣어 알려 주세요. 비밀번호·키는 파일에 쓰지 않습니다.
# 화면으로 봐야 하는 것(PDF가 화면 안에 보이는지 등)은 docs/mac_check.md 표를 보세요.

cd "$(dirname "$0")/.." || exit 1
OUT="mac_check_result.txt"
PY="backend/.venv/bin/python"
QUICK=0; [ "${1:-}" = "--quick" ] && QUICK=1
: > "$OUT"
log() { echo "$*" | tee -a "$OUT"; }
run() {  # 제목, 명령… → 결과 끝부분과 걸린 시간
  local title="$1"; shift
  log ""; log "## $title"
  local t0=$(date +%s)
  "$@" > /tmp/mac_check_step.log 2>&1; local rc=$?
  tail -n "${TAIL:-12}" /tmp/mac_check_step.log | tee -a "$OUT"
  log "→ 종료 코드 $rc · $(( $(date +%s) - t0 ))초"
}

log "# ERP Copilot 맥 점검 $(date '+%Y-%m-%d %H:%M')"
log "코드 버전: $(git describe --tags --always 2>/dev/null || echo '(git 없음 — zip)') "
log "macOS $(sw_vers -productVersion 2>/dev/null) · $(sysctl -n machdep.cpu.brand_string 2>/dev/null) · 메모리 $(( $(sysctl -n hw.memsize 2>/dev/null || echo 0) / 1073741824 ))GB"
log "Python $($PY --version 2>&1) · Node $(node --version 2>&1) · Docker $(docker --version 2>/dev/null | cut -d, -f1 | cut -d' ' -f3)"

log ""; log "## 1. 연결 상태"
curl -s -m5 ${ERP_CHECK_URL:-http://localhost:8080}/api/method/ping | grep -q pong && log "✓ ERPNext (8080)" || log "✖ ERPNext 응답 없음 — docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml start"
curl -s -m5 http://localhost:8001/health | grep -q ok && BACK=1 || BACK=0
[ $BACK = 1 ] && log "✓ 백엔드 (8001)" || log "– 백엔드 꺼짐 (./scripts/dev.sh 로 켜면 5번 항목도 확인)"
OLL=0
if curl -s -m5 http://localhost:11434/api/version >/dev/null; then
  OLL=1; log "✓ Ollama $(curl -s http://localhost:11434/api/version | sed 's/.*"version":"\([^"]*\)".*/\1/')"
  log "  받은 모델: $(curl -s http://localhost:11434/api/tags | grep -o '"name":"[^"]*"' | cut -d'"' -f4 | tr '\n' ' ')"
else
  log "– Ollama 꺼짐 (./scripts/ollama_16gb.sh 를 다른 창에서 켜면 LLM 항목도 확인)"
fi

[ -x "$PY" ] || { log "✖ $PY 없음 — 먼저 ./scripts/dev.sh 를 한 번 실행해 설치하세요"; exit 1; }
TAIL=3 run "2. 백엔드 테스트" bash -c "cd backend && .venv/bin/python -m pip install -q -r requirements-dev.txt && .venv/bin/python -m pytest -q"

for s in main holdout holdout2 hard; do
  TAIL=3 run "3. 규칙 평가 · $s" env LLM_MODE=off $PY scripts/evaluate.py --set $s
done

if [ $OLL = 1 ]; then
  TAIL=20 run "4-1. LLM 빠른 점검" $PY scripts/check_llm.py
  SETS="hard main"; [ $QUICK = 1 ] && SETS="hard"
  for s in $SETS; do
    TAIL=4 run "4-2. LLM 평가 · $s (규칙과 비교)" env LLM_MODE=on LLM_CACHE=0 $PY scripts/evaluate.py --require-llm --set "$s"
  done
  log ""; log "## 4-3. 메모리 (모델이 올라가 있는 상태)"
  memory_pressure -Q 2>/dev/null | tail -1 | tee -a "$OUT"
  ps -axo rss,comm | grep -i ollama | awk '{s+=$1} END {printf "Ollama 프로세스 메모리 약 %.1fGB\n", s/1048576}' | tee -a "$OUT"
fi

if [ $BACK = 1 ]; then
  log ""; log "## 5. 백엔드로 불합격 예시 1건 (ERP는 바꾸지 않음 — 승인 안 함)"
  t0=$(date +%s)
  curl -s -m 600 -F sample=QC-2412-003_재검사_불합격.pdf -F wait=true http://localhost:8001/agent/runs \
    | $PY -c "import json,sys; r=json.load(sys.stdin); [print(f\"{s['name']} | {s['status']} | {s['detail'][:120]}\") for s in r.get('steps',[])]; print('오류:', r.get('error') or r.get('detail') or '없음')" \
    | tee -a "$OUT"
  log "→ $(( $(date +%s) - t0 ))초 (변경 요청이 하나 생겼어요. 변경 요청 화면에서 거절하거나 그대로 두면 돼요)"
fi

log ""; log "끝. 이 파일 내용을 그대로 붙여 넣어 주세요: $(pwd)/$OUT"
