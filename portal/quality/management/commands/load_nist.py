"""Install a fixed, reproducible snapshot. Never replace records referenced by staff reviews."""
import gzip
import hashlib
from pathlib import Path
from django.core.management import BaseCommand, CommandError, call_command
from django.db import transaction
from django.db.models import Count, F, Q
from quality.models import InspectionGroup as Group, InspectionMeasurement as Record

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "nist.json.gz"
SHA = "365d40fe38e9563bf7206793709fe20b66017dbfb87ff466fbcbb3ab5e994273"


class Command(BaseCommand):
    help = "검증된 제조 실측 fixture를 적재하고 연결 및 판정 합계를 검사합니다."

    @transaction.atomic
    def handle(self, **options):
        if hashlib.sha256(gzip.decompress(FIXTURE.read_bytes())).hexdigest() != SHA:
            raise CommandError("NIST fixture가 기준 파일과 다릅니다.")
        if not Group.objects.exists() and not Record.objects.exists():
            call_command("loaddata", str(FIXTURE), verbosity=0)
        bad = Group.objects.annotate(
            n=Count("measurements"),
            fails=Count("measurements", filter=Q(measurements__characteristic_status="FAIL")),
        ).exclude(n=F("characteristic_count"), fails=F("failed_characteristics"))
        actual = (Group.objects.count(), Group.objects.filter(inspection_status="FAIL").count(),
                  Record.objects.count(), Record.objects.filter(characteristic_status="FAIL").count(),
                  Record.objects.filter(needs_check=True).count())
        if actual != (118, 44, 4229, 154, 76) or bad.exists() or Record.objects.filter(part="").exists():
            raise CommandError("원본 집계 또는 상위 그룹이 다릅니다. 기존 데이터는 덮어쓰지 않습니다.")
        self.stdout.write("NIST 검사 그룹 118개 · 특성 4,229건 · 원본 FAIL 154건 · 공차 검토 76건")
