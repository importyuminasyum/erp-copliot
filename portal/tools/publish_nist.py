"""Publish the fixed NIST snapshot to the local ERPNext showcase, never to another site."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CONTAINER = "erp-copilot-showcase-backend-1"
sys.path.insert(0, str(ROOT))
os.environ.update(DJANGO_SETTINGS_MODULE="config.settings", PORTAL_MODE="showcase",
                  PORTAL_NIST_ONLY="0", PORTAL_ERP_WRITE="0", PORTAL_NIST_ERP="0")
import django
django.setup()
from django.conf import settings
from workspace import nist_schema as ns
from workspace.nist_export import payload

if __name__=="__main__":
    sys.path.insert(0, str(ROOT.parent / "scripts"))
    from showcase import environment, local_docker, PROJECT

    local_docker()
    env = environment()
    project = subprocess.check_output(
        ["docker", "inspect", "-f", '{{index .Config.Labels "com.docker.compose.project"}}', CONTAINER],
        env=env, text=True,
    )
    if project.strip() != PROJECT:
        raise SystemExit("Only the dedicated ERPNext showcase is supported")
    data=payload()
    if sys.argv[1:]==["--apply"]:
        script=(ROOT/"tools"/"publish_nist_bench.py").read_text(encoding="utf-8")
        subprocess.run(["docker","exec","-i",CONTAINER,"env/bin/python","-c",script],
                       input=json.dumps(data,ensure_ascii=False).encode(), env=env, check=True)
        (settings.STORE/"nist-erp-v1").write_text(ns.VERSION)
    else:
        print("Preview only. Run with --apply to register:",data["counts"])
