"""테스트는 임시 데이터 폴더를 쓴다 (backend/data의 개발용 기록을 건드리지 않게)."""
import os
import tempfile

os.environ["COPILOT_DATA_DIR"] = tempfile.mkdtemp(prefix="copilot-test-")
os.environ["COPILOT_ENV"] = "demo"
os.environ["COPILOT_SHOWCASE"] = "0"
os.environ["COPILOT_ERP_READ_ONLY"] = "0"
os.environ["COPILOT_SEPARATE_APPROVAL"] = "0"
os.environ["DATABASE_URL"] = "sqlite:///" + os.environ["COPILOT_DATA_DIR"] + "/copilot.db"
os.environ.setdefault("LLM_MODE", "off")
