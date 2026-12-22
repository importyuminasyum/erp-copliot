"""Build the distributable Django fixture from the team's verified QIF conversion."""
import gzip
import hashlib
import json
import sys
import zipfile
from decimal import Decimal
from pathlib import Path

SOURCE_SHA = "cd977e3d564dfd50e146ee31e493d0c3c6beada7eae7602c04246561261ccac0"


def needs_check(f):
    if not all(f[key] for key in ("minimum", "maximum", "measured_value")):
        return False
    offset = Decimal(f["target_value"]) if f["defined_as_limit"] == "false" else Decimal(0)
    within = Decimal(f["minimum"]) + offset <= Decimal(f["measured_value"]) <= Decimal(f["maximum"]) + offset
    return within != (f["characteristic_status"] == "PASS")


def build(archive):
    with zipfile.ZipFile(archive) as package:
        source = package.read("django_example/nist_quality_fixture.json")
        if hashlib.sha256(source).hexdigest() != SOURCE_SHA:
            raise ValueError("팀에서 대조한 원자료 버전이 아닙니다.")
        notice = package.read("NIST_ORIGINAL_README.md")
    rows = json.loads(source)
    groups = {x["pk"]: x["fields"] for x in rows if x["model"] == "quality.inspectiongroup"}
    for row in rows:
        if row["model"] == "quality.inspectionmeasurement":
            fields = row["fields"]
            group = groups[fields["group"]]
            filename = group["source_file"].split("/")[-1]
            fields["part"] = next(p for p in ["Box", "Cover", "Plate"] if p in filename)
            fields["needs_check"] = needs_check(fields)
    encoded = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
    target = Path(__file__).resolve().parents[1] / "quality" / "fixtures"
    target.mkdir(exist_ok=True)
    (target / "nist.json.gz").write_bytes(gzip.compress(encoded, mtime=0))
    (target / "NIST_ORIGINAL_README.md").write_bytes(notice)
    print(hashlib.sha256(encoded).hexdigest())


if __name__ == "__main__":
    build(sys.argv[1])
