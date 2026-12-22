from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from .models import InspectionMeasurement as Record, InspectionGroup as Group


@override_settings(MODE="local")
class QualityTest(TestCase):
    fixtures = ["nist.json.gz", "sample_reviews"]

    @classmethod
    def setUpTestData(cls):
        cls.a = get_user_model().objects.create_user("A")
        cls.b = get_user_model().objects.create_user("B")

    def setUp(self):
        self.client = APIClient()
        self.client.force_login(self.a)

    def test_import_is_repeatable(self):
        call_command("load_nist")
        self.assertEqual(self.client.get("/api/summary/").json(), dict(
            groups=118, sources=6, total=4229, failed=154, flagged=76, open=1, reviewed=0))
        self.assertEqual(Record.objects.values("measurement_key").distinct().count(), 4229)
        self.assertEqual(Group.objects.get(inspection_group_id="117", source_file__contains="Cover").inspection_status, "PASS")

    def test_source_and_status(self):
        data = self.client.get("/api/measurements/", {"q": "117 Plate Cone Angle 3"}).json()
        row = next(m for m in data["results"] if m["id"] == 5)
        self.assertIn("0.047", row["reason"])
        self.assertEqual(row["group_status"], "FAIL")
        flagged = self.client.get("/api/measurements/?flagged=1&part=Box&characteristic_status=PASS").json()
        self.assertEqual(flagged["count"], 76)
        self.assertIn("다시 검토", flagged["results"][0]["reason"])
        self.assertEqual(self.client.post("/api/measurements/", {}).status_code, 405)

    def test_personal_recommendation(self):
        def ids():
            rows = self.client.get("/api/measurements/5/").json()["recommendations"]
            self.assertEqual(len(rows), 3)
            self.assertGreaterEqual(rows[0]["score"], rows[-1]["score"])
            return [r["id"] for r in rows]
        initial = ids()
        self.assertNotIn(5, initial)
        path = f"/api/measurements/{initial[0]}/reviewed/"
        self.assertEqual(self.client.put(path).status_code, 201)
        self.assertEqual(self.client.put(path).status_code, 200)
        self.assertNotIn(initial[0], ids())
        self.client.force_login(self.b)
        self.assertEqual(ids(), initial)
        self.client.force_login(self.a)
        self.assertEqual(self.client.delete(path).status_code, 204)
        self.assertEqual(ids(), initial)

    def test_discussion_and_author_rights(self):
        post = self.client.post("/api/reviews/", {"measurement": 5, "title": "품질 검토", "body": "표기 확인", "byline": "x"}, format="json")
        self.assertEqual(post.status_code, 201)
        self.assertEqual(post.json()["byline"], "A")
        url = f"/api/reviews/{post.json()['id']}/"
        self.client.force_login(self.b)
        self.assertEqual(self.client.patch(url, {"resolved": True}, format="json").status_code, 403)
        self.assertEqual(self.client.post(url+"comments/", {"body":"답글", "parent":1}, format="json").status_code, 400)
        reply = self.client.post(url+"comments/", {"body":"검토 요청"}, format="json")
        self.assertEqual(reply.status_code, 201)
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(url+"comments/", {"body":"완료", "parent":reply.json()["id"]}, format="json").status_code, 201)
        self.assertTrue(self.client.patch(url, {"resolved":True}, format="json").json()["resolved"])
        self.assertEqual(len(self.client.get(url).json()["comments"]), 2)

    def test_reject_anonymous_and_missing_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        for path in ["summary/", "measurements/", "reviews/", "measurements/5/"]:
            self.assertEqual(client.get("/api/"+path).status_code, 401)
        self.assertEqual(client.post("/api/session/", {}, format="json").status_code, 403)
        client.force_login(self.a)
        self.assertEqual(client.put("/api/measurements/5/reviewed/").status_code, 403)

    def test_independent_process_files(self):
        call_command("load_nist")
        data = self.client.get("/api/processes/").json()
        self.assertEqual(len(data["files"]), 60)
        self.assertEqual(data["events"], 1206658)
        self.assertTrue(all(row["inspection_join_state"] == "UNVERIFIED" for row in data["files"]))

    @override_settings(NIST_AI=True)
    def test_model_only_selects_intent(self):
        import httpx
        from unittest.mock import patch
        url = "/api/measurements/5/ask/"
        with patch("quality.questions.httpx.Client.post", side_effect=httpx.ConnectError("offline")):
            result = self.client.post(url, {"question":"판정 기준"}, format="json").json()
            self.assertIn("0.047", result["text"])
            self.assertEqual(result["method"], "규칙 분류")
        with patch("quality.questions.httpx.Client.post") as post:
            post.return_value.raise_for_status.return_value.json.return_value = {
                "message":{"content":'group'}}
            result = self.client.post(url, {"question":"전체 그룹"}, format="json").json()
            self.assertEqual(result["method"], "로컬 모델 분류")
            self.assertIn("38건", result["text"])
            self.assertNotIn("9999", result["text"])
        self.assertEqual(self.client.post(url, {"question":""}, format="json").status_code, 400)
