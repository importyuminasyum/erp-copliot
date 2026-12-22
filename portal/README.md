# ERP Copilot · Django 전환본

기존 ERPNext의 문서 진행 상황을 확인하고, 다음 검토 기록을 추천받아 동료와 의견을 나눕니다. P0 전환본은 **ERP 읽기 전용**입니다. 로컬로 저장되는 정보는 개인 검토 상태, 게시글·댓글 및 본인의 조회·검사 이력입니다. 원본 업로드 파일은 보관하지 않습니다.

## 1. 처음 실행

Python 3.11과 Node.js 24를 준비합니다. 아래 명령은 **portal 폴더**에서 실행합니다. Git 작업 사본에서는 루트에서 `cd portal`로 이동합니다. 소스 ZIP은 압축을 전부 푼 뒤 같은 폴더로 이동하세요. 상위 backend와 frontend의 일부 공통 모듈도 사용합니다.

### macOS 및 Linux

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm --prefix web ci
npm --prefix web run build
python manage.py migrate
python manage.py load_nist
python manage.py loaddata sample_reviews
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:18350 --noreload
```

### Windows PowerShell

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py load_nist
.\.venv\Scripts\python.exe manage.py loaddata sample_reviews
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:18350 --noreload
```

[로컬 업무 공간](http://127.0.0.1:18350/)에 방금 만든 계정으로 로그인합니다. 기본 local 모드에서는 사내 계정과 ERP 서버 없이 제조 실측, 추천, 질문, 검토 게시판과 텍스트 PDF 검사를 사용할 수 있습니다. 예시 글·댓글은 빈 DB에서 한 번만 적재하세요. 이미 팀원 글이 있는 DB에 예시를 재적재하지 마세요. NIST 적재 명령은 기존 업무 데이터를 덮어쓰지 않습니다.

다시 실행할 때는 서버 실행 명령만 사용합니다. 화면을 수정했다면 web 빌드를 갱신합니다. Django가 빌드된 페이지와 API를 같은 주소에서 제공합니다.

## 2. 부서별 시연 ERPNext와 연결

기존 전용 시연 ERP가 실행 중이고 전용 계정이 준비된 컴퓨터에서 사용합니다. 기존 시연 준비 절차는 본 저장소의 docs/showcase.md에 있습니다. 전환본은 가상 ERP를 초기화하거나 계정을 만들지 않습니다. 기존 시연 화면은 18250, 가상 ERP는 18348, Django는 18350 포트를 사용합니다.

위 설치 과정의 패키지 설치와 Vue 빌드까지 마칩니다. local 모드의 실행 서버가 있다면 Ctrl+C로 해당 서버를 종료하고 같은 가상환경에서 다음 명령을 실행하세요. Windows 환경 변수는 `$env:PORTAL_MODE="showcase"`로 설정하고 python 대신 `.\.venv\Scripts\python.exe`를 사용합니다.

```sh
export PORTAL_MODE=showcase
python manage.py migrate
python manage.py load_nist
python manage.py loaddata sample_reviews
python manage.py runserver 127.0.0.1:18350 --noreload
```

[127.0.0.1:18350](http://127.0.0.1:18350/)에서만 부서 선택 로그인을 허용합니다. 로컬 시연 계정 정보는 기존 개인 전용 폴더에 유지합니다. 로그인 후 Django가 ERP에서 본인 계정의 활성 상태와 역할을 매 요청 다시 확인합니다. 목록, 원본, 흐름, 질문은 동일한 직원 세션으로 조회합니다. 품질 등록자의 검사 목록과 구매 담당자의 영업·품질 목록은 전용 ERP의 현재 권한에서 제한됩니다.

- **구매 담당자**로 인계받은 발주서를 선택합니다. 입고 단계, ERP 원본 보기와 문서 질문을 확인합니다.
- **품질 승인자**로 업무 흐름 → 시연 LOT 보기를 선택합니다. 공급사, 자재 LOT, 제품, 고객을 클릭하면 영향 경로가 고정됩니다.
- **생산 책임자**로 작업 지시에서 설계 인계와 기한을 확인합니다. 조회 제한과 문서 누락을 구분합니다.
- **제조 실측**에서 117 Plate Cone을 검색하고 Cone Angle 3의 하한과 실측값을 비교합니다. 검토를 완료하면 본인의 추천 후보에서 빠집니다. 검토 게시판에서 다른 직원이 답글을 쓸 수 있고 작성자가 해결을 표시합니다.

### 로컬 모델 선택

Ollama에 qwen3.5:4b 모델이 준비된 경우에만 사용합니다. 별도 터미널에서 `OLLAMA_HOST=127.0.0.1:11486 OLLAMA_NO_CLOUD=1 ollama serve`를 실행하고 Django를 시작하기 전에 `export PORTAL_NIST_AI=1`을 설정하세요. Windows에서는 같은 이름의 환경 변수를 PowerShell에서 설정합니다.

모델은 선택한 실측 기록에 대한 질문 문장을 판정, 출처, 그룹, 다음 조치 등으로 분류합니다. 응답 문구, 실측값과 판정은 서버에서 원본 데이터로 구성합니다. 모델 미사용·오류·범위 밖 출력에는 규칙을 적용합니다. ERP 내 업무와 부서 문서 질문, 구매 대조와 PDF 판정은 기존 ERP 조회 및 규칙을 사용합니다. 자유 대화와 스캔 OCR은 기존 시연본에 남아 있습니다.

## 3. 데이터와 계산 기준

National Institute of Standards and Technology 및 MTC Digital Thread Box 실험이 출처입니다. [원자료 DOI](https://doi.org/10.18434/T4/1503154)와 [원문 고지](quality/fixtures/NIST_ORIGINAL_README.md)를 확인하세요. 2026-12-22에 팀 전달본의 QIF 변환 결과를 Django fixture로 압축하고 부품 분류와 검토 표시를 추가했습니다. 가공 파일 집계는 별도 fixture로 변환했습니다. 고지 파일은 공백과 줄바꿈 형식만 정리했습니다. NIST가 이 서비스를 보증한다는 의미는 없습니다.

- QIF 6개에서 검사 그룹 118개, 고유 측정 기록 4,229건, 원본 FAIL 154건입니다. 그룹 번호가 같은 경우 원본 파일명과 그룹 번호를 함께 확인합니다. Plate 117과 Cover 117의 상태는 다릅니다.
- 상·하한이 절대값이면 실측값과 바로 비교합니다. 편차이면 기준값을 더한 뒤 Decimal로 비교합니다. 단순 계산과 원문이 다른 Box 입고 DIAMETER7 76건은 원본 PASS와 검토 표시를 함께 제공합니다. 수치와 근거를 임의 변경하지 않습니다.
- MTConnect 가공 파일 60개의 이벤트 수 합계는 1,206,658건입니다. 파일별 집계만 제공합니다. 검사 시리얼과의 관계가 확인되지 않아 해당 그룹, ERP LOT, 고객, 출하와 연결하지 않습니다.
- 추천은 F1301에 대응합니다. 현재 기록과 본인이 검토한 기록을 제외하고 원본 FAIL 4점, 같은 부품 2점, 같은 특성명 1점을 합산합니다. 동점이면 측정 키 순으로 상위 3개를 보여 줍니다. 선호도나 추천 정확도에 대한 사용자 평가는 아직 진행하지 않았습니다.
- F1302는 ERPNext REST API와 선택적 로컬 Ollama API, F1303은 실측 기반 검토 글과 댓글·답글, F1304는 DRF 자원별 메서드 및 응답 검증으로 구성했습니다. URL은 /home, /flow, /measurements, /measurements/:id, /processes, /reviews, /reviews/:id, /agent 입니다.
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

## 4. 점검 및 범위

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
python manage.py test tools.check_collaboration
```

마지막 명령은 Google Chrome, Node.js, web 의존성과 빌드를 사용합니다. 격리된 테스트 DB에서 직원 2명이 의견을 주고받고 개인별 검토 상태와 해결 권한을 확인합니다. 전용 시연 모드가 실행 중일 때만 아래 검사를 추가합니다. 원본 열람과 문서 대조는 전환본의 개인 이력에 남습니다.

```sh
python tools/check_showcase.py
npm --prefix web test
```

- DB와 로그, 키는 portal/.state 아래 모드별 경로에 있고 Git에서 제외됩니다. .env는 portal 경로에서 읽습니다. 프런트엔드 빌드에 개인 암호나 API 키를 넣지 않습니다.
- ERP 세션은 프로세스에 보관하므로 현재는 단일 프로세스 로컬 검증용입니다. 서버를 재시작하면 다시 로그인합니다. 실제 사내 ERP 모드에는 PORTAL_MODE=erp, HTTPS PORTAL_ERP_URL 및 PORTAL_TEAMS 역할 목록이 필요합니다. 회사별로 별도 인스턴스와 저장소를 두고 운영 전 HTTPS, 호스트 허용 목록과 권한 정책을 검증해야 합니다.
- 기존 dev 시연본의 3D, 상세 패널 너비 조절, 반도체 전용 사례, 일반 대화, ERP 변경 승인·반영·복구, 전체 감사 기록은 다음 이관 범위입니다. 새 화면의 내 확인 이력은 전환본의 조회·검사 내역만 표시합니다.
