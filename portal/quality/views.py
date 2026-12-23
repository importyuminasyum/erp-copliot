from django.db.models import Case, When, Value, Count, Q, Exists, OuterRef
from workspace.events import record
from rest_framework import serializers, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .models import InspectionMeasurement as Measurement, InspectionGroup, Reviewed, Discussion, Comment
from .judgment import evidence
from . import failure_agent


class Row(serializers.ModelSerializer):
    group_number = serializers.CharField(source="group.inspection_group_id")
    source = serializers.CharField(source="group.source_file")
    serial = serializers.CharField(source="group.serial_numbers")
    group_status = serializers.CharField(source="group.inspection_status")
    reviewed = serializers.BooleanField(source='is_reviewed', read_only=True)
    reason = serializers.SerializerMethodField()

    class Meta:
        model = Measurement
        fields = "__all__"

    def get_reason(self, row):
        return evidence(row)


def recommended(current, user):
    # Scores are deterministic, tied results use the unique source key.
    rules = [
        (Q(characteristic_status="FAIL"), 4, "원본 FAIL"),
        (Q(part=current.part), 2, "같은 부품"),
        (Q(characteristic_name=current.characteristic_name), 1, "같은 특성"),
    ]
    score = sum(Case(When(test, then=Value(n)), default=Value(0)) for test, n, _ in rules)
    candidates = (Measurement.objects.select_related("group").exclude(pk=current.pk)
                  .exclude(reviewed__user=user).annotate(score=score).filter(score__gt=0)
                  .order_by("-score", "measurement_key")[:3])
    return [{"id": r.pk, "part": r.part, "group": r.group.inspection_group_id,
             "name": r.characteristic_name, "source": r.group.source_file, "score": r.score,
             "why": [label for ok, (_, _, label) in zip(
                 [r.characteristic_status == "FAIL", r.part == current.part,
                  r.characteristic_name == current.characteristic_name], rules) if ok],
             "needs_check": r.needs_check} for r in candidates]


@api_view(["GET"])
def summary(request):
    data = Measurement.objects.aggregate(
        total=Count("pk"), failed=Count("pk", filter=Q(characteristic_status="FAIL")),
        flagged=Count("pk", filter=Q(needs_check=True)), sources=Count("group__source_file", distinct=True))
    return Response({**data, "groups": InspectionGroup.objects.count(),
                     "reviewed": Reviewed.objects.filter(user=request.user).count(),
                     "open": Discussion.objects.filter(resolved=False).count()})


class Measurements(viewsets.ReadOnlyModelViewSet):
    serializer_class = Row

    def get_queryset(self):
        user = self.request.user
        qs = Measurement.objects.select_related("group").annotate(
            is_reviewed=Exists(Reviewed.objects.filter(user=user, measurement=OuterRef("pk"))))
        if self.action == "list":
            query = self.request.query_params
            for field in ["part", "characteristic_status", "group__inspection_group_id"]:
                if query.get(field):
                    qs = qs.filter(**{field: query[field][:100]})
            if query.get("group_id"):
                group = query["group_id"]
                if len(group) > 18 or not group.isascii() or not group.isdecimal():
                    raise ValidationError("검사 그룹을 확인하세요.")
                qs = qs.filter(group_id=int(group))
            if query.get("source"):
                qs = qs.filter(group__source_file=query["source"])
            if query.get("flagged") == "1":
                qs = qs.filter(needs_check=True)
            if query.get("unread") == "1":
                qs = qs.filter(is_reviewed=False)
            for word in query.get("q", "")[:100].split()[:6]:
                qs = qs.filter(Q(group__inspection_group_id=word) | Q(characteristic_name__icontains=word)
                               | Q(group__source_file__icontains=word) | Q(group__serial_numbers__icontains=word)
                               | Q(part__iexact=word))
        return qs.order_by("pk")

    @action(detail=True, methods=["get"])
    def impact(self, request, pk=None):
        from workspace.nist_case import failure_path
        from workspace.handoffs import related
        row = self.get_object()
        path = failure_path(row,request)
        record(request, "NIST 불합격 영향 경로", "가상 연결 조회", measurement=row.pk, part=row.part)
        response = Response({**path, "measurement": Row(row).data,
                             "handoffs": related(request, row), "agent": failure_agent.briefing(row, path)})
        response["Cache-Control"] = "private, no-store"
        return response

    @action(detail=True, methods=["post"])
    def ask(self, request, pk=None):
        from .questions import explain
        row = self.get_object()
        text = request.data.get("question") if isinstance(request.data, dict) else None
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= 240:
            raise ValidationError("선택한 실측 기록에 대해 240자 이내로 질문하세요.")
        if request.data.get("scope") == "failure":
            from workspace.nist_case import failure_path
            path = failure_path(row,request)
            reply = failure_agent.answer(row, path, text.strip())
            record(request, "불합격 후속 질문", reply["topic"], measurement=row.pk)
            return Response(reply, headers={"Cache-Control": "private, no-store"})
        return Response(explain(row, text.strip(), evidence(row)))

    def retrieve(self, request, *args, **kwargs):
        row = self.get_object()
        data = {**Row(row).data, "recommendations": recommended(row, request.user)}
        if hasattr(request,"_nist_snapshot"):
            data["erp_group"] = request._nist_snapshot[0][row.group_id]["name"]
        return Response(data)

    @action(detail=True, methods=["put", "delete"])
    def reviewed(self, request, pk=None):
        target = {"user": request.user, "measurement": self.get_object()}
        if request.method == "DELETE":
            Reviewed.objects.filter(**target).delete()
            return Response(status=204)
        _, created = Reviewed.objects.get_or_create(**target)
        return Response({"reviewed": True}, status=201 if created else 200)


class Note(serializers.ModelSerializer):
    class Meta:
        model = Comment
        fields = ["id", "parent", "body", "byline", "created"]
        read_only_fields = ["byline", "created"]


class Topic(serializers.ModelSerializer):
    mine = serializers.SerializerMethodField()
    part = serializers.CharField(source="measurement.part", read_only=True)
    characteristic = serializers.CharField(source="measurement.characteristic_name", read_only=True)
    replies = serializers.IntegerField(read_only=True)
    comments = Note(many=True, read_only=True)

    class Meta:
        model = Discussion
        fields = ["id", "title", "body", "byline", "resolved", "created", "measurement",
                  "mine", "part", "characteristic", "comments", "replies"]
        read_only_fields = ["byline", "resolved", "created"]

    def get_mine(self, obj):
        return self.context["request"].user.id == obj.author_id

    def get_fields(self):
        fields = super().get_fields()
        if self.context["view"].action != "retrieve":
            fields.pop("comments")
        return fields


class Topics(viewsets.ModelViewSet):
    serializer_class = Topic
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        qs = (Discussion.objects.select_related("measurement").annotate(replies=Count("comments"))
              .order_by("-created", "-pk"))
        if self.action == "list":
            ref = self.request.query_params.get("measurement")
            if ref:
                if not ref.isdecimal() or len(ref) > 12:
                    raise ValidationError("측정 번호를 확인하세요.")
                qs = qs.filter(measurement=ref)
            if self.request.query_params.get("open") == "1":
                qs = qs.filter(resolved=False)
        return qs

    def author(self):
        return {"author": self.request.user, "byline": self.request.employee["name"][:180]}

    def perform_create(self, serializer):
        serializer.save(**self.author())
        record(self.request, "검토 글 작성", "완료")

    def partial_update(self, request, *args, **kwargs):
        obj = self.get_object()
        if obj.author_id != request.user.id:
            raise PermissionDenied("글 작성자만 해결 상태를 변경할 수 있습니다.")
        if not isinstance(request.data, dict) or set(request.data) != {"resolved"} or type(request.data["resolved"]) is not bool:
            raise ValidationError("해결 상태만 변경할 수 있습니다.")
        obj.resolved = request.data["resolved"]
        obj.save(update_fields=["resolved"])
        record(request, "검토 상태 변경", "해결" if obj.resolved else "열림")
        return Response(self.get_serializer(obj).data)

    @action(detail=True, methods=["post"])
    def comments(self, request, pk=None):
        topic = self.get_object()
        item = Note(data=request.data)
        item.is_valid(raise_exception=True)
        parent = item.validated_data.get("parent")
        if parent and (parent.discussion_id != topic.pk or parent.parent_id):
            raise ValidationError("같은 글의 댓글에 답글을 작성하세요.")
        item.save(discussion=topic, **self.author())
        record(request, "검토 댓글 작성", "완료")
        return Response(item.data, status=201)


@api_view(["GET"])
def processes(request):
    from .models import ProcessFile
    rows = list(ProcessFile.objects.order_by("part_type", "file_instance_number").values())
    return Response({"files": rows, "events": sum(row["event_count"] for row in rows)})
