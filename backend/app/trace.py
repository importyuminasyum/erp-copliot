"""ERPNext 추적 리포트 결과를 화면·에이전트가 쓰기 좋은 그래프로 정리한다.

리포트는 같은 로봇이 경로마다 반복되는 긴 표입니다. 여기서는 재고 이동 한 건(reference_name) 안에서
'사용된 것(qty<0) → 만들어진 것(qty>0)'을 연결선으로 보고, 출하(Delivery Note)는 '로봇 → 고객'으로 봅니다.
"""


from collections import defaultdict, deque


class TraceConflict(ValueError):
    """동일한 생산 단계의 반복을 후속 조립으로 단정할 수 없는 이력."""


def _levels(start, edges):
    outgoing = defaultdict(list)
    for a, b in edges:
        if not b.startswith("customer:"):
            outgoing[a].append(b)
    inbound = defaultdict(int)
    reachable = {start}
    todo = [start]
    for current in todo:
        for target in outgoing[current]:
            inbound[target] += 1
            if target not in reachable:
                reachable.add(target)
                todo.append(target)
    level, ready = {start: 0}, deque([start])
    visited = 0
    while ready:
        current = ready.popleft()
        visited += 1
        for target in outgoing[current]:
            level[target] = max(level.get(target, 0), level[current] + 1)
            inbound[target] -= 1
            if inbound[target] == 0:
                ready.append(target)
    if visited != len(reachable):
        raise TraceConflict("생산 이력에 순환 연결이 있어 경로를 확정할 수 없습니다. 재작업 전표를 확인하세요.")
    return level


def _key(row: dict) -> str | None:
    """행이 가리키는 대상: 시리얼이 있으면 시리얼, 없으면 LOT."""
    return row.get("serial_no") or row.get("batch_no")


def build_impact(rows: list[dict], batch_no: str, item_code: str) -> dict:
    nodes: dict[str, dict] = {}
    edges: set[tuple[str, str]] = set()
    lot_id = f"lot:{batch_no}"
    nodes[lot_id] = {"id": lot_id, "kind": "lot", "label": batch_no, "item_code": item_code}

    by_ref: dict[str, list[dict]] = {}
    for row in rows:
        if not row or not row.get("item_code") or not row.get("reference_name") or not _key(row):
            continue
        by_ref.setdefault(row["reference_name"], []).append(row)

    def split(group):
        se = [r for r in group if r.get("reference_doctype") == "Stock Entry"]
        return ([r for r in se if (r.get("qty") or 0) > 0], [r for r in se if (r.get("qty") or 0) < 0],
                [r for r in group if r.get("reference_doctype") == "Delivery Note"])

    # 1단계: 만들어진 것(모듈·로봇)을 모두 노드로
    for ref, group in by_ref.items():
        for p in split(group)[0]:
            pid = f"unit:{_key(p)}"
            nodes.setdefault(pid, {
                "id": pid, "kind": "unit", "label": _key(p), "item_code": p["item_code"],
                "item_name": p.get("item_name"), "made_at": p.get("posting_datetime"), "made_by": ref,
                "warehouse": p.get("warehouse"),
            })

    # 2단계: 연결선 (사용된 것 → 만들어진 것, 로봇 → 고객)
    for ref, group in by_ref.items():
        produced, consumed, shipped = split(group)
        for p in produced:
            for c in consumed:
                src = lot_id if (c.get("batch_no") == batch_no and not c.get("serial_no")) else f"unit:{_key(c)}"
                dst = f"unit:{_key(p)}"
                if src != dst and src in nodes and nodes[src]["item_code"] == c["item_code"]:
                    edges.add((src, dst))
        for sh in shipped:
            uid = f"unit:{_key(sh)}"
            cust = sh.get("customer") or "고객 미상"
            cid = f"customer:{cust}"
            nodes.setdefault(cid, {"id": cid, "kind": "customer", "label": cust})
            if uid in nodes and nodes[uid]["item_code"] == sh["item_code"]:
                nodes[uid]["shipped"] = {"delivery_note": ref, "date": sh.get("posting_datetime"), "customer": cust}
                edges.add((uid, cid))

    # 단계 번호: LOT=0, 그 다음 만들어진 것=1, ... 고객은 마지막 단계
    level = _levels(lot_id, edges)
    # 리포트에 함께 나온 행이라도 LOT부터 이어지는 이동 기록이 없으면 영향 범위에서 제외한다.
    linked = set(level)
    linked.update(b for a, b in edges if a in level and b.startswith("customer:"))
    nodes = {key: node for key, node in nodes.items() if key in linked}
    edges = {(a, b) for a, b in edges if a in linked and b in linked}
    max_level = max(level.values()) if level else 0
    for nid, n in nodes.items():
        n["level"] = max_level + 1 if n["kind"] == "customer" else level.get(nid, 1)

    units = [n for n in nodes.values() if n["kind"] == "unit"]
    leaf_items = {n["item_code"] for n in units if n["level"] == max_level}
    finished = [n for n in units if n["item_code"] in leaf_items or n.get("shipped")]
    return {
        "batch_no": batch_no,
        "item_code": item_code,
        "nodes": sorted(nodes.values(), key=lambda n: (n["level"], n["label"])),
        "edges": [{"source": a, "target": b} for a, b in sorted(edges)],
        "summary": {
            "intermediate": len(units) - len(finished),
            "finished": len(finished),
            "shipped": len([n for n in finished if n.get("shipped")]),
            "customers": len([n for n in nodes.values() if n["kind"] == "customer"]),
        },
    }


def summarize(g: dict) -> dict:
    """그래프 → 로봇별(출하 고객, 들어간 모듈) 요약 + 아직 로봇에 안 들어간 모듈."""
    units = [n for n in g["nodes"] if n["kind"] == "unit"]
    top = max((n["level"] for n in units), default=0)

    def parents(nid: str) -> list[str]:
        return [e["source"].split(":", 1)[1] for e in g["edges"] if e["target"] == nid and e["source"].startswith("unit:")]

    final_items = {n["item_code"] for n in units if n["level"] == top}
    robots = [n for n in units if n["item_code"] in final_items or n.get("shipped")]
    used = {m for r in units for m in parents(r["id"])}
    return {
        "summary": g["summary"],
        "robots": [{"serial": r["label"], "shipped_to": (r.get("shipped") or {}).get("customer"),
                    "modules": parents(r["id"])} for r in robots],
        "loose_modules": [n["label"] for n in units if n["label"] not in used and n not in robots],
    }
