"""부서 업무에서 현재 ERP 세션으로 확인한 문서만 표시하기 위한 공통 규칙."""
from ..erp import ERPPermissionError


def step(kind, label, number=None, *, state="confirmed", facts=(), action="", via=""):
    if state not in {"confirmed", "attention", "limited", "unknown"}:
        raise ValueError("업무 단계 상태를 확인하세요.")
    return {"kind": kind, "label": label, "number": None if state == "limited" else number,
            "state": state, "facts": [str(f) for f in facts if f], "action": action, "via": via}


def valid_number(name):
    return (isinstance(name, str) and 0 < len(name) <= 140 and name == name.strip()
            and name not in (".", "..") and name.isprintable()
            and not any(c in name for c in "/\\?#%"))


def read(erp, doctype, name):
    """(권한이 있는 원본 또는 None, 접근 제한 여부). 통신 오류는 누락으로 처리하지 않는다."""
    if not valid_number(name):
        return None, bool(name)
    try:
        doc = erp.get_doc(doctype, name)
    except ERPPermissionError:
        return None, True
    except KeyError:
        return None, False
    if not isinstance(doc, dict) or doc.get("name") != name or doc.get("doctype", doctype) != doctype:
        return None, True
    return doc, False


def related(erp, doctype, filters, limit=6):
    """목록과 상세 조회 모두 통과한 문서만 사용한다. 부분 조회는 전체 합계의 근거가 아니다."""
    if not filters:
        return [], True
    try:
        rows = erp.get_list(doctype, filters=filters, fields=["name"], limit=limit + 1)
    except ERPPermissionError:
        return [], True
    except KeyError:
        return [], False
    docs = []
    seen = set()
    limited = len(rows) > limit
    for row in rows[:limit]:
        name = row.get("name")
        if name in seen:
            continue
        seen.add(name)
        doc, denied = read(erp, doctype, name)
        if doc is not None:
            docs.append(doc)
        limited |= denied or doc is None
    return docs, limited
