from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient


@override_settings(MODE="local", NIST_ONLY=True, ROOT_URLCONF="config.shared_urls")
class NistWorkspaceTests(TestCase):
    fixtures = ["nist.json.gz", "processes.json"]

    def setUp(self):
        self.client = APIClient()
        self.client.force_login(get_user_model().objects.create_user("researcher"))

    def test_erp_endpoints_are_not_mounted(self):
        for path in ("home/inbox/", "workcases/flow/", "changes/", "audit/", "handoffs/",
                     "agent/ask/", "products/original/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get("/api/" + path).status_code, 404)

    def test_snapshot_and_exact_links(self):
        data = self.client.get("/api/inspection-flow/").json()
        self.assertEqual([data[k] for k in ("groups","total","failed","flagged","files","events")],
                         [118,4229,154,76,60,1206658])
        self.assertEqual(len(data["parts"]),3)
        for part in data["parts"]:
            for file in part["files"]:
                query = {"source":file["source"],"characteristic_status":"FAIL"}
                page = self.client.get("/api/measurements/",query).json()
                self.assertEqual(page["count"], file["failed"])
                self.assertTrue(all(r["source"]==file["source"] for r in page["results"]))
        self.assertEqual(self.client.get("/api/reviews/").json()["count"],0)

    @patch("workspace.assistant.general",side_effect=AssertionError("no synthetic business answer"))
    def test_chat_uses_only_the_measurements(self, model):
        def chat(text):
            return self.client.post("/api/agent/chat/",{"question":text},format="json").json()
        for text,expected in [("전체 검사","4,229"),("Plate 초도 검사","98건"),
                              ("Box 가공 이벤트","818,423"),("공차 검토","76건"),
                              ("최근 작업 도면","해당 ERP 업무 기록이 없습니다")]:
            self.assertIn(expected,chat(text)["text"])
        help_text = chat("질문기능 설명")["text"]
        self.assertIn("공차 검토", help_text)
        self.assertNotIn("최근 발주서", help_text)
        self.assertNotIn("overview",chat("전체 업무 흐름"))
        self.assertTrue(self.client.get("/api/session/").json()["nist_only"])
