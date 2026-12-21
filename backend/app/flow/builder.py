"""조립: 어댑터가 모은 사실(facts) → 화면이 그리는 업무 흐름. ERP 이름을 모른다.

facts 모양 (어댑터가 채움, 없는 칸은 빈 목록):
  erp, lot{id,item_code,disabled,qty}, impact(trace.build_impact 결과),
  receipts[{number,date,supplier,status,url,order{number,date,url,request{number,date,url}|None}|None}],
  inspections[{number,date,result,url,receipt,files[{name,url}],standard{number,url}|None}],
  productions{번호: {date,url,order}}, deliveries{번호: {date,customer,url,order}},
  claims[{number,date,serial,customer,status,url}], visits[{number,date,status,url,claim,serial}],
  nonconformances[{number,date,status,subject,url}], corrective_actions[{number,date,status,url,note,nonconformance|mentions}],
  design_files[{kind: drawing|design_change, name, url, item_code, attached_to, mentions[서류 번호], lots[본문의 LOT]}],
  (작업 지시 order.sales_order, 출하 order.files[{name,url}] = 수주에 붙은 고객 요구 사양서)
  unsupported[공통 종류] — 이 ERP에서 조회할 수 없었던 서류
"""
from datetime import date

from . import model as M
from .engineering import build_register, identity

ANCHOR = "stage:material"  # LOT 자체 (약한 연결이 가리키는 곳)


def _day(v) -> str | None:
    return str(v)[:10] if v else None


def _group_label(nums: list[str]) -> str:
    return nums[0] if len(nums) == 1 else f"{nums[0]} 외 {len(nums) - 1}건"


def verified_failures(cr: dict, lot: dict) -> list[dict]:
    """화면과 권장 조치에 같은 판정 근거를 사용한다."""
    if (cr.get("kind") != "lot_block" or cr.get("target") != f"Batch/{lot['id']}"
            or cr.get("status") not in ("대기", "승인·반영", "부분 반영", "반영 확인 필요")):
        return []
    evidence = cr.get("evidence") or {}
    item = (evidence.get("document") or {}).get("item_code")
    if item and item != lot.get("item_code"):
        return []
    if not (evidence.get("cross_check") or {}).get("agree", True):
        return []
    return [c for c in evidence.get("failed_checks", []) if c.get("grounded") and c.get("pass") is False]


def build_flow(facts: dict, change_requests: list[dict] | None = None, actions: list[dict] | None = None) -> dict:
    lot = facts["lot"]
    impact = facts.get("impact") or {"nodes": [], "edges": []}
    docs: dict[str, dict] = {}
    links: list[dict] = []

    def add(d: dict) -> str:
        docs.setdefault(d["id"], d)
        return d["id"]

    # ---- 물건 흐름 단계: 공급사 → 자재 LOT → (만들어진 것 단계별) → 고객
    units = [n for n in impact["nodes"] if n["kind"] == "unit"]
    levels = sorted({n["level"] for n in units})
    stages = [{"id": "supplier", "label": "공급사",
               "items": sorted({r["supplier"] for r in facts.get("receipts", []) if r.get("supplier")})},
              {"id": "material", "label": "자재 LOT", "items": [lot["id"]],
               "detail": f"{lot.get('item_code') or ''}" + (f" · 재고 {lot['qty']:g}개" if lot.get("qty") is not None else ""),
               "blocked": bool(lot.get("disabled"))}]
    for lv in levels:
        group = sorted((n for n in units if n["level"] == lv), key=lambda n: n["label"])
        stages.append({"id": f"level{lv}", "label": group[0].get("item_name") or group[0]["item_code"],
                       "items": [n["label"] for n in group]})
    stages.append({"id": "customer", "label": "고객",
                   "items": sorted(n["label"] for n in impact["nodes"] if n["kind"] == "customer")})

    # ---- 구매·자재: 발주서 → 입고
    receipt_ids: dict[str, str] = {}
    for r in facts.get("receipts", []):
        rid = add(M.doc("receipt", "material", r["number"], date=_day(r.get("date")), status=r.get("status"),
                        url=r.get("url"), note=r.get("supplier"), value=r.get("value")))
        receipt_ids[r["number"]] = rid
        if r.get("order"):
            o = r["order"]
            oid = add(M.doc("purchase_order", "supplier", o["number"], date=_day(o.get("date")), url=o.get("url"),
                            value=o.get("value")))
            links.append(M.link(oid, rid, "link"))
            if o.get("request"):
                q = o["request"]
                mid = add(M.doc("material_request", "supplier", q["number"], date=_day(q.get("date")), url=q.get("url"),
                                value=q.get("value")))
                links.append(M.link(mid, oid, "link"))

    # ---- 품질: 입고 검사 (+ 붙은 공급사 성적서)
    for q in facts.get("inspections", []):
        qid = add(M.doc("incoming_inspection", "material", q["number"], date=_day(q.get("date")),
                        status=q.get("result"), url=q.get("url"), value=q.get("value")))
        src = receipt_ids.get(q.get("receipt") or "")
        if src:
            links.append(M.link(src, qid, "link"))
        else:
            links.append(M.link(ANCHOR, qid, "lot"))
        if q.get("standard"):
            sid = add(M.doc("inspection_standard", "material", q["standard"]["number"], url=q["standard"].get("url")))
            links.append(M.link(sid, qid, "link"))
        for f in q.get("files", []):
            fid = add(M.doc("supplier_cert", "material", f["name"], where="erp_file", url=f.get("url")))
            links.append(M.link(fid, qid, "attachment"))

    # ---- 생산: 단계마다 생산 실적 묶음 (+ 작업 지시)
    prev = list(receipt_ids.values()) or [ANCHOR]
    prods = facts.get("productions", {})
    so_to_wo: list[tuple[str, str]] = []  # (수주 번호, 작업 지시 카드) — 수주 카드는 아래에서 만들어짐
    for i, lv in enumerate(levels):
        group = [n for n in units if n["level"] == lv]
        nums = sorted({n["made_by"] for n in group if n.get("made_by")})
        if not nums:
            continue
        first = prods.get(nums[0], {})
        pid = add(M.doc("production", f"level{lv}", _group_label(nums), numbers=nums,
                        date=_day(first.get("date") or group[0].get("made_at")), url=first.get("url"),
                        note=f"{stages[2 + i]['label']} {len(group)}개"))
        for p in prev:
            links.append(M.link(p, pid, "lot" if i == 0 else "serial"))
        prev = [pid]
        orders = {}
        for n in nums:
            o = (prods.get(n) or {}).get("order")
            if o:
                orders[o["number"]] = o
        if orders:
            onums = sorted(orders)
            wid = add(M.doc("work_order", f"level{lv}", _group_label(onums), numbers=onums,
                            date=_day(orders[onums[0]].get("date")), url=orders[onums[0]].get("url"),
                            value=orders[onums[0]].get("value")))
            links.append(M.link(wid, pid, "link"))
            for o in orders.values():
                if o.get("sales_order"):
                    so_to_wo.append((o["sales_order"], wid))

    # ---- 영업·서비스: 출하 (+ 수주), 고객 클레임
    shipped: dict[str, list[dict]] = {}
    for n in units:
        if n.get("shipped"):
            shipped.setdefault(n["shipped"]["delivery_note"], []).append(n)
    dels = facts.get("deliveries", {})
    serial_to_dn: dict[str, str] = {}
    so_ids: dict[str, str] = {}
    for dn, group in sorted(shipped.items()):
        info = dels.get(dn, {})
        serials = sorted(n["label"] for n in group)
        cust = info.get("customer") or group[0]["shipped"].get("customer")
        did = add(M.doc("delivery", "customer", dn, date=_day(info.get("date") or group[0]["shipped"].get("date")),
                        url=info.get("url"), note=f"{', '.join(serials)} → {cust}"))
        for p in prev:
            links.append(M.link(p, did, "serial"))
        for s in serials:
            serial_to_dn[s] = did
        if info.get("order"):
            o = info["order"]
            sid = add(M.doc("sales_order", "customer", o["number"], date=_day(o.get("date")), url=o.get("url"),
                            value=o.get("value")))
            links.append(M.link(sid, did, "link"))
            so_ids[o["number"]] = sid
            for f in o.get("files", []):
                fid = add(M.doc(f.get("kind","customer_spec"), "customer", f["name"], where="erp_file", url=f.get("url")))
                if f.get("item_code"):
                    docs[fid]["item_code"] = f["item_code"]
                links.append(M.link(fid, sid, "attachment"))
    claim_ids: dict[str, str] = {}
    for c in facts.get("claims", []):
        cid = add(M.doc("customer_claim", "customer", c["number"], date=_day(c.get("date")), status=c.get("status"),
                        url=c.get("url"), note=f"{c.get('serial')} · {c.get('customer') or ''}".strip(" ·"),
                        value=c.get("value")))
        docs[cid]["serial"] = c.get("serial")
        claim_ids[c["number"]] = cid
        links.append(M.link(serial_to_dn.get(c.get("serial") or "", ANCHOR), cid, "serial"))
    visit_of_serial: dict[str, str] = {}
    for v in facts.get("visits", []):
        vid = add(M.doc("maintenance_visit", "customer", v["number"], date=_day(v.get("date")), status=v.get("status"),
                        url=v.get("url"), note=v.get("serial"), value=v.get("value")))
        if v.get("serial"):
            visit_of_serial[v["serial"]] = vid
        if v.get("claim") in claim_ids:
            links.append(M.link(claim_ids[v["claim"]], vid, "link"))
        else:
            links.append(M.link(serial_to_dn.get(v.get("serial") or "", ANCHOR), vid, "serial"))

    # ---- 품질: 부적합 보고 (LOT·시리얼은 본문 글자로만 이어짐) → 시정 조치
    nc_ids: dict[str, str] = {}
    for nc in facts.get("nonconformances", []):
        nid = add(M.doc("nonconformance", "material", nc["number"], date=_day(nc.get("date")),
                        status=nc.get("status"), url=nc.get("url"), note=nc.get("subject")))
        nc_ids[nc["number"]] = nid
        subject = nc.get("subject") or ""
        src = next((vid for ser, vid in visit_of_serial.items() if ser in subject), ANCHOR)
        links.append(M.link(src, nid, "text"))
    for a in facts.get("corrective_actions", []):
        aid = add(M.doc("corrective_action", "material", a["number"], date=_day(a.get("date")),
                        status=a.get("status"), url=a.get("url"), note=a.get("note")))
        if a.get("nonconformance") in nc_ids:  # 링크 칸이 있는 ERP
            links.append(M.link(nc_ids[a["nonconformance"]], aid, "link"))
        elif a.get("mentions") in nc_ids:  # 본문에 부적합 번호만 적힌 경우 (ERPNext)
            links.append(M.link(nc_ids[a["mentions"]], aid, "text"))

    # ---- 설계·생산기술: 품목·BOM에 붙은 도면·설계 변경 → 그 품목을 만든 생산(또는 입고)
    stage_of_item = {lot.get("item_code"): "material"}
    for st in stages:
        if st["id"].startswith("level"):
            lv = int(st["id"][5:])
            for n in units:
                if n["level"] == lv:
                    stage_of_item.setdefault(n["item_code"], st["id"])
    mentioned: list[tuple[str, list[str]]] = []
    for f in facts.get("design_files", []):
        if f.get("lots") and lot["id"] not in f["lots"]:
            continue  # 본문에 다른 LOT만 적힌 문서 = 그 LOT 전용 (예: 특정 LOT 클레임으로 낸 설계 변경)
        stage = stage_of_item.get(f.get("item_code"), "material")
        fid = add(M.doc(f["kind"], stage, f["name"], where="erp_file", url=f.get("url"), note=f.get("attached_to")))
        docs[fid]["item_code"] = f.get("item_code")
        mentioned.append((fid, f.get("mentions") or []))
        target = next((d["id"] for d in docs.values() if d["stage"] == stage and d["kind"] in ("production", "receipt")), None)
        if target:
            links.append(M.link(fid, target, "item"))

    # ---- Copilot: 재검사 성적서(ERP 밖) → AI가 LOT를 읽음 → 변경 요청(사람 승인)
    for cr in change_requests or []:
        ev = (cr.get("evidence") or {}).get("document") or {}
        rid = add(M.doc("recheck_report", "material", ev.get("doc_no") or ev.get("file") or "재검사 성적서",
                        date=_day(ev.get("inspected_at")), where="outside", note=ev.get("file"),
                        url=f"/agent/runs/{cr['run_id']}/document" if cr.get("run_id") else None))
        failed = verified_failures(cr, lot)
        if failed:
            docs[rid]["status"] = "불합격"
            docs[rid]["value"] = " · ".join(dict.fromkeys(c["reason"] for c in failed if c.get("reason"))) or None
        links.append(M.link(rid, ANCHOR, "ai"))
        crid = add(M.doc("change_request", "material", f"#{cr['id']}", date=_day(cr.get("created_at")),
                         status=cr.get("status"), where="copilot", note=cr.get("title")))
        links.append(M.link(rid, crid, "link"))

    # ---- 나중에 이을 수 있는 연결 (모든 카드가 생긴 뒤)
    for so_no, wid in so_to_wo:  # 수주 → 작업 지시 (링크 칸)
        if so_no in so_ids:
            links.append(M.link(so_ids[so_no], wid, "link"))
    by_number = {n: d["id"] for d in docs.values() for n in d["numbers"]}
    for d in docs.values():
        if d["kind"] in ("engineering_request","design_change"):
            ref = identity(d["number"])
            if ref:
                d["reference"] = ref
                by_number[ref] = d["id"]
    for fid, nums in mentioned:  # 설계 문서 본문에 적힌 서류 번호 (설계 쪽엔 연결 칸이 없음 → 약한 연결)
        for n in nums:
            src = ANCHOR if n == lot["id"] else by_number.get(n)
            if src and src != fid:
                links.append(M.link(src, fid, "text"))

    # ---- 빠진 서류: 보통 있어야 하는데 이 LOT에서 못 찾은 것
    present = {d["kind"] for d in docs.values()}
    unsupported = set(facts.get("unsupported", []))
    why = {
        "drawing": "품목에 도면 파일이 붙어 있지 않아요",
        "material_request": "발주서의 구매 요청 칸이 비어 있어요" if "purchase_order" in present else "발주서가 없어 구매 요청까지 이어 갈 수 없어요",
        "inspection_standard": "입고 검사에 검사 기준이 지정돼 있지 않아요",
        "purchase_order": "입고 서류의 발주서 칸이 비어 있어요",
        "supplier_cert": "입고 검사에 공급사 성적서 파일이 붙어 있지 않아요",
        "work_order": "생산 서류의 작업 지시 칸이 비어 있어요",
        "sales_order": "출하 서류의 수주 칸이 비어 있어요",
    }
    unavailable = [{"kind": k, "label": M.KINDS[k][0]} for k in sorted(unsupported) if k in M.KINDS]
    missing = []
    for k in M.EXPECTED:
        if k in present or k in unsupported:
            continue
        label, dept = M.KINDS[k]
        reason = why.get(k, "이 LOT와 이어진 서류를 찾지 못했어요")
        missing.append({"kind": k, "label": label, "dept": dept, "why": reason})

    # 같은 연결이 여러 번 생기지 않게
    seen, uniq = set(), []
    for l in links:
        key = (l["source"], l["target"], l["via"])
        if key not in seen:
            seen.add(key)
            uniq.append(l)

    out_docs = list(docs.values())
    places = facts.get("places") or {}
    for d in out_docs:
        d["place"] = places.get(d["kind"])

    # 단계 머리: 날짜(그 단계 대표 서류의 가장 이른 날)와 앞 단계에서 걸린 날, 수량 흐름
    main = {"supplier": ("material_request", "purchase_order"), "material": ("receipt",), "customer": ("delivery",)}
    prev_day = None
    for st in stages:
        kinds = main.get(st["id"], ("production",))
        days = sorted(d["date"] for d in out_docs if d["stage"] == st["id"] and d["kind"] in kinds and d["date"])
        st["date"] = days[0] if days else None
        if st["date"] and prev_day:
            st["gap_days"] = (date.fromisoformat(st["date"]) - date.fromisoformat(prev_day)).days
        prev_day = st["date"] or prev_day
    quantities = [r.get("qty") for r in facts.get("receipts", [])]
    received = sum(quantities) if quantities and None not in quantities else None
    if received:
        stages[1]["detail"] = f"{lot.get('item_code') or ''} · 입고 {received:g}개" + (
            f" → 재고 {lot['qty']:g}개" if lot.get("qty") is not None else "")
    # 이미 조회한 추적 그래프에서 마지막 생산 단계의 출하처만 가져온다.
    # 출하 전표 한 장이 여러 제품을 포함할 수 있어 전표 수로 대수를 추정하지 않는다.
    final_level = levels[-1] if levels else None
    outputs = [
        {"id": unit["id"], "serial": unit["label"],
         "customer": (unit.get("shipped") or {}).get("customer"),
         "delivery": (unit.get("shipped") or {}).get("delivery_note")}
        for unit in units if unit["level"] == final_level
    ]
    return {
        "trace": {"nodes": impact["nodes"], "edges": impact["edges"]},
        "outputs": outputs,
        "engineering": build_register(facts, out_docs, units),
        "received_qty": received,
        "stock_qty": lot.get("qty"),
        "lot": lot["id"], "item_code": lot.get("item_code"), "erp": facts.get("erp"),
        "lot_blocked": bool(lot.get("disabled")),
        "depts": M.DEPTS, "stages": stages, "docs": out_docs, "links": uniq, "missing": missing,
        "unavailable": unavailable,
        "actions": actions or [],
        "summary": {
            "docs": sum(d["count"] for d in out_docs),
            "depts": len({d["dept"] for d in out_docs}),
            "strong": sum(1 for l in uniq if l["strength"] == "strong"),
            "weak": sum(1 for l in uniq if l["strength"] == "weak"),
            "missing": len(missing),
            "outside": sum(1 for d in out_docs if d["where"] in ("outside", "erp_file")),
        },
    }
