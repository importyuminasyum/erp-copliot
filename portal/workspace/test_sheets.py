import json
from io import BytesIO
from functools import lru_cache
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from rest_framework.test import APIClient

from .models import Activity


def upload(name, rows, template=False):
    raw = build(tuple(tuple(r) for r in rows),template)
    return SimpleUploadedFile(name+".xlsx",raw)


@lru_cache(maxsize=12)
def build(rows,template):
    book = Workbook()
    sheet = book.active
    sheet.title = "입력" if template else "목록"
    for row in rows:
        sheet.append(row)
    if template:
        sheet["A3"].font = Font(bold=True)
        sheet.merge_cells("E3:F3")
        sheet.freeze_panes = "A3"
        book.create_sheet("기준")["A1"] = "유지"
    content = BytesIO()
    book.save(content)
    return content.getvalue()


@override_settings(MODE="local")
class SheetTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_login(get_user_model().objects.create_user("tester"))

    def request_sheet(self, action="inspect", source=None, **params):
        template = upload("양식",[["구매 현황"], ["품번","수량","비고","계산","병합"],
                               ["기존",None,None,"=B3*2"]],True)
        data = {"action":action, "template":template, "options":json.dumps(params.pop("options",{})), **params}
        if source is not None:
            data["source"] = upload("원본",source)
        return self.client.post("/api/agent/sheets/",data,format="multipart")

    @patch("workspace.assistant.general")
    def test_mapped_file_preserves_formulas_styles_and_literal_strings(self, model):
        rows = [["공급수량","제품코드"], [0,"  0002 "],[8,"=no"]]
        self.assertEqual(self.request_sheet(source=rows).status_code,400)
        rows[-1][-1] = "  ab  "
        schema = self.request_sheet(source=rows).json()
        self.assertEqual(schema["target"]["header"],2)
        self.assertEqual([c["suggested"] for c in schema["target"]["columns"]],["B","A","","",""])
        options = {"start":3,"mapping":{"A":{"from":"B","clean":"trim"},"B":{"from":"A"},
                   "C":{"from":"manual","value":"=1+1"},"D":{"from":"A"},"E":{"from":"manual","value":"안내"}}}
        result = self.request_sheet("preview",source=rows,options=options).json()
        self.assertEqual((len(result["changes"]),result["protected"],result["conflicts"]),(8,2,1))
        def export(**params):
            return self.request_sheet("export",source=rows,options=options,token=result["token"],**params)
        self.assertEqual(export().status_code,400)
        out = export(overwrite="yes")
        self.assertEqual(out.status_code,200)
        book = load_workbook(BytesIO(out.content))
        sheet = book.active
        self.assertEqual([c.value for c in sheet[3]][:5],["0002",0,"=1+1","=B3*2",None])
        self.assertEqual(sheet["C3"].data_type,"s")
        self.assertEqual(sheet["D3"].data_type,"f")
        self.assertEqual(sheet["A4"].value,"ab")
        self.assertTrue(sheet["A3"].font.bold)
        self.assertEqual(sheet.freeze_panes,"A3")
        self.assertEqual(book["기준"]["A1"].value,"유지")
        self.assertEqual(Activity.objects.get().outcome,"8셀")
        rows[1][0] = 7
        self.assertEqual(export(overwrite="yes").status_code,400)
        model.assert_not_called()

    def test_text_and_manual(self):
        for data, values in [("품번: JM-3\n수량: 0012", ["JM-3","0012"]),
                             ("품번\t수량\nAA\t2\nBB\t3",["AA","2","BB","3"])]:
            options = {"paste":data,"start":3,"mapping":{"A":{"from":"A"},"B":{"from":"B"}}}
            r = self.request_sheet("preview",options=options).json()
            self.assertEqual([x["after"] for x in r["changes"]],values)
        rule = {"start":3, "mapping":{"C":{"from":"manual","value":"검사   완료","clean":"squash"}}}
        result = self.request_sheet("preview",options=rule).json()
        self.assertEqual(result["changes"][0]["after"],"검사 완료")
        rule["mapping"]["C"]["value"] = "다른 값"
        self.assertEqual(self.request_sheet("export",options=rule,token=result["token"]).status_code,400)

    def test_validation_and_ambiguous_source(self):
        schema = self.request_sheet(source=[["제품코드","자재코드"],["A","B"]]).json()
        self.assertFalse(schema["target"]["columns"][0]["suggested"])
        for options in ({"paste":"품번,수량\nABC"}, {"targetHeader":False},{"targetSheet":"없는 시트"}):
            self.assertEqual(self.request_sheet(options=options).status_code,400)
        params = {"mapping":{"B":{"from":"manual","value":"0"}}}
        for start in [0,2,501,None]:
            self.assertEqual(self.request_sheet("preview",options={**params,"start":start}).status_code,400)
        self.client.logout()
        self.assertIn(self.request_sheet().status_code,(401,403))
