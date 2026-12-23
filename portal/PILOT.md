# ERP Copilot 사내 시험 배포

## 준비 범위

Linux 한 대, 회사 전용 저장소 한 곳, ERPNext 직원별 계정, 단일 WSGI 워커를 사용하는 읽기 전용 시험 구성입니다. 기존 ERP와 DB를 공유하지 않습니다. ERP 로그인 세션은 프로세스 메모리에 있어 재시작 시 재로그인해야 합니다. 다중 워커·고가용성·실제 고객 환경은 별도 검증이 필요합니다.

## 패키지 준비

저장소 루트의 `portal`에서 Python 3.11 가상환경과 Node 24를 사용합니다. 리눅스에서는 Apple Vision 기반 스캔 OCR을 사용할 수 없습니다.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt gunicorn
npm --prefix web ci
npm --prefix web run build
python tools/check_pilot.py
```

마지막 명령은 임시 저장소와 연결되지 않는 예시 ERP 주소를 사용합니다. Django 배포 설정, 마이그레이션, HTTPS 전환, 인증 전 접근 제한, Vue 빌드를 확인합니다. 회사 ERP 접속 여부는 확인하지 않습니다.

## 사내 담당자가 제공할 설정

프로세스 관리자에서 아래 값을 주입합니다. 예시 도메인과 역할은 실제 사내 값으로 바꿉니다. `PORTAL_SECRET`은 회사별로 발급한 무작위 장기 키를 비밀 저장소에서 주입합니다. 저장소와 ZIP에는 키, 계정 파일, DB를 넣지 않습니다. 전용 계정으로 실행하고 데이터 디렉터리는 해당 계정만 읽을 수 있게 준비합니다.

```sh
export PORTAL_MODE=erp PORTAL_NIST_ONLY=0 PORTAL_ERP_WRITE=0
export PORTAL_HOST=copilot.example.internal
export PORTAL_ERP_URL=https://erp.example.internal
export PORTAL_TEAMS='설계,구매,품질,생산,영업'
export PORTAL_DATA_ROOT=/var/lib/erp-copilot
python manage.py migrate --plan
python manage.py migrate --noinput
python manage.py check --deploy
gunicorn config.wsgi:application --bind 127.0.0.1:18350 --workers 1 --threads 4 --timeout 120
```

이 설정은 한 호스트에만 HTTPS 정책을 적용합니다. 하위 도메인 적용과 공개 브라우저 사전 등록은 회사 도메인 관리자가 별도로 결정할 사항입니다. 배포 점검에서 W005와 W021을 별도로 보고하며 그 밖의 경고는 시험 배포 전에 해결합니다.

사내 HTTPS 프록시에서 위 루프백 주소로만 연결합니다. 요청 Host를 유지하고 클라이언트가 보낸 전달 헤더를 제거한 뒤 프록시가 직접 `X-Forwarded-Proto: https`를 설정합니다. Gunicorn의 신뢰할 수 있는 프록시 범위를 루프백으로 유지합니다. 원본 주소, 포트, 인증서 및 8MB 문서 업로드를 확인합니다. `/ready/`는 DB 테이블과 웹 빌드의 준비 상태만 반환합니다. ERP 점검은 직원 계정으로 별도 수행합니다.

`PORTAL_PROGRESS_DIRECTORY`와 `PORTAL_PRODUCT_LINKS`는 담당자가 승인한 읽기 전용 목록에만 지정합니다. 사내 모드에 가상 출하·시연 계정 파일을 옮기지 않습니다. NIST 실측이 필요한 시험 환경에서만 별도로 `python manage.py load_nist`를 실행합니다.

## 부서별 확인 기준

| 담당 | 확인 경로 | 통과 기준 |
| --- | --- | --- |
| 설계 | 품번과 ECN·ECR 검색 | 같은 제품 이력으로 이동하고 실제 열람 가능한 원본만 열림 |
| 구매 | 발주 문서와 인계 기한 | 화면과 에이전트의 지연 근거가 일치 |
| 품질 | 불합격 근거, 요청·반려 | 시연에서 본인 승인 차단, 재요청 및 감사 이력 확인 |
| 생산 | 작업 지시와 LOT 추적 | 2D·3D 전환 시 필터 및 경로 유지 |
| 영업 | 출하 고객과 인계 접수 | 시연에서 승인 전 접수 불가, 타 부서 비공개 기록 제외 |

전용 시연 ERP와 Chrome을 준비한 개발 환경에서는 18350 포트를 비운 뒤 아래 명령으로 회귀 검증합니다. 임시 포털 DB에만 요청을 만들고 서버를 종료합니다.

```sh
python manage.py test
PORTAL_NIST_ONLY=0 python tools/browser_suite.py
PORTAL_NIST_ONLY=1 python tools/browser_suite.py
```

## 품질검사 초안 등록 시험

위 구성은 ERP 읽기 전용입니다. 별도로 허가된 시험 환경에서만 [품질 부서 역할 지정, 쓰기 설정과 승인 절차](INSPECTION.md#사내-모드에서-실제-저장하기)를 따르세요. 업데이트 후 사내 데이터 경로에 `workspace.0005_inspection_draft`까지 마이그레이션을 적용합니다.

## 되돌리기

배포 전에 기존 프로세스를 정지하고 직전 코드·Vue 빌드와 데이터 디렉터리 전체를 일관된 시점으로 보관합니다. 오류 시 새 프로세스를 정지하고 새 감사 기록을 별도로 보존한 뒤 직전 앱과 호환되는 저장소로 복구합니다. 다시 읽기 전용으로 시작해 준비 상태, 부서별 조회와 미처리 요청을 대조합니다. 승인 처리 중이던 건은 ERP 결과 확인 전에 재전송하지 않습니다.
