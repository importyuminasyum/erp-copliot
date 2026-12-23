from io import BytesIO
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook, load_workbook
from pypdf import PdfReader
from rest_framework.test import APIClient
from .table_pdf import local_font
from .session import username
from rest_framework.exceptions import ValidationError
from config.testing import integrated_portal

ROOT = "/api/agent/convert/"


@integrated_portal(MODE="showcase")
class DocumentConversionTests(TestCase):
    def setUp(self):
        self.c = APIClient()
        employee = {"usr":"converter@test.invalid","teams":["품질"]}
        self.c.force_login(get_user_model().objects.create_user(username(employee["usr"])))
        session = self.c.session
        session["erp"] = "test-session"
        session.save()
        resolver = patch("app.auth.resolve", return_value=(object(), employee))
        resolver.start()
        self.addCleanup(resolver.stop)

    def read(self, name, data, **opts):
        return self.c.post(ROOT+"read/", {"file":SimpleUploadedFile(name, data), **opts})

    def export(self, tables, fmt="xlsx"):
        return self.c.post(ROOT+"export/", {"format":fmt, "tables":tables}, format="json")

    def require_font(self):
        try:
            local_font()
        except ValidationError:
            self.skipTest("Set COPILOT_PDF_FONT to test Korean PDF export.")

    def test_showcase_tables_and_text_round_trip(self):
        source = self.c.get(ROOT+"sample/")
        self.assertEqual(source.status_code, 200)
        response = self.read("sample.pdf", source.content)
        self.assertEqual(response.status_code, 200)
        groups = response.json()["tables"]
        self.assertEqual(len(groups), 3)
        self.assertIn("R-2411-07", str(groups[0]))
        self.assertEqual(groups[1]["rows"][1][4:6], ["1.4","불합격"])
        self.assertIn("QC-2412-003", str(groups[2]))
        result = self.export(groups)
        self.assertEqual(result.status_code, 200)
        book = load_workbook(BytesIO(result.content))
        self.assertEqual(book.worksheets[1]["F2"].value, "불합격")
        self.assertEqual(book.worksheets[0]["B1"].value, "QC-2412-003")
        self.assertEqual(book.worksheets[1].freeze_panes, "A2")
        back = self.read("report.xlsx", result.content, sheet="1쪽 표 2").json()
        self.assertEqual(back["tables"], [groups[1]])
        self.assertNotIn("QC-2412-003", str(self.c.get("/api/history/").json()))
        for mode, nist in [("showcase",True),("erp",False),("local",False)]:
            with self.settings(MODE=mode,NIST_ONLY=nist):
                self.assertEqual(self.c.get(ROOT+"sample/").status_code, 404)

    def test_pdf_korean_repeated_headers_and_wide_tables(self):
        self.require_font()
        rows = [["품번","검사 항목","결과","수량","비고","단위","품목","LOT","도면"]]
        rows += [[str(i).zfill(4),"백래시","불합격","0","시험","개","JM-3","L-01","Rev B"] for i in range(40)]
        result = self.export([{"name":"검사 결과","rows":rows}],"pdf")
        self.assertEqual(result.status_code, 200)
        pages = [p.extract_text() for p in PdfReader(BytesIO(result.content)).pages]
        self.assertGreater(len(pages), 3)
        self.assertTrue(all("검사 결과" in p for p in pages))
        self.assertEqual(sum("품번" in p for p in pages), sum("도면" in p for p in pages))
        self.assertEqual("".join(pages).count("백래시"), 40)
        self.assertIn("0039", "".join(pages))
        self.assertIn("Rev B", pages[-1])

    def test_xlsx_visible_values_and_leading_zeroes(self):
        book = Workbook()
        sheet = book.active
        sheet.append(["품번","비공개","LOT"])
        sheet.append([17, "hidden", "00123"])
        sheet["A2"].number_format = "00000"
        sheet.column_dimensions["B"].hidden = True
        sheet.append(["secret","hidden","hidden"])
        sheet.row_dimensions[3].hidden = True
        book.create_sheet("내부").sheet_state = "hidden"
        book.create_sheet("계산")["A1"] = "=1+1"
        raw = BytesIO()
        book.save(raw)
        data = self.read("test.xlsx",raw.getvalue()).json()
        self.assertEqual(data["tables"][0]["rows"], [["품번","LOT"],["00017","00123"]])
        self.assertNotIn("내부", data["sheets"])
        self.assertEqual(self.read("test.xlsx", raw.getvalue(), sheet="계산").status_code,400)
        self.assertEqual(self.read("test.xlsx", raw.getvalue(), sheet="내부").status_code,400)

    def test_empty_sheets_do_not_hide_available_data(self):
        book = Workbook()
        book.active.title = "표지"
        book.active["A1"] = "숨김"
        book.active.row_dimensions[1].hidden = True
        blank = BytesIO()
        book.save(blank)
        self.assertEqual(self.read("blank.xlsx", blank.getvalue()).status_code, 400)
        book.create_sheet("명세")["A1"] = "0017"
        raw = BytesIO()
        book.save(raw)
        data = self.read("parts.xlsx", raw.getvalue()).json()
        self.assertEqual(data["tables"], [{"name":"명세","rows":[["0017"]]}])
        self.assertIn("명세", str(data["notes"]))
        self.assertEqual(self.read("parts.xlsx", raw.getvalue(), sheet="표지").status_code, 400)

    def test_automatic_generic_file_does_not_claim_erp_comparison(self):
        raw = b"part,qty\n003,25\n"
        response = self.c.post("/api/agent/file/", {"file":SimpleUploadedFile("data.csv",raw)}).json()
        self.assertTrue(response["table_preview"])
        self.assertNotIn("counts",response)
        explicit = self.c.post("/api/agent/file/", {"file":SimpleUploadedFile("data.csv",raw),"mode":"compare"})
        self.assertEqual(explicit.status_code,422)

    def test_literal_cells_and_encoding(self):
        table = self.read("values.csv", '품번,메모\n0017,"=1+1"\n'.encode("cp949")).json()["tables"]
        table[0]["rows"][1][0]="0018"
        book = load_workbook(BytesIO(self.export(table).content))
        self.assertEqual(book.active["A2"].value, "0018")
        self.assertEqual(book.active["B2"].data_type, "s")
        self.assertEqual(book.active["B2"].value, "=1+1")
        self.assertEqual(self.read("bad.tsv", b"a\tb\n1").status_code, 400)

    @patch("workspace.conversion.scans.recognize")
    def test_scan_requires_recognized_lines(self, ocr):
        ocr.return_value = {"pages":[{"lines":[{"text":"번호 ABC-123","uncertain":True,"alternatives":["ABC-128"]}]}]}
        data = self.read("scan.png", b"scan").json()
        self.assertTrue(data["ocr"])
        self.assertIn("ABC-123",str(data["tables"]))
        self.assertEqual(data["tables"][0]["review"], [{"index":1,"codes":["ABC-128"]}])
        ocr.return_value = {"pages":[{"lines":[]}]}
        self.assertEqual(self.read("scan.png", b"blank").status_code,400)

    def test_reject_invalid_exports_and_corrupt_files(self):
        for rows in [[], [[1]], [["bad\x01"]], [["a"],["b","c"]], [["x"]]*501, [["s"*4001]]]:
            self.assertEqual(self.export([{"name":"A","rows":rows}]).status_code, 400)
        self.assertEqual(self.read("bad.xlsx",b"x").status_code,400)
        self.assertIn(self.read("bad.pdf",b"invalid").status_code,(400,422))
        self.assertEqual(self.read("report.xls",b"invalid").status_code,400)
