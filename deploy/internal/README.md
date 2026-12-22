# 사내 시범 운영용 Docker 구성

기존 ERPNext를 그대로 두고 회사 계정으로 로그인하는 Copilot 화면과 API를 따로 실행합니다. 기존 시연용 `docker-compose.yml`과 독립된 Compose 프로젝트이며, ERP 설치·초기화·데이터 입력 작업은 수행하지 않습니다.

| 구성 | 역할 |
| --- | --- |
| `web` | nginx가 사내 화면을 제공하고 `/api/` 접두어를 제거해 API로 전달합니다. 기본 호스트 주소는 `127.0.0.1:18750`입니다. |
| `api` | `production` 모드의 API를 워커 1개로 실행합니다. 호스트 포트를 열지 않습니다. |
| `records` | 운영 전용 볼륨에 승인·감사 SQLite DB, 처리 체크포인트, 업로드 파일을 보존합니다. |
| `check` | `tools` 프로필로만 사용하는 일회성 [사내 설정 점검 도구](../../docs/internal-readiness.md)입니다. |

## 흐름도 승인 기한 설정

`INTERNAL_APPROVAL_DAYS`를 비우면 [문서 진행 현황](../../docs/employee-inbox.md)에서 Copilot 변경 요청의 승인 대기 일수만 표시합니다. 회사가 정한 기준이 있을 때만 0~3650 사이 달력일 수를 입력하세요. 예를 들어 3을 설정하고 12월 18일에 등록한 요청은 21일까지 기한 내로 보며 22일에 1일 지연으로 표시합니다. 기준일은 `INTERNAL_TZ`를 따릅니다. 이 설정은 기존 대기 건에도 적용되며 승인 권한, ERP 배정 기한과 원본은 바뀌지 않습니다.

## 1. 준비

Docker BuildKit과 Docker Compose v2.20 이상을 사용합니다. 아래 명령은 Bash 또는 Zsh에서 저장소 루트를 기준으로 실행합니다. Docker가 회사의 기존 ERP 주소로 연결할 수 있어야 합니다. 컨테이너 안에서 `localhost`는 그 컨테이너 자신을 가리킵니다.

[사내 운영 안내](../../docs/internal-mode.md)에 따라 부서와 승인 역할을 ERP 관리자에게 확인하세요. 설정 파일은 저장소 밖에 두고, [빈 양식](.env.example)을 처음 한 번만 복사합니다.

```sh
export INTERNAL_ENV_FILE="$HOME/.config/erp-copilot/internal.env"
mkdir -p "$HOME/.config/erp-copilot"
cp -n deploy/internal/.env.example "$INTERNAL_ENV_FILE"
chmod 600 "$INTERNAL_ENV_FILE"
```

파일을 열어 아래 네 항목을 채웁니다. 셸의 같은 이름을 가진 변수가 파일보다 우선하므로 이전 설정이 남아 있지 않은지 확인하세요.

| 필수 변수 | 설정할 값 |
| --- | --- |
| `INTERNAL_ERP_URL` | API 컨테이너가 접근할 기존 회사 ERPNext의 기본 주소 |
| `INTERNAL_TEAM_ROLES` | 로그인 대상 부서의 실제 ERP 역할명. 여러 개면 쉼표로 구분 |
| `INTERNAL_APPROVER_ROLES` | 승인 담당자에게 부여된 역할명. 부서 전체에 부여하는 역할과 구분 |
| `INTERNAL_CORS_ORIGINS` | 브라우저로 접속할 화면의 정확한 출처. 로컬 단독 점검 시 `http://127.0.0.1:18750` |

- `INTERNAL_ERP_READ_ONLY=1`이 기본입니다. 업무 조회와 문서 분석은 가능하며 ERP 할 일 완료와 변경 요청 승인·거절·재반영을 서버에서 막습니다. 접수한 PDF, 분석 결과, 변경 제안, 감사 이력은 코파일럿에 저장됩니다.
- `INTERNAL_SEPARATE_APPROVAL=1`이 기본입니다. ERP 변경을 허용해도 본인 등록 건과 등록자가 불명확한 건은 승인·거절·재반영할 수 없습니다. 별도의 승인 담당자가 같은 부서 요청을 읽고 ERP에서 대상 LOT를 변경할 권한이 있는지 확인하세요. 거부된 시도는 **변경 요청 결재 차단**으로 감사 기록에 남습니다. 개인 배정 업무 완료에는 적용되지 않습니다.
- `INTERNAL_TZ`는 기본 `Asia/Seoul`입니다. ERP 업무 기준일과 같은 시간대로 맞추세요. 운영 보고서는 한국 시각으로 표기합니다.
- `INTERNAL_PORT`는 호스트의 로컬 포트입니다. 변경 시 로컬 점검 주소와 허용 출처도 맞추세요.
- `INTERNAL_COMPANY_NAME`과 `INTERNAL_ERP_WEB_URL`은 선택 사항이며 화면 빌드에 포함됩니다. 공개 가능한 회사명과 브라우저용 ERP 주소만 넣고, 변경하면 `web`과 `check`를 다시 빌드하세요.
- `INTERNAL_PDF_DAYS`는 기본 30일입니다. 회사 정책에 따라 운영 볼륨과 백업의 보존 기한도 별도로 정합니다.
- 모델 사용은 기본적으로 꺼져 있습니다. 승인된 사내 모델을 연결할 경우 `INTERNAL_LLM_MODE=auto`, `INTERNAL_LLM_BASE_URL`, `INTERNAL_LLM_MODEL`을 함께 설정하세요. 이 구성에는 모델 서버, macOS 전용 이미지 OCR 실행 파일, 시연 자료가 들어 있지 않습니다.

개인 계정과 비밀번호, 토큰은 설정 파일이나 빌드 인자에 넣지 마세요. 임직원이 화면에서 본인의 ERP 계정으로 로그인합니다. 기존 시연 서버의 계정과 DB 연결 설정은 가져오지 않습니다.

## 2. 구성과 빌드 확인

```sh
export DOCKER_BUILDKIT=1
docker compose --env-file "$INTERNAL_ENV_FILE" -f deploy/internal/compose.yaml --profile tools config --quiet
docker compose --env-file "$INTERNAL_ENV_FILE" -f deploy/internal/compose.yaml --profile tools build api web check
docker compose --env-file "$INTERNAL_ENV_FILE" -f deploy/internal/compose.yaml --profile tools run --rm --no-deps check
```

첫 명령의 설정 검사는 서비스를 시작하지 않습니다. `--quiet`를 유지하면 해석된 실제 설정값을 출력하지 않습니다. 이미지 빌드에는 기반 이미지와 패키지를 받을 수 있는 환경이 필요합니다. 마지막 명령은 [점검 스크립트](../../scripts/check_internal.py)로 같은 서버 환경과 화면 빌드를 오프라인 검사합니다. 첫 실행 시 전용 볼륨이 생성될 수 있습니다.

[Dockerfile.dockerignore](Dockerfile.dockerignore)는 저장소 루트를 컨텍스트로 쓰는 [전용 Dockerfile](Dockerfile)에만 적용됩니다. 허용된 API 소스, 화면 소스와 잠금 파일, 점검 스크립트, nginx 설정만 전달합니다. 시연용 파일이나 계정 선택 화면이 컨텍스트에 들어오면 화면 빌드가 중단됩니다. 별도의 시연 자료 없이 Vite를 `internal` 모드로 실행합니다. 저장소 전체의 TypeScript 검사는 기존 CI 또는 개발 환경의 `frontend`에서 `npm run build:internal`로 진행합니다.

## 3. 실행과 최소 동작 확인

```sh
docker compose --env-file "$INTERNAL_ENV_FILE" -f deploy/internal/compose.yaml up -d --wait api web
docker compose --env-file "$INTERNAL_ENV_FILE" -f deploy/internal/compose.yaml ps
docker compose --env-file "$INTERNAL_ENV_FILE" -f deploy/internal/compose.yaml exec -T web nginx -t
docker compose --env-file "$INTERNAL_ENV_FILE" -f deploy/internal/compose.yaml --profile tools run --rm --no-deps check --api-url http://web:8080/api
```

1. `api`와 `web`이 모두 정상 상태이고, 웹의 호스트 포트가 `127.0.0.1`에만 연결되는지 확인합니다.
2. 마지막 명령은 nginx를 거쳐 `/api/health`와 `/api/auth/mode`에만 접속합니다. 상태, 운영 로그인 모드, ERP 조회 전용 여부, 등록자와 승인자 분리 여부, 승인 역할을 대조하며 ERP에는 로그인하지 않습니다.
3. 같은 호스트의 브라우저에서 `http://127.0.0.1:18750`을 열어 사내 로그인 화면이 나타나는지 확인합니다. 시연 계정 선택 화면이 보이면 배포를 중단하고 빌드 대상과 프록시를 확인합니다.
4. 회사 사용을 시작하기 전 [실제 계정 확인 절차](../../docs/internal-readiness.md#4-실제-계정으로-확인할-부분)에 따라 승인된 스테이징 계정으로 문서 열람 범위와 로그아웃을 확인합니다. 서비스 점검만으로 ERP 권한이나 승인 작업 성공 여부까지 검증되지는 않습니다.

## 4. 사내 연결과 운영

- 사내 접속은 같은 호스트에 있는 기존 TLS 종단이 승인된 사내 주소의 요청을 `http://127.0.0.1:18750`으로 전달하게 구성합니다. Docker 호스트 포트를 외부로 개방하지 마세요. 화면은 도메인 루트에서 제공하고 외부 프록시는 `/api/` 경로를 그대로 유지합니다.
- 외부 프록시에서도 `Authorization`과 `X-Copilot-Environment` 헤더를 전달합니다. 채팅 스트리밍을 위해 응답 버퍼링과 캐시를 끄고 읽기 대기 시간과 업로드 제한은 [nginx 설정](nginx.conf)과 맞춥니다. 앱의 파일별 업로드 제한은 그대로 적용됩니다.
- 조회 전용을 해제할 경우 시험 ERP에서 승인자와 작업 책임자가 검증한 뒤 `INTERNAL_ERP_READ_ONLY=0`을 명시하고 API를 재생성합니다. 온라인 점검 결과와 로그인 화면 진입 후 홈의 표시를 다시 확인합니다. 자동 로그인은 사내 화면에 제공하지 않습니다.
- 세션과 작업 잠금은 단일 프로세스를 전제로 합니다. API를 여러 인스턴스로 늘리지 마세요. API 재기동 후에는 다시 로그인해야 합니다.
- 운영 볼륨은 컨테이너의 UID 10001이 쓰도록 구성합니다. 첫 기동 전에 기존 볼륨을 재사용한다면 소유권과 복구 절차를 확인합니다. [오프라인 백업과 복구 검증](records.md)에 따라 서비스 중지 후 승인·감사 DB, 체크포인트와 첨부를 함께 보관하고 새 폴더에서 복구를 검증하세요.
- 일시 정지는 아래 명령으로 진행합니다. 볼륨 삭제 옵션을 사용하지 마세요.

```sh
docker compose --env-file "$INTERNAL_ENV_FILE" -f deploy/internal/compose.yaml stop
```
