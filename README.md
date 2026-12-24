# ERP Copilot

**“새 도면을 보냈는데, 어제 만든 제품에도 적용됐나요?”**

ERP는 회사가 주문·구매·생산·검사·출하 기록을 함께 관리하는 시스템입니다. ERP Copilot은 직원이 **기존 ERP를 계속 쓰면서** 부서별 기록을 한 제품 기준으로 확인하도록 돕는 제조업 사내 웹 앱입니다. ERPNext에 연결해 검증했습니다.

[회사에 설명하는 2쪽 소개서](docs/portfolio/ERP-Copilot.pdf) · [프로젝트 사례](docs/portfolio/README.md) · [팀 기여와 구현 근거](docs/portfolio/TEAM.md) · [성능 비교와 한계](docs/portfolio/RESULTS.md) · [설치·실행](#start-local)

| 직원이 하려는 일 | 코파일럿에서 하는 일 |
| --- | --- |
| 메뉴 이름을 몰라도 도면 찾기 | AI 에이전트에 품번으로 질문하고 내 계정으로 열 수 있는 원본을 확인합니다. |
| 배포한 도면과 실제 생산 기록 대조 | 2D로 인계가 멈춘 부서를 보고 3D로 연결된 완제품과 출하 전표를 따라갑니다. |
| 협력사 자료를 사내 양식으로 옮기기 | PDF 표, 다른 엑셀 또는 붙여넣은 텍스트를 대조한 뒤 사본으로 저장합니다. 지정 성적서의 ERP 등록에는 별도 승인이 필요합니다. |

**처음 보는 분께**　[공개 제품 소개](https://importyuminasyum.github.io/erp-copilot-landing/)에서 예시 화면을 볼 수 있습니다. 로컬에서는 아래 [처음 실행하기](#start-local)를 따라 NIST 실측 자료로 시작하세요. 가상 회사의 제품 이력은 전용 시연 ERP가 필요합니다.

**이번 업데이트**　[포털 로그인과 설치](portal/README.md#배포-페이지-로그인) 화면을 추가했습니다. 서버를 실행한 뒤 [/welcome/](http://127.0.0.1:18350/welcome/)에서 로그인할 수 있습니다. 기존 설치는 실행 명령에 `--setup`을 추가해 다시 빌드하세요. 브라우저 앱을 설치해도 서버가 필요합니다. 관리자가 별도로 준비한 ZIP은 비밀번호로 인증한 세션에서만 받을 수 있습니다.

[기술 설명과 환경 설정](portal/README.md) · [전용 ERP 권한 대조](portal/P2-verification.md) · [팀 개발 방법](CONTRIBUTING.md) · [기존 시연본 dev](https://github.com/importyuminasyum/erp-copliot/tree/dev)

<details>
<summary>기존 발표 화면과 Windows 실습 자료</summary>

[초기 발표용 ZIP](docs/presentation/ERP-Copilot-Workflow.zip) · [화면 10장과 예시 HTML](docs/presentation/ERP-Copilot-Workflow.html) · [직원 시연 순서](portal/DEMO.md#직원의-업무-흐름-따라가기)

[Windows 전용 승인·등록 녹화 안내](portal/RECORDING.md)를 먼저 읽으세요. 촬영 환경은 전용 ERP에 테스트 문서를 저장합니다. 일반 시연은 ERP 읽기 전용입니다.

</details>

## ERP Copilot에서 ERPNext로 성적서 직접 업로드

**품질 등록자가 RD-80 성적서를 올리고 다른 승인자가 검토하면 ERPNext에 품질검사 초안과 비공개 원본 파일이 저장됩니다.** 검사 결과가 불합격이어도 기록 등록을 승인할 수 있습니다. 최종 제출과 입고 확정은 별도입니다.

[품질검사 등록 방법과 검증 결과](portal/INSPECTION.md) · [처음 설치](#start-local) · [기존 설치 업데이트](#전환본을-업데이트할-때) · [전용 ERP 준비](docs/showcase.md)

| 실행 목적 | macOS · Linux | Windows PowerShell |
| --- | --- | --- |
| ERP 없이 NIST 실측과 문서 변환 | `python3.11 portal/start_local.py` | `py -3.11 portal/start_local.py` |
| 실행 중인 전용 ERP 연결 · 읽기 전용 | `python3.11 portal/start_local.py --showcase-erp` | `py -3.11 portal/start_local.py --showcase-erp` |

저장소 루트에서 실행합니다. 처음에는 Python 3.11과 Node.js 24 및 npm이 필요합니다. **전용 시연**은 [포털](http://127.0.0.1:18350/)에서 품질 승인자로 로그인한 뒤 [성적서 체험](http://127.0.0.1:18350/agent?tool=sample) → **ERP 등록 검토 → 승인 내용 확인 → 모의 승인 후 초안 보기**로 확인합니다.

**실제 저장**에는 HTTPS 사내 모드, 쓰기 허용, 서로 다른 품질 계정과 미검사 입고 초안이 필요합니다. [사내 시험 설정과 승인 절차](portal/INSPECTION.md#사내-모드에서-실제-저장하기)를 참고하세요. 전용 ERPNext에서 PDF 등록과 첨부 원본 일치를 검증했고 XLSX는 검토 화면까지 확인했습니다. 계정과 ERP DB는 Git에 포함되지 않습니다.

## NIST 제조 실측과 ERPNext 업무 이력 함께 보기

**[전용 시연 ERPNext에 등록하고 실행하기](portal/README.md#nist-erp)** · [NIST 자료 출처](portal/quality/fixtures/NIST_ORIGINAL_README.md) · [기존 전환본 업데이트](#전환본을-업데이트할-때)

1. 처음 받는 팀원은 [저장소 전체와 개발 환경](#start-local)을 준비하고 [전용 시연 ERPNext](docs/showcase.md)를 실행합니다. 이미 전용 ERP가 있으면 그대로 사용합니다.
2. [등록 안내](portal/README.md#nist-erp)에 따라 백업, 등록 수량 확인, `--apply`, 서버 시작을 진행합니다. Git에는 실측 추출본과 등록 코드가 포함됩니다. ERPNext 데이터베이스와 직원 계정은 각 PC에서 관리합니다.
3. [품질 승인자로 로그인](http://127.0.0.1:18350/)한 뒤 **업무 흐름 → NIST 실측 · 가상 제품 이력**을 엽니다. [2D](http://127.0.0.1:18350/flow?productSearch=SIM-CASE-01)와 [3D](http://127.0.0.1:18350/flow?view=3d&productSearch=SIM-CASE-01)를 전환하고 [AI 에이전트](http://127.0.0.1:18350/agent)에 `SIM-CASE-01 제품 이력`을 질문합니다.

| 화면에서 확인할 자료 | 출처와 범위 |
| --- | --- |
| NIST 실측 | QIF 검사 그룹 118개, 측정 특성 4,229건 중 원본 FAIL 154건, MTConnect 가공 파일 집계 60개 |
| 가상 업무 | 정밀 제어함과 부품 3종, 설계 변경부터 출하 고객까지 업무 이력 17건 |

ERPNext 연동 화면에는 **ERPNext**가 표시됩니다. 실측과 가상 업무를 잇는 점선은 부품 종류가 같다는 뜻입니다. 실제 불합격 부품의 투입 LOT나 출하 고객은 확인되지 않았습니다.

## AI 에이전트에서 BOM과 ERP 전표 조회하기

[처음 설치](#start-local) · [기존 전환본 업데이트](#전환본을-업데이트할-때) · [ERPNext 연결](portal/README.md#showcase) · [조회 조건과 날짜 기준](portal/README.md#erp-자료를-자연어로-조회하기)

**기본 실행은 NIST 실측 전용입니다.** 아래 예시를 따라 하려면 [전용 시연 ERP](portal/README.md#showcase)에 연결하고 **구매 담당자**로 로그인한 뒤 [AI 에이전트](http://127.0.0.1:18350/agent)를 여세요. 시연 ERP의 품번과 전표는 가상 자료입니다.

| 업무별 질문과 바로 실행 | BOM 목록과 품번별 구성 보기 |
| --- | --- |
| [![주요 조회와 설계·구매, 생산·품질, 영업·인계 탭이 있는 첫 화면](docs/screens/vue-agent/start.png)](docs/screens/vue-agent/start.png) | [![구매 담당자가 열 수 있는 JM-3와 RA-6의 BOM 번호, 상태, 수정일](docs/screens/vue-agent/bom.png)](docs/screens/vue-agent/bom.png) |

1. **주요 조회 → ERP BOM 목록**을 누르거나 `bom erp 서버`를 입력합니다. BOM 번호를 누르면 업무 흐름에서 해당 문서를 확인할 수 있습니다.
2. **JM-3 → 구성 보기**에서 구성품 `RD-80`, `SV-400`, `EN-17`과 상위 품목 `RA-6`을 확인합니다. 실제 투입 여부는 **생산 이력**에서 대조합니다. 다른 품번을 보려면 **전체 BOM 목록**을 누르세요.
3. **새 대화**에서 `최근 입고 전표 3건`을 입력합니다. [입고일순 조회 화면](docs/screens/vue-agent/receipts.png)에서 전표 번호, 상태, 다음 업무를 비교하세요. [모바일 화면](docs/screens/vue-agent/mobile-bom.png)에서는 번호 옆에 상세 작업이 표시됩니다.

| 확인할 내용 | 질문 예시 |
| --- | --- |
| 발주일과 인계 지연 | `최근 발주서 3건` → `그중 인계 지연만` |
| 제조 전표 기준 생산일 | `2026년 12월 1일부터 15일까지 생산한 제품` |
| 출하일과 열람 가능한 고객 정보 | `2026-12-12 출하한 제품과 고객` |

공통 조회는 **후보 24건 제한을 없애고** ERP가 반환하는 마지막 페이지까지 확인합니다. **다음 페이지**는 같은 조건으로 이어서 조회하고, **그중**은 직전 화면에 표시한 문서만 좁혀 봅니다. 매번 로그인한 ERP 계정의 권한을 다시 확인하므로 같은 질문도 계정에 따라 결과가 달라집니다.

## 직원 화면에서 지연 업무 찾기

**내 업무**에서 기한과 다음 조치를 확인합니다. 품번을 안다면 **제품 이력 찾기**에 바로 입력하세요. 부서 간 인계가 늦어진 문서를 찾으려면 **업무 흐름 → 인계 지연**을 선택합니다.

| 2D · 담당 부서와 다음 조치 | 3D · 같은 문서의 상태와 지연 일수 |
| --- | --- |
| [![부서별 처리 현황과 기한이 지난 문서를 보여 주는 2D 업무 흐름](docs/presentation/workflow/overview.png)](docs/presentation/workflow/overview.png) | [![설계부터 영업까지 동일한 순서로 정렬한 3D 문서 현황](docs/presentation/workflow/3d.png)](docs/presentation/workflow/3d.png) |

이미지를 누르면 원본 크기로 볼 수 있습니다. 부서별 완료율은 현재 페이지에서 집계한 문서 처리율입니다. 개별 제품의 진행 경로는 문서를 선택해 확인하세요.

1. [내 업무](docs/presentation/workflow/home.png)에서 **전체 업무 흐름**을 엽니다. 검색은 **제품 이력**, **문서 번호**, **LOT 경로** 중 목적에 맞게 선택합니다.
2. **3D 보기**에서 설계의 `JM-3`를 열고 **확인 필요**를 누릅니다. 2D와 3D를 전환해도 선택한 단계가 유지됩니다. **이전 화면으로 돌아가기**를 누르면 원래 목록의 부서와 지연 필터가 복원됩니다.
3. **AI 에이전트**에 `JM-3 ECR부터 출하 고객까지`를 입력합니다. **답변 크게 보기 → 2D ECR → 출하 고객 → 발표 보기**에서 생산 건별 도면과 출하 전표를 비교합니다.

<details>
<summary>JM-3 문서 처리 단계 비교 · 2D와 3D</summary>

![2D에서 선택한 변경 요청 단계와 확인할 근거](docs/presentation/workflow/steps.png)

![3D에서 품번, 도면, 변경 요청, 변경 통지와 배포 단계를 순서대로 표시](docs/presentation/workflow/detail.png)

**미확인**은 연결 근거를 추가로 확인해야 한다는 뜻입니다. **목록만**으로 표시된 문서는 현재 ERP 계정으로 열 수 없습니다.

</details>

이 화면은 [전용 시연 ERP](portal/README.md#showcase)의 **품질 승인자** 계정으로 캡처했습니다. 기본 설치는 NIST 실측 전용입니다. 발표본에는 가상 설계 변경과 시연 ERP 전표를 연결한 사례가 포함됩니다.

## 팀원용 시작 안내

### GPT로 제품 소개 사이트 작업하기

**[팀원 공유자료 ZIP 바로 다운로드](https://github.com/importyuminasyum/erp-copliot/raw/refs/heads/feat/django-vue-p0/docs/presentation/ERP-Copilot-Team-GPT.zip)** · [저장소에서 파일 보기](docs/presentation/ERP-Copilot-Team-GPT.zip)

다운로드 링크에서 404가 뜨면 저장소 접근 권한이 있는 GitHub 계정으로 로그인하세요. 전환 브랜치를 이미 받았다면 최신 버전으로 업데이트한 뒤 `docs/presentation/ERP-Copilot-Team-GPT.zip`을 열어도 됩니다.

1. ZIP을 풀고 **01 프로젝트 브리프**와 **02 사이트 게시용 원고**를 GPT 새 대화에 첨부하세요.
2. **03 팀 작업 가이드**에서 요청문을 복사해 입력하세요. 화면 구성도 맡았다면 `screens/` 폴더의 시연 이미지 5장을 함께 첨부하세요.
3. 사이트에 게시할 때는 02번 원고를 기준으로 NIST 실측과 가상 사례를 구분하세요. 01번과 03번은 팀 내부 참고용입니다.

### 발표 시연 준비

- **직원 업무 흐름 발표**는 [최신 ZIP](https://github.com/importyuminasyum/erp-copliot/raw/refs/heads/feat/django-vue-p0/docs/presentation/ERP-Copilot-Workflow.zip)을 풀고 `ERP-Copilot-Workflow.html`을 브라우저에서 엽니다. 화면을 클릭하면 확대되고 좌우 방향키로 이동합니다. `Esc`로 설명에 돌아옵니다. 캡처 화면 10장과 예시 PDF 2개, XLSX 1개를 오프라인에서 사용할 수 있습니다.
- **성적서 변환 중심의 기존 발표**는 아래 진행표와 [기존 8장 발표본](docs/presentation/ERP-Copilot.html)을 사용하세요.

**[시연 자료 ZIP](docs/presentation/ERP-Copilot-1223.zip)** · [00 발표 진행표](docs/presentation/demo-1223/00_발표_진행표.pdf) · [01 성적서 PDF](docs/presentation/demo-1223/01_QC-2412-003.pdf) · [02 검사 결과 엑셀](docs/presentation/demo-1223/02_QC-2412-003.xlsx)

GitHub에서 파일을 열고 **Download raw file**로 저장하세요. ZIP을 풀면 진행표와 업로드할 두 파일, 예비자료가 나옵니다. 저장소를 복제했다면 `docs/presentation/demo-1223/`에 있는 00~02 파일을 바로 사용하세요.

| 목적 | 실행 방법 | 확인할 내용 |
| --- | --- | --- |
| 설치 없이 발표 보기 | [최신 발표본](docs/presentation/ERP-Copilot-Workflow.zip)을 내려받아 압축 해제 후 HTML 열기 | 화면 10장 · 내 업무 → 부서별 지연 → 문서 근거 → 에이전트 → 출하 고객 |
| 개인 PC에서 기능 실습 | [처음 실행하기](#start-local) | NIST 실측, 2D·3D 흐름, 에이전트, PDF와 엑셀 변환 |
| 부서별 실제 화면 시연 | [전용 ERPNext 준비 및 연결](portal/README.md#showcase) 후 **품질 승인자** 로그인 | [4분 시연 순서](#demo-1223) · JM-3 변경 요청부터 고객까지 추적 |

기본 실행은 **NIST 실측 전용**입니다. 로그인 직후 전체 흐름이 열립니다. 상단의 **3D 흐름**을 누르면 문서를 먼저 선택하지 않아도 입체 화면으로 이동합니다. 실측 검사와 가공 파일 사이의 시리얼 연결은 검증되지 않아 별도로 집계합니다.

별도 ERPNext 연결 시 **AI 에이전트**에 ‘최근 작업 도면’ 또는 ‘전체 업무 흐름’을 입력하세요. **내 업무 → 전체 업무 흐름**에서도 부서별 진행 상황을 볼 수 있습니다. [통합 대화와 엑셀 사용법](portal/README.md#한-대화창에서-업무-확인하기)을 참고하세요.

<a id="demo-1223"></a>

## 4분 시연 순서

[전용 ERPNext 연결](portal/README.md#showcase) 후 [코파일럿](http://127.0.0.1:18350/home)에서 **품질 승인자**로 로그인하세요. 기본 로컬 모드에서도 2~3단계의 파일 변환을 실습할 수 있습니다. 시연 중 ERP 반영이나 승인 버튼을 누를 필요가 없습니다.

| 시간 | 화면에서 할 일 | 확인할 내용 |
| --- | --- | --- |
| 0:00~0:25 | **AI 에이전트**에서 `오늘 할 일` 질문 | 배정 근거, 처리 기한, 다음 업무 |
| 0:25~1:05 | **새 대화 → PDF ↔ 엑셀 변환 → 파일 선택**에서 01 PDF 열기 → **1쪽 표 2 → 엑셀 저장** | 원본과 추출 표에서 백래시 1.4 arcmin 대조. **전체 표 포함** 유지 |
| 1:05~1:45 | **다른 파일**에서 02 엑셀 또는 방금 저장한 파일 열기 → **1쪽 표 2** 선택 → **수치와 단위를 대조했습니다** 체크 → **현재 시트 검사 → PDF 저장** | 기준 1.0 arcmin 이하. 백래시 1.4는 불합격, 로스트 모션 0.6은 합격 |
| 1:45~2:15 | **다른 파일**에서 01 PDF 다시 열기 → **원본 성적서 검사 → 판정 근거와 다음 조치** | LOT 사용 이력 확인과 재검사 안내 |
| 2:15~3:00 | **새 대화**에서 `JM-3 ECR부터 출하 고객까지` 질문 | ECR 요청, ECN 승인, 배포 메일 발송 확인. 최신 출도본은 Rev B |
| 3:00~4:00 | **2D ECR → 출하 고객** 링크 → **발표 보기** → SIM-JM-01 선택 → **3D** 전환 → SIM-JM-02 선택 → `Esc` | 첫 건은 세종오토부품(가상) 출하 확인. 두 번째 건은 Rev A 사용으로 최신 도면 미적용, 출하 고객 미확인 |

RD-80 성적서와 JM-3 설계 변경은 서로 다른 가상 사례입니다. 출하 전표가 확인되지 않으면 미출하로 단정하지 않습니다. 연결이 끊기면 ZIP의 `예비자료`에서 03 PDF로 출력 결과를 보여 주고 04 HTML을 열어 좌우 방향키로 화면을 넘기세요. [발표 멘트와 예상 질문](portal/DEMO.md)도 참고하세요.

### 이번 전환본의 주요 기능

- **PDF ↔ 엑셀 변환**에서 원문과 추출된 표를 대조하고 수정한 셀을 엑셀 또는 한글 PDF로 저장합니다. 스캔 인식은 별도 설치가 필요합니다.
- **JM-3 변경 이력**은 ECR 요청 → ECN 승인 → 도면 배포 → 생산 적용 → 출하 고객을 연결합니다. 생산 건을 고르고 **발표 보기**에서 2D와 3D를 전환하세요. `Esc`로 돌아옵니다.

- **업무 흐름**에서 부서별 완료율과 미처리, 승인·인계 지연을 확인하고 2D와 3D로 전환합니다. 제품명·품번·ECN·ECR·LOT·시리얼로 관련 이력을 찾을 수 있습니다.
- **AI 에이전트**에 “최근 도면 파일이랑 납품 완료 됐는지”를 입력하고 “어디서 확인해?”로 이어서 질문할 수 있습니다. [도면과 출하 근거 확인](portal/README.md#도면과-납품-기록을-함께-확인하기)에는 필요한 ERP 권한과 판정 범위가 정리되어 있습니다.
- [전용 시연 ERP](portal/README.md#showcase)에서 NIST 원본 불합격 항목을 선택하면 실측 근거와 가상 출하 경로를 구분해 봅니다. 재검사·출하 보류 요청은 별도 승인과 담당 부서 접수를 거치며 시연 요청은 실제 ERP를 변경하지 않습니다.
- [사내 시험 배포 및 부서별 확인 절차](portal/PILOT.md)는 읽기 전용으로 시작합니다. 부서별 시연 로그인과 실제 ERP 조회에는 ERPNext를 별도로 준비해야 합니다.

<details>
<summary>발표 화면 미리보기 · JM-3 설계 변경과 출하 이력</summary>

![JM-3의 도면 적용 두 건과 미적용 한 건을 보여 주는 3D 흐름](docs/presentation/workflow/three.png)

시연 ERP의 예시 전표와 가상 설계 변경을 연결한 화면입니다. 생산 기준은 승인과 배포 메일 발송까지 끝난 Rev B입니다. Rev A를 사용한 SIM-JM-02는 미적용이며 현재 조회 범위에서 출하 전표가 확인되지 않았습니다.

</details>

<a id="start-local"></a>

## 처음 실행하기

브랜치 이름은 `feat/django-vue-p0`입니다. 저장소 전체를 받으세요. `portal`은 상위 폴더의 공통 모듈도 사용합니다. Git, Python 3.11, Node.js 24와 npm을 준비하세요. 처음에는 패키지를 내려받을 인터넷 연결이 필요합니다. 기본 로컬 실습에는 Docker, ERPNext 계정, Ollama가 필요하지 않습니다.

기존 시연 폴더를 그대로 두려면 상위 폴더에서 아래 두 줄을 실행하세요. 이미 전환본을 받았다면 저장소 루트에서 다음 운영체제별 실행 단계로 넘어갑니다.

```sh
git clone --branch feat/django-vue-p0 --single-branch https://github.com/importyuminasyum/erp-copliot.git erp-copliot-django
cd erp-copliot-django
```

**macOS · Linux**

```sh
python3.11 portal/start_local.py
```

**Windows PowerShell**

```powershell
py -3.11 portal/start_local.py
```

첫 실행은 가상환경과 Vue 빌드를 준비하고 NIST 실측을 적재합니다. 터미널에서 본인의 **로컬 계정**을 만드세요. 이메일은 Enter로 건너뛸 수 있고 비밀번호 입력 중에는 글자가 표시되지 않습니다. 서버가 시작되면 [http://127.0.0.1:18350/](http://127.0.0.1:18350/)에서 로그인하세요. 종료는 `Ctrl+C`, 재실행은 같은 명령입니다.

| 바로 해볼 일 | 확인할 결과 |
| --- | --- |
| **업무 흐름**에서 2D와 3D 전환 | Box·Cover·Plate의 초도·입고 검사와 가공 파일 집계 |
| **품질 실측 → 제조 실측**에서 `117 Plate Cone` 검색 | NIST 실측 4,229건 중 해당 검사 기록과 공차·원문 판정 |
| **품질 실측 → 검토 게시판**에서 실측 기록에 의견 남기기 | 게시글, 댓글, 답글과 해결 상태 |
| **AI 에이전트 → PDF ↔ 엑셀 변환 → 파일 선택**에서 [01 시연 PDF](docs/presentation/demo-1223/01_QC-2412-003.pdf) 열기 | **1쪽 표 2**에서 백래시 1.4 arcmin 확인 후 엑셀 저장 |
| **AI 에이전트 → 엑셀 양식 채우기**에서 다른 XLSX나 텍스트 연결 | 셀별 변경 전후와 작성본 다운로드 |
| **AI 에이전트**에서 ‘Plate 초도 검사’ 입력 | 원본 FAIL 98건과 근거 조회 |

로컬 실습과 ERPNext 시연은 별도 계정과 DB를 사용합니다. 반도체 사례는 가상 데이터이며 NIST 기록은 실제 제조 실험 자료입니다. 부서별 직원 로그인, 실제 ERP 문서 원본, LOT 추적, 권한별 감사 화면은 [전용 ERP 연결 안내](portal/README.md#showcase)를 따르세요. 부서 선택 시연은 ERP 읽기 전용입니다.

## 전환본을 업데이트할 때

저장소 루트에서 `git status`로 작업 중인 파일을 먼저 확인하세요. 전환 브랜치를 그대로 사용하는 경우 아래 명령으로 받습니다.

```sh
git switch feat/django-vue-p0
git pull --ff-only origin feat/django-vue-p0
```

실행 중인 Django 서버를 종료한 뒤 아래 명령으로 의존성과 화면을 갱신하세요. 전용 ERP가 실행 중이면 아래 명령에 `--showcase-erp`를 추가하세요. 선택한 모드의 데이터베이스에 마이그레이션이 적용됩니다. 사내 모드는 [별도 배포 절차](portal/INSPECTION.md#사내-모드에서-실제-저장하기)를 따르세요.

| 환경 | 업데이트 후 로컬 실행 |
| --- | --- |
| macOS · Linux | `python3.11 portal/start_local.py --setup` |
| Windows PowerShell | `py -3.11 portal/start_local.py --setup` |

`--ff-only`가 중단되면 개인 커밋과 원격 이력을 확인하고 작업 브랜치에서 통합하세요. 코드를 수정할 때는 [전환 브랜치에서 개인 작업 브랜치 만들기](CONTRIBUTING.md#portal)부터 진행하세요.

## 기존 시연본 자료

<details>
<summary>기존 FastAPI · React 시연본 설치와 팀 공유 자료 펼치기</summary>

아래 내용은 기존 `dev` 시연본 전용입니다. Django + Vue 3 팀원은 위 실행 절차를 사용하세요.

회사의 ERP를 그대로 쓰면서 **업무 흐름도**로 문서·제품·고객의 연결을 추적하고, **AI 에이전트**로 문서를 검사하거나 근거를 확인하는 사내 도구입니다. 현재 ERPNext에 연결합니다. 기존 ERP 시연의 회사, 고객, 문서와 수치는 가상입니다. 전환본은 NIST 실험 자료를 구분해서 관리하며 [전용 ERPNext에도 등록](portal/README.md#nist-erp)할 수 있습니다.

**팀 공유** · [업데이트와 첫 실습](docs/team-guide.md) · [팀 채팅용 공지](docs/team-message.md) · [업무 분담표](docs/tasks.csv) · [팀 공유 ZIP](docs/presentation/ERP-Copilot-Team.zip) · [설치와 분담 안내서 2쪽](docs/presentation/ERP-Copilot-Team-Guide.pdf) · [발표자료 10장](docs/presentation/ERP-Copilot-Team.pptx) · [시범 도입 안내서 PDF](docs/presentation/ERP-Copilot-Pilot-Guide.pdf)

[부서 선택 시연](docs/showcase.md) · [사내 시범 배포](deploy/internal/README.md) · [직원 사용법](docs/employee-inbox.md) · [운영 보고서](docs/pilot-report.md)

## 사용 환경 선택

| 목적 | 시작하는 곳 | ERP 영향 |
| --- | --- | --- |
| 제품을 처음 둘러보기 | [저장본 실행](#replay) | 녹화된 예시만 사용 |
| 부서별 로그인과 실무 인계 시연 | [독립 시연 ERP 설치](docs/showcase.md) 후 [역할 선택](http://127.0.0.1:18250/) | 가상 회사에서만 처리, 재시작 후에도 기록 보존 |
| 회사 ERP에 연결해 검토 | [사내 Docker 배포](deploy/internal/README.md)와 [설정 점검](docs/internal-readiness.md) | 직원별 ERP 로그인, 새 Docker 구성은 ERP 조회 전용과 등록자·승인자 분리가 기본 |
| 연동과 AI 개발 | [개발용 ERPNext](#full) | 별도 개발 ERP를 사용 |

새 기능이 포함된 ZIP이나 작업 브랜치를 받은 경우 해당 폴더에서 시작하세요. 아래의 원격 `dev` 설치 명령은 원격에 병합된 버전을 가져옵니다.

[저장본 실행](#replay) · [ERPNext 연결](#full) · [로컬 AI](#model) · [팀 개발](#team) · [시범 운영 검증](docs/pilot-verification.md) · [이전 검증](docs/erp-regression-eac1249.md)

<a id="replay"></a>
## 1. 처음 받는 팀원은 저장본부터 실행하세요

[Git](https://git-scm.com/downloads)과 [Node.js 24](https://nodejs.org/en/download)만 설치하면 동봉된 화면과 원본 PDF를 확인할 수 있습니다. macOS·Linux는 터미널, Windows는 PowerShell에서 아래 명령을 실행하세요. Windows에서 실행 정책 오류가 나면 `npm.cmd`를 사용하세요.

**팀 개발 기준은 `dev` 브랜치입니다.** 아래 명령으로 `dev`를 바로 받으세요. 저장소와 폴더 이름은 `erp-copliot`입니다. 이미 코드를 받은 팀원은 [기존 작업 사본 갱신](CONTRIBUTING.md)을 참고하세요.

```sh
git clone --branch dev https://github.com/importyuminasyum/erp-copliot.git
cd erp-copliot
cd frontend
npm ci
npm run dev:replay
```

[http://localhost:5174](http://localhost:5174)를 열어 **시연 재생 모드**가 보이는지 확인하세요. 이 모드는 ERP와 모델 서버에 연결하지 않고 ERP 데이터도 변경하지 않습니다. 종료는 `Ctrl+C`입니다. 다음에는 `frontend`에서 `npm run dev:replay`만 실행하면 됩니다.

### 부서별 문서 진행과 기한 확인

저장본에서 **부서별 흐름도**를 열고 시연 예시 `R-2412-03`을 선택하세요. **문서 진행 → 지연 1건 → 작업 지시**를 누르면 오른쪽에 처리 기한이 나옵니다. 가상 기준일인 2026년 12월 22일에 설계에서 생산으로 넘긴 업무는 **1일 지연**, 구매 업무는 **오늘까지**입니다. **3D 보기**로 바꿔도 같은 기준을 사용합니다.

사내 모드의 인계 정보는 본인에게 남은 배정과 열람 가능한 문서를 기준으로 합니다. Copilot 변경 요청은 사내 승인 기한을 정한 경우에만 기한을 넘긴 건을 승인 지연으로 표시합니다. [판정 기준과 추가 실습](docs/team-guide.md#progress) · [5분 발표 진행안](docs/team-guide.md#talk)

### 함께 확인할 세 가지

1. **불합격 원인과 고객 추적** — 홈에서 **2D 흐름도 열기 → 전체 문서 보기 → QC-2412-003 → 원본 보기**를 선택합니다. 오른쪽에서 재검사 성적서를 보고, 흐름도에서 LOT `R-2411-07`부터 제품과 출하 고객까지 따라갑니다.
2. **누락 문서 확인** — **업무 홈 → 부서별 흐름도 → 구매**를 누르면 발주서 누락 사유가 표시됩니다. 상세 패널의 × 버튼으로 부서 선택을 해제합니다.
3. **설계 변경 확인** — **시연 · 문서 연결 완료**(`R-2412-03`)를 선택하고 설계와 생산의 연결을 누릅니다. `ECN-2612-007`을 확인한 뒤 **3D 보기**로 전환합니다.

![불합격 자재의 LOT에서 제품과 출하 고객까지 추적하는 3D 화면](docs/screens/team-flow.png)

| 다음에 할 일 | 필요한 환경과 안내 |
| --- | --- |
| 실시간 ERP 조회, 새 성적서 검사, 승인·반영 | Python 3.12와 Docker Desktop을 추가하고 [전체 설치](#full) |
| 일반 대화와 로컬 AI 추천 | 전체 설치 후 [Ollama 연결](#model) |
| 부서별 실제 계정과 원본·승인·감사 권한 대조 | 격리된 시험 ERP와 [사내 모드](docs/internal-mode.md) |
| 기능 개발과 테스트 | [팀 개발](#team)과 [기여 방법](CONTRIBUTING.md) |

<a id="full"></a>
## 2. 전체 설치와 실행

이 절은 **README.md와 erp, backend, frontend 폴더가 함께 있는 저장소 루트**에서 시작합니다. 1절에서 재생 서버를 실행했다면 `Ctrl+C` 후 `cd ..`로 이동하세요. 처음 받는 경우 1절 명령 중 `git clone`과 `cd erp-copliot`까지만 실행하세요.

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
- 실행 스크립트가 처음에 백엔드 가상환경과 화면 패키지를 준비합니다. 서버 창을 열어 둔 채 [ERP Copilot](http://localhost:5173)에서 **2D 흐름도 열기**를 누르고 **ERPNext 실시간** 표시를 확인하세요. 조회가 실패하면 화면에 나온 원인을 확인한 뒤 **다시 조회**를 누르세요. 저장된 데이터가 있는 시연 환경에서만 **저장된 시연으로 전환**을 선택할 수 있습니다.
- 새 터미널을 저장소 루트에서 열고 macOS는 `python3 scripts/check_setup.py`, Windows는 `py -3.12 scripts/check_setup.py`를 실행합니다. 화면, 백엔드, 시연 환경과 두 LOT가 모두 **[확인]**이면 실시간 시연 준비가 끝납니다. 로그인 필수 환경은 브라우저에서 계정별로 확인합니다.

| 로컬 주소 | 확인할 내용 |
| --- | --- |
| [5173 부서별 흐름도](http://localhost:5173/#/flow?lot=R-2412-03&view=departments) | 생산 부서를 선택하고 다음 할 일과 근거 문서 열기 |
| [8001 상태 확인](http://localhost:8001/health) / [API 문서](http://localhost:8001/docs) | `{"status":"ok"}` 응답과 요청 형식 |
| [8080 ERPNext](http://localhost:8080) | 시연 관리자 계정 `Administrator`와 로컬 `.env`의 `ERP_PASSWORD`로 로그인 |

처음에는 **조회만** 해 보세요. 부서와 연결선을 눌러 설명을 읽고, **성적서 검사**에서 `backend/samples/QC-2412-003_재검사_불합격.pdf`를 선택하세요. 백래시 1.4 arcmin이 상한 1.0을 초과했다는 근거와 변경 요청을 확인할 수 있습니다.

**AI에게 질문하기**에서 **이 LOT 승인 대기**를 누르면 답변에 표시된 LOT와 상태 그대로 요청 목록을 열 수 있습니다. **변경 요청**에서 LOT, 문서 번호 또는 `#요청번호`로 검색할 수 있습니다. **승인 대기**는 검토할 요청이고, **반영 재확인**은 승인 후 ERP 작업의 일부가 확인되지 않은 요청입니다. 홈의 재확인 안내에서 해당 요청을 열어 LOT 상태와 댓글 결과를 확인하세요. **흐름도에서 요청 보기**로 제품과 출하 고객을 추적하고, 감사 권한이 있으면 **요청 감사 기록**에서 처리 순서와 결과를 확인할 수 있습니다.

> **실시간 승인 시 ERPNext의 LOT 사용 여부와 댓글이 바뀝니다.** 이 절의 개발용 ERP는 기본 설정이 `AUTH_MODE=off`이며 리허설용 부서 계정 9개는 자동 생성하지 않습니다. 5개 부서의 가상 계정 7개로 바로 로그인하려면 [독립 시연 ERP](docs/showcase.md)를 사용하세요. 부서별 열람·승인·감사 분리는 [사내 모드](docs/internal-mode.md)에서 별도 계정으로 검증하세요.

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

### 로그인 후 처리할 업무 확인

[사내 모드](docs/internal-mode.md)로 로그인하면 홈 상단의 **내 업무**에서 우선순위에 따라 최대 8건을 먼저 볼 수 있습니다. **더 보기**로 조회된 나머지 업무를 펼치고, **새로고침**으로 ERP에서 완료하거나 재배정한 결과를 반영합니다.

| 필터 | 표시 기준 | 다음 단계 |
| --- | --- | --- |
| 배정 업무 | ERPNext에서 본인에게 열린 상태로 배정된 품번, 작업 지시, 발주, 검사 또는 출하 관련 업무 | 문서별 흐름도에서 연결 근거를 확인하거나 AI에 질문 |
| 미처리 문서 | 본인이 작성한 미제출 전표, 생산 잔량이 있는 작업 지시, 입고가 덜 된 발주서 | 제출 전 확인 항목, 생산 잔량, 입고율과 납기 점검 |
| 변경 요청 | 현재 계정이 볼 수 있는 승인 대기와 ERP 반영 재확인 요청 | 요청 상세에서 근거와 승인·반영 상태 확인 |

전체 목록은 같은 ERP 문서를 한 번만 표시합니다. 반영 재확인과 기한이 지난 업무, 긴급 업무를 먼저 보여 줍니다. **보낸 부서 미확인**은 부서를 확인할 근거가 부족한 상태입니다. **조회 제한**이 있는 경우 표시한 건수는 확인 가능한 범위만 포함합니다. 홈의 조회 한도와 예외는 [업무 홈 API](docs/api.md#업무-홈)를 참고하세요.

**AI에게 오늘 할 일 묻기**로 문서별 근거와 다음 단계를 확인합니다. **배정 완료**는 ERP 변경이 허용된 모드에서 본인 할 일 한 건만 확인 후 처리합니다. **내 완료 내역**은 최근 30일 중 현재 접근 가능한 본인 처리 내역을 최대 10건 보여 줍니다. [직원용 안내서](docs/employee-inbox.md)에서 상세 절차를 확인하세요.

기존 공용 시연 모드에는 공용 조회 계정의 **시연 계정 업무**가 표시됩니다. 승인자 로그인으로 개인 업무 조회 범위가 바뀌지 않습니다. 저장본 재생 모드에서는 업무 목록을 조회하지 않습니다.

### 부서별 업무 흐름과 AI 질문

ERPNext에 연결해 실행한 뒤 홈의 **부서 업무로 시작** 또는 업무 흐름도의 **부서 업무로 보기**에서 부서를 선택합니다. LOT 번호 없이 문서 번호로 찾을 수 있습니다. 저장본 재생 모드에서는 실시간 조회와 질문을 제공하지 않습니다.

| 부서 | 시작 문서 | 확인할 업무 |
| --- | --- | --- |
| 설계 | 품번 | 도면, ECR·ECN 첨부와 승인 후 배포된 최신 ECN 확인 |
| 생산 | 작업 지시 | BOM, 생산 목표와 제조 전표 실적, 착수 당시 적용한 ECN 대조 |
| 구매 | 발주서 | 발주 행에 연결된 입고 전표와 잔량 확인 |
| 품질 | 검사 기록 | 검사 판정, 입고 수량과 LOT 재고 구분, 재검사 근거 확인 |
| 영업 | 출하 전표 | 수주 연결과 출하 품번, 시리얼, 고객 확인 |

1. 문서를 고르고 단계를 누르면 연결 근거와 다음 할 일을 볼 수 있습니다.
2. **이 문서에 질문하기**에서 추천 질문을 누르거나 **직접 질문하기**로 AI 에이전트에 질문합니다. 채팅의 **흐름도에서 답변 근거 보기**로 관련 단계를 다시 확인할 수 있습니다.
3. 연결된 LOT가 확인되면 **LOT 영향 경로 보기** 또는 **3D로 보기**를 사용합니다.

사내 모드는 로그인한 ERP 계정의 권한을 따릅니다. 부서 선택은 업무 시작점을 바꾸며 권한은 그대로 유지됩니다. **조회 제한**은 권한이나 조회 범위로 확인할 수 없는 단계입니다. **미확인**은 근거가 부족한 단계입니다. ECN 적용 판단에는 [배포 대장과 생산 증빙](docs/engineering.md)이 필요합니다. 시연 모드의 공용 조회 계정과 [사내 모드](docs/internal-mode.md)의 개인 계정을 구분해 주세요.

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

[이번 변경과 회귀 테스트](docs/erp-regression-eac1249.md)에서 판정 보류, 거래 연결, ECN 대조와 승인 전 재확인 절차를 볼 수 있습니다. 스캔까지 시험하려면 macOS에서 의존성 설치 후 프로젝트 루트에서 `sh scripts/build_ocr.sh`를 한 번 실행합니다.

저장소 루트에서 최신 `dev`를 받은 뒤 개인 작업 브랜치를 만드세요. 아래 예시 이름은 작업 내용에 맞게 바꾸세요. 작업 중인 파일이 있다면 [기존 작업 사본 갱신](CONTRIBUTING.md)을 먼저 읽으세요. 일반 작업의 PR 대상은 `dev`입니다.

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

</details>
