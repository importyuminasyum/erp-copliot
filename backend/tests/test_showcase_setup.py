"""시연 시작 절차를 격리한 임시 홈과 메모리 문서로 검증한다. 실제 프로세스·통신은 사용하지 않는다."""
from collections import defaultdict
from contextlib import nullcontext
import importlib.util
import itertools
import json
import os
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = ROOT / "backend/app/settings.py"
CONFIG = {"db": "fake-db-value", "admin": "fake-admin-value"}


@pytest.fixture
def fake_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(os, "environ", {"HOME": str(home), "USERPROFILE": str(home)})
    return home


@pytest.fixture
def script(fake_home, tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("local_showcase", ROOT / "scripts/showcase.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    spec.loader.exec_module(module)
    module.ROOT = tmp_path / "project"
    module.FRONT = module.ROOT / "frontend"
    module.COMPOSE = module.ROOT / "deploy/showcase/compose.yaml"

    def blocked(*args, **kwargs):
        pytest.fail("시연 준비 테스트에서 실제 외부 기능을 호출했습니다.")

    counter = itertools.count()
    module.secrets = SimpleNamespace(token_urlsafe=lambda size: f"fake-account-{next(counter)}")
    module.subprocess = SimpleNamespace(run=blocked, Popen=blocked)
    module.socket = SimpleNamespace(socket=blocked)
    module.open_page = blocked
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setitem(sys.modules, "requests", SimpleNamespace(Session=blocked, RequestException=OSError))
    return module


class Documents:
    def __init__(self):
        self.rows = defaultdict(list)
        self.fail_once = None
        self.calls = []
        self.rows["Company"] = [{"name": "ETA Robotics"}]
        self.rows["Batch"] = [dict(name=n, item="RD-80") for n in ("R-2411-07", "R-2412-03")]
        for kind in ("Purchase Order", "Purchase Receipt", "Work Order", "Delivery Note", "Quality Inspection"):
            self.rows[kind].append(dict(
                name=kind + "-1", docstatus=1, company="ETA Robotics", production_item="JM-3",
                customer="한강정밀기계(가상)", supplier="가상 공급사", item_code="RD-80",
                items=[dict(item_code="RD-80", rate=1, warehouse="가상 창고", uom="Nos")],
            ))

    def __call__(self, actor, kind, *, name="", create=None, **filters):
        rows = self.rows[kind]
        if create is not None:
            if self.fail_once == kind:
                self.fail_once = None
                raise RuntimeError("준비 중단")
            number = create.get("email") or create.get("role_name") or f"{kind}-{len(rows)+1}"
            row = dict(create, name=number, owner=actor, docstatus=0)
            rows.append(row)
            self.calls.append((actor, kind))
            return row
        if name:
            return next(r for r in rows if r["name"] == name)
        return [{"name": r["name"]} for r in rows if all(r.get(k) == v for k, v in filters.items())]


@pytest.fixture
def prepared(script, monkeypatch):
    docs = Documents()
    script.erp = docs
    script.start_erp = lambda config: None
    script.session = lambda uid, password: nullcontext(uid)
    script.seed_calls = []

    class Probe:
        def get(self, url, **kwargs):
            assert not self.trust_env and not kwargs["allow_redirects"]
            assert url == script.ERP_URL + "/api/method/ping"
            return SimpleNamespace(status_code=200)

    def seed(cmd, *, env, **kwargs):
        assert cmd[:2] == [sys.executable, str(script.ROOT / "erp/seed/seed_erpnext.py")]
        assert env["ERP_URL"] == "http://127.0.0.1:18348" and env["PYTHON_DOTENV_DISABLED"] == "1"
        assert env["ERP_USER"] == "Administrator" and env["ERP_PASSWORD"] == CONFIG["admin"]
        assert "DATABASE_URL" not in env and "COPILOT_PRODUCTION_DB" not in env
        script.seed_calls.append(cmd[2:])
        return SimpleNamespace(returncode=0, stdout="")

    script.subprocess.run = seed
    monkeypatch.setitem(sys.modules, "setup_site", SimpleNamespace(setup_wizard=lambda password: None))
    monkeypatch.setattr(sys.modules["requests"], "Session", lambda: nullcontext(Probe()))
    os.environ.update(ERP_URL="https://company.invalid", DATABASE_URL="unrelated", COPILOT_PRODUCTION_DB="unrelated")
    return script, script.local_state(), docs


def test_prepare_twice_keeps_generated_accounts_assignments_and_drafts(prepared, capsys):
    script, state, docs = prepared
    script.prepare(state, CONFIG)
    assert (state / "sample-ready").is_file() and (state / "work-ready").is_file()
    credentials = state / "credentials-showcase.json"
    saved = json.loads(credentials.read_text(encoding="utf8"))
    assert len(saved) == len(set(saved.values())) == 7
    assert len(docs.rows["Role"]) == 5 and len(docs.rows["User"]) == 7
    for key, (team, *roles) in script.ACCOUNTS.items():
        person = docs("Administrator", "User", name=script.employee(key))
        assert person["enabled"] and not person["send_welcome_email"] and person["new_password"] == saved[key]
        assert {r["role"] for r in person["roles"]} == {"시연 " + team, *roles}
    assignments = docs.rows["ToDo"]
    assert len(assignments) == 8 and all(t["assigned_by"] == t["owner"] for t in assignments)
    assert {t["allocated_to"] for t in assignments} == {script.employee(key) for key in saved}
    assert all(t["status"] == "Open" for t in assignments)
    assert len([t for t in assignments if t["priority"] == "High"]) == 3
    draft = docs.rows["Quality Inspection"][-1]
    assert draft["docstatus"] == 0 and draft["reference_name"] == docs.rows["Purchase Receipt"][-1]["name"]
    original_calls = docs.calls.copy()
    assignments[0]["status"] = "Closed"
    script.prepare(state, CONFIG)
    assert docs.calls == original_calls and assignments[0]["status"] == "Closed"
    assert json.loads(credentials.read_text(encoding="utf8")) == saved
    assert script.seed_calls == [[], ["--history"], ["--docs"], ["--full"]]
    assert "fake-" not in capsys.readouterr().out


def test_partial_setup_reuses_existing_assignments_including_closed_ones(prepared):
    script, state, docs = prepared
    docs.fail_once = "Delivery Note"
    with pytest.raises(RuntimeError, match="준비 중단"):
        script.prepare(state, CONFIG)
    assert not (state / "work-ready").exists() and (state / "sample-ready").exists()
    docs.rows["ToDo"][0]["status"] = "Closed"
    script.prepare(state, CONFIG)
    assert len(docs.rows["ToDo"]) == 8 and docs.rows["ToDo"][0]["status"] == "Closed"
    for kind in ("Purchase Order", "Work Order", "Purchase Receipt", "Quality Inspection", "Delivery Note"):
        assert len([r for r in docs.rows[kind] if r["docstatus"] == 0]) == 1
    assert len(script.seed_calls) == 4 and (state / "work-ready").is_file()


@pytest.mark.parametrize("change", [{"enabled": 0}, {"roles": []}])
def test_existing_accounts_are_revalidated_without_recreation(prepared, change):
    script, state, docs = prepared
    script.prepare(state, CONFIG)
    docs.rows["User"][0].update(change)
    calls = docs.calls.copy()
    with pytest.raises(RuntimeError, match="계정"):
        script.prepare(state, CONFIG)
    assert docs.calls == calls


def test_unexpected_company_prevents_account_and_task_creation(prepared):
    script, state, docs = prepared
    (state / "sample-ready").touch()
    docs.rows["Company"].append({"name": "다른 가상 회사"})
    with pytest.raises(RuntimeError, match="가상 회사"):
        script.prepare(state, CONFIG)
    assert not docs.calls and not (state / "work-ready").exists()


@pytest.mark.parametrize("returncode,output", [(1, ""), (0, "ERROR document")])
def test_failed_seed_does_not_mark_setup_ready_or_create_accounts(prepared, returncode, output):
    script, state, docs = prepared
    script.subprocess.run = lambda *a, **k: SimpleNamespace(returncode=returncode, stdout=output)
    with pytest.raises(RuntimeError, match="가상"):
        script.prepare(state, CONFIG)
    assert not docs.calls
    assert not (state / "sample-ready").exists() and not (state / "work-ready").exists()


def test_missing_account_in_saved_file_is_not_replaced_silently(prepared):
    script, state, docs = prepared
    path = state / "credentials-showcase.json"
    script.materialize(path, ["design"])
    saved = path.read_bytes()
    with pytest.raises(RuntimeError, match="계정 파일"):
        script.prepare(state, CONFIG)
    assert not docs.calls and path.read_bytes() == saved


def test_environment_and_compose_never_use_host_company_configuration(script):
    keys = ("ERP_URL", "ERP_USER", "ERP_PASSWORD", "COMPOSE_FILE", "COPILOT_ERP_READ_ONLY", "COPILOT_ENV",
            "VITE_API_URL", "AUTH_MODE", "LLM_BASE_URL", "DATABASE_URL", "APPROVER_ROLES", "CORS_ORIGINS",
            "SHOWCASE_ADMIN", "PYTHONPATH", "DOCLING", "http_proxy", "HTTPS_PROXY", "ALL_PROXY",
            "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY")
    os.environ.update({k: "unrelated" for k in keys})
    os.environ["PATH"] = "test-path"
    env = script.environment()
    assert not set(keys).intersection(env) and env["PATH"] == "test-path"
    calls = []

    def capture(command, **kwargs):
        calls.append((command, kwargs["env"]))
        return SimpleNamespace(stdout="127.0.0.1:18348", returncode=0)

    script.subprocess.run = capture
    script.start_erp(CONFIG)
    assert len(calls) == 4
    for cmd, environment in calls:
        assert cmd[:6] == ["docker", "compose", "--project-name", "erp-copilot-showcase", "--env-file", os.devnull]
        assert "unrelated" not in environment.values()
        assert environment["SHOWCASE_DB"] == CONFIG["db"]
        assert ("SHOWCASE_ADMIN" in environment) == ("exec" in cmd)
        assert all(value not in " ".join(cmd) for value in CONFIG.values())


@pytest.mark.parametrize("url", ["tcp://remote.invalid:2375", "ssh://remote.invalid", ""])
def test_nonlocal_docker_context_never_reaches_setup(script, url):
    script.subprocess.run = lambda *a, **k: SimpleNamespace(returncode=0, stdout=url)
    with pytest.raises(RuntimeError, match="로컬"):
        script.local_docker()


@pytest.mark.parametrize("rules_only,installed", [(True, True), (False, True), (False, False)])
def test_serve_uses_isolated_backend_and_frontend_environments(script, rules_only, installed, monkeypatch):
    state = script.local_state()
    os.environ.update(ERP_URL="https://company.invalid", DATABASE_URL="unrelated", COPILOT_ERP_READ_ONLY="1")
    children = []

    def launch(cmd, **kwargs):
        children.append((cmd, kwargs["env"]))
        return SimpleNamespace(poll=lambda: 1)

    class Probe:
        def get(self, url, **kwargs):
            assert not rules_only
            assert not self.trust_env and not kwargs["allow_redirects"]
            assert url == "http://127.0.0.1:11434/api/tags"
            model = "qwen3.5:4b" if installed else "other"
            return SimpleNamespace(status_code=200, json=lambda: {"models": [{"name": model}]})

    monkeypatch.setattr(sys.modules["requests"], "Session", lambda: nullcontext(Probe()))
    script.subprocess.Popen = launch
    script.wait_ready = lambda *a, **k: None
    with pytest.raises(RuntimeError, match="종료"):
        script.serve(state, rules_only=rules_only)
    (_, api), (_, web) = children
    assert api["COPILOT_ENV"] == "production" and api["COPILOT_SHOWCASE"] == "1"
    assert api["ERP_URL"] == script.ERP_URL and api["CORS_ORIGINS"] == script.WEB_URL
    assert api["COPILOT_PRODUCTION_DIR"] == str(state / "internal")
    if installed and not rules_only:
        assert api["LLM_MODE"] == "auto" and api["LLM_MODEL"] == "qwen3.5:4b"
        assert api["LLM_BASE_URL"] == "http://127.0.0.1:11434/v1"
    else:
        assert api["LLM_MODE"] == "off" and "LLM_BASE_URL" not in api
    assert set(api["COPILOT_TEAM_ROLES"].split(",")) == set(script.TEAMS)
    assert "ERP_URL" not in web
    assert all("DATABASE_URL" not in env and "COPILOT_ERP_READ_ONLY" not in env for env in (api, web))


def test_open_existing_showcase_does_not_prepare_or_restart(script, monkeypatch, fake_home):
    opened = []
    monkeypatch.setattr(os, "umask", lambda mode: 0)
    script.already_running = lambda: True
    script.open_page = lambda: opened.append(True)
    script.run("run", auto_open=True)
    assert opened == [True] and not (fake_home / ".erp-copilot-showcase").exists()


@pytest.fixture
def showcase_env(fake_home):
    internal = fake_home / ".erp-copilot-showcase" / "internal"
    os.environ.update(COPILOT_ENV="production", COPILOT_SHOWCASE="1", ERP_URL="http://127.0.0.1:18348",
                      COPILOT_PRODUCTION_DIR=str(internal), COPILOT_TEAM_ROLES="가상 부서")
    return internal


def test_settings_only_create_the_isolated_data_directory(showcase_env):
    os.environ.update(COPILOT_DATA_DIR="ignored", DATABASE_URL="ignored")
    config = runpy.run_path(str(SETTINGS))
    assert config["SHOWCASE"] and config["PRODUCTION"] and not config["ERP_READ_ONLY"]
    assert showcase_env.is_dir() and os.environ["COPILOT_DATA_DIR"] == str(showcase_env)
    assert os.environ["DATABASE_URL"] == ""


@pytest.mark.parametrize("key,value", [
    ("COPILOT_ENV", "demo"), ("ERP_URL", "https://company.invalid"),
    ("ERP_URL", "http://127.0.0.1:8080"), ("COPILOT_PRODUCTION_DB", "unrelated"),
    ("COPILOT_PRODUCTION_DIR", "relative"),
])
def test_showcase_settings_refuse_mixed_configuration_before_creating_data(showcase_env, key, value):
    os.environ[key] = value
    with pytest.raises(RuntimeError, match="시연"):
        runpy.run_path(str(SETTINGS))
    assert not showcase_env.exists()


@pytest.mark.skipif(os.name == "nt", reason="Windows 링크 생성 권한은 별도 확인")
@pytest.mark.parametrize("part", ["state", "internal"])
def test_showcase_data_is_not_redirected_by_links(showcase_env, part):
    target = showcase_env.parents[1] / "test-target"
    target.mkdir()
    link = showcase_env.parent if part == "state" else showcase_env
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(target, target_is_directory=True)
    os.environ["COPILOT_PRODUCTION_DIR"] = str(showcase_env.resolve())
    with pytest.raises(RuntimeError, match="시연"):
        runpy.run_path(str(SETTINGS))
    assert not list(target.iterdir())


@pytest.mark.parametrize("value", ["", "true", "false", "yes", "01", " 1", "2", "-1"])
def test_read_only_flag_is_strict(fake_home, value):
    os.environ.update(COPILOT_ERP_READ_ONLY=value, COPILOT_ENV="production")
    with pytest.raises(RuntimeError, match="COPILOT_ERP_READ_ONLY"):
        runpy.run_path(str(SETTINGS))


def test_read_only_is_opt_in_and_production_only(fake_home):
    assert not runpy.run_path(str(SETTINGS))["ERP_READ_ONLY"]
    os.environ["COPILOT_ERP_READ_ONLY"] = "1"
    with pytest.raises(RuntimeError, match="COPILOT_ERP_READ_ONLY"):
        runpy.run_path(str(SETTINGS))
    os.environ.update(COPILOT_ENV="production", ERP_URL="https://erp.invalid", COPILOT_TEAM_ROLES="시험",
                      COPILOT_PRODUCTION_DIR=str(fake_home / "pilot"))
    assert runpy.run_path(str(SETTINGS))["ERP_READ_ONLY"] is True
    os.environ["COPILOT_ERP_READ_ONLY"] = "0"
    assert runpy.run_path(str(SETTINGS))["ERP_READ_ONLY"] is False
