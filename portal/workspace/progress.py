"""One classification per listed document, shared by both maps and the assistant."""
from datetime import date

DONE = {"품목 등록", "완료", "마감", "합격"}
EXCLUDED = {"사용 중지", "중지", "취소"}
UNKNOWN = {"상태 미확인", "제출됨"}


def classify(row, today):
    status, tasks = row["status"], row["tasks"]
    handoff = status == "인계 대기" or any(t["label"] == "인계 대기" for t in tasks)
    approval = status == "승인 대기"
    approval_due = row.get("approval_due") if approval else ""
    dates = [d for d in [row["due"], approval_due, *(t["due"] for t in tasks)] if d]
    elapsed = max([0, *((today - date.fromisoformat(d)).days for d in dates)])
    waiting = handoff or approval or bool(tasks) or bool(elapsed)
    if not waiting and status in DONE:
        state, action = "done", "처리 완료"
    elif not waiting and status in UNKNOWN | EXCLUDED:
        state = "unknown" if status in UNKNOWN else "excluded"
        action = "진행 상태 확인" if state == "unknown" else status
    else:
        state = "open"
        if approval:
            action = "승인자 검토"
        elif handoff:
            action = "인계 접수 확인"
        elif tasks:
            action = "배정 업무 확인"
        else:
            action = {"제출 전":"제출 준비", "불합격":"불합격 근거 검토", "판정 대기":"검사 판정",
                      "입고 대기":"입고 확인", "시작 전":"작업 착수 확인", "보류":"보류 사유 확인"}.get(status, "담당자 진행 확인")
    return {"state": state, "action": action, "approval": approval, "handoff": handoff,
            "days": elapsed, "approval_late": bool(approval_due and approval_due < today.isoformat()),
            "handoff_late": (status == "인계 대기" and row["late"]) or
                            any(t["late"] and t["label"] == "인계 대기" for t in tasks)}


def summarize(rows):
    states = [r["progress"] for r in rows]
    counts = {k: sum(p["state"] == k for p in states) for k in ("done","open","unknown","excluded")}
    counts.update({k:sum(bool(p[k]) for p in states)
                   for k in ("approval","handoff","approval_late","handoff_late")})
    counts["late"] = sum(p["days"] > 0 for p in states)
    known = counts["done"] + counts["open"]
    counts["percent"] = round(100 * counts["done"] / known) if known else None
    return counts


def explain(data, text):
    groups = [g for g in data["groups"] if g["team"] in text] or data["groups"]
    rows = [r for g in groups for r in g["rows"]]
    totals = summarize(rows)
    lines = [f"조회한 문서 {len(rows)}건 중 완료 {totals['done']}건, 미처리 {totals['open']}건, "
             f"기한 경과 {totals['late']}건입니다. 승인 지연 {totals['approval_late']}건, 인계 지연 {totals['handoff_late']}건입니다."]
    if totals["unknown"] or totals["excluded"]:
        lines.append(f"상태 미확인 {totals['unknown']}건과 중지·취소 {totals['excluded']}건은 완료율에서 제외했습니다.")
    candidates = [r for r in rows if r["progress"]["state"] == "open"]
    if "승인" in text and "인계" not in text:
        candidates = [r for r in candidates if r["progress"]["approval"]]
    if "인계" in text and "승인" not in text:
        candidates = [r for r in candidates if r["progress"]["handoff"]]
    for row in sorted(candidates, key=lambda r:-r["progress"]["days"])[:3]:
        p = row["progress"]
        delay = f" · {p['days']}일 경과" if p["days"] else ""
        lines.append(f"{row['team']} · {row['number']}{delay} → {p['action']}" +
                     ("" if row["can_open"] else " (목록만)"))
    if data["tasks_limited"] or any(g["notice"] or g["more"] for g in groups):
        lines.append("현재 페이지에서 확인된 문서와 배정 기록만 집계했습니다.")
    return "\n".join(lines)
