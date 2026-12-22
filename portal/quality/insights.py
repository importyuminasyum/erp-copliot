"""Summaries from QIF and MTConnect. The datasets have no verified serial mapping."""
import re
from django.db.models import Count, Q, Sum
from rest_framework.decorators import api_view
from rest_framework.response import Response
from .models import InspectionMeasurement, ProcessFile


def totals(rows):
    return {key:sum(r[key] for r in rows) for key in ("groups","total","failed","flagged")}


def snapshot():
    sources = (InspectionMeasurement.objects.values("part","group__source_file")
               .annotate(groups=Count("group",distinct=True),total=Count("pk"),
                         failed=Count("pk",filter=Q(characteristic_status="FAIL")),
                         flagged=Count("pk",filter=Q(needs_check=True)))
               .order_by("part","group__source_file"))
    parts = {}
    for row in sources:
        name = row.pop("part")
        file = row.pop("group__source_file")
        label = {"FAIR":"초도 검사","QIF-IncomingInspection":"입고 검사"}.get(file.split("/")[0],"검사")
        parts.setdefault(name,[]).append({**row,"source":file,"label":label})
    items = [{"part":key,"files":rows,**totals(rows)} for key,rows in parts.items()]
    processes = list(ProcessFile.objects.values("part_type").annotate(
        files=Count("id"),events=Sum("event_count")).order_by("part_type"))
    return {**totals(items),"parts":items,"processes":processes,
            "files":sum(p["files"] for p in processes),"events":sum(p["events"] for p in processes)}


@api_view(["GET"])
def inspection_flow(request):
    return Response(snapshot())


def answer(text):
    q = re.sub(r"\s+", "", text).lower()
    if re.search(r"도면|발주|erp|인계|승인|ec[nr]|고객|출하|lot|거래처|재고|품번|bom|매출|영업|구매|작업지시|주문|납기|설계|생산량|반도체|할일|미처리|배정|[a-z]+-\d+", q):
        return "현재 NIST 자료에는 해당 ERP 업무 기록이 없습니다. 검사 결과와 가공 파일 집계를 확인할 수 있습니다.", "/flow", {}
    match = re.search(r"box|cover|plate|박스|커버|플레이트", q)
    if not match and not re.search(r"nist|실측|측정|생산|검사|제조|가공|그룹|이벤트|공차|판정|불량|합격|fail|pass|흐름|검토|데이터|현황|원본|자료|부품|시리얼|품질|qif|mtconnect", q):
        return None
    part = {"박스":"Box","커버":"Cover","플레이트":"Plate"}.get(match[0],match[0].title()) if match else ""
    query = {"part":part} if part else {}
    if re.search(r"가공|이벤트|mtconnect|생산파일",q):
        rows = ProcessFile.objects.all()
        if part:
            rows = rows.filter(part_type=part)
        totals = rows.aggregate(files=Count("pk"),events=Sum("event_count",default=0))
        return (f"{part or '전체'} 가공 파일은 {totals['files']:,}개이고 이벤트는 {totals['events']:,}건입니다. "
                "검사 시리얼과 가공 파일의 일대일 대응은 확인되지 않았습니다.", "/processes",query)
    if "흐름" in q:
        return "부품별 초도·입고 검사와 원본 판정을 볼 수 있습니다. 가공 기록은 별도로 집계합니다.", "/flow", {}
    groups = re.search(r"(?:그룹|group)(\d+)|(\d+)(?:번)?그룹",q)
    rows = InspectionMeasurement.objects.all()
    if part:
        rows = rows.filter(part=part)
    if groups:
        number = groups[1] or groups[2]
        query["group__inspection_group_id"] = number
        rows = rows.filter(group__inspection_group_id=number)
    if "입고" in q or "초도" in q:
        prefix = "QIF-IncomingInspection/" if "입고" in q else "FAIR/"
        rows = rows.filter(group__source_file__startswith=prefix)
        query["q"] = prefix
    summary = rows.aggregate(total=Count("pk"),groups=Count("group",distinct=True),
                             failed=Count("pk",filter=Q(characteristic_status="FAIL")),
                             flagged=Count("pk",filter=Q(needs_check=True)))
    if re.search(r"공차|재검토",q):
        query["flagged"] = "1"
    elif re.search(r"fail|불합격|불량",q):
        query["characteristic_status"] = "FAIL"
    return (f"{part or '전체'} 검사 그룹 {summary['groups']:,}개에서 측정값 {summary['total']:,}건을 확인했습니다. "
            f"원본 FAIL은 {summary['failed']:,}건, 공차 검토 대상은 {summary['flagged']:,}건입니다.",
            "/measurements",query)
