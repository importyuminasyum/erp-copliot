"""Answer shipment questions with readable Delivery Notes, never with a model verdict."""
import re

from app.flow.workcase_model import valid_number
from . import drawings, shipments
from .events import record
from .product_erp import Access

TERM = re.compile(r"납품|납입|출하|출고|배송|인도완료|고객수령|고객인수|수령확인")
FOLLOW = re.compile(r"(?:그럼|그래서|다시|바로)?(?:어디서확인|어디서봐|어디에서확인|확인|조회|근거|출처|전표|증빙|찾아|보여|완료됐|했어|됐어)(?:할수있어|해봐|해|해줘|해요|돼|줘|해주세요|보여줘|알려줘|인가요|나요|야|요)?[?.!~]*$")
UNAVAILABLE = "품번이나 출하 전표를 현재 권한으로 확인할 수 없습니다. 영업 담당자에게 전표 확인을 요청하세요."


RECENT = re.compile(r"최근|최신|마지막|최종|방금")
ASSEMBLY = re.compile(r"(?:들어간|투입된|사용된|포함된|장착된|적용된)(?:완제품|제품)|완제품.*(?:고객|추적|생산이력)")


def match(compact, previous):
    if re.search("출하보류|배정업무|납품서대조|사용법|조회방법|검사절차|미처리문서", compact):
        return False
    return bool(TERM.search(compact) or ASSEMBLY.search(compact) or (previous and FOLLOW.fullmatch(compact))
                or re.fullmatch(r"조회해줘[?.!~]*", compact))


def notes(access, code):
    result = list({doc["name"]: shipments.receipt(doc) for doc, _ in shipments.deliveries(access, code)}.values())
    result.sort(key=lambda r:(r["date"], r["number"]), reverse=True)
    if not result:
        return [], UNAVAILABLE if access.limited else "열람 가능한 제출 출하 전표를 찾지 못했습니다. 미납품으로 단정할 수 없습니다."
    text = f"열람 가능한 제출 출하 전표 {len(result)}건이 있습니다. "
    text += "해당 품번의 출하 기록만 확인됩니다. 도면 버전 적용, 주문 전량 납품 및 고객 인수 완료 여부는 별도 확인이 필요합니다."
    if access.limited:
        text += " 권한 또는 조회 범위에 따라 일부 자료가 제외됐습니다."
    return result[:5], text


def latest(request):
    access = Access(request)
    rows = shipments.recent(access)
    data = {"source": "ERPNext · 최근 출하 전표", "deliveries": rows}
    if rows:
        first = rows[0]
        data["text"] = (f"최근 출하 품번은 {first['code']}입니다. {first['date']} · "
                        f"{first['customer'] or '고객 미기재'}\n제출된 전표 기준이며 고객 인수 여부는 별도 확인이 필요합니다.")
        if len({r["code"] for r in rows}) == 1:
            data["delivery_item"] = first["code"]
    else:
        data["text"] = UNAVAILABLE if access.limited else "최근 제출 전표에서 열람 가능한 출하 품번을 찾지 못했습니다."
    record(request, "최근 납품 품번 조회", f"출하 항목 표시 {len(rows)}건")
    return data


def answer(request, text, previous=""):
    drawing = drawings.lookup(text)
    data = drawings.recent(request, text) if drawing else {}
    items = data.get("drawings", [])
    codes = list(dict.fromkeys(match.upper() for match in drawings.CODE.findall(text)))
    if drawing:
        # A fresh drawing lookup supersedes the previous product, including an empty result.
        codes = list(dict.fromkeys(r["item"] for r in items))
        if re.search("최근|최신|마지막", text) and items:
            codes = list(dict.fromkeys(r["item"] for r in items if r["modified"] == items[0]["modified"]))
    elif not codes and (RECENT.search(text) or (not previous and re.sub(r"[\s?.!~]", "", text) == "조회해줘")):
        return latest(request)
    elif not codes and previous:
        codes = [previous]
    data["source"] = "ERPNext · 도면과 출하 전표" if drawing else "ERPNext · 출하 전표"
    if len(codes) != 1:
        explanation = "조회할 품번을 하나 지정해 주세요. 예를 들어 ‘JM-3 납품 확인’으로 질문하세요."
        result = []
    else:
        code = codes[0]
        access = Access(request)
        if not valid_number(code) or not access.get("Item", code):
            result, message = [], UNAVAILABLE
            paths = []
        else:
            result, message = notes(access, code)
            paths = shipments.component(access, code)
        data["delivery_item"] = code
        explanation = f"{code} · {message}"
        if result:
            explanation += "\n아래 전표를 선택하면 영업 흐름에서 원본을 확인할 수 있습니다. 고객 수령은 인수증과 주문 내역을 대조하세요."
        if paths:
            confirmed = sum(bool(p["delivery"]) for p in paths)
            data["assembly"] = paths
            summary = (f"{code} 투입 → 완제품 생산 이력 {len(paths)}건 · 출하 확인 {confirmed}건"
                       f" · 미확인 {len(paths) - confirmed}건\n"
                       "제조 전표와 출하 전표의 완제품 품번·시리얼을 대조했습니다. 고객 인수는 별도 확인이 필요합니다.")
            if access.limited:
                summary += " 일부 기록은 권한이나 조회 범위 제한으로 제외됐습니다."
            explanation = summary + ("\n부품 자체 출하 · " + explanation if result else "")
        elif not result and ASSEMBLY.search(re.sub(r"\s+", "", text)):
            explanation = f"{code} 투입을 확인할 수 있는 완제품 제조 이력이 없습니다. 현재 권한과 제조 전표를 확인하세요."
            result = []
    data["text"] = "\n".join(filter(None, [data.get("text"), explanation]))
    data["deliveries"] = result
    displayed = {r["number"] for r in result}
    displayed.update(p["delivery"]["number"] for p in data.get("assembly", []) if p["delivery"])
    record(request, "납품 근거 조회", f"출하 전표 표시 {len(displayed)}건")
    return data
