"""Read-only assistant for an already verified NIST failure path."""
from .judgment import compare
from .questions import intent


def briefing(row, path):
    """Build every factual claim from QIF or the exact nodes shown in the flow."""
    nodes = {node["id"]: node for node in path["nodes"]}
    lot, unit, client = (nodes[k] for k in ("lot", "unit", "customer"))
    group = row.group
    state, reason = compare(row)
    name = row.characteristic_name or row.characteristic_type
    measurement = f"실측값 {row.measured_value}" if row.measured_value else "실측값 미기재"
    finding = f"{row.part}의 {name} 항목은 원본 FAIL입니다. "
    if state in ("below", "above"):
        finding += f"측정값은 {row.measured_value}입니다. {reason}"
        check = "원본의 공차와 측정 조건을 대조하고 같은 조건에서 재측정을 요청하세요."
    elif state == "missing":
        finding += f"{measurement}. 비교 가능한 공차 정보가 없어 이탈량을 계산할 수 없습니다."
        check = "검사 기준서와 원본 QIF에서 적용 공차를 먼저 확인한 뒤 재측정을 요청하세요."
    else:
        finding += f"{measurement}. 원본 판정과 단순 공차 계산이 일치하지 않아 재검토가 필요합니다."
        check = "원본 판정은 유지하고 품질 담당자에게 기준값, 공차 방식과 계산 결과의 대조를 요청하세요."
    scenario = (f"시연에서는 {row.part} 부품을 {lot['title']}에 연결했습니다. "
                f"{unit['detail']}({unit['title']})의 출하처는 {client['title']}입니다.")
    return {
        "method": "원본 판정·규칙 기반 분석",
        "finding": {"origin":"nist", "reason":finding, "comparison":state,
                    "measurement":row.pk, "key":row.measurement_key,
                    "group":f"검사 그룹 {group.inspection_group_id} · 특성 {group.characteristic_count}건 중 원본 FAIL {group.failed_characteristics}건"},
        "impact": {"origin":"simulated", "text":scenario, "delivery":client["detail"],
                   "limit":"부품 종류만 일치합니다. 실제 불량품의 투입·출하나 고객 영향은 확인되지 않았습니다."},
        "actions": [
            check,
            "실제 영향 판단 전 원본 시리얼과 ERP의 투입 LOT, 완제품 시리얼, 출하 전표를 대조하세요.",
            "실제 연결이 확인되면 품질·생산·영업 담당자와 재고 격리 및 고객 통지 필요성을 검토하세요.",
        ],
    }


def answer(row, path, question):
    # The local model may select a topic. It cannot supply facts, authorize or execute an action.
    report = briefing(row, path)
    topic, method = intent(question, failure=True)
    finding, impact = report["finding"], report["impact"]
    replies = {
        "판정": ("NIST 실측", finding["reason"]),
        "출처": ("NIST 실측", f"{row.group.source_file} · 그룹 {row.group.inspection_group_id} · "
                        f"특성 {row.characteristic_id} · 원본 시리얼 {row.group.serial_numbers or '미기재'}"),
        "그룹": ("NIST 실측", finding["group"] + f". 그룹 판정은 {row.group.inspection_status}입니다."),
        "영향": ("가상 시나리오", f"{impact['text']} 가상 출하 전표는 {impact['delivery']}입니다. {impact['limit']}"),
        "원인": ("NIST 실측", finding["reason"] + " 공정에서 발생한 근본 원인은 이 측정값만으로 판단할 수 없습니다. "
                "측정 조건과 교정 기록을 확인한 뒤 재측정 결과를 비교하세요."),
        "다음": ("권장 조치", " ".join(report["actions"]) + " ERP 변경이나 고객 통지는 실행하지 않았습니다."),
        "기타": ("질문 안내", "선택한 항목의 판정, 검사 그룹, 가상 출하 고객이나 다음 조치를 물어보세요."),
    }
    source, text = replies[topic]
    return {"measurement":row.pk, "method":method, "topic":topic, "source":source, "text":text}
