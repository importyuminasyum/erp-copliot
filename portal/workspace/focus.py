from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from app.agent import department, flow_focus
from .events import record
from .views import employee_view, batch_data


class Focus(serializers.Serializer):
    id = serializers.CharField(max_length=512)
    number = serializers.CharField(max_length=140, required=False, allow_blank=True)
    question = serializers.CharField(max_length=500)


@api_view(["POST"])
@employee_view
def ask(request):
    selection = Focus(data=request.data)
    selection.is_valid(raise_exception=True)
    ref = selection.validated_data
    graph = batch_data(request)
    data = flow_focus.answer(graph, ref["id"], ref.get("number"), ref["question"], lambda _: None)
    record(request, "LOT 근거 질문", "답변")
    return Response(data)


@api_view(["POST"])
@employee_view
def explain(request):
    scope = department.Scope.model_validate(request.data)
    graph = batch_data(request)
    answer = {}
    for part in department.explain(graph, scope):
        answer.update(part)
    if "error" in answer:
        raise NotFound(answer["error"])
    record(request, "부서 연결 설명", "답변")
    return Response(answer)
