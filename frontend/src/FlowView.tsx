import type { ProgressData } from './progressModel'
import { lotStatus } from './lotStatus'
import EngineeringView, { type Register } from './EngineeringView'
import FlowDocument from './FlowDocument'
import ProcessOverview from './ProcessOverview'
import LotPicker from './LotPicker'
import LookupError from './LookupError'
import { CasePicker } from './CaseLinks'
import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { INTERNAL, getFlow, REPLAY } from './api'
import type { Impact, Source } from './types'

/** 업무 흐름 (서류 연결 지도) — 백엔드 공통 모델(backend/app/flow/model.py)과 같은 모양. ERP 이름을 모른다. */
type Where = 'erp' | 'erp_file' | 'outside' | 'copilot'
type FlowDoc = {
  item_code?: string; reference?: string
  serial?: string | null
  rows?: { number: string; row_id?: string | null; item_code: string; qty: number | null; uom: string | null
    order_number?: string | null; request_number?: string | null }[]
  id: string; kind: string; label: string; dept: string; stage: string; number: string; numbers: string[]
  count: number; date: string | null; status: string | null; where: Where; where_label: string
  url: string | null; note: string | null; value: string | null; place: string | null
}
type FlowLink = { source: string; target: string; via: string; via_label: string; strength: 'strong' | 'weak' }
type Stage = { id: string; label: string; items: string[]; detail?: string; blocked?: boolean; date?: string | null; gap_days?: number }
type Missing = { kind: string; label: string; dept: string; why: string; documents?: string[] }
type Action = { owner: string; what: string; why: string; priority: number }
export type Flow = {
  progress?: ProgressData
  engineering?: Register[]
  trace?: Pick<Impact, 'nodes' | 'edges'>
  stock_qty?: number | null; received_qty?: number | null; received_uom?: string | null
  outputs?: { id: string; serial: string; shipping_status?: 'shipped' | 'none' | 'restricted'; customer: string | null; delivery: string | null }[]
  lot: string; item_code: string; erp: string; lot_blocked: boolean; depts: string[]; stages: Stage[]
  unavailable?: { kind: string; label: string }[]
  docs: FlowDoc[]; links: FlowLink[]; missing: Missing[]; actions: Action[]
  summary: { docs: number; depts: number; strong: number; weak: number; missing: number; outside: number }
}

const ANCHOR = 'stage:material'
/** 발표용 비교: 시연 LOT(링크가 끊긴 현실) ↔ 모든 서류가 이어진 LOT (seed_erpnext.py --full) */
const SemiconductorView = (import.meta.env.MODE === 'internal' || import.meta.env.MODE === 'showcase') ? null : lazy(() => import('./SemiconductorView'))
const COMPARE = [{ lot: 'R-2411-07', label: '문서 누락' }, { lot: 'R-2412-03', label: '문서 연결 완료' }]
const CSS = `
.fl-scroll { overflow: auto; padding-bottom: 4px; max-height: clamp(380px, calc(100dvh - 212px), 920px); scroll-padding-top: 125px; }
.fl-grid .fl-head { position: sticky; top: 0; z-index: 2; }
.fl-grid .fl-dept { position: sticky; left: 0; z-index: 1; background: #eef2f8; padding: 7px; border-radius: 6px; }
.fl-grid .fl-cell { min-height: 36px; }
.fl-grid .fl-doc { line-height: 1.35; }
.fl-grid .fl-doc .n { overflow-wrap: anywhere; }
.fl-grid .fl-doc .t { row-gap: 2px; }
.flow-chat { align-self: center; margin-left: auto; font-size: 13px; color: var(--accent); text-decoration: none; font-weight: 600; }
.gap-filter { border-color: #f4be9b; color: #aa4013; }
.gap-filter:hover, .gap-filter[aria-pressed=true] { background: #ffebdd; border-color: #d05c1d; }
@media (max-width: 900px) {
  .view .fl-bottom { grid-template-columns: minmax(0,1fr); }
  .fl-scroll { max-height: 65dvh; }
  .fl-tools input[type=search] { max-width: 100%; }
  .fl-head { line-height: 1.3; }
}
.fl-grid { display: grid; gap: 8px; align-items: stretch; min-width: 740px; }
.fl-head { background: #1e293b; color: #fff; border-radius: 8px; padding: 8px 10px; font-size: 13px; position: relative; }
.fl-head b { display: block; font-size: 14px; }
.fl-head small { color: #cbd5e1; display: block; margin-top: 2px; }
.fl-head .pill { margin-left: 6px; }
.fl-head:not(:last-child)::after { content: '→'; position: absolute; right: -9px; top: 50%; transform: translateY(-50%); color: var(--muted); font-size: 12px; z-index: 1; }
.fl-dept { font-size: 13px; font-weight: 600; color: #334155; display: flex; align-items: center; padding-left: 4px; border-left: 3px solid var(--line); }
.fl-cell { background: #fff; border: 1px solid var(--line); border-radius: 8px; padding: 6px; display: flex; flex-direction: column; gap: 6px; min-height: 56px; }
.fl-cell:empty { background: transparent; border: 1px dashed #e8edf3; }
.fl-doc { border: 1px solid #cbd5e1; border-radius: 7px; padding: 6px 8px; font-size: 12px; background: #fff; cursor: default; transition: opacity .15s; }
.fl-doc.click { cursor: pointer; }
.fl-doc.click:hover { border-color: var(--accent); }
.fl-doc.erp_file { background: #f5f3ff; border-color: #c4b5fd; }
.fl-doc.outside { background: #fffbeb; border: 1px dashed #d97706; }
.fl-doc.copilot { background: #eff6ff; border-color: #93c5fd; }
.fl-doc.missing { background: transparent; border: 1px dashed #f87171; color: var(--red); }
.fl-doc.dim { opacity: .28; }
.fl-doc .t { display: flex; justify-content: space-between; gap: 6px; font-weight: 600; font-size: 13px; color: #0f172a; }
.fl-doc.missing .t { color: var(--red); }
.fl-doc .w { font-weight: 400; font-size: 11px; color: var(--muted); white-space: nowrap; }
.fl-doc .n { font-family: ui-monospace, Menlo, monospace; font-size: 11px; color: #334155; margin-top: 2px; word-break: break-all; }
.fl-doc .s { color: var(--muted); margin-top: 2px; }
.fl-links { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
.fl-link { font-size: 11px; border-radius: 999px; padding: 1px 7px; border: 1px solid #94a3b8; color: #334155; background: #fff; }
.fl-link.weak { border: 1px dashed var(--orange); color: var(--orange); }
.fl-legend { display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: var(--muted); align-items: center; }
.fl-legend .fl-doc { display: inline-block; padding: 1px 8px; cursor: default; }
.fl-bottom { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.fl-head .d { color: #93c5fd; font-size: 11px; display: block; margin-top: 3px; }
.fl-head .gap { background: #fef3c7; color: #92400e; border-radius: 999px; padding: 0 6px; font-size: 10.5px; margin-left: 6px; white-space: nowrap; }
.fl-doc .v { color: #0f172a; font-weight: 600; margin-top: 3px; font-size: 12px; }
.fl-doc .p { color: #64748b; font-size: 11px; margin-top: 3px; }
.fl-doc .p::before { content: '▸ '; }
.fl-doc.sel { outline: 2px solid var(--accent); outline-offset: 1px; }
.fl-dept small { display: block; font-weight: 400; color: var(--muted); font-size: 11px; }
.fl-wrap { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; align-items: start; }
.fl-wrap.open { grid-template-columns: minmax(0, 1fr) 290px; }
.fl-panel { position: sticky; top: 8px; background: #fff; border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; font-size: 13px; }
.fl-panel h3 { margin: 0 0 2px; font-size: 16px; }
.fl-panel dl { display: grid; grid-template-columns: 64px 1fr; gap: 4px 8px; margin: 10px 0; }
.fl-panel dt { color: var(--muted); }
.fl-panel dd { margin: 0; word-break: break-all; }
.fl-panel ul { margin: 4px 0 10px; padding-left: 16px; }
.fl-panel li { margin-bottom: 3px; }
.fl-panel .row { display: flex; gap: 8px; margin-top: 8px; }
.fl-panel button { padding: 5px 10px; border-radius: 6px; border: 1px solid #cbd5e1; background: #fff; }
.fl-panel button.go { background: #1e293b; color: #fff; border-color: #1e293b; }
.fl-tools { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; font-size: 13px; }
.fl-tools input[type=search], .fl-tools select { border: 1px solid #cbd5e1; border-radius: 7px; background: white; padding: 7px 9px; font: inherit; }
.fl-tools input[type=search] { width: 230px; }
.fl-tools label { display: flex; align-items: center; gap: 4px; }
.fl-panel button.neighbor { border: none; padding: 0; color: var(--accent); text-decoration: underline; }
.fl-panel { overflow-wrap: anywhere; }
.fl-doc .t { flex-wrap: wrap; }
.fl-head.sel { outline: 2px solid var(--accent); outline-offset: 1px; }
@media (max-width: 1100px) { .fl-wrap.open { grid-template-columns: minmax(0,1fr); } .fl-panel { grid-row: 1; position: static; } }
.fl-acts li { margin-bottom: 6px; font-size: 13px; }
.fl-acts b { display: inline-block; min-width: 82px; }
.fl-timeline { display: contents; }
.fl-grid .fl-doc .n, .fl-grid .fl-doc .w, .fl-grid .fl-head small, .fl-grid .fl-link, .fl-grid .fl-dept small { font-size: 12px; }
.fl-grid .fl-doc .t { font-size: 14px; }
.fl-grid .fl-doc .s { line-height: 1.45; }
.flow-page form .fl-examples { padding:8px; border-radius:8px; font:inherit; }
.flow-page form .fl-examples, .flow-page form .fl-return { background:#fff; color:#334155; border:1px solid #cbd5e1 }
.fl-criterion { font-size:13px; color:#45546b; line-height:1.8 }
.fl-criterion b { background:#e7edff; color:#264eb9; border-radius:6px; padding:4px 8px; margin-right:5px; white-space:nowrap }
.fl-mode { display: flex; background: #e5ebf4; padding: 3px; border-radius: 9px; }
.fl-mode button { border: none; background: transparent; border-radius: 7px; padding: 7px 12px; font-size: 14px; color: #45546b; }
.fl-mode button[aria-pressed=true] { background: #fff; color: #204ab9; font-weight: 600; box-shadow: 0 1px 3px #2332451a; }
.fl-list { max-height: max(400px, calc(100dvh - 240px)); overflow-y: auto; scroll-padding: 60px 0 8px; border-radius: 12px; }
.fl-list h3 { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 6px; margin: 0; background: #223450; color: #fff; padding: 11px 16px; font-size: 15px; position: sticky; top: 0; z-index: 1; }
.fl-list h3 span { font-size: 13px; font-weight: 400; color: #d6e4fb; }
.fl-row { display: grid; align-items: center; text-align: left; padding: 12px 16px; width: 100%; background: white; grid-template-columns: 100px minmax(100px, 21%) 1fr 65px; gap: 12px; font-size: 14px; border: none; border-bottom: 1px solid var(--line); }
.fl-row .dept-name, .fl-filename small { color: var(--muted); font-size: 13px; }
.fl-filename small { display: block; }
.fl-row .fl-open, .fl-row .pill { color: var(--accent); font-size: 13px; justify-self: end; }
.fl-row.gap-row { background: #fff8f7; color: #93332a; }
.fl-row.gap-row .pill { color: var(--red); }
.fl-row.related { box-shadow: inset 4px 0 #8aaeea; }
.fl-row.sel, button.fl-row:hover { background: #edf4ff; box-shadow: inset 4px 0 var(--accent); }
.fl-row:focus-visible { outline-offset: -3px; }
@media (max-width: 720px) {
  .fl-list { max-height: 68dvh; }
  .fl-list h3 { padding: 10px 12px; }
  .fl-row { grid-template-columns: 1fr auto; padding: 10px 12px; gap: 3px 10px; }
  .fl-row .dept-name { grid-column: 1; }
  .fl-row strong { grid-row: 2; }
  .fl-row > :last-child { grid-area: 1 / 2 / 3 / 3; }
  .fl-row > :nth-child(3) { grid-column: 1/-1; }
  .fl-tools { gap: 9px; }
}
@media (max-width: 640px) {
  .fl-scroll { max-height: none; overflow: visible; }
  .fl-scroll .fl-grid { display: block; min-width: 0; }
  .fl-timeline { display: flex; gap: 10px; overflow-x: auto; padding-bottom: 5px; }
  .fl-timeline .fl-head { position: relative; flex: 0 0 154px; }
  .fl-corner, .fl-cell:empty { display: none; }
  .fl-grid .fl-dept { position: static; margin-top: 14px; background: #e4ebf6; }
  .fl-dept > span, .fl-grid .fl-dept small { display: flex; align-items: center; gap: 10px; }
  .fl-grid .fl-cell { margin-top: 6px; padding: 10px; scroll-margin-top: 16px; }
  .fl-cell::before { content: attr(data-stage); color: #43577a; font-size: 12px; font-weight: 600; }
  .fl-grid .fl-doc { font-size: 13px; }
  .fl-legend { gap: 7px; }
  .fl-panel { max-height: 60dvh; overflow-y: auto; }
}
`

function stageForMissing(kind: string, stages: Stage[]): string {
  const firstMade = stages.find((s) => s.id.startsWith('level'))?.id ?? 'material'
  return ({ drawing: firstMade, material_request: 'supplier', inspection_standard: 'material',
    purchase_order: 'supplier', receipt: 'material', supplier_cert: 'material', incoming_inspection: 'material',
    work_order: firstMade, production: firstMade, sales_order: 'customer', delivery: 'customer' } as Record<string, string>)[kind] ?? 'material'
}

export default function FlowView({ semiconductor, batch, initialDoc, initialNode, onBatch, onSource }: { semiconductor: boolean; batch: string; initialDoc?: string; initialNode?: string; onBatch: (b: string) => void; onSource: (s: Source) => void }) {
  const [flow, setFlow] = useState<Flow | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [input, setInput] = useState(batch)
  const [hover, setHover] = useState<string | null>(null)
  const [sel, setSel] = useState<string | null>(null)
  const [slip, setSlip] = useState<string>()
  // 문서 상세 패널과 표시 방식이 바뀌어도 현재 LOT에서 고정한 경로를 유지한다.
  const [pinnedPath, setPinnedPath] = useState<string | null>(null)

  const [query, setQuery] = useState('')
  const [department, setDepartment] = useState('')
  const [view, setView] = useState<'overview' | '3d' | 'grid' | 'list' | 'engineering' | 'departments'>(() => {
    const mode = new URLSearchParams(location.hash.split('?')[1]).get('view')
    return (!semiconductor && (mode === 'engineering' || mode === 'departments')) || mode === '3d' ? mode : 'overview'
  })
  useEffect(() => {
    if (!semiconductor) return
    const syncView = () => {
      const mode = new URLSearchParams(location.hash.split('?')[1]).get('view')
      setView(mode === '3d' ? '3d' : 'overview')
    }
    window.addEventListener('hashchange', syncView)
    return () => window.removeEventListener('hashchange', syncView)
  }, [semiconductor])
  const listView = view === 'list'
  const departments = view === 'departments'
  const overview = view === 'overview' || view === '3d' || departments
  useEffect(() => {
    const [path, query] = location.hash.split('?')
    const params = new URLSearchParams(query)
    if (view === '3d' || view === 'engineering' || view === 'departments') params.set('view', view)
    else params.delete('view')
    const hash = path + (params.size ? '?' + params : '')
    if (location.hash !== hash) history.replaceState(history.state, '', hash)
  }, [view, batch])
  const [stageId, setStageId] = useState('')
  const [filter, setFilter] = useState<'all' | 'missing' | 'pending'>('all')
  const missingOnly = filter === 'missing'
  const pendingOnly = filter === 'pending'
  const [wholePath, setWholePath] = useState(false)
  const [source, setSource] = useState<Source | null>(null)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let active = true
    setFlow(null); setErr(null); setInput(batch); setSel(null); setHover(null)
    setPinnedPath(null)
    setQuery(''); setDepartment(''); setSource(null); setFilter('all'); setStageId('')
    if (semiconductor || !batch) return
    getFlow<Flow>(batch).then(({ data, source }) => {
      if (!active) return
      // 생산 기록이 없더라도 누락된 작업 지시를 입고 단계에 섞지 않는다.
      const stages = [...data.stages]
      if (!stages.some(s => s.id.startsWith('level')) && data.missing.some(m => ['production', 'work_order', 'drawing'].includes(m.kind))) {
        stages.splice(stages.length - 1, 0, { id: 'level-none', items: [], label: '생산 기록 미확인' })
      }
      if (initialNode && (data.trace?.nodes.some(n => n.id === initialNode) ||
          stages.some(s => s.id === 'supplier' && s.items.some(label => 'supplier:' + label === initialNode)))) {
        setPinnedPath(initialNode)
      }
      setFlow({ ...data, stages })
      setSource(source)
      onSource(source)
    }).catch((e) => { if (active) setErr(e.message) })
    return () => { active = false }
  }, [batch, initialNode, onSource, semiconductor, retry])

  const byId = useMemo(() => new Map((flow?.docs ?? []).map((d) => [d.id, d])), [flow])
  const near = useMemo(() => {
    const focus = sel ?? hover
    if (!focus || !flow) return null
    // 양방향을 각각 따라가야 공통 부모를 둔 다른 분기까지 포함하지 않는다.
    const related = new Set([focus])
    for (const forward of [true, false]) {
      const seen = new Set([focus])
      const queue = [focus]
      for (const id of queue) {
        for (const { source, target } of flow.links) {
          if ((forward ? source : target) !== id) continue
          const next = forward ? target : source
          if (seen.has(next)) continue
          related.add(next); seen.add(next)
          if (wholePath) queue.push(next)
        }
      }
    }
    return related
  }, [hover, sel, flow, wholePath])

  const search = query.trim().toLowerCase()
  const filtered = !!(search || department || filter !== 'all' || stageId)
  const pending = flow?.docs.filter(d => d.kind === 'change_request' && d.status === '대기') ?? []
  const visible = (missingOnly ? [] : pendingOnly ? pending : flow?.docs ?? []).filter(d => (!stageId || d.stage === stageId) && (!department || d.dept === department) &&
    (!search || [d.label, ...d.numbers, d.item_code, d.reference, d.dept, d.where_label, d.value, d.note, d.status].join(' ').toLowerCase().includes(search)))
  const gaps = (pendingOnly ? [] : flow?.missing ?? []).filter(m => (!stageId || stageForMissing(m.kind, flow!.stages) === stageId) && (!department || m.dept === department) &&
    (!search || [m.label, m.dept, m.why].join(' ').toLowerCase().includes(search)))
  const clearFilters = () => { setStageId(''); setFilter('all'); setQuery(''); setDepartment(''); setHover(null) }
  const showOverview = (mode: 'overview' | '3d' | 'departments') => {
    clearFilters()
    setSel(null)
    setView(mode)
  }
  const select = (id: string, number?: string) => { setHover(null); setSlip(number); setSel(id === sel ? null : id) }

  useEffect(() => {
    if (!sel) return
    const selected = document.querySelector('.fl-cell .sel, .fl-list .sel')
    if (window.matchMedia('(max-width: 1100px)').matches) {
      document.querySelector('.fl-panel')?.scrollIntoView({ block: 'nearest' })
    } else {
      selected?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    }
  }, [sel, listView])

  const name = (id: string) => (id === ANCHOR ? `LOT ${flow?.lot}` : byId.get(id)?.label ?? id)

  const card = (d: FlowDoc) => {
    const ins = flow!.links.filter((l) => l.target === d.id)
    const outs = flow!.links.filter((l) => l.source === d.id && l.target === ANCHOR)
    return (
      <div key={d.id} className={`fl-doc click ${d.where} ${d.id === sel ? 'sel' : ''} ${near && !near.has(d.id) ? 'dim' : ''}`}
        role="button" tabIndex={0} aria-pressed={sel === d.id}
        onMouseEnter={() => setHover(d.id)} onMouseLeave={() => setHover(null)} onClick={() => select(d.id)}
        onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(d.id) } }}
        title="문서 상세 보기">
        <div className="t"><span>{d.label}{d.count > 1 ? ` ×${d.count}` : ''}</span><span className="w">{d.where_label}</span></div>
        <div className="n">{d.number}</div>
        {(d.date || d.status) && <div className="s">{[d.date, d.status].filter(Boolean).join(' · ')}</div>}
        {d.value && <div className="v">{d.value}</div>}
        {d.note && <div className="s">{d.note}</div>}
        {d.place && <div className="p">{d.place}</div>}
        {(ins.length > 0 || outs.length > 0) && (
          <div className="fl-links">
            {ins.map((l) => <span key={l.source} className={`fl-link ${l.strength}`}>← {name(l.source)} · {l.via_label}</span>)}
            {outs.map((l) => <span key="lot" className={`fl-link ${l.strength}`}>→ LOT · {l.via_label}</span>)}
          </div>
        )}
      </div>
    )
  }

  const selDoc = sel ? byId.get(sel) ?? null : null
  return (
    <section className="view scroll flow-page">
      <style>{CSS}</style>
      <div className="toolbar">
        <div>
          <h2>업무 흐름과 영향 범위</h2>
          {departments && <p className="muted">부서별 문서와 다음 업무로 이어지는 근거를 확인하세요.</p>}
          {overview && !departments && <p className="muted">문서나 제품을 눌러 상세 정보를 확인{REPLAY ? '하세요.' : '하고 AI에게 질문하세요.'}</p>}
          {!overview && <p className="muted">{listView ? '단계별 문서를 날짜순으로 표시합니다. 날짜가 없는 문서는 마지막에 표시됩니다.' : '문서를 선택해 연결 경로와 원본을 확인하세요.'}</p>}
        </div>
        <form onSubmit={(e) => { e.preventDefault(); if (input.trim() === batch && batch) setRetry(n=>n+1); else if (input.trim()) onBatch(input.trim()) }}>
          {semiconductor ? <button className="seg fl-return" type="button" onClick={() => onBatch(batch)}>ERP LOT 보기</button> : <>
          <CasePicker />
          <label htmlFor="flow-lot">자재 LOT</label>
          <input id="flow-lot" required placeholder="자재 묶음 번호" value={input} onChange={(e) => setInput(e.target.value)} />
          <button title="같은 LOT를 다시 조회해 최신 문서와 진행 상태를 확인합니다">보기</button>
          <LotPicker current={batch} onSelect={value => { setInput(value); onBatch(value) }} />
          </>}
          {!INTERNAL && !semiconductor && <select className="fl-examples" aria-label="시연 예시 선택"
            value={COMPARE.some(c => c.lot === batch) ? batch : ''} onChange={e => onBatch(e.target.value)}>
            <option value="" disabled>시연 예시</option>
            {COMPARE.map(c => <option key={c.lot} value={c.lot}>시연 · {c.label}</option>)}
          </select>}
          {!INTERNAL && <button type="button" className="seg" aria-pressed={semiconductor}
            style={{background:semiconductor?'#1e293b':'#fff',color:semiconductor?'#fff':'#334155',border:'1px solid #cbd5e1'}}
            onClick={() => {if (!semiconductor) location.hash = '/flow?scenario=semiconductor' + (view === '3d' ? '&view=3d' : '')}}>
            반도체 ECN
          </button>}
        </form>
      </div>
      {err && <LookupError message={err} onRetry={() => setRetry(n => n + 1)}
        hasRecording={batch === 'R-2411-07' || batch === 'R-2412-03'} />}
      {!semiconductor && !flow && !err && <div className="panel muted">{batch ? '불러오는 중…' : '위의 LOT 찾기에서 자재를 선택하면 입고부터 출하까지 연결된 기록이 열립니다.'}</div>}
      {(flow || semiconductor) && (
        <>
          {!!flow?.unavailable?.length && <div className="error">조회 제한 · {flow.unavailable.map(d => d.label).join(', ')} — 일부 기록을 확인할 수 없어 누락 집계에서 제외했습니다.</div>}
          <div className="fl-viewbar">
            <div className="fl-mode" role="group" aria-label="문서 표시 방식">
              <button aria-pressed={view === 'overview'} onClick={() => showOverview('overview')}><b aria-hidden="true">2D </b>한눈에 보기</button>
              <button className="fl-space" aria-pressed={view === '3d'} onClick={() => showOverview('3d')}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
                  <path d="M12 2l10 5.5v10L12 23 2 17.5v-10zM2 7.5L12 13l10-5.5M12 13v10" />
                </svg>3D 보기
              </button>
              {!semiconductor && <>
              <button aria-pressed={departments || view === 'grid'} onClick={() => showOverview('departments')}>부서별 흐름도</button>
              <button aria-pressed={view==='engineering'} onClick={() => { setView('engineering'); setHover(null) }}>품번·설계 변경</button>
              <button aria-pressed={listView} onClick={() => { setView('list'); setHover(null) }}>문서 목록</button>
              </>}
            </div>
            {semiconductor && <div className="fl-criterion"><b>가상 시연</b> 생산 시작 전 승인·배포 메일 발송을 마친 최신 ECN 기준</div>}
            {flow && <div className="fl-shortcuts">
              {departments && <button className="fl-current" onClick={() => setView('grid')}>단계별 문서표</button>}
              {view === 'grid' && <button className="fl-current" onClick={() => showOverview('departments')}>부서 연결 보기</button>}
              {overview && !departments && flow.trace?.nodes.length ? <select className="flow-path-picker" aria-label="영향 경로 선택"
                value={pinnedPath ?? ''} onChange={e => setPinnedPath(e.target.value || null)}>
                <option value="">{pinnedPath ? '고정 해제' : '제품·고객 경로 고정'}</option>
                {flow.stages.map(s => {
                  const paths = s.id === 'supplier' ? s.items.map(label => ({ label, id: 'supplier:' + label })) :
                    flow.trace!.nodes.filter(n => n.kind === 'lot' ? s.id === 'material' :
                      n.kind === 'customer' ? s.id === 'customer' : s.id === 'level' + n.level)
                  return paths.length ? <optgroup key={s.id} label={s.label}>{paths.map(n =>
                    <option key={n.id} value={n.id}>{n.label}</option>)}</optgroup> : null
                })}
              </select> : null}
              <a href={'#/impact?lot=' + encodeURIComponent(batch)}>영향 경로 확대 →</a>
              {!REPLAY && source === 'live' && <a href={'#/chat?lot=' + encodeURIComponent(batch)}>이 LOT 질문하기 →</a>}
            </div>}
          </div>
        </>
      )}
      {semiconductor && SemiconductorView && <Suspense fallback={<p role="status">시연 자료를 불러오는 중…</p>}>
        <SemiconductorView spatial={view === '3d'} />
      </Suspense>}
      {flow && (
        <>
          {initialDoc && !flow.docs.some(d => d.numbers.includes(initialDoc)) &&
            <p className="error" role="status">현재 흐름에서 {initialDoc} 문서를 확인할 수 없습니다. 연결 상태와 권한을 확인하세요.</p>}
          {view==='engineering' ? <EngineeringView flow={flow} source={source} key={flow.lot}/> :
          overview ? <ProcessOverview departments={departments} spatial={view === '3d'} initialDoc={initialDoc} key={flow.lot + ':' + (initialDoc ?? '')} flow={flow} source={source} pending={pending}
            pinnedPath={pinnedPath} onPin={setPinnedPath}
            stageOf={kind => stageForMissing(kind, flow.stages)} /> : <>
          <div className="fl-tools">
            <select aria-label="단계 선택" value={stageId} onChange={e => { setStageId(e.target.value); setSel(null); setHover(null) }}>
              <option value="">전체 단계</option>
              {flow.stages.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}
            </select>
            {pending.length > 0 && <button className="fl-current" aria-pressed={pendingOnly} onClick={() => {
              clearFilters(); setSel(null); setFilter(pendingOnly ? 'all' : 'pending')
            }}>승인 대기{pendingOnly ? ' ×' : ''}</button>}
            <input type="search" aria-label="현재 LOT에서 문서 검색" placeholder="문서 번호, 종류, 내용 검색" value={query}
              onChange={e => { setQuery(e.target.value); setSel(null); setHover(null) }} />
            <select aria-label="부서 선택" value={department} onChange={e => { setDepartment(e.target.value); setSel(null); setHover(null) }}>
              <option value="">전체 부서</option>
              {flow.depts.map(d => <option key={d}>{d}</option>)}
            </select>
            <label><input type="checkbox" checked={wholePath} onChange={e => setWholePath(e.target.checked)} />앞뒤 전체 경로 강조</label>
            {!pendingOnly && <button className="chip warn gap-filter" aria-pressed={missingOnly}
              onClick={() => { setQuery(''); setDepartment(''); setHover(null); setFilter(missingOnly ? 'all' : 'missing'); setSel(null) }}>
              {missingOnly ? '전체 서류 보기' : <><b>{gaps.length}</b>빠진 서류만 보기</>}
            </button>}
            {filtered && <><span aria-live="polite">{pendingOnly ? <>승인 대기 {visible.length}건</> :
              <>{!missingOnly && <>문서 묶음 {visible.length}개 · </>}빠진 서류 {gaps.length}개</>}</span>
              <button className="link inline" onClick={clearFilters}>필터 해제</button></>}
          </div>
          {!visible.length && !gaps.length && <div className="panel muted" role="status">
            {missingOnly && !search && !department ? '누락된 서류가 없습니다.' : '조건에 맞는 문서가 없습니다. 검색어나 부서를 변경하세요.'}
          </div>}
          <div className={`fl-wrap ${selDoc ? 'open' : ''}`}>
          {listView ? <div className="fl-list">
            {flow.stages.map(stage => {
              const docs = visible.filter(doc => doc.stage === stage.id)
                .sort((a, b) => (a.date || '9999').localeCompare(b.date || '9999'))
              const absent = gaps.filter(m => stageForMissing(m.kind, flow.stages) === stage.id)
              if (!docs.length && !absent.length) return null
              return <section key={stage.id}>
                <h3>{stage.label}<span>{stage.items.slice(0, 2).join(', ')}{stage.items.length > 2 && ' 외 ' + (stage.items.length - 2) + '개'}</span></h3>
                {absent.map(m => <div className="fl-row gap-row" key={m.kind + ":" + m.why}>
                  <span className="dept-name">{m.dept}</span><strong>{m.label}</strong>
                  <span>{m.why}</span><span className="pill red">누락</span>
                </div>)}
                {docs.map(d => <button key={d.id} aria-pressed={d.id === sel}
                  className={'fl-row' + (sel === d.id ? ' sel' : near?.has(d.id) ? ' related' : '')}
                  onClick={() => select(d.id)}>
                  <span className="dept-name">{d.dept}</span>
                  <strong>{d.label}{d.count > 1 && ' ×' + d.count}</strong>
                  <span className="fl-filename">{d.number}<small>{[d.date, d.status, d.where_label].filter(Boolean).join(' · ')}</small></span>
                  <span className="fl-open">{sel === d.id ? '닫기' : '상세 보기'}</span>
                </button>)}
              </section>
            })}
          </div> : <div className="fl-scroll"><div className="fl-grid" style={{ gridTemplateColumns: `94px repeat(${flow.stages.length}, minmax(124px, 1fr))` }}>
            <div className="fl-timeline">
            <div className="fl-corner" />
            {flow.stages.map((s) => (
              <div key={s.id} className={s.id === 'material' && near?.has(ANCHOR) ? 'fl-head sel' : 'fl-head'}>
                <b>{s.label}{s.id === 'material' && <span className={`pill ${flow.lot_blocked ? 'red' : 'amber'}`}>{lotStatus(flow.lot_blocked)}</span>}</b>
                <small>{s.id === 'material' ? `${s.items[0]} · ${s.detail ?? ''}` : s.items.length > 2 ? `${s.items.length}개 · ${s.items[0]} …` : s.items.join(', ') || '—'}</small>
                {s.date && <span className="d">{s.date}{s.gap_days !== undefined && s.gap_days >= 0 && <span className="gap" title="앞 단계에서 걸린 날">+{s.gap_days}일</span>}</span>}
              </div>
            ))}
            </div>
            {flow.depts.filter(d => visible.some(doc => doc.dept === d) || gaps.some(m => m.dept === d)).map((dept) => (
              <div key={dept} style={{ display: 'contents' }}>
                <div className="fl-dept"><span>{dept}<small>{!missingOnly && <>서류 {visible.filter((d) => d.dept === dept).reduce((n, d) => n + d.count, 0)}건</>}
                  {gaps.some(m => m.dept === dept) && <span style={{ display: 'block' }}>누락 {gaps.filter(m => m.dept === dept).length}건</span>}</small></span></div>
                {flow.stages.map((s) => {
                  const docs = visible.filter((d) => d.dept === dept && d.stage === s.id)
                  const miss = gaps.filter((m) => m.dept === dept && stageForMissing(m.kind, flow.stages) === s.id)
                  return (
                    <div key={s.id} className="fl-cell" data-stage={s.label}>
                      {docs.map(card)}
                      {miss.map((m) => (
                        <div key={m.kind + ":" + m.why} className={`fl-doc missing ${near ? 'dim' : ''}`}>
                          <div className="t"><span>{m.label}</span><span className="w">빠짐</span></div>
                          <div className="s">{m.why}</div>
                        </div>
                      ))}
                    </div>
                  )
                })}
              </div>
            ))}
          </div></div>}
          {selDoc && <FlowDocument key={selDoc.id} flow={flow} doc={selDoc} source={source}
            selectedNumber={slip && selDoc.numbers.includes(slip) ? slip : undefined}
            onSelect={(id,number) => { clearFilters(); select(id,number) }} onClose={() => setSel(null)} />}
          </div>
          {!listView && <div className="fl-legend">
            <span><span className="fl-link">← 링크 칸·LOT·시리얼·첨부</span> 강한 연결: ERP가 기록으로 이어 줌</span>
            <span><span className="fl-link weak">← AI·본문 글자</span> 약한 연결: 사람이나 AI가 글자를 보고 이어야 함</span>
            <span><span className="fl-doc">ERP 서류</span></span>
            <span><span className="fl-doc erp_file">ERP 첨부 파일</span></span>
            <span><span className="fl-doc outside">ERP 밖 파일</span></span>
            <span><span className="fl-doc copilot">Copilot 기록</span></span>
            <span><span className="fl-doc missing">빠진 서류</span></span>
          </div>}
          </>}
          {!filtered && view!=='engineering' && <div className="fl-bottom">
            <div className="panel">
              <h3 style={{ marginTop: 0, fontSize: 15 }}>부서별 다음 할 일</h3>
              {flow.actions.length === 0 ? <p className="muted">권장 조치가 없어요.</p> : (
                <ul className="fl-acts">{flow.actions.map((a, i) => <li key={i}><b>{a.owner}</b>{a.what}</li>)}</ul>
              )}
            </div>
            <div className="panel">
              <h3 style={{ marginTop: 0, fontSize: 15 }}>빠진 연결</h3>
              {flow.missing.length === 0 ? <p className="muted">조회한 범위에서 빠진 서류가 없어요.</p> : (
                <ul className="fl-acts">{flow.missing.map((m) => <li key={m.kind + ":" + m.why}><b>{m.label}</b>{m.why}</li>)}</ul>
              )}
              <p className="muted small">연결 원본 · {flow.erp}</p>
            </div>
          </div>}
        </>
      )}
    </section>
  )
}
