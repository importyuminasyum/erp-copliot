# ERP Copilot · Django + DRF + Vue 3 전환본 P2

기존 ERPNext 계정으로 업무 인계, 승인 지연, 문서와 출하 고객을 추적합니다. AI 에이전트가 문서와 실측 기록에 근거해 답하고 검사 결과를 설명합니다. 기본값은 **ERP 읽기 전용**입니다. 기존 시연본과 전환본은 코드 실행 경로, 세션, 감사 DB를 분리했습니다. 전환본은 기존 시연 서버 없이 실행할 수 있습니다.

[빠른 시작](#start) · [수동 설치](#manual) · [부서별 시연](#showcase) · [P2 검증 기록](P2-verification.md) · [회귀 테스트](#tests)

## 1. 처음 실행

<a id="start"></a>

### 로컬 계정으로 빠르게 시작

Git에서 받는 경우 P2까지 반영된 `feat/django-vue-p0` 브랜치를 사용합니다. 이미 저장소나 소스 ZIP이 있다면 압축을 모두 풀고 최상위 폴더에서 `cd portal`로 이동하세요. 전환본이 상위 `backend`와 `frontend`의 공통 모듈을 사용하므로 `portal` 폴더만 복사하면 실행되지 않습니다.

```sh
git clone --branch feat/django-vue-p0 --single-branch https://github.com/importyuminasyum/erp-copliot.git erp-copliot-django
cd erp-copliot-django/portal
```

Python 3.11과 Node.js 24, npm을 준비합니다. **이 문서의 이후 명령은 모두 `portal` 폴더 기준**입니다.

| 환경 | 첫 실행과 재실행 | 패키지 변경 또는 Vue 수정 후 |
| --- | --- | --- |
| macOS · Linux | `python3.11 start_local.py` | `python3.11 start_local.py --setup` |
| Windows PowerShell | `py -3.11 start_local.py` | `py -3.11 start_local.py --setup` |

첫 실행은 인터넷을 통해 Python과 npm 의존성을 설치하고 Vue를 빌드합니다. DB를 만들고 실측 데이터를 적재한 뒤 터미널에서 개인용 로컬 계정을 생성합니다. 이메일은 생략할 수 있습니다. 입력한 암호는 화면에 표시되지 않습니다. [로컬 업무 공간](http://127.0.0.1:18350/)에 로그인합니다.

기본 실행은 **NIST 실측 전용**입니다. **전체 흐름**에서 2D와 3D를 전환하고 상단의 **3D 흐름**으로 바로 이동할 수 있습니다. 부품별 초도·입고 검사 원본과 가공 파일 집계를 구분합니다. 가공 이벤트와 검사 시리얼 사이의 연결은 추정하지 않습니다. 검토 게시판은 빈 상태로 시작하며 AI 에이전트에 ‘Plate 초도 검사’나 ‘가공 파일 집계’를 입력해 결과를 확인할 수 있습니다. 종료는 `Ctrl+C`입니다.

- `start_local.py`는 NIST 전용 DB를 사용합니다. 이전 설치를 갱신할 때는 서버를 종료한 뒤 `--setup`을 사용하세요.
- 기존 부서별 간편 로그인만 유지하려면 전용 시연 ERP가 실행 중인 컴퓨터에서 `python3.11 start_local.py --showcase-login`을 실행하세요. Windows는 `py -3.11 start_local.py --showcase-login`을 사용하세요. 인증만 시연 ERP를 이용하고 ERP 업무 조회, 가상 ECN, 공통 진행 목록, 예시 글과 기존 활동 이력은 불러오지 않습니다.
- 일반 로컬 로그인은 `.state/nist-local`, 부서 선택 로그인은 `.state/nist-showcase`에 데이터를 저장합니다. 두 환경 모두 기존 DB를 그대로 보존합니다.
- 포트 18350을 다른 서버가 쓰면 실행 명령에 `--port 18351`을 붙이고 [18351](http://127.0.0.1:18351/)을 여세요. 부서 선택 시연은 18350에서만 동작합니다.
- 설치 중 연결이 끊기거나 수정한 Vue 화면이 보이지 않으면 `--setup`으로 다시 설치하고 빌드하세요. Windows에서 `npm.ps1` 실행이 제한되면 수동 명령에 `npm.cmd`를 사용하세요.
- 암호를 잊은 경우 macOS와 Linux에서는 `.venv/bin/python manage.py changepassword 계정명`, Windows에서는 `.\.venv\Scripts\python.exe manage.py changepassword 계정명`을 사용하세요. NIST 전용 로컬 계정은 아래의 `PORTAL_NIST_ONLY=1` 설정을 적용한 상태에서 실행하세요.

<a id="manual"></a>

### 수동 설치

이미 빠른 시작을 마쳤다면 다음 설치 단계는 생략합니다. 수동으로 설치할 때는 새 터미널에서 기본 local 모드를 사용합니다. 이미 NIST 전용 계정이 있는 경우 계정 생성은 생략하세요.

#### macOS 및 Linux

```sh
export PORTAL_NIST_ONLY=1
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm --prefix web ci
npm --prefix web run build
python manage.py migrate
python manage.py load_nist
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:18350 --noreload
```

#### Windows PowerShell

```powershell
$env:PORTAL_NIST_ONLY="1"
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py load_nist
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:18350 --noreload
```

[로컬 업무 공간](http://127.0.0.1:18350/)에 방금 만든 계정으로 로그인합니다. 가상 업무·예시 게시글은 적재하지 않습니다. NIST 적재 명령은 기존 실측값을 덮어쓰지 않습니다.

수동 재실행 시에도 같은 환경 변수를 지정한 뒤 서버를 실행하세요. 화면을 수정했다면 web 빌드를 갱신합니다. Django가 빌드된 페이지와 API를 같은 주소에서 제공합니다.

<a id="showcase"></a>

### 제품 통합 검색

1. **전체 흐름** 또는 **업무 흐름** 상단에서 제품명, 품번, ECN No., ECR No., LOT, 시리얼 중 하나로 검색합니다. 이름은 부분 검색을 지원합니다. 번호는 하이픈과 앞자리 0을 포함해 전체를 입력하세요. 같은 값이 여러 제품에 있으면 후보를 먼저 고릅니다.
2. 제품을 선택하면 2D와 3D가 같은 기록을 표시합니다. 연결선은 제품과 관련 자료의 관계를 나타냅니다. 오른쪽에는 검색에 직접 일치하는 기록을 먼저 표시합니다. 검사 또는 부서를 누르면 해당 묶음으로 좁혀지고 제품을 누르면 전체 이력으로 돌아갑니다. 보기 전환 중에도 열린 문서가 유지됩니다.
3. **제품 식별 정보**에서 연결된 번호를 확인할 수 있습니다. **검색 해제**로 기본 흐름으로 돌아갑니다. AI 에이전트 입력창에 제품명이나 번호를 넣고 **제품 이력 찾기**를 선택해도 됩니다.

NIST에서는 부품 종류별 검사와 가공 파일을 묶습니다. `Plate` 또는 `플레이트`로 검색하면 검사 40그룹과 가공 파일 20개가 나옵니다. `1`은 Plate와 Cover에 모두 있는 값입니다. 품번 검색에 쓰는 QIF `Part Number`는 실험 측정 항목이며 사내 품번과 구분합니다. 사내 ECN·ECR·LOT는 원본에 포함돼 있지 않습니다. 가공 파일은 개별 검사 시리얼과 연결하지 않습니다.

## 2. 별도 시연 환경에서 ERPNext와 연결

이 절은 기존 ERP 가상 업무를 확인하기 위한 별도 환경입니다. NIST 자료만 사용하는 경우에는 1절의 기본 실행이나 `--showcase-login`을 사용하세요.

기존 전용 시연 ERP가 실행 중이고 전용 계정이 준비된 컴퓨터에서 사용합니다. 처음 설치하는 팀원은 [전용 ERPNext 준비 방법](https://github.com/importyuminasyum/erp-copliot/blob/feat/django-vue-p0/docs/showcase.md)을 따르세요. 소스 ZIP에는 전용 ERP 서버와 시연 계정이 포함되지 않습니다. 전환본은 가상 ERP를 초기화하거나 계정을 만들지 않습니다. 기존 시연 화면은 18250, 가상 ERP는 18348, Django는 18350 포트를 사용합니다.

위 빠른 시작 또는 수동 설치를 마치고 local 서버를 `Ctrl+C`로 종료합니다. 여기서는 `manage.py`를 사용합니다. 시연 DB도 **처음에만** 예시 글을 적재합니다. 이미 시연한 환경에서는 `loaddata sample_reviews`를 생략하세요. 이후 다시 켤 때는 모드를 지정하고 서버만 실행합니다.

**macOS · Linux**

```sh
export PORTAL_NIST_ONLY=0
export PORTAL_MODE=showcase
.venv/bin/python manage.py migrate
.venv/bin/python manage.py load_nist
.venv/bin/python manage.py loaddata sample_reviews
.venv/bin/python manage.py runserver 127.0.0.1:18350 --noreload
```

**Windows PowerShell**

```powershell
$env:PORTAL_NIST_ONLY="0"
$env:PORTAL_MODE="showcase"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py load_nist
.\.venv\Scripts\python.exe manage.py loaddata sample_reviews
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:18350 --noreload
```

`manage.py`로 local 모드에 돌아갈 때는 새 터미널을 열거나 macOS·Linux에서 `export PORTAL_MODE=local`, PowerShell에서 `$env:PORTAL_MODE="local"`을 사용하세요.

[127.0.0.1:18350](http://127.0.0.1:18350/)에서만 부서 선택 로그인을 허용합니다. 로컬 시연 계정 정보는 기존 개인 전용 폴더에 유지합니다. 로그인 후 Django가 ERP에서 본인 계정의 활성 상태와 역할을 매 요청 다시 확인합니다. 어느 부서에서 로그인해도 **전체 흐름**, **부서별 문서 검색**, **AI 에이전트**에 공통 진행 목록이 보입니다. **열기 →**는 ERP에서 현재 계정으로 열 수 있는 문서에만 표시됩니다. **목록만**은 선택할 수 없으며 문서 상세, 원본, 관련 업무 질문은 서버가 다시 권한을 확인합니다. 구매 담당자도 설계 문서를 열 수 있고 영업 전표는 목록만 확인할 수 있습니다.

- **구매 담당자**로 인계받은 발주서를 선택합니다. 입고 단계, ERP 원본 보기와 문서 질문을 확인합니다.
- **품질 승인자**로 업무 흐름 → 시연 LOT 보기를 선택합니다. 공급사, 자재 LOT, 제품, 고객을 클릭하면 영향 경로가 고정됩니다.
- **생산 책임자**로 작업 지시에서 설계 인계와 기한을 확인합니다. 조회 제한과 문서 누락을 구분합니다.
- **제조 실측**에서 117 Plate Cone을 검색하고 Cone Angle 3의 하한과 실측값을 비교합니다. 검토를 완료하면 본인의 추천 후보에서 빠집니다. 검토 게시판에서 다른 직원이 답글을 쓸 수 있고 작성자가 해결을 표시합니다.

### 부서 공통 진행 목록

- 전용 시연에는 [가상 ERP 공통 목록](workspace/showcase_progress.json)을 포함합니다. 2026년 12월 22일에 전용 시연 ERP에서 확인한 설계 6건, 구매 2건, 품질 24건, 생산 3건, 영업 3건입니다. ERP에서 목록 자체를 제공하지 않는 계정도 공개된 번호와 상태를 검색할 수 있습니다. 화면에서 기준일을 확인하세요. 공통 목록은 시점 자료이며 현재 직원이 볼 수 있는 ERP 목록과 상세는 요청할 때마다 갱신합니다.
- 사내 `PORTAL_MODE=erp`에서는 시연 자료를 읽지 않습니다. ERP가 문서 번호 목록을 제공하면 상세 권한이 없어도 번호를 표시합니다. ERP가 목록도 제한한다면 전 직원 열람용으로 게시한 JSON의 절대 경로를 서버의 `PORTAL_PROGRESS_DIRECTORY`에 지정하세요. 회사별 ERP 연동에서 이 파일을 최신 자료로 교체하면 다음 조회에 반영됩니다. 공통 자료가 없으면 해당 계정으로 얻은 목록만 표시합니다.
- 형식은 위 시연 파일과 동일합니다. `published`는 기준일이고 `rows`의 각 항목은 `team`, `number`, `modified`, `status` 및 선택 항목 `due`, `handoff_due`로 구성됩니다. 날짜는 YYYY-MM-DD, 수정 시각은 ERP 형식, 진행 상태는 [공통 상태 목록](workspace/directory.py)의 값을 사용합니다. 공개할 문서와 기한만 포함하세요. 공통 목록은 열기 권한을 부여하지 않습니다.
- 조회 API의 `groups[].rows`가 표시용 목록입니다. 각 행의 `can_open`은 열기 가능 여부입니다. 부서별 API의 기존 `numbers`는 호환을 위해 열 수 있는 번호만 반환합니다.

### NIST 실측과 가상 제품의 통합 이력

전용 ERP 시연 모드에서 [정밀 제어함 2D](http://127.0.0.1:18350/flow?productSearch=SIM-CASE-01) 또는 [3D](http://127.0.0.1:18350/flow?view=3d&productSearch=SIM-CASE-01)를 엽니다. 업무 흐름에서 **NIST 실측 + 가상 제품 보기**를 눌러도 됩니다. 이 사례는 `PORTAL_MODE=showcase`와 `PORTAL_NIST_ONLY=0`에서만 사용할 수 있습니다.

| 출처 | 제품 이력에 사용한 자료 | 연결 기준 |
|---|---|---|
| NIST 실측 | Box, Plate, Cover의 QIF 검사 그룹과 MTConnect 가공 파일 집계 | 원본 부품 종류별 참고 자료 |
| 가상 업무 | 정밀 제어함 1대, 부품 3종, 설계 변경·배포, 발주, 입고, 검사, 작업 지시, 조립, 출하 고객 | 시연용 BOM과 연결 문서 번호 |
| 기존 ERPNext | 현재 계정이 조회할 수 있는 별도 품목과 전표 | 기존 ERP 연결 및 원본 권한 |

- 제품명 `정밀 제어함`, 품번 `SIM-CASE-01`, `ECR-SIM-001`, `ECN-SIM-001`, `LOT-SIM-BOX-01`, `SN-SIM-001`로 같은 이력을 확인합니다. 에이전트에서 **SIM-CASE-01 제품 이력**을 선택하면 같은 자료를 요약합니다.
- 실측은 초록색, 가상 업무는 파란색으로 표시합니다. 점선은 부품 종류별 참고 관계입니다. 개별 QIF 검사 그룹을 특정 가상 LOT나 가공 파일과 동일시하지 않습니다. 원본 FAIL과 가상 투입 승인은 별개입니다. 이 시연으로 NIST 부품이 실제 출하됐는지는 판단할 수 없습니다.
- 예시를 조회해도 ERPNext 전표, 배포 메일, 실측 원본은 변경되지 않습니다. 기존 시연 ERP 자료와 NIST 전용 화면은 그대로 유지됩니다.

제품 검색 결과의 `dataset`과 `id`를 함께 `GET /api/products/history/`에 전달합니다. 데이터셋은 `erp`, `nist`, `nist-case`로 구분합니다. 제품 및 문서는 `origin`으로 출처를 표시합니다. 통합 이력의 `chain.components`는 가상 BOM, `documents`는 문서와 실측 자료, `chain.edges`는 문서 ID 사이의 연결입니다. 연결의 `basis`가 `reference`면 부품 종류별 참고, `simulated`면 가상 업무 관계입니다. QIF 식별자는 원본 파일과 검사 그룹 번호를 함께 사용합니다.

Django 테스트는 `portal`에서 `.venv/bin/python manage.py test workspace.test_products`로 실행합니다. 전용 시연 서버가 켜져 있고 Chrome이 설치된 환경에서 `portal/web`의 `node tests/journey.mjs`로 화면과 에이전트 연결을 확인할 수 있습니다.

### 불합격 측정값에서 가상 출하까지 확인하기

전용 시연 모드에서 [NIST 원본 불합격 목록](http://127.0.0.1:18350/measurements?characteristic_status=FAIL)의 특성명이나 **FAIL · 영향 경로**를 선택합니다. **측정 상세**로 원본 판정과 검토 기록도 열 수 있습니다. 통합 제품 이력에서는 QIF 검사 그룹의 불합격 행을 바로 선택하고, 경로를 닫아 같은 그룹으로 돌아갈 수 있습니다.

- [Plate 117 · 2D](http://127.0.0.1:18350/flow?failure=5)와 [3D](http://127.0.0.1:18350/flow?failure=5&view=3d)에서 측정 항목, 원본 부품, 가상 LOT, 가상 완제품, 가상 출하 고객을 순서대로 확인합니다. 단계 선택 시 오른쪽 근거가 바뀌고 2D와 3D를 전환해도 선택이 유지됩니다.
- 실선은 원본 측정 항목과 검사 부품의 관계입니다. 부품 종류만 일치하는 가상 LOT부터 고객까지 점선으로 표시합니다. 실제 불량품의 투입·출하나 고객 피해를 입증하는 자료로 사용할 수 없습니다.
- `GET /api/measurements/{id}/impact/`는 원본 FAIL에만 경로를 제공합니다. PASS, 공차 검토 표시만 있는 항목, 시연 문서 사이의 연결이 누락된 경우, 실측 전용 및 사내 운영 모드에서는 경로를 제공하지 않습니다. 브라우저 검증은 전용 시연 서버를 실행한 뒤 `portal/web`에서 `node tests/failure-impact.mjs`로 실행합니다.

#### AI 에이전트로 불합격 사유 확인하기

1. 불합격 행이나 흐름도의 **원본 불합격** 단계를 선택하면 **AI 에이전트**가 열립니다. 초록색 영역에서 NIST 원본 판정과 공차 이탈량을 확인합니다. 원본 FAIL 154건 중 비교 가능한 149건만 이탈량을 계산하며, 나머지 5건은 적용 공차 확인을 안내합니다.
2. 노란색 영역에서 가상 LOT, 완제품과 출하 고객을 확인합니다. **원본 근거**와 **가상 전표**로 자료를 구분해 열 수 있습니다. **다음에 할 일**은 재측정, 실제 ERP 이력 대조, 후속 검토 순서로 안내합니다. ERP 변경과 고객 통지는 실행하지 않습니다.
3. 하단에 “이 제품의 출하 고객은 어디인가요?”처럼 질문해 보세요. 2D와 3D를 전환해도 같은 항목의 답변이 유지됩니다. 실측값과 영향 경로는 서버에서 원본과 연결 기록을 기준으로 계산합니다. 로컬 모델은 후속 질문의 유형만 분류하며, 모델을 사용할 수 없으면 규칙으로 분류합니다.

### ERP 제품 연결과 원본 권한

- 전용 시연 ERP에서 품질 승인자로 로그인해 `JM-3`, `관절 모듈`, `ECN-2611-004`, `JM3-2428-2`를 각각 검색합니다. `R-2412-03`은 다른 품번인 `RD-80`의 LOT입니다.
- 통합 검색에 LOT를 입력하면 **LOT → 완제품 → 고객** 탭에 같은 LOT에서 시작한 생산 자재 이동과 출하 전표를 표시합니다. 오른쪽은 해당 LOT의 관련 자료입니다. **부서별 이력**으로 바꾸면 품번 전체 기록을 확인할 수 있습니다. 2D와 3D에서 경로를 선택하거나 생산·출하 전표를 열어 대조하세요.
- 전용 시연 ERP의 품질 승인자로 `R-2412-03`을 검색하면 관절 모듈 3개와 로봇암 1대가 한강정밀기계(가상)로 연결됩니다. `R-2411-07`은 로봇암 2대 중 1대만 출하가 확인되고 `B-2606-01`은 생산 투입 기록이 없는 비교 사례입니다. 제출된 출하 전표에 고객이 일치할 때만 고객 경로가 이어집니다. 출하 미확인과 권한 제한을 구분합니다.
- ERPNext의 Item, BOM, Batch, Serial No, Work Order, Quality Inspection, 발주·입고·수불·수주·출하의 품목 행과 Item·BOM·작업 지시 첨부를 확인합니다. `ECN-…`, `ECR-…` 파일명은 참조 번호로만 사용합니다. 승인이나 생산 적용을 의미하지 않습니다. 기존 `COPILOT_ECN_SOURCE` 설정을 지원하며 ECR 대장은 `COPILOT_ECR_SOURCE`에 `doctype`, `item`, `ecr` 필드 이름을 JSON으로 지정합니다.
- ERP 목록과 상세 권한으로 조회하고, 원본은 열 때 문서 연결·수정 시각·권한을 다시 확인합니다. 열람 참조는 현재 계정에만 30분간 유효합니다. 제출 전 검사와 제한된 원본은 열리지 않습니다. 조회 범위나 권한에 따라 결과가 달라집니다. ERP 목록을 한 번에 최대 100행씩 마지막 페이지까지 읽습니다. 권한 제한이나 중복 페이지가 감지되면 화면에 안내합니다.
- 추가 식별자는 관리자가 전 직원에게 공개한 대응표가 있을 때만 설정합니다. 서버 환경 변수 `PORTAL_PRODUCT_LINKS`에 UTF-8 JSON 파일의 절대 경로를 지정합니다. 기본값은 비어 있습니다. 아래는 형식 설명용이며 실제 사내 번호로 교체해야 합니다.

```json
{"source":"erp","products":[{"id":"ERP 품목 ID","name":["다른 제품명"],"code":["이전 품번"],"ecn":["승인된 대응 번호"],"ecr":[],"lot":[],"serial":[],"documents":[{"team":"영업","number":"공개한 출하 번호"}]}]}
```

`documents`는 선택 사항입니다. 부서와 번호가 공통 진행 목록에도 게시된 경우에만 공개 상태를 추가합니다. 이 설정은 원본 권한을 부여하지 않습니다. NIST 전용 대응표에는 `source`를 `nist`로, `id`를 `Plate`, `Cover`, `Box` 중 해당 원본 부품명으로 지정합니다. 다른 환경의 대응표는 적용되지 않습니다. 대응표에는 비공개 정보나 계정 정보를 넣지 마세요.

### 흐름도 실습

- 부서 문서나 LOT를 연 뒤 **3D 보기**를 누릅니다. 드래그는 회전, Shift와 드래그는 이동, 휠은 확대와 축소입니다. 문서명과 품번을 검색하거나 영역을 선택할 수 있습니다. 시점 초기화로 전체를 다시 표시합니다.
- **원본 보기** 후 오른쪽 경계를 드래그하거나 구분선에 초점을 두고 좌우 방향키를 누릅니다. 패널 비율은 27~70%이며 더블 클릭 또는 Home으로 초기화합니다. 작은 화면에서는 패널이 아래로 이동합니다.
- LOT에서 공급사, 자재, 제품, 고객을 고르면 원본은 유지되고 영향 경로가 고정됩니다. 2D·3D를 전환하거나 다른 문서의 원본을 열어도 경로가 유지됩니다. 선택 제품에 출하 고객을 물어보거나 부서 간 연결을 선택하면 문서 근거와 다음 확인 사항이 표시됩니다. 공급사를 선택한 질문은 연결 LOT 전체 범위로 표시합니다.
- 업무 흐름 → 반도체 ECN 시연에서 미적용만 보기를 선택합니다. 생산 착수 시점까지 승인과 배포 메일 발송을 모두 마친 최신 변경을 기준으로 삼습니다. LOT-A17은 출하 고객, LOT-B04는 출하 기록 없음, LOT-B05는 적용 기록 확인이 필요한 예시입니다. local 모드는 업무 흐름에서 바로 열립니다. 사내 erp 모드에서는 가상 사례를 제공하지 않습니다.
- 실측, 반도체 사례, 전용 ERP 시연은 서로 다른 자료입니다. 반도체 시연에 실제 NIST 생산 이력이나 고객 정보가 포함되어 있지 않습니다.

### 로컬 모델 선택

이 절을 포함해 아래의 개별 `python` 명령은 `portal/.venv`의 Python을 사용하세요. macOS와 Linux는 `source .venv/bin/activate`로 활성화할 수 있습니다. Windows PowerShell은 `python` 대신 `.\.venv\Scripts\python.exe`를 사용합니다.

Ollama에 qwen3.5:4b 모델이 준비된 경우에만 사용합니다. 별도 터미널에서 `OLLAMA_HOST=127.0.0.1:11486 OLLAMA_NO_CLOUD=1 ollama serve`를 실행하고 Django를 시작하기 전에 `export PORTAL_NIST_AI=1`을 설정하세요. Windows에서는 같은 이름의 환경 변수를 PowerShell에서 설정합니다.

모델은 선택한 실측 기록에 대한 질문 문장을 판정, 출처, 그룹, 다음 조치 등으로 분류합니다. 응답 문구, 실측값과 판정은 서버에서 원본 데이터로 구성합니다. 모델 미사용·오류·범위 밖 출력에는 규칙을 적용합니다. ERP 내 업무와 부서 문서 질문, 구매 대조와 PDF 판정은 기존 ERP 조회 및 규칙을 사용합니다. 같은 설정으로 일반 대화가 활성화됩니다. 최근 일반 대화 세 쌍만 로컬 모델에 보내며 대화 내용은 저장하지 않습니다. 한자 혼입이나 한국어가 없는 답변은 한 번 재시도한 뒤 표시를 중단합니다. 일반 대화는 ERP를 실행하지 않습니다. 업무 안내는 내장 안내서를 사용합니다.

### 한 대화창에서 업무 확인하기

- **AI 에이전트**에서 ‘오늘 할 일’, ‘최근 작업 도면’, ‘전체 업무 흐름’, ‘발주서 대조 방법’을 입력합니다. 질문과 파일은 먼저 업무 규칙으로 분류합니다. 업무 조회 결과와 첨부 내용을 일반 대화 이력에 넣지 않습니다. 채팅에서 ERP 변경을 실행하지 않습니다.
- 도면은 로그인한 계정으로 품목·BOM·작업 지시에 첨부한 최근 파일 100건에서 도면 후보 최대 20건을 확인하고, 열람 가능한 결과를 수정일순 최대 5건 표시합니다. ‘JM-3 도면’처럼 품번으로 좁힐 수 있습니다. PDF, JPG, PNG 원본은 오른쪽 패널에서 다시 권한을 확인해 표시합니다. 생산에 적용한 버전은 배포된 ECN과 작업 지시를 대조하세요.
- **내 업무 → 전체 업무 흐름** 또는 **업무 흐름 → 전체 흐름**에서 설계·구매·품질·생산·영업의 최근 문서를 부서당 4건씩 확인합니다. **열 수 있는 문서만**으로 현재 페이지를 좁힐 수 있습니다. 다음 문서로 이전 기록을 볼 수 있습니다. 한 문서의 미완료 배정·인계 또는 생산·구매 기한이 지났으면 화면의 지연 건수에 한 번만 포함합니다. 공통 목록의 인계 기한은 ‘공유’로 표시합니다. 부서별 목록의 같은 행이 서로 연결된다는 뜻은 아닙니다. 연결 관계는 문서에서 2D·3D를 열거나 LOT로 추적하세요.
- **파일 첨부 → 보내기**로 성적서 검사, 구매 대조, 사진 인식을 시작합니다. 잘못 분류된 경우 파일을 다시 첨부하고 처리 방식을 지정합니다.

### 엑셀 양식 채우기

1. **AI 에이전트 → 엑셀 양식 채우기**에서 채울 XLSX를 고릅니다. 각 파일은 8MB 이하, 선택한 시트는 500행·64열 이내의 표 형식입니다. 도형, 피벗, 외부 통합 문서 연결, 매크로가 포함된 파일은 별도 표로 준비합니다.
2. **다른 엑셀에서 가져오기**, **텍스트 또는 표 붙여넣기**, **항목별 직접 입력** 중 선택합니다. 붙여넣기는 첫 행에 항목명이 있는 탭·쉼표 구분 표 또는 한 줄에 한 쌍씩 `품번: JM-3`, `수량: 12`처럼 입력합니다. 원본 표의 계산식은 값으로 복사해서 준비합니다.
3. **항목 불러오기** 후 시트, 항목명 행, 입력 시작 행과 추천 열을 확인합니다. 원본의 빈 행은 제외하고 순서대로 채웁니다. 품번으로 기존 행을 찾아 병합하는 기능은 지원하지 않습니다. 항목별로 직접 입력한 공통값을 함께 넣을 수 있습니다. 원하면 공백 정리나 영문 대소문자 변환을 선택하세요.
4. **변경 내용 미리보기**에서 셀 주소와 변경 전후를 확인합니다. 빈 값, 같은 값, 대상 수식·링크·병합 셀은 건너뜁니다. 바뀌는 기존 값이 있다면 확인란을 선택한 뒤 **작성본 다운로드**를 누릅니다. 입력을 바꾸거나 30분이 지나면 다시 미리 봅니다. 원본과 ERP는 유지되고 이력에는 변경 셀 수가 기록됩니다.

### 스캔 검토

macOS에서 Swift 컴파일러와 한국어 Apple Vision이 있으면 `python tools/build_ocr.py`를 한 번 실행합니다. AI 에이전트에서 **파일 첨부**로 JPG, PNG 또는 5쪽 이내 PDF를 선택합니다. PDF를 OCR로도 확인하려면 처리 방식에서 **스캔 인식**을 선택한 뒤 보냅니다. 최대 8MB입니다. 텍스트가 있는 PDF는 내장 문자를 우선 표시하고 OCR과 비교할 수 있습니다. 이미지 인식 결과는 문서 번호, 품번, 소수점과 단위가 틀릴 수 있습니다. 원본과 각 행을 대조하고 확인을 눌러야 검사할 수 있습니다. 수정하면 확인란이 초기화됩니다. 스캔 검토로는 변경 요청을 만들 수 없습니다. 다른 운영체제에서도 텍스트 PDF 검사와 구매 대조는 사용할 수 있습니다.

### 승인과 감사

- 간편 로그인이 가능한 showcase 모드는 항상 읽기 전용입니다. 품질 승인자로 AI 에이전트 → 파일 첨부에서 `../backend/samples/QC-2412-003_재검사_불합격.pdf`를 확인하고 변경 요청 미리보기를 선택합니다. LOT와 영향 범위가 조회되고 ERP는 바뀌지 않습니다.
- 실제 변경 요청은 별도 HTTPS 사내 환경에서 `PORTAL_MODE=erp`와 `PORTAL_ERP_WRITE=1`이 모두 설정된 경우에만 허용합니다. 전용 테스트 환경에서 회사별 권한과 승인 절차를 확인한 후 쓰기를 활성화하세요. 파일을 서버에서 다시 검사하고 LOT·품목·근거가 확인돼야 요청이 생성됩니다. 같은 부서의 다른 승인자가 현 ERP 상태와 사유를 확인해야 합니다. 최종 ERP 쓰기 권한은 해당 승인자 계정에 따릅니다.
- 허용되는 동작은 LOT 사용 중지와 근거 코멘트 등록입니다. 반영 후 LOT 사용 중지 상태와 같은 실행 번호 및 문서 번호가 포함된 댓글 1건을 ERP에서 다시 확인해야 반영 완료로 표시합니다. 두 쓰기 모두 성공 응답을 받았는데 조회 결과가 다르면 다시 읽기만 합니다. 재고나 연결 상태가 바뀌면 재검사합니다. 응답 미확인 시 기록과 LOT 상태를 재확인한 뒤 누락 코멘트만 보완합니다. 강제 종료로 진행 중인 요청은 10분 후 재확인할 수 있습니다. 자동 차단 해제나 반복 차단은 하지 않습니다.
- 시스템 관리자는 **운영 및 감사**에서 이 전환본의 활동 기록, 승인 대기 및 반영 확인 필요 건수와 처리 사유를 볼 수 있습니다. 기간·업무별 CSV에서 실행 번호, 버전, 단계별 응답을 확인합니다. 승인 권한 부족, 본인 요청, 타 부서 접근, 중복 처리 등 차단 사유도 기록합니다. 권한 밖의 요청 번호와 고객명은 내보내지 않습니다. 기존 시연본 감사 내역은 가져오지 않습니다. 업로드 원본은 보관하지 않습니다. 변경 요청에는 품번과 LOT, 문서 번호, 불합격 근거, 승인 사유 및 ERP 처리 결과가 저장됩니다. 기밀 내용을 사유에 입력하지 마세요.

### P2 권한 재검증

[실제 ERP 반영과 복구 결과](P2-verification.md)를 참고하세요. 전용 시연 ERP와 계정이 준비돼 있으면 아래 명령으로 7개 계정의 부서별 조회, 승인·감사 역할과 간편 로그인 쓰기 제한을 검사합니다. Django 테스트 DB를 사용하며 ERP 업무 문서를 변경하지 않습니다. 읽기 전용 검사는 시연 화면을 따로 실행하지 않아도 됩니다.

```sh
PORTAL_MODE=showcase .venv/bin/python manage.py test tools.check_permissions
```

PowerShell에서는 먼저 `$env:PORTAL_MODE="showcase"`로 설정한 뒤 `.\.venv\Scripts\python.exe manage.py test tools.check_permissions`를 실행합니다. 전용 시연 권한표를 바꾼 경우 테스트의 기대값도 검토하세요. 실제 회사 역할에는 해당 표를 적용하지 않습니다. 일반 회귀 테스트에서 실제 ERP 승인·반영을 자동 실행하지 않습니다.

## 3. 데이터와 계산 기준

National Institute of Standards and Technology 및 MTC Digital Thread Box 실험이 출처입니다. [원자료 DOI](https://doi.org/10.18434/T4/1503154)와 [원문 고지](quality/fixtures/NIST_ORIGINAL_README.md)를 확인하세요. 2026-12-22에 팀 전달본의 QIF 변환 결과를 Django fixture로 압축하고 부품 분류와 검토 표시를 추가했습니다. 가공 파일 집계는 별도 fixture로 변환했습니다. 고지 파일은 공백과 줄바꿈 형식만 정리했습니다. NIST가 이 서비스를 보증한다는 의미는 없습니다.

- QIF 6개에서 검사 그룹 118개, 고유 측정 기록 4,229건, 원본 FAIL 154건입니다. 그룹 번호가 같은 경우 원본 파일명과 그룹 번호를 함께 확인합니다. Plate 117과 Cover 117의 상태는 다릅니다.
- 상·하한이 절대값이면 실측값과 바로 비교합니다. 편차이면 기준값을 더한 뒤 Decimal로 비교합니다. 단순 계산과 원문이 다른 Box 입고 DIAMETER7 76건은 원본 PASS와 검토 표시를 함께 제공합니다. 수치와 근거를 임의 변경하지 않습니다.
- MTConnect 가공 파일 60개의 이벤트 수 합계는 1,206,658건입니다. 파일별 집계만 제공합니다. 검사 시리얼과의 관계가 확인되지 않아 해당 그룹, ERP LOT, 고객, 출하와 연결하지 않습니다.
- 추천은 F1301에 대응합니다. 현재 기록과 본인이 검토한 기록을 제외하고 원본 FAIL 4점, 같은 부품 2점, 같은 특성명 1점을 합산합니다. 동점이면 측정 키 순으로 상위 3개를 보여 줍니다. 선호도나 추천 정확도에 대한 사용자 평가는 아직 진행하지 않았습니다.
- F1302는 ERPNext REST API와 선택적 로컬 Ollama API, F1303은 실측 기반 검토 글과 댓글·답글, F1304는 DRF 자원별 메서드 및 응답 검증으로 구성했습니다. URL은 /home, /flow, /measurements, /measurements/:id, /processes, /reviews, /reviews/:id, /agent, /changes, /audit 입니다.
- NF1303의 500건 기준은 **검사 특성 측정 기록**을 독립 조회·추천·검토 단위로 적용했습니다. 평가자가 검사 그룹이나 완제품 수를 요구하면 별도 데이터 확보가 필요합니다.
- fixture 재생성이 필요한 경우에만 `python tools/prepare_nist.py 원본ZIP경로`를 사용합니다. 대조 완료한 팀 원본 파일 해시와 다르면 작업을 중단합니다.

### 모델 관계

```text
InspectionGroup 1 ── N InspectionMeasurement 1 ── N Discussion 1 ── N Comment
                                │                 │                  │
                                └─ Reviewed ─── User ────────────────┘
                                                  └─ Activity
ProcessFile  (연결 근거가 생길 때까지 독립 관리)
```

<a id="tests"></a>

## 4. 점검 및 범위

macOS와 Linux에서는 `source .venv/bin/activate`를 실행합니다. Windows PowerShell에서는 `python` 대신 `.\.venv\Scripts\python.exe`, `npm` 대신 `npm.cmd`를 사용합니다. 전용 시연 ERP가 없는 팀원도 아래 검사를 실행할 수 있습니다.

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
python manage.py test tools.check_collaboration tools.check_decisions
```

마지막 명령은 작성자와 승인자의 처리 및 통신 중단 복구를 모의 ERP로 확인합니다. Google Chrome, Node.js, web 의존성과 빌드를 사용합니다. 격리된 테스트 DB에서 직원 2명이 의견을 주고받고 개인별 검토 상태와 해결 권한을 확인합니다. 전용 시연 모드가 실행 중일 때만 아래 검사를 추가합니다. 원본 열람과 문서 대조는 전환본의 개인 이력에 남습니다.

```sh
python tools/check_showcase.py
npm --prefix web test
npm --prefix web run test:p1
```

- DB와 로그, 키는 portal/.state 아래 모드별 경로에 있고 Git에서 제외됩니다. .env는 portal 경로에서 읽습니다. 프런트엔드 빌드에 개인 암호나 API 키를 넣지 않습니다.
- ERP 세션은 프로세스에 보관하므로 현재는 단일 프로세스 로컬 검증용입니다. 서버를 재시작하면 다시 로그인합니다. 실제 사내 ERP 모드에는 PORTAL_MODE=erp, HTTPS PORTAL_ERP_URL 및 PORTAL_TEAMS 역할 목록이 필요합니다. 회사별로 별도 인스턴스와 저장소를 두고 운영 전 HTTPS, 호스트 허용 목록과 권한 정책을 검증해야 합니다.
- P1 브라우저 검증에서 로컬 모델과 Vision까지 검사하려면 두 기능이 설치된 상태에서 `CHECK_MODEL=1 CHECK_SCAN=1 npm --prefix web run test:p1`을 실행합니다.
