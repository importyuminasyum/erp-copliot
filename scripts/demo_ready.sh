#!/bin/bash
# 시연 직전 점검. 두 번 쓴다.
#
#   ./scripts/demo_ready.sh reset   ① 백엔드를 끈 상태에서: LOT 되돌리기 + 지난 기록을 보관 폴더로 옮기기
#   ./scripts/dev.sh                ② (다른 창) 백엔드 + 화면 켜기
#   ./scripts/demo_ready.sh         ③ 전부 켜진 상태에서: 점검 + 모델 미리 올리기
#
# 지우는 파일은 없다. 지난 변경 요청·감사 기록은 backend/data/archive/<시각>/ 으로 옮긴다.
# LLM 캐시(backend/data/llm_cache)는 그대로 둔다.

cd "$(dirname "$0")/.." || exit 1
ERP="${ERP_URL:-http://localhost:8080}"
API="${COPILOT_URL:-http://localhost:8001}"
WEB="${WEB_URL:-http://localhost:5173}"
OLL="${OLLAMA_URL:-http://localhost:11434}"
MODEL="${LLM_MODEL:-$(grep -E '^LLM_MODEL=' .env 2>/dev/null | cut -d= -f2-)}"; MODEL="${MODEL:-qwen3.5:4b}"
ERPPY="erp/.venv/bin/python"; [ -x "$ERPPY" ] || ERPPY="python3"
LOT="R-2411-07"
BAD=0
ok()   { echo "  ✓ $*"; }
no()   { echo "  ✖ $*"; BAD=$((BAD+1)); }
warn() { echo "  △ $*"; }
get()  { curl -s -m "${2:-5}" --noproxy '*' "$1"; }

if [ "${1:-}" = "reset" ]; then
  echo "■ 시연 초기화"
  if get "$API/health" 2 | grep -q ok; then
    no "백엔드가 켜져 있어요. dev.sh 창에서 Ctrl+C 로 끈 뒤 다시 실행하세요 (켜진 채로 기록 파일을 옮기면 안 됨)."
    exit 1
  fi
  get "$ERP/api/method/ping" | grep -q pong || { no "ERPNext 응답 없음 ($ERP). docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml start"; exit 1; }
  $ERPPY erp/seed/reset_demo.py && ok "LOT $LOT 사용 가능으로" || no "LOT 되돌리기 실패 (.env의 ERP_PASSWORD 확인)"
  TS="$(date +%Y%m%d-%H%M%S)"; MOVED=""
  for f in copilot.db agent_checkpoints.db agent_checkpoints.db-wal agent_checkpoints.db-shm uploads; do
    if [ -e "backend/data/$f" ]; then
      mkdir -p "backend/data/archive/$TS" && mv "backend/data/$f" "backend/data/archive/$TS/" && MOVED="$MOVED $f"
    fi
  done
  [ -n "$MOVED" ] && ok "지난 기록을 backend/data/archive/$TS/ 로 옮김:$MOVED" || ok "옮길 지난 기록 없음"
  [ -d backend/data/llm_cache ] && ok "LLM 캐시는 그대로 둠 ($(ls backend/data/llm_cache | wc -l | tr -d ' ')건)"
  echo; echo "다음: 다른 창에서 ./scripts/dev.sh → 켜지면 ./scripts/demo_ready.sh"
  exit $BAD
fi

echo "■ 1. 켜져 있나"
get "$ERP/api/method/ping" | grep -q pong && ok "ERPNext ($ERP)" || no "ERPNext 응답 없음 → docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml start"
get "$API/health" | grep -q ok && ok "백엔드 ($API)" || no "백엔드 꺼짐 → ./scripts/dev.sh"
[ "$(curl -s -m5 --noproxy '*' -o /dev/null -w '%{http_code}' "$WEB/")" = "200" ] && ok "화면 ($WEB)" || no "화면 꺼짐 → ./scripts/dev.sh"

echo "■ 2. AI 엔진"
ST="$(get "$API/agent/status")"
if echo "$ST" | grep -q '"llm": *true\|"llm":true'; then
  ok "LLM 켜짐: $(echo "$ST" | sed -n 's/.*"model": *"\([^"]*\)".*/\1/p')"
  # 모델을 미리 메모리에 올려 두고 60분 유지 (첫 실행이 느려지지 않게)
  if curl -s -m 300 --noproxy '*' "$OLL/api/generate" -d "{\"model\":\"$MODEL\",\"prompt\":\"\",\"keep_alive\":\"60m\"}" | grep -q '"done": *true\|"done":true'; then
    ok "모델 $MODEL 미리 올림 (60분 유지)"
  else
    no "모델 $MODEL 을 올리지 못함 → ollama pull $MODEL"
  fi
else
  warn "LLM 꺼짐 → 규칙 기반으로 시연 (화면 배지 'LLM 꺼짐 · 규칙 기반'). LLM으로 하려면 ./scripts/ollama_16gb.sh 후 dev.sh 다시"
fi

echo "■ 3. 시연 데이터"
B="$(get "$API/batches/$LOT")"
if echo "$B" | grep -q '"disabled": *false\|"disabled":false'; then ok "LOT $LOT 사용 가능 (승인 전 상태)"
elif echo "$B" | grep -q '"disabled": *true\|"disabled":true'; then no "LOT $LOT 가 이미 사용 중지 → 백엔드 끄고 ./scripts/demo_ready.sh reset"
else no "LOT $LOT 조회 실패"; fi
P="$(get "$API/change-requests" | grep -o '"status": *"대기"' | wc -l | tr -d ' ')"
[ "${P:-0}" = "0" ] && ok "승인 대기 변경 요청 없음" || warn "승인 대기 ${P}건이 남아 있어요 (대시보드에 보임) → 깨끗하게 하려면 reset"
A="$(get "$API/auth/mode" | sed -n 's/.*"mode": *"\([^"]*\)".*/\1/p')"
[ "$A" = "erpnext" ] && warn "승인자 로그인 켜짐 — 승인 권한 있는 ERPNext 계정을 준비해 두세요" || ok "승인: 이름만 입력 (로그인 꺼짐)"

echo "■ 4. 비상용 시연 재생"
R="frontend/src/mock/demo_replay.json"
if [ -f "$R" ]; then
  AT="$(sed -n 's/.*"recorded_at": *"\([^"]*\)".*/\1/p' "$R" | head -1)"
  if grep -q '"llm": *true' "$R"; then ok "녹화 있음 ($AT, LLM으로 녹화)"
  else warn "녹화 있음 ($AT) — LLM 꺼진 상태로 녹화됨. LLM으로 시연할 거면 scripts/record_demo.py 로 다시 녹화"; fi
else no "녹화 없음 → scripts/record_demo.py"; fi

echo "■ 5. 맥 상태"
if command -v memory_pressure >/dev/null; then
  FREE="$(memory_pressure -Q 2>/dev/null | grep -o '[0-9]*%' | tail -1)"
  [ -n "$FREE" ] && { [ "${FREE%\%}" -ge 25 ] && ok "남은 메모리 $FREE" || warn "남은 메모리 $FREE — 브라우저 탭·다른 앱을 닫으세요"; }
fi
command -v pmset >/dev/null && { pmset -g batt | grep -q 'AC Power' && ok "전원 연결됨" || warn "배터리로 동작 중 — 전원 연결 권장"; }

echo
if [ $BAD = 0 ]; then echo "✔ 시연 준비 완료. 탭: $WEB , $ERP (로그인해 두기)"
else echo "✖ 고칠 것 ${BAD}개 (위의 ✖). 그래도 안 되면 화면 왼쪽 아래 '시연 재생'을 켜세요."; fi
exit $BAD
