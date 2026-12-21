# 반도체 ECN 적용 추적 시연

[업무 흐름도 2D](http://localhost:5173/#/flow?scenario=semiconductor) · [업무 흐름도 3D](http://localhost:5173/#/flow?scenario=semiconductor&view=3d) · [2D 화면](p1-examples/semiconductor.png) · [3D 화면](p1-examples/semiconductor-3d.png) · [미적용 경로](p1-examples/semiconductor-flagged.png) · [공개 자료](p1-examples/semiconductor-sources.png)

시연 기준일은 2026년 12월 21일 오전 9시(한국 시간)다. 회사명과 고객명, 문서, LOT, 승인과 배포, 생산·출하 기록은 가상이다. 시연 화면에서 메일을 발송하거나 ERP 문서를 수정하지 않는다. 사내용 빌드에는 이 화면과 데이터가 포함되지 않는다.

## 발표 시연 순서

**업무 흐름과 영향 범위 → 반도체 ECN**을 선택한다. 빨간 요약에서 품번과 LOT를 누르면 출하 고객 또는 사내 재고의 근거가 열린다. **2D 한눈에 보기**와 **3D 보기**를 전환해도 검색 조건, 선택한 LOT와 상세 단계, 재생 진행 상태를 유지한다. **ERP LOT 보기**로 기존 조회 화면에 돌아간다.

1. **전체 생산**에서 품번 3종, 6개 LOT, 생산량 4,800개를 보여 준다. 고객 요구가 영업에서 설계로 전달되고, 통지서가 승인·배포된 뒤 각 LOT로 이어지는 흐름을 설명한다.
2. **미적용**을 눌러 구버전으로 생산한 2개 LOT, 총 1,800개만 남긴다. 출하된 제품과 공장 안에 있는 제품으로 대응 범위가 갈린다.
3. **LOT-A17 → 경로 재생**을 누른다. ECR-104의 공급 안정화 요청, ECN-104 승인, MAIL-104 발송, 생산 기록, 고객 출하 순서로 오른쪽 근거가 바뀐다. 12월 9일 14시 30분에 통지를 발송했으나 12월 11일 생산 기록은 ECN-101이다. 새봄전자에 출하한 1,200개의 영향 범위를 확인한다. 같은 고객에게 출하한 LOT-A18 800개는 ECN-104를 적용해 미적용 수량에서 제외된다.
4. **LOT-B04**의 실제 변경 항목을 확인한다. 고온 검사를 추가한 ECN-106을 배포했지만 600개를 ECN-102로 생산했다. 아직 출하하지 않아 출하 전 검토 대상이다.
5. **확인 필요**에서 LOT-B05의 생산 기록에 적용 번호가 없음을 확인한다. 누락을 구버전 적용으로 단정하지 않는다.
6. **전체 경로**로 돌아가 LOT-C31을 고른다. ECN-108의 승인 후 메일 발송 전인 12월 16일 11시에 생산을 시작해 ECN-103 적용이 맞다. 같은 품번의 ECN-109는 승인 후 미발송 상태다. LOT-C32의 기준은 여전히 ECN-108이다.

## 판정 근거

품번별 승인 완료 이후 발송에 성공한 시각을 적용 기준으로 사용한다. 생산 시작 시각까지의 배포 이력만으로 기존 공통 판정 함수를 실행한다. 같은 ECN의 재발송은 새 개정으로 세지 않는다. 적용 번호가 없거나 해당 품번에 배포된 적이 없는 번호라면 확인이 필요하다. ECN 미적용 자체는 검사 불합격이나 실제 제품 결함을 뜻하지 않는다.

| 품번 | 생산 LOT | 생산 당시 기준 | 실제 적용 | 판정 | 수량 | 출하 |
| --- | --- | --- | --- | --- | ---: | --- |
| PMX-480 | LOT-A17 | ECN-104 | ECN-101 | 미적용 | 1,200 | 새봄전자 |
| PMX-480 | LOT-A18 | ECN-104 | ECN-104 | 적용 | 800 | 새봄전자 |
| SNS-210 | LOT-B04 | ECN-106 | ECN-102 | 미적용 | 600 | 미출하 |
| SNS-210 | LOT-B05 | ECN-106 | 미기록 | 확인 필요 | 500 | 미출하 |
| DRV-730 | LOT-C31 | ECN-103 | ECN-103 | 적용 | 750 | 한솔모션 |
| DRV-730 | LOT-C32 | ECN-108 | ECN-108 | 적용 | 950 | 미출하 |

## 외부 공개 자료

- McCann, M. & Johnston, A. (2008). [SECOM](https://doi.org/10.24432/C54305). UCI Machine Learning Repository. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). 공개 파일의 검사 시각과 합격·불합격 값을 월별 집계로 변환했다. 총 1,567건 중 1,463건 합격, 104건 불합격이다. 원본의 검사값을 가상 LOT에 연결하거나 불합격 원인을 ECN으로 추정하지 않았다.
- [Texas Instruments의 PCN 20200109000.1, 3쪽](https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/14/PCN20200109000.pdf#page=3)은 웨이퍼 생산처를 추가한 고객 통지 사례다. 가상의 전원관리 IC 변경 주제를 구성하는 데 참고했다. 고객 통지서에서 회사 내부의 승인이나 배포 기록을 추정하지 않았다.

## 재현

아래 첫 명령은 [시연 자료](../frontend/src/mock/semiconductor.json)를 로컬에서 다시 생성한다. 두 번째 명령만 UCI의 공개 자료를 받아 [통계](../frontend/src/mock/secom.json)를 갱신한다. 시연 화면은 저장해 둔 결과를 사용한다.

```sh
backend/.venv/bin/python scripts/build_semiconductor_demo.py
backend/.venv/bin/python scripts/import_secom.py
(cd backend && .venv/bin/python -m pytest -q tests/test_semiconductor.py)
(cd frontend && node tests/semiconductor-browser.mjs)
```
