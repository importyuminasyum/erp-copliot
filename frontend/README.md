# frontend

React + TypeScript (Vite) 화면입니다. 그래프는 `@xyflow/react`.

```bash
npm install
npm run dev        # http://localhost:5173
```

| 메뉴 | 주소 | 내용 |
| --- | --- | --- |
| 시각화 › 영향 연결 | `#/impact?lot=R-2411-07` | LOT · 관절 모듈 · 로봇 · 고객/재고 연결. 주황 선은 출하 경로, 빨간 LOT는 사용 중지 |
| 시각화 › BOM 트리 | `#/bom` | RA-6 로봇의 부품 구성, 추적 방식·재고·LOT 상태 |
| AI 에이전트 › 성적서 검사 | `#/agent` | PDF/예시 → 진행 단계, 판정과 문서 근거, ERP 영향, 변경 요청 승인 |
| AI 에이전트 › 변경 요청 | `#/requests` | 요청 목록, 승인/거절 |
| AI 에이전트 › 감사 기록 | `#/audit` | AI·사람이 한 일 |
| AI 에이전트 › AI 정확도 | `#/accuracy` | 평가 20건 결과, 방식(규칙/LLM)별 비교 |

ERPNext 메뉴의 링크가 이 주소들로 바로 들어옵니다.

- 데이터는 백엔드(`VITE_API_URL`, 기본 `http://localhost:8001`)에서 읽습니다.
- 시각화는 백엔드가 꺼져 있으면 `src/mock/`의 예시 데이터(실제 ERPNext 응답을 저장한 것)를 보여 주고, 오른쪽 위 배지가 `예시 데이터`로 바뀝니다.
- AI 에이전트 메뉴는 백엔드가 있어야 동작합니다 (예시 데이터 없음).
