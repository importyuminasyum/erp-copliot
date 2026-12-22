from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from .engineering import scenarios


class EngineeringTests(TestCase):
    def test_release_at_start(self):
        rows = {lot["number"]: lot for p in scenarios()["products"] for lot in p["lots"]}
        self.assertEqual(len(rows), 6)
        self.assertEqual({k for k,v in rows.items() if v["status"]=="미적용"}, {"LOT-A17", "LOT-B04"})
        self.assertEqual(rows["LOT-B05"]["status"], "확인 필요")
        self.assertEqual(rows["LOT-C31"]["expected"], "ECN-103")
        self.assertEqual(rows["LOT-C32"]["expected"], "ECN-108")
        self.assertEqual(rows["LOT-A17"]["customer"], "새봄전자")
        self.assertIsNone(rows["LOT-B04"]["customer"])

    @override_settings(MODE="erp")
    def test_no_examples_in_internal_mode(self):
        c=APIClient()
        c.force_authenticate(user=get_user_model().objects.create_user("employee"))
        self.assertEqual(c.get("/api/engineering/").status_code,404)
