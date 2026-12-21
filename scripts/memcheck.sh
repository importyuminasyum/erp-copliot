#!/usr/bin/env bash
# 지금 ERP Copilot이 메모리를 얼마나 쓰는지 본다 (맥).
echo "== Docker (ERPNext 등)"
docker stats --no-stream --format '{{.Name}}\t{{.MemUsage}}' 2>/dev/null | sort || echo "  Docker 꺼짐"
echo
echo "== Ollama (LLM)"
ollama ps 2>/dev/null || echo "  Ollama 꺼짐"
echo
echo "== 백엔드 · 화면"
ps -axo rss,command | grep -E "uvicorn app.main|vite" | grep -v grep | awk '{printf "  %5.0f MB  %s\n", $1/1024, substr($0, index($0,$2), 60)}'
echo
echo "== 맥 전체"
memory_pressure 2>/dev/null | grep -E "System-wide memory free percentage" || vm_stat | head -5
