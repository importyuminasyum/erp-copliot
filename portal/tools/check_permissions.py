"""Explicit integration check against the installed employee showcase, never the company ERP.

Run with PORTAL_MODE=showcase python manage.py test tools.check_permissions.
All Django writes are isolated in the test database. No ERP document is written.
"""
import os
from unittest import skipUnless

from django.conf import settings
from django.test import Client, TestCase

from app import settings as adapter
from workspace.models import ChangeRequest
from workspace.session import profiles

TEAMS = ("설계", "생산", "구매", "품질", "영업")
# The existing ERP roles, not a policy imposed on production users.
EXPECTED = {
    "design": ("설계", {"설계"}),
    "production": ("생산", {"설계", "생산", "구매", "영업"}),
    "lead": ("생산", {"설계", "생산"}),
    "buy": ("구매", {"설계", "구매"}),
    "quality": ("품질", {"설계", "생산", "구매", "영업"}),
    "manager": ("품질", set(TEAMS)),
    "sales": ("영업", {"설계", "영업"}),
}


@skipUnless(settings.MODE == "showcase", "전용 시연 ERP에서만 실행")
class ShowcasePermissions(TestCase):
    def test_employee_matrix(self):
        self.assertFalse(settings.ERP_WRITE)
        self.assertTrue(adapter.ERP_READ_ONLY)
        self.assertEqual(os.environ["ERP_URL"], "http://127.0.0.1:18348")
        self.assertEqual({p["key"] for p in profiles()}, set(EXPECTED))
        self.shared = {}
        for key, (team, allowed) in EXPECTED.items():
            with self.subTest(employee=key):
                self.check_employee(key, team, allowed)
        self.assertFalse(ChangeRequest.objects.exists())

    def check_employee(self, key, team, allowed):
        client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1:18350",
                        HTTP_ORIGIN="http://127.0.0.1:18350")
        start = client.get("/api/session/").json()
        self.assertEqual(start["mode"], "showcase")
        client.defaults["HTTP_X_CSRFTOKEN"] = start["csrf"]
        login = client.post("/api/session/", {"key": key}, content_type="application/json")
        self.assertEqual(login.status_code, 200)
        client.defaults["HTTP_X_CSRFTOKEN"] = login.json()["csrf"]
        try:
            employee = client.get("/api/session/").json()["user"]
            self.assertEqual(employee["usr"], f"eta-{key}@example.com")
            self.assertEqual(employee["teams"], ["시연 " + team])
            self.assertTrue(employee["erp_read_only"])
            self.assertEqual(employee["can_approve"], key in {"manager", "lead"})
            self.assertEqual(employee["can_audit"], key == "lead")
            inbox = client.get("/api/home/inbox/").json()
            self.assertEqual(inbox["scope"], "personal")
            counts = []
            for area in TEAMS:
                with self.subTest(employee=key, area=area):
                    response = client.get("/api/workcases/documents/", {"team": area})
                    self.assertEqual(response.status_code,200)
                    page = response.json()
                    rows = page["groups"][0]["rows"]
                    numbers = {r["number"] for r in rows}
                    self.assertTrue(numbers)
                    self.assertEqual(numbers,self.shared.setdefault(area,numbers))
                    opened = [r["number"] for r in rows if r["can_open"]]
                    self.assertEqual(opened,page["numbers"])
                    self.assertEqual(bool(opened),area in allowed)
                    counts.append(f"{len(opened)}/{len(rows)}")
                    if not opened:
                        ref = {"team":area,"number":rows[0]["number"]}
                        self.assertIn(client.get("/api/workcases/flow/",ref).status_code,(403,404))
            print(key, *counts)
            for url in ("/api/audit/", "/api/audit/?download=csv"):
                self.assertEqual(client.get(url).status_code, 200 if key == "lead" else 403)
            self.assertFalse(client.get("/api/changes/").json()["writable"])
            self.assertEqual(client.post("/api/changes/propose/", {"preview": "0"}).status_code, 403)
            self.assertEqual(client.post("/api/changes/1/", {}, content_type="application/json").status_code, 403)
        finally:
            self.assertEqual(client.delete("/api/session/").status_code, 204)
            self.assertEqual(client.get("/api/home/inbox/").status_code, 401)
