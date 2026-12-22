import { lotStatus } from './lotStatus'
import { useEffect, useRef, useState } from 'react'
import { auditLogs, blockedLots, evalResults, evalValidation, fmtTime, listChangeRequests, lotDetails, LOT_LIMIT, type BlockedLot, type Lot, type RequestSummary } from './api'
import type { AuditLog, ChangeRequest } from './types'
import WorkStart from './WorkStart'
import Inbox from './Inbox'
import RecoveryNotice from './RecoveryNotice'
import Icon from './Icon'
import './home.css'

type Go = (page: 'home' | 'chat' | 'agent' | 'requests' | 'audit' | 'accuracy' | 'impact' | 'flow', lot?: string) => void

async function evaluationScore() {
  const validation = await evalValidation()
  if (validation?.groups.length) {
    return validation.groups.reduce((sum, g) =>
      ({ correct: sum.correct + g.llm, total: sum.total + g.total, full: true }),
      { correct: 0, total: 0, full: true })
  }
  const record = (await evalResults())[0]
  return record ? { correct: record.scores['최종 판정'], total: record.total, full: false } : null
}

export default function DashboardView({ go, batch, summary, onRefresh }: { summary?: RequestSummary | null; go: Go; batch: string; onRefresh: () => void }) {
  const [crs, setCrs] = useState<ChangeRequest[] | null>(null)
  const [lots, setLots] = useState<BlockedLot[] | null>(null)
  const [logs, setLogs] = useState<AuditLog[] | null>(null)
  const [acc, setAcc] = useState<Awaited<ReturnType<typeof evaluationScore>>>(null)
  const [current, setCurrent] = useState<Lot | null>(null)
  const [lotError, setLotError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [loading, setLoading] = useState(true)
  const [errors, setErrors] = useState<string[]>([])
  const stopped = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const controller = new AbortController()
    setCurrent(null)
    setLotError(false)
    lotDetails(batch, AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]))
      .then(lot => { if (!controller.signal.aborted) setCurrent(lot) })
      .catch(() => { if (!controller.signal.aborted) setLotError(true) })
    return () => controller.abort()
  }, [batch, refresh])

  useEffect(() => {
    let active = true
    setLoading(true)
    setErrors([])
    Promise.allSettled([listChangeRequests({ filter: 'pending', limit: 6 }), blockedLots(), auditLogs(), evaluationScore()]).then(results => {
      if (!active) return
      const [requests, batches, audit, evaluation] = results
      setCrs(requests.status === 'fulfilled' ? requests.value : null)
      setLots(batches.status === 'fulfilled' ? batches.value : null)
      setLogs(audit.status === 'fulfilled' ? audit.value : null)
      setAcc(evaluation.status === 'fulfilled' ? evaluation.value : null)
      setErrors(['변경 요청', '사용 중지 LOT', '감사 기록', '판정 평가'].filter((_, i) => results[i].status === 'rejected'))
      setLoading(false)
    })
    return () => { active = false }
  }, [refresh])

  const pending = crs?.filter(c => c.status === '대기') ?? []
  const done = summary?.applied
  const lot = current?.batch_no === batch ? current : null
  const status = lotError ? 'LOT 조회 실패' : !lot ? '조회 중…' : 'ERP ' + lotStatus(lot.disabled)
  const missing = loading ? '불러오는 중…' : '조회할 수 없습니다.'

  return (
    <section className="view scroll home-view">
      <WorkStart batch={batch} lot={lot} status={status} loading={loading}
        inbox={<Inbox key={refresh} requests={loading ? undefined : crs} summary={summary}/>}
        onRefresh={() => { setRefresh(n => n + 1); onRefresh() }} />
      <div className="home-heading"><h3>확인할 업무</h3><span>전체 자재 기준</span></div>
      <RecoveryNotice summary={summary} />
      {errors.length > 0 && <div role="alert" className="error">{errors.join(', ')} 데이터를 불러오지 못했습니다. 새로고침으로 다시 시도하세요.</div>}
      <div className="dash-grid">
        <div className="panel">
          <h3>승인 대기 {summary && <span className="pill amber">{summary.pending}건</span>} <button className="link inline" onClick={() => go('requests')}>변경 요청 전체 보기 →</button></h3>
          {!crs && <p className="muted">{missing}</p>}
          {pending.length > new Set(pending.map(c => c.target)).size &&
            <p className="duplicate-note">같은 대상의 요청이 여러 건입니다. 승인 전에 문서 번호와 요청 시각을 확인하세요.</p>}
          {crs && pending.length === 0 && <p className="muted">기다리는 요청이 없어요.</p>}
          {pending.length > 5 && <a href="#/requests?filter=pending">대기 요청 모두 보기 →</a>}
          {pending.slice(0, 5).map((c) => (
            <button key={c.id} className="dash-row" onClick={() => { window.location.hash = '/requests?id=' + c.id }}>
              <span className="pill amber">대기</span>
              <span><b>#{c.id} {c.title}</b>
                {lots?.some((l) => c.target === `Batch/${l.batch_no}`) && <span className="pill gray" title="같은 LOT를 다른 요청으로 이미 중지했어요. 거절로 정리하면 돼요.">이미 중지됨</span>}<br /><span className="muted small">{c.evidence?.document?.doc_no ?? "문서 정보 없음"} · {fmtTime(c.created_at)}
                {c.evidence?.impact?.summary && ` · 로봇 ${c.evidence.impact.summary.finished}대, 출하 ${c.evidence.impact.summary.shipped}대`}</span></span>
            </button>
          ))}
        </div>

        <div className="panel stopped-lots" tabIndex={-1} ref={stopped}>
          <h3>사용 중지된 자재 {lots && <span className="pill red">{lots.length > LOT_LIMIT ? LOT_LIMIT + '+' : lots.length}개</span>}</h3>
          {lots === null && <p className="muted">{missing}</p>}
          {lots && lots.length > LOT_LIMIT && <p className="muted">최대 {LOT_LIMIT}개까지 표시합니다.</p>}
          {lots && lots.length === 0 && <p className="muted">사용 중지된 LOT가 없어요.</p>}
          {lots?.slice(0, LOT_LIMIT).map((l) => (
            <button key={l.batch_no} className="dash-row" onClick={() => go('impact', l.batch_no)}>
              <span className="pill red">중지</span>
              <span><b>{l.batch_no}</b> <span className="muted">{l.item_code}{l.qty != null && ` · 재고 ${l.qty}`}</span><br />
                <span className="muted small">제품·고객 추적 →</span></span>
            </button>
          ))}
        </div>

      </div>
      <details className="home-stats">
        <summary>전체 처리 현황과 최근 기록</summary>
        <div className="kpis" aria-busy={loading}>
          <button className={'kpi' + (pending.length ? ' warn' : '')} onClick={() => { window.location.hash = '/requests?filter=pending' }}>
            <span>승인 대기 <Icon name="arrow" size={15} /></span><b>{summary?.pending ?? '–'}<small>건</small></b>
          </button>
          <button className="kpi" onClick={() => { window.location.hash = '/requests?filter=applied' }}>
            <span>승인·반영 완료 <Icon name="arrow" size={15} /></span><b>{done ?? '–'}<small>건</small></b>
          </button>
          <button className={'kpi' + (lots?.length ? ' bad' : '')} onClick={() => { stopped.current?.focus(); stopped.current?.scrollIntoView({block:'nearest'}) }}>
            <span>사용 중지 LOT <Icon name="arrow" size={15} /></span>
            <b>{lots && lots.length > LOT_LIMIT ? LOT_LIMIT + '+' : lots?.length ?? '–'}<small>개</small></b>
          </button>
          <button className="kpi" onClick={() => go('accuracy')}>
            <span>성적서 판정 정확도 <Icon name="arrow" size={15} /></span>
            <b>{acc?.correct ?? '–'}<small>{acc ? ' / ' + acc.total + (acc.full ? '건 교차 확인' : '건 기본 평가') : loading ? '' : '평가 결과 없음'}</small></b>
          </button>
        </div>
        <div className="panel">
          <h3>최근 기록 <button className="link inline" onClick={() => go('audit')}>전체 보기 →</button></h3>
          {!logs && <p className="muted">{missing}</p>}
          {logs && logs.length === 0 && <p className="muted">아직 기록이 없어요.</p>}
          {logs && logs.length > 0 && (
            <table className="tbl">
              <thead><tr><th>일시</th><th>처리자</th><th>작업</th><th>대상</th></tr></thead>
              <tbody>{logs.slice(0, 6).map((a) => (
                <tr key={a.id}><td className="muted small nowrap">{fmtTime(a.at)}</td><td>{a.actor}</td><td><b>{a.action}</b></td><td className="muted">{a.target}</td></tr>
              ))}</tbody>
            </table>
          )}
        </div>
      </details>
    </section>
  )
}
