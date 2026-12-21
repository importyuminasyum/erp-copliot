# 코드 둘러보기 — 발표 질문에 직접 답하기 위한 지도

> 185개 파일 중 **실제로 알아야 할 곳은 10군데 정도**예요. 질문이 오면 아래 표에서 그 파일을 열어 보여 주면 됩니다.
> 줄 번호는 v0.6 기준이에요 (조금 달라져도 함수 이름으로 찾으면 돼요).

## 1. 성적서 한 장이 지나가는 길

```
화면 (frontend/src/AgentView.tsx)
  └ POST /agent/runs  ─────────────── backend/app/main.py
       └ 에이전트 그래프 ─────────── backend/app/agent/graph.py  build()
            1 read_document   PDF → 글자          agent/document.py  read_pdf()
            2 extract_fields  값 옮겨 적기         agent/extract.py   extract()  ← AI가 일하는 유일한 곳
                                                  agent/rules.py     extract()  (규칙, 항상 같이 돎)
            3 judge_doc       합격/불합격          agent/judge.py     judge_extraction()
            4 look_up_erp     ERP 조회·영향 분석   erp.py trace_forward() → trace.py build_impact()
            5 propose         변경 요청 만들기     changes.py lot_block_actions(), agent/recommend.py
            6 wait_for_approval  ★ 여기서 멈춤     graph.py  interrupt(...)
            7 apply_or_reject 승인 시 ERP 반영     changes.py apply() → erp.py set_batch_disabled(), add_comment()
  └ POST /change-requests/{id}/approve ─ 사람이 누르면 6에서 다시 출발
```

합격 문서는 4번 뒤에 `finish_pass`로 끝나요 (변경 요청 없음). 갈림길은 `graph.py after_lookup()`.

## 2. 질문이 오면 여기를 연다

| 질문 | 파일 · 함수 | 한 줄 답 |
| --- | --- | --- |
| AI가 숫자를 지어내면? | `agent/extract.py` `_ground()` | 옮긴 숫자마다 문서에서 그 줄을 찾고, 못 찾으면 판정에 안 씀 |
| 판정은 누가? | `agent/judge.py` `judge()`, `_spec()` | 코드가 "1.4 > 1.0 이하"를 비교. LLM은 판정 안 함 |
| 값이 빠지면? | `agent/judge.py` `REQUIRED` | 백래시가 없으면 합격이 아니라 '판정 불가' |
| AI와 규칙이 다르면? | `agent/judge.py` `cross_check()` | LOT가 다르면 '확인 필요', 판정이 다르면 경고 |
| 규칙은 어떻게 양식을 몰라도 읽나? | `agent/rules.py` `ITEMS`, `LABELS`, `_numbers()` | 항목 이름 사전으로 위치를 찾고, 이하·max 같은 단어로 기준과 측정값을 나눔 |
| LLM은 어디서 부르나? | `agent/llm.py` `chat_json()` | 로컬 Ollama. JSON 형식 강제, 실패하면 한 번 더 |
| 영향 범위는 어떻게 찾나? | `trace.py` `build_impact()` | ERPNext 추적 리포트 결과를 LOT → 모듈 → 로봇 → 고객 그래프로 다시 엮음 |
| ERP를 언제 바꾸나? | `agent/graph.py` `wait_for_approval()` → `apply_or_reject()` | 사람이 승인한 뒤에만. 그 전엔 읽기만 |
| 무엇을 바꾸나? | `changes.py` `ALLOWED` | LOT 사용 중지와 코멘트 두 가지만 허용 |
| 누가 승인했는지? | `db.py` `AuditLog`, `log()` | AI 제안·사람 승인·ERP 반영이 모두 남음 |
| 승인 권한은? | `auth.py` `approver_from()` | `AUTH_MODE=erpnext`면 ERPNext 계정·역할(Quality Manager)로 확인 |
| 시연 중 서버가 죽으면? | `frontend/src/replay.ts` | 녹화한 실제 결과를 같은 흐름으로 재생 |
| 품질 이력 숫자는 어디서? | `quality.py` `inspections()` | ERPNext 입고 검사(Quality Inspection) + 입고 문서의 공급사·날짜 |
| 정확도는 어떻게 쟀나? | `scripts/evaluate.py`, `eval/README.md` | 정답표와 비교. 위험한 오답·운 좋은 정답을 따로 셈 |

## 3. 폴더 지도

| 폴더 | 무엇 |
| --- | --- |
| `backend/app/agent/` | 에이전트 (위 1번 그림의 1~7) |
| `backend/app/` | API(`main.py`), ERP 연결(`erp.py`), 영향 분석(`trace.py`), BOM(`bom.py`), 품질 이력(`quality.py`), 기록(`db.py`) |
| `backend/tests/` | 자동 테스트 27개 — `python -m pytest -q` |
| `frontend/src/` | 화면. 페이지마다 `…View.tsx` 하나 (화면 위 개발 표시줄에 파일 이름이 나옴) |
| `erp/` | ERPNext 설치(`install.sh`), 가상 데이터(`seed/`), 메뉴(`setup_menu.py`) |
| `eval/` | 평가용 가상 성적서와 정답표, 결과 |
| `scripts/` | 실행·점검 도구 (`dev.sh`, `demo_ready.sh`, `mac_check.sh`, `evaluate.py` …) |
| `docs/` | 이 문서, 시연 대본(`demo.md`), 구조(`architecture.md`), API(`api.md`) |

## 4. 직접 해 보면 금방 익는 것 (각 10분)

1. **판정 바꿔 보기:** `agent/judge.py`의 `REQUIRED`에서 `"백래시"`를 지우고 `python scripts/evaluate.py --set main` → 결과가 어떻게 바뀌는지. (끝나면 되돌리기)
2. **사전에 단어 넣기:** `agent/rules.py` `ITEMS["백래시"]`에 `"백래쉬"`를 넣고 `python scripts/evaluate.py --set hard` → K01의 판정은 맞게 바뀌지만 백래시 값은 여전히 틀려요(운 좋은 정답). 왜 그런지 `rules.py measurements()`에서 찾아보면 규칙 추출기 구조가 이해돼요. 이 세트는 원래 규칙을 고치지 않기로 한 세트라 **확인만 하고 되돌리기**.
3. **멈춤 지점 보기:** `agent/graph.py`의 `interrupt(` 줄에 `print`를 하나 넣고 불합격 예시를 돌려 보기 → 승인 전까지 그 아래가 실행되지 않는 걸 눈으로 확인.

## 5. 일부러 하지 않은 것 (질문 대비)

- **LLM이 판정하지 않음** — 숫자 비교는 틀리면 안 되는 일이라 코드로.
- **ERP를 자동으로 바꾸지 않음** — 모든 변경은 사람 승인 뒤.
- **바꿀 수 있는 것을 두 가지로 제한** (`changes.py ALLOWED`) — LLM이 이상한 조치를 제안해도 실행되지 않음.
- **외부 AI API를 쓰지 않음** — 성적서·ERP 데이터가 회사 밖으로 안 나감.
