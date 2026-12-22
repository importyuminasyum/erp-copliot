"""A NIST product is a part family, not a physical unit or an ERP item."""
import re
from django.db.models import Count, Q
from rest_framework.exceptions import NotFound
from quality.models import InspectionMeasurement, ProcessFile
from .product_keys import LABELS, candidate, published


def serials(value):
    return [v.strip() for v in re.split(r"[,;\n|]", value or "") if v.strip()]


def part_numbers(part=None):
    # QIF "Part Number" is a measured characteristic. It is not a company SKU.
    rows = InspectionMeasurement.objects.filter(characteristic_name="Part Number")
    if part:
        rows = rows.filter(part=part)
    result = {}
    for name, group, value in rows.values_list("part", "group_id", "measured_value").distinct():
        if name and value:
            result.setdefault((name, group), []).append(value)
    return result


def catalogue():
    links, warning = published("nist")
    products = {}
    for part, numbers in InspectionMeasurement.objects.exclude(part="").values_list(
            "part", "group__serial_numbers").distinct():
        row = products.setdefault(part, links.get(part, {}))
        row.setdefault("serial", []).extend(serials(numbers))
    for (part, _), numbers in part_numbers().items():
        products[part].setdefault("part_number", []).extend(numbers)
    for part, row in products.items():
        row["part_number"] = sorted(set(row.get("part_number", [])), key=lambda s: (len(s), s))
        row["name"] = [part, LABELS.get(part, part), *row.get("name", [])]
        row["serial"] = sorted(set(row["serial"]), key=lambda s: (len(s), s))
    return products, warning


def search(query):
    products, warning = catalogue()
    found = []
    for part, aliases in sorted(products.items()):
        item = candidate(part, part, ", ".join(aliases.get("code", [])), aliases, query)
        numbers = [{"kind":"part_number", "value":s} for s in aliases["part_number"] if query.matches("code", s)]
        if numbers and not item:
            item = {"id":part, "name":part, "code":", ".join(aliases.get("code", [])), "matches":[]}
        if item:
            item["matches"].extend(numbers)
            found.append(item)
    return found, warning


def history(key):
    products, warning = catalogue()
    if key not in products:
        raise NotFound("해당 부품을 찾을 수 없습니다.")
    return {"name": key, "code": ", ".join(products[key].get("code", [])), "aliases": products[key],
            "documents": evidence(key), "warning": warning}


def evidence(key):
    """Source records only, independent of any company or simulation aliases."""
    rows = InspectionMeasurement.objects.filter(part=key).values(
        "group_id", "group__group_key", "group__source_file", "group__inspection_group_id",
        "group__serial_numbers", "group__inspection_status").annotate(
            count=Count("pk"), failed=Count("pk", filter=Q(characteristic_status="FAIL")),
            flagged=Count("pk", filter=Q(needs_check=True))).order_by("group__source_file", "group_id")
    docs = []
    numbers = part_numbers(key)
    for r in rows:
        path = r["group__source_file"]
        stage = "초도 검사" if path.startswith("FAIR/") else "입고 검사"
        units = serials(r["group__serial_numbers"])
        parts = numbers.get((key, r["group_id"]), [])
        docs.append({"id": "qif:" + r["group__group_key"], "origin": "nist", "part": key,
                     "stage": stage, "label": "QIF", "number": r["group__inspection_group_id"],
                     "title": "검사 그룹 " + r["group__inspection_group_id"], "source": path,
                     "status": r["group__inspection_status"], "serial": units,
                     "group_id": r["group_id"], "count": r["count"], "failed": r["failed"],
                     "flagged": r["flagged"], "part_numbers": parts,
                     "refs": [["serial", s] for s in units] + [["part_number", s] for s in parts]})
    for r in ProcessFile.objects.filter(part_type=key).order_by("first_timestamp_in_file"):
        docs.append({"id": "mt:" + r.source_file, "origin": "nist", "part": key,
                     "stage": "가공 파일", "label": "MTConnect", "number": r.source_file,
                     "title": r.machine + " · 파일 " + str(r.file_instance_number),
                     "date": r.first_timestamp_in_file, "until": r.last_timestamp_in_file,
                     "events": r.event_count, "process": r.pk, "refs": []})
    return docs
