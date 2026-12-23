import os
from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import Resolver404, resolve
from rest_framework.exceptions import PermissionDenied

from . import recording

TAKE = dict(report={"document":"QC-FILM-TEST","lot":"R-FILM-TEST"}, digest="verified", receipt="PR-TEST")


@override_settings(MODE="recording", ERP_WRITE=True, TAKE=TAKE, ROOT_URLCONF="workspace.recording_urls",
                   ALLOWED_HOSTS=["127.0.0.1"])
class RecordingBoundaryTests(SimpleTestCase):
    def setUp(self):
        env = patch.dict(os.environ, ERP_URL=recording.ERP)
        env.start()
        self.addCleanup(env.stop)
        self.request = RequestFactory().post("/api/session/", HTTP_HOST=recording.ADDRESS,
                                            HTTP_ORIGIN="http://"+recording.ADDRESS)
        self.request.employee = dict(usr=recording.AUTHOR, teams=["시연 품질"])
        self.request.erp = SimpleNamespace(url=recording.ERP)

    def test_recording_has_only_recording_routes(self):
        resolve("/api/inspection-drafts/prepare/")
        for path in ("/api/changes/propose/", "/api/agent/chat/", "/api/changes/1/", "/api/audit/"):
            with self.assertRaises(Resolver404):
                resolve(path)
        with self.settings(ROOT_URLCONF="config.urls"):
            with self.assertRaises(Resolver404):
                resolve("/api/recording/")

    def test_local_origin_and_launcher_required(self):
        guard = recording.LoopbackOnly(lambda request: "ok")
        self.assertEqual(guard(self.request), "ok")
        with self.settings(TAKE=None):
            self.assertEqual(guard(self.request).status_code, 403)
        for key, value in (("REMOTE_ADDR","192.0.2.1"), ("HTTP_ORIGIN","http://127.0.0.1:18350"),
                           ("HTTP_HOST","127.0.0.1:18350")):
            headers = {"HTTP_HOST":recording.ADDRESS, "HTTP_ORIGIN":"http://"+recording.ADDRESS}
            headers[key] = value
            other = RequestFactory().post("/api/session/", **headers)
            self.assertEqual(guard(other).status_code, 403)

    def test_only_generated_source_and_assigned_actor(self):
        recording.check_source(self.request, TAKE["report"], TAKE["digest"])
        with self.assertRaises(PermissionDenied):
            recording.check_source(self.request, TAKE["report"], "different")
        row = SimpleNamespace(fingerprint="verified", receipt="PR-TEST",
                              report=dict(**TAKE["report"], size=1, receipt="PR-TEST"))
        with self.assertRaises(PermissionDenied):
            recording.check_target(self.request, row)
        self.request.employee["usr"] = recording.MANAGER
        recording.check_target(self.request, row)
        with self.assertRaises(PermissionDenied):
            recording.check_source(self.request, TAKE["report"], TAKE["digest"])
        row.receipt = "OTHER"
        with self.assertRaises(PermissionDenied):
            recording.check_target(self.request, row)
        self.request.erp.url = "https://erp.example.invalid"
        self.assertFalse(recording.participant(self.request))
