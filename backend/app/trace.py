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


def output_units(graph: dict) -> list[dict]:
    """분기 깊이와 무관하게 출하된 시리얼과 후속 조립에 쓰이지 않은 제품을 고른다."""
    units = [n for n in graph["nodes"] if n["kind"] == "unit"]
    consumed = {e["source"] for e in graph["edges"] if e["target"].startswith("unit:")}
    # 같은 품번의 다른 시리얼이 후속 조립에 투입된 경우 남은 중간품을 완제품으로 세지 않는다.
    components = {n["item_code"] for n in units if n["id"] in consumed}
    return [n for n in units if n.get("shipped") or n.get("shipping_status") == "restricted"
            or n["item_code"] not in components and n["id"] not in consumed]


def build_impact(rows: list[dict], batch_no: str, item_code: str) -> dict:
    nodes: dict[str, dict] = {}
    edges: set[tuple[str, str]] = set()
    lot_id = f"lot:{batch_no}"
    nodes[lot_id] = {"id": lot_id, "kind": "lot", "label": batch_no, "item_code": item_code}

    conflicts = set()
    by_ref: dict[str, list[dict]] = {}
    for row in rows:
        if (not row or row.get("docstatus", 1) != 1 or not row.get("item_code")
                or not row.get("reference_name") or not _key(row)):
            continue
        by_ref.setdefault(row["reference_name"], []).append(row)

    def split(group):
        se = [r for r in group if r.get("reference_doctype") == "Stock Entry"]
        return ([r for r in se if (r.get("qty") or 0) > 0], [r for r in se if (r.get("qty") or 0) < 0],
                [r for r in group if r.get("reference_doctype") == "Delivery Note"
                 and not r.get("is_return") and (r.get("qty") is None or r["qty"] < 0)])

    # 1단계: 만들어진 것(모듈·로봇)을 모두 노드로
    for ref, group in by_ref.items():
        for p in split(group)[0]:
            pid = f"unit:{_key(p)}"
            if pid in nodes and (nodes[pid]["made_by"] != ref or nodes[pid]["item_code"] != p["item_code"]):
                conflicts.add(pid)
            nodes.setdefault(pid, {
                "id": pid, "kind": "unit", "label": _key(p), "item_code": p["item_code"],
                "item_name": p.get("item_name"), "made_at": p.get("posting_datetime"), "made_by": ref,
                "warehouse": p.get("warehouse"), "shipping_status": "none",
            })

    # 2단계: 연결선 (사용된 것 → 만들어진 것, 로봇 → 고객)
    for ref, group in by_ref.items():
        produced, consumed, shipped = split(group)
        for p in produced:
            for c in consumed:
                src = lot_id if (c.get("batch_no") == batch_no and not c.get("serial_no")) else f"unit:{_key(c)}"
                dst = f"unit:{_key(p)}"
                if src == dst:
                    conflicts.add(dst)
                elif src in nodes and nodes[src]["item_code"] == c["item_code"]:
                    edges.add((src, dst))
        for sh in shipped:
            uid = f"unit:{_key(sh)}"
            cust = sh.get("customer") or "고객 미상"
            cid = f"customer:{cust}"
            nodes.setdefault(cid, {"id": cid, "kind": "customer", "label": cust})
            if uid in nodes and nodes[uid]["item_code"] == sh["item_code"]:
                previous = nodes[uid].get("shipped")
                if previous and (previous["delivery_note"], previous["customer"]) != (ref, cust):
                    conflicts.add(uid)
                nodes[uid]["shipping_status"] = "shipped"
                nodes[uid]["shipped"] = {"delivery_note": ref, "date": sh.get("posting_datetime"), "customer": cust}
                edges.add((uid, cid))

    # 단계 번호: LOT=0, 그 다음 만들어진 것=1, ... 고객은 마지막 단계
    level = _levels(lot_id, edges)
    # 리포트에 함께 나온 행이라도 LOT부터 이어지는 이동 기록이 없으면 영향 범위에서 제외한다.
    if conflicts.intersection(level):
        raise TraceConflict("같은 시리얼의 생산·출하 이력이 겹쳐 경로를 확정할 수 없습니다. 재작업·반품 전표를 확인하세요.")
    linked = set(level)
    linked.update(b for a, b in edges if a in level and b.startswith("customer:"))
    nodes = {key: node for key, node in nodes.items() if key in linked}
    edges = {(a, b) for a, b in edges if a in linked and b in linked}
    max_level = max(level.values()) if level else 0
    for nid, n in nodes.items():
        n["level"] = max_level + 1 if n["kind"] == "customer" else level.get(nid, 1)

    units = [n for n in nodes.values() if n["kind"] == "unit"]
    graph = {
        "batch_no": batch_no,
        "item_code": item_code,
        "nodes": sorted(nodes.values(), key=lambda n: (n["level"], n["label"])),
        "edges": [{"source": a, "target": b} for a, b in sorted(edges)],
    }
    finished = output_units(graph)
    graph["summary"] = {
        "intermediate": len(units) - len(finished),
        "finished": len(finished),
        "shipped": sum(bool(n.get("shipped")) for n in finished),
        "customers": sum(n["kind"] == "customer" for n in nodes.values()),
    }
    return graph


def summarize(g: dict) -> dict:
    """그래프 → 로봇별(출하 고객, 들어간 모듈) 요약 + 아직 로봇에 안 들어간 모듈."""
    units = [n for n in g["nodes"] if n["kind"] == "unit"]

    def parents(nid: str) -> list[str]:
        return [e["source"].split(":", 1)[1] for e in g["edges"] if e["target"] == nid and e["source"].startswith("unit:")]

    robots = output_units(g)
    used = {m for r in units for m in parents(r["id"])}
    return {
        "summary": g["summary"],
        "robots": [{"serial": r["label"], "shipped_to": (r.get("shipped") or {}).get("customer"),
                    "modules": parents(r["id"]),
                    **({"shipping_status": "restricted"} if r.get("shipping_status") == "restricted" else {})}
                   for r in robots],
        "loose_modules": [n["label"] for n in units if n["label"] not in used and n not in robots],
    }
