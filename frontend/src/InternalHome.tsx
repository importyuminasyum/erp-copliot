import { useEffect, useState } from 'react'
import { deletePdf, fmtTime, listChangeRequests, recent, type Recent, type RequestSummary } from './api'
import type { ChangeRequest } from './types'
import WorkStart from './WorkStart'
import Inbox from './Inbox'
import RecoveryNotice from './RecoveryNotice'

export default function InternalHome({ batch, summary, onRefresh }: { summary?: RequestSummary | null; batch: string; onRefresh: () => void }) {
  const [tasks, setTasks] = useState<ChangeRequest[] | null>()
  const [docs, setDocs] = useState<Recent[]>()
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)
  useEffect(() => {
    let active = true
    setTasks(undefined)
    setDocs(undefined)
    setError('')
    listChangeRequests().then(all => { if (active) setTasks(all.filter(c => ['대기', '부분 반영', '반영 확인 필요'].includes(c.status))) })
      .catch(() => { if (active) setTasks(null) })
    recent().then(rows => { if (active) setDocs(rows) }).catch(() => { if (active) setError('최근 검사를 확인할 수 없습니다.') })
    return () => { active = false }
  }, [version])
  const refresh = () => { setVersion(n => n + 1); onRefresh() }
  return <section className="view scroll home-view">
    <WorkStart batch={batch} onRefresh={refresh} inbox={<Inbox key={version} requests={tasks} summary={summary} />} />
    <RecoveryNotice summary={summary} />
    <div className="internal-home">
    {error && <p className="error" role="alert">{error}</p>}
    <article className="panel"><h3>내 최근 검사 문서</h3>
      <p className="muted">최근 10건 · 승인 대기와 반영 확인 중에는 원본이 보존됩니다.</p>
      {docs?.length === 0 && <p>등록한 문서가 없습니다.</p>}
      {docs?.map(d => <div key={d.run_id} className="workline">
        <a href={'#/agent?run=' + d.run_id}>{d.file}</a>
        <small>{d.deleted ? '원본 삭제됨' : '원본 보관 기한 ' + fmtTime(d.expires_at)}</small>
        {!d.deleted && <button onClick={async () => {
          if (!window.confirm(d.file + ' 원본 PDF를 삭제할까요? 복구할 수 없으며 추출 결과와 감사 기록은 남습니다.')) return
          try { await deletePdf(d.run_id); refresh() }
          catch (err) { window.alert((err as Error).message) }
        }}>원본 삭제</button>}
      </div>)}
    </article>
  </div></section>
}
