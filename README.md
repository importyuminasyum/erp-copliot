# ERP Copilot

기존 ERP를 쓰는 직원이 **부서 간 문서 흐름을 보고**, **AI 에이전트와 근거를 확인하며 업무를 처리하는** 사내 지원 도구입니다. 현재 ERPNext에 연결합니다. 저장소의 회사, 고객, 문서와 수치는 시연용 가상 데이터입니다.

| 처음 해 보고 싶은 일 | 필요한 것 | 시작점 |
| --- | --- | --- |
| 화면 탐색, 디자인 수정, 발표 연습 | Git, Node.js 24, npm | [1. 저장본 실행](#replay) |
| ERP 실시간 조회, 원본 보기, 부서별 설명, 성적서 검사 | 위 도구와 Python 3.12, Docker Desktop | [2. 전체 설치](#full) |
| 일반 대화와 로컬 AI 추천 | 전체 설치와 Ollama | [3. 로컬 모델](#model) |
| 코드 수정, 테스트, PR 제출 | 작업별 개발 환경 | [4. 팀 개발](#team) |

![불합격 자재의 LOT에서 제품과 출하 고객까지 추적하는 3D 화면](docs/screens/team-flow.png)

<a id="replay"></a>
## 1. 저장본 실행

[Git](https://git-scm.com/downloads)과 [Node.js 24](https://nodejs.org/en/download)를 설치합니다. macOS는 터미널, Windows는 PowerShell을 새로 엽니다. 아래 명령은 한 줄씩 실행하세요. Windows에서 npm 실행 정책 오류가 나면 `npm` 대신 `npm.cmd`를 사용하세요.

```sh
git --version
node --version
npm --version
git clone --branch dev https://github.com/importyuminasyum/erp-copliot.git
cd erp-copliot
```

폴더 이름은 GitHub 주소와 같은 **erp-copliot**입니다. 팀 개발 기준은 **dev**입니다. 이미 저장소가 있다면 [기존 작업 사본 갱신](CONTRIBUTING.md)을 따릅니다.

```sh
cd frontend
npm ci
npm run dev:replay
```

[http://localhost:5174](http://localhost:5174)를 엽니다. 상단에 **시연 재생 모드**가 보이면 준비됐습니다. 이 모드는 ERP와 모델 서버에 연결하지 않습니다. 실시간 채팅, 최신 원본 조회, 실제 승인 반영은 전체 실행에서만 가능합니다.

1. 홈에서 **부서별 흐름도**를 엽니다.
2. **R-2411-07**에서 **구매**를 누릅니다. 오른쪽에 발주서 누락 사유가 보입니다.
3. 시연 예시를 **R-2412-03**으로 바꾸고 **설계와 생산 사이의 선**을 누릅니다. 품번으로 이어진 도면, 설계 변경 통지(ECN), 생산 실적을 비교합니다.
4. **3D 보기**로 전환합니다. 문서의 연결 방향과 영향을 살펴봅니다.

종료는 `Ctrl+C`입니다. 다시 실행할 때는 `frontend`에서 `npm run dev:replay`만 실행합니다. 다음 절로 넘어가려면 `cd ..`로 저장소 최상위 폴더로 돌아옵니다.

<a id="full"></a>
## 2. 전체 설치와 실행

이 절의 명령은 **README.md와 erp, backend, frontend 폴더가 함께 있는 위치**에서 실행합니다. 아직 코드를 받지 않았다면 1절의 첫 번째 명령 묶음만 실행하세요.

> **새 로컬 시연 환경에서만 설치하세요.** 설치 프로그램이 ERPNext 관리자 설정을 변경하고 가상 거래를 생성합니다. 실제 회사 ERP나 공유 운영 DB에 실행하지 마세요. 기존 시연 환경은 [다시 켜기](#restart)를 참고하세요.

[Python 3.12](https://www.python.org/downloads/)와 [Docker Desktop](https://www.docker.com/products/docker-desktop/)을 설치하고 Docker Desktop을 실행합니다. `docker info`에 서버 정보가 표시되고 `docker compose version`이 성공해야 합니다. 처음에는 이미지와 패키지 다운로드가 필요합니다.

### macOS / Linux

```sh
python3 --version
docker info
docker compose version
./erp/install.sh
```

설치가 끝나면 다음 명령을 실행합니다. 첫 번째는 구매와 품질 증빙을 추가하고, 두 번째는 부서별 비교에 쓰는 LOT와 설계 문서를 만듭니다.

```sh
erp/.venv/bin/python erp/seed/seed_erpnext.py --docs
erp/.venv/bin/python erp/seed/seed_erpnext.py --full
./scripts/dev.sh
```

### Windows PowerShell

```powershell
py -3.12 --version
docker info
docker compose version
py -3.12 erp/install.py
```

설치 완료 후 같은 창에서 아래 명령을 실행합니다. 가상환경을 별도로 활성화할 필요가 없습니다.

```powershell
.\erp\.venv\Scripts\python.exe erp/seed/seed_erpnext.py --docs
.\erp\.venv\Scripts\python.exe erp/seed/seed_erpnext.py --full
py -3.12 scripts/dev.py
```

### 첫 실행에서 확인할 것

- 관리자 비밀번호 입력 시 Enter를 누르면 자동 생성됩니다. 설치 프로그램이 루트의 `.env`에 저장합니다. 파일을 직접 공유하거나 Git에 추가하지 마세요.
- 초기 설치는 기본 LOT **R-2411-07**을 만듭니다. `--docs`와 `--full` 실행 중 **ERROR**가 나오면 해당 단계를 먼저 확인하세요. 기본 설치를 다시 실행하면 거래가 중복될 수 있습니다.
- 실행 스크립트가 처음에 백엔드 가상환경과 화면 패키지를 준비합니다. 서버 창을 열어 둔 채 브라우저에서 [ERP Copilot](http://localhost:5173)을 엽니다. **ERPNext 실시간** 표시를 확인하세요. **예시 데이터**는 연결 실패 시 표시할 수 있는 저장본입니다.
- 새 터미널을 저장소 루트에서 열고 macOS는 `python3 scripts/check_setup.py`, Windows는 `py -3.12 scripts/check_setup.py`를 실행합니다. 화면, 백엔드, 시연 환경과 두 LOT가 모두 **[확인]**이면 실시간 시연 준비가 끝납니다. 로그인 필수 환경은 브라우저에서 계정별로 확인합니다.

| 로컬 주소 | 확인할 내용 |
| --- | --- |
| [5173 부서별 흐름도](http://localhost:5173/#/flow?lot=R-2412-03&view=departments) | 생산 부서를 선택하고 다음 할 일과 근거 문서 열기 |
| [8001 상태 확인](http://localhost:8001/health) / [API 문서](http://localhost:8001/docs) | `{"status":"ok"}` 응답과 요청 형식 |
| [8080 ERPNext](http://localhost:8080) | 시연 관리자 계정 `Administrator`와 로컬 `.env`의 `ERP_PASSWORD`로 로그인 |

처음에는 **조회만** 해 보세요. 부서 및 연결선 설명은 읽기 전용입니다. 성적서 검사는 `backend/samples`의 가상 PDF를 사용할 수 있습니다. 실시간 환경에서 변경 요청을 승인하면 ERPNext 기록이 바뀝니다. 시연 기본 설정은 인증이 꺼져 있습니다. 사내 배포 전에는 [별도 계정과 권한 설정](docs/internal-mode.md)을 확인하세요.

<a id="restart"></a>
### 종료와 다시 켜기

개발 서버는 터미널에서 `Ctrl+C`로 종료합니다. ERPNext까지 끄려면 루트에서 다음 명령을 실행합니다. 데이터는 유지됩니다.

```sh
docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml stop
```

다음에는 Docker Desktop을 켠 후 다음 명령으로 ERPNext를 시작합니다. 설치와 가상 데이터 생성은 반복하지 않습니다.

```sh
docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml start
```

이후 macOS는 `./scripts/dev.sh`, Windows는 `py -3.12 scripts/dev.py`를 실행합니다. `frontend/package-lock.json`이 바뀌었다면 먼저 `frontend`에서 `npm ci`를 다시 실행하세요.

<a id="model"></a>
## 3. 로컬 AI 모델 연결 (선택)

[Ollama](https://ollama.com/download)를 설치해 실행합니다. 앱이 실행 중이면 다음 명령으로 모델을 준비합니다. 서버에 연결되지 않으면 별도 창에서 `ollama serve`를 실행하고 다시 시도하세요.

```sh
ollama pull qwen3.5:4b
ollama list
```

루트 `.env`에서 `LLM_MODE=auto`, `LLM_MODEL=qwen3.5:4b`를 확인한 뒤 개발 서버를 다시 시작합니다. [모델 상태](http://localhost:8001/agent/status)에서 `llm`과 `model`을 확인하세요. 모델을 끄려면 `LLM_MODE=off`로 바꾸고 재시작합니다.

모델 없이도 ERP 조회와 규칙 기반 안내를 사용할 수 있습니다. 부서 설명은 ERP 근거에서 문서와 누락 사유를 구성합니다. 점검 후보가 여러 개일 때 로컬 모델이 추천 순서를 고를 수 있습니다. 일반 대화에는 로컬 모델이 필요합니다.

<a id="team"></a>
## 4. 팀 개발

`dev`에서 자기 작업용 브랜치를 만듭니다. 아래 이름은 예시입니다. 팀원과 겹치지 않게 바꾸세요.

```sh
git switch dev
git pull --ff-only origin dev
git switch -c feat/frontend-lot-filter
```

| 작업 | 먼저 볼 코드 |
| --- | --- |
| 화면과 2D·3D 흐름도 | [FlowView](frontend/src/FlowView.tsx), [DepartmentMap](frontend/src/DepartmentMap.tsx), [FlowSpace](frontend/src/FlowSpace.tsx) |
| AI 질문, 부서 설명 | [DepartmentBrief](frontend/src/DepartmentBrief.tsx), [chat](backend/app/agent/chat.py), [department](backend/app/agent/department.py) |
| ERP 연동, 공통 문서 모델 | [ERPNext 조회](backend/app/flow/erpnext.py), [흐름 생성](backend/app/flow/builder.py), [접근 권한](backend/app/access.py) |
| 성적서 검사와 승인 | [검사 절차](backend/app/agent/graph.py), [판정](backend/app/agent/judge.py), [변경 반영](backend/app/changes.py) |

[기여 방법과 테스트](CONTRIBUTING.md) · [팀별 과제와 피드백 양식](docs/team-guide.md) · [API 명세](docs/api.md) · [설계 변경 기준](docs/engineering.md) · [반도체 시연](docs/semiconductor-demo.md) · [성적서 시연](docs/demo-1223.md) · [평가 방법](eval/README.md)

## 자주 막히는 부분

| 증상 | 확인할 것 |
| --- | --- |
| GitHub에서 저장소를 찾을 수 없음 | 초대를 수락한 계정으로 인증했는지, 주소가 `erp-copliot`인지 확인합니다. |
| `npm ci`에서 package-lock.json을 못 찾음 | `frontend` 폴더에서 실행했는지 확인합니다. Node.js 24를 권장합니다. |
| `Permission denied` 또는 Python 가상환경 생성 실패 | macOS에서 `bash erp/install.sh`와 `bash scripts/dev.sh`를 사용할 수 있습니다. Linux는 Python venv 패키지도 필요합니다. |
| 포트가 이미 사용 중 | 먼저 실행한 터미널을 확인합니다. 전체 실행은 5173, 8001, 8080을 사용하고 저장본은 5174를 사용합니다. |
| 화면에 시연 재생만 표시 | 5174는 저장본 전용입니다. 5173에서 **시연 및 개발 설정**을 열고 시연 재생을 끕니다. |
| 비교 LOT가 보이지 않음 | `--full` 단계의 오류와 ERPNext 상태를 확인합니다. 시연 전표는 2026년 거래일을 사용합니다. |
| 실시간 화면에서 원본 또는 일부 자료가 보이지 않음 | ERP 로그인과 자료 열람 권한을 먼저 확인합니다. 조회 제한과 문서 누락은 구분합니다. |
