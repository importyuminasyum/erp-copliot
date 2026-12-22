import { useEffect, useState } from 'react'
import ChangeRequestCard from './ChangeRequestCard'
import { currentUser, erpReadOnly, fmtTime, getChangeRequest, INTERNAL, listChangeRequests, needsRecovery, REPLAY, type RequestFilter } from './api'
import type { ChangeRequest } from './types'
import './requests.css'

const pageSize = 50
const filters = [['', '전체'], ['pending', '승인 대기'], ['recovery', '반영 재확인'], ['applied', '반영 완료']] as const

function DuplicateWarning({ current, rows, partial, onOpen }: {
  current: ChangeRequest; rows: ChangeRequest[]; partial: boolean; onOpen: (id: number) => void
}) {
  const [related, setRelated] = useState<ChangeRequest[]>()
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    if (!partial) return
    let active = true
    listChangeRequests({ filter: 'pending', target: current.target, limit: 5 })
      .then(result => { if (active) setRelated(result) })
      .catch(() => { if (active) setFailed(true) })
    return () => { active = false }
  }, [current.target, partial])
  const others = (related ?? rows).filter(c => c.id !== current.id && c.status === '대기' && c.target === current.target)
  if (failed) return <p className="duplicate-note" role="alert">다른 승인 대기 요청은 확인하지 못했습니다. 승인 전에 같은 LOT의 요청을 확인하세요.</p>
  if (!others.length) return null
  return <div className="duplicate-note" role="note">
    같은 대상에 승인 대기 중인 요청이 더 있습니다. {others.slice(0, 4).map(c =>
      <button key={c.id} type="button" className="link inline" onClick={() => onOpen(c.id)}>#{c.id} 확인</button>
    )}
  </div>
}

export function RequestsView({ initialId, lot, filter, fromInspection, onOpenLot, onChange }: { initialId?: number; lot?: string; filter?: RequestFilter; fromInspection?: boolean; onOpenLot: (lot: string) => void; onChange: () => void }) {
  function requestPath(lot?: string, filter?: RequestFilter, id?: number) {
    const params = new URLSearchParams()
    if (id) params.set('id', String(id))
    if (lot) params.set('lot', lot)
    if (filter) params.set('filter', filter)
    if (fromInspection) params.set('from','inspection')
    return '/requests' + (params.size ? '?' + params : '')
  }
  const [list, setList] = useState<ChangeRequest[] | null>(null)
  const [query, setQuery] = useState('')
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [err, setErr] = useState('')
  const [extra, setExtra] = useState<ChangeRequest | null>(null)
  const [missing, setMissing] = useState(false)
  const term = query.trim()
  const target = lot ? 'Batch/' + lot : undefined
  const canAudit = !INTERNAL || currentUser()?.can_audit

  useEffect(() => {
    let active = true
    setList(null)
    setErr('')
    const timer = window.setTimeout(() => {
      listChangeRequests({ filter, target, q: term, offset, limit: pageSize + 1 })
        .then(rows => { if (active) setList(target ? rows.filter(c=>c.target===target) : rows) })
        .catch(e => { if (active) setErr(e.message) })
    }, term ? 230 : 0)
    return () => { active = false; window.clearTimeout(timer) }
  }, [term, filter, target, offset, revision])

  // 과거 검사 링크는 현재 페이지에 없어도 같은 계정의 단건 조회로 연다.
  useEffect(() => {
    let active = true
    setExtra(null)
    setMissing(false)
    if (!initialId || !list || term || filter || offset || list.slice(0, pageSize).some(c => c.id === initialId)) return
    getChangeRequest(initialId).then(row => {
      if (!active) return
      if (target && row.target !== target) setMissing(true)
      else setExtra(row)
    })
      .catch(() => { if (active) setMissing(true) })
    return () => { active = false }
  }, [initialId, list, term, filter, target, offset])

  const visible = list?.slice(0, pageSize) ?? []
  if (list && extra && extra.id === initialId && !term && !filter && !offset && !visible.some(c => c.id === extra.id)) visible.unshift(extra)
  const sel = initialId ?? (fromInspection ? undefined : visible[0]?.id)
  const cur = visible.find(c => c.id === sel)
  const changePage = (start: number) => {
    setOffset(start)
    if (initialId) window.location.hash = requestPath(lot, filter)
  }
  return (
    <section className="view scroll">
      <div className="toolbar">
        <div><h2>변경 요청</h2><p className="muted">{erpReadOnly()
          ? 'ERP 조회 전용으로 판정 근거와 영향 범위, 처리 이력을 확인할 수 있습니다.'
          : '판정 근거와 영향 범위를 확인하세요. 승인된 작업만 ERP에 반영됩니다.'}</p></div>
        <div className="page-actions"><button onClick={() => { setRevision(n => n + 1); onChange() }}>새로고침</button></div>
      </div>
      {lot && <div className="audit-context">
        <b>LOT {lot}</b><span>이 자재의 요청만 표시합니다.</span>
        <a href={'#' + requestPath(undefined, filter)}>모든 LOT 보기 →</a>
      </div>}
      {fromInspection && !lot && <p className="audit-context">모든 LOT의 변경 요청입니다. 전표와 LOT를 대조한 뒤 요청을 직접 선택하세요.</p>}
      <div className="request-filters">
        <div>{filters.map(([value, name]) =>
          <button key={name} aria-pressed={(filter ?? '') === value}
            onClick={() => { setQuery(''); setOffset(0); window.location.hash = requestPath(lot, value || undefined) }}>{name}</button>
        )}</div>
        <input type="search" aria-label="변경 요청 검색" placeholder="LOT, 문서 번호, 요청 번호(#)" maxLength={80} value={query}
          onChange={e => { setQuery(e.target.value); changePage(0) }} />
        {list && <span role="status">{extra && <b>선택한 요청 별도 표시 · </b>}{list.length && (offset || list.length > pageSize)
          ? `${offset + 1}–${offset + Math.min(pageSize, list.length)}건` : list.length + '건'}</span>}
      </div>
      {err && <p role="alert" className="error">{err}</p>}
      {!list && !err && <p role="status">변경 요청을 불러오는 중…</p>}
      {missing && <p className="panel muted" role="alert">요청 #{initialId}의 내용을 확인할 수 없습니다. 번호와 열람 권한을 확인하세요.</p>}
      {list && !visible.length && !missing && <div className="panel muted">
        {term ? '검색 결과가 없습니다.' : filter ? '해당 상태의 요청이 없습니다.' : initialId ? '선택한 요청을 확인하는 중…' : '조회 가능한 변경 요청이 없습니다.'}
        {(term || filter || lot) && <button className="link inline" onClick={() => { setQuery(''); setOffset(0); window.location.hash = requestPath() }}>전체 요청 보기</button>}
      </div>}
      {list && (offset > 0 || list.length > pageSize) && <div className="page-actions">
        <button disabled={!offset} onClick={() => changePage(Math.max(0, offset - pageSize))}>이전 50건</button>
        <button disabled={list.length <= pageSize} onClick={() => changePage(offset + pageSize)}>다음 50건</button>
      </div>}
      {visible.length > 0 && (
        <div className="req-grid">
          <div className="panel list">
            {visible.map((c) => (
              <button key={c.id} className={`req-item ${c.id === sel ? 'on' : ''}`} aria-pressed={c.id === sel} onClick={() => { window.location.hash = requestPath(lot, filter, c.id) }}>
                <span className={`pill ${c.status === '대기' ? 'amber' : c.status === '승인·반영' ? 'green' : needsRecovery(c) ? 'red' : 'gray'}`}>{c.status}</span>
                <span>#{c.id} {c.title}</span>
                <span className="muted small">{fmtTime(c.created_at)} · {c.evidence?.document?.doc_no ?? "문서 정보 없음"}</span>
              </button>
            ))}
          </div>
          {!cur && <p className="panel muted">{!query && initialId && !missing && !filter && !offset && '선택한 요청 확인 중입니다. '}목록에서 요청을 선택하면 근거와 처리 내역이 표시됩니다.</p>}
          {cur && <div className="stack">
            <div className="page-actions">
              {!REPLAY && /^[a-f0-9]{12}$/.test(cur.run_id) && <>
                <a href={'#/agent?run=' + cur.run_id}>성적서 검사 결과 보기 →</a>
                <a href={'#/chat?run=' + cur.run_id + '&lot=' + encodeURIComponent(cur.target.replace('Batch/', ''))}>판정 근거 질문하기 →</a>
              </>}
              {cur.target.startsWith('Batch/') && <a href={'#/flow?' + new URLSearchParams({ lot: cur.target.slice(6), doc: '#' + cur.id })}>흐름도에서 요청 보기 →</a>}
              {canAudit && <a href={'#/audit?id=' + cur.id}>요청 #{cur.id} 감사 기록 →</a>}
            </div>
            {cur.status === '대기' && <DuplicateWarning key={cur.id} current={cur} rows={visible}
              partial={!!term || !!offset || (list?.length ?? 0) > pageSize}
              onOpen={id => { setQuery(''); setOffset(0); window.location.hash = requestPath(lot, undefined, id) }} />}
            <ChangeRequestCard key={cur.id} cr={cur} onOpenLot={onOpenLot}
            onDecided={(c) => { setList(l => l?.map(x => x.id === c.id ? c : x) ?? null)
              if (extra?.id === c.id) setExtra(c)
              if (filter && c.status !== cur.status) window.location.hash = requestPath(lot, undefined, c.id)
              onChange() }} /></div>}
        </div>
      )}
    </section>
  )
}
