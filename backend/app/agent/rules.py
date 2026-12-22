"""사전(단어 목록) 기반 추출기 — 양식을 몰라도 값을 찾는다.

정해진 표 모양을 정규식으로 맞추는 대신,
  1) 항목 이름 사전(백래시 / Backlash …)으로 문서 안 위치를 찾고
  2) 그 줄(또는 문장)의 숫자를 '기준'과 '측정값'으로 나눈다.
     기준: 앞에 ≤·max·최대, 뒤에 이하·미만·이상·초과·max 가 붙은 숫자
     측정값: 그 밖의 숫자 (표본이 여러 개면 기준에 가장 불리한 값)
  3) 항목이 열로 가는 표(머리줄에 항목 이름이 여러 개)는 열 순서로 맞춘다.
LOT·문서 번호·품목 코드는 이름표 사전(LOT 번호 / Lot No. / 로트 …)으로 먼저 찾고,
없으면 모양(QC-2412-003, R-2411-07, RD-80)으로 찾는다.
여기서 뽑는 값은 모두 문서에 그대로 있는 글자다 (지어내지 않음).
"""
import re

from . import layout
from .measurement import TOKEN, UNITS, number, unit as _unit

# 검사 항목 사전: 대표 이름 → 문서에 나올 수 있는 이름
ITEMS = {
    "백래시": ["백래시", "백래쉬", "백 래시", "backlash", "back-lash"],
    "로스트 모션": ["로스트 모션", "로스트모션", "lost motion", "lost-motion"],
}
LABELS = {
    "lot_no": [r"LOT\s*번호", r"Lot\s*No\.?", r"LOT\s*No\.?", r"로트\s*번호", r"로트", r"LOT", r"Lot"],
    "doc_no": [r"문서\s*번호", r"Report\s*No\.?", r"Doc(?:ument)?\s*No\.?", r"문서", r"Doc\.?"],
    "item_code": [r"품목\s*코드", r"Part\s*No\.?", r"P/N", r"품번", r"품목", r"Part"],
}
SHAPES = {
    "lot_no": r"\b[A-Z]{1,3}-\d{4}-\d{2,3}\b",
    "doc_no": r"\b(?:QC|QA|IR|RPT)-\d{4}-\d{3}\b",
    "item_code": r"\b[A-Z]{2,3}-\d{2,3}[A-Z]?\b",
}
CODE = {"lot_no": r"[A-Z][A-Z0-9]*-[A-Z0-9-]*\d", "doc_no": r"[A-Z][A-Z0-9]*-[A-Z0-9-]*\d",
        "item_code": r"[A-Z]{1,4}-\d{1,4}[A-Z]?"}
OPS_AFTER = {"이내": "이하", "이하": "이하", "미만": "미만", "이상": "이상", "초과": "초과", "max": "이하", "min": "이상"}
OPS_BEFORE = {"under": "미만", "≤": "이하", "<=": "이하", "<": "미만", "≥": "이상", ">=": "이상", ">": "초과",
              "max": "이하", "maximum": "이하", "최대": "이하", "min": "이상", "minimum": "이상", "최소": "이상"}
VERDICT = {"합격": "합격", "불합격": "불합격", "pass": "합격", "fail": "불합격", "ok": "합격", "ng": "불합격",
           "보류": "보류", "적합": "합격", "부적합": "불합격", "불량": "불합격", "미판정": "보류",
           "조건부합격": "보류", "조건부적합": "보류", "판정불가": "보류", "판정대기": "보류", "재검필요": "보류",
           "미합격": "불합격", "미적합": "불합격", "미실시": "보류", "미검사": "보류", "판정보류": "보류"}
# 표 안에서 글자가 띄어진 '불 합 격'을 '합격'으로 잘라 읽지 않는다. 다른 행까지 합치지 않는다.
KOREAN_VERDICTS = "|".join(r"[ \t]*".join(w) for w in sorted(VERDICT, key=len, reverse=True) if not w.isascii())
VERDICT_TOKEN = rf"(?:(?:{KOREAN_VERDICTS})(?!률|율)|\b(?:PASS|FAIL|OK|NG)\b)"
OVERALL_LABEL = r"(?:종\s*합\s*판\s*정|결론|최\s*종\s*판\s*정|Overall(?:\s*result)?|Conclusion)"
OVERALL = re.compile(rf"(?:{OVERALL_LABEL}\s*[:：]?|(?:^|[.!?])\s*판정\s*[:：])\s*({VERDICT_TOKEN})", re.I | re.M)
CONCLUSION = re.compile(rf"({VERDICT_TOKEN})(?:으로|이라고)\s*판단", re.I)
VERDICT_WORD = re.compile(rf"(?P<visual>외관|\bappearance\b)|{VERDICT_TOKEN}", re.I)
NO_FAILURE = re.compile(r"\s*(?:항목|표시|사례|판정|사유|건수|수량)?\s*[이가은는]?\s*[:：]?\s*"
                        r"(?:없|아님|아니|아닙|0+\s*(?:건|개|EA)|0+(?=\s*$)|시\b)", re.I)
NEGATED_PASS = re.compile(r"\s*(?:판정)?\s*[이가은는]?\s*(?:아\s*(?:님|니|닙)|하지\s*않)")
HOLD_ACTION = re.compile(r"(?:사용|출하|출고|투입)[을를]?[ \t]*보[ \t]*류(?=해|하|할)")
NUM = re.compile(rf"(?<![\w#.,/+-])({TOKEN})(?![\w/-]|[.,]\d)")
# '기준'을 뜻하는 단어. 뒤에 이하/이상이 없으면 상한으로 본다 (백래시·로스트 모션은 작을수록 좋은 항목)
LIMIT_WORDS = r"(?:limit|spec(?:ification)?|tolerance|기준치|기준|규격|허용치|허용|상한)"
ARCSEC_PER = {"arcmin": 60.0, "arcsec": 1.0}


def _alias_re():
    pairs = sorted(((a, name) for name, al in ITEMS.items() for a in al), key=lambda p: -len(p[0]))
    return re.compile("|".join(re.escape(a) for a, _ in pairs), re.I), {a.lower(): n for a, n in pairs}


ALIAS_RE, ALIAS_OF = _alias_re()


def _numbers(seg: str, default_unit: str) -> list[dict]:
    """구간 안의 숫자를 기준/측정값으로 나눈다."""
    out = []
    for m in NUM.finditer(seg):
        before, after = seg[max(0, m.start() - 12):m.start()], seg[m.end():m.end() + 16]
        if re.match(r"\s*(?:EA|ea|pcs|개|건|%|회|일|월|년)\b", after) or re.match(r"\s*(?:EA|pcs|개)", after):
            continue
        um = re.match(rf"\s*\)?\s*({UNITS})", after, re.I)
        unit = _unit(um.group(1)) if um else default_unit
        rest = after[um.end():] if um else after
        op = None
        a = re.match(r"\s*\)?\s*(이하|미만|이상|초과|이내|max|min)(?![A-Za-z])", rest, re.I)
        if a:
            op = OPS_AFTER[a.group(1).lower()]
        else:
            b = re.search(r"(≤|<=|≥|>=|<|>|(?<![A-Za-z])(?:under|maximum|minimum|max\.?|min\.?)|최대|최소)\s*:?\s*$", before, re.I)
            if b:
                op = OPS_BEFORE[b.group(1).lower().rstrip(".")]
            elif re.search(LIMIT_WORDS + r"\s*(?:of|is|은|는|이|:|=|\()?\s*$", before, re.I):
                op = "이하"  # 각도 오차 항목의 '기준/한계/규격'은 상한값
        out.append({"value": m.group(1), "unit": unit, "op": op, "pos": m.start()})
    return out


def _read_verdict(raw: str, tail: str) -> str:
    value = VERDICT[re.sub(r"\s+", "", raw).lower()]
    if value == "합격":
        return "보류" if NEGATED_PASS.match(tail) else value
    return "" if NO_FAILURE.match(tail) else value


def _item_verdict(seg: str, *, has_item=True) -> tuple[str, str]:
    """수치 항목 뒤 첫 판정만 귀속한다. 뒤이은 외관·기타 항목의 불합격과 보류는 별도 검토한다."""
    recorded = ""
    # '사용을 보류해 주세요'는 불합격 후 조치 요청이며 검사 판정의 보류와 구분한다.
    seg = HOLD_ACTION.sub("", seg)
    for word in VERDICT_WORD.finditer(seg):
        if word["visual"]:
            has_item = False
            continue
        value = _read_verdict(word[0], seg[word.end():])
        if not value:
            continue
        if has_item and not recorded:
            recorded = value
        elif value in ("불합격", "보류"):
            return recorded, value
    return recorded, ""


def _to(value: float, unit: str, target: str) -> float:
    if unit in ARCSEC_PER and target in ARCSEC_PER and unit != target:
        return value * ARCSEC_PER[unit] / ARCSEC_PER[target]
    return value


def _doc_unit(text: str) -> str:
    m = re.search(rf"\(({UNITS})\)", text, re.I) or re.search(rf"(?<![A-Za-z])({UNITS})(?![A-Za-z])", text, re.I)
    return _unit(m.group(1)) if m else ""


def _segments(line: str) -> tuple[list[tuple[str, str, str]], list[str] | None]:
    """줄 안의 (대표 이름, 문서 속 이름, 구간). 항목이 여럿인데 숫자가 없으면 열 머리줄로 본다."""
    hits = list(ALIAS_RE.finditer(line))
    if not hits:
        return [], None
    names = [ALIAS_OF[h.group().lower()] for h in hits]
    if len(set(names)) > 1 and not NUM.search(line):
        return [], [h.group() for h in hits]
    if len(set(names)) == 1:
        return [(names[0], hits[0].group(), line)], None
    segs = []
    for i, h in enumerate(hits):
        lo = 0 if i == 0 else h.start()
        hi = hits[i + 1].start() if i + 1 < len(hits) else len(line)
        segs.append((names[i], h.group(), line[lo:hi]))
    return segs, None


def measurements(pages: list[str]) -> list[dict]:
    text = "\n".join(pages)
    unit0 = _doc_unit(text)
    found: dict[str, dict] = {}

    def slot(name, shown):
        return found.setdefault(name, {"name": shown, "specs": [], "values": [], "verdicts": [], "unmeasured": False})

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    header = None  # 열 머리줄 (항목 이름이 열로 감)
    spec_first = None  # 표 머리줄에서 '기준' 열이 '측정값' 열보다 앞인지
    for i, ln in enumerate(lines):
        # 공통 기준을 각 항목에 적용하는 것은 문서가 공통 적용과 값의 순서를 명시할 때만 허용한다.
        names = [h.group() for h in ALIAS_RE.finditer(ln)]
        if len(names) > 1 and re.search(r"모두|공통|각각 동일", ln):
            specs = _numbers(ln, unit0)
            if len(specs) == 1 and specs[0]["op"]:
                following = lines[i + 1] if i + 1 < len(lines) else ""
                values = _numbers(following, specs[0]["unit"])
                labels = [ALIAS_OF[n.lower()] for n in names]
                ordered = (re.search(r"순서(?:대)?로|순서에 따라", following)
                           and not ALIAS_RE.search(following) and len(set(labels)) == len(labels)
                           and len(values) == len(names) and not any(v["op"] for v in values))
                for index, (name, shown) in enumerate(zip(labels, names)):
                    s = slot(name, shown)
                    s["specs"].append(specs[0])
                    if ordered:
                        s["values"].append(values[index])
                    else:
                        s["unmeasured"] = True
                header = None
                continue
        segs, head = _segments(ln)
        if not segs and not head:
            lw = re.search(LIMIT_WORDS, ln, re.I)
            mw = re.search(r"측정값|측정|실측|measured|actual|result value", ln, re.I)
            if lw and mw:
                spec_first = lw.start() < mw.start()
        if head:
            header = head
            continue
        if header and not segs:
            nums = _numbers(ln, unit0)
            if len(nums) >= len(header):
                for shown, n in zip(header, nums[:len(header)]):
                    s = slot(ALIAS_OF[shown.lower()], shown)
                    (s["specs"] if n["op"] else s["values"]).append(n)
                continue
        for name, shown, seg in segs:
            s = slot(name, shown)
            nums = []
            for n in _numbers(seg, unit0):
                # 줄 맨 앞의 정수는 표의 순번
                if n["op"] is None and n["value"].isdigit() and not seg[:n["pos"]].strip() and ALIAS_RE.search(seg[n["pos"]:]):
                    continue
                nums.append(n)
            if spec_first is not None and len(nums) >= 2 and not any(n["op"] for n in nums):
                # 기준이 '상한' 같은 열에 숫자만 있는 표: 머리줄의 열 순서로 기준/측정값을 나눈다
                k = 0 if spec_first else len(nums) - 1
                nums[k] = {**nums[k], "op": "이하"}
            for n in nums:
                (s["specs"] if n["op"] else s["values"]).append(n)
            if re.search(r"측정\s*불가|미측정|N/A|not measured|unmeasurable", seg, re.I):
                s["unmeasured"] = True  # 문서가 '측정 못 함'이라고 적음 → 다른 곳에서 숫자를 끌어오지 않는다
            # 같은 줄 끝에 붙은 종합 판정을 마지막 검사 항목의 판정으로 쓰지 않는다.
            v, _ = _item_verdict(OVERALL.sub("", seg[ALIAS_RE.search(seg).end():]))
            if v:
                s["verdicts"].append(v)

    # 줄바꿈으로 끊긴 문장: 기준이나 측정값이 비면 문장 단위로 한 번 더 본다
    flat = re.sub(r"\s+", " ", text)
    for sent in re.split(r"(?<=[.!?])\s+", flat):
        for name, shown, seg in _segments(sent)[0]:
            s = found.get(name)
            if s is None or (s["specs"] and (s["values"] or s["unmeasured"])):
                continue
            after = ALIAS_RE.search(seg).start()
            for n in _numbers(seg, unit0):
                if n["pos"] < after or (not n["op"] and s["unmeasured"]):
                    continue  # 항목 이름 앞의 숫자는 다른 항목(표의 앞줄) 것일 수 있음
                if n["op"] and not s["specs"]:
                    s["specs"].append(n)
                elif not n["op"] and not s["values"]:
                    s["values"].append(n)

    out = []
    for name, s in found.items():
        spec = s["specs"][0] if s["specs"] else None
        su = spec["unit"] if spec else unit0
        meas = ""
        ambiguous = any(number(v["value"]) is None for v in s["values"] + s["specs"])
        if s["values"] and not ambiguous:
            vals = [(_to(number(v["value"]), v["unit"] or su, su), v) for v in s["values"]]
            worst = max(vals, key=lambda p: p[0]) if not spec or spec["op"] in ("이하", "미만") else min(vals, key=lambda p: p[0])
            meas, mu = worst[1]["value"], worst[1]["unit"] or su  # 문서 글자 그대로 (단위 환산은 판정에서)
        else:
            mu = su
        out.append({"name": s["name"], "unit": mu, "spec_unit": su, "spec": f"{spec['value']} {spec['op']}" if spec else "",
                    "measured": meas, "doc_verdict": s["verdicts"][-1] if s["verdicts"] else "",
                    "ambiguous_number": ambiguous,
                    "samples": [v["value"] for v in s["values"]] if len(s["values"]) > 1 else []})
    structured = layout.table(pages, ALIAS_RE, ALIAS_OF, unit0)
    structured.update(layout.retests(pages, ALIAS_RE, ALIAS_OF, _numbers, unit0))
    for row in structured.values():
        if row["structure"] == "재측정":
            final = row["origin"]["quote"].splitlines()[-1]
            row["doc_verdict"], _ = _item_verdict(OVERALL.sub("", final))
    return [structured.get(ALIAS_OF[row["name"].lower()], row) for row in out]


def _field(text: str, key: str) -> str:
    for lab in LABELS[key]:
        m = re.search(rf"(?<![\w]){lab}\s*[:：]?\s*({CODE[key]})", text)
        if m:
            return m.group(1)
    m = re.search(SHAPES[key], text)
    return m.group() if m else ""


def _overall_matches(text: str):
    """여러 줄에 걸친 종합 판정도 원문 범위를 함께 반환한다."""
    for pat in (OVERALL, CONCLUSION):
        for m in pat.finditer(text):
            tail = text[m.end():].partition("\n")[0]
            value = _read_verdict(m[1], tail)
            if value:
                yield m, value


def overall(text: str) -> str:
    values = {value for _, value in _overall_matches(text)}
    return next(iter(values)) if len(values) == 1 else ""


def verdict_evidence(pages: list[str]) -> dict:
    """수치 행 밖의 판정과 서로 다른 종합 판정의 원문 위치를 남긴다."""
    unmatched = []
    holds = []
    actions = []
    summaries = {}
    for page_no, page in enumerate(pages, 1):
        for match, value in _overall_matches(page):
            start = page.rfind("\n", 0, match.start()) + 1
            end = page.find("\n", match.end())
            summaries.setdefault(value, {"page": page_no, "quote": page[start:end if end >= 0 else None].strip()})
        # 종합 판정을 일반 항목으로 두 번 세지 않되, 원문 근거의 행은 유지한다.
        def blank(m):
            return re.sub(r"\S", " ", m[0])

        rest = CONCLUSION.sub(blank, OVERALL.sub(blank, page))
        for original, line in zip(page.splitlines(), rest.splitlines()):
            quote = {"page": page_no, "quote": original.strip()}
            if HOLD_ACTION.search(line):
                actions.append(quote)
            # 첫 구간은 사전 항목 앞의 글, 이후 구간은 각 항목 이름 다음의 글이다.
            for i, part in enumerate(ALIAS_RE.split(line)):
                _, other = _item_verdict(part, has_item=i > 0)
                if other:
                    (unmatched if other == "불합격" else holds).append(quote)
                    break
    return {"doc_overall": next(iter(summaries.values())) if len(summaries) == 1 else None,
            "overall_conflicts": list(summaries.values()) if len(summaries) > 1 else [],
            "unmatched_verdicts": unmatched, "unmatched_holds": holds, "hold_actions": actions}


def extract(pages: list[str]) -> dict:
    text = "\n".join(pages)
    flat = re.sub(r"\s+", " ", text)
    doc_no = _field(flat, "doc_no")
    lot = _field(flat.replace(doc_no, " ") if doc_no else flat, "lot_no")
    item = _field(flat, "item_code")
    if item and item in (doc_no, lot):
        item = ""
    m = re.search(r"(\d{4}-\d{2}-\d{2})", text)
    title = next((ln.replace(" ", "") for ln in text.splitlines() if re.search(r"성\s*적\s*서|결\s*과\s*서|보\s*고\s*서|R\s*E\s*P\s*O\s*R\s*T", ln)), "")
    return {
        "doc_no": doc_no, "doc_title": title[:40], "inspected_at": m.group(1) if m else "",
        "supplier": (re.search(r"(\S+\((?:가상|virtual)\))", flat) or re.search(r"(Hanbit Precision \(virtual\))", flat) or [None, ""])[1] if re.search(r"\((?:가상|virtual)\)", flat) else "",
        "item_code": item, "lot_no": lot, "lot_qty": "",
        "measurements": measurements(pages), "doc_overall": overall(text), "note": "",
    }
