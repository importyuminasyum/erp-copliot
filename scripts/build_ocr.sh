#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p backend/.venv/bin
swiftc backend/app/agent/recognize.swift -o backend/.venv/bin/copilot-ocr
echo '로컬 문서 인식 준비 완료'
