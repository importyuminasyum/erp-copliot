"""회사별 기존 ERP 배포 대장과 필드 대응. 로그인한 사용자의 조회 권한만 사용한다."""
import httpx
import json
import os
import re

from ..erp import ERPError

FIELDS = ("item", "ecn", "approval", "approved_at", "mail_status", "sent_at")


def read_log(erp, items, orders):
    raw = os.getenv("COPILOT_ECN_SOURCE", "").strip()
    if not raw or not items:
        return {"state":"unconfigured"}
    try:
        config = json.loads(raw)
        columns = [config[k] for k in FIELDS]
        if (len(set(columns)) != len(columns)
                or not all(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", c) for c in columns)
                or not re.fullmatch(r"[\w -]{1,100}", config["doctype"])
                or not config["approved_value"] or not config["sent_value"]):
            return {"state":"limited"}
        rows = erp.get_list(config["doctype"], fields=columns,
                            filters=[[config["item"], "in", items]], limit=501)
        if len(rows) > 500:
            return {"state":"limited"}
        records = []
        for row in rows:
            values = {key:row[config[key]] for key in FIELDS}
            if values["item"] not in items or not isinstance(values["ecn"], str):
                return {"state":"limited"}
            records.append({"item":values["item"], "ecn":values["ecn"].strip(),
                            "approved":values["approval"] == config["approved_value"],
                            "approved_at":values["approved_at"],
                            "sent":values["mail_status"] == config["sent_value"],
                            "sent_at":values["sent_at"]})
        field = config.get("work_order_ecn")
    except (httpx.HTTPError, ERPError, KeyError, ValueError, TypeError):
        return {"state":"limited"}
    if orders and isinstance(field, str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", field):
        try:
            for row in erp.get_list("Work Order", fields=["name",field],
                                    filters=[["name","in", sorted(orders)]],limit=len(orders)):
                if row["name"] in orders and isinstance(row.get(field), str):
                    orders[row["name"]]["_ecn"] = row[field].strip() or None
        except (httpx.HTTPError, ERPError, KeyError, TypeError):
            pass
    return {"state":"ready","rows":records}
