import json
from pathlib import Path

from app.trace import build_impact

ROWS = json.loads((Path(__file__).parent / "trace_rows_R-2411-07.json").read_text(encoding="utf-8"))


def test_impact_from_real_erpnext_rows():
    g = build_impact(ROWS, "R-2411-07", "RD-80")
    kinds = {n["id"]: n for n in g["nodes"]}
    modules = [n for n in g["nodes"] if n.get("item_code") == "JM-3"]
    robots = [n for n in g["nodes"] if n.get("item_code") == "RA-6"]
    assert len(modules) == 6
    assert sorted(r["label"] for r in robots) == ["RA6-26-0278", "RA6-26-0279"]
    assert g["summary"] == {"intermediate": 6, "finished": 2, "shipped": 1, "customers": 1}
    # LOT → 모듈 6개, 모듈 → 로봇 6개, 로봇 → 고객 1개, 중복 없음
    assert len(g["edges"]) == 13
    assert kinds["unit:RA6-26-0278"]["shipped"]["customer"] == "세종오토부품(가상)"
    assert kinds["lot:R-2411-07"]["level"] == 0
    assert {m["level"] for m in modules} == {1} and {r["level"] for r in robots} == {2}


def test_disconnected_shipments_are_not_in_the_lot_path():
    extra = [
        {"item_code": "RA-6", "reference_name": "outside", "reference_doctype": "Stock Entry",
         "serial_no": "OTHER", "qty": 1},
        {"item_code": "RA-6", "reference_name": "unrelated", "reference_doctype": "Delivery Note",
         "serial_no": "OTHER", "customer": "다른 고객"},
    ]
    assert build_impact(ROWS + extra, "R-2411-07", "RD-80") == build_impact(ROWS, "R-2411-07", "RD-80")


def test_summary_and_recommendations():
    from app.agent.recommend import recommend
    from app.trace import summarize

    imp = summarize(build_impact(ROWS, "R-2411-07", "RD-80"))
    by = {r["serial"]: r for r in imp["robots"]}
    assert by["RA6-26-0278"]["shipped_to"] == "세종오토부품(가상)"
    assert sorted(by["RA6-26-0278"]["modules"]) == ["JM3-2428-2", "JM3-2428-3", "JM3-2428-4"]
    assert by["RA6-26-0279"]["shipped_to"] is None
    assert imp["loose_modules"] == []
    recs = recommend("R-2411-07", "RD-80", 54.0, "한빛정밀(가상)", imp)
    assert [r["owner"] for r in recs] == ["자재·품질", "영업·서비스", "생산", "품질"]
    assert "54개 격리" in recs[0]["what"] and "RA6-26-0278" in recs[1]["what"] and "RA6-26-0279" in recs[2]["what"]



def test_single_stage_product_has_shipment_evidence():
    from app.trace import summarize
    rows = [
        {"reference_name":"M1", "reference_doctype":"Stock Entry", "batch_no":"L1", "item_code":"A", "qty":-1},
        {"reference_name":"M1", "reference_doctype":"Stock Entry", "serial_no":"P1", "item_code":"B", "qty":1},
        {"reference_name":"DN", "reference_doctype":"Delivery Note", "serial_no":"P1", "item_code":"B",
         "customer":"C1", "qty":-1},
    ]
    result = summarize(build_impact(rows, "L1", "A"))
    assert result["summary"]["shipped"] == 1
    assert result["robots"] == [{"serial": "P1", "shipped_to":"C1", "modules":[]}]
    assert result["loose_modules"] == []
