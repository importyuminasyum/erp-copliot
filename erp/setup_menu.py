"""ERPNext 안에 'ERP Copilot' 메뉴를 만든다 (다시 실행해도 안전).

어디에 생기나:
  1) ERPNext 왼쪽 레일의 'Quality(품질)' 메뉴 아래 'ERP Copilot' 묶음
  2) ERP Copilot 전용 페이지 /desk/erp-copilot (자체 왼쪽 메뉴 포함)
메뉴 내용:
  - 시각화: 영향 연결, BOM 트리
  - AI 에이전트: 성적서 검사, 변경 요청, 감사 기록
  - ERPNext 원본 자료: LOT(Batch), 품질검사, BOM, 추적 리포트

메뉴의 링크는 ERP Copilot 화면 주소(COPILOT_URL, 기본 http://localhost:5173)로 갑니다.

    python erp/setup_menu.py
"""
import json
import os

import requests
from dotenv import load_dotenv

load_dotenv()
URL = os.environ.get("ERP_URL", "http://localhost:8080").rstrip("/")
APP = os.environ.get("COPILOT_URL", "http://localhost:5173").rstrip("/")
NAME = "ERP Copilot"
MODULE = NAME  # v16은 데스크 아이콘 → 모듈 → 사이드바 순으로 찾아가므로 전용 모듈을 만든다

s = requests.Session()
s.trust_env = False


def login():
    r = s.post(f"{URL}/api/method/login", data={"usr": os.environ.get("ERP_USER", "Administrator"),
                                                "pwd": os.environ["ERP_PASSWORD"]})
    r.raise_for_status()


def upsert(doctype: str, name: str, doc: dict):
    path = f"{URL}/api/resource/{doctype}/{requests.utils.quote(name)}"
    if s.get(path).status_code == 200:
        r = s.put(path, json=doc)
    else:
        r = s.post(f"{URL}/api/resource/{doctype}", json={"name": name, **doc})
    if r.status_code != 200:
        raise SystemExit(f"{doctype} {name} 실패 ({r.status_code}): {r.text[:300]}")
    print(f"  ✓ {doctype}: {name}")


# 화면(frontend)의 개발용 영역 색과 같게: 시각화=파랑, AI 에이전트=보라, 승인·기록=주황, 평가=초록
VIEWS = [
    ("시각화", [("품질 현황", "home", "layout-dashboard"), ("영향 연결", "impact", "git-fork"), ("공급사 품질 이력", "quality", "bar-chart"), ("BOM 트리", "bom", "list-tree")]),
    ("AI 에이전트", [("성적서 검사", "agent", "file-search")]),
    ("승인·기록", [("변경 요청", "requests", "check-check"), ("감사 기록", "audit", "history")]),
    ("평가", [("AI 정확도", "accuracy", "gauge")]),
]
COLORS = {"시각화": "Blue", "AI 에이전트": "Purple", "승인·기록": "Orange", "평가": "Green"}
ERP_LINKS = [("LOT (Batch)", "DocType", "Batch", "package"),
             ("품질검사", "DocType", "Quality Inspection", "clipboard-check"),
             ("BOM", "DocType", "BOM", "layers"),
             ("LOT 추적 리포트", "Report", "Serial No and Batch Traceability", "route")]


BLOCK = "ERP Copilot 메뉴"
HEX = {"Blue": ("#2563eb", "#eff6ff"), "Purple": ("#7c3aed", "#f5f3ff"), "Orange": ("#d97706", "#fffbeb"), "Green": ("#059669", "#ecfdf5")}


def html_block():
    """ERPNext 페이지 안에 색 카드로 된 메뉴 (화면의 개발용 영역 색과 같음)."""
    cards = []
    for group, items in VIEWS:
        fg, bg = HEX[COLORS[group]]
        links = "".join(f'<a href="{APP}/#/{page}" target="_blank">{label} ↗</a>' for label, page, _ in items)
        cards.append(f'<div class="ec-card" style="border-color:{fg};background:{bg}"><div class="ec-head" style="color:{fg}">'
                     f'<span class="ec-dot" style="background:{fg}"></span>{group}</div>{links}</div>')
    html = ('<div class="ec-wrap"><div class="ec-tag">우리 프로젝트가 추가한 기능 · ERPNext 기본 기능 아님</div>'
            f'<div class="ec-grid">{"".join(cards)}</div></div>')
    style = (".ec-wrap{font-family:inherit}.ec-tag{display:inline-block;font-size:12px;font-weight:600;color:#6d28d9;"
             "border:1px dashed #a78bfa;border-radius:999px;padding:2px 10px;margin-bottom:12px}"
             ".ec-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}"
             ".ec-card{border:1px solid;border-top-width:4px;border-radius:8px;padding:12px 14px;display:flex;flex-direction:column;gap:6px}"
             ".ec-head{font-weight:700;font-size:13px;display:flex;align-items:center;gap:6px;margin-bottom:2px}"
             ".ec-dot{width:8px;height:8px;border-radius:50%;display:inline-block}"
             ".ec-card a{color:#0f172a;text-decoration:none;font-size:14px}.ec-card a:hover{text-decoration:underline}")
    path = f"{URL}/api/resource/Custom HTML Block/{requests.utils.quote(BLOCK)}"
    doc = {"html": html, "style": style, "private": 0}
    r = s.put(path, json=doc) if s.get(path).status_code == 200 else s.post(
        f"{URL}/api/resource/Custom HTML Block", json={"__newname": BLOCK, **doc})
    if r.status_code != 200:
        print(f"  ! 색 카드 메뉴 실패 ({r.status_code}) — 글자 메뉴는 그대로 있음")
        return False
    print(f"  ✓ Custom HTML Block: {BLOCK}")
    return True


def workspace():
    blocks = [{"id": "h0", "type": "header", "data": {"text": "<span class=\"h4\"><b>ERP Copilot</b></span>", "col": 12}},
              {"id": "p0", "type": "paragraph", "data": {"text": "<b>우리 프로젝트가 ERPNext에 추가한 기능</b>입니다 (ERPNext 기본 기능 아님). AI가 품질 문서를 읽고 ERP 데이터로 영향 범위를 찾고, ERP 변경은 사람이 승인한 것만 반영됩니다.", "col": 12}}]
    has_block = html_block()
    if has_block:
        blocks.append({"id": "cb0", "type": "custom_block", "data": {"custom_block_name": BLOCK, "col": 12}})
    shortcuts = []
    for group, items in VIEWS:
        if not has_block:  # 색 카드가 안 되면 기본 바로가기로
            blocks.append({"id": f"h-{group}", "type": "header", "data": {"text": f"<span class=\"h5\"><b>{group}</b></span>", "col": 12}})
        for label, page, _ in items:
            shortcuts.append({"type": "URL", "url": f"{APP}/#/{page}", "label": label, "color": COLORS[group]})
            if not has_block:
                blocks.append({"id": f"s-{page}", "type": "shortcut", "data": {"shortcut_name": label, "col": 4}})
    upsert("Workspace", NAME, {"label": NAME, "title": NAME, "public": 1, "icon": "sparkles", "module": MODULE,
                               "content": json.dumps(blocks, ensure_ascii=False), "shortcuts": shortcuts,
                               "custom_blocks": [{"custom_block_name": BLOCK, "label": BLOCK}] if has_block else []})


def module():
    upsert("Module Def", NAME, {"module_name": NAME, "app_name": "erpnext", "custom": 1})


def sidebar():
    """v16.6x의 새 사이드바(Sidebar). 예전 Workspace Sidebar는 읽기 전용 보관본이 됨."""
    def link(label, item_type, icon, **kw):
        return {"type": "Link", "label": label, "item_type": item_type, "link_type": item_type, "icon": icon,
                "added": 1, **kw}  # added=1: 사이트에서 새로 더한 항목

    def section(label):
        return {"type": "Section Break", "label": label, "item_type": "Section", "collapsible": 1, "indent": 1, "added": 1}

    items = [{"type": "Link", "label": "홈", "item_type": "Workspace", "link_type": "Workspace", "icon": "house",
              "link_doctype": "Workspace", "link_to": NAME}]
    for group, links in VIEWS:
        items.append(section(group))
        items += [link(label, "URL", icon, url=f"{APP}/#/{page}", child=1, open_in_new_tab=1) for label, page, icon in links]
    items.append(section("ERPNext 원본 자료"))
    items += [link(label, lt, icon, link_doctype=lt, link_to=to, child=1) for label, lt, to, icon in ERP_LINKS]
    # 새 사이드바 본체(Sidebar)는 개발자 모드에서만 만들 수 있어서, 사이트용 덧씌우기(Custom Sidebar)로 넣는다
    found = s.get(f"{URL}/api/resource/Custom Sidebar", params={"filters": json.dumps([["module", "=", NAME]])}).json().get("data", [])
    doc = {"module": NAME, "label": NAME, "header_icon": "sparkles", "sidebar_items": items}
    r = (s.put(f"{URL}/api/resource/Custom Sidebar/{found[0]['name']}", json=doc) if found
         else s.post(f"{URL}/api/resource/Custom Sidebar", json=doc))
    if r.status_code != 200:
        raise SystemExit(f"Custom Sidebar 실패 ({r.status_code}): {r.text[:400]}")
    print("  ✓ Custom Sidebar:", NAME)


def quality_entry():
    """ERPNext 왼쪽 레일의 '품질(Quality)' 메뉴 맨 아래에 ERP Copilot 바로가기를 더한다."""
    items = [
        {"type": "Section Break", "label": "ERP Copilot · 우리가 추가한 기능", "item_type": "Section", "collapsible": 1, "indent": 1, "added": 1},
        {"type": "Link", "label": "ERP Copilot 홈", "item_type": "Workspace", "link_type": "Workspace", "icon": "sparkles",
         "link_doctype": "Workspace", "link_to": NAME, "child": 1, "added": 1},
    ] + [{"type": "Link", "label": label, "item_type": "URL", "link_type": "URL", "icon": icon, "url": f"{APP}/#/{page}",
          "child": 1, "open_in_new_tab": 1, "added": 1}
         for _, links in VIEWS for label, page, icon in links]
    found = s.get(f"{URL}/api/resource/Custom Sidebar", params={"filters": json.dumps([["sidebar", "=", "Quality"]])}).json().get("data", [])
    doc = {"sidebar": "Quality", "module": "Quality Management", "sidebar_items": items}
    r = (s.put(f"{URL}/api/resource/Custom Sidebar/{found[0]['name']}", json=doc) if found
         else s.post(f"{URL}/api/resource/Custom Sidebar", json=doc))
    if r.status_code != 200:
        print(f"  ! 품질 메뉴에 바로가기 추가 실패 ({r.status_code}) — ERP Copilot 페이지는 /desk/erp-copilot 로 열 수 있음")
        return
    print("  ✓ 품질(Quality) 메뉴에 ERP Copilot 바로가기")


if __name__ == "__main__":
    print(f"ERPNext 메뉴 만들기 → 링크 대상 {APP}")
    login()
    module()
    workspace()
    sidebar()
    quality_entry()
    s.post(f"{URL}/api/method/frappe.sessions.clear")  # 메뉴 캐시 비우기
    print(f"끝. ERPNext 왼쪽 'Quality' 메뉴 아래 ERP Copilot, 또는 {URL}/desk/erp-copilot")
