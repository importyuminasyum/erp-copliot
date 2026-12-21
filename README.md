# ERP Copilot

사내 ERP에 연결해 부서별 업무 흐름과 문서 관계를 2D·3D로 보여 주고, AI 에이전트로 문서 검사·구매 대조·업무 안내를 지원합니다. 현재 ERPNext 시연 환경에서 동작합니다.

[반도체 ECN 시연](docs/semiconductor-demo.md) · [부서별 문서와 품번별 ECN 배포 기준](docs/engineering.md) · [P0·P1 결과와 시연 순서](docs/p0-p1-validation.md) · [고객에서 LOT까지 역추적하고 구매 문서를 대조하는 90초 시연](docs/p2-validation.md) · [기존 성적서 시연](docs/demo-1223.md)

> 모든 회사·공급사·고객·수치는 가상 데이터(ETA 로보틱스)입니다.

## 시연 장면

1. 감속기 검사 성적서(PDF)를 올린다.
2. AI가 읽고 "LOT R-2411-07 불합격" 변경 요청을 만든다.
3. 사람이 근거를 확인하고 승인한다.
4. ERPNext에 불합격과 LOT 사용 중지가 기록된다.
5. AI가 영향받은 로봇·고객과 조치안을 알려 준다.
6. 화면에 부품 → 로봇 → 고객 연결이 그림으로 보인다.

## 지금 되는 것

| 화면 / 기능 | 상태 |
| --- | --- |
| ERPNext 안 메뉴: 왼쪽 'Quality' 아래 ERP Copilot 묶음 + 전용 페이지 | 동작 확인 |
| 시각화: 영향 연결 그래프, BOM 트리 (ERPNext 실시간 데이터) | 동작 확인 |
| AI 에이전트: 성적서 → 값 추출 → 코드 판정 → 영향 분석·권장 조치 → 변경 요청 → 승인 → ERPNext 반영 | 동작 확인 (LLM 없이 규칙 기반으로) |
| 근거 옆에 원본 PDF 띄우기 (근거 줄 클릭 → 해당 쪽) | 브라우저에서 원본 표시, 확대, 패널 조절 검증 |
| 3D 부서 요약 | 업무 영역과 영향 경로를 표시하고 전표 번호·부서·이상 상태로 검색 |
| 문서 인식과 구매 채팅 | macOS에서 스캔한 문서 교정, 발주 잔량과 입고 내역 조회, 검토 메모 초안 |
| AI 정확도 | [회귀 검증과 수정 후 첫 평가](docs/p0-p1-validation.md) · [기존 평가 기록](eval/README.md) |
| 로컬 LLM(Ollama + Qwen3.5) 추출 | 로컬 Qwen3.5 4B에서 추출과 규칙 교차 확인 검증 |
| 윈도우 실행 (`erp\install.bat`, `scripts\dev.bat`) | 파이썬 부분은 확인, 윈도우 실기 확인 필요 |
| CI (GitHub Actions: 테스트, 평가 20건, 화면 빌드) | 같은 단계를 로컬에서 확인 |
| Docling(표 구조 PDF 변환) | 선택 기능, 맥에서 확인 필요 |

| 성적서 검사 → 승인 → ERP 반영 | ERPNext 안 메뉴 |
| --- | --- |
| ![성적서 검사](docs/screens/agent.png) | ![ERPNext 메뉴](docs/screens/erpnext_menu.png) |

![영향 연결: 승인 후 LOT가 사용 중지(빨강)로 바뀜](docs/screens/impact.png)

![AI 정확도: 평가 20건](docs/screens/accuracy.png)

## 폴더 구조

| 폴더 | 내용 | 담당 |
| --- | --- | --- |
| `frontend/` | React 화면 (업로드, 승인, 영향 그림) | 현태 |
| `backend/app/agent/` | AI 에이전트 (LangGraph): 문서 읽기, 값 추출, 판정, 변경 요청, 승인 대기 | 현태 |
| `backend/` | FastAPI: ERP 연동, 변경 요청·승인, 감사 기록 (`samples/`에 가상 성적서) | 유민 |
| `erp/` | ERPNext 한 번에 설치(`install.sh`), 가상 데이터, ERPNext 안 메뉴(`setup_menu.py`) | 유민 (적재 데이터는 현태) |
| `scripts/` | 실행 도우미(`dev.sh`, `ollama_16gb.sh`, `memcheck.sh`), 평가, 가상 PDF 만들기 | 함께 |
| `eval/` | AI 평가용 가상 성적서 20건과 정답, 결과 | 함께 |
| `docs/` | 계획, ERPNext 확인 결과, API 명세 | 함께 |

## 실행 (개발)

준비물: Docker Desktop, Python 3.10+, Node 20+, (선택) [Ollama](https://ollama.com)

1. **ERPNext 설치 + 가상 데이터 + ERPNext 안 메뉴** — 명령 하나. 처음엔 10분 넘게 걸릴 수 있어요.
   ```bash
   ./erp/install.sh
   ```
   끝나면 http://localhost:8080 에 ERPNext가 뜨고, 관리자 비밀번호가 `.env`에 저장됩니다.
2. **(선택) 로컬 LLM** — 없으면 규칙 기반으로 동작합니다. 다른 터미널 창에서:
   ```bash
   ./scripts/ollama_16gb.sh                    # 메모리 16GB: qwen3.5:4b
   MODEL=qwen3.5:9b ./scripts/ollama_16gb.sh   # 여유 있으면
   ```
3. **백엔드 + 화면** — Docker 없이 한 번에 (16GB 맥 권장). 또 다른 터미널 창에서:
   ```bash
   ./scripts/dev.sh
   ```
   http://localhost:5173 — 또는 ERPNext 왼쪽 'Quality' 메뉴 아래 ERP Copilot에서 바로 열기.
   (Docker로 띄우려면 `docker compose up -d --build`, DB는 PostgreSQL)

**윈도우**는 같은 순서로 `erp\install.bat` → (선택) Ollama 앱 실행 후 `ollama pull qwen3.5:4b` → `scripts\dev.bat`.
(Docker Desktop, Python 3.10+, Node 20+, Git 필요. 파일 탐색기에서 .bat을 더블클릭해도 됩니다)

| 하고 싶은 것 | 명령 |
| --- | --- |
| ERPNext 끄기 / 켜기 | `docker compose -p erpcopilot -f erp/.frappe_docker/pwd.yml stop` / `start` |
| 시연 처음 상태로 | `erp/.venv/bin/python erp/seed/reset_demo.py && rm -rf backend/data` |
| 메모리 확인 | `./scripts/memcheck.sh` |
| AI 정확도 평가 (20건) | `backend/.venv/bin/python scripts/evaluate.py` → [`eval/`](eval/README.md) |
| 시연 대본 | [`docs/demo.md`](docs/demo.md) |
| 코드 둘러보기 (질문 대비) | [`docs/code_tour.md`](docs/code_tour.md) |
| 구조 (어디를 고치나) | [`docs/architecture.md`](docs/architecture.md) |
| (선택) 비교용 정상 LOT 추가 | `erp/.venv/bin/python erp/seed/seed_erpnext.py --extra` → BOM 트리에 R-2411-08(정상)이 함께 보임 |
| (선택) 승인자 로그인 켜기 | `.env`에 `AUTH_MODE=erpnext` → ERPNext 계정(역할 Quality Manager·System Manager)으로 로그인해야 승인 |
| 맥 점검 순서 | [`docs/mac_check.md`](docs/mac_check.md) · LLM 빠른 점검 `backend/.venv/bin/python scripts/check_llm.py` |

테스트: `cd backend && pip install -r requirements.txt -r requirements-dev.txt && pytest`

## 일정

| 날짜 | 할 일 |
| --- | --- |
| 12/10 – 12/11 | ERPNext 설치, 가상 데이터, 백엔드 뼈대, API 명세 |
| 12/14 – 12/17 | AI 추출·영향 분석, 승인·ERP 반영, 화면 |
| 12/18 | 전체 흐름 연결 점검 (안 되면 범위 축소) |
| 12/21 – 12/22 | 영향 그림, 평가 20건, 리허설 |
| 12/23 | 발표 |

작업 규칙은 [`CONTRIBUTING.md`](CONTRIBUTING.md)를 보세요.
