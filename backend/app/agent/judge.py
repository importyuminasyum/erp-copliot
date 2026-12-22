"""판정은 LLM이 아니라 코드가 한다: 측정값과 기준을 숫자로 비교."""
import re

from .measurement import TOKEN, UNITS, interval, measurement, number, unit as normalize_unit, units_in
from .rules import CONCLUSION, OVERALL, VERDICT


def _spec(spec: str) -> tuple[str, float] | None:
    """한 개의 수치로 정해진 상한·하한만 자동 판정한다."""
    spec = spec or ""
    parts = list(re.finditer(TOKEN, spec))
    if len(parts) != 1:
        return None
    token = parts[0]
    limit = number(token.group())
    if limit is None:
        return None
    before, after = spec[:token.start()], spec[token.end():]
    m = re.match(rf"\s*(?:{UNITS})?\s*(이하|미만|이상|초과|이내)", after, re.I)
    if m:
        return ("이하" if m[1] == "이내" else m[1]), limit
    suffix = re.match(rf"\s*(?:{UNITS})?\s*(max(?:imum)?|min(?:imum)?)(?![A-Za-z])", after, re.I)
    if suffix:
        return ("이하" if suffix[1].lower().startswith("max") else "이상"), limit
    for pat, op in ((r"≤|<=|\bmax(?:imum)?\.?|최대", "이하"), (r"<|\bunder", "미만"),
                    (r"≥|>=|\bmin(?:imum)?\.?|최소", "이상"), (r">", "초과")):
        if re.search(rf"(?:{pat})\s*:?\s*$", before, re.I):
            return op, limit
    return None


# 품목별 필수 검사 항목: 이 값이 문서에서 확인되지 않으면 '합격'이라고 하지 않는다
REQUIRED = {"RD-80": ["백래시"], "RD-80B": ["백래시"]}
ALIASES = {"백래쉬": "백래시", "back-lash": "백래시", "backlash": "백래시", "lostmotion": "로스트모션"}


def norm(name: str) -> str:
    """'Backlash' → '백래시', '로스트 모션' → '로스트모션'"""
    k = re.sub(r"\s+", "", (name or "")).lower()
    return ALIASES.get(k, k)


def _matches_overall(raw: str, evidence: dict, verdict: str) -> bool:
    """종합 판정의 다른 표기는 원문 전체 행에서 그대로 확인한 경우에만 대조한다."""
    if raw == verdict:
        return True
    source = evidence.get("doc_overall")
    if not raw or not source or evidence.get("overall_conflicts"):
        return False
    quote = source.get("quote", "").strip()
    match = OVERALL.fullmatch(quote) or CONCLUSION.fullmatch(quote)
    token = raw.strip().lower()
    return bool(match and match[1].lower() == token and VERDICT.get(token) == verdict)


def _review_reasons(fields, evidence, results, missing, unit_conflicts, verdict, matches_overall):
    """계산에서 제외된 행도 문서에 불합격으로 표시돼 있으면 사람이 확인한다."""
    reasons = []

    def add(reason, source):
        if source and source.get("page"):
            reason += f" ({source['page']}쪽 · {source['quote']})"
        reasons.append(reason)

    unmatched = evidence.get("unmatched_verdicts", [])
    locations = dict(enumerate(evidence.get("measurements", [])))
    row_sources = {}
    for i, row in enumerate(fields.get("measurements", [])):
        name = row["name"]
        recorded = VERDICT.get(re.sub(r"\s+", "", row.get("doc_verdict") or "").lower())
        result = results.get(i)
        source = locations.get(i) or evidence.get("unverified_rows", {}).get(name)
        row_sources[norm(name)] = source
        if i in unit_conflicts:
            add(f"{name} 측정값과 기준의 단위를 확인하세요.", source)
        elif result:
            calculated = "합격" if result["pass"] else "불합격"
            if recorded and recorded != calculated:
                add(f"{name} 항목 판정({recorded})과 수치 판정({calculated})이 다릅니다.", source)
        elif recorded in ("불합격", "보류") and source not in unmatched:
            add(f"{name} 항목 판정({recorded})을 수치로 확인할 수 없습니다.", source)
    for source in unmatched:
        add("수치로 확인할 수 없는 불합격 표시가 있습니다.", source)
    for source in evidence.get("unmatched_holds", []):
        add("보류 또는 미확정 판정이 있습니다.", source)
    if verdict != "불합격":
        for source in evidence.get("hold_actions", []):
            add("사용 또는 출하 보류 요청을 확인하세요.", source)
    for source in evidence.get("overall_conflicts", []):
        add("문서에 서로 다른 종합 판정이 있습니다.", source)
    for name in missing:
        if any(norm(name) == norm(k) for k in unit_conflicts.values()):
            continue
        source = row_sources.get(norm(name))
        add(f"필수 검사 항목 {name}의 측정값과 기준을 확인하세요.", source or evidence.get("item_code"))
    overall = fields.get("doc_overall", "")
    if overall and verdict in ("합격", "불합격") and not matches_overall:
        add(f"문서 종합 판정({overall})과 수치 판정({verdict})이 다릅니다.", evidence.get("doc_overall"))
    return list(dict.fromkeys(reasons))


def judge(fields: dict, evidence: dict) -> dict:
    checks = []
    results = {}
    unit_conflicts = {}
    for i, (m, ev) in enumerate(zip(fields.get("measurements", []), evidence.get("measurements", []))):
        rule = _spec(m.get("spec", ""))
        band = re.fullmatch(r"([+-]?\d+(?:[.,]\d+)?) 이상 ([+-]?\d+(?:[.,]\d+)?) 이하", m.get("spec", ""))
        if band and m.get("structure") == "한계표":
            low, high = number(band[1]), number(band[2])
            if low is not None and high is not None and low <= high:
                rule = ("범위", (low, high))
        if rule is None:
            continue
        op, limit = rule
        measured = m.get("measured", "")
        bounds = interval(measured)
        samples = (ev or {}).get("samples")
        if samples:
            worst = max if op in ("이하", "미만") else min
            value = worst(number(v) for v in samples)
        elif bounds:
            value = number(bounds[1] if op in ("이하", "미만") else bounds[0])
        else:
            value = number(measurement(measured))
        if value is None:
            continue
        # 모델은 기준 단위를 spec 안에 적는 경우가 있다. 측정 단위와 따로 읽는다.
        actual_units = units_in(measured)
        limit_units = units_in(m.get("spec"))
        if m.get("unit"):
            actual_units.add(normalize_unit(m["unit"]))
        if m.get("spec_unit"):
            limit_units.add(normalize_unit(m["spec_unit"]))
        unit, su = next(iter(actual_units), ""), next(iter(limit_units), "")
        if (len(actual_units) > 1 or len(limit_units) > 1
                or (unit and su and unit != su and {unit, su} != {"arcmin", "arcsec"})):
            unit_conflicts[i] = m["name"]
            continue
        raw = value
        if unit != su and {unit, su} == {"arcmin", "arcsec"}:  # 측정 단위와 기준 단위가 다르면 기준 단위로 환산
            value = round(value / 60 if unit == "arcsec" else value * 60, 6)
        else:
            su = su or unit
        if op == "범위":
            ok = limit[0] <= value <= limit[1]
            spec_label = f"{limit[0]:g} 이상 {limit[1]:g} 이하"
        else:
            ok = {"이하": value <= limit, "미만": value < limit, "이상": value >= limit, "초과": value > limit}[op]
            spec_label = f"{limit:g} {op}"
        original = f"{bounds[0]}~{bounds[1]}" if bounds else f"{raw:g}"
        if samples:
            original = f"표본 {len(samples)}개 중 {raw:g}"
        checks.append({
            "name": m["name"], "unit": su or m.get("unit", ""), "measured": value, "measured_raw": f"{original} {unit}".strip(), "limit": limit, "op": op, "spec_label": spec_label,
            "pass": ok, "grounded": ev is not None, "evidence": ev, "doc_verdict": m.get("doc_verdict", ""),
            "reason": f"{m['name']} {value:g} {su}" + (f" (문서 {original} {unit})" if bounds or samples or raw != value else "")
                      + f" — 기준 {spec_label} → {'합격' if ok else '불합격'}",
        })
        if ev is not None:
            results[i] = checks[-1]
    grounded = [c for c in checks if c["grounded"]]  # 문서에서 확인된 값만 판정에 사용
    have = {norm(c["name"]) for c in grounded}
    missing = [r for r in REQUIRED.get(fields.get("item_code", ""), []) if norm(r) not in have]
    if any(not c["pass"] for c in grounded):
        verdict = "불합격"  # 하나라도 기준을 넘으면 불합격
    elif not grounded or missing or unit_conflicts or any(
            m.get("ambiguous_number") or m.get("review") for m in fields.get("measurements", [])):
        verdict = "판정 불가"  # 필수 항목 값이 없으면 합격이라고 하지 않음
    else:
        verdict = "합격"
    doc_overall = fields.get("doc_overall", "")
    matches_overall = _matches_overall(doc_overall, evidence, verdict)
    review_reasons = _review_reasons(fields, evidence, results, missing, unit_conflicts, verdict, matches_overall)
    return {
        "verdict": "확인 필요" if review_reasons and verdict == "합격" else verdict,
        "review_reasons": review_reasons,
        "checks": checks,
        "failed": [c for c in grounded if not c["pass"]],
        "missing_required": missing,
        "unit_conflicts": list(unit_conflicts.values()),
        "doc_overall": doc_overall,
        "agrees_with_doc": matches_overall if doc_overall and not evidence.get("overall_conflicts") else None,
    }


def cross_check(j: dict, fields: dict, j_rules: dict, rules_fields: dict) -> dict:
    """LLM 결과(j)와 규칙 결과(j_rules)를 비교한다.

    - LOT 번호가 다르면: 어느 LOT를 막을지 모르므로 '확인 필요'
    - 판정이 다르고 한쪽이 불합격이면: '불합격'으로 두고 경고 (어차피 사람이 승인해야 반영됨)
    - 그 밖에 판정이 다르면: '확인 필요'
    """
    conflicts = list(fields.get("unresolved", []))
    for source, verdict in (("AI", j), ("규칙", j_rules)):
        if verdict.get("unit_conflicts"):
            conflicts.append(source + " 단위 확인 필요: " + ", ".join(verdict["unit_conflicts"]))
    a, b = fields.get("lot_no", ""), rules_fields.get("lot_no", "")
    if a and b and a != b:
        conflicts.append(f"LOT 번호: AI {a} / 규칙 {b}")
    va = {norm(c["name"]): c["measured"] for c in j["checks"] if c["grounded"]}
    vb = {norm(c["name"]): c["measured"] for c in j_rules["checks"] if c["grounded"]}
    for k in sorted(set(va) & set(vb)):
        if abs(va[k] - vb[k]) > 1e-9:
            conflicts.append(f"{k} 값: AI {va[k]:g} / 규칙 {vb[k]:g}")
    units_a = {norm(c["name"]): c["unit"] for c in j["checks"] if c["grounded"] and c.get("unit")}
    units_b = {norm(c["name"]): c["unit"] for c in j_rules["checks"] if c["grounded"] and c.get("unit")}
    for k in sorted(set(units_a) & set(units_b)):
        if units_a[k] != units_b[k]:
            conflicts.append(f"{k} 비교 단위: AI {units_a[k]} / 규칙 {units_b[k]}")
    specs_a = {norm(c["name"]): (c["op"], c["limit"]) for c in j["checks"] if c["grounded"]}
    specs_b = {norm(c["name"]): (c["op"], c["limit"]) for c in j_rules["checks"] if c["grounded"]}
    for k in sorted(set(specs_a) & set(specs_b)):
        if specs_a[k] != specs_b[k]:
            op_a, a_limit = specs_a[k]
            op_b, b_limit = specs_b[k]
            conflicts.append(f"{k} 기준: AI {a_limit} {op_a} / 규칙 {b_limit} {op_b}")
    if j["verdict"] != j_rules["verdict"]:
        conflicts.append(f"판정: AI {j['verdict']} / 규칙 {j_rules['verdict']}")
    out = dict(j)
    if any(c.startswith("LOT") for c in conflicts):
        out["verdict"] = "확인 필요"
    elif j["verdict"] != j_rules["verdict"]:
        if "불합격" in (j["verdict"], j_rules["verdict"]):
            out = dict(j if j["verdict"] == "불합격" else j_rules)
            out["verdict"] = "불합격"
        else:
            out["verdict"] = "확인 필요"
    if conflicts and out["verdict"] == "합격":
        out["verdict"] = "확인 필요"
    out["review_reasons"] = list(dict.fromkeys(j.get("review_reasons", []) + j_rules.get("review_reasons", [])))
    out["cross_check"] = {"agree": not conflicts, "conflicts": conflicts, "rules_verdict": j_rules["verdict"],
                          "ai_verdict": j["verdict"]}
    if fields.get("aligned"):
        out["cross_check"]["aligned"] = fields["aligned"]
    return out


def judge_extraction(ex: dict) -> dict:
    """추출 결과 하나를 판정한다. LLM과 규칙 두 결과가 있으면 교차 확인까지."""
    j = judge(ex["fields"], ex["evidence"])
    cc = ex.get("cross_check")
    if cc:
        j = cross_check(j, ex["fields"], judge(cc["rules"], cc["rules_evidence"]), cc["rules"])
    return j
