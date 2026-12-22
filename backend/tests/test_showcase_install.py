"""설치 도우미의 파일 검사는 임시 ZIP 사본에서, 모든 외부 명령은 모의 응답으로 검증한다."""
import importlib.util
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/showcase_setup.py"
PRIVATE = "private-demo-value"


class Tools:
    def __init__(self, script):
        self.script = script
        self.calls = []
        self.host = "unix:///var/run/docker.sock"
        self.node = "v24.3.0"
        self.fail = None
        self.versions = {"fastapi": "1", "psycopg": "2", "psycopg_binary": "2", "requests": "3"}

    def python(self):
        path = self.script.ROOT / "backend/.venv" / ("Scripts/python.exe" if self.script.WINDOWS else "bin/python")
        path.parent.mkdir(parents=True)
        path.touch()

    def packages(self):
        for name in ("react", "@test/vite"):
            path = self.script.ROOT / "frontend/node_modules" / name
            path.mkdir(parents=True)
            (path / "package.json").write_text('{"version": "1"}')

    def run(self, args, **options):
        self.calls.append(args)
        assert options["stdin"] == options["stderr"] == subprocess.DEVNULL
        assert "DOCKER_HOST" not in options["env"] and "ERP_KEY" not in options["env"]
        assert options["cwd"] == (self.script.ROOT / "frontend" if "ci" in args else self.script.ROOT)
        if self.fail in args:
            return SimpleNamespace(returncode=1, stdout=PRIVATE)
        if self.fail == "timeout":
            raise subprocess.TimeoutExpired(PRIVATE, 1)
        if args[1] == "context":
            output = self.host
        elif args[1] == "info":
            output = "linux"
        elif args[1] == "compose":
            assert args[2:] == ("version", "--short")
            output = "v2.35.0"
        elif args[1] == "--version":
            output = self.node if args[0] == "node" else "11.2.0"
        elif "venv" in args:
            assert not Path(args[-1]).exists()
            self.python()
            output = None
        elif "install" in args:
            assert args[-5:] == ("install", "-r", "backend/requirements.txt", "-r", "erp/requirements.txt")
            assert Path(args[0]).is_file()
            output = None
        elif "ci" in args:
            assert not (options["cwd"] / "node_modules").exists()
            assert args[1:] == ("ci", "--no-fund", "--no-audit")
            self.packages()
            output = None
        elif "list" in args:
            output = json.dumps([{"name": k, "version": v} for k, v in self.versions.items()])
        elif "-c" in args or "check" in args:
            output = ""
        else:
            pytest.fail("예상하지 않은 외부 명령입니다.")
        return SimpleNamespace(returncode=0, stdout=output)

    def writes(self):
        return [key for args in self.calls for key in ("venv", "install", "ci") if key in args]


@pytest.fixture
def setup(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("showcase_setup", SCRIPT)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    script.ROOT = tmp_path / "한글 경로"
    script.WINDOWS = False
    script.sys = SimpleNamespace(executable="python3.12", version_info=(3, 12, 5))
    script.shutil = SimpleNamespace(which=lambda tool: tool)
    monkeypatch.setenv("ERP_KEY", PRIVATE)
    monkeypatch.setenv("DOCKER_HOST", "tcp://" + PRIVATE)
    tools = Tools(script)
    script.subprocess = SimpleNamespace(run=tools.run, TimeoutExpired=subprocess.TimeoutExpired,
                                        PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL)
    for file, text in zip(script.REQUIREMENTS, ("fastapi==1\npsycopg[binary]==2\n# optional\n", "requests==3")):
        path = script.ROOT / file
        path.parent.mkdir(parents=True)
        path.write_text(text)
    front = script.ROOT / "frontend"
    front.mkdir()
    manifest = {"dependencies": {"react": "^1"}, "devDependencies": {"@test/vite": "1"}}
    (front / "package.json").write_text(json.dumps(manifest))
    (front / "package-lock.json").write_text(json.dumps({"packages": {
        "": manifest, "node_modules/react": {"version": "1"}, "node_modules/@test/vite": {"version": "1"},
    }}))
    return script, tools


def test_default_and_unknown_arguments_cannot_install(setup, capsys):
    script, tools = setup
    assert script.main([]) == 1
    assert script.main(["--inst"]) == 2
    assert script.main(["--install", PRIVATE]) == 2
    assert script.main(["--help"]) == 0
    assert not tools.writes()
    assert not (script.ROOT / "backend/.venv").exists()
    assert not (script.ROOT / "frontend/node_modules").exists()
    assert PRIVATE not in capsys.readouterr().out


@pytest.mark.parametrize("windows", [False, True])
def test_explicit_install_once_then_check_only(setup, windows):
    script, tools = setup
    script.WINDOWS = windows
    if windows:
        tools.host = "npipe:////./pipe/dockerDesktopLinuxEngine"
    assert script.main(["--install"]) == 0
    assert tools.writes() == ["venv", "install", "ci"]
    assert next(c[0] for c in tools.calls if "ci" in c) == ("npm.cmd" if windows else "npm")
    python = script.ROOT / "backend/.venv" / ("Scripts/python.exe" if windows else "bin/python")
    assert next(c[0] for c in tools.calls if "install" in c) == str(python)
    tools.calls.clear()
    assert script.main(["--install"]) == 0
    assert script.main([]) == 0
    assert not tools.writes()


@pytest.mark.parametrize("existing", ["backend", "frontend"])
def test_installs_only_missing_component(setup, existing):
    script, tools = setup
    if existing == "backend":
        tools.python()
    else:
        tools.packages()
    assert script.main(["--install"]) == 0
    assert tools.writes() == (["ci"] if existing == "backend" else ["venv", "install"])


def test_never_replace_partial_folders(setup):
    script, tools = setup
    for directory in ("backend/.venv", "frontend/node_modules"):
        target = script.ROOT / directory
        target.mkdir()
        (target / "keep").write_text("preserve")
    assert script.main(["--install"]) == 1
    assert not tools.writes()
    assert [p.read_text() for p in script.ROOT.rglob("keep")] == ["preserve", "preserve"]


@pytest.mark.parametrize("problem", ["direct", "binary", "version", "check", "frontend", "-c"])
def test_existing_dependencies_checked_without_reinstall(setup, problem):
    script, tools = setup
    tools.python()
    tools.packages()
    if problem == "direct":
        del tools.versions["requests"]
    elif problem == "binary":
        del tools.versions["psycopg_binary"]
    elif problem == "version":
        tools.versions["fastapi"] = "0"
    elif problem == "frontend":
        (script.ROOT / "frontend/node_modules/@test/vite/package.json").write_text('{"version":"0"}')
    else:
        tools.fail = problem
    assert script.main(["--install"]) == 1
    assert not tools.writes()


def test_mismatch_identifies_safe_names_and_versions_only(setup, capsys):
    script, tools = setup
    tools.python()
    tools.packages()
    tools.versions.update(requests="2.34.2", fastapi=PRIVATE)
    del tools.versions["psycopg_binary"]
    (script.ROOT / "erp/requirements.txt").write_text("requests==2.32.3\ninvalid@" + PRIVATE + "==2")
    assert script.main(["--install"]) == 1
    text = capsys.readouterr().out
    assert "requests 설치 2.34.2 / 필요 2.32.3" in text
    assert "psycopg-binary 누락 / 필요 2" in text
    assert "fastapi 설치 버전 불일치" in text and PRIVATE not in text
    assert not tools.writes()


def test_unsupported_python_node_and_recommended_version(setup, capsys):
    script, tools = setup
    script.sys.version_info = (3, 11)
    tools.node = "v22.12.0"
    assert script.main(["--install"]) == 1
    assert not tools.writes()
    script.sys.version_info = (3, 12)
    tools.node = "v22.13.0"
    assert script.main(["--install"]) == 0
    assert "권장" in capsys.readouterr().out


def test_remote_context_is_never_contacted(setup, capsys):
    script, tools = setup
    tools.host = "ssh://" + PRIVATE
    tools.python()
    tools.packages()
    assert script.main([]) == 1
    assert not any("info" in args or "compose" in args for args in tools.calls)
    assert PRIVATE not in capsys.readouterr().out


@pytest.mark.parametrize("failure", ["info", "compose", "timeout", "venv", "install", "ci"])
def test_failure_does_not_echo_tools_or_environment(setup, capsys, failure):
    script, tools = setup
    tools.fail = failure
    assert script.main(["--install"]) == 1
    out = capsys.readouterr()
    assert "확인 필요" in out.out and PRIVATE not in out.out + out.err
    if failure == "venv":
        assert "install" not in tools.writes()
