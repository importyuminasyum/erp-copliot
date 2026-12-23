"""Only record_approval.py supplies the in-memory fixture for this loopback site."""
import os

os.environ.update(PORTAL_MODE="showcase", PORTAL_NIST_ONLY="0", PORTAL_NIST_ERP="0",
                  PORTAL_ERP_WRITE="0", PORTAL_SECRET="", PORTAL_INSPECTION_TEAM="시연 품질")
from .settings import *  # noqa: F403,E402

MODE = "recording"
ROOT_URLCONF = "workspace.recording_urls"
MIDDLEWARE = ["workspace.recording.LoopbackOnly", *MIDDLEWARE]
ALLOWED_HOSTS = ["127.0.0.1"]
ERP_WRITE = True
TAKE = None
os.environ.update(COPILOT_ERP_READ_ONLY="0", COPILOT_TEAM_ROLES="시연 품질",
                  APPROVER_ROLES="Quality Manager")
