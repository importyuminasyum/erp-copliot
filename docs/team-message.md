ERP Copilot 최신 버전을 dev에 올렸습니다. 기존 ERP에서 부서별 문서 흐름을 따라가고 AI 답변의 근거를 원본과 대조할 수 있습니다.

이번에는 5개 부서의 시연 계정 7개, 개인 업무 홈, 오늘 할 일 브리핑, 부서별 문서 검색과 ERP 인쇄본, 배정 완료 내역과 운영 보고서를 추가했습니다.

처음에는 Git과 Node.js 24로 저장본을 실행해 보세요.

```sh
git clone --branch dev https://github.com/importyuminasyum/erp-copliot.git
cd erp-copliot
npm --prefix frontend ci
npm --prefix frontend run dev:replay
```

http://localhost:5174/ 에서 LOT R-2411-07을 열고 어느 제품이 어느 고객에게 출하됐는지 찾아보세요.

부서 로그인과 실시간 AI 질문은 Python 3.12와 Docker Desktop을 추가로 준비한 뒤 scripts 폴더에서 Mac은 showcase.command, Windows는 showcase.bat을 실행하세요. 구매 담당자 → AI에게 오늘 할 일 묻기 → 보내기 → 흐름도 → ERP 원본 보기 순서로 발주와 입고 수량을 대조해 주세요. 가상 데이터가 유지되므로 배정 완료는 취소해 주세요.

먼저 E(Windows 설치)와 C(ERP 권한)를 맡을 분을 정하고 싶습니다. A(설계 변경), D(AI 평가), B(사용성), F(발표) 중에서도 원하는 역할을 알려 주세요. 막힌 지점은 사용한 계정 역할과 가상 문서 번호, 기대한 결과와 실제 결과를 함께 남겨 주세요. 작업 브랜치와 PR의 기준은 dev입니다.

- [설치와 첫 실습](https://github.com/importyuminasyum/erp-copliot/blob/dev/docs/team-guide.md)
- [팀원 자료와 NIST 제조 검사 실습](https://github.com/importyuminasyum/erp-copliot/blob/dev/docs/team-data.md)
- [업무 분담표](https://github.com/importyuminasyum/erp-copliot/blob/dev/docs/tasks.csv)
- [피드백 양식](https://github.com/importyuminasyum/erp-copliot/blob/dev/docs/feedback.csv)
- [발표자료와 시범 도입 안내서](https://github.com/importyuminasyum/erp-copliot/tree/dev/docs/presentation)
