# ERPNext

ERPNext v16(무료 오픈소스)을 설치해서 씁니다. 코어 코드는 고치지 않고 API로만 연동합니다.

## 설치 — 명령 하나

준비물: Docker Desktop (메모리 8GB 이상 할당), Python 3.10+. 저장소 맨 위 폴더에서:

```bash
./erp/install.sh
```

스크립트가 하는 일:

1. Docker가 켜져 있는지 확인
2. 공식 frappe_docker를 고정 버전(ERPNext v16.63.0)으로 받아 `erp/.frappe_docker/`에 둠 (git에 안 올라감)
3. 컨테이너 시작 → http://localhost:8080
4. 설치 마법사를 자동 완료: 국가 `Korea, Republic of`, 통화 `KRW`, 시간대 `Asia/Seoul`, 회사 `ETA Robotics` (약어 `ETA`)
5. 기본 관리자 비밀번호(`admin`)를 새 값으로 바꾸고 `.env`의 `ERP_PASSWORD`에 저장 (입력 안 하면 자동 생성)
6. 아래 설정과 가상 데이터 넣기 (`seed/seed_erpnext.py`)

다시 실행해도 안전합니다. 이미 된 단계는 건너뜁니다.
이미 ERPNext가 떠 있으면 `SKIP_DOCKER=1 ERP_URL=http://주소 ./erp/install.sh` 로 설정·데이터만 넣을 수 있습니다.

| 하고 싶은 것 | 명령 |
| --- | --- |
| 멈추기 / 다시 켜기 | `docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml stop` / `start` |
| 완전히 지우고 처음부터 | `docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml down -v` 후 `.env`의 `ERP_PASSWORD=` 비우고 다시 설치 |

> 확인 범위: 4~6단계는 새로 만든 ERPNext v16 사이트에서 끝까지 돌려 확인했습니다. 1~3단계(Docker)는 작업 환경에서 Docker Hub가 막혀 있어 아직 실제로 돌려 보지 못했습니다. 처음 실행하는 사람이 결과를 알려 주세요.

## 데이터 넣을 때 켜는 설정

- 재고 설정 → "Activate Serial / Batch No for Item" 켜기 (안 켜면 LOT·시리얼 품목을 만들 수 없음)
- 감속기 RD-80 품목 → "Inspection Required before Purchase" 켜기 (안 켜면 품질검사를 만들 수 없음)

## 확인된 점 (12/10)

| 기능 | 결과 |
| --- | --- |
| 품목·BOM·다단계 전개 | 됨 |
| LOT·시리얼 추적 | 됨 (설정 필요) |
| 품질검사 기록 | 됨 (품목별 설정 필요). 불합격 검사가 붙은 입고는 제출이 막힘 |
| LOT → 모듈 → 로봇 → 고객 추적 | 됨: 리포트 `Serial No and Batch Traceability` (Forward) |
| 불합격 LOT 자동 차단 | 안 됨 → 승인 후 우리 쪽에서 LOT 사용 중지 반영 |
| API 읽기·쓰기 | 됨 |

생산 기록은 재고 이동(Stock Entry, 유형 Manufacture)으로 넣어야 추적에 잡힙니다.
추적 리포트 결과는 같은 로봇이 여러 번 나오는 긴 표라서, 백엔드에서 중복을 없애고 정리합니다.
