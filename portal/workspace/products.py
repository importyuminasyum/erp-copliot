from django.conf import settings
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from app.flow.workcase_model import valid_number
from . import product_nist
from .product_keys import Query
from .product_erp import Access
from .events import record
from .views import employee_view


def source(request):
    if settings.NIST_ONLY or settings.MODE == "local":
        return product_nist
    return Access(request)


@never_cache
@api_view(["GET"])
def search(request):
    items, warning = source(request).search(Query(request.query_params))
    record(request, "제품 검색", f"{len(items)}건")
    return Response({"candidates": items, "warning": warning})


@never_cache
@api_view(["GET"])
def history(request):
    key = request.query_params.get("id", "")
    if not valid_number(key):
        raise ValidationError("제품 식별자를 확인하세요.")
    data = source(request).history(key)
    record(request, "제품 이력", f"{len(data['documents'])}건")
    return Response(data)


@never_cache
@api_view(["GET"])
@employee_view
def original(request):
    response = Access(request).original(request.query_params.get("ref", ""))
    if response.status_code == 200:
        record(request, "제품 문서 열람", "확인")
    return response
