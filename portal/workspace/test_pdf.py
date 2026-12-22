import json
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient


@override_settings(MODE="local")
class Regression(TestCase):
    def test_all_seven_pdf_sets(self):
        root = settings.BASE_DIR.parent / "eval"
        client = APIClient()
        client.force_login(get_user_model().objects.create_user("inspector"))
        count = 0
        for folder in ["", "holdout", "holdout2", "formats", "hard", "reserve", "audit"]:
            directory = root / folder
            for expected in json.loads((directory / "answers.json").read_text(encoding="utf8")):
                with self.subTest(folder=folder, case=expected["case"]):
                    with (directory / "reports" / expected["file"]).open("rb") as stream:
                        response = client.post("/api/agent/pdf/", {"file":stream})
                    self.assertEqual(response.status_code, 200)
                    value = response.json()
                    self.assertEqual(value["judgment"]["verdict"], expected["expected_verdict"])
                    for key in ("doc_no", "lot_no"):
                        self.assertEqual(value["fields"].get(key) or "", expected.get(key) or "")
                    count += 1
        self.assertEqual(count, 68)
