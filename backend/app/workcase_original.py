"""로그인한 직원의 부서 업무 흐름에서 선택한 ERP 표준 인쇄본만 읽는다."""
from typing import Annotated

import httpx
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

from . import settings
from .erp import ERPError, ERPPermissionError, ERPSessionExpired, get_erp
from .flow.case_print import OriginalRef, read_print as _read

router = APIRouter()
HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
           "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'", "Referrer-Policy": "no-referrer"}


@router.get("/workcases/original")
def workcase_original(ref: Annotated[OriginalRef, Query()]):
    if not settings.PRODUCTION:
        raise HTTPException(404, "개인 계정으로 로그인한 사내 업무에서만 사용할 수 있습니다.", headers=HEADERS)
    try:
        return JSONResponse({"print": _read(get_erp(), ref)}, headers=HEADERS)
    except KeyError:
        raise HTTPException(404, "현재 흐름에서 원본을 확인할 수 없습니다. 업무 흐름을 새로고침하세요.", headers=HEADERS)
    except ERPSessionExpired:
        raise HTTPException(401, "ERP 세션이 종료되었습니다. 다시 로그인해 주세요.", headers=HEADERS)
    except ERPPermissionError:
        raise HTTPException(403, "현재 ERP 계정으로 문서를 열거나 인쇄할 수 없습니다.", headers=HEADERS)
    except (ERPError, httpx.HTTPError, ValueError):
        raise HTTPException(502, "ERP 인쇄본을 확인하지 못했습니다. 잠시 후 다시 시도하세요.", headers=HEADERS)
