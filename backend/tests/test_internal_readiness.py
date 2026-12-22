"""배포 설정 검사는 앱 기동, 실제 ERP 접속, 운영 파일 생성 없이 검증한다."""
import importlib.util
import json
from pathlib import Path

import pytest

script = Path(__file__).resolve().parents[2] / "scripts/check_internal.py"
spec = importlib.util.spec_from_file_location("check_internal", script)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


@pytest.fixture
def ready(tmp_path, monkeypatch):
    monkeypatch.setattr(check, "ROOT", tmp_path)
    build = tmp_path / "frontend/dist-internal"
    (build / "assets").mkdir(parents=True)
    (build / "index.html").write_text('<script type="module" src="/assets/index-mock.js"></script>')
    (build / "assets/index-mock.js").write_text('"erp-internal-session";"X-Copilot-Environment"')
    config = dict(COPILOT_ENV="production", ERP_URL="https://erp.private.test",
                  COPILOT_PRODUCTION_DIR=str(tmp_path / "private-store"),
                  COPILOT_TEAM_ROLES="private-team", APPROVER_ROLES="private-approver",
                  CORS_ORIGINS="https://app.private.test,https://app2.private.test:8443")
    monkeypatch.setattr(check.os, "environ", config)
    monkeypatch.setattr(check.http.client, "HTTPConnection", lambda *a, **kw: pytest.fail("HTTP 호출 금지"))
    monkeypatch.setattr(check.http.client, "HTTPSConnection", lambda *a, **kw: pytest.fail("HTTPS 호출 금지"))
    return config, build


def test_offline_does_not_create_storage_or_read_demo_file(ready, tmp_path, capsys):
    config, build = ready
    (tmp_path / ".env").write_text("COPILOT_ENV=demo")
    assert check.main([]) == 0
    assert not Path(config["COPILOT_PRODUCTION_DIR"]).exists()
    assert "오프라인" in capsys.readouterr().out
    del config["COPILOT_ENV"]
    assert check.main(["--frontend", str(build)]) == 1
    assert "COPILOT_ENV" in capsys.readouterr().out


@pytest.mark.parametrize("name,value", [
    ("COPILOT_ENV", "demo"), ("ERP_URL", "https://private:secret@domain.test"),
    ("ERP_URL", "https://private.test:90000"), ("COPILOT_PRODUCTION_DIR", "relative/private"),
    ("COPILOT_TEAM_ROLES", " , "), ("COPILOT_TEAM_ROLES", "Guest,private-team"),
    ("APPROVER_ROLES", "All"), ("APPROVER_ROLES", " , "),
    ("CORS_ORIGINS", "*"), ("CORS_ORIGINS", "https://private.test/path"),
    ("CORS_ORIGINS", "https://private.test, https://second.test"),
    ("COPILOT_PDF_DAYS", "0"), ("COPILOT_PDF_DAYS", "secret"),
])
def test_invalid_settings_report_only_field_names(ready, name, value, capsys):
    config, _ = ready
    config[name] = value
    assert check.main([]) == 1
    output = capsys.readouterr().out
    assert name in output and "secret" not in output and "private" not in output


def test_demo_storage_and_published_storage_are_rejected(ready, tmp_path):
    config, build = ready
    demo = tmp_path / "backend/data"
    demo.mkdir(parents=True)
    for path in (demo / "production", build, tmp_path / "frontend/public"):
        assert check.local(dict(config, COPILOT_PRODUCTION_DIR=str(path)), build)[0]
    db = "sqlite:///" + str(demo / "copilot.db")
    assert check.local(dict(config, COPILOT_PRODUCTION_DB=db), build)[0]


@pytest.mark.parametrize("marker", ["erp-showcase-session", "erp-copilot-session", ""])
def test_real_bundle_reference_not_directory_name(ready, marker):
    config, build = ready
    (build / "assets/index-mock.js").write_text(marker + " X-Copilot-Environment")
    (build / "assets/index-unused.js").write_text("erp-internal-session X-Copilot-Environment")
    assert check.local(config, build)[0]


def test_optional_defaults_and_credentials_are_not_exposed(ready, capsys):
    config, _ = ready
    del config["APPROVER_ROLES"], config["CORS_ORIGINS"]
    config.update(ERP_PASSWORD="secret", DATABASE_URL="private-db", COPILOT_PRODUCTION_DB="private-db")
    assert check.main([]) == 0
    output = capsys.readouterr().out
    assert all(key in output for key in ("APPROVER_ROLES", "CORS_ORIGINS", "COPILOT_PRODUCTION_DB"))
    assert "secret" not in output and "private" not in output


def test_optional_check_targets_only_health_and_login_mode(ready, monkeypatch, capsys):
    calls = []
    mode = {"environment": "production", "mode": "erpnext", "roles": ["private-approver"]}
    class Fixture:
        status = 200

        def __init__(self, host, port, timeout):
            assert (host, port, timeout) == ("api.private.test", None, 5)

        def request(self, method, path):
            calls.append((method, path))
            self.path = path

        def getresponse(self):
            return self

        def read(self, size):
            return json.dumps({"status": "ok"} if self.path.endswith("/health") else mode).encode()

        def close(self):
            pass

    monkeypatch.setattr(check.http.client, "HTTPSConnection", Fixture)
    args = ["--api-url", "https://api.private.test/api/"]
    assert check.main(args) == 0
    assert calls == [("GET", "/api/health"), ("GET", "/api/auth/mode")]
    mode["roles"] = ["secret-role"]
    assert check.main(args) == 1
    mode["environment"] = "demo"
    assert check.main(args) == 1
    Fixture.status = 302
    assert check.main(args) == 1
    output = capsys.readouterr().out
    assert "/health" in output and "/auth/mode" in output and "secret" not in output and "private" not in output


def test_invalid_url_arguments_and_connection_errors_do_not_leak(ready, monkeypatch, capsys):
    assert check.main(["--api-url", "https://private.test?token=secret"]) == 1
    with pytest.raises(SystemExit):
        check.main(["--secret-value"])
    def failure(*args):
        raise OSError("private connection detail")
    monkeypatch.setattr(check, "_get", failure)
    assert check.main(["--api-url", "https://private.test"]) == 1
    captured = capsys.readouterr()
    assert all(s not in captured.out + captured.err for s in ("secret", "private"))


@pytest.mark.parametrize("name", ["COPILOT_ERP_READ_ONLY", "COPILOT_SEPARATE_APPROVAL"])
@pytest.mark.parametrize("value", ["", " 1", "0 ", "01", "2", "true", "off", "private-secret"])
def test_invalid_policy_stops_before_network(ready, name, value, capsys):
    config, _ = ready
    config[name] = value
    assert check.main(["--api-url", "https://private.test/api"]) == 1
    output = capsys.readouterr().out
    assert name in output and "private" not in output and "통과" not in output


@pytest.mark.parametrize("name,field,label", [
    ("COPILOT_ERP_READ_ONLY", "erp_read_only", "ERP 조회 전용"),
    ("COPILOT_SEPARATE_APPROVAL", "separate_approval", "승인자 분리"),
])
@pytest.mark.parametrize("local,remote,expected", [
    (None, ..., 0), ("0", ..., 0), ("1", True, 0), ("0", False, 0),
    ("1", ..., 1), ("1", False, 1), (None, True, 1), ("0", True, 1),
    ("1", 1, 1), ("0", 0, 1), ("1", "private-secret", 1), ("0", None, 1),
])
def test_policy_must_match_server(ready, monkeypatch, capsys, name, field, label, local, remote, expected):
    config, _ = ready
    if local is not None:
        config[name] = local
    mode = dict(environment="production", mode="erpnext", roles=["private-approver"])
    if remote is not ...:  # 응답 키 생략과 null은 다르다.
        mode[field] = remote
    monkeypatch.setattr(check, "_get", lambda _, path: mode if path == "/auth/mode" else {"status": "ok"})
    assert check.main(["--api-url", "https://private.test/api"]) == expected
    output = capsys.readouterr().out
    assert label + (" 켜짐" if local == "1" else " 꺼짐") in output
    assert (name in output) == bool(expected)
    assert "private" not in output


def test_docker_policies_are_independent(ready, monkeypatch, capsys):
    config, _ = ready
    config.update(COPILOT_ERP_READ_ONLY="1", COPILOT_SEPARATE_APPROVAL="1")
    mode = dict(environment="production", mode="erpnext", roles=["private-approver"],
                erp_read_only=True, separate_approval=True)
    monkeypatch.setattr(check, "_get", lambda _, path: mode if path == "/auth/mode" else {"status": "ok"})
    args = ["--api-url", "https://private.test/api"]
    assert check.main(args) == 0
    del mode["separate_approval"]
    assert check.main(args) == 1
    out = capsys.readouterr().out
    assert "COPILOT_SEPARATE_APPROVAL" in out and "COPILOT_ERP_READ_ONLY" not in out
    del mode["erp_read_only"]
    assert check.main(args) == 1
    out = capsys.readouterr().out
    assert "COPILOT_SEPARATE_APPROVAL" in out and "COPILOT_ERP_READ_ONLY" in out


def test_showcase_never_passes_as_internal(ready, monkeypatch, capsys):
    config, _ = ready
    config["COPILOT_SHOWCASE"] = "1"
    args = ["--api-url", "https://private.test/api"]
    assert check.main(args) == 1
    assert "COPILOT_SHOWCASE" in capsys.readouterr().out
    config["COPILOT_SHOWCASE"] = "0"
    mode = dict(environment="production", mode="erpnext", roles=["private-approver"], showcase=True)
    monkeypatch.setattr(check, "_get", lambda _, path: mode if path == "/auth/mode" else {"status": "ok"})
    assert check.main(args) == 1
    output = capsys.readouterr().out
    assert "/auth/mode" in output and "COPILOT_SHOWCASE" in output and "private" not in output
