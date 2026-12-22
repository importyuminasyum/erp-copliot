from copy import deepcopy

from django.test import SimpleTestCase, override_settings

from . import release_demo as demo


class ReleaseDemoTests(SimpleTestCase):
    def setUp(self):
        self.file = {"file_name":demo.SCENARIO["file"],"attached_to_doctype":"Item","attached_to_name":"JM-3"}

    @override_settings(MODE="showcase", NIST_ONLY=False)
    def test_exact_item_file_and_ecn_only(self):
        data = demo.for_file("JM-3", self.file, "ECN-2611-004")
        self.assertTrue(data["released"])
        self.assertEqual(data["latest"], "Rev B")
        self.assertEqual(data["counts"], {"적용":2,"미적용":1,"확인 필요":0})
        self.assertNotIn("JM3-2429", str(data))
        self.assertEqual(data["pending"][0]["revision"], "Rev C")
        self.assertIsNone(demo.for_file("JM-3", self.file, "ECN-2612-007"))
        self.assertIsNone(demo.for_file("JM-3", dict(self.file, attached_to_name="AX-5"), "ECN-2611-004"))
        self.assertIsNone(demo.for_file("JM-3", dict(self.file, file_name="other.pdf"), "ECN-2611-004"))
        for mode, nist in [("erp",False),("local",False),("showcase",True)]:
            with self.settings(MODE=mode,NIST_ONLY=nist):
                self.assertIsNone(demo.for_file("JM-3", self.file, "ECN-2611-004"))

    def test_ecr_requires_same_item_change_and_request_before_approval(self):
        scenario = deepcopy(demo.SCENARIO)
        self.assertEqual(demo.evaluate(scenario)["ecr"]["number"], "ECR-SIM-JM3-001")
        for change in [{"item":"JM-30"}, {"ecn":"ECN-2612-007"}, {"requested_at":"2026-11-11 00:00"}]:
            bad = deepcopy(scenario)
            bad["ecr"].update(change)
            self.assertIsNone(demo.evaluate(bad)["ecr"])

    def test_effective_only_from_mail_time(self):
        scenario = deepcopy(demo.SCENARIO)
        scenario["runs"][0].update(started_at="2026-11-10 13:59", applied="ECN-SIM-A")
        scenario["runs"][1].update(started_at="2026-11-10 14:00", applied="ECN-SIM-A")
        rows = demo.evaluate(scenario)["runs"]
        self.assertEqual([r["expected_revision"] for r in rows], ["Rev A","Rev B","Rev B"])
        self.assertEqual([r["status"] for r in rows], ["적용","미적용","적용"])
        scenario["changes"][1]["sent_at"] = "2026-11-10 08:00"
        self.assertFalse(demo.evaluate(scenario)["released"])
        self.assertEqual(demo.evaluate(scenario)["runs"][0]["status"], "확인 필요")
        scenario["changes"][1]["sent_at"] = None
        self.assertEqual(demo.evaluate(scenario)["latest"], "Rev A")

    def test_product_requires_full_readable_link(self):
        path = {"tracking":"JM-3","parts":["JM3-2429-2","JM3-2429-3","JM3-2429-4"],"serial":"RA-X"}
        for paths in [[], [dict(path,parts=["JM3-2429-2"])], [path,path], [dict(path,tracking="JM-30")]]:
            self.assertNotIn("output", demo.evaluate(demo.SCENARIO, paths)["runs"][1])
        self.assertEqual(demo.evaluate(demo.SCENARIO, [path])["runs"][1]["output"], "RA-X")

    def test_impact_links_only_consumed_parts_and_verified_serial_shipments(self):
        from .drawing_impact import trace
        path = {"entry":"STE", "parts":["JM3-2429-2"],"tracking":"JM-3", "product":"RA-6",
                "serial":"unit1", "delivery":{"customer":"테스트 고객","number":"DN1"}}
        rows = trace("SIM-JM-02", [path, dict(path, parts=["JM3-2429-20"]), dict(path, tracking="JM-30"),
                                   dict(path, entry="STE2", serial="unit2", delivery=None)])
        self.assertEqual([r["serial"] for r in rows], ["unit1","unit2"])
        self.assertEqual(rows[0]["delivery"]["customer"],"테스트 고객")
        self.assertIsNone(rows[1]["delivery"])
        self.assertIsNone(trace("SIM-JM-02", [dict(path, serial="")])[0]["delivery"])
