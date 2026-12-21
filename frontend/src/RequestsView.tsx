import { useEffect, useState } from 'react'
import ChangeRequestCard from './ChangeRequestCard'
import { auditLogs, fmtTime, listChangeRequests, REPLAY } from './api'
import type { AuditLog, ChangeRequest } from './types'

export function RequestsView({ initialId, filter, onOpenLot, onChange }: { initialId?: number; filter?: 'pending' | 'applied'; onOpenLot: (lot: string) => void; onChange: () => void }) {
  const [list, setList] = useState<ChangeRequest[] | null>(null)
  const [query, setQuery] = useState('')
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    listChangeRequests().then(l => { if (active) setList(l) }).catch(e => { if (active) setErr(e.message) })
    return () => { active = false }
  }, [])

  const status = filter === 'pending' ? '대기' : filter === 'applied' ? '승인·반영' : null
  const matched = list?.filter(c => !status || c.status === status) ?? []
  const visible = matched.filter(c => [c.title, c.target, c.evidence?.document?.doc_no, '#' + c.id]
    .some(v => v?.toLowerCase().includes(query.trim().toLowerCase())))
  const sel = initialId ?? matched[0]?.id
  const cur = visible.find(c => c.id === sel)
  const clear = () => { setQuery(''); window.location.hash = '/requests' }
  const others = cur?.status === '대기' ? list?.filter(c => c.id !== cur.id && c.status === '대기' && c.target === cur.target) : []
  return (
    <section className="view scroll">
      <div className="toolbar"><div><h2>변경 요청</h2><p className="muted">AI가 만든 ERP 변경 제안이에요. 사람이 승인한 것만 ERPNext에 반영돼요.</p></div></div>
      {err && <p className="error">{err}</p>}
      {list && list.length === 0 && <div className="panel muted">아직 변경 요청이 없어요. 성적서 검사에서 불합격 문서를 넣어 보세요.</div>}
      {!list && !err && <p role="status">변경 요청을 불러오는 중…</p>}
      {list && list.length > 0 && <div className="request-filters">
        <div>{([['', '전체'], ['pending', '승인 대기'], ['applied', '반영 완료']] as const).map(([value, name]) =>
          <button key={name} aria-pressed={(filter ?? '') === value}
            onClick={() => { setQuery(''); window.location.hash = '/requests' + (value ? '?filter=' + value : '') }}>{name}</button>
        )}</div>
        <input type="search" aria-label="변경 요청 검색" placeholder="LOT, 문서 번호, 요청 번호 검색" value={query} onChange={e => setQuery(e.target.value)} />
        <span role="status">{visible.length}건</span>
      </div>}
      {list && list.length > 0 && !visible.length && <div className="panel muted">
        {query ? '검색 결과가 없습니다.' : '해당 상태의 요청이 없습니다.'}
        <button className="link inline" onClick={clear}>전체 요청 보기</button>
      </div>}
      {visible.length > 0 && (
        <div className="req-grid">
          <div className="panel list">
            {visible.map((c) => (
              <button key={c.id} className={`req-item ${c.id === sel ? 'on' : ''}`} aria-pressed={c.id === sel} onClick={() => { window.location.hash = '/requests?id=' + c.id + (filter ? '&filter=' + filter : '') }}>
                <span className={`pill ${c.status === '대기' ? 'amber' : c.status === '승인·반영' ? 'green' : 'gray'}`}>{c.status}</span>
                <span>#{c.id} {c.title}</span>
                <span className="muted small">{fmtTime(c.created_at)} · {c.evidence?.document?.doc_no ?? "문서 정보 없음"}</span>
              </button>
            ))}
          </div>
          {!cur && <p className="panel muted">{!query && initialId && !list?.some(c => c.id === initialId) && '해당 요청이 없습니다. '}목록에서 요청을 선택하면 근거와 처리 내역이 표시됩니다.</p>}
          {cur && <div className="stack">
            {!REPLAY && /^[a-f0-9]{12}$/.test(cur.run_id) && <div className="page-actions">
              <a href={'#/agent?run=' + cur.run_id}>성적서 검사 결과 보기 →</a>
              <a href={'#/chat?run=' + cur.run_id + '&lot=' + encodeURIComponent(cur.target.replace('Batch/', ''))}>판정 근거 질문하기 →</a>
            </div>}
            {!!others?.length && <div className="duplicate-note" role="note">
              같은 대상에 승인 대기 중인 요청이 더 있습니다. {others.map(c =>
                <a key={c.id} href={'#/requests?id=' + c.id}>#{c.id} 확인</a>
              )}
            </div>}
            <ChangeRequestCard key={cur.id} cr={cur} onOpenLot={onOpenLot}
            onDecided={(c) => { setList(l => l!.map(x => x.id === c.id ? c : x))
              if (filter) window.location.hash = '/requests?id=' + c.id
              onChange() }} /></div>}
        </div>
      )}
    </section>
  )
}

export function AuditView() {
  const [logs, setLogs] = useState<AuditLog[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { auditLogs().then(setLogs).catch((e) => setErr(e.message)) }, [])
  return (
    <section className="view scroll">
      <div className="toolbar"><div><h2>감사 기록</h2><p className="muted">AI와 사람이 한 일을 시간순으로 남겨요. 누가 무엇을 승인했는지 나중에 확인할 수 있어요.</p></div></div>
      {err && <p className="error">{err}</p>}
      {logs && (
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>시각</th><th>누가</th><th>무엇을</th><th>대상</th><th>내용</th></tr></thead>
            <tbody>
              {logs.map((a) => (
                <tr key={a.id}>
                  <td className="mono">{fmtTime(a.at)}</td>
                  <td>{a.actor === 'AI 에이전트' ? <span className="pill blue">AI</span> : a.actor}</td>
                  <td>{a.action}</td>
                  <td className="mono">{a.target}</td>
                  <td className="muted small">{Object.entries(a.detail).filter(([k]) => k !== 'results').map(([k, v]) => `${k}: ${v}`).join(' · ')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
