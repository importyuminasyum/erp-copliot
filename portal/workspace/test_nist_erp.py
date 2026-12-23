"""Integration contract for the showcase ERP snapshot and the shared projection."""
from copy import deepcopy
from types import SimpleNamespace

from django.test import TestCase, override_settings

from app.erp import ERPPermissionError
from quality.models import InspectionMeasurement
from . import nist_case, nist_erp, nist_schema as ns
from .nist_export import payload


class EmployeeERP:
    def __init__(self, docs):
        self.tables = {ns.GROUP: [], ns.PROCESS: [], ns.READING: []}
        for doc in deepcopy(docs):
            doc["name"] = doc["record_code"]
            if doc["doctype"] == ns.CASE:
                self.case = doc
                doc["modified"] = "2026-12-23 11:00:00"
                continue
            self.tables[doc["doctype"]].append(doc)
            for line in doc.pop("readings", []):
                line.update(name=str(line["row_id"]), parent=doc["name"],
                            parenttype=ns.GROUP, parentfield="readings")
                self.tables[ns.READING].append(line)

    def get_list(self, kind, *, fields, parent, start, limit, filters):
        if kind == ns.READING and parent != ns.GROUP:
            raise ERPPermissionError()
        rows = self.tables[kind][start:start + min(233, limit)]
        return [{f: row[f] for f in fields} for row in rows]

    def get_doc(self, kind, key):
        if kind != ns.CASE or key != self.case["name"]:
            raise ERPPermissionError()
        return self.case


@override_settings(MODE="showcase", NIST_ONLY=False, NIST_ERP=True)
class ERPProjectionTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.export = payload()

    def setUp(self):
        self.erp = EmployeeERP(self.export["docs"])
        self.request = SimpleNamespace(erp=self.erp)

    def test_shared_employee_data(self):
        self.assertEqual(len(self.export["items"]), 4)
        self.assertTrue(all(not i["is_stock_item"] for i in self.export["items"]))
        customer = "검증 고객(가상)"
        self.erp.case["customer_title"] = self.erp.case["steps"][-1]["step_title"] = customer
        product = nist_case.history(nist_case.CODE, self.request)
        self.assertEqual(product["provider"], "ERPNext")
        self.assertEqual(len(product["documents"]), 195)
        self.assertEqual(sum(d["origin"] == "simulated" for d in product["documents"]), 17)
        stats = product["chain"]["stats"]
        for key, total in dict(measurements=4229, failed=154, files=60, events=1206658).items():
            self.assertEqual(sum(s[key] for s in stats), total)
        answer = nist_case.answer("SIM-CASE-01 제품 이력", self.request)
        for term in (customer, "4,229건", "FAIL 154건", "[가상]", "[NIST 실측]"):
            self.assertIn(term, answer)
        row = InspectionMeasurement.objects.filter(characteristic_status="FAIL").first()
        path = nist_case.failure_path(row, self.request)
        self.assertEqual(path["erp_group"], f"NIST-QIF-{row.group_id:04}")
        self.assertEqual(path["nodes"][-1]["title"], customer)

    def test_no_fixture_fallback(self):
        rows = self.erp.tables[ns.READING]
        rows[0]["measured_value"] = "edited"
        with self.assertRaises(nist_erp.Unavailable):
            nist_case.answer("SIM-CASE-01", self.request)
        rows.pop()
        with self.assertRaises(nist_erp.Unavailable):
            nist_case.history(nist_case.CODE, self.request)

    def test_require_unbroken_path(self):
        self.erp.case["steps"][-1]["links_json"] = '{"parents": [], "refs": []}'
        with self.assertRaises(nist_erp.Unavailable):
            nist_case.history(nist_case.CODE, self.request)

    def test_recheck_employee_permission(self):
        nist_erp.snapshot(self.request)
        def denied(*args, **kwargs):
            raise ERPPermissionError()
        self.erp.get_list = denied
        with self.assertRaises(ERPPermissionError):
            nist_case.answer("SIM-CASE-01", SimpleNamespace(erp=self.erp))
