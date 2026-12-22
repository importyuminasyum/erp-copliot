"""Real Django session, CSRF, Vue and database, with a simulated ERP at the adapter boundary."""
import os
import secrets
import subprocess
from unittest.mock import Mock, patch
from django.conf import settings
from django.test import LiveServerTestCase, override_settings
from workspace.models import ChangeRequest, Activity


@override_settings(MODE="erp", STATIC_URL="/static/", ERP_WRITE=True, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class ApprovalBrowser(LiveServerTestCase):
    def test_review_then_recover(self):
        password = secrets.token_urlsafe()
        erp = Mock()
        lot = dict(name="R-2411-07", item="RD-80", batch_qty=20, disabled=0, modified="1")
        erp.get_doc.side_effect = lambda doctype, number: dict(lot)
        erp.trace_forward.return_value = []
        erp.batch_comments.return_value = []

        def disable(number, disabled):
            lot.update(disabled=1, modified="2")
            return dict(lot)

        erp.set_batch_disabled.side_effect = disable
        def comment(kind, number, text):
            if erp.add_comment.call_count == 1:
                raise TimeoutError
            erp.batch_comments.return_value = [{"name":"comment-1", "content":text}]
            return {"name":"comment-1"}

        erp.add_comment.side_effect = comment
        users = {name:dict(usr=name, name=name, teams=["품질"], can_approve=name=="approver",
                           can_audit=name=="approver") for name in ("author", "approver")}

        def login(uid, pwd):
            self.assertEqual(password, pwd)
            return {"user":users[uid], "token":uid}

        with patch("app.settings.ERP_READ_ONLY", False), patch("app.auth.production_login", login), \
                patch("app.auth.resolve", lambda uid: (erp, users[uid])), \
                patch("app.home.inbox", return_value={"sections":{},"today":"2026-12-10"}):
            subprocess.run(["node", "tests/decisions.mjs"], cwd=settings.BASE_DIR/"web",
                env={**os.environ, "TEST_BASE":self.live_server_url, "TEST_PASSWORD":password},
                check=True, timeout=65)
        self.assertEqual(ChangeRequest.objects.get().status, "applied")
        self.assertEqual(Activity.objects.filter(action="변경 요청 승인").count(), 1)
        self.assertEqual(Activity.objects.filter(action="ERP 재확인 결과").count(), 1)
        erp.set_batch_disabled.assert_called_once_with("R-2411-07", True)
        self.assertEqual(erp.add_comment.call_count, 2)
