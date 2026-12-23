"""Discover the portal suite from any working directory and isolate fixture profiles."""
from django.conf import settings
from django.test import override_settings
from django.test.runner import DiscoverRunner


class PortalRunner(DiscoverRunner):
    def build_suite(self, test_labels=None, **kwargs):
        return super().build_suite(test_labels or [str(settings.BASE_DIR)], **kwargs)


def integrated_portal(**settings_overrides):
    """Use the integrated routes with fixtures, independent of the showcase import marker."""
    return override_settings(ROOT_URLCONF="config.urls", NIST_ONLY=False, NIST_ERP=False,
                             **settings_overrides)
