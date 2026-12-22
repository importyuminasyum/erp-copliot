[ERP Copilot] 부서별 문서 진행과 인계 지연 확인 (dev)

사내 문서가 어느 부서까지 갔고 어디서 승인이나 인계가 지연됐는지 2D·3D 흐름도에서 확인할 수 있습니다. 기존 ERP 계정의 열람 범위를 따르며, AI 답변은 근거 문서와 대조할 수 있습니다.

https://github.com/importyuminasyum/erp-copliot/tree/dev

### 처음 받는 분
Git과 Node.js 24를 설치한 뒤 터미널 또는 PowerShell에서 실행해 주세요.

```sh
git clone --branch dev https://github.com/importyuminasyum/erp-copliot.git
cd erp-copliot
npm --prefix frontend ci
npm --prefix frontend run dev:replay
```

이미 받은 분은 작업 중인 내용을 개인 브랜치에 저장한 뒤 프로젝트 최상위 폴더에서 git switch dev, git pull --ff-only origin dev 순으로 실행하고 위 npm 명령 두 줄을 실행하세요.

### 먼저 확인할 화면
http://localhost:5174/ → 업무 홈 → 부서별 흐름도 → 시연 예시 R-2412-03
‘설계 → 생산 · 인계 1일 지연’을 찾아 빨간 지연 버튼을 누르고 해당 문서의 기한을 확인해 주세요. 3D로 바꿔도 같은 지연이 보이는지 확인해 주세요. 저장본의 날짜와 배정은 가상입니다.

R-2411-07에서는 영업이 서비스에 넘긴 고객 클레임이 2일 지연됐습니다. 발표자료 3~4장에서 두 사례를 비교할 수 있습니다. 8장에서는 승인 기한을 정했을 때와 비워 뒀을 때의 차이를 설명합니다.

### 부서 로그인과 AI 질문
Python 3.12를 설치하고 Docker Desktop을 켠 뒤 scripts 폴더에서 Windows는 showcase.bat, Mac은 showcase.command를 실행하세요.
http://127.0.0.1:18250/ → 구매 담당자 → AI에게 오늘 할 일 묻기 → 보내기 → 흐름도 → ERP 원본 보기
가상 ERP에 변경이 남으므로 첫 실습은 조회만 해 주세요.

### 분담 제안
먼저 E(Windows 설치·재시작)와 C(계정별 권한 대조)를 맡을 분을 찾습니다. 이어서 A(설계 변경·ECN), B(2D·3D 사용성), D(AI 판정과 근거 평가), F(5분 발표·시연)를 진행하려고 합니다.
희망 역할과 첫 결과를 공유할 수 있는 날짜를 댓글로 남겨 주세요. 개발은 최신 dev에서 개인 브랜치를 만들고 PR 대상도 dev로 지정해 주세요.

- 분담표  https://github.com/importyuminasyum/erp-copliot/blob/dev/docs/tasks.csv
- 피드백  https://github.com/importyuminasyum/erp-copliot/blob/dev/docs/feedback.csv
- 실행 안내  https://github.com/importyuminasyum/erp-copliot/blob/dev/docs/showcase.md
- NIST 실습  https://github.com/importyuminasyum/erp-copliot/blob/dev/docs/team-data.md
- 발표자료  https://github.com/importyuminasyum/erp-copliot/blob/dev/docs/presentation/ERP-Copilot-Team.pptx
- 공유 ZIP  https://github.com/importyuminasyum/erp-copliot/blob/dev/docs/presentation/ERP-Copilot-Team.zip
- 설치와 5분 발표 진행안  https://github.com/importyuminasyum/erp-copliot/blob/dev/docs/team-guide.md
