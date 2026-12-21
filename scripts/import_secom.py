"""UCI SECOM 공개 검사 결과를 월별로 집계한다. 사내 ERP나 메일에 연결하지 않는다."""
import io
import json
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

import httpx

URL = "https://archive.ics.uci.edu/static/public/179/secom.zip"
OUT = Path(__file__).resolve().parents[1] / "frontend/src/mock/secom.json"


def aggregate(labels):
    months = {}
    for line in labels.splitlines():
        label, time = line.split(" ", 1)
        if label not in ("-1", "1"):
            raise ValueError("알 수 없는 검사 결과")
        month = datetime.strptime(time.strip('"'), "%d/%m/%Y %H:%M:%S").strftime("%Y-%m")
        months.setdefault(month, Counter())[label] += 1
    return [{"month":m, "pass":v["-1"], "fail":v["1"]} for m,v in sorted(months.items())]


if __name__ == "__main__":
    raw = httpx.get(URL, timeout=40, follow_redirects=True, trust_env=False).raise_for_status()
    with zipfile.ZipFile(io.BytesIO(raw.content)) as z:
        months = aggregate(z.read("secom_labels.data").decode("ascii"))
    if sum(r["pass"] + r["fail"] for r in months) != 1567:
        raise ValueError("공개 자료 건수 변경. 출처를 다시 확인하세요.")
    data = {"source":"McCann, M. & Johnston, A. (2008). SECOM. UCI Machine Learning Repository.",
            "doi":"https://doi.org/10.24432/C54305", "license":"https://creativecommons.org/licenses/by/4.0/",
            "download":URL, "months":months}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(months)
