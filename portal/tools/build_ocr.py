"""Compile the local macOS Vision helper into the isolated portal state."""
from pathlib import Path
import subprocess
import sys

if sys.platform != "darwin":
    raise SystemExit("Apple Vision 인식기는 macOS에서만 빌드할 수 있습니다.")
base = Path(__file__).resolve().parents[1]
source = base.parent / "backend/app/agent/recognize.swift"
output = base / ".state" / "copilot-ocr"
output.parent.mkdir(mode=0o700, exist_ok=True)
subprocess.run(["swiftc", "-O", "-DPORTAL_OCR", str(source), "-o", str(output)], check=True)
print("Vision OCR 준비 완료")
