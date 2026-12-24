"""Recompute the five task medians from the published browser observations."""
import csv
from collections import defaultdict
from pathlib import Path
from statistics import median

def summarize(path):
    groups = defaultdict(dict)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = (row["조건"], row["업무"], row["도구"])
            run = int(row["회차"])
            if run in groups[key] or int(row["시간(ms)"]) <= 0:
                raise ValueError(f"Invalid observation: {key}, {run}")
            groups[key][run] = int(row["시간(ms)"])
    tasks = sorted({task for _, task, _ in groups})
    if len(tasks) != 5 or len(groups) != 20:
        raise ValueError("Expected 5 tasks, 2 tools and 2 conditions")
    for mode, n in (("입력 간격 적용", 3), ("일괄 입력", 5)):
        totals = [0, 0]
        for task in tasks:
            values = []
            for i, tool in enumerate(("ERPNext", "ERP Copilot")):
                runs = groups[mode, task, tool]
                if set(runs) != set(range(1, n+1)):
                    raise ValueError(f"Incomplete observations: {mode}, {task}, {tool}")
                values.append(median(runs.values()))
                totals[i] += values[i]
            print(mode, task, *values)
        print(mode, "업무별 중앙값 합계(ms)", *totals, f"{(1-totals[1]/totals[0])*100:.1f}% 단축")

if __name__ == "__main__":
    summarize(Path(__file__).with_name("browser-times.csv"))
