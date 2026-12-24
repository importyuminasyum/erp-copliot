"""Local Django entry point. Never load the legacy demo .env or its database."""
import os
import secrets
import sys
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
sys.path.insert(0, str(BASE_DIR.parent / "backend"))
MODE = os.getenv("PORTAL_MODE", "local")
if MODE not in {"local", "showcase", "erp"}:
    raise ImproperlyConfigured("PORTAL_MODE must be local, showcase or erp")
PRODUCT_LINKS = os.getenv("PORTAL_PRODUCT_LINKS", "")
NIST_ONLY = os.getenv("PORTAL_NIST_ONLY") == "1"
if NIST_ONLY and MODE == "erp":
    raise ImproperlyConfigured("Use local or showcase login for the NIST workspace.")
PROFILE = ("nist-" if NIST_ONLY else "") + MODE
if os.getenv("DJANGO_SETTINGS_MODULE") == "config.recording":
    PROFILE = "recording"
STORE = BASE_DIR / ".state" / PROFILE
if MODE == "erp" and os.getenv("PORTAL_DATA_ROOT"):
    root = Path(os.environ["PORTAL_DATA_ROOT"])
    if not root.is_absolute():
        raise ImproperlyConfigured("PORTAL_DATA_ROOT requires an absolute directory")
    STORE = root / PROFILE
STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
# An operator provides a reviewed artifact per profile, outside the static web root.
INSTALLER = STORE / "downloads" / "ERP-Copilot.zip"
# Only the dedicated showcase import creates this activation marker.
NIST_ERP = MODE == "showcase" and not NIST_ONLY and os.getenv(
    "PORTAL_NIST_ERP", "1" if (STORE / "nist-erp-v1").is_file() else "0") == "1"
SECRET_KEY = os.environ.get("PORTAL_SECRET")
if not SECRET_KEY:
    key = STORE / "django.key"
    if not key.exists():
        with os.fdopen(os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            stream.write(secrets.token_urlsafe(54))
    SECRET_KEY = key.read_text().strip()
DEBUG = False
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
ROOT_URLCONF = "config.shared_urls" if NIST_ONLY else "config.urls"
TEST_RUNNER = "config.testing.PortalRunner"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": STORE / "portal.sqlite3",
                         "OPTIONS": {"timeout": 12}}}
INSTALLED_APPS = ["django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
                  "rest_framework", "quality", "workspace"]
MIDDLEWARE = [
    "config.headers.PortalHeaders",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_AUTHENTICATION_CLASSES": ["workspace.session.EmployeeSession"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "workspace.session.errors",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
}
TIME_ZONE = "Asia/Seoul"
LANGUAGE_CODE = "ko-kr"
USE_TZ = True
SESSION_COOKIE_AGE = 8 * 60 * 60
SESSION_COOKIE_NAME = "portal_" + PROFILE
CSRF_COOKIE_NAME = "portal_csrf_" + PROFILE
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "Strict"
SESSION_COOKIE_HTTPONLY = True
DATA_UPLOAD_MAX_MEMORY_SIZE = 1_000_000
DIST = BASE_DIR / "web" / "dist"

# Only the existing per-employee adapter is used. Never fall back to a shared demo admin.
# Quick-login showcase accounts must never be able to write to the ERP.
ERP_WRITE = MODE == "erp" and os.getenv("PORTAL_ERP_WRITE") == "1"
os.environ.update(COPILOT_ENV="production", COPILOT_ERP_READ_ONLY="0" if ERP_WRITE else "1",
                  COPILOT_PRODUCTION_DIR=str(STORE / "adapter"), COPILOT_PRODUCTION_DB="",
                  COPILOT_SHOWCASE="0", LLM_MODE="off")
if MODE == "erp":
    if not os.getenv("PORTAL_ERP_URL", "").startswith("https://") or not os.getenv("PORTAL_TEAMS", "").strip():
        raise ImproperlyConfigured("PORTAL_ERP_URL (https) and PORTAL_TEAMS are required")
    os.environ.update(ERP_URL=os.environ["PORTAL_ERP_URL"], COPILOT_TEAM_ROLES=os.environ["PORTAL_TEAMS"])
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    if os.getenv("PORTAL_HOST"):
        import re
        host = os.environ["PORTAL_HOST"].strip().lower()
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*", host):
            raise ImproperlyConfigured("PORTAL_HOST must be a single hostname")
        ALLOWED_HOSTS = [host]
        SECURE_SSL_REDIRECT = True
        SECURE_HSTS_SECONDS = 3600
elif MODE == "showcase":
    os.environ.update(ERP_URL="http://127.0.0.1:18348",
                      COPILOT_TEAM_ROLES="시연 설계,시연 생산,시연 구매,시연 품질,시연 영업")
else:
    os.environ.update(ERP_URL="http://127.0.0.1:1", COPILOT_TEAM_ROLES="local")

NIST_AI = os.getenv("PORTAL_NIST_AI") == "1"

# A site can publish a minimal progress file without granting permission to read ERP originals.
PROGRESS_DIRECTORY = (BASE_DIR / "workspace" / "showcase_progress.json" if MODE == "showcase" and not NIST_ONLY
                      else os.getenv("PORTAL_PROGRESS_DIRECTORY", "") if MODE == "erp" else "")

# Only the configured quality team can request or approve incoming inspection drafts.
INSPECTION_TEAM = os.getenv("PORTAL_INSPECTION_TEAM", "품질")
