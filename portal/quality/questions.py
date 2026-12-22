"""Only classify the question. Never let a model choose a value or an ERP action."""
import re
import httpx
from django.conf import settings

LABELS = {'status':'판정', 'source':'출처', 'group':'그룹', 'next':'다음', 'other':'기타'}


def intent(question, *, failure=False):
    labels = LABELS
    prompt = ("질문 유형에 맞는 영문 소문자 한 단어만 반환하세요. status (판정, 공차, 기준, 측정값), "
              "source (원본 파일, 출처, 시리얼), group (검사 그룹 전체), next (추천, 다음 조치), other (무관한 요청).")
    if failure:
        labels = {**labels, "impact":"영향", "cause":"원인"}
        prompt += " impact (가상 LOT, 제품, 고객, 출하, 영향 범위), cause (제조 원인, 공정 문제, 근본 원인)."
    if settings.NIST_AI:
        try:
            with httpx.Client(trust_env=False, timeout=25) as client:
                response = client.post("http://127.0.0.1:11486/api/chat", json={
                    "model": "qwen3.5:4b", "stream": False, "think": False,
                    "options": {"temperature": 0, "num_predict": 15},
                    "messages": [
                        {"role":"system", "content":prompt},
                        {"role":"user", "content":question},
                    ]})
                value = str(response.raise_for_status().json()["message"]["content"]).strip().lower()
                if value in labels:
                    return labels[value], "로컬 모델 분류"
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            pass
    if failure:
        if re.search("원인|원인분석|공정 문제", question):
            return "원인", "규칙 분류"
        if re.search("다음|조치|어떻게", question):
            return "다음", "규칙 분류"
        if re.search("고객|출하|제품|납품|영향|LOT|로트", question, re.I):
            return "영향", "규칙 분류"
    for pattern, label in [
        ("다음|추천|조치|어떻게", "다음"), ("출처|시리얼|원본|파일|어디서", "출처"),
        ("그룹|묶음", "그룹"), ("공차|합격|기준|측정|판정|왜|초과|허용|하한|상한|실측|결과", "판정"),
    ]:
        if re.search(pattern, question):
            return label, "규칙 분류"
    return "기타", "규칙 분류"


def explain(row, question, reason):
    key, method = intent(question)
    group = row.group
    answers = {
        "판정": f"{row.characteristic_name} 실측값은 {row.measured_value or '미기재'}, 원본 판정은 {row.characteristic_status}입니다. {reason}",
        "출처": f"{group.source_file}에서 가져온 특성 {row.characteristic_id}입니다. 시리얼은 {group.serial_numbers or '미기재'}입니다.",
        "그룹": f"{row.part} 그룹 {group.inspection_group_id}의 특성 {group.characteristic_count}건 중 원본 FAIL은 {group.failed_characteristics}건입니다. 그룹 판정은 {group.inspection_status}입니다.",
        "다음": ("원문과 공차가 달라 원본 확인을 먼저 요청하세요." if row.needs_check else
               "원본 판정과 측정 근거를 대조하고, 검토 글에서 동료에게 확인을 요청하세요. 이어서 추천 기록을 비교할 수 있습니다."),
        "기타": "선택한 실측 기록의 판정 근거, 출처, 그룹 결과 또는 다음 검토 순서를 물어보세요.",
    }
    return {"text":answers[key], "method":method, "topic":key, "source":row.measurement_key}
