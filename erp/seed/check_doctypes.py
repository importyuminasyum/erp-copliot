"""(읽기만) 업무 흐름에 쓰는 서류 종류가 이 ERPNext에 있는지, 필수 칸이 무엇인지 확인한다.

    erp/.venv/bin/python erp/seed/check_doctypes.py

ERPNext 데이터는 바꾸지 않는다. seed_erpnext.py --docs 를 돌리기 전에 실행.
"""
import os
import sys

import requests

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

ERP_URL = os.environ.get("ERP_URL", "http://localhost:8080").rstrip("/")
ERP_PASSWORD = os.environ.get("ERP_PASSWORD") or sys.exit("ERP_PASSWORD 환경 변수를 설정하세요 (.env)")

DOCTYPES = ["Material Request", "Purchase Order", "Purchase Receipt", "Quality Inspection", "Quality Inspection Template",
            "File", "Non Conformance", "Quality Procedure", "Quality Action", "Work Order", "Stock Entry",
            "Sales Order", "Delivery Note", "Warranty Claim", "Maintenance Visit",
            # 하위 표 (서류 안의 줄)
            "Material Request Item", "Purchase Order Item", "Item Quality Inspection Parameter",
            "Quality Action Resolution", "Sales Order Item", "Maintenance Visit Purpose"]
# 서로 이어지는 칸(Link)까지 보여 줄 서류
SHOW_LINKS = {"Quality Action", "Maintenance Visit", "Maintenance Visit Purpose", "Non Conformance",
              "Warranty Claim", "Quality Inspection Template"}

s = requests.Session()
s.trust_env = False
s.post(f"{ERP_URL}/api/method/login",
       data={"usr": os.environ.get("ERP_USER", "Administrator"), "pwd": ERP_PASSWORD}).raise_for_status()
bad = 0
for dt in DOCTYPES:
    r = s.get(f"{ERP_URL}/api/method/frappe.desk.form.load.getdoctype", params={"doctype": dt})
    if r.status_code != 200:
        bad += 1
        print(f"없음 {dt} ({r.status_code})")
        continue
    meta = r.json()["docs"][0]
    req = [f["fieldname"] for f in meta.get("fields", []) if f.get("reqd")]
    print(f"있음 {dt} · 필수 칸: {', '.join(req) or '-'}")
    if dt in SHOW_LINKS:
        links = [f"{f['fieldname']}→{f.get('options')}" for f in meta.get("fields", [])
                 if f.get("fieldtype") in ("Link", "Dynamic Link", "Table")]
        print(f"     연결 칸: {', '.join(links) or '-'}")
print("모두 있어요" if not bad else f"없는 서류 종류 {bad}개 — 화면에서는 '조회할 수 없음'으로 표시돼요")
