# API 명세 (초안, 12/11 회의에서 확정)

화면과 에이전트는 이 API만 씁니다. 바꿀 때는 이 문서를 먼저 고치고 구현합니다.

## 백엔드 API

| 메서드 | 경로 | 하는 일 | 쓰는 쪽 |
| --- | --- | --- | --- |
| POST | `/auth/login` | 로그인 | 화면 |
| POST | `/documents` | 성적서 PDF 업로드 → `document_id` | 화면 |
| GET | `/documents/{id}` | 문서 정보, 추출 결과 | 화면, 에이전트 |
| POST | `/agent/extract` | 에이전트 ① 실행: 성적서 → 변경 요청 | 화면 |
| GET | `/change-requests?status=대기` | 변경 요청 목록 | 화면 |
| GET | `/change-requests/{id}` | 변경 요청 상세 (변경 전·후, 근거, 신뢰도) | 화면 |
| POST | `/change-requests` | 변경 요청 만들기 | 에이전트 |
| POST | `/change-requests/{id}/approve` | 승인 → ERP 반영 | 화면 |
| POST | `/change-requests/{id}/reject` | 반려 (`reason` 필수) | 화면 |
| GET | `/batches/{batch_no}` | LOT 정보 — **구현됨** | 화면, 에이전트 |
| GET | `/batches/{batch_no}/impact` | 영향 범위: 모듈·로봇·고객 (중복 제거) — **구현됨** | 화면, 에이전트 |
| GET | `/boms/{item_code}` | BOM 트리: 하위 품목·추적 방식·재고·LOT 상태 — **구현됨** | 화면, 에이전트 |
| POST | `/agent/impact` | 에이전트 ② 실행: 영향 + 조치안 | 화면 |
| GET | `/audit-logs` | 승인·반려·에이전트 실행 기록 | 화면(관리자) |

## 에이전트 채팅

`POST /agent/chat`은 `question`(1~1500자), `mode`(auto, erp, guide, general), 선택한 `lot`과 `run_id`, 최근 `history`(최대 8개 메시지)를 받습니다. 응답은 한 줄에 JSON 하나인 NDJSON입니다. 분류한 경우 `router`를 먼저 보내고, `source`와 `lot`, 필요한 경우 `page`와 `document`를 전달합니다. `text` 조각을 차례로 이어 붙이며 `done`이 오면 종료합니다. 일반 대화에서 요청하지 않은 한자가 감지되면 `reset`으로 현재 답변만 비우고 한 번 다시 생성합니다. 처리 실패는 `error`로 전달합니다.

업무 흐름도 안에서 질문하는 경우 `mode`는 `erp`이며 `lot`과 `focus_id`를 함께 보냅니다. `focus_id`는 해당 LOT의 문서 ID 또는 영향 경로 노드 ID입니다. 묶음 문서 중 특정 전표를 선택한 경우 `focus_number`도 보냅니다. 이때 `run_id`는 사용하지 않습니다. 서버가 요청마다 해당 사용자의 흐름을 조회해 선택 항목과 전표의 소속을 확인합니다. 응답의 `references`는 현재 흐름에 연결된 문서의 `id`와 표시 번호 `number` 목록입니다. 근거가 있는 응답의 `answer_nodes`는 강조할 LOT, 제품, 고객의 ID 목록입니다. 문서만 근거일 때는 빈 목록이며 오류나 실행 거절 시에는 생략합니다. 화면은 현재 LOT의 노드와 문서 번호를 대조하고 확인된 연결선만 강조합니다. 별도 채팅의 `flow_scope`는 조회 유형을 나타내며 흐름도를 열 때 새로 읽은 자료로 표시 범위를 정합니다.

선택 항목의 질문은 읽기 전용이며, 시리얼에 직접 출하 기록이 없을 때는 같은 LOT의 다른 제품을 근거로 고객을 추정하지 않습니다.

자동 모드는 로컬 LoRA로 질문 종류를 선택하고, ERP 수치와 문서 인용은 서버가 조회한 기록으로 답합니다. 일반 대화는 로컬 Ollama에 전송합니다. 채팅에서 데이터 변경 및 승인은 지원하지 않습니다. 재생 모드에서는 실시간 채팅을 중지합니다.

## 시연용 업무 흐름과 변경 요청

- `GET /batches/{batch_no}/flow`의 `actions`는 해당 LOT의 입고 불합격 또는 근거가 확인된 재검사 불합격 요청이 있을 때만 반환한다. 단순 본문 언급이나 거절된 요청만으로는 조치를 권장하지 않는다.
- 업무 흐름의 `unavailable`은 ERP에서 조회할 수 없었거나 일부만 조회한 문서 종류다. `missing`과 누락 건수에서 제외한다.
- `GET /eval/results`에는 새 평가부터 규칙 대체 건수(`fallbacks`), 캐시 사용 건수(`cached`), 개별 처리 시간(`cases[].seconds`)을 포함한다.
- `POST /agent/runs`의 검사 결과에서 문서 식별 근거 부족, ERP 대상 불일치, 중요 판정 충돌은 `outcome = 사람 확인 필요`로 종료한다. 보류 이유는 마지막 단계의 `detail`에 표시한다. 이때 변경 요청과 승인 대기는 생성하지 않는다.

각 수치 판정의 `checks[].evidence`는 해당 항목에 사용한 원문과 페이지다. 숫자가 없어 건너뛴 항목이나 규칙 교차 확인이 있어도 판정에 사용한 근거를 표시한다.

승인 직전 문서와 현재 ERP의 LOT·품목을 다시 대조한다. 조회 실패나 불일치 시 ERP 쓰기를 건너뛰고 각 작업의 `erp_result`와 감사 기록에 실패 사유를 남긴다.

## 영향 범위 응답 예시

```json
{
  "batch_no": "R-2411-07",
  "item": "RD-80",
  "modules": ["JM3-2428-2", "JM3-2428-3", "JM3-2428-4", "JM3-2429-2", "JM3-2429-3", "JM3-2429-4"],
  "robots": [
    {"serial_no": "RA6-26-0278", "status": "출하", "customer": "세종오토부품(가상)"},
    {"serial_no": "RA6-26-0279", "status": "재고"}
  ]
}
```

## 승인 시 ERPNext에 반영하는 것 (12/10 확인)

LOT 불합격 변경 요청(예: CR-1041)을 승인하면:

1. `PUT /api/resource/Batch/{batch_no}` `{"disabled": 1}` → 이후 이 LOT는 생산·출고에 쓸 수 없음 (확인함)
2. `POST /api/resource/Comment` 로 LOT에 기록 남기기: 변경 요청 번호, 근거 문서, 측정값 (확인함)

주의: 입고 때 이미 품질검사가 붙은 입고 건에는 품질검사를 하나 더 만들 수 없습니다. 그래서 불합격은 "LOT 사용 중지 + 기록"으로 반영합니다.

## ERPNext에서 읽는 것

| 필요한 정보 | ERPNext API |
| --- | --- |
| 품목 | `GET /api/resource/Item/{code}` |
| LOT | `GET /api/resource/Batch/{batch_no}` |
| 정방향 추적 | `POST /api/method/frappe.desk.query_report.run` 리포트 `Serial No and Batch Traceability`, `traceability_direction: Forward` |
| BOM | `GET /api/resource/BOM/{name}` |

## 에이전트 도구 → 백엔드 API

| 도구 (`agent/erp_copilot_agent/tools.py`) | 호출 API |
| --- | --- |
| `read_document` | `GET /documents/{id}` |
| `find_item` | 백엔드 품목 검색 (예정) |
| `get_batch` | `GET /batches/{batch_no}` |
| `trace_batch_forward` | `GET /batches/{batch_no}/impact` |
| `create_change_request` | `POST /change-requests` |


## 구현 현황 (12/11)

| 메서드 | 경로 | 하는 일 | 상태 |
| --- | --- | --- | --- |
| GET | `/agent/status` | LLM 켜짐 여부, 모델 이름 | 구현됨 |
| GET | `/agent/samples` | 예시 성적서 목록 | 구현됨 |
| POST | `/agent/runs` | 성적서(`file` 또는 `sample`) → 에이전트 실행, 승인 대기에서 멈춤 | 구현됨 |
| GET | `/agent/runs/{run_id}` | 실행 단계·추출값·근거·판정·영향 | 구현됨 |
| GET | `/change-requests` | 변경 요청 목록 | 구현됨 |
| POST | `/change-requests/{id}/approve` | `{by, reason}` → 승인, ERPNext 반영(LOT 사용 중지 + 댓글) | 구현됨 |
| POST | `/change-requests/{id}/reject` | `{by, reason}` 사유 필수 | 구현됨 |
| GET | `/audit-logs` | AI·사람이 한 일 기록 | 구현됨 |
| GET | `/auth/mode` | 로그인 기능 켜짐 여부, 승인 역할 | 구현됨 |
| POST | `/auth/login` | `{usr, pwd}` → ERPNext 계정 확인 후 토큰 (AUTH_MODE=erpnext) | 구현됨, 기본 꺼짐 |
| GET | `/agent/runs/{id}/document` | 원본 PDF | 구현됨 |
| GET | `/eval/results` | 평가 결과 | 구현됨 |
| GET | `/quality/inspections` | 입고 검사 이력 (공급사 품질 이력 화면) | 구현됨 |
| GET | `/batches?disabled=true` | 사용 중지된 LOT 목록 (대시보드) | 구현됨 |
| GET | `/eval/history` | 추출기 개선 기록 (세트별 점수) | 구현됨 |

에이전트 흐름(LangGraph, 순서 고정): 문서 읽기 → 값 추출(LLM, 꺼지면 규칙) → 판정(코드) → ERP 조회·영향 분석 → 변경 요청 → `interrupt`로 승인 대기 → ERP 반영/거절.
승인 대기 상태는 `backend/data/agent_checkpoints.db`에 저장돼 서버를 다시 켜도 이어집니다.
LLM이 문서에 없는 값을 내면(근거 줄을 못 찾으면) 그 값은 판정에 쓰지 않고 "판정 불가"가 됩니다.

## 문서 역추적과 업무 지원

| 요청 | 동작 | 유의점 |
|---|---|---|
| GET /search?q=검색어 | 통합 검색 결과에서 역추적이 가능한 항목을 trace로 표시 | 권한과 조회 범위 안에서만 반환 |
| GET /trace/origins?kind=제품&name=RA6-26-0278 | 경로별 LOT, 투입품, 출하, 문서 번호와 고정할 노드 반환 | limited는 일부 결과, unavailable은 근거를 확인할 수 없었던 항목 |
| POST /agent/compare | multipart의 file과 선택 입력 kind(order 또는 receipt), number를 받아 원문과 ERP의 항목별 차이 반환 | 오류는 422, 파일 미보관, 운영 환경은 처리자·대상·집계 기록 |
| POST /agent/chat | mode가 guide이면 업무 안내서 검색, erp이면 ERP 조회, general이면 로컬 대화, auto이면 목적에 따라 선택 | 기존 줄 단위 JSON 응답 유지 |
| GET /eval/validation | 평가 요약 파일이 있을 때 세트별 점수, 처리 시간, 교차 확인 불일치와 오답 반환 | 시연 전용, 미생성 시 null |

### 스캔 및 구매 조회

| 호출 | 입력 | 결과와 한계 |
| --- | --- | --- |
| POST /agent/scan | multipart의 file 필드에 8MB 이내 PDF, JPEG 또는 PNG | 최대 5쪽. 쪽별 JPEG 미리보기, 인식 문장, 위치, 확인 권장 표시, 다른 번호 후보. 인식기 미설치 또는 사용 중이면 503 |
| POST /agent/scan/review | JSON의 kind, pages, confirmed, 선택적인 number | 종류는 inspection, order, receipt 중 하나. 모든 쪽의 교정문과 확인값 true가 필요하다. 수치 비교 또는 ERP 구매 대조만 수행 |
| POST /agent/chat | auto 또는 erp 모드에서 발주서나 입고 전표 번호 하나 | purchase 필드에 kind와 name을 반환한다. 검토 메모는 미발송 초안이다. 누계, 단위 또는 연결이 맞지 않으면 발주 잔량 계산을 보류한다 |

스캔 응답은 캐시하지 않는다. 교정문은 사용자가 제출한 내용이며 원본과 동일한지 서버에서 보증하지 않는다. 검토 경로에서 정식 검사나 변경 요청을 생성하지 않는다. 사내 모드에서는 인증과 ERP 세션 권한을 적용하고 감사 기록에 처리자, 문서 종류와 건수 정보를 남긴다.

[전체 검증](p0-p1-validation.md)과 [구매 대조 예제](p2-validation.md)를 참고하세요.
