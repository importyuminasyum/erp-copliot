"""Business dates for the ERP query catalog. ERP calendar days are inclusive."""
import calendar
import re
from datetime import date, timedelta

from django.utils import timezone


# label, ERP field. A manufacture posting is a production event, not a work order.
DATES = {
    "Purchase Order": ("발주일", "transaction_date"),
    "Sales Order": ("수주일", "transaction_date"),
    "Purchase Receipt": ("입고일", "posting_date"),
    "Delivery Note": ("출하일", "posting_date"),
    "Stock Entry": ("전기일", "posting_date"),
    "Work Order": ("실제 작업 완료일", "actual_end_date"),
    "Quality Inspection": ("검사일", "report_date"),
}


def basis(plan):
    if plan.manufacture:
        return "생산일", "posting_date"
    return DATES.get(plan.kind, ("수정일", "modified"))


def verified_day(value):
    try:
        return date.fromisoformat(str(value or "")[:10]).isoformat()
    except ValueError:
        return ""


# Exclude document numbers such as MAT-DN-2026-00001 and PO-2026-11-05.
DATE = re.compile(r"(?<![a-z0-9-])(\d{4})[-./년](\d{1,2})[-./월](\d{1,2})일?(?!\d)")
KOREAN = re.compile(r"(?<![\d-])(?:(\d{4})년)?(\d{1,2})월(?:(\d{1,2})일)?")
PERIODS = {"오늘":"오늘|금일", "어제":"어제|전일", "이번 주":"이번주|금주", "지난주":"지난주|저번주|전주",
           "이번 달":"이번달|이달|금월", "지난달":"지난달|저번달|전월"}
DATED = re.compile("|".join(PERIODS.values()) + r"|(?:최근|지난)\d+일|\d월|\d{4}[-./]\d{1,2}[-./]\d")


def period(text):
    # Preserve the boundary in e.g. "AX-5 2026-11-02" before collapsing spaces.
    q = re.sub(r"\s+", " ", text.lower())
    q = re.sub(r"(?<![a-z0-9]) | (?!\d)", "", q)
    today = timezone.localdate()
    q = DATE.sub(lambda m: f"{m[1]}년{m[2]}월{m[3]}일", q)
    # '11월 1일부터 5일까지' uses the same month at both ends.
    q = re.sub(r"(\d+월)(\d+일)(부터|[~～–-])(\d+일)", r"\1\2\3\1\4", q)
    spans = list(KOREAN.finditer(q))
    if spans:
        year = today.year
        dates = []
        for m in spans:
            year = int(m[1] or year)
            month = int(m[2])
            first = date(year, month, int(m[3] or 1))
            dates.append((first, first if m[3] else first.replace(day=calendar.monthrange(year, month)[1])))
        start, end = dates[0][0], dates[-1][1]
        if len(spans)==1 and q[spans[0].end():].startswith(("부터","이후")):
            end = today
        if end < start or len(spans)>2:
            raise ValueError
        return start.isoformat(), end.isoformat()
    week = today - timedelta(days=today.weekday())
    month = today.replace(day=1)
    yesterday = today - timedelta(days=1)
    last = month - timedelta(days=1)
    ranges = {"오늘":(today,today), "어제":(yesterday,yesterday), "이번 주":(week,today),
              "지난주":(week-timedelta(days=7),week-timedelta(days=1)), "이번 달":(month,today),
              "지난달":(last.replace(day=1),last)}
    for title, pattern in PERIODS.items():
        if re.search(pattern,q):
            return tuple(d.isoformat() for d in ranges[title])
    days = re.search(r"(?:최근|지난)(\d+)일",q)
    if days:
        if not 1 <= int(days[1]) <= 9999:
            raise ValueError
        return (today-timedelta(days=int(days[1])-1)).isoformat(), today.isoformat()
    return "", ""
