"""시연을 처음 상태로 되돌린다: LOT R-2411-07 다시 사용 가능.

    python erp/seed/reset_demo.py
ERP Copilot 쪽 기록(변경 요청·감사 기록)은 backend/data/ 폴더를 지우면 초기화됩니다.
LOT에 남은 불합격 댓글은 이력이므로 지우지 않습니다.
"""
import os

import requests
from dotenv import load_dotenv

load_dotenv()
URL = os.environ.get("ERP_URL", "http://localhost:8080").rstrip("/")
s = requests.Session()
s.trust_env = False
r = s.post(f"{URL}/api/method/login", data={"usr": os.environ.get("ERP_USER", "Administrator"),
                                            "pwd": os.environ["ERP_PASSWORD"]})
r.raise_for_status()
r = s.put(f"{URL}/api/resource/Batch/R-2411-07", json={"disabled": 0})
r.raise_for_status()
print("LOT R-2411-07 → 사용 가능으로 되돌림")
