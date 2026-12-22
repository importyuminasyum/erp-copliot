import { useEffect, useState } from 'react'
import { auditLogs, fmtTime, INTERNAL, currentUser } from './api'
import PilotReport from './PilotReport'
import type { AuditLog } from './types'
import './audit.css'

const labels: Record<string, string> = {
  operation: '요청 작업', reason: '사유', doc_no: '문서 번호', version: '검토 버전', review_version: '검토 버전',
  stock_before: '이전 재고', stock_after: '변경 재고', shipped_before: '이전 출하',
  shipped_after: '변경 출하', status: '처리 상태', counts: '항목별 건수', pages: '페이지',
  before: '처리 전', after: '처리 후', results: '반영 결과', run_id: '실행 번호',
  team: '문서 부서', number: '문서 번호', erp_response: 'ERP 성공 응답', confirmed: '사용자 완료 확인',
  ok: '확인 여부', action: '처리 내용', detail: '상세 내용', change_request_id: '변경 요청 번호',
}

const states: Record<string, string> = {
  requested: '완료 요청 접수', completed: '완료 확인', already_closed: '이미 완료됨', open: '미완료 확인',
  unverified: '결과 미확인', denied: '권한 거절', unavailable: '조회 불가', changed: '배정 변경',
  Open: '미완료', Closed: '완료', Cancelled: '취소',
}
const categories = { all:'전체', todo:'배정 업무', change:'변경 요청·ERP 반영', document:'문서', other:'기타' }
type Category = keyof typeof categories

function category(row: AuditLog): Category {
  if (row.action.startsWith('배정 업무 ')) return 'todo'
  if (row.detail.change_request_id != null || /^(변경 요청 |ERP |중복 요청 보류|영향 변경 재확인 요청)/.test(row.action)) return 'change'
  if (/^(원본 |스캔 문서 |구매 문서 대조)/.test(row.action)) return 'document'
  return 'other'
}

function reviewRecord({ action, detail }: AuditLog) {
  const counts = detail.counts
  return /재확인|부분 반영|반영 확인 필요|반영 실패/.test(action)
    || ['unverified','unavailable','changed','denied','open','부분 반영','반영 실패','반영 확인 필요','확인 필요','불일치'].includes(String(detail.status))
    || (Array.isArray(detail.results) && detail.results.some(v => v?.ok === false))
    || (!!counts && typeof counts === 'object' && Object.entries(counts).some(([key,n]) =>
      (key === '확인 필요' || key === '불일치') && typeof n === 'number' && n > 0))
}

// 권한을 확인하지 못한 배정은 공통 문구만 남는다. 이 문구로 서로 다른 업무를 묶지 않는다.
function todoNumber(row: AuditLog) {
  if (category(row) !== 'todo' || !row.detail.team || !row.detail.number || row.target === '내 배정 업무') return
  return row.target
}

function readable(value: unknown, key = ''): string {
  if (value == null) return '미확인'
  if (key === 'erp_response' && typeof value === 'boolean') return value ? '수신' : '미확인'
  if (typeof value === 'boolean') return value ? '예' : '아니요'
  if (Array.isArray(value)) return value.map(v=>readable(v)).join(' · ')
  if (typeof value === 'object') return Object.entries(value).map(([k, v]) => (labels[k] ?? k) + ' ' + readable(v,k)).join(' · ')
  if (['status','before','after'].includes(key) && typeof value === 'string') return states[value] ?? value
  return String(value)
}

function AuditDetail({ row, hiddenTarget }: { row: AuditLog; hiddenTarget: boolean }) {
  const detail = row.detail
  const ids = Object.entries(detail).filter(([key,value]) => key === 'run_id' || (key === 'version' && typeof value === 'string'))
  if (hiddenTarget) ids.unshift(['run_id',row.target])
  return <div className="audit-values">
    {Object.entries(detail).map(([key, value]) => {
      if (key === 'change_request_id' || ids.some(([k])=>k===key)) return null
      if (key === 'status') return <span className={'audit-state ' + (['completed','already_closed','승인·반영','일치'].includes(String(value))
        ? 'verified' : reviewRecord(row) ? 'review' : '')} key={key}>{readable(value,key)}</span>
      if ((key === 'results' || key === 'before') && Array.isArray(value)) {
        return <div key={key}>
          <strong>{key === 'before' ? '재확인 전' : labels[key]}</strong>
          {value.map((row, i) => row && typeof row === 'object' && typeof row.ok === 'boolean'
            ? <div key={i} className="audit-result">
                <span className={'pill ' + (row.ok ? 'green' : 'amber')}>{row.ok ? '확인' : '미확인'}</span>
                <div>{readable(row.action)}<small>{readable(row.detail)}</small></div>
              </div>
            : <div key={i}>{readable(row)}</div>)}
        </div>
      }
      return <span key={key}><b>{labels[key] ?? key}</b> {readable(value,key)}</span>
    })}
    {!!ids.length && <details className="audit-ids">
      <summary>식별자 확인</summary>
      {ids.map(([key,value],index)=><div key={index}>
        <b>{key === 'version' && category(row) === 'todo' ? '배정 버전' : labels[key]}</b> <code>{readable(value)}</code>
      </div>)}
    </details>}
  </div>
}

export default function AuditView({ requestId }: { requestId?: number }) {
  const [logs, setLogs] = useState<AuditLog[] | null>(null)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [group, setGroup] = useState<Category>('all')
  const [review, setReview] = useState(false)
  const [todo, setTodo] = useState('')
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    let active = true
    setLogs(null)
    setError('')
    auditLogs(requestId).then(rows => { if (active) setLogs(rows) })
      .catch(e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [requestId, refresh])

  const term = query.trim().toLowerCase()
  const trails = new Map<string, AuditLog[]>()
  for (const row of logs ?? []) {
    const id = todoNumber(row)
    if (!id) continue
    if (!trails.has(id)) trails.set(id, [])
    trails.get(id)!.push(row)
  }
  const matches = (logs ?? []).filter(a => !term || (term.startsWith('#')
    ? term === '#' + a.detail.change_request_id
    : [a.actor, a.action, a.target, readable(a.detail), JSON.stringify(a.detail), fmtTime(a.at)].some(s => s.toLowerCase().includes(term))))
  const current = matches.filter(a => group === 'all' || category(a) === group)
  const rows = todo ? (trails.get(todo) ?? []) : review ? current.filter(reviewRecord) : current
  if (requestId || todo) rows.sort((a, b) => a.id - b.id)
  const firstResult = rows.find(row => row.action.startsWith('ERP'))
  const exact = /^#([1-9]\d*)$/.exec(term)?.[1]
  return <section className="view scroll audit-view">
    <div className="toolbar">
      <div>
        <h2>{requestId ? '변경 요청 #' + requestId + ' 감사 기록' : '감사 기록'}</h2>
        <p className="muted">{requestId ? '원본 등록부터 ERP 처리까지 이 요청과 연결된 기록을 시간순으로 표시합니다.'
          : '최근 200건까지 조회합니다. 배정 이력이나 요청 이력을 열면 처리 순서를 확인할 수 있습니다.'}</p>
      </div>
      <div className="page-actions">
        {INTERNAL && currentUser()?.can_audit && !requestId && !todo && <PilotReport />}
        {requestId && <a href="#/audit">전체 기록</a>}
        {todo && <button onClick={()=>setTodo('')}>목록으로 돌아가기</button>}
        <button onClick={() => setRefresh(n => n + 1)}>새로고침</button>
      </div>
    </div>
    {!requestId && !todo && <section className="audit-controls" aria-label="감사 기록 필터">
      <div className="audit-groups" role="group" aria-label="기록 종류">
        {(Object.keys(categories) as Category[]).map(k => {
          const count = k === 'all' ? matches.length : matches.filter(row=>category(row)===k).length
          if (k === 'other' && !count && group !== k) return null
          return <button key={k} aria-pressed={group===k} onClick={()=>setGroup(k)}>
            {categories[k]} {logs && <b>{count}</b>}
          </button>
        })}
      </div>
      <form className="request-filters audit-filter" role="search" onSubmit={e => {
      e.preventDefault()
      if (exact) window.location.hash = '/audit?id=' + exact
    }}>
      <input type="search" aria-label="감사 기록 검색" value={query} placeholder="배정 번호, LOT, 처리자, 문서 또는 #요청번호"
        onChange={e => setQuery(e.target.value)} maxLength={80} />
      {exact && <button type="submit" className="primary">요청 #{exact} 이력 보기</button>}
      <label><input type="checkbox" checked={review} onChange={e=>setReview(e.target.checked)}/>미확인·재확인 기록</label>
      {(group !== 'all' || query || review) && <button type="button" onClick={()=>{setGroup('all');setQuery('');setReview(false)}}>조건 지우기</button>}
      {logs && <span role="status">최근 {logs.length}건 중 {rows.length}건</span>}
      </form>
      {review && <small>조회 실패, 배정 변경, 미완료, 문서 불일치와 재확인 이력을 표시합니다. 이후 해결된 과거 기록도 포함합니다.</small>}
    </section>}
    {error && <p className="error" role="alert">{error}</p>}
    {!logs && !error && <p role="status">감사 기록을 확인하는 중…</p>}
    {logs && !rows.length && <p className="panel muted">{todo ? '최근 조회 범위에서 이 배정의 기록을 찾지 못했습니다.'
      : term || review || group !== 'all' ? '일치하는 기록이 없습니다.' : '표시할 감사 기록이 없습니다.'}</p>}
    {todo && rows.length > 0 && <div className="audit-trail" aria-live="polite">
      <strong>배정 {todo}</strong>
      <span>조회 범위 내 {rows.length}건 · 시간순</span>
      <ol aria-label="배정 처리 순서">
        {rows.map(a=><li key={a.id}><small>기록 {a.id}</small>
          {a.action.includes('재확인') && '재확인 · '}{readable(a.detail.status,'status')}</li>)}
      </ol>
    </div>}
    {requestId && rows.length > 0 && <div className="audit-context">
      <b>기록 {rows.length}건{logs?.length === 200 ? ' · 최근 200건 기준' : ''}</b>
      {firstResult && <span>{firstResult.target}</span>}
      <span>마지막 작업 · {rows[rows.length - 1].action}</span>
    </div>}
    {rows.length > 0 && <ol className="audit-ledger" aria-label="처리 기록">
      {rows.map(a => {
        const id = a.detail?.change_request_id
        const assignment = todoNumber(a)
        const hiddenTarget = a.action.startsWith('원본 ') && /^[a-f\d-]{12,}$/i.test(a.target)
        return <li className="audit-line" key={a.id}>
          <div className="audit-when"><time>{fmtTime(a.at)}</time><span>기록 {a.id}</span></div>
          <div className="audit-who"><strong>{a.action}</strong><span>{a.actor}</span></div>
          <div className="audit-info">
            <div className="audit-target">
              <span>{hiddenTarget ? '원본 문서' : a.target}</span>
              {assignment && !todo && !requestId && <button onClick={e=>{
                e.currentTarget.closest('.audit-view')?.scrollTo(0,0)
                setTodo(assignment)
              }}>
                배정 이력 {trails.get(assignment)?.length}건 →
              </button>}
              {!requestId && typeof id === 'number' && <a href={'#/audit?id=' + id}>요청 #{id} 이력 →</a>}
            </div>
            <AuditDetail row={a} hiddenTarget={hiddenTarget} />
          </div>
        </li>
      })}
    </ol>}
  </section>
}
