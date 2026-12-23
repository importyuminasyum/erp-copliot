"""Short, mode-specific help for the Vue portal, independent of the chat model."""
import re

from django.conf import settings


_SHEET_STEPS = (
    "1. ‘엑셀 양식 채우기’에서 채울 XLSX 파일을 선택하세요.\n"
    "2. 직접 입력, 다른 엑셀에서 가져오기, 텍스트 또는 표 붙여넣기 중 하나를 고르세요. "
    "가져올 파일이나 붙여넣을 내용이 필요하면 먼저 준비한 뒤 ‘항목 불러오기’를 누르세요.\n"
    "3. 항목 연결과 입력값을 확인하고 ‘변경 내용 미리보기’ → ‘작성본 다운로드’를 누르세요. "
    "원본은 유지되고 사본만 만들어집니다."
)


def _questions():
    if settings.NIST_ONLY:
        examples = "NIST 공개 실측 자료에서 ‘전체 측정 결과’, ‘공차 검토 대상’, ‘Plate 초도 검사’처럼 물어보세요."
    elif settings.MODE == "local":
        examples = "로컬 모드에서는 ‘성적서 검사 방법’처럼 사용법을 묻거나 첨부한 파일을 검사할 수 있습니다."
    else:
        examples = ("‘최근 발주서 3건’, ‘인계받은 업무’, ‘부서별 지연 현황’처럼 물어보세요. "
                    "로그인한 계정으로 확인할 수 있는 자료를 조회합니다.\n"
                    "품번을 지정한 뒤 ‘BOM은?’, ‘출하 고객은?’처럼 이어서 물어볼 수도 있습니다.")
    return ("아래 입력창에 질문을 쓰고 ‘보내기’를 누르세요.\n" + examples +
            "\n파일을 검사하려면 ‘파일 첨부’를, 표에 값을 넣으려면 ‘엑셀 양식 채우기’를 선택하세요. "
            "질문만으로 ERP 데이터가 변경되지는 않습니다.")


def portal_help(compact):
    """Only handle help about the portal itself. Keep document questions and tool commands intact."""
    text = compact.lower().strip("?!.,~？")
    if (text.startswith(("엑셀양식", "xlsx양식", "다른엑셀에서", "항목불러오", "항목연결", "엑셀전처리",
                         "엑셀채우기", "텍스트또는표붙여넣기"))
            and re.search("설명|사용법|방법|어떻게|알려|하는법|도움말|안내|뭐야", text)):
        return _SHEET_STEPS
    if text in {"도움말", "사용법", "기능설명", "사용안내", "질문예시", "질문방법", "질문하는법"}:
        return _questions()
    if re.fullmatch(
        r"(?:(?:ai에이전트|에이전트|코파일럿|챗봇|채팅|질문|이기능)(?:은|는|의|을|를|에서)?"
        r"(?:질문|채팅)?(?:기능|기능을|기능좀|기능에대해)?"
        r"(?:설명|안내|사용법|사용방법|사용하는법|방법|예시|도움말|알려|어떻게(?:사용|쓰|하|질문|해))"
        r"|(?:여기서|너는|넌|에이전트는)?(?:어떤질문|무슨질문|뭘질문|뭘|무엇을)(?:을|를)?할수있)"
        r"(?:해|해줘|해주세요|해줄래|줘|주세요|줘요|해요|하나요|나요|어|어요|지|면돼|면되나요|요)?", text
    ):
        return _questions()
    return None
