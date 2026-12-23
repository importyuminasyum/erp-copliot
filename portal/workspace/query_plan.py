"""Compose constrained ERP reads. No model-generated field, filter, ID or answer."""
import re
from dataclasses import dataclass, asdict, replace

import httpx
from django.conf import settings
from django.core import signing

from .query_dates import DATE, DATED, period


# One catalog for recognition, model choices and document links.
@dataclass(frozen=True)
class Source:
    label: str
    aliases: str
    prefix: str = ""


SOURCES = {
    "Purchase Order": Source("발주서", "발주|구매주문|매입주문|구매오더", "PUR-ORD|PO"),
    "Purchase Receipt": Source("입고 전표", "입고|납품받|구매입고|입하|매입전표|입고증", "MAT-PRE|PRE"),
    "Sales Order": Source("수주서", "수주|받은주문|주문받|들어온주문|접수된주문|판매주문|고객주문|영업주문|판매오더", "SAL-ORD|SO"),
    "Delivery Note": Source("출하 전표", "출하전표|출고전표|납품서|배송전표|출하내역|출고내역|납품전표|출하목록|납품목록", "MAT-DN|DN"),
    "Quality Inspection": Source("품질 검사", "품질검사|검사성적서|검사기록|검사결과|검수|검사내역|검사표|수입검사|검사서|품질검사서|검사", "MAT-QA|QI"),
    "Work Order": Source("작업 지시서", "작업지시|생산지시|제조지시|생산오더|작업오더|생산명령", "MFG-WO|WO"),
    "Stock Entry": Source("재고 수불", "수불|재고이동|재고전표|자재이동|제조전표|입출고", "MAT-STE|STE"),
    "Item": Source("품목", "품목|품번목록|제품목록|제품리스트|품번리스트|등록된제품|자재목록|자재마스터"),
    "Batch": Source("LOT", "로트|랏번호|lot"),
    "Serial No": Source("시리얼", "시리얼|일련번호|serial"),
    "BOM": Source("BOM", "bom|자재명세|부품명세|부품구성", "BOM"),
    "Supplier": Source("공급사", "공급사|공급업체|벤더|협력사|매입처|납품업체"),
    "Customer": Source("고객사", "고객사|매출처|고객목록|고객리스트"),
    "Warehouse": Source("창고", "창고|보관장소"),
    "Bin": Source("창고별 재고", "재고|재고량|남은수량|보유수량"),
}
TEAMS = {"설계":"Item", "구매":"Purchase Order", "품질":"Quality Inspection",
         "생산":"Work Order", "영업":"Delivery Note"}
STATES = {
    "approval_late": ("승인 지연", "승인지연|결재지연|승인이늦|승인이밀"),
    "handoff_late": ("인계 지연", "인계지연|인계가늦|인계가밀"),
    "late": ("기한 경과", "지연|연체|기한이지난|기한지난|늦은|밀린|납기지난|기한넘|기한을넘"),
    "approval": ("승인 대기", "승인대기|결재대기|승인전|미승인"),
    "handoff": ("인계 대기", "인계대기|미접수|인계받을"),
    "fail": ("불합격", "불합격|불량|부적합|판정실패|ng건"),
    "pass": ("합격", "합격|통과|적합판정"),
    "draft": ("제출 전", "미제출|작성중|제출전|초안|아직제출"),
    "unreceived": ("입고 미완료", "미입고|입고가?안|입고되지않|입고대기|입고미완료"),
    "open": ("미처리", "미처리|미완료|미결|남아있는|처리안|처리가안|끝나지않|안끝|처리하지않"),
    "done": ("완료", "완료|처리된|끝난|마감된"),
    "cancel": ("취소", "취소된|취소건|취소내역"),
    "active": ("진행 중", "진행중|진행하고있"),
}
SALT = "workspace.erp.read.v2"
CODE = re.compile(r"(?<![A-Z0-9_.-])(?=[A-Z0-9_.-]*\d)[A-Z0-9]+(?:[-_.][A-Z0-9]+)+(?![A-Z0-9_.-])", re.I)
FOLLOW = re.compile(r"그중|그럼|거기서|그것|거기에서|이번엔|그품번|같은품번|그제품|그거|이중|그가운데")

SKIP = re.compile(r"방법|사용법|뜻|무슨뜻|의미|설명|가이드|어떻게|차이|절차|매뉴얼|이란|도움말|메뉴|하는법|보는법|뭐야|대조|첨부|스캔|양식|엑셀|pdf|파일|변환|성적서검사|승인해|삭제|등록해|바꿔|수정해|변경해|취소해|발송해|만들어|생성해")


@dataclass(frozen=True)
class Plan:
    kind: str
    key: str = ""
    state: str = ""
    since: str = ""
    until: str = ""
    limit: int = 8
    term: str = ""
    subset: tuple | None = None
    inferred: bool = False
    manufacture: bool = False
    event: bool = False
    after: tuple | None = None
    shown: tuple = ()


def remember(request, plan, rows):
    # Store identifiers only, never previously returned detail or permissions.
    shown = replace(plan, shown=tuple(row["number"] for row in rows))
    return signing.dumps([request.user.pk, asdict(shown)], salt=SALT, compress=True)


def previous(request, token):
    if not token:
        return None
    try:
        user, data = signing.loads(token, salt=SALT, max_age=1800)
        if request.user.pk == user and data["kind"] in SOURCES:
            return Plan(**data)
    except signing.BadSignature:
        pass
    return None


PRODUCTION = re.compile(r"(?:생산|제조)(?:일|실적|량|수량|한|했|된|완료|전표)|만든제품|"
                        r"(?:최근|최신|전체)(?:생산|제조)(?:기록|내역|이력)")
SHIPPING = re.compile(r"출하|출고|납품(?!받|업체)|배송")
PAGE = re.compile(r"(?:그럼)?(?:다음(?:페이지|결과|목록|건|자료)?|더)(?:(\d{1,3})건)?(?:더)?(?:보여|조회|찾아)?(?:해)?(?:줘|주세요)?[.?!]*")


def dated_event(q):
    return bool(PRODUCTION.search(q) or re.search("발주일|입고일|출하일|납품일|출고일", q)
                or (DATED.search(q) and (SHIPPING.search(q) or re.search("발주|입고|생산|제조|작업지시", q))))


def infer(text):
    """Classify only the current question on-device. Unknown never authorizes a read."""
    if not settings.NIST_AI:
        return ""
    options = " / ".join(f"{k}={v.label}" for k,v in SOURCES.items())
    prompt = ("ERP 문서 조회 질문이 가리키는 문서 종류 하나만 고르세요. "
              "발주=공급업체에 주문함, 입고=납품받음, 수주=고객에게서 주문받음, 출하=고객에게 보냄. "
              "목록에서 정확한 영문 키 하나만 출력하세요. 설명 없이 예: Purchase Receipt. "
              "일반 대화, 변경, 범위 불명확, 지원하지 않는 요청은 unknown. " + options)
    try:
        with httpx.Client(trust_env=False, timeout=8) as client:
            res = client.post("http://127.0.0.1:11486/api/chat", json={
                "model":"qwen3.5:4b", "think":False, "stream":False,
                "messages":[{"role":"system","content":prompt},{"role":"user","content":text}],
                "options":{"temperature":0, "num_predict":18}})
            kind = res.raise_for_status().json()["message"]["content"].strip().strip('"')
            return kind if isinstance(kind,str) and kind in SOURCES else ""
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
        return ""


def identify(q):
    # Compound document names take precedence over embedded nouns.
    if "발주" in q and re.search("미입고|입고가?안|입고되지않|입고대기|입고미완료", q):
        return ["Purchase Order"]
    if re.search("재고이동|재고전표|입출고", q):
        return ["Stock Entry"]
    if re.search("현재고|재고|얼마나남|몇개남|보유수량", q):
        return ["Bin"]
    if "입고검사" in q or "출하검사" in q:
        return ["Quality Inspection"]
    if PRODUCTION.search(q) or (DATED.search(q) and re.search("생산|제조",q) and not re.search("지시|오더|명령|생산팀|생산부|제조팀",q)):
        return ["Stock Entry"]
    if SHIPPING.search(q) and dated_event(q) and not re.search("입고|발주|수주",q):
        return ["Delivery Note"]
    hits = [k for k,s in SOURCES.items() if re.search(s.aliases.lower(), q) or k.lower().replace(" ","") in q]
    documents = [k for k in hits if k not in ("Supplier","Customer","Warehouse","Item","Batch","Serial No")]
    return documents or hits


def parse(request, body):
    text = body["question"]
    q = re.sub(r"\s+", "", text.lower())
    if SKIP.search(q) or re.search("도면|재검사|출하보류|변경요청|인계받은업무|오늘할일|내업무|전체흐름|부서별|실측|nist|출하미확인", q):
        return None
    old = previous(request, body.get("query_context"))
    if match := PAGE.fullmatch(q):
        if not old or not old.after:
            return {"source":"ERP 조회","text":"이어 볼 조회 결과가 없습니다. 문서 종류와 기간을 다시 입력해 주세요."}
        return replace(old, limit=page_size(match) if match[1] else old.limit, shown=())
    quoted = re.search(r"""["'‘“]([^"'’”]{1,60})["'’”]""", text)
    term = quoted[1].strip() if quoted else ""
    keyset = list(dict.fromkeys(i.upper() for i in CODE.findall(DATE.sub(" ",text.lower()))))
    key = keyset[0] if keyset else ""
    kinds = identify(q)
    for name, spec in SOURCES.items():
        if key and spec.prefix and re.match(r"^(?:"+spec.prefix+")-",key):
            kinds = [name]
            break
    state = next((k for k,(_,pattern) in STATES.items() if re.search(pattern,q)), "")
    try:
        since, until = period(text)
    except ValueError:
        return {"source":"조회 기간 확인","text":"조회 기간을 YYYY-MM-DD 형식으로 시작일, 종료일 순서로 입력하세요."}
    count = re.search(r"(\d{1,3})(?:개|건)", q)
    follow = bool(FOLLOW.search(q) or (not kinds and (state or since or count)
                  and not re.search("물건|주문|품번|자재|거래처|업체|납품|영업|생산|검사|구매|설계|고객",q)))
    teams = [k for k in TEAMS if k in q]
    if not kinds and len(teams)==1 and re.search("자료|문서|리스트|목록|오더|거좀|한거|한건|내역|건들|주문", q):
        kinds = [TEAMS[teams[0]]]
    if not kinds and old and follow:
        kinds = [old.kind]
    if not old and re.search("그중|거기서|그가운데",q) and not kinds:
        return clarify()
    if not kinds and state=="fail" and not re.search("검사방법|실측|성적서|항목선택",q):
        kinds = ["Quality Inspection"]
    if not kinds:
        return None
    if len(kinds)>1:
        return clarify(kinds)
    kind = kinds[0]
    if kind in ("Batch","Serial No") and not re.search("목록|리스트|전부|전체|여러|현황|최근|erp|서버",q):
        return None
    if kind=="Item" and (re.search("출하|납품|도면|이력|영향|추적",q) or (key and "품목" not in q)):
        return None
    if len(keyset)>1:
        return {"source":"조회 대상 확인","text":"문서 번호나 품번을 한 번에 하나씩 입력해 주세요."}
    return assemble(kind,body,old,q,follow,key,state,since,until,count,term)


def page_size(count):
    # Bound only the response and signed follow-up token, never the ERP search.
    return min(10,max(1,int(count[1]))) if count else 8


def assemble(kind,body,old,q,follow,key,state,since,until,count,term):
    subset = None
    if old and follow and old.kind==kind and not re.search("전체|모두|전부",q):
        if re.search("그중|이중|그가운데|거기서|거기에서",q):
            subset=old.shown
        if not since:
            since,until=old.since,old.until
        state=state or old.state
        key=key or old.key
        term=term or old.term
    scoped = re.search("같은품번|이품번|해당품번|그품번|이제품|그제품|해당제품|같은제품|이부품|그부품",q)
    if not key and kind not in ("Customer","Supplier","Warehouse") and (
            scoped or (not old and not since and not re.search("전체|목록|리스트|최근|전부|모든|모두|이번|지난|기록|내역",q))):
        key=body.get("previous_item","")
        if scoped and not key:
            return {"source":"조회 대상 확인","text":"연결할 품번 하나를 지정해 주세요."}
    manufacture = kind=="Stock Entry" and (PRODUCTION.search(q) is not None or
                    bool(DATED.search(q) and re.search("생산|제조",q)))
    event = kind in ("Purchase Order","Purchase Receipt","Delivery Note","Sales Order") and bool(
        re.search(r"(?:발주|입고|출고|출하|납품|배송|수주)(?:일|된|한|했|받|완료|실적|내역)|납품받",q)
        or (since and not re.search("발주서|전표|수주서|문서|입고증|납품서",q)))
    if old and follow and old.kind==kind:
        manufacture |= old.manufacture
        event |= old.event
    if state and state!="done":
        event = False
    if (event or manufacture) and state=="done":
        state = ""
    return Plan(kind,key,state,since,until,page_size(count),term,subset,
                manufacture=manufacture, event=event or manufacture)


def clarify(kinds=()):
    return {"source":"ERP 조회 대상 확인",
            "text":"어떤 자료를 조회할까요? 문서 종류를 선택하거나 품번과 조회 조건을 함께 입력하세요.",
            "query_choices":[SOURCES[k].label+" 목록" for k in kinds or SOURCES]}


def fallback(request, body):
    text=body["question"]
    q=re.sub(r"\s+","",text.lower())
    if SKIP.search(q) or not re.search("erp|전표|자료|대장|매입|주문|창고|검사|품질|구매|생산|영업|납기|공급|업체|거래처|자재|물건|납품|주문서|입하|품번|조회",q):
        return None
    if re.search("거래처|무슨자료|어떤자료|급여|인사|회계|세금|견적|비밀번호|권한|주소|로그인|서버상태",q):
        return clarify(["Customer","Supplier"] if "거래처" in q else ())
    kind=infer(text)
    if not kind:
        return clarify()
    keys=CODE.findall(DATE.sub(" ",text.lower()))
    if len(keys)>1:
        return clarify([kind])
    plan=assemble(kind,body,previous(request, body.get("query_context")),q,False,keys[0].upper() if keys else "",
                    next((k for k,(_,p) in STATES.items() if re.search(p,q)), ""),*period(text),
                    re.search(r"(\d{1,3})(?:개|건)",q),"")
    return replace(plan,inferred=True) if isinstance(plan,Plan) else plan
