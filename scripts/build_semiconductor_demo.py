"""반도체 설계 변경 시연용 예시를 만든다. ERP 저장이나 메일 발송은 없다."""
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.flow.engineering import compare_production, released  # noqa: E402

AS_OF = "2026-12-21T09:00:00+09:00"
OUT = ROOT / "frontend/src/mock/semiconductor.json"


def at(day, hour):
    return f"2026-12-{day:02}T{hour}:00+09:00"


def change(item, n, day, purpose, description, subject, send=True):
    return {
        "item":item, "ecr":f"ECR-{n}", "requested_at":at(day,"09:10"), "reason":purpose,
        "ecn":f"ECN-{n}", "description":description, "subject":subject,
        "approved":True, "approved_at":at(day+1,"10:20"), "reviewer":"설계팀장",
        "sent":send, "sent_at":at(day+1,"14:30") if send else None, "mail":f"MAIL-{n}" if send else None,
        "recipients":["생산기술", "생산", "품질"], "standard":f"WI-{n}",
    }


def lot(number, day, hour, revision, quantity, customer=None, shipped=None):
    return {"number":f"LOT-{number}", "order":f"WO-{number}", "record":f"MES-{number}",
            "started_at":at(day,hour), "applied":f"ECN-{revision}" if revision else None,
            "quantity":quantity, "customer":customer, "delivery":f"DN-{number}" if customer else None,
            "shipped_at":at(shipped,"16:30") if shipped else None}


def sample():
    # 최초 배포 다음 날 이후, 배포 직전, 기록 누락 및 미발송 승인 건을 구분하는 고정 시연 자료.
    products = [
        {"item":"PMX-480", "name":"전원관리 IC",
         "changes":[
            change("PMX-480", 101, 1, "초도 생산 요청", "기존 웨이퍼 생산처만 사용", "생산처 A"),
            change("PMX-480", 104, 8, "고객의 공급 안정화 요청", "추가 웨이퍼 생산처 B 승인과 생산처 식별 코드 기록을 작업 표준에 반영", "웨이퍼 생산처 추가")],
         "lots":[lot("A17",11,"08:20",101,1200,"새봄전자",13),lot("A18",12,"15:00",104,800,"새봄전자",14)]},
        {"item":"SNS-210", "name":"온도 센서",
         "changes":[
            change("SNS-210", 102, 2, "초도 검사 기준 수립", "상온 전기 검사 시행", "상온 검사"),
            change("SNS-210", 106, 11, "고온 환경 사용을 위한 추가 검증 요청", "최종 전기 검사에 고온 동작 확인 항목 추가", "고온 검사 추가")],
         "lots":[lot("B04",13,"11:10",102,600),lot("B05",14,"10:40",None,500)]},
        {"item":"DRV-730", "name":"모터 구동 IC",
         "changes":[
            change("DRV-730",103,3,"초도 포장 승인 요청", "출하 라벨에 추적 번호 표시", "기존 라벨"),
            change("DRV-730",108,15,"출하 후 LOT 역추적 개선 요청", "포장 라벨에 생산 LOT와 조립처를 함께 표시", "LOT 라벨 개정"),
            change("DRV-730",109,18,"포장 단위 추가 요청", "소량 포장용 별도 표준 등록", "소량 포장 추가",False)],
         "lots":[lot("C31",16,"11:00",103,750,"한솔모션",17),lot("C32",20,"08:00",108,950)]},
    ]
    for product in products:
        records = product["changes"]
        latest, _ = released(records, datetime.fromisoformat(AS_OF))
        product["latest"] = latest["number"]
        for row in product["lots"]:
            row.update(compare_production(records,product["item"],row["started_at"],row["applied"]))
    return {"asOf":AS_OF,"products":products}


if __name__ == "__main__":
    OUT.write_text(json.dumps(sample(),ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
