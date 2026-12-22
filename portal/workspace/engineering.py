"""Fictional training data is served only in local and isolated showcase modes."""
import json
from datetime import datetime
from django.conf import settings
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from app.flow.engineering import compare_production


def scenarios():
    file = settings.BASE_DIR.parent / "frontend/src/mock/semiconductor.json"
    data = json.loads(file.read_text(encoding="utf8"))
    for product in data["products"]:
        for lot in product["lots"]:
            # Replace every saved expectation with the same calculation as live ERP.
            lot.update(compare_production(product["changes"], product["item"], lot["started_at"],
                                          lot["applied"], now=datetime.fromisoformat(data["asOf"]),
                                          include_release=True))
    return data


@api_view(["GET"])
def engineering(request):
    if settings.MODE == "erp":
        raise NotFound()
    return Response(scenarios())
