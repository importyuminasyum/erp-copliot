import { lotStatus } from './lotStatus'
import { useEffect, useId, useRef, useState } from 'react'
import { caseLink, caseTeam } from './workcase'
import { INTERNAL, origins, type Match, type OriginPath, type Origins } from './api'
import './origins.css'

export function OriginCard({ path: p, chat = false }: { path: OriginPath; chat?: boolean }) {
  const params = new URLSearchParams({ lot: p.lot, node: p.node })
  if (p.document) params.set('doc', p.document)
  if (chat) params.set('evidence','serial')
  return <article className="origin-path">
    <ol aria-label="역추적 경로">
      {p.customer && <li><small>출하 고객</small>{p.customer}</li>}
      {p.serial && <li><small>제품 시리얼</small>{p.serial}</li>}
      {p.layers.map((items, i) => <li key={i}><small>투입품 {items.length}개</small><span className="origin-serials">
        {items.map(code => <span key={code}>{code}</span>)}</span></li>)}
      <li><small>{p.item} · {'ERP ' + lotStatus(p.disabled)}</small>LOT {p.lot}</li>
    </ol>
    <div className="origin-actions">
      <span>{p.document && '연결 문서 ' + p.document}
        {p.serial && !p.delivery && ' · 직접 출하 기록 미확인'}</span>
      <a href={'#/flow?' + params}>{chat ? '흐름도에서 경로 확인 →' : '2D 경로'}</a>
      <a href={'#/flow?' + params + '&view=3d'}>{chat ? '3D에서 보기 →' : '3D 경로'}</a>
      {!chat && <a href={'#/chat?lot=' + encodeURIComponent(p.lot)}>이 자재로 AI 질문</a>}
    </div>
  </article>
}

export default function OriginResult({ hit: r, comparing = false }: { hit: Match; comparing?: boolean }) {
  const team = INTERNAL && !comparing && caseTeam(r.team ?? null)
  const [state, setState] = useState<Origins>()
  const [open, setOpen] = useState(false)
  const [err, setErr] = useState('')
  const panel = useId()
  const request = useRef<AbortController | null>(null)
  useEffect(() => () => request.current?.abort(), [])
  async function toggle() {
    request.current?.abort()
    setOpen(!open)
    if (open) return
    const controller = new AbortController()
    request.current = controller
    setState(undefined)
    setErr('')
    try {
      const result = await origins(r.kind, r.name, controller.signal)
      if (!controller.signal.aborted) setState(result)
    } catch {
      if (!controller.signal.aborted) setErr('경로를 조회할 수 없습니다. 권한과 ERP 연결을 확인하세요.')
    }
  }
  return <div className="origin-result">
    <div className="workline">
      <small>{team && team + ' · '}{r.kind}</small><strong>{r.name}</strong>{r.detail && r.detail !== r.name && <span>{r.detail}</span>}
      {team && <div className="search-links">
        <a href={caseLink(team, r.name)}>업무 흐름</a>
        <a href={caseLink(team, r.name, 'chat')}>AI 질문</a>
      </div>}
      {r.lot && <a href={'#/flow?' + new URLSearchParams({ lot: r.lot, ...(r.run ? { doc: r.name } : {}) })}>흐름 보기</a>}
      {r.item && <a href={'#/bom?item=' + encodeURIComponent(r.item)}>BOM 보기</a>}
      {r.run && <a href={'#/agent?run=' + r.run}>검사 보기</a>}
      {!comparing && (r.kind === '발주서' || r.kind === '입고') &&
        <a href={'#/compare?' + new URLSearchParams({ kind: r.kind === '입고' ? 'receipt' : 'order', ref: r.name })}>문서 대조</a>}
      {r.trace && <button aria-controls={panel} aria-expanded={open} onClick={toggle}>{open ? '경로 접기' : comparing ? 'LOT 역추적' : '제품·자재 경로 보기'}</button>}
    </div>
    {open && <div className="origin-panel" id={panel} aria-live="polite">
      {err ? <p className="error">{err}</p> : !state ? <p>ERP 문서와 LOT 이동 기록을 대조하는 중…</p> : <>
        <b>{state.paths.length ? '연결 경로 ' + state.paths.length + '건' : '현재 조회 범위에서 확인된 LOT 경로가 없습니다.'}</b>
        {state.limited && <p>일부 결과만 표시합니다. 출하 전표 또는 시리얼로 범위를 좁혀보세요.</p>}
        {state.unavailable.length > 0 && <p>확인 제한 · {state.unavailable.join(', ')}</p>}
        {state.paths.map((path, i) => <OriginCard path={path} key={i} />)}
      </>}
    </div>}
  </div>
}
