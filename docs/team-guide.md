# ERP Copilot 팀 시작 가이드

[코드 받기 · dev](https://github.com/importyuminasyum/erp-copliot/tree/dev) · [팀 채팅용 공지](team-message.md) · [팀원 자료와 NIST 실습](team-data.md) · [팀 공유 ZIP](presentation/ERP-Copilot-Team.zip) · [설치와 분담 안내서 2쪽](presentation/ERP-Copilot-Team-Guide.pdf) · [발표자료 10장](presentation/ERP-Copilot-Team.pptx) · [시범 도입 안내서 3쪽](presentation/ERP-Copilot-Pilot-Guide.pdf) · [업무 분담표](tasks.csv) · [피드백 양식](feedback.csv)

ERP Copilot은 회사에서 쓰는 ERP를 유지하면서 **부서 간 문서 흐름을 보여 주고 AI로 근거와 다음 업무를 확인하는 사내 프로그램**입니다. 현재 ERPNext에 연결하며 열람·변경 권한은 ERP 계정을 기준으로 확인합니다. 업무 흐름도와 AI 에이전트는 각각 사용할 수 있고, 같은 문서를 선택해 질문을 이어갈 수도 있습니다.

**처음이라면** 아래에서 코드를 받은 뒤 ① 저장본으로 고객을 찾아보세요. 부서별 인계와 AI 답변을 검토하려면 ② 시연 ERP로 바로 시작해도 됩니다. 발표만 준비한다면 위의 PowerPoint와 PDF를 내려받아 [5분 발표 진행안](#talk)을 보세요.

## 이번에 달라진 점

[PR #6](https://github.com/importyuminasyum/erp-copliot/pull/6)에서 2D와 3D에 **문서 진행**을 추가했습니다. 어느 부서에 처리할 일이 남았는지 보고, 기한을 넘긴 배정과 변경 요청을 열어 근거를 확인할 수 있습니다. [저장본에서 지연 두 건 확인하기](#progress)

팀 공유 ZIP에는 발표자 노트가 있는 PPTX, 설치와 분담 안내서, 시범 도입 안내서, 팀 공지, 5분 진행안, 업무 분담표와 피드백 양식이 들어 있습니다. 프로그램은 아래 안내에 따라 Git에서 받습니다.

### 함께 사용할 기존 기능

2026년 12월 22일 [기능 PR #4](https://github.com/importyuminasyum/erp-copliot/pull/4)에서 기존 LOT 추적과 성적서 검사에 직원별 업무 홈, 부서 검색, 근거 문서 확인과 운영 기록을 연결했습니다.

| 직원이 확인할 일 | 이번 버전에서 확인하는 방법 |
| --- | --- |
| 오늘 인계받은 일은 무엇인가요? | 가상 회사의 5개 부서, 7개 계정 중 하나를 선택합니다. **내 업무**에서 배정된 일과 처리 중인 문서를 구분하고 **AI에게 오늘 할 일 묻기**로 우선순위와 근거를 확인합니다. |
| 이 답변을 어떤 문서로 확인하나요? | 품번·작업 지시·발주·검사·출하 번호로 검색하거나 AI 답변에서 해당 문서의 **흐름도**를 엽니다. 연결된 전표와 열람 가능한 ERP 인쇄본을 대조합니다. |
| 내 일을 끝내면 ERP의 무엇이 바뀌나요? | **배정 완료**는 선택한 내 할 일(ToDo) 한 건을 닫습니다. 연결된 발주서의 마감은 별도 절차입니다. **내 완료 내역**에서 처리 결과를 확인합니다. |
| 누가 변경을 승인하고 확인하나요? | 사내 Docker는 기본적으로 ERP 조회 전용이며 등록자와 승인자를 분리합니다. 권한이 있는 담당자는 **감사 기록 → 운영 보고서**에서 처리 결과와 CSV를 확인합니다. |

기존 **2D·3D 가시화**에서는 원본을 열어 둔 채 공급사·LOT·제품·고객의 영향 경로를 고정할 수 있습니다. **AI 에이전트**는 부서나 연결선의 근거와 확인이 필요한 문서를 설명합니다. 성적서의 판정은 추출한 값과 규격을 코드로 비교합니다.

## 코드 받기

저장소에 접근할 수 있는 GitHub 계정과 [Git](https://git-scm.com/downloads), [Node.js 24](https://nodejs.org/en/download)를 준비합니다. 아래 명령은 터미널 또는 PowerShell에서 실행합니다. 폴더 이름은 저장소 표기 그대로 `erp-copliot`입니다.

**처음 받는 경우**

```sh
git clone --branch dev https://github.com/importyuminasyum/erp-copliot.git
cd erp-copliot
```

**이미 받은 경우**에는 기존 폴더에서 `git status`를 확인하세요. 작업 중인 변경은 본인 브랜치에 먼저 보관한 뒤 아래 명령을 실행합니다.

```sh
git fetch origin
git switch dev
git pull --ff-only origin dev
```

로컬에 dev가 없으면 `git switch --track origin/dev`로 만드세요. 갱신 중 이력이 갈라졌다면 [기여 방법](../CONTRIBUTING.md)을 확인하세요. 이후 명령은 모두 `erp-copliot` 폴더에서 실행합니다.

## ① 저장본에서 인계 지연과 출하 고객 확인하기

```sh
npm --prefix frontend ci
npm --prefix frontend run dev:replay
```

[시연 재생 모드 열기](http://localhost:5174/) · 종료는 `Ctrl+C`입니다. Windows에서 실행 정책 오류가 나면 `npm` 자리에 `npm.cmd`를 사용하세요. 이 모드는 동봉된 자료를 사용합니다. 로그인과 실시간 AI 질문은 ②에서 확인합니다.

<a id="progress"></a>
### 발표 3~4장과 같은 화면 확인하기

1. **업무 홈 → 부서별 흐름도**에서 시연 예시 `R-2412-03`을 선택합니다. **문서 진행**에서 빨간 **지연 1건**을 눌러 해당 항목을 선택합니다. 오른쪽에서 작업 지시 번호와 배정 기한을 대조합니다.
2. **3D 보기**로 바꾸고 같은 기한과 지연 일수가 유지되는지 확인합니다. 이어서 `R-2411-07`을 선택해 고객 클레임을 확인합니다. **진행 근거**를 누르면 지연 외의 업무도 볼 수 있습니다.

| 가상 LOT | 인계한 부서와 받은 부서 | 문서 | 배정 기한 | 2026년 12월 22일 기준 |
| --- | --- | --- | --- | --- |
| R-2412-03 | 설계 → 생산 | 작업 지시 MFG-WO-2026-00003 | 12월 21일 | 인계 1일 지연 |
| R-2411-07 | 영업 → 서비스 | 고객 클레임 SER-WRN-2026-00001 | 12월 20일 | 인계 2일 지연 |

배정 기한 당일은 **오늘까지**로 표시합니다. 처리하지 않은 업무는 다음 날부터 지연으로 셉니다. 이 기한은 담당자에게 배정한 업무의 기한입니다. 전표 마감일과 설계 변경의 생산 적용 여부는 따로 확인합니다. 실시간 사내 화면에서는 ERP 계정이 열람할 수 있는 문서와 본인의 미완료 배정만 대조합니다. 조회가 제한된 업무의 완료 여부는 알 수 없습니다.

### 발표 8장의 승인 예시

Copilot 변경 요청을 등록한 지 6일이 지났다고 가정합니다. 사내 승인 기한을 비워 두면 **승인 대기 6일**, 4일로 정하면 **승인 2일 지연**입니다. 기한 당일인 요청은 **승인 오늘까지**로 표시합니다. 4일은 [판정 테스트](../frontend/tests/document-progress.test.mjs)의 예시입니다. 저장본은 가상 기한 3일을 사용하고 사내 Docker의 `INTERNAL_APPROVAL_DAYS`는 기본값이 비어 있습니다. [설정 방법](../deploy/internal/README.md) · [직원 안내](employee-inbox.md)

### 출하 고객과 원본 추적하기

1. **2D 흐름도 열기 → 전체 문서 보기 → QC-2412-003 → 원본 보기**를 선택합니다. 성적서를 오른쪽에 두고 LOT `R-2411-07`에서 출하 고객까지 따라간 뒤 3D로 바꿔 봅니다.
2. **로봇 두 대 중 고객이 확인되는 제품은 어느 쪽인가요?** `RA6-26-0278`은 세종오토부품(가상)까지 이어집니다. `RA6-26-0279`는 출하 기록이 없어 현재 위치를 따로 확인해야 합니다.
3. **업무 홈 → 부서별 흐름도 → 구매**에서 입고 전표의 발주서 칸을 확인합니다. 참조가 비어 있으면 앞 단계 구매 요청까지 추적하기 어렵습니다. 문서 미작성과 조회 제한은 구분합니다.
4. **시연 · 문서 연결 완료**(`R-2412-03`)에서 **설계와 생산 사이의 선**을 누릅니다. 도면, 설계 변경 통지 `ECN-2612-007`과 생산 실적이 같은 품번으로 이어지는지 봅니다.

실선은 ERP 기록에 따른 연결이고 점선은 원문 대조가 필요한 연결입니다. 화살표는 참조 방향을 표시합니다. 설계 변경 요청(ECR)을 거쳐 변경 통지(ECN)가 나오면 **생산 시점까지 같은 품번에서 승인 후 배포 메일을 발송한 최신 ECN**과 실제 생산 기록을 비교합니다. 배포 증빙이 부족하면 판단을 보류합니다. 반도체 ECN 예제와 위 로봇 LOT는 서로 다른 가상 사례입니다.

## ② 부서별 로그인과 AI 브리핑 체험하기

[Python 3.12](https://www.python.org/downloads/)와 [Docker Desktop](https://www.docker.com/products/docker-desktop/)을 추가로 설치하고 로컬 Docker를 실행하세요. Windows에서는 Linux 컨테이너를 사용합니다. 첫 실행 때 인터넷으로 패키지와 ERPNext 이미지를 내려받습니다.

**간편 실행**은 Mac에서 `scripts/showcase.command`, Windows에서 `scripts\showcase.bat`을 실행합니다. 터미널을 사용한다면 아래에서 본인 운영체제의 명령만 실행합니다.

**macOS 또는 Linux**

```sh
python3.12 -B scripts/showcase_setup.py --install
backend/.venv/bin/python scripts/showcase.py run --open
```

**Windows PowerShell**

```powershell
py -3.12 -B scripts\showcase_setup.py --install
.\backend\.venv\Scripts\python.exe scripts\showcase.py run --open
```

[부서 선택 화면](http://127.0.0.1:18250/)에서 **구매 담당자**를 선택합니다. 시연 계정은 비밀번호 입력 없이 열립니다. 다른 역할을 보려면 먼저 로그아웃하세요.

| 순서 | 직접 해 볼 일 | 확인할 내용 |
| --- | --- | --- |
| 1 | **업무 홈 → 내 업무** | 첫 설치의 구매 담당자는 배정 1건과 미처리 1건이 보입니다. 이전에 처리했다면 건수가 달라집니다. |
| 2 | **AI에게 오늘 할 일 묻기 → 보내기** | 답변의 문서 번호가 홈에 있는 발주와 일치하는지 확인합니다. |
| 3 | 발주 번호 옆 **흐름도 → ERP 원본 보기** | 발주와 연결된 입고 전표를 대조해 받은 수량과 잔량을 확인합니다. 홈에서 **구매 · 발주서**로 `PUR-ORD`를 검색해 다시 찾을 수 있습니다. |
| 4 | **품질 승인자**로 전환 후 **2D 흐름도 열기** | `R-2412-03`을 3D로 전환합니다. 설계는 품번 `JM-3`, 생산은 작업 지시, 영업은 출하 고객을 각 계정으로 확인합니다. |

- **다시 시연하려면** 배정 완료 확인 창에서 **취소**하세요. 확정하면 가상 ERP에 저장됩니다. 역할 선택 기능은 개인 PC의 가상 회사 전용입니다. 실제 계정이나 문서를 넣거나 외부에 공개하지 마세요.
- **모델 없이도** 오늘 할 일과 문서 질문에 ERP 조회 결과와 규칙을 사용합니다. 일반 대화는 [Ollama와 qwen3.5:4b](../README.md#model)를 시작 전에 준비합니다.
- **자동 점검과 종료**는 [시연 실행 안내](showcase.md)를 참고하세요. Chrome이 있으면 두 번째 터미널에서 `backend/.venv/bin/python scripts/showcase.py check`로 일곱 역할을 점검합니다. 원래 터미널에서 `Ctrl+C`를 누르고 `backend/.venv/bin/python scripts/showcase.py stop`으로 시연 ERP도 중지합니다. 데이터는 유지됩니다. Windows에서는 위의 가상환경 Python 경로를 사용하세요.

## 어디까지 검증했나

[시범 운영 검증 기록](pilot-verification.md)의 가상 ERPNext 결과입니다. 7개 계정의 첫 설치 합계는 열린 배정 8건, 미처리 4건입니다. 같은 문서를 여러 직원이 받을 수 있습니다. 인쇄 가능한 19개 단계에서 문서 번호를 대조했습니다. 별도 시험 ERP에서 본인 승인 차단, 타인 승인 후 LOT 사용 중지, 중복 반영 방지와 감사 기록 8건의 집계 일치를 확인했습니다.

가상 성적서 44건에서 규칙과 로컬 모델 교차 확인 모두 위험 오답이 0건이었습니다. 새 양식의 정확도와 실제 회사의 권한은 별도로 검증해야 합니다. macOS에서 시연했으며 Windows 실기 설치는 첫 검증 과제입니다. 사내 환경은 [배포 안내](../deploy/internal/README.md)와 [준비 점검표](internal-readiness.md)를 사용합니다.

## 다음 작업과 분담 제안

[업무 분담표](tasks.csv)에서 작업 번호를 골라 담당자·검토자·기한을 합의하고 결과 링크를 남깁니다. 현재는 모두 모집 중입니다. 설치와 권한 대조를 먼저 시작하고, A와 D는 평가 전에 기대 결과를 합의합니다. B는 저장본에서 고객 추적부터 시작할 수 있습니다.

| 순서 | 역할 | 첫 결과물 |
| --- | --- | --- |
| 우선 | E · Windows 설치와 회귀 검증 | 새 PC에서 저장본 실행, 부서별 로그인, 구매 브리핑, 재시작까지의 기록 |
| 우선 | C · ERP 계정과 권한 | 동일 전표에 대해 ERP와 홈·흐름도·AI·원본·감사 화면을 대조한 표 |
| 다음 | A · 현업 규칙과 설계 변경 | 승인·메일 발송·생산 시점과 배포 증빙에 따른 ECN 적용 기준표 |
| 다음 | D · AI와 성적서 평가 | 처음 보는 가상 양식의 정답지와 규칙·로컬 모델별 오류 및 처리 시간 |
| 다음 | B · 화면과 사용성 | 신규 사용자의 인계 지연 찾기, 고객 추적과 발주 잔량 확인 시간, 막힌 지점과 개선안 |
| 마무리 | F · 발표와 시연 | 검증 결과, 남은 과제, 연결이 끊겼을 때의 대체 화면을 포함한 5분 리허설 |

A와 D가 함께 확인할 [NIST 검사 그룹 117 실습](team-data.md)도 준비했습니다. 같은 번호가 Plate와 Cover에서 각각 쓰이므로 원본 파일을 구분합니다. 이 자료는 현재 앱과 별도로 검토합니다.

세 명이라면 **E+B**(설치·화면), **C+A**(권한·업무 규칙), **D+F**(AI 평가·발표)로 묶어 시작할 수 있습니다. 실제 회사 자료는 승인된 범위에서만 대조하고 공유 파일에는 가상 문서와 익명화된 결과만 남깁니다.

### 피드백과 코드 제출

- [피드백 양식](feedback.csv)에 문제당 한 줄을 추가합니다. P0은 권한 노출·잘못된 판정·실행 중단, P1은 업무 판단이나 탐색 방해, P2는 편의 개선으로 제안합니다. 확인하지 못한 항목은 **미검증**으로 남깁니다.
- 새 작업은 최신 `dev`에서 시작합니다. 예를 들어 Windows 설치 문서는 `git switch -c docs/windows-showcase`로 분기합니다. 변경 파일만 커밋한 뒤 [영역별 테스트](../CONTRIBUTING.md)를 실행하고 `git push -u origin HEAD`로 올립니다. PR 대상은 **dev**입니다.
- PR에는 작업 번호, 사용한 가상 계정·문서, 기대 결과, 실제 결과, 재현 방법과 테스트 결과를 남깁니다. 비밀번호, 실제 전표, 개인 설정과 세션 정보는 제외합니다.

```text
작업 번호 / 우선순위
운영체제 / 커밋 / 실행 모드 / 역할
가상 문서 번호 또는 LOT / 클릭 순서
기대한 결과와 근거 / 실제 결과
업무에 미친 영향 / 개선안 / 재확인 결과
```

<a id="talk"></a>
## 5분 발표 진행안

[PowerPoint 10장과 발표자 노트](presentation/ERP-Copilot-Team.pptx) · [시범 도입 안내서 PDF](presentation/ERP-Copilot-Pilot-Guide.pdf)

| 시간 | 슬라이드 | 발표자가 보여 줄 내용 |
| --- | --- | --- |
| 0:00~0:35 | 1~2 | 재검사 불합격 LOT에서 출하 고객을 찾습니다. 두 제품 중 한 대에만 출하 기록이 있습니다. |
| 0:35~1:25 | 3~4 | 저장본의 설계에서 생산으로 넘어간 작업 지시와 영업이 서비스에 넘긴 고객 클레임을 보여 줍니다. 기한 당일과 1일, 2일 지연을 비교합니다. |
| 1:25~2:05 | 5~6 | 입고 전표의 발주 번호 누락과 설계 변경 승인 후 배포 메일 발송 여부를 설명합니다. |
| 2:05~3:15 | 7 | 구매 담당자 홈에서 AI에게 오늘 할 일을 묻고 발주와 입고 수량을 원본과 대조합니다. 연결이 어려우면 시범 도입 안내서 2쪽을 엽니다. |
| 3:15~3:50 | 8 | 승인 대기 6일인 예시로 기한 미설정과 4일 설정을 비교합니다. 기한이 오늘인 건은 지연에서 제외합니다. |
| 3:50~4:30 | 9 | 시험 ERP에서 본인 승인 차단, 다른 승인자의 반영과 감사 기록을 확인한 결과를 소개합니다. |
| 4:30~5:00 | 10 | Windows 설치와 권한 확인을 맡을 E와 C부터 첫 결과물과 검토자를 정합니다. |

발표 중에는 배정 완료, 실제 승인, 메일 발송을 진행하지 않습니다. 저장본과 실시간 시연을 구분해 소개합니다.

## 클릭 한 번을 코드에서 따라가기

경로는 소스의 erp-copliot 폴더 기준입니다.

| 작업 위치 | 처음 열 파일 | 책임과 확인 포인트 |
|---|---|---|
| 개인 업무와 인계 | frontend/src/Inbox.tsx, InboxCompletion.tsx, backend/app/home.py, assignment_actions.py | 계정별 배정, 초안과 완료 요청을 확인합니다. |
| 부서 검색과 원본 | frontend/src/WorkStart.tsx, WorkCaseView.tsx, backend/app/search.py, workcase_original.py | 선택 문서부터 열람 가능한 원본까지 확인합니다. |
| 시연 로그인과 운영 기록 | scripts/showcase.py, frontend/src/ShowcaseLogin.tsx, PilotReport.tsx, backend/app/pilot_report.py | 시연 전용 계정 선택과 감사 권한별 보고서를 확인합니다. |
| 시작 화면과 질문 | frontend/src/InternalHome.tsx, ChatView.tsx, FlowQuestion.tsx | 사내 홈, 일반 채팅, 선택 문서 질문을 구분합니다. |
| 문서 진행과 기한 | backend/app/flow_progress.py, frontend/src/progressModel.ts, frontend/src/DocumentProgress.tsx | 미완료 배정과 전표를 대조하고, 기한 당일과 지연 표시가 2D와 3D에서 일치하는지 확인합니다. |
| 흐름과 상세 | frontend/src/FlowView.tsx, ProcessOverview.tsx, FlowSpace.tsx, FlowInspector.tsx | LOT와 문서 선택을 유지하고 2D, 3D, 상세 패널을 전환합니다. |
| 부서별 시각화 | frontend/src/departmentModel.ts, DepartmentMap.tsx, department-map.css | 문서를 부서로 묶고 출발, 도착, 연결 강도가 같은 선을 모읍니다. |
| 부서 설명 | frontend/src/DepartmentBrief.tsx, api.ts | 선택이 바뀌면 이전 요청을 취소합니다. 저장본은 실시간 질문을 보내지 않습니다. |
| 서버 입구 | backend/app/main.py, backend/app/agent/chat.py | POST /agent/chat에서 부서 범위를 분기하고 get_batch_flow로 다시 읽습니다. |
| 공통 데이터 | backend/app/flow/erpnext.py, model.py, builder.py | ERPNext에서 수집해 docs, links, missing, unavailable, actions를 만듭니다. |
| 근거와 추천 | backend/app/agent/department.py, recommend.py, llm.py | 부서별 누락과 권장 업무를 먼저 보여 줍니다. 필요할 때 로컬 모델이 점검 후보 번호만 고릅니다. |
| 설계 변경 | backend/app/flow/engineering.py, release_log.py, frontend/src/EngineeringView.tsx | 승인, 배포 시점과 생산 적용을 분리합니다. |
| 성적서와 승인 | backend/app/agent/graph.py, extract.py, rules.py, judge.py, backend/app/changes.py | 추출, 판정, 변경 제안과 실제 승인 처리를 분리합니다. |
| 권한과 원본 | backend/app/auth.py, access.py, backend/app/flow/original.py, docs/internal-mode.md | ERP 계정으로 조회 가능한 기록과 원본의 노출 범위를 확인합니다. |

같은 행에서 생략한 파일의 디렉터리는 앞 파일과 같습니다. 예를 들어 agent/chat.py의 전체 경로는 backend/app/agent/chat.py입니다.

### 부서 간 연결을 설명하는 요청 예시

~~~json
{"mode":"erp","lot":"R-2412-03","question":"업무 흐름을 설명해 주세요.","history":[],"department":{"team":"설계","to":"생산","strength":"strong"}}
~~~

부서만 고르면 department에는 team만 보냅니다. 서버가 양방향을 구분하고 같은 두 부서 사이의 강한 연결과 추정 연결도 구분합니다. 연결선의 근거 문서는 그 선에 연결된 양쪽 문서이며, 누락과 권장 업무는 해당 LOT의 양쪽 부서를 기준으로 합니다. 응답은 줄마다 JSON을 담은 스트림입니다. 첫 응답의 text, references, brief를 표시한 다음 필요한 경우 check와 router를 표시합니다. 마지막은 done입니다.

이 경로에서 로컬 모델에는 정해진 문서 종류와 점검 후보만 전달합니다. 모델이 ERP 수치나 판정을 작성하지 않습니다. 추천이 불가능하면 규칙을 적용합니다. 모델이 없어도 서버에서 조회한 사실과 근거 문서는 표시합니다. 저장본은 실시간 조회를 하지 않습니다. 클릭은 읽기 전용입니다.
