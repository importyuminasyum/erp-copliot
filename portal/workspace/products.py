from django.conf import settings
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from app.flow.workcase_model import valid_number
from . import nist_case, product_nist, release_demo
from .product_keys import Query, candidate
from .product_erp import Access
from .events import record
from .shipments import component
from .views import employee_view


def source(request):
    if settings.NIST_ONLY or settings.MODE == "local":
        return "nist", "nist", product_nist
    origin = "erp-demo" if settings.MODE == "showcase" else "erp"
    return "erp", origin, Access(request)


def candidates(request, query):
    dataset, origin, provider = source(request)
    items, warning = provider.search(query)
    scenario = release_demo.SCENARIO
    code, number = scenario["item"], scenario["ecr"]["number"]
    if dataset == "erp" and release_demo.enabled(code) and query.matches("ecr", number) and provider.item(code):
        history = provider.history(code, focus="ecr")
        linked = release_demo.from_history(provider, code, history)
        if linked and linked["ecr"] and not any(row["id"] == code for row in items):
            items.append(candidate(code, history["name"], history["code"], {"ecr":[number]}, query))
    for item in items:
        item.update(dataset=dataset, origin=origin)
    demo = nist_case.search(query,request)
    if demo:
        if settings.NIST_ERP:
            # The native Item and the linked case describe one product.
            item_codes = set(nist_case.aliases()["code"])
            items = [row for row in items if row["id"] not in item_codes]
        items.insert(0,demo)
    record(request, "제품 검색", f"{len(items)}건")
    return {"candidates": items, "warning": warning}


@never_cache
@api_view(["GET"])
def search(request):
    return Response(candidates(request, Query(request.query_params)))


@never_cache
@api_view(["GET"])
def history(request):
    key = request.query_params.get("id", "")
    if not valid_number(key):
        raise ValidationError("제품 식별자를 확인하세요.")
    if request.query_params.get("dataset") == nist_case.DATASET:
        data = nist_case.history(key,request)
    else:
        dataset, origin, provider = source(request)
        if request.query_params.get("dataset", dataset) != dataset:
            raise ValidationError("현재 모드에서 사용할 수 없는 데이터입니다.")
        data = provider.history(key)
        if dataset == "erp":
            data["assembly"] = component(provider, key) or component(provider, key, finished=True)
            demo = release_demo.from_history(provider, key, data)
            if demo:
                data["drawing_demo"] = demo
                if demo.get("ecr"):
                    req = demo["ecr"]
                    numbers = data["aliases"].setdefault("ecr", [])
                    if req["number"] not in numbers:
                        numbers.append(req["number"])
                    data["documents"].insert(0, {
                        "id":"Simulated ECR:" + req["number"], "origin":"simulated",
                        "stage":req["to_team"], "label":"가상 설계 변경 요청서", "number":req["number"],
                        "title":req["number"], "date":req["requested_at"],
                        "status":f"{req['from_team']} → {req['to_team']}", "note":req["reason"],
                        "source":f"품번 {key} · 연결 ECN {req['ecn']} · 도면 {demo['drawing']} {demo['target']['revision']}",
                        "refs":[("ecr", req["number"])]})
            data["warning"] = provider.notice()
        data.update(id=key, dataset=dataset, origin=origin)
        for row in data["documents"]:
            row.setdefault("origin", origin)
    record(request, "제품 이력", f"{len(data['documents'])}건", dataset=data["dataset"])
    return Response(data)


@never_cache
@api_view(["GET"])
@employee_view
def original(request):
    response = Access(request).original(request.query_params.get("ref", ""))
    if response.status_code == 200:
        record(request, "제품 문서 열람", "확인")
    return response
