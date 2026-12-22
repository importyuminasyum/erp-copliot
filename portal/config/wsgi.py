"""Internal ERP entry point. The local and showcase launchers use manage.py."""
import os

from django.core.exceptions import ImproperlyConfigured
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
if os.getenv("PORTAL_MODE") != "erp" or not os.getenv("PORTAL_HOST"):
    raise ImproperlyConfigured("Set PORTAL_MODE=erp and PORTAL_HOST for the internal WSGI service.")
application = get_wsgi_application()
