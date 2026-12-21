#!/bin/bash
set -e
cd "$(dirname "$0")"
export HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1
.venv/bin/python erp_intent.py train
