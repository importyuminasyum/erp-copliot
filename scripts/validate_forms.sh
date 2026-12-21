#!/bin/sh
# 가상 성적서만 평가한다. 화면에 게시한 검증 요약은 유지한다.
set -eu
cd "$(dirname "$0")/.."
export LLM_MODE=auto LLM_CACHE=0
export LLM_MODEL=qwen3.5:4b LLM_BASE_URL=http://localhost:11434/v1
EVAL_OUTPUT_DIR=$(mktemp -d /tmp/copilot-eval.XXXXXX)
export EVAL_OUTPUT_DIR
echo "결과 폴더 $EVAL_OUTPUT_DIR"
for group in formats reserve hard holdout2 holdout main audit
do
    LLM_MODE=off backend/.venv/bin/python scripts/evaluate.py --set "$group"
    backend/.venv/bin/python scripts/evaluate.py --set "$group" --require-llm
done
backend/.venv/bin/python scripts/summarize_validation.py "$EVAL_OUTPUT_DIR" --out "$EVAL_OUTPUT_DIR/validation.json"
