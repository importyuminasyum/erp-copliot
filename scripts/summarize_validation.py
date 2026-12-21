"""검증용 별도 출력 폴더를 읽어 시연 화면에 쓸 요약을 만든다. 기존 평가 파일은 유지한다."""
import argparse
import json
from pathlib import Path
from statistics import median

EVAL = Path(__file__).resolve().parents[1] / "eval"
SETS = {"main":"기본", "holdout":"추가 양식 1", "holdout2":"추가 양식 2", "hard":"어려운 양식"}


EXTRA = {"formats": "신규 양식", "reserve": "추가 재검증"}


def summarize(folder):
    summary = {"groups": [], "issues": []}
    durations, dates, methods = [], [], set()
    sets = SETS | EXTRA if any((folder / name).exists() for name in EXTRA) else SETS
    if (folder / "audit").is_dir():
        sets = SETS | EXTRA | {"audit":"가로형 재검증"}
    for key, title in sets.items():
        answers = json.loads(((EVAL if key == "main" else EVAL / key) / "answers.json").read_text(encoding="utf-8"))
        expected = {a["case"]: a["expected_verdict"] for a in answers}
        group = {"title": title, "total": len(answers)}
        for name, pattern in (("rules", "results_rules.json"), ("llm", "results_llm_*.json")):
            files = list((folder / key).glob(pattern))
            if len(files) != 1:
                raise ValueError(f"{key} {name} 결과 파일이 하나여야 합니다.")
            result = json.loads(files[0].read_text(encoding="utf-8"))
            cases = result["cases"]
            if (result["set"] != key or len(cases) != len(answers)
                    or {c["case"]: c["expected"] for c in cases} != expected):
                raise ValueError(f"{key} 평가 대상이 정답표와 다릅니다.")
            if any(c["used_llm"] != (name == "llm") or c["cached"] for c in cases):
                raise ValueError(f"{key} {name}에 캐시 또는 다른 추출 방식이 섞였습니다.")
            group[name] = sum(c["verdict"] == c["expected"] for c in cases)
            group[name + "_danger"] = sum(c["verdict"] == "합격" and c["expected"] != "합격" for c in cases)
            dates.append(result["at"])
            if name == "llm":
                methods.add(result["method"])
                durations.extend(c["seconds"] for c in cases)
                first_file = EVAL / "p0-p1" / "first" / key / files[0].name
                if first_file.is_file():
                    first = json.loads(first_file.read_text(encoding="utf-8"))
                    rows = first["cases"]
                    if (first["set"] == key and first["method"] == result["method"]
                            and len(rows) == len(answers)
                            and {r["case"]: r["expected"] for r in rows} == expected
                            and all(r["used_llm"] and not r["cached"] for r in rows)):
                        group["initial"] = sum(r["verdict"] == r["expected"] for r in rows)
                group["seconds"] = result["seconds"]
                group["conflicts"] = sum(bool(c["conflicts"]) for c in cases)
                group["aligned"] = sum(bool(c.get("aligned")) for c in cases)
            for c in cases:
                if c["conflicts"] or not all(c["ok"].values()):
                    summary["issues"].append({
                        "case":c["case"], "method":name, "note":c["note"],
                        "expected":c["expected"], "verdict":c["verdict"], "conflicts":c["conflicts"],
                        "incorrect":[k for k, ok in c["ok"].items() if not ok],
                    })
        summary["groups"].append(group)
    if len(methods) != 1:
        raise ValueError("세트마다 다른 모델로 평가했습니다.")
    summary.update(method=methods.pop(), at=max(dates), median=round(median(durations), 1))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="검증할 세트를 모두 평가한 EVAL_OUTPUT_DIR")
    parser.add_argument("--out", type=Path, default=EVAL / "validation.json")
    args = parser.parse_args()
    data = summarize(args.folder)
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{data['method']} · {data['at']} · {args.out}")
    for row in data["groups"]:
        print(row)
