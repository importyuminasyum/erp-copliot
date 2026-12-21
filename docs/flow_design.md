# 업무 흐름 (서류 연결 지도) 설계

> 모든 회사·문서·수치는 가상입니다.

## 왜 만드나

제품 하나를 출고해도 부서마다 다른 서류를 다른 곳에 올린다. 구매는 발주·입고, 품질은 검사·성적서,
생산은 작업 지시·생산 실적, 영업은 수주·출하, 서비스는 클레임. 서류를 이어 주는 열쇠(LOT·시리얼·문서 번호)는
대부분 ERP 안에 있지만, 그걸 따라가는 일은 사람이 한다. ERP 밖 파일(공급사 PDF 등)은 아예 끊겨 있다.

**목표:** LOT(또는 시리얼) 하나를 넣으면, 물건이 움직인 길 위에 부서별 서류를 펼치고
서류 사이가 무엇으로 이어졌는지(강한 연결 / 약한 연결)를 보여 준다.

## 원칙: 어느 ERP에도 붙인다

ERP Copilot은 회사가 쓰는 ERP를 바꾸지 않고 그 위에 붙는 도구다. 그래서 이 기능은 ERPNext 전용으로 만들지 않는다.

```
화면 (FlowView)  ← 공통 모델(JSON)만 안다
      │
backend/app/flow/builder.py   공통 모델을 만든다 (ERP 이름을 모름)
      │  FlowSource 인터페이스 (서류 조회 7가지)
backend/app/flow/erpnext.py   ERPNext 어댑터 — 다른 ERP는 이 파일만 새로 만든다
```

- **공통 서류 종류(kind)** 와 **부서** 는 `flow/model.py`에 ERP와 무관하게 정의한다.
- ERP마다 다른 것(서류 이름, 칸 이름, 원본 주소)은 어댑터 안에만 둔다.
- 어댑터는 **읽기만** 한다. ERP 쓰기는 지금처럼 `changes.py`, 사람 승인 후에만.

## 공통 모델

| 공통 종류 (kind) | 쉬운 이름 | 부서 | ERPNext 서류 |
| --- | --- | --- | --- |
| purchase_order | 발주서 | 구매·자재 | Purchase Order |
| receipt | 입고 | 구매·자재 | Purchase Receipt |
| supplier_cert | 공급사 성적서 | 구매·자재 | 입고 검사에 붙은 첨부 파일 |
| incoming_inspection | 입고 검사 | 품질 | Quality Inspection |
| recheck_report | 재검사 성적서 | 품질 | (ERP 밖) Copilot이 받은 PDF |
| nonconformance | 부적합 보고 | 품질 | Non Conformance |
| work_order | 작업 지시 | 생산 | Work Order |
| production | 생산 실적 | 생산 | Stock Entry (Manufacture) |
| sales_order | 수주 | 영업·서비스 | Sales Order |
| delivery | 출하 | 영업·서비스 | Delivery Note |
| customer_claim | 고객 클레임 | 영업·서비스 | Warranty Claim |
| change_request | 변경 요청 (AI 제안·사람 승인) | 품질 | (Copilot) |

**연결(link)의 종류와 세기**

| via | 뜻 | 세기 |
| --- | --- | --- |
| link | ERP 서류의 링크 칸 (예: 입고 검사 → 입고) | 강함 |
| lot / serial | 같은 LOT·시리얼이 두 서류에 있음 | 강함 |
| attachment | ERP 서류에 붙은 파일 | 강함 |
| ai | ERP 밖 문서에서 AI가 LOT를 읽어 이음 | 약함 |
| text | 본문 글자에 LOT가 적혀 있을 뿐 (예: 부적합 보고) | 약함 |

**물건 흐름 단계(stage)**: 공급사 → 자재(LOT) → 중간품(관절 모듈) → 완제품(로봇) → 고객.
서류는 자기가 속한 단계 아래에 붙는다.

**빠진 서류(missing)**: 공통 종류 중 이 LOT에서 찾지 못한 것. "끊긴 연결"을 보여 주는 칸이다.
(지금 가상 데이터는 발주서·작업 지시·수주 없이 입고·생산·출하가 제출되어 있어 이 세 가지가 빠짐으로 나온다.)

## API

`GET /batches/{lot}/flow`

```json
{
  "lot": "R-2411-07", "item_code": "RD-80", "erp": "ERPNext",
  "stages": [{"id": "supplier", "label": "공급사", "items": ["한빛정밀(가상)"]}, ...],
  "docs": [{"id": "erp:Purchase Receipt:MAT-PRE-2026-00001", "kind": "receipt", "label": "입고",
            "dept": "구매·자재", "stage": "material", "number": "MAT-PRE-2026-00001",
            "date": "2026-11-14", "status": "제출", "where": "erp", "url": "http://localhost:8080/app/..."}],
  "links": [{"source": "...", "target": "...", "via": "link", "strength": "strong"}],
  "missing": [{"kind": "purchase_order", "label": "발주서", "dept": "구매·자재", "why": "..."}],
  "actions": [{"owner": "자재·품질", "what": "...", "why": "..."}]
}
```

## 범위

| 단계 | 내용 | 시점 |
| --- | --- | --- |
| 1차 | LOT 기준, ERPNext 어댑터, 서류 8종 + 빠진 서류 표시, 화면 | 12/23 시연 전 |
| 2차 | 시리얼(로봇)에서 거꾸로 추적, 빠진 연결 자동 경고 목록 | 시연 후 |
| 3차 | 다른 ERP 어댑터, ERP 밖 저장소(공유 폴더·메일) 연결 | 아이디어 |

## 가상 데이터 (`seed_erpnext.py --docs`, 선택)

이미 제출된 서류는 건드리지 않고 아래만 더한다.

- 공급사 출하 성적서 PDF(QC-2411-009)를 입고 검사 MAT-QA-2026-00001에 첨부
- 부적합 보고 1건 (본문에 LOT R-2411-07, 약한 연결)
- 고객 클레임 1건 (로봇 RA6-26-0278, 세종오토부품(가상))

## 추가 (부서별 서류 전체 · 비교용 LOT)

공통 서류 종류를 18개로 늘리고 **설계·생산기술** 부서 줄을 더했다.

| 공통 종류 | 쉬운 이름 | 부서 | ERPNext | 연결 |
| --- | --- | --- | --- | --- |
| drawing | 도면 | 설계·생산기술 | 품목(Item) 첨부 | 품목 → 그 품목을 만든 생산 (강함) |
| design_change | 설계 변경 | 설계·생산기술 | 기본 BOM 첨부 | 품목 (강함) |
| material_request | 구매 요청 | 구매·자재 | Material Request | 발주서 줄의 구매 요청 칸 (강함) |
| inspection_standard | 검사 기준 | 품질 | Quality Inspection Template | 입고 검사의 검사 기준 칸 (강함) |
| corrective_action | 시정 조치 | 품질 | Quality Action | **부적합 칸이 없음** → 해결 내용의 부적합 번호 (약함) |
| maintenance_visit | 현장 점검 | 영업·서비스 | Maintenance Visit | 점검 줄의 이전 서류 = 고객 클레임 (강함) |

**비교용 LOT `R-2412-03`** (`seed_erpnext.py --full`): 구매 요청부터 시정 조치까지 링크 칸을 모두 채워 만든 LOT.
화면의 "모두 이어진 경우" 버튼. 시연 LOT `R-2411-07`("끊긴 경우")과 나란히 보여 준다.
남는 약한 연결은 ERP에 칸이 없는 곳(재검사 성적서, 부적합 보고, 시정 조치)뿐이다.
가상 PDF: `erp/seed/files/` (공급사 성적서 QC-2412-011, 도면 DWG-JM3 Rev B, 설계 변경 ECN-2611-004).
