"""Optional end-to-end checks against the local showcase. No ERP writes."""
import sys
import httpx

BASE = "http://127.0.0.1:18350"
ROLES = {"buy": "구매", "design": "설계", "production": "생산", "sales": "영업",
         "quality": "품질", "manager": "품질", "lead": "생산"}


def verify(role, team):
    with httpx.Client(base_url=BASE + "/api/", timeout=60, trust_env=False,
                      headers={"Origin": BASE}) as c:
        setup = c.get("session/").raise_for_status().json()
        assert setup["mode"] == "showcase" and not setup["user"]
        c.headers.update({"X-CSRFToken":setup["csrf"]})
        login = c.post("session/", json={"key":role}).raise_for_status().json()
        c.headers.update({"X-CSRFToken":login["csrf"]})
        try:
            user = c.get("session/").raise_for_status().json()["user"]
            assert "시연 " + team in user["teams"] and user["erp_read_only"]
            assert c.get("summary/").raise_for_status().json()["total"] == 4229
            inbox = c.get("home/inbox/").raise_for_status().json()
            assert inbox["scope"] == "personal"
            listing = c.get("workcases/documents/", params={"team":team})
            if role == "quality":
                assert listing.status_code == 200 and not listing.json()["numbers"]
                assert listing.json()["count"] > 0
                assert c.post("agent/ask/", json={"question":"오늘 할 일"}).raise_for_status().json()["text"]
                print(role, "OK · 등록자 검사 목록 조회 · 상세 제한", flush=True)
                return
            page = listing.raise_for_status().json()
            assert page["numbers"], team
            ref = {"team":team, "number":page["numbers"][0]}
            flow = c.get("workcases/flow/", params=ref).raise_for_status().json()
            assert flow["number"] == ref["number"] and flow["steps"]
            assert all(not s["number"] for s in flow["steps"] if s["state"] == "limited")
            data = c.post("agent/ask/", json={**ref,"question":"다음 해야 할 일은?"}).raise_for_status().json()
            assert data["workcase"] == ref
            reply = c.post("agent/ask/", json={"question":"오늘 할 일"}).raise_for_status().json()
            assert reply["text"]
            print(role, "OK", [len(s["items"]) for s in inbox["sections"].values()],
                  "문서",len(page["numbers"]), "단계", len(flow["steps"]), flush=True)
            if role == "buy":
                step = flow["steps"][0]
                params = {**ref,"index":0,"kind":step["kind"],"step_number":step["number"]}
                print("구매 인쇄",c.get("workcases/original/", params=params).raise_for_status().status_code,flush=True)
                for target in ("영업","품질"):
                    response = c.get("workcases/documents/",params={"team":target})
                    assert response.status_code == 200 and not response.json()["numbers"]
                    assert response.json()["count"] > 0
                    print("구매 →",target,response.status_code,response.json()["count"],flush=True)
            if role == "manager":
                flow = c.get("batch/", params={"lot":"R-2412-03"}).raise_for_status().json()
                print("LOT documents:",len(flow["docs"]),"links:",len(flow["links"]),flush=True)
        finally:
            c.delete("session/").raise_for_status()
            assert c.get("summary/").status_code == 401


if __name__ == "__main__":
    for key in sys.argv[1:] or list(ROLES):
        verify(key, ROLES[key])
