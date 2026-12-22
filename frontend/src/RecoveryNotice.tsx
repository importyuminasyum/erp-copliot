import type { RequestSummary } from './api'
import './requests.css'

export default function RecoveryNotice({ summary }: { summary?: RequestSummary | null }) {
  if (summary === null) return <p role="alert" className="error">요청 건수를 확인할 수 없습니다. <a href="#/requests?filter=recovery">반영 재확인 목록 열기</a></p>
  if (!summary?.recovery) return null
  return <div className="recovery-notice" role="status">
    <div>
      <strong>ERP 반영 재확인 {summary.recovery}건</strong>
      <small>이미 승인된 요청입니다. LOT 사용 중지 여부와 ERP에 남긴 기록을 확인하세요.</small>
    </div>
    <a href="#/requests?filter=recovery">재확인할 요청 보기 →</a>
  </div>
}
