"""업무 흐름 (서류 연결 지도).

LOT 하나를 따라 물건이 움직인 길 위에 부서별 서류를 펼치고, 서류 사이가 무엇으로 이어졌는지 보여 준다.
ERP와 무관한 공통 모델(model.py)과 조립(builder.py), ERP별 어댑터(erpnext.py)로 나뉜다.
다른 ERP에 붙일 때는 어댑터만 새로 만들면 된다. 설계: docs/flow_design.md
"""
