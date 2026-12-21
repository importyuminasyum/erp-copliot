"""회사별 기존 ERP 배포 대장과 필드 대응. 로그인한 사용자의 조회 권한만 사용한다."""
import httpx
import json
import os
import re
from zoneinfo import ZoneInfo

from ..erp import ERPError

FIELDS = ("item", "ecn", "approval", "approved_at", "mail_status", "sent_at")
FIELD_NAME = re.compile(r"[a-zA-Z][a-zA-Z0-9_]*")


def _text(value):
    return (value.strip() or None) if isinstance(value, str) else None


def _production_records(erp, config, orders):
    """작업지시에 별도 저장된 실제 생산 증빙만 읽는다. 계획·지시 필드는 대체값으로 쓰지 않는다."""
    started, applied = config.get("actual_started_at"), config.get("actual_applied_ecn")
    if not started and not applied:
        return {"proof_state": "unconfigured"}
    limited = {"proof_state": "limited"}
    if not all(isinstance(k, str) and FIELD_NAME.fullmatch(k) for k in (started, applied)):
        return limited
    reserved = {"name", "production_item", "docstatus", "creation", "modified", _text(config.get("work_order_ecn"))}
    if started == applied or any(k in reserved or k.startswith("planned_") for k in (started, applied)):
        return limited
    proofs = {}
    if orders:
        try:
            rows = erp.get_list("Work Order", fields=["name", "production_item", "docstatus", started, applied],
                                filters=[["name", "in", sorted(orders)]], limit=len(orders))
            for row in rows:
                name = row["name"]
                if (name not in orders or name in proofs or row["docstatus"] != 1
                        or row["production_item"] != orders[name]["production_item"]):
                    return limited
                proofs[name] = {"started_at": _text(row[started]), "applied": _text(row[applied])}
        except (httpx.HTTPError, ERPError, PermissionError, KeyError, TypeError):
            return limited
        if proofs.keys() != orders.keys():
            return limited
    return {"proof_state": "ready", "proofs": proofs}


def read_log(erp, items, orders):
    raw = os.getenv("COPILOT_ECN_SOURCE", "").strip()
    if not raw or not items:
        return {"state":"unconfigured"}
    try:
        config = json.loads(raw)
        if not isinstance(config, dict):
            return {"state":"limited"}
        zone = config.get("timezone")
        if zone is not None:
            ZoneInfo(zone)
        columns = [config[k] for k in FIELDS]
        if (len(set(columns)) != len(columns)
                or not all(FIELD_NAME.fullmatch(c) for c in columns)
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
    except (httpx.HTTPError, ERPError, PermissionError, KeyError, ValueError, TypeError):
        return {"state":"limited"}
    if orders and isinstance(field, str) and FIELD_NAME.fullmatch(field):
        try:
            for row in erp.get_list("Work Order", fields=["name",field],
                                    filters=[["name","in", sorted(orders)]],limit=len(orders)):
                if row["name"] in orders and isinstance(row.get(field), str):
                    orders[row["name"]]["_ecn"] = row[field].strip() or None
        except (httpx.HTTPError, ERPError, PermissionError, KeyError, TypeError):
            pass
    return {"state":"ready", "rows":records, "timezone":zone, **_production_records(erp, config, orders)}
