"""Prepare a unique, unsubmitted pair of test documents for one local recording."""
import io
import json
import os
import secrets
import subprocess
import sys
from contextlib import contextmanager

from django.conf import settings
from django.core.files.base import ContentFile
from django.utils import timezone
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4

from app import auth
from app.erp import ERPClient
from workspace.inspection_source import extract_report
from workspace.recording import ERP, MANAGER, AUTHOR
from workspace.session import demo_account
from workspace.table_pdf import local_font


def demo_pdf(code, lot, day):
    font = local_font()
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=A4, invariant=True)
    c.setTitle(code)
    navy, muted = "#132f4b", "#46617a"

    def text(x, y, value, size=11, color=navy):
        c.setFillColor(color)
        c.setFont(font, size)
        c.drawString(x, y, value)

    def grid(y, widths, rows, header=False):
        for i, row in enumerate(rows):
            x = 34
            for j, (width, value) in enumerate(zip(widths, row)):
                title = i == 0 if header else j % 2 == 0
                c.setFillColor("#eaf1f7" if title else "#ffffff")
                c.setStrokeColor("#98abbc")
                c.rect(x, y-37, width, 37, fill=1, stroke=1)
                text(x+6, y-23, value, 10, "#b12824" if value in ("불합격","1.4") else navy)
                x += width
            y -= 37

    text(34, 781, "입고 검사 성적서", 23)
    text(450, 782, "한빛정밀(가상)", 13)
    c.line(34, 760, 560, 760)
    grid(726, [79,184,76,187], [
        ["문서 번호", code, "검사일", day],
        ["납품처", "ETA Robotics", "검사 사유", "전용 시연 ERP 등록 시험"],
        ["품목 코드", "RD-80", "품목명", "정밀 감속기"],
        ["LOT 번호", lot, "LOT 수량", "5 EA"]])
    text(34, 539, "측정 결과", 15)
    text(440, 539, "검사 표본  1 EA", 11, muted)
    grid(517, [34,115,70,120,95,92], [
        ["No","검사 항목","단위","기준","측정값","판정"],
        ["1","백래시","arcmin","1.0 이하","1.4","불합격"],
        ["2","로스트 모션","arcmin","1.0 이하","0.6","합격"],
        ["3","외관","-","손상·녹 없음","이상 없음","합격"]], True)
    text(34, 326, "종합 판정   불합격", 16, "#b12824")
    text(34, 294, "백래시가 허용 상한을 초과했습니다. 품질검사 초안으로 기록합니다.")
    text(34, 65, "ERP Copilot  /  촬영용 가상 문서     ·     실제 입고나 재고에 반영하지 않습니다.", 10, muted)
    c.save()
    return buf.getvalue()


def dedicated():
    sys.path.insert(0, str(settings.BASE_DIR.parent / "scripts"))
    from showcase import environment, local_docker, PROJECT
    if settings.MODE != "recording" or os.environ["ERP_URL"] != ERP:
        raise RuntimeError("녹화 전용 실행 파일을 사용하세요.")
    local_docker()
    def docker(*args):
        return subprocess.check_output(["docker", *args], env=environment(), timeout=20,
                                       stderr=subprocess.DEVNULL).decode().strip()
    for service in ("web", "backend"):
        identifier = PROJECT+"-"+service+"-1"
        if docker("inspect","-f",'{{index .Config.Labels "com.docker.compose.project"}}',identifier) != PROJECT:
            raise RuntimeError("시연 컨테이너가 일치하지 않습니다.")
    if docker("port",PROJECT+"-web-1","8080") != "127.0.0.1:18348":
        raise RuntimeError("전용 ERPNext 포트가 일치하지 않습니다.")
    flags = docker("exec",PROJECT+"-backend-1","env/bin/python","-c",
                   "import json; d=json.load(open('sites/common_site_config.json')); "
                   "print(int(d.get('mute_emails',0)), int(d.get('pause_scheduler',0)))")
    if flags != "1 1":
        raise RuntimeError("메일과 스케줄러가 중지된 전용 ERP가 필요합니다.")


@contextmanager
def employee(role):
    uid, password = demo_account(role)
    erp = ERPClient(ERP, uid, password)
    try:
        erp._login()
        erp.password = ""
        who = auth.profile(erp, uid)
        if ("시연 품질" not in who["teams"] or who["can_approve"] != (role=="manager")
                or uid != (MANAGER if role=="manager" else AUTHOR)):
            raise RuntimeError("시연 품질 계정의 부서·승인 역할을 확인하세요.")
        yield erp
    finally:
        erp.http.close()


def prepare(new):
    dedicated()
    folder = settings.STORE
    meta = folder/"last.json"
    if not new and not meta.is_file():
        raise RuntimeError("이 PC에 촬영 기록이 없습니다. 새 촬영을 선택하세요.")
    if new:
        tag = timezone.localdate().strftime("%y%m%d")+"-"+secrets.token_hex(3).upper()
        raw = demo_pdf("QC-FILM-"+tag, "R-FILM-"+tag, timezone.localdate().isoformat())
    else:
        data = json.loads(meta.read_text(encoding="utf8"))
        raw = (folder/"last.pdf").read_bytes()
    report, digest = extract_report(ContentFile(raw, name="take.pdf"))
    lot = report["lot"]
    if not new and (digest != data["digest"] or not lot.startswith("R-FILM-")):
        raise RuntimeError("보관한 촬영 원본을 확인하세요.")
    with employee("quality") as writer, employee("manager") as erp:
        if erp.get_list("Company",fields=["name"]) != [{"name":"ETA Robotics"}]:
            raise RuntimeError("전용 가상 회사가 아닙니다.")
        if new:
            sources = erp.get_list("Purchase Receipt Item", parent="Purchase Receipt", limit=2,
                fields=["parent"], filters=[["batch_no","=","R-2411-07"], ["item_code","=","RD-80"],
                                            ["docstatus","=",1]])
            if len(sources) != 1:
                raise RuntimeError("시연용 RD-80 입고 기준 문서가 한 건인지 확인하세요.")
            seed = erp.get_doc("Purchase Receipt", sources[0]["parent"])
            lines = [line for line in seed["items"] if line["item_code"]=="RD-80" and line.get("batch_no")=="R-2411-07"]
            if len(lines)!=1 or seed["docstatus"]!=1 or seed["company"]!="ETA Robotics":
                raise RuntimeError("기본 시연 입고 전표와 품목을 확인하세요.")
            line = lines[0]
            batch = erp._request("POST","/api/resource/Batch",
                     json=dict(batch_id=lot,item="RD-80",description="녹화 전용 "+report["document"]))["data"]
            if batch["name"]!=lot or batch.get("batch_qty"):
                raise RuntimeError("새 촬영 LOT를 확인하세요.")
            item = dict(item_code="RD-80",qty=5,rate=line["rate"],warehouse=line["warehouse"],
                        uom=line["uom"],use_serial_batch_fields=1,batch_no=lot)
            created = erp._request("POST","/api/resource/Purchase Receipt",json=dict(
                docstatus=0,company=seed["company"],supplier=seed["supplier"],items=[item],
                remarks="ERP Copilot 녹화용 · 제출 금지 · "+report["document"]))["data"]
            data = dict(receipt=created["name"],digest=digest)
        for client in (writer, erp):
            pr = client.get_doc("Purchase Receipt",data["receipt"])
            if (pr["docstatus"]!=0 or pr["items"][0].get("batch_no")!=lot or
                    client.get_doc("Batch",lot)["item"]!="RD-80"):
                raise RuntimeError("녹화용 입고 초안과 LOT를 확인하세요.")
        if new:
            (folder/"last.pdf").write_bytes(raw)
            meta.write_text(json.dumps(data), encoding="utf8")
    return dict(**data, report=report, pdf=raw)
