"""사내 채팅의 개인 업무 안내. 홈과 같은 권한 검증을 매 질문마다 다시 수행한다."""
import re
from datetime import date

from .. import home, settings
from ..erp import ERPSessionExpired

LABELS = {"all": "내 할 일", "handoff": "인계받은 업무", "assigned": "배정 업무",
          "pending": "미처리 문서", "late": "기한이 지난 업무"}
SECTIONS = {"assignments": "배정 업무", "pending": "미처리 문서"}
LIMIT = 5

# 질문 전체를 대조해 특정 LOT·문서, 안내 요청, 변경 명령을 개인 업무로 바꾸지 않는다.
QUESTION = re.compile(
    r"(?:오늘의?|지금|현재|우선|먼저|내가|내게|내|나에게|나의|저에게|저의|제가|작성한|받은){0,5}"
    r"(?:(?P<handoff>인계(?:를?받은|된)?|넘겨받은|전달받은)(?:업무|일|문서|내역|목록)?"
    r"|(?P<assigned>배정(?:을?받은|된)?|할당(?:받은|된)?)(?:업무|일|문서|내역|목록)?"
    r"|(?P<pending>미처리|아직처리하지않은|처리하지못한)(?:업무|문서|전표|건|내역)?"
    r"|(?P<late>(?:기한|마감일?|처리기한)(?:이|을)?(?:지난|넘긴|지났던|초과한?|경과한?)|연체된)(?:업무|일|문서|건)?"
    r"|(?P<all>할일|해야할일|할업무|해야할업무|처리할일|처리할업무|업무브리핑|업무목록|업무우선순위|업무|뭐부터해야해))"
    r"(?:은|는|을|를|이|가|만|부터|좀|목록|순서|우선순위|요약|정리|브리핑|조회|확인|몇건){0,4}"
    r"(?:알려|보여|말해|추천해|해|해줄래|뭐야|뭐지|뭔가요|있어|있나|인가|이야|있나요|있을까)?"
    r"(?:줘|줘요|줄래|주세요|요|해줘|해줘요|해주실래요)?"
)


def intent(question):
    text = re.sub(r"\s+", "", question).rstrip("?.!？")
    match = QUESTION.fullmatch(text)
    if not match or text in {"업무", "일", "인계", "배정"}:
        return None
    return match.lastgroup


def _priority(item, today):
    due = item["due"]
    if due and due < today:
        return 0, "기한 지남"
    if item["priority"] == "high":
        return 1, "긴급"
    if due == today:
        return 2, "오늘까지"
    return {"handoff": 3, "assigned": 4, "pending": 5}[item["kind"]], {
        "handoff": "인계받음", "assigned": "배정됨", "pending": "미처리"}[item["kind"]]


def _items(sections, scope, today):
    # 인계/배정 기한과 내 전표 기한은 다를 수 있다. 같은 문서는 이른 기한을 기준으로 한 번만 센다.
    documents = {}
    for section in sections.values():
        for row in section["items"]:
            if scope == "handoff" and row["kind"] != "handoff":
                continue
            key = row["team"], row["number"]
            item = documents.get(key)
            if item is None:
                documents[key] = dict(row)
            else:
                item["due"] = min(filter(None, (item["due"], row["due"])), default=None)
                item["reason"] += " · " + row["reason"]
                item["action"] = row["action"]
    result = []
    for item in documents.values():
        rank, badge = _priority(item, today)
        if scope == "late" and rank != 0:
            continue
        result.append({**item, "rank": rank, "badge": badge})
    return sorted(result, key=lambda row: (row["rank"], row["due"] or "z", row["number"]))


def answer(erp, scope):
    if not settings.PRODUCTION:
        return {"error": "개인 업무는 사내 로그인 후 확인할 수 있습니다."}
    try:
        data = home.inbox(erp)
    except ERPSessionExpired:
        return {"error": "ERP 세션이 만료됐습니다. 다시 로그인한 뒤 업무를 확인하세요."}
    if data["scope"] != "personal":
        return {"error": "현재 로그인한 계정의 업무를 확인할 수 없습니다."}
    keys = {"pending": ("pending",), "handoff": ("assignments",), "assigned": ("assignments",)}.get(scope, SECTIONS)
    sections = {key: data["sections"][key] for key in keys}
    today = data.get('today') or date.today().isoformat()
    items = _items(sections, scope, today)
    notes = []
    for key, section in sections.items():
        if section["error"]:
            notes.append(SECTIONS[key] + " 조회에 실패했습니다. 잠시 후 다시 질문하세요.")
        if section["limited"]:
            notes.append(SECTIONS[key] + " 중 조회가 제한된 자료는 제외했습니다.")
        if section["more"]:
            notes.append(SECTIONS[key] + " 일부만 조회했습니다. 나머지는 업무 홈의 다음 페이지에서 확인하세요.")

    title = f"{today} 기준 · {LABELS[scope]}"
    if items:
        title += f" · 확인된 문서 {len(items)}건"
        if len(items) > LIMIT:
            title += f" 중 우선 {LIMIT}건"
    elif notes:
        title += " · 조회 범위가 불완전해 해당 업무가 있는지 판단할 수 없습니다."
    else:
        title += " · 조회 범위에서 해당하는 문서가 없습니다."
    lines = [title, *notes]
    refs = []
    for i, row in enumerate(items[:LIMIT], 1):
        info = [row["badge"], row["team"], row["title"], row["number"]]
        if row["due"]:
            info.append("기한 " + row["due"])
        if row.get("from_team"):
            info.append(row["from_team"] + "에서 인계")
        lines.extend([f"\n{i}. " + " · ".join(info), "근거 · " + row["reason"], "다음 · " + row["action"]])
        refs.append({"team": row["team"], "number": row["number"]})
    return {"source": "내 ERP 업무 · " + " 및 ".join(SECTIONS[k] for k in keys),
            "text": "\n".join(lines), "page": "home", "inbox_refs": refs}
