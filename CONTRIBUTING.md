# 작업 규칙

## 브랜치

- `main`: 항상 시연 가능한 상태. 직접 push 금지, 병합 요청(MR/PR)으로만 반영.
- `dev`: 기능을 합치는 브랜치. 12/18 연결 점검은 `dev`에서 합니다.
- 기능 브랜치: `feat/<영역>-<내용>` 예) `feat/agent-extract`, `feat/backend-approval`, `fix/frontend-upload`
  - 영역: `frontend`, `agent`, `backend`, `erp`, `docs`

## 커밋 메시지

`<종류>(<영역>): <한 줄 요약>` 형식, 한국어로 써도 됩니다.

```
feat(agent): 성적서 백래시 값 추출
fix(backend): 승인 시 ERP 반영 실패 처리
docs(erp): ERPNext 설치 순서 정리
```

종류: `feat` 기능, `fix` 버그, `docs` 문서, `refactor` 구조 변경, `test` 테스트, `chore` 설정·기타

## 병합 요청

- 작은 단위로 자주 올리기 (하루 1회 이상)
- 상대방이 한 번 보고 병합 (급하면 본인 병합 후 메신저로 공유)
- 설명에 "무엇을, 어떻게 확인했는지" 한두 줄

## 절대 올리지 않는 것

- `.env`, API 키, 비밀번호, 토큰 → `.env.example`에는 이름만
- `node_modules/`, `.venv/`, DB 파일, 빌드 결과물
- 실제 회사 문서·데이터 (전 직장 자료 포함). 성적서·BOM은 모두 가상으로 만든 것만

## 영역 사이 약속

- 화면 ↔ 백엔드: REST API만 사용. 명세는 `docs/api.md`를 먼저 고치고 구현
- 에이전트 ↔ 백엔드: 에이전트는 백엔드 도구만 호출, ERP 쓰기는 "변경 요청 만들기" 하나뿐
- 백엔드 ↔ ERPNext: 사람이 승인한 변경 요청만 ERP에 반영

## 자동 검사 (CI)

GitHub에 푸시하거나 PR을 열면 `.github/workflows/ci.yml`이 자동으로 돌아요.
- 백엔드 테스트 (`backend/tests`)
- AI 평가 20건, 규칙 기반 — **위험한 오답(불합격을 합격이라고 함)이 1건이라도 있으면 실패**
- 화면 린트·타입 검사·빌드

PR은 CI가 초록색일 때 합칩니다. 로컬에서 미리 보려면: `cd backend && pytest`, `LLM_MODE=off python scripts/evaluate.py`, `cd frontend && npx eslint src && npm run build`
