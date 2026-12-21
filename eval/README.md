# 평가 세트

[최근 가상 양식과 결과](../docs/p0-p1-validation.md) · 전체 재검증은 프로젝트 루트에서 sh scripts/validate_forms.sh로 실행한다.

기존 44건에 신규 양식 12건, 추가 6건과 가로형 6건을 더한 가상 성적서 68건입니다. [12월 18일 실측](../docs/stage1-validation.md) · [12월 21일 후속 검증과 화면 갱신 방법](../docs/p2-validation.md)

## 캐시 없이 로컬 모델 평가하기

프로젝트 루트에서 로컬 Ollama 실행 후 다음과 같이 측정합니다. 기존 결과를 유지하려면 새 출력 폴더를 지정합니다.

```bash
export EVAL_OUTPUT_DIR="$(mktemp -d)"
for subset in hard main holdout holdout2; do
  LLM_MODE=auto LLM_BASE_URL=http://127.0.0.1:11434/v1 LLM_MODEL=qwen3.5:4b LLM_CACHE=0 \
    backend/.venv/bin/python scripts/evaluate.py --require-llm --set "$subset" || echo "$subset 결과 확인 필요"
done
echo "$EVAL_OUTPUT_DIR"
unset EVAL_OUTPUT_DIR
```

`--require-llm`은 모델 연결 실패, 규칙 대체, 캐시 사용 또는 위험한 오답 발생 시 실패로 종료합니다. 결과 JSON의 `cases`에 문서별 처리 시간, 실제 추출 방식, 교차 확인 충돌 내역을 남깁니다. 판정은 LLM 추출과 규칙 교차 확인을 거쳐 코드가 계산합니다. 근거 표시 점수는 인용 여부만 확인하므로 불합격 항목과 실제 측정값도 비교하세요.

## 일반 평가

```bash
backend/.venv/bin/python scripts/evaluate.py              # Ollama가 켜져 있으면 LLM으로
LLM_MODE=off backend/.venv/bin/python scripts/evaluate.py # 규칙(사전 기반)만
backend/.venv/bin/python scripts/evaluate.py --set holdout   # 처음 보는 양식 10건
backend/.venv/bin/python scripts/evaluate.py --set holdout2  # 2차 처음 보는 양식 6건
```

| 양식 | 건수 | 내용 |
| --- | --- | --- |
| table | 12 | 표준 표. 합격/불합격, 기준과 같은 값, 조금 넘는 값, 측정값 누락, 문서 판정 오류 |
| swapped | 3 | 열 순서가 다른 표, `≤ 1.0` 기준 |
| english | 2 | 영어 성적서, `max 1.0` 기준 |
| memo | 3 | 표 없는 문장 |

- 정답: `answers.json` · 만들기: `python scripts/make_eval_set.py`
- 가장 중요한 숫자는 **위험한 오답**(불합격·판정 불가 문서를 합격이라고 한 건수)이에요. 0이어야 합니다.
- 결과는 `results_*.md`로 저장돼요. 지금 들어 있는 `results_rules.md`는 규칙 기반 결과예요.

## 처음 보는 양식 세트 (holdout)

기본 20건에만 맞춰 고치면 점수가 부풀 수 있어서, 추출기를 고치기 **전에** 다른 양식 세트를 따로 만들어 먼저 쟀어요.
만들기: `python scripts/make_holdout_set.py` (holdout) · `python scripts/make_holdout_set.py --second` (holdout2)

| 세트 | 건수 | 양식 |
| --- | --- | --- |
| holdout | 10 | `항목: 값` 목록 · 표본 5개 측정값 · 항목이 열로 가는 표 · 공급사 메일 · arcsec 단위 |
| holdout2 | 6 | `′` 기호 단위 · 영어 문장(limit) · 상한 열만 있는 표 · 2쪽 문서 · arcsec 측정 + arcmin 기준 · 기준이 먼저 나오는 문장 |

점수 기록 (`history.json`, 화면의 AI 정확도 → 개선 기록):

| 변경 | 기본 20 | holdout 10 | holdout2 6 | 위험한 오답 |
| --- | --- | --- | --- | --- |
| 개선 전 (표준 표 정규식) | 12 | 0 | - | 0 |
| 사전 기반 1차 | 20 | 10 | **2** (처음 잰 값) | 0 |
| 사전 기반 2차 | 20 | 10 | 6 | 0 |

주의: holdout·holdout2 모두 실패 원인을 보고 고쳤기 때문에 지금은 '본 적 있는' 세트예요.
진짜 실력은 **다른 사람이 만든 새 문서**로 재야 합니다 (팀원이 양식을 만들어 `eval/holdout3/`에 넣고 한 번만 재기).

## 어려운 세트 (hard) — LLM이 규칙보다 나은지 재는 용도

실제 문서에 흔한 변형 8건: `백래쉬` 표기, `이내` 기준, 쉼표 소수점(`1,3`), 값이 항목 이름과 떨어진 줄,
LOT 번호가 두 개, 영어 `under`, 범위(`0.8~0.9`), 1차·재측정 두 값.
만들기: `python scripts/make_holdout_set.py --hard`

**규칙은 이 세트를 보고 고치지 않습니다.** 규칙 점수(최종 판정 5/8, 위험한 오답 0)를 기준선으로 두고,
맥에서 LLM을 켜고 같은 세트를 재서 LLM이 더 나은지 봅니다.

새 채점 항목 **운 좋은 정답**: 판정은 맞았지만 불합격 항목·LOT가 틀린 건. 승인자가 보는 근거가 틀리므로 정답으로 치지 않습니다.
규칙은 K03(`1,3`을 3으로 읽음), K04(백래시 값 1.2를 로스트 모션 값으로 붙임) 2건.
