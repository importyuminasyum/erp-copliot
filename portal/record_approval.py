"""Start a single-document recording on the local Docker showcase only."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import webbrowser

import start_local


def open_result(take, check):
    from workspace.models import InspectionDraft
    from workspace.session import demo_account
    row = InspectionDraft.objects.filter(receipt=take["receipt"], fingerprint=take["digest"],
                                         status="applied").first()
    if not row or not row.erp_name:
        raise SystemExit("등록과 원본 첨부 확인을 마친 뒤 다시 실행하세요.")
    # Use the existing dedicated account via standard ERPNext login. No secrets in arguments or logs.
    uid, password = demo_account("manager")
    data = json.dumps(dict(usr=uid, pwd=password, name=row.erp_name, receipt=row.receipt,
                           document=row.document, lot=row.report["lot"]))
    subprocess.run(["node", "web/record_result.mjs"] + (["--check"] if check else []), input=data.encode("utf-8"), check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="한글 PDF 생성과 추출, Vue 빌드를 ERP 접속 없이 확인")
    group.add_argument("--new", action="store_true", help="촬영용 LOT와 입고 초안 각 1건 생성")
    group.add_argument("--resume", action="store_true", help="마지막 촬영 이어서 열기")
    group.add_argument("--desk", action="store_true", help="ERPNext에서 저장한 품질검사 열기")
    parser.add_argument("--setup", action="store_true", help="의존성 설치 및 Vue 재빌드")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    os.chdir(start_local.ROOT)
    if sys.version_info[:2] != (3, 11):
        raise SystemExit("Python 3.11로 실행하세요.")
    if args.setup or not start_local.PYTHON.exists() or not list(Path("web/dist/assets").glob("Recording-*.js")):
        start_local.prepare()
    if Path(sys.prefix).resolve() != start_local.ENV.resolve():
        return subprocess.call([str(start_local.PYTHON), "-X", "utf8", "record_approval.py",
                                *(a for a in sys.argv[1:] if a != "--setup")])
    os.environ.update(DJANGO_SETTINGS_MODULE="config.recording", PYTHONUTF8="1")
    import django
    django.setup()
    from django.conf import settings
    from django.core.management import call_command
    from app.erp import ERPError
    from app.auth import AuthError
    import httpx
    from rest_framework.exceptions import APIException
    from tools.recording_case import prepare
    from workspace.recording import ADDRESS

    if args.check:
        from django.core.files.base import ContentFile
        from workspace.inspection_source import extract_report
        from tools.recording_case import demo_pdf
        from django.urls import resolve
        if settings.MODE != "recording" or settings.TAKE or settings.STORE.name != "recording":
            raise SystemExit("녹화 모드 분리 실패")
        sample = demo_pdf("QC-FILM-260101-ABCDEF", "R-FILM-260101-ABCDEF", "2026-01-01")
        report, _ = extract_report(ContentFile(sample, name="recording.pdf"))
        if report["verdict"] != "불합격" or not (settings.DIST/"index.html").exists():
            raise SystemExit("성적서 또는 Vue 빌드를 확인하세요.")
        resolve("/api/recording/attachment/")
        print("녹화 화면과 한글 PDF 검사 통과 · ERP 연결 및 데이터 생성 없음")
        return 0
    if not args.desk:
        try:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 18351))
        except OSError:
            raise SystemExit("녹화 서버가 이미 실행 중인지 확인하세요. http://127.0.0.1:18351/")
        if not args.new and not args.resume:
            print("N  새 촬영 · 전용 ERP에 테스트 LOT와 입고 초안을 각 1건 생성합니다.")
            print("R  이어서 촬영 · 이전 문서를 열며 새로 등록하지 않습니다.")
            choice = input("N / R 선택 후 Enter (그 외 종료) > ").strip().lower()
            if choice not in ("n", "r"):
                return 0
            args.new = choice == "n"
        call_command("migrate", interactive=False, verbosity=0)
    try:
        settings.TAKE = prepare(args.new)
    except (ERPError, AuthError, httpx.HTTPError, KeyError, APIException, OSError, ValueError,
            RuntimeError, subprocess.SubprocessError) as exc:
        print("촬영 준비 실패 ·", type(exc).__name__)
        if isinstance(exc, APIException):
            print(exc.detail)
        elif type(exc) is RuntimeError:
            print(str(exc))
        raise SystemExit("Docker Desktop과 scripts\\showcase.bat 실행 상태, 시연 데이터 및 한글 글꼴을 확인하세요.")
    if args.desk:
        return open_result(settings.TAKE, args.no_browser)
    print("입고 초안", settings.TAKE["receipt"], "· 촬영 원본", settings.STORE/"last.pdf", flush=True)
    url = "http://"+ADDRESS+"/"
    print(f"{url}  · 품질 등록자 → 계정 전환 → 품질 승인자  · 종료 Ctrl+C", flush=True)
    if not args.no_browser:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    call_command("runserver", ADDRESS, use_reloader=False)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
