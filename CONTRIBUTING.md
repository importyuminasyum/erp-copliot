# 팀 개발 방법

<a id="portal"></a>

## Django + Vue 3 전환본

P2까지 반영된 공통 브랜치는 `feat/django-vue-p0`입니다. [처음 실행하는 방법](README.md)대로 별도 작업 폴더를 준비하세요. 아래 명령은 전환본의 저장소 루트에서 시작합니다. 이미 수정한 파일이 있으면 현재 브랜치에 먼저 보관하세요.

```sh
git status --short --branch
git fetch origin
git switch -c feat/portal-lot-filter --no-track origin/feat/django-vue-p0
```

개인 브랜치 이름은 예시입니다. PR을 만들 때 base에 **feat/django-vue-p0**를 선택하면 기존 시연본과 분리해 변경을 검토할 수 있습니다.

| 작업 영역 | 위치 |
| --- | --- |
| 홈 · 흐름도 · 에이전트 · 감사 화면 | `portal/web/src` |
| DRF · 사내 로그인 · 문서 권한 · 변경 요청 | `portal/workspace` |
| NIST 실측 · 추천 · 게시글과 댓글 | `portal/quality` |
| 공통 ERPNext 어댑터 · 판정 규칙 · 3D 배치 | `backend/app`, `frontend/src`의 공유 모듈 |

공유 모듈은 기존 시연본에도 쓰입니다. 해당 모듈을 바꾸면 아래 전환본 검사와 함께 기존 화면·백엔드 관련 검사도 실행하세요. 로컬 DB, 계정 파일, 실제 업무 자료, 감사 내보내기, 가상환경과 빌드 산출물은 커밋에서 제외합니다.

### 전환본 기본 검사

처음 실행한 뒤 저장소 루트에서 진행합니다. Windows PowerShell에서는 `.venv/bin/python`을 `.\.venv\Scripts\python.exe`로, `npm`을 `npm.cmd`로 바꿉니다.

```sh
cd portal
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test
npm --prefix web run build
cd ..
```

[브라우저와 전용 ERP 권한 검사](portal/README.md#tests)에서는 테스트 DB와 실행 중인 시연 환경의 차이를 확인하세요. PR에는 수정한 화면이나 API, 재현 순서, 테스트 결과, 남은 제약을 적어 주세요.

## 기존 시연본 개발 방법

<details>
<summary>기존 dev 브랜치용 실행 명령과 PR 절차</summary>

새 팀원은 [설치와 실행](README.md), [업무 분담과 피드백](docs/team-guide.md)을 먼저 확인하세요.

## 기존 작업 사본 갱신

저장소 루트에서 현재 변경을 확인합니다. 작업 중인 파일이 있으면 자기 브랜치에 먼저 커밋하거나 별도 보관하세요. 압축 파일을 기존 저장소에 덮어쓸 필요가 없습니다.

```sh
git status
git remote -v
git fetch origin
git switch dev
git pull --ff-only origin dev
git switch -c feat/frontend-lot-filter
```

- `origin`이 `importyuminasyum/erp-copliot`인지 확인합니다. 로컬 `dev`가 없다면 `git switch --track origin/dev`로 만듭니다.
- `--ff-only`에서 중단되면 로컬과 원격의 커밋을 비교합니다. 작업 이력을 지우거나 강제로 푸시하지 마세요.
- `main`은 시연 기준입니다. 직접 푸시하지 않고 PR로만 반영합니다. 일반 기능은 `dev`에서 분기하고 PR 대상도 `dev`로 선택합니다.
- 브랜치 이름은 `feat/frontend-lot-filter`, `fix/agent-missing-doc`, `docs/erp-setup`처럼 목적을 드러냅니다.

## 영역별 확인

한 절의 명령은 매번 저장소 최상위 폴더에서 시작합니다.

### 화면

```sh
cd frontend
npm ci
npm run lint
npm run test:unit
npm run build
```

Node.js 24와 npm을 사용합니다. Chrome이 설치되어 있으면 `frontend`에서 추가 검증을 실행할 수 있습니다.

| 명령 | 전제 조건과 확인 범위 |
| --- | --- |
| `npm run test:replay` | 별도 서버 없이 임시 Vite 서버를 띄워 구매 누락, ECN 연결, 3D 전환과 외부 요청 여부 확인 |
| `npm run build:internal && npm run test:inbox` | 사내 홈의 인계·미처리 문서, 우선순위, 중복 제거, 권한 제한·재조회와 모바일 화면 확인 |
| `npm run test:workcases` | 다섯 부서의 문서 선택, 조회 제한, AI 질문과 근거 단계 이동, 모바일 화면 확인 |
| `npm run test:workflow` | 모의 API로 100건 초과 집계, 중복 승인 경고, 재확인과 감사 기록, ERP 조회 실패와 재시도 확인 |
| `npm run test:internal-home` | 사내 화면, 인계와 브리핑, 배정 완료·개인 이력, 감사 권한, 조회 전용 모드, 모바일 확인 |
| `npm run test:showcase` | 사내·시연 빌드 분리, 7개 모의 역할과 운영 보고서 CSV 확인 |
| `node tests/showcase-ready.mjs` | [독립 시연](docs/showcase.md)이 실행 중일 때 실제 가상 계정과 AI 근거 확인 |
| `npm run test:demo` | 전체 시연 서버 실행 중에 홈과 주요 시연 경로 확인 |
| `npm run test:extended` | 두 LOT가 준비된 전용 시연 환경에서 부서, 문서 질문, 스캔, 설계 변경과 반도체 사례 확인. 일부 OCR은 macOS 전용 |

### 백엔드와 에이전트

아래 단위 테스트에는 Docker나 ERP 계정이 필요 없습니다. 이미 `backend/.venv`가 있으면 가상환경 생성은 건너뛰세요.

macOS / Linux

```sh
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

Windows PowerShell

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

에이전트만 확인할 때는 마지막 명령에 `tests/test_chat.py`를 추가합니다. 규칙 기반 성적서 평가도 실행하려면 루트에서 아래 명령을 사용합니다. 결과는 Git에서 제외한 `backend/data/eval`에 둡니다.

```sh
LLM_MODE=off EVAL_OUTPUT_DIR=backend/data/eval backend/.venv/bin/python scripts/evaluate.py
```

PowerShell에서는 다음과 같이 실행합니다.

```powershell
$env:LLM_MODE = "off"
$env:EVAL_OUTPUT_DIR = "backend/data/eval"
.\backend\.venv\Scripts\python.exe scripts/evaluate.py
```

추가 양식은 평가 명령 끝에 `--set holdout`, `--set holdout2`, `--set hard`를 각각 붙입니다. PowerShell에서 평가 후 일반 대화를 테스트할 때는 새 터미널을 열어 환경 설정을 분리합니다.

## 커밋과 PR

수정한 파일만 선택해 검토합니다. 예시는 흐름도 한 파일을 변경한 경우입니다.

```sh
git status --short
git add frontend/src/DepartmentMap.tsx
git diff --cached --check
git diff --cached
git commit -m "feat(frontend): 부서별 흐름도에 LOT 필터 추가"
git push -u origin HEAD
```

GitHub에서 **Pull requests → New pull request**를 열고 base를 **dev**, compare를 본인 브랜치로 선택합니다. 작업 내용, 재현 순서, 테스트 결과와 미확인 항목을 적습니다. 리뷰 후 CI 결과를 확인하고 병합합니다. API를 바꾼 경우 [API 명세](docs/api.md)와 테스트도 갱신합니다.

시연 환경에서만 가상 데이터로 개발하세요. 개인 `.env`, 비밀번호, 토큰, 실제 문서와 고객 정보, DB, 가상환경, 빌드 결과는 커밋하지 않습니다. 화면은 백엔드 API를 통합니다. 품질 관련 ERP 변경은 승인된 요청만 반영합니다. 배정 완료는 본인이 직접 확인한 할 일 한 건에 한정합니다. 사내 시범 운영은 ERP 조회 전용으로 시작하세요. 운영 기록 보관 도구는 `python3 -B deploy/internal/test_records.py`로 가상 자료만 검증합니다.

</details>
