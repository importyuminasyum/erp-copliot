"""원문의 열 제목과 같은 항목의 초회·재측정 순서를 보존한다."""
import re
from .measurement import number, measurement, unit, units_in

COLUMNS = {"하한":"low", "상한":"high", "실측":"value", "측정값":"value", "실측값":"value",
           "lsl":"low", "usl":"high", "actual":"value", "measured":"value"}
EMPTY = {"-", "–", "—", "미측정", "N/A"}


def label_columns(text):
    """열 간격을 잃은 PDF에서 열 제목을 각 셀 앞에 반복한다. 실측이 마지막 열이 아니면 상·하한의 뜻도 적는다. 수치를 추가하지 않는다."""
    output, columns = [], []
    for line in text.splitlines():
        cells = line.split()
        labels = [token for token in cells if token.lower() in COLUMNS]
        keys = [COLUMNS[token.lower()] for token in labels]
        if "value" in keys and set(keys) & {"low", "high"} and len(keys) == len(set(keys)):
            columns = labels
        elif columns:
            split = len(cells) - len(columns)
            if split > 0 and all(v in EMPTY or number(v) is not None for v in cells[split:]):
                pairs = list(zip(columns, cells[split:]))
                # 실측이 먼저 오면 뒤쪽의 빈 기준 칸을 모델이 전체 기준 누락으로 읽기도 한다.
                if COLUMNS[columns[-1].lower()] != "value":
                    idx = next(i for i,k in enumerate(columns) if COLUMNS[k.lower()] == "value")
                    actual, value = pairs.pop(idx)
                    parts = [f"{k}: {v} " + ("이상" if COLUMNS[k.lower()] == "low" else "이하")
                             for k,v in pairs if v not in EMPTY]
                    parts.append(f"{actual}: {value}")
                else:
                    parts = [f"{k}: {v}" for k, v in pairs]
                line = " ".join(cells[:split]) + " | " + " | ".join(parts)
            else:
                columns = []
        output.append(line)
    return "\n".join(output)


def table(pages, alias, names, default):
    rows = {}
    for page_no, page in enumerate(pages, 1):
        columns = None
        for raw in page.splitlines():
            line = " ".join(raw.split())
            if not line:
                continue
            if not alias.search(line):
                labels = [COLUMNS[k] for k in line.lower().split() if k in COLUMNS]
                if "value" in labels and {"low", "high"}.intersection(labels):
                    columns, header = labels, line
                else:
                    columns = None
                continue
            if not columns:
                continue
            hit = alias.match(line)
            if not hit:
                continue
            name = names[hit[0].lower()]
            cells = line[hit.end():].split()
            row = {"name":hit[0], "unit":default, "spec":"", "measured":"",
                   "structure":"한계표", "origin":{"page":page_no, "quote":header + "\n" + line}}
            duplicate = name in rows
            rows[name] = row
            if (duplicate or len(columns) != len(cells) or len(set(columns)) != len(columns)
                    or any(number(x) is None and x not in EMPTY for x in cells)):
                row["review"] = "열과 수치의 대응을 확인하세요."
                continue
            values = dict(zip(columns, ("" if x in EMPTY else x for x in cells)))
            lo, hi = values.get("low"), values.get("high")
            if (not lo and not hi) or (lo and hi and number(lo) > number(hi)):
                row["review"] = "상한과 하한을 확인하세요."
                continue
            row.update(measured=values["value"], spec=" ".join(filter(None, (
                f"{lo} 이상" if lo else "", f"{hi} 이하" if hi else ""))))
            if not row["measured"]:
                row["review"] = "측정값을 확인하세요."
    return rows


def retests(pages, alias, names, get_numbers, default):
    rows = {}
    for page_no, page in enumerate(pages, 1):
        prior = {}
        for raw in page.splitlines():
            line = raw.strip()
            for match in alias.finditer(line):
                key = names[match[0].lower()]
                if not re.search(r"재측정|재검\s*결과", line):
                    prior[key] = line if key not in prior else None
                    continue
                first = prior.get(key)
                latest = {"name":match[0], "unit":default, "spec":"", "measured":"", "structure":"재측정",
                          "origin":{"page":page_no, "quote": (first + "\n" if first else "") + line}}
                if not first:
                    continue
                duplicate = key in rows
                rows[key] = latest
                old = get_numbers(first, default)
                following = alias.search(line, match.end())
                new = get_numbers(line[match.start():following.start() if following else None], default)
                specs = [n for n in old if n["op"]]
                before = [n for n in old if not n["op"]]
                after = [n for n in new if not n["op"]]
                if (duplicate or len(specs) != 1 or len(before) != 1 or len(after) != 1
                        or any(n["op"] for n in new) or any(number(n["value"]) is None for n in old + new)
                        or len({n["unit"] for n in old + new if n["unit"]}) > 1
                        or re.search(r"예정|취소|필요|미측정|불가|계획|다른 기준", line)):
                    latest["review"] = "재측정 대상과 적용 기준을 확인하세요."
                    continue
                spec = specs[0]
                latest.update(initial=before[0]["value"], measured=after[0]["value"],
                              spec=f"{spec['value']} {spec['op']}", unit=after[0]["unit"], spec_unit=spec["unit"])
                # 최종 표시 없이 좋아진 재측정으로 기존 불합격을 뒤집지 않는다.
                if "최종" not in line:
                    prior_value = number(before[0]["value"])
                    current_value = number(after[0]["value"])
                    stricter = (current_value >= prior_value if spec["op"] in ("이하", "미만")
                                else current_value <= prior_value if spec["op"] in ("이상", "초과") else False)
                    if not stricter:
                        latest["review"] = "재측정값의 최종 적용 여부를 확인하세요."
    return rows


def bind_model(model, rules, norm, spec_parser):
    """모델이 실제로 읽은 숫자만 사용한다. 수치/단위/방향 충돌은 덮어쓰지 않는다."""
    rows = list(model["measurements"])
    aligned, unresolved = [], []
    for source in rules["measurements"]:
        if not source.get("structure") or source.get("review"):
            continue
        label = norm(source["name"])
        def same_field(row):
            name = row["name"].strip()
            if source["structure"] == "재측정":
                period = r"(?:(?:[가-힣 ]{1,30} 후|최종)\s+)*(?:최초|초회|1\s*차|최종|재측정|재검)(?:\s*측정)?"
                name = re.sub(rf"^(?:{period})\s+", "", name)
                name = re.sub(rf"\s*[(（]{period}[)）]$", "", name)
            return norm(name) == label
        candidates = [r for r in rows if same_field(r)]
        target = number(source["measured"])
        matches = [r for r in candidates if number(measurement(r["measured"])) == target]
        expected = [number(s) for s in source["spec"].split()[::2]]

        def consistent():
            if len(matches) != 1 or not expected or any(v is None for v in expected):
                return False
            if source["structure"] == "한계표":
                if len(candidates) != 1:
                    return False
            else:
                if len(candidates) not in (1, 2):
                    return False
                if len(candidates) == 2 and (number(measurement(candidates[0]["measured"])) != number(source["initial"])
                                             or matches[0] is not candidates[-1]):
                    return False
            seen_spec = False
            for r in candidates:
                spec = r["spec"].strip()
                units = units_in(spec) | units_in(r["measured"])
                if r.get("unit"):
                    units.add(unit(r["unit"]))
                if units and units != {unit(source["unit"])}:
                    return False
                if not spec:
                    continue
                seen_spec = True
                band = re.fullmatch(r"([+-]?\d+(?:[.,]\d+)?)\s*이상\s*[,·]?\s*([+-]?\d+(?:[.,]\d+)?)\s*이하", spec)
                if band:
                    if [number(band[1]), number(band[2])] != expected:
                        return False
                    continue
                if source["structure"] == "한계표":
                    prefix = re.fullmatch(r"(?:[-–—]\s+)?(이하|이상|미만|초과)\s*([+-]?\d+(?:[.,]\d+)?)(?:\s+[-–—])?", spec)
                    if prefix:
                        if (prefix[1], number(prefix[2])) != spec_parser(source["spec"]):
                            return False
                        continue
                explicit = spec_parser(spec)
                if explicit:
                    if explicit != spec_parser(source["spec"]):
                        return False
                    continue
                if source["structure"] != "한계표":
                    return False
                # '하한 상한'의 비어 있는 칸은 대시로 인쇄된다. 부호가 붙은 음수는 그대로 비교한다.
                parts = re.split(r"\s+|[~∼～]", spec)
                values = [number(v) for v in parts if v and v not in EMPTY]
                if values != expected:
                    return False
            return seen_spec

        if not consistent():
            unresolved.append(label + " 원문 구조와 모델 추출값 확인 필요")
            continue
        matched = {**source, "measured":measurement(matches[0]["measured"]), "model_rows":candidates}
        index = rows.index(candidates[0])
        rows = [r for r in rows if r not in candidates]
        rows.insert(index, matched)
        aligned.append(label + " " + source["structure"])
    return {**model, "measurements":rows, "aligned":aligned, "unresolved":unresolved}
