"""발송일과 실제 생산일에 따른 적용 판정 및 시연 자료 일관성."""
import json
import importlib.util
from pathlib import Path

import pytest

from app.flow.engineering import compare_production

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "frontend/src/mock"


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_snapshot_matches_generator():
    demo = load_script("build_semiconductor_demo")
    saved = json.loads((DATA / "semiconductor.json").read_text(encoding="utf-8"))
    assert saved == demo.sample()
    lots = [lot for product in saved["products"] for lot in product["lots"]]
    assert {lot["number"] for lot in lots if lot["status"] == "미적용"} == {"LOT-A17","LOT-B04"}
    assert [lot["number"] for lot in lots if lot["status"] == "확인 필요"] == ["LOT-B05"]
    assert sum(lot["quantity"] for lot in lots if lot["status"]=="미적용") == 1800
    assert sum(lot["quantity"] for lot in lots if lot["status"]=="미적용" and lot["delivery"]) == 1200


@pytest.mark.parametrize("time,actual,state,expected",[
    ("2026-12-16T14:29:59+09:00","ECN-103","적용","ECN-103"),
    ("2026-12-16T14:30:00+09:00","ECN-103","미적용","ECN-108"),
    ("2026-12-16T05:30:00Z","ECN-108","적용","ECN-108"),
    ("2026-12-20T14:30:00+09:00","ECN-109","확인 필요","ECN-108"),
    ("2026-12-20T14:30:00+09:00","ECN-101","확인 필요","ECN-108"),
    ("2026-12-20T14:30:00+09:00",None,"확인 필요","ECN-108"),
    ("2026-12-01T14:30:00+09:00","ECN-103","확인 필요",None),
    ("날짜 누락","ECN-108","확인 필요",None),
])
def test_release_at_production(time,actual,state,expected):
    products = json.loads((DATA / "semiconductor.json").read_text(encoding="utf-8"))["products"]
    records = [row for product in products for row in product["changes"]]
    assert compare_production(records,"DRV-730",time,actual) == {"status":state,"expected":expected}


def test_public_results_are_independent():
    importer = load_script("import_secom")
    rows = importer.aggregate('-1 "01/07/2008 11:55:00"\n1 "01/08/2008 11:55:00"')
    assert rows == [{"month":"2008-07","pass":1,"fail":0},{"month":"2008-08","pass":0,"fail":1}]
    data = json.loads((DATA / "secom.json").read_text(encoding="utf-8"))
    assert sum(m["pass"] for m in data["months"]) == 1463
    assert sum(m["fail"] for m in data["months"]) == 104
