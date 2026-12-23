# Windows에서 ERPNext 실제 승인·등록 녹화하기

이 안내는 **전용 시연 ERPNext에 테스트 문서를 실제로 기록하는 촬영용**입니다. 회사 ERP 주소, .env, 팀원의 계정·DB를 복사할 필요가 없습니다. 일반 부서별 시연(18350)은 계속 읽기 전용입니다. [사내 배포와 일반 성적서 등록](INSPECTION.md)은 별도 경로입니다.

## 설치 및 실행

1. Windows에 Python **3.11과 3.12**(Windows용 `py` 실행기 포함), Node.js 24와 npm, Docker Desktop, Microsoft Edge 또는 Chrome을 준비합니다. Docker Desktop을 실행하고 로컬 Linux 컨테이너가 준비될 때까지 기다립니다. 한글 PDF에 Windows 맑은 고딕을 사용합니다.
2. [전환 브랜치 ZIP](https://github.com/importyuminasyum/erp-copliot/archive/refs/heads/feat/django-vue-p0.zip)을 **전부 압축 해제**합니다. Git 사용자는 아래 명령을 사용할 수 있습니다.
3. 저장소의 **`scripts\record_approval.bat`** 을 더블클릭합니다. 전용 ERPNext가 없으면 기존 준비 도구가 Docker 이미지와 가상 회사·계정을 준비합니다. 최초 설치 시 인터넷이 필요합니다. 기존 ERP가 18348에서 실행 중이면 재사용합니다.
4. 콘솔에서 **N → Enter**를 누르면 이번 촬영 전용 LOT와 입고 초안이 각각 1건 생깁니다. 열린 창을 유지하고 [녹화 화면](http://127.0.0.1:18351/)으로 이동합니다. 자동으로 열리지 않으면 Edge나 Chrome에서 이 주소를 직접 여세요. `localhost` 대신 `127.0.0.1`을 사용합니다.

**처음 받는 경우** · PowerShell

```powershell
git clone -b feat/django-vue-p0 --single-branch https://github.com/importyuminasyum/erp-copliot.git erp-copliot-django
cd erp-copliot-django
.\scripts\record_approval.bat
```

**이미 전환 브랜치가 있는 경우** · 저장소 루트에서 실행합니다. 개인 변경이 있으면 먼저 작업 브랜치에 보관하세요. 기존 녹화 서버가 있다면 Ctrl+C로 종료합니다.

```powershell
git status
git switch feat/django-vue-p0
git pull --ff-only origin feat/django-vue-p0
.\scripts\record_approval.bat
```

## 촬영 순서

| 구간 | 화면과 동작 | 강조할 내용 |
| --- | --- | --- |
| 0~5초 | **품질 등록자 → ERP 등록 검토** | 이번 촬영의 PDF와 품번 RD-80, LOT를 대조합니다. |
| 5~10초 | 확인란 선택 → **승인 내용 확인 → 품질 승인 요청** | 표본 1개, 백래시 1.4 arcmin이 상한 1.0을 초과합니다. 승인 대기 중에는 품질검사가 생성되지 않습니다. |
| 10~17초 | **계정 선택으로 돌아가기 → 품질 승인자 → 검사 근거 검토** | 같은 원본을 확인하고 사유에 “성적서와 입고 초안 대조 완료”를 입력합니다. |
| 17~21초 | **승인하고 ERP 초안 저장** | 품질검사 번호, 불합격 결과, ERP에서 다시 받은 비공개 PDF를 보여 줍니다. |
| 21~25초 | **`scripts\record_result.bat`** 실행 → ERPNext 오른쪽 **Attachments**의 PDF 클릭 | 같은 문서번호와 원본을 확인합니다. 전환 대기 시간은 편집에서 잘라냅니다. |

ERPNext 확인용 실행 파일은 마지막으로 저장된 촬영 건을 별도 브라우저에서 엽니다. 이 PC의 시연 품질 승인자 계정으로 로그인하며 창을 닫으면 종료합니다. 결과 조회만 할 때는 해당 파일만 다시 실행할 수 있습니다. **Submit은 누르지 마세요.** `Draft`는 최종 제출 전 상태이고 `Rejected`는 검사 불합격입니다. 승인자는 불합격 결과의 **기록**을 승인합니다. 입고 확정이나 재고 반영은 하지 않습니다.

**녹화용 멘트**

“성적서에서 읽은 품번과 LOT를 ERP와 대조합니다. 백래시가 기준을 초과해 불합격입니다. 등록자가 요청하고 다른 품질 담당자가 확인해 승인합니다. ERPNext에서 같은 문서번호를 열면 검사 결과와 원본 PDF가 함께 저장된 것을 볼 수 있습니다.”

## 이어 찍기와 문제 해결

- **기존 장면을 다시 열 때** 녹화 서버가 켜져 있으면 브라우저에서 새로고침합니다. 서버를 종료했다면 `record_approval.bat`에서 **R → Enter**를 선택합니다. 새 전표 없이 마지막 문서를 엽니다. 저장 완료 건은 품질 승인자로 확인합니다.
- **새로 승인할 때** 기존 녹화 서버를 Ctrl+C로 종료하고 다시 N을 선택합니다. 이전 기록은 보존되고 새 테스트 자료가 생성됩니다. 촬영용 원본은 `portal\.state\recording\last.pdf`에도 저장되며 새 촬영 시 교체됩니다.
- **화면이 오래된 경우** 전용 ERP가 실행된 상태에서 저장소 루트에서 `py -3.11 -X utf8 portal\record_approval.py --setup`을 실행합니다.
- **설치만 확인하려면** `.\scripts\record_approval.bat --check`로 한글 PDF와 화면 빌드를 검사합니다. 이 명령은 ERP에 접속하지 않습니다. `py -0p`로 3.11과 3.12, `node -v`와 `npm.cmd -v`로 Node와 npm을 확인할 수 있습니다.
- **Docker 또는 계정 오류**가 있으면 [기존 전용 ERP 준비 안내](../docs/showcase.md)를 확인합니다. 다른 PC의 DB나 계정 파일을 복사하지 마세요. 시연 ERP를 처음 준비한 Windows 사용자로 실행하세요.
- **반영 확인 필요**가 표시되면 새로 요청하기 전에 전용 ERP에서 해당 입고번호를 조회하세요. 원본 첨부와 초안 생성은 별도 작업입니다. 네트워크 오류 후 자동으로 재전송하지 않습니다.

## 동작 범위

- 18351은 이 PC의 촬영 전용 포털이며 18348은 로컬 Docker 프로젝트 `erp-copilot-showcase`의 ERPNext입니다. 가상 회사, 메일 중지, 예약 실행 중지 및 부서별 역할을 확인합니다. 이 경로에서는 회사 ERP 주소를 입력받지 않습니다.
- 한 번에 이번 촬영용 성적서와 지정된 입고 초안만 처리합니다. 등록자와 승인자는 서로 다른 시연 ERP 계정이며 한 사람이 두 역할을 전환해 시연할 수 있습니다. 실제 운영용 인증 절차와 구분하세요.
- ERPNext에 품질검사 초안을 생성하고 승인 직후 비공개 첨부를 다시 내려받아 원본과 대조합니다. 등록 완료 화면과 ERPNext는 같은 문서번호를 표시합니다. 촬영 계정, 인증 정보, 감사 DB, 생성한 원본은 Git에 포함되지 않습니다.
