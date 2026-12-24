# 팀 역할과 구현 근거

[프로젝트 소개](README.md) · [검증 기록](RESULTS.md) · [전환 브랜치](https://github.com/importyuminasyum/erp-copliot/tree/feat/django-vue-p0)

## 함께 해결한 문제

설계 변경이 승인되고 배포됐다고 해서 생산이 새 도면을 썼다는 보장은 없습니다. 두 사람이 같은 품번을 기준으로 설계·생산·영업의 질문을 정리했습니다. 구현한 화면과 시연 순서가 같은 근거를 가리키도록 맞췄습니다. 다음은 발표 때 분담한 역할과 저장소에서 확인할 수 있는 변경입니다.

| 역할 | 맡은 작업 | 대표 근거 |
| --- | --- | --- |
| 김현태 · 현업 시나리오와 제품 구현 | 설계 경험에서 조회와 인계 문제 정의, ERPNext 연동, 에이전트, 2D·3D 경로, 엑셀 전처리, 별도 승인 후 품질검사 초안 등록 | [제품 흐름](https://github.com/importyuminasyum/erp-copliot/commit/51fa8ba990198817c71040501cabac9125d7740c) · [전표 추적](https://github.com/importyuminasyum/erp-copliot/commit/1d367c55bddf355933f04a6c3d77b669449be5f7) · [엑셀](https://github.com/importyuminasyum/erp-copliot/commit/fcf503cb9bc51b062e96c631247caca3c4dd70f3) · [권한별 조회](https://github.com/importyuminasyum/erp-copliot/commit/6f6cdbf9a870242baf1737ac843ef90ffa23e6e8) · [품질 등록](https://github.com/importyuminasyum/erp-copliot/commit/48be868e3873f84d35b35959441405e8d15d25ee) |
| 최유민 · 실행 환경과 사용자 안내 | 프로젝트 초기 환경, 테스트 실행 경로 수정, Windows에서 화면이 열리도록 정적 파일 응답 수정과 회귀 검사, 공개 사이트의 시연 화면 15개 구성 | [CI 실행](https://github.com/importyuminasyum/erp-copliot/commit/8f5bc68a374d4f5170459fc5b5d8b4635a9f9e6b) · [파일 형식 처리](https://github.com/importyuminasyum/erp-copliot/commit/d0363405d3ddbadb4cf3296a8ff3fbf0d3eb8e32) · [회귀 검사](https://github.com/importyuminasyum/erp-copliot/commit/76835d372f27a9fd1fd0acfeeada9e60d151e933) · [공개 사이트](https://github.com/importyuminasyum/erp-copilot-landing/commit/f05399959efc08650f1cff4c73ab2637ad1e1ae4) |

**연결해서 설명할 협업 사례**　Windows에서 JavaScript나 CSS가 일반 텍스트로 전달되면 웹 화면이 제대로 열리지 않을 수 있었습니다. 최유민이 Django에서 파일별 응답 형식을 명시하고 잘못된 운영체제 정보를 흉내 내는 테스트를 작성했습니다. 김현태가 [Windows 실행 검사](https://github.com/importyuminasyum/erp-copliot/commit/919b682e1ae457a26082d03bd97d20ba95e1c330)에 이 테스트를 포함했습니다. 팀원이 수정한 문제가 이후에도 다시 생기지 않는지 함께 확인할 수 있게 됐습니다.

공개 사이트와 로그인 가능한 Django 포털은 별도입니다. [포털 연동 변경](https://github.com/importyuminasyum/erp-copliot/commit/a819689bc7a5d0222c0d58758beeb0cf7b298497)에는 팀의 화면 예시, 포털 로그인, 설치 안내와 다운로드 검사가 포함됩니다. 기존 브랜치의 [한글 JSON 테스트 수정](https://github.com/importyuminasyum/erp-copliot/commit/b0b253531d6159421ddfe656c90c783c994cca9b)은 별도 기여자의 작업으로 두 사람의 개인 성과에 포함하지 않습니다.

## 담당 업무를 짧게 소개할 때

**현업 시나리오·제품 구현**　설계부서에서 도면 배포 뒤 실제 적용 여부를 다시 문의하던 경험을 바탕으로 부품 번호, 생산 이력, 출하 전표를 연결했습니다. AI가 찾을 문서를 고르고 서버가 원본을 대조하도록 나눠, 출하 근거가 부족한 경우에는 확인이 필요한 단계가 보이도록 했습니다.

**실행 환경·제품 안내**　처음 접하는 사람이 부서별 질문을 따라 제품을 살펴볼 수 있도록 화면 15개를 구성했습니다. Windows에서 화면을 불러오지 못하는 문제를 파일 응답 형식과 연결해 해결하고, 같은 오류를 재현하는 테스트로 이후 변경을 확인할 수 있게 했습니다.

## 구현을 직접 찾는 방법

| 질문 | 확인할 코드 |
| --- | --- |
| 질문을 어떤 문서 조회로 바꾸나요? | [질문 분류](../../portal/workspace/query_plan.py) · [에이전트](../../portal/workspace/assistant.py) |
| 부품과 완제품이 실제로 연결됐나요? | [생산·출하 근거](../../portal/workspace/delivery.py) · [제품 검색](../../portal/workspace/products.py) |
| 2D에서 보던 이력을 3D에서 어떻게 보나요? | [업무 흐름](../../portal/web/src/Flow.vue) · [3D 화면](../../portal/web/src/Space.vue) |
| 엑셀 원본은 유지되나요? | [양식 편집](../../portal/web/src/SheetEditor.vue) · [서버 처리](../../portal/workspace/sheets.py) |
| 쓰기 전에 무엇을 검사하나요? | [등록 요청](../../portal/workspace/inspection_drafts.py) · [권한과 절차](../../portal/INSPECTION.md) |
| 비밀번호 로그인이 왜 필요한가요? | [세션과 다운로드](../../portal/workspace/login.py) · [접근 제어 테스트](../../portal/workspace/test_welcome.py) |
| Windows에서 어떻게 동작을 확인했나요? | [정적 파일 응답](../../portal/config/shared_urls.py) · [회귀 테스트](../../portal/workspace/test_portal_asset_mime.py) · [Windows CI](../../.github/workflows/windows-recording.yml) |

## 회사에서 자주 나올 질문

**기존 프로그램과 같이 써도 되나요?**

네. 같은 회사 기록을 두 방식으로 조회합니다. 숙련자가 도면을 찾을 때는 기존 단축 검색이 더 빨랐고, 여러 조건의 과거 입고를 찾을 때는 질문 방식이 더 빨랐습니다.

**AI가 잘못 답하면 어떻게 하나요?**

명확한 표현은 규칙으로 분류하고 모호할 때만 모델이 후보를 고르게 합니다. 서버가 직원 권한으로 전표를 확인하고 연결 근거가 없으면 미확인으로 안내합니다. 실제 등록은 검토와 승인을 거칩니다.

**우리 회사에도 바로 연결할 수 있나요?**

연동을 시험한 제품은 ERPNext입니다. 사내 계정, 문서 번호 체계, API, 부서별 열람 범위를 대조한 뒤 한 부서에서 읽기부터 시험하는 방식을 권합니다. 브라우저 설치만으로 회사 시스템에 연결되지는 않습니다.

**효과를 어떻게 판단하나요?**

같은 자료를 두 방식으로 찾도록 하고 정답 일치, 걸린 시간, 담당자 재문의, 잘못 옮긴 항목 수를 함께 봅니다. 현재 측정한 것은 [전용 시연 환경에서의 화면 조회](RESULTS.md)입니다. 실제 직원의 시간과 비용 절감은 추가 검증 항목입니다.
