# ERP Copilot API

실행 중인 서버의 [API 문서](http://localhost:8001/docs)와 [라우트 정의](../backend/app/main.py)에서 요청 형식을 확인합니다.

## 자주 쓰는 API

| 메서드 | 경로 | 하는 일 |
| --- | --- | --- |
| GET | /health | 서버 상태 |
| GET | /search | 전체 ERP 자료 또는 부서별 시작 문서 검색 |
| GET | /home/inbox | 로그인 계정의 배정 업무와 미처리 문서 |
| GET | /auth/mode | 시연 또는 사내 환경과 인증 방식 |
| GET | /workcases/original | 현재 부서 업무 흐름의 문서 인쇄본 조회 |
| GET | /batches/{batch_no}/flow | LOT 기준 부서, 문서, 연결, 누락과 조회 제한 |
| GET | /batches/{batch_no}/flow/original | doc_id, number로 원본 조회 |
| GET | /batches/{batch_no}/impact | 모듈, 제품과 고객 영향 범위 |
| GET | /boms/{item_code} | 품목별 BOM 트리 |
| POST | /agent/chat | 채팅 및 흐름도 설명 |
| POST | /agent/runs | 성적서 검사 실행 |
| GET | /change-requests | 변경 요청 검색과 페이지 이동 |
| GET | /change-requests/summary | 열람 가능한 요청의 상태별 건수 |
| GET | /change-requests/{id} | 요청 한 건과 판정 근거 |
| GET | /audit-logs | 감사 기록 조회 |

## 변경 요청과 감사 기록 조회

- `GET /change-requests?filter=pending&target=Batch%2FR-2411-07&offset=0&limit=50`은 특정 LOT의 승인 대기를 조회합니다. `target`은 전체 값이 일치해야 합니다. `q`는 제목, 대상, 문서 번호의 일부를 찾으며 `q=%2312`는 요청 #12만 찾습니다.
- `filter`는 `pending`(승인 대기), `recovery`(부분 반영 또는 반영 확인 필요), `applied`(승인·반영)를 지원합니다. 생략하면 거절 등 다른 상태도 포함합니다. 권한을 확인한 뒤 대기·재확인 요청을 우선 배치하고 각 그룹은 요청 번호 내림차순으로 정렬합니다. `offset`의 기본값은 0이고 `limit`은 기본 100, 최대 101입니다.
- `GET /change-requests/summary`는 목록 페이지와 무관하게 현재 계정의 `pending`, `recovery`, `applied` 건수를 반환합니다. `GET /change-requests/12`는 요청이 없거나 열람할 수 없으면 404를 반환합니다.
- `GET /audit-logs?request_id=12`는 요청 번호와 검사 실행 ID로 연결된 원본 등록·열람 요청·삭제 및 처리 기록 중 최근 200건까지 반환합니다. 다른 요청은 같은 LOT여도 제외합니다. 사내 모드에서는 감사 권한이 필요합니다.

## 문서 진행 현황

`GET /batches/{batch_no}/flow`와 `GET /workcases/flow`가 반환하는 `progress`에는 서버 업무일 `today`, 범위 `scope`, 미완료 배정 `tasks`, 제한 여부 `limited`, 조회 실패 시 `error`, 변경 요청의 선택적 기한 일수 `approval_days`가 있습니다. 사내 모드는 `personal`, 공용 개발 모드는 `documents`입니다. 저장본 전용 `example`은 화면에서만 사용합니다.

- `tasks`는 문서 종류 `kind`와 문서 번호 `number`로 연결합니다. `handoff`, 확인 가능한 부서 `from_team`·`to_team`, 기한 `due`를 제공합니다. 계정 식별자와 배정 설명은 포함하지 않습니다.
- 현재 ERP 계정에 배정된 열린 ToDo의 목록과 원문, 참조 전표의 목록과 원문을 확인합니다. 한 번에 최대 32건을 확인하며 초과하면 `limited`를 켭니다. 참조 번호가 긴 경우 개인 미완료 목록에서 같은 제한을 적용하고 종류와 번호를 다시 대조합니다.
- 부서별 첫 단계의 `approval_pending`은 취소되지 않은 원본의 `workflow_state`가 `Pending Approval`, `Awaiting Approval`, `승인 대기` 중 하나일 때만 제공합니다. 변경 요청의 승인 기한은 이 전표에 적용하지 않습니다.

## 업무 홈

`GET /home/inbox`는 로그인 세션에서 사용자를 결정합니다. 사용자 ID나 부서를 지정할 필요가 없습니다. 사내 모드와 전용 부서 선택 시연은 `scope=personal`, 공용 시연은 `scope=shared`입니다. `today`는 업무 서버의 기준일이며 개인 업무 브리핑도 이 날짜를 사용합니다. `teams`와 `can_review`는 현재 계정의 부서와 검토 안내에 사용합니다. 실제 변경 요청에 대한 승인은 승인 API가 다시 확인합니다.

- `sections.assignments`는 본인에게 배정된 열린 ToDo를 최대 12건 확인합니다. 다섯 부서의 지원 문서 중 목록과 원본을 모두 볼 수 있는 문서만 묶습니다. 다른 배정자가 있으면 `handoff`, 그 밖에는 `assigned`로 표시합니다. 배정자 부서가 확인될 때만 `from_team`을 제공합니다.
- `sections.pending`은 작성자가 본인인 작업 지시, 발주, 품질 검사, 출하 전표를 종류별 최대 4건씩 확인합니다. 미제출과 진행 중인 문서를 번갈아 조회하고, 진행 중인 생산과 입고 건은 잔량이나 입고율 근거가 있어야 표시합니다. 품목은 제출 절차가 없어 제외합니다.
- 두 영역의 `items`는 문서 분류와 번호, 상태, 근거, 기한, 우선순위, 권장 업무를 담습니다. `limited`는 열람 또는 지원 범위 제한, `more`는 조회 한도 초과, `error`는 영역별 조회 실패입니다. 한도가 적용될 때의 건수와 정렬은 조회 범위 기준입니다. ERP 세션이 만료되면 전체 요청이 401로 끝납니다.
- 변경 요청은 기존 `/change-requests`와 `/change-requests/summary`에서 별도로 조회합니다. 조회 요청은 원본과 배정을 변경하지 않습니다.
- `GET /home/inbox/page?section=assignments|pending`은 한 영역을 다시 읽습니다. `pending`은 `team`에 생산·구매·품질·영업 중 하나를 선택할 수 있습니다. 응답의 `next`를 같은 조건의 `cursor`로 전달하세요. 매번 권한과 업무 상태를 확인합니다. 목록이 바뀌면 첫 화면부터 새로고침하세요.
- `POST /home/assignments/complete`는 사내 로그인에서만 지원합니다. 개인 목록의 `team`, `number`, `todos` 중 한 건의 `todo_id`와 `version`, 명시적인 `confirmed=true`가 필요합니다. 원본·배정·버전을 확인한 뒤 ToDo 한 건만 완료하고 ERP 상태를 다시 확인합니다. 변경된 버전은 409로 거부합니다.
- `POST /home/assignments/check`는 같은 네 식별 필드를 받아 ERP 상태를 다시 확인합니다. 확인할 때는 `confirmed`를 보내지 않습니다. 응답이 불확실하면 완료 요청 재전송 전에 이 경로를 사용하세요.
- `GET /home/assignments/history`는 최근 30일 동안 본인이 완료를 요청했고 현재도 확인 가능한 최대 10건을 반환합니다. 감사 기록 전체 열람 권한은 부여하지 않습니다. [직원 안내](employee-inbox.md)를 참고하세요.
- `GET /audit-logs/pilot-report?days=7`은 사내 감사 담당자 전용입니다. `7` 또는 `30`일의 감사 이벤트 횟수를 집계하며 최근 200건 제한을 적용하지 않습니다. [해석 기준](pilot-report.md)을 참고하세요.

## 배포 모드

등록자와 승인자 분리를 켜면 `/auth/mode`에 `separate_approval=true`가 추가됩니다. 본인이 등록했거나 등록자를 식별할 수 없는 경우 해당 요청 정보에 `decision_restricted=true`가 표시되고 승인·거절·재반영은 403으로 거부됩니다. 이 값이 없어도 ERP 권한·부서와 조회 전용 정책은 별도로 확인합니다.

사내 ERP 조회 전용이면 `/auth/mode`와 로그인한 사용자 정보에 `erp_read_only=true`가 추가됩니다. 배정 완료와 변경 요청 승인·거절·재반영은 403으로 차단합니다. 문서 접수, 변경 제안, 내부 감사 기록은 계속 저장합니다.

전용 가상 회사 환경은 `/auth/mode`에 `showcase=true`를 추가합니다. `POST /api/showcase/login`은 로컬 전용 화면 서버에서만 제공하며 허용된 가상 역할 키를 일반 ERP 로그인으로 연결합니다. 사내 API나 사내 배포용 웹에는 이 경로가 없습니다.

## 부서별 업무 문서와 에이전트

- `GET /search?q=PUR-ORD&team=구매`는 문서 번호와 해당 업무의 관련 필드를 검색합니다. `q`는 2~80자이며 % 문자는 제외합니다. `team`을 생략하면 기존 12개 ERP 유형과 성적서도 찾습니다. 유형별 최대 5건을 반환하며 `limited`는 건수 제한, `unavailable`은 일부를 확인하지 못한 유형입니다. 사내 모드에서는 5개 부서 시작 문서를 목록과 원본에서 모두 확인한 경우에만 `items[].team`과 문서 번호 `name`을 반환합니다. [업무별 검색어](employee-inbox.md)를 참고하세요.
- `GET /workcases/documents?team=구매&q=PUR-ORD&offset=0`은 ERP에서 목록과 원본을 모두 열 수 있는 문서 번호를 `numbers`로 반환합니다. `q`는 문서 번호 검색어이며 최대 100자입니다. 원본 조회에서 제외한 항목이 있으면 `limited`가 참입니다. `more`가 참이면 현재 `offset`에 `page_size`(24)를 더해 다음 페이지를 조회합니다.
- `GET /workcases/flow?team=구매&number=PUR-ORD-2026-00001`은 `team`, `number`, `steps`, `progress`를 반환합니다. 설계는 품번, 생산은 작업 지시, 구매는 발주서, 품질은 검사 기록, 영업은 출하 전표 번호를 사용합니다.
- `GET /workcases/original`은 기준 문서의 `team`, `number`와 선택 단계의 `index`(0부터 시작), `kind`, `step_number`를 함께 받습니다. 개인 로그인 환경에서 현재 흐름과 ERP 인쇄 권한, 인쇄본의 문서 번호를 재확인합니다. 일치한 본문만 `print`에 반환하고 응답은 캐시하지 않습니다. 제출 전 검사처럼 인쇄가 허용되지 않는 단계는 제외합니다.
- 각 단계의 `via`는 연결 근거, `facts`는 확인된 값, `action`은 다음 업무입니다. `state`는 확인(`confirmed`), 검토 필요(`attention`), 미확인(`unknown`), 조회 제한(`limited`)을 구분합니다. 제한된 단계의 문서 번호는 반환하지 않습니다.

선택한 문서의 질문은 `POST /agent/chat`으로 보냅니다. `workcase`는 `mode`가 `erp` 또는 `auto`일 때 사용합니다. LOT, 선택 노드, 연결선, 검사 실행 ID와 함께 지정할 수 없습니다.

~~~json
{"mode":"erp","question":"입고 수량과 잔량을 알려줘","workcase":{"team":"구매","number":"PUR-ORD-2026-00001"},"history":[]}
~~~

서버는 질문마다 ERP 문서와 열람 범위를 다시 확인합니다. 읽기 전용 답변의 NDJSON 이벤트에서 `case_focus`는 근거가 된 단계의 배열 인덱스입니다. 0부터 시작하며 현재 문서의 흐름도에서만 사용합니다. ERP 원본 조회에 실패하면 기존 대화나 모델로 값을 보충하지 않습니다.

## 부서와 연결선 설명

POST /agent/chat에서 mode는 erp, history는 빈 배열로 보냅니다. 부서는 team만 지정합니다. 연결선은 to와 strength(strong 또는 weak)를 함께 지정합니다. focus_id, focus_number, run_id를 섞지 않습니다.

~~~json
{"mode":"erp","lot":"R-2412-03","department":{"team":"설계","to":"생산","strength":"strong"},"question":"업무 흐름을 설명해 주세요.","history":[]}
~~~

서버가 선택한 LOT의 문서와 연결을 다시 조회합니다. NDJSON 첫 응답의 text는 설명, references는 근거 문서, brief는 missing(누락), limited(조회 제한), tasks(권장 업무)를 담습니다. 필요한 경우 후속 응답에서 check와 router를 전달합니다. 마지막 응답에는 done이 들어갑니다. 조회 실패 시 error를 표시합니다. 이 경로는 ERP를 수정하지 않습니다.

## 에이전트 채팅

`POST /agent/chat`은 `question`(1~1500자), `mode`(auto, erp, guide, general), 선택한 `lot`과 `run_id`, 최근 `history`(최대 8개 메시지)를 받습니다. 응답은 한 줄에 JSON 하나인 NDJSON입니다. 분류한 경우 `router`를 먼저 보내고, `source`와 `lot`, 필요한 경우 `page`와 `document`를 전달합니다. `text` 조각을 차례로 이어 붙이며 `done`이 오면 종료합니다. 일반 대화에서 요청하지 않은 한자가 감지되면 `reset`으로 현재 답변만 비우고 한 번 다시 생성합니다. 처리 실패는 `error`로 전달합니다.

업무 흐름도 안에서 질문하는 경우 `mode`는 `erp`이며 `lot`과 `focus_id`를 함께 보냅니다. `focus_id`는 해당 LOT의 문서 ID 또는 영향 경로 노드 ID입니다. 묶음 문서 중 특정 전표를 선택한 경우 `focus_number`도 보냅니다. 이때 `run_id`는 사용하지 않습니다. 서버가 요청마다 해당 사용자의 흐름을 조회해 선택 항목과 전표의 소속을 확인합니다. 응답의 `references`는 현재 흐름에 연결된 문서의 `id`와 표시 번호 `number` 목록입니다. 근거가 있는 응답의 `answer_nodes`는 강조할 LOT, 제품, 고객의 ID 목록입니다. 문서만 근거일 때는 빈 목록이며 오류나 실행 거절 시에는 생략합니다. 화면은 현재 LOT의 노드와 문서 번호를 대조하고 확인된 연결선만 강조합니다. 별도 채팅의 `flow_scope`는 조회 유형을 나타내며 흐름도를 열 때 새로 읽은 자료로 표시 범위를 정합니다.

선택 항목의 질문은 읽기 전용이며, 시리얼에 직접 출하 기록이 없을 때는 같은 LOT의 다른 제품을 근거로 고객을 추정하지 않습니다.

자동 모드는 로컬 LoRA로 질문 종류를 선택하고, ERP 수치와 문서 인용은 서버가 조회한 기록으로 답합니다. 일반 대화는 로컬 Ollama에 전송합니다. 채팅에서 데이터 변경 및 승인은 지원하지 않습니다. 재생 모드에서는 실시간 채팅을 중지합니다.

## 시연용 업무 흐름과 변경 요청

- `GET /batches/{batch_no}/flow`의 `actions`는 해당 LOT의 입고 불합격 또는 근거가 확인된 재검사 불합격 요청이 있을 때만 반환한다. 단순 본문 언급이나 거절된 요청만으로는 조치를 권장하지 않는다.
- 업무 흐름의 `unavailable`은 ERP에서 조회할 수 없었거나 일부만 조회한 문서 종류다. 해당 건은 누락으로 세지 않는다. 별도 입고 행에서 실제로 빠진 연결은 `missing[].documents`에 해당 전표 번호를 표시한다.
- `outputs[].shipping_status`와 추적 제품의 `shipping_status`는 출하 확인(`shipped`), 조회한 기록 없음(`none`), 조회 제한(`restricted`)을 구별한다. 제한된 고객과 출하 번호는 반환하지 않는다.
- `docs[].rows`는 구매 요청·발주·입고의 관련 품목 행이다. 합계가 없으면 `received_qty`를 0으로 변환하지 않는다. `engineering[].proofs`는 [생산 시점의 실제 ECN 증빙](engineering.md)을 참조한다.
- `GET /eval/results`에는 새 평가부터 규칙 대체 건수(`fallbacks`), 캐시 사용 건수(`cached`), 개별 처리 시간(`cases[].seconds`)을 포함한다.
- `POST /agent/runs`의 검사 결과에서 문서 식별 근거 부족, ERP 대상 불일치, 중요 판정 충돌은 `outcome = 사람 확인 필요`로 종료한다. 보류 이유는 마지막 단계의 `detail`에 표시한다. 이때 변경 요청과 승인 대기는 생성하지 않는다.

각 수치 판정의 `checks[].evidence`는 해당 항목에 사용한 원문과 페이지다. 숫자가 없어 건너뛴 항목이나 규칙 교차 확인이 있어도 판정에 사용한 근거를 표시한다.

승인 직전에 LOT·품목·사용 중지 상태와 현재 재고·출하·고객·연결 경로를 다시 대조한다. 대상 불일치 또는 영향 조회 실패 시 ERP 쓰기를 건너뛰고 각 작업의 `erp_result`와 감사 기록에 사유를 남긴다.

- 최초 승인 시 `review_version`은 생략할 수 있다. 응답의 `status`가 `대기`이면 ERP에 반영하지 않았다. 변경된 근거는 `evidence.impact`, 직전 상태와 경로 차이는 `evidence.review`, 조회 시각은 `evidence.checked_at`에서 확인한다.
- 담당자가 변경 내용을 확인하면 `evidence.review.version` 값을 `review_version`으로 포함해 다시 승인한다. 이전 버전은 HTTP 409를 반환한다. 재조회 결과가 다시 바뀌면 새 버전으로 대기한다. 클라이언트는 응답 상태가 `승인·반영`일 때만 완료로 표시한다.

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

## 승인 시 ERPNext에 반영하는 작업

불합격 LOT의 변경 요청을 승인하면 현재 상태를 다시 조회하고 대상이 일치할 때 다음 작업을 진행한다.

1. `PUT /api/resource/Batch/{batch_no}`에 `{"disabled": 1}`을 전송한다. 이미 사용 중지된 LOT는 댓글만 제안할 수 있다.
2. `POST /api/method/frappe.desk.form.utils.add_comment`로 대상 LOT의 문서 화면에 판정 근거와 `[Copilot-{run_id}]` 표시를 남긴다. 사내 모드에서는 로그인한 ERP 계정으로 요청한다.

부분 반영 시 재처리는 `GET /api/method/frappe.desk.form.load.get_docinfo`로 같은 LOT의 댓글과 실행 표시를 대조한다. LOT를 다시 중지하거나 해제하지 않는다. 댓글을 확인할 수 없으면 재등록을 중단한다. [상태별 대응](internal-mode.md)을 참고한다.

## ERPNext에서 읽는 것

| 필요한 정보 | ERPNext API |
| --- | --- |
| 품목 | `GET /api/resource/Item/{code}` |
| LOT | `GET /api/resource/Batch/{batch_no}` |
| 정방향 추적 | `POST /api/method/frappe.desk.query_report.run` 리포트 `Serial No and Batch Traceability`, `traceability_direction: Forward` |
| BOM | `GET /api/resource/BOM/{name}` |

## 성적서 및 승인 API

| 메서드 | 경로 | 하는 일 | 상태 |
| --- | --- | --- | --- |
| GET | `/agent/status` | LLM 켜짐 여부, 모델 이름 | 구현됨 |
| GET | `/agent/samples` | 예시 성적서 목록 | 구현됨 |
| POST | `/agent/runs` | 성적서 PDF `file` 또는 시연 전용 `sample` → 검사 후 변경 제안이 있을 때 승인 대기 | 구현됨 |
| GET | `/agent/runs/{run_id}` | 실행 단계·추출값·근거·판정·영향 | 구현됨 |
| GET | `/change-requests` | 변경 요청 목록 | 구현됨 |
| GET | `/change-requests/summary` | 현재 계정의 대기·재확인·반영 건수 | 구현됨 |
| GET | `/change-requests/{id}` | 변경 요청 상세 | 구현됨 |
| POST | `/change-requests/{id}/approve` | `{by, reason, review_version?}` → 영향 재확인 또는 승인·반영 | 구현됨 |
| POST | `/change-requests/{id}/reject` | `{by, reason}` 사유 필수 | 구현됨 |
| POST | `/change-requests/{id}/recover` | 부분 반영·반영 확인 필요 상태에서 사유 `reason` 필수. 시연 인증이 꺼져 있으면 `by`도 필수 | 구현됨 |
| GET | `/audit-logs` | AI·사람이 한 일 기록 | 구현됨 |
| GET | `/auth/mode` | 로그인 기능 켜짐 여부, 승인 역할 | 구현됨 |
| POST | `/auth/login` | `{usr, pwd}` → ERPNext 계정 확인 후 토큰 (AUTH_MODE=erpnext) | 구현됨, 기본 꺼짐 |
| GET | `/auth/me` | 사내 모드에서 로그인한 계정·역할과 승인·감사 가능 여부 | 구현됨 |
| POST | `/auth/logout` | 사내 모드에서 현재 코파일럿 세션 종료 | 구현됨 |
| GET | `/agent/runs/{id}/document` | 원본 PDF | 구현됨 |
| GET | `/eval/results` | 평가 결과 | 구현됨 |
| GET | `/quality/inspections` | 입고 검사 이력 (공급사 품질 이력 화면) | 구현됨 |
| GET | `/batches?disabled=true` | 사용 중지된 LOT 목록 (대시보드) | 구현됨 |
| GET | `/eval/history` | 추출기 개선 기록 (세트별 점수) | 구현됨 |

에이전트 흐름(LangGraph, 순서 고정): 문서 읽기 → 값 추출(LLM, 꺼지면 규칙) → 판정(코드) → ERP 조회·영향 분석 → 변경 요청 → `interrupt`로 승인 대기 → ERP 반영/거절.
승인 대기 체크포인트는 데이터 폴더의 `agent_checkpoints.db`에 저장한다. 기본 시연 경로는 `backend/data`, 사내 모드는 `COPILOT_PRODUCTION_DIR`이다. 사내 모드의 ERP 세션이 종료되면 401, ERP에서 직접 조회를 거부하면 403, 접근 범위 밖 검사 기록을 요청하면 404가 반환될 수 있다.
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
