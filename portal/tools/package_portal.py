"""Build the standalone P1 source bundle from tracked files in a clean checkout."""
import argparse
from pathlib import Path
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[2]
CORE = {"__init__", "auth", "changes", "db", "erp", "flow_progress", "home", "home_assignments",
        "home_pending", "quality", "settings", "trace"}
AGENT = {"__init__", "scans", "guidance", "approval_rules", "department", "flow_focus", "business_document", "compare", "document", "extract", "inbox_chat",
         "judge", "layout", "llm", "measurement", "purchase", "recommend", "rules", "workcase_chat"}


def include(path):
    name = path.as_posix()
    if name in {"backend/app/agent/recognize.swift", "backend/app/agent/handbook.md",".gitignore", "frontend/src/mock/semiconductor.json", "frontend/showcase-profiles.json", "frontend/src/traceLayout.ts",
                "frontend/src/progressModel.ts", "frontend/src/types.ts", "frontend/src/spaceModel.ts",
                "frontend/src/spaceProjection.ts", "frontend/src/spaceWires.ts", "frontend/src/spaceLabels.ts"}:
        return True
    if name.startswith("portal/"):
        return not name.endswith("/package_portal.py") and not any(
            segment in {".env", ".state", ".venv", "node_modules", "dist", "__pycache__"} for segment in path.parts
        )
    if name.startswith("backend/samples/") or name.startswith("eval/"):
        return name.endswith((".pdf", "/answers.json"))
    if path.suffix != ".py":
        return False
    folder = path.parent.as_posix()
    return (folder == "backend/app" and path.stem in CORE or
            folder == "backend/app/agent" and path.stem in AGENT or folder == "backend/app/flow")


def package(output):
    listing = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf8")
    with ZipFile(output, "x", compression=ZIP_DEFLATED) as archive:
        for name in listing.split("\0"):
            if name and include(Path(name)):
                archive.write(ROOT / name, "ERP-Copilot/" + name)
        archive.writestr("ERP-Copilot/README.md", "# ERP Copilot · P1\n\n[설치와 실행 안내](portal/README.md)\n")
    with ZipFile(output) as archive:
        assert archive.testzip() is None
        print(output, len(archive.namelist()), "files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    package(parser.parse_args().output)
