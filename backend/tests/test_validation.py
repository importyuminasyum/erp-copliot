"""공개 시연에는 캐시·대체 추론 없이 완주한 평가 세트의 요약만 게시한다."""
import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main

spec = importlib.util.spec_from_file_location("validation", Path(__file__).resolve().parents[2] / "scripts/summarize_validation.py")
validation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validation)


@pytest.fixture
def report(tmp_path, monkeypatch):
    monkeypatch.setattr(validation, "EVAL", tmp_path)
    monkeypatch.setattr(main, "EVAL_DIR", tmp_path)
    for key in validation.SETS:
        folder = tmp_path / key
        folder.mkdir()
        entry = {"case":key, "expected_verdict":"불합격"}
        target = (tmp_path if key == "main" else folder) / "answers.json"
        target.write_text(json.dumps([entry]))
        for name in ("rules", "llm_test"):
            model = name != "rules"
            row = {"case":key, "expected":"불합격", "verdict":"불합격", "used_llm":model, "cached":False,
                   "conflicts":["기준 다름"] if key == "hard" and model else [], "ok":{"verdict":True},
                   "note":"인용", "seconds":3.5}
            data = {"set":key, "at":"2026-12-20", "method":name, "seconds":4.0, "cases":[row]}
            (folder / f"results_{name}.json").write_text(json.dumps(data))
    return tmp_path


def test_verified_snapshot_distinguishes_review_from_wrong_answer(report):
    client = TestClient(main.app)
    assert client.get("/eval/validation").json() is None
    s = validation.summarize(report)
    assert s["median"] == 3.5 and len(s["issues"]) == 1
    assert s["groups"][-1]["llm"] == 1 and s["groups"][-1]["conflicts"] == 1
    (report / "validation.json").write_text(json.dumps(s))
    assert client.get("/eval/validation").json() == s


@pytest.mark.parametrize("change", [{"used_llm":False}, {"cached":True}, {"case":"UNKNOWN"}, {"expected":"합격"}])
def test_no_substituted_or_misaligned_runs(report, change):
    path = report / "main/results_llm_test.json"
    raw = json.loads(path.read_text())
    raw["cases"][0].update(change)
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError):
        validation.summarize(report)


def test_extra_sets_must_be_complete_before_publishing(report):
    (report/"audit").mkdir()
    with pytest.raises((FileNotFoundError,ValueError)):
        validation.summarize(report)


def test_initial_scores_are_not_inferred_from_latest_run(report):
    directory = report / "p0-p1" / "first" / "main"
    directory.mkdir(parents=True)
    source = report / "main/results_llm_test.json"
    data = json.loads(source.read_text())
    data["cases"][0]["verdict"] = "확인 필요"
    archive = directory / source.name
    archive.write_text(json.dumps(data))
    main_group = validation.summarize(report)["groups"][0]
    assert main_group["initial"] == 0 and main_group["llm"] == 1
    data["cases"][0]["cached"] = True
    archive.write_text(json.dumps(data))
    assert "initial" not in validation.summarize(report)["groups"][0]
