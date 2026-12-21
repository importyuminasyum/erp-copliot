#!/usr/bin/env bash
# 메모리 16GB 맥에서 Ollama를 아껴 쓰는 설정으로 켠다.
#   ./scripts/ollama_16gb.sh            (기본 모델 qwen3.5:4b)
#   MODEL=qwen3.5:9b ./scripts/ollama_16gb.sh
# 메뉴바에 Ollama 앱이 떠 있으면 먼저 종료하세요 (앱은 이 설정을 안 읽음).
set -euo pipefail
MODEL="${MODEL:-qwen3.5:4b}"
command -v ollama >/dev/null || { echo "✖ Ollama가 없어요: https://ollama.com/download"; exit 1; }

export OLLAMA_CONTEXT_LENGTH=8192     # 성적서 한 장이면 충분. 길수록 메모리를 미리 잡음
export OLLAMA_NUM_PARALLEL=1          # 동시에 하나만
export OLLAMA_MAX_LOADED_MODELS=1     # 모델 하나만 메모리에
export OLLAMA_FLASH_ATTENTION=1
export OLLAMA_KV_CACHE_TYPE=q8_0      # 대화 기억 공간을 절반 크기로
export OLLAMA_KEEP_ALIVE="${KEEP_ALIVE:-2m}"  # 2분 안 쓰면 메모리에서 내림. 시연 날: KEEP_ALIVE=60m ./scripts/ollama_16gb.sh

ollama serve &
SERVE=$!
trap 'kill $SERVE 2>/dev/null' INT TERM EXIT
sleep 2
if ! ollama show "$MODEL" >/dev/null 2>&1; then
  ollama pull "$MODEL"
fi
echo "✔ Ollama 켜짐 ($MODEL). 이 창은 열어 두세요. 끌 때 Ctrl+C"
wait $SERVE
