# ERP Copilot 구조

한 줄: **ERPNext는 원본 데이터, 백엔드는 관문, 에이전트는 정해진 순서로 판단, 사람이 승인해야 ERP가 바뀐다.**

## 구성

```mermaid
flowchart TB
  subgraph 사람["사람이 보는 화면"]
    direction LR
    UI["ERP Copilot 화면 (React)<br/>frontend/"]
    ERPUI["ERPNext 관리자 화면<br/>Quality › ERP Copilot 메뉴"]
  end
  subgraph 백엔드["백엔드 (FastAPI) · backend/app/"]
    direction LR
    API["main.py<br/>API"]
    AG["agent/<br/>LangGraph 흐름"]
    CH["changes.py<br/>ERP 쓰기 · 승인 후에만"]
    DB[("자체 DB<br/>변경 요청 · 감사 기록")]
    API --> AG
    API --> CH
    AG --> DB
  end
  subgraph 내컴퓨터["내 컴퓨터에서 도는 것"]
    direction LR
    LLM["로컬 LLM<br/>Ollama + Qwen3.5"]
    ERP[("ERPNext v16<br/>Docker")]
  end
  UI --> API
  ERPUI -. 메뉴 링크 .-> UI
  ERPUI --> ERP
  AG -- 값 추출 --> LLM
  AG -- 읽기 --> ERP
  CH -- 쓰기 --> ERP
```

- **ERPNext**: 품목·BOM·LOT·입고·생산·출하 같은 원본 데이터. 우리는 고치지 않고 API로만 씁니다.
- **자체 DB**: AI의 제안, 근거, 승인 이력처럼 ERP에 없는 것. 개발은 SQLite(`backend/data/`), Docker는 PostgreSQL.
- **ERP 쓰기는 `changes.py` 한 곳**에서만, 승인 API를 통해서만 일어납니다.

## 성적서 한 장이 처리되는 순서

```mermaid
sequenceDiagram
  participant 사람
  participant 화면
  participant API as 백엔드
  participant AG as 에이전트
  participant LLM
  participant ERP as ERPNext

  사람->>화면: 성적서 선택
  화면->>API: POST /agent/runs
  API-->>화면: run_id (바로 응답)
  API->>AG: 뒤에서 실행
  AG->>AG: 문서 읽기 (pypdf / Docling)
  AG->>LLM: 정해진 칸으로 값 추출
  AG->>AG: 근거 줄 찾기 · 코드로 판정
  AG->>ERP: LOT 조회 · 추적 리포트
  AG->>AG: 영향 그래프 · 권장 조치
  AG->>API: 변경 요청 저장 → 승인 대기(interrupt)
  loop 1초마다
    화면->>API: GET /agent/runs/{id}
  end
  사람->>화면: 승인
  화면->>API: POST /change-requests/{id}/approve
  API->>AG: 이어서 실행
  AG->>ERP: LOT 사용 중지 + 불합격 댓글
  AG->>API: 결과·감사 기록 저장
```

## AI가 하는 일과 코드가 하는 일

| 단계 | 누가 | 이유 |
| --- | --- | --- |
| 문서에서 값 옮기기 | 규칙(사전 기반)은 항상 + LLM이 켜져 있으면 LLM도 | 양식이 문서마다 달라서 |
| 두 결과 비교 (교차 확인) | 코드 (`judge.cross_check`) | LOT가 다르면 '확인 필요', 판정이 다르면 경고를 붙여 사람에게 |
| 값이 문서에 정말 있는지 확인 | 코드 | 지어낸 값을 막으려고 — 근거 줄이 없으면 판정에 안 씀 |
| 합격/불합격 | 코드 | 숫자 비교는 틀리면 안 돼서 |
| 영향 범위 | 코드 + ERPNext 추적 리포트 | ERP 기록이 정답이라서 |
| 권장 조치 | 코드 | 대상·수량이 ERP 데이터와 어긋나면 안 돼서 |
| 설명 문장 | LLM (숫자는 바꾸지 않게 지시) | 읽기 좋게 |
| ERP 변경 | 사람의 승인 후 코드 | 책임은 사람에게 |

## 어디를 고치나

| 하고 싶은 것 | 파일 |
| --- | --- |
| 새 문서 양식·검사 항목 | `backend/app/agent/rules.py` (항목 이름·이름표 사전 `ITEMS`·`LABELS`), `extract.py` (LLM 스키마·지시문), `judge.py` (필수 항목 `REQUIRED`) |
| 판정 기준 표현 (`≤`, `max` …) | `backend/app/agent/judge.py` `_spec` |
| 에이전트 단계 추가·순서 | `backend/app/agent/graph.py` `build()` |
| 권장 조치 문구 | `backend/app/agent/recommend.py` |
| 승인 후 ERP에 하는 일 | `backend/app/changes.py` (`ALLOWED`에 없는 동작은 실행 안 됨) |
| ERPNext 읽기·쓰기 함수 | `backend/app/erp.py` |
| 영향 그래프 만드는 규칙 | `backend/app/trace.py` |
| LLM 연결 (모델·서버) | `.env`의 `LLM_*`, `backend/app/agent/llm.py` |
| 화면 메뉴 | `frontend/src/App.tsx` |
| ERPNext 안 메뉴 | `erp/setup_menu.py` |
| 가상 데이터 | `erp/seed/seed_erpnext.py` |
| 평가 문서·정답 | `scripts/make_eval_set.py` → `eval/` |

## 확장 예 (2학기)

- **시나리오 B (부품 단종 → BOM 변경)**: `graph.py`에 문서 종류 판별 단계를 넣고 갈래를 나눔 → `changes.py`에 `swap_bom_item` 동작 추가 (BOM 새 버전 + 기본값 변경)
- **설비 센서 데이터**: 새 입력(예: KAMP 데이터) → 이상 감지 → 그 시간에 만든 LOT → 지금의 영향 분석을 그대로 재사용
- **다른 ERP**: `erp.py`만 바꾸면 됨 (에이전트·화면은 ERP 종류를 모름)
