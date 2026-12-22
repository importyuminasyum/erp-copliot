import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { Progress } from './progressModel'
import { eventTitle } from './DocumentProgress'
import type { Flow } from './FlowView'
import type { AnswerMarks } from './answerMarks'
import type { ImpactNode } from './types'
import { ecnImpacts, traceLayout, traceOutputIds, withSuppliers, type Trace } from './traceLayout'
import './flow-trace.css'

type Stage = Flow['stages'][number]
const symbols = {
  supplier: 'M3 21V10l6 3v-3l6 3V5h4l2 16H3ZM7 17h1m3 0h1m3 0h1',
  material: 'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5v4',
  module: 'M9 3h6l1 2.5 2.8.3 3 5.2-1.6 2.2 1 2.5-3.4 4.1-2.8-.4-1.6 2.1h-4L8 19l-3 .3-2.5-4.6L4 12.5 2.5 10 5.2 5.6 8 5.8ZM16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  product: 'M2 21h12l-1-4H4zM6 17l-2-6 5-6m3 3-4 4 2 5m3-12 6 3v3l-7-2m6 2-2 3 2 2m2-5 2 3-2 2M13 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0',
  customer: 'M2 6h12v11H9m-4 0H2V6m12 3h4l4 5v3h-2m-4 0h-2m1-4h6M9 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0m11 0a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
}

const names = { supplier: '구매 · 공급', material: '입고 · 검사', module: '중간 조립', product: '완제품 조립', customer: '고객 출하' }

function stageType(s: Stage, final: boolean) {
  if (s.id === 'supplier' || s.id === 'material' || s.id === 'customer') return s.id
  return final ? 'product' : 'module'
}

type Doc = Flow['docs'][number]
export type TraceProps = {
  progress: Progress
  flow: Flow
  stageOf: (kind: string) => string
  marks: AnswerMarks | null
  failure?: Doc
  onDoc: (id: string, number?: string) => void
  onStage: (id: string, onlyGaps?: boolean) => void
  selection: string | null
  selectedStage?: string
  pinned: string | null
  onPin?: (id: string | null) => void
  onNode: (id: string) => void
  onReset: () => void
}

type Wire = { d: string; from: string; to: string }

// 카드 안에서 실제로 렌더링된 시리얼 버튼의 테두리를 연결한다.
// 휴대폰에서는 같은 제품에 쓰인 모듈을 묶어 위에서 아래로 연결한다.
function measurePaths(map: HTMLElement, trace: Trace): Wire[] {
  const frame = map.getBoundingClientRect()
  const vertical = getComputedStyle(map).flexDirection === 'column'
  const ports = new Map<string, DOMRect>()
  map.querySelectorAll<HTMLElement>('[data-port]').forEach(el => {
    const anchor = vertical ? el.closest('.port-group') ?? el : el
    ports.set(el.dataset.port!, anchor.getBoundingClientRect())
  })
  return trace.edges.flatMap(({ source: from, target: to }) => {
    const a = ports.get(from)
    const b = ports.get(to)
    if (!a || !b) return []
    const x = a.left - frame.left + (vertical ? a.width / 2 : a.width)
    const y = a.top - frame.top + (vertical ? a.height : a.height / 2)
    const endX = b.left - frame.left + (vertical ? b.width / 2 : -2)
    const endY = b.top - frame.top + (vertical ? -2 : b.height / 2)
    const bendX = (x + endX) / 2
    const bendY = (y + endY) / 2
    const curve = vertical ? `${x} ${bendY} ${endX} ${bendY}` : `${bendX} ${y} ${bendX} ${endY}`
    return [{ from, to, d: `M${x} ${y} C${curve} ${endX} ${endY}` }]
  })
}

function useWires(trace: Trace) {
  const map = useRef<HTMLDivElement>(null)
  const [wires, setWires] = useState<Wire[]>([])
  useLayoutEffect(() => {
    const el = map.current!
    const measure = () => setWires(measurePaths(el, trace))
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    el.querySelectorAll('.process-step, [data-port], .port-group').forEach(target => observer.observe(target))
    measure()
    return () => observer.disconnect()
  }, [trace])
  return { map, wires }
}

type PortNode = ImpactNode | { kind: 'supplier'; id: string; label: string }

export default function FlowTrace({ flow, progress, stageOf, failure, marks, onDoc, onStage, selection, selectedStage, onNode, onReset, pinned, onPin }: TraceProps) {
  const { suppliers, trace } = useMemo(() => withSuppliers(flow), [flow])
  const { map, wires } = useWires(trace)
  const ecn = useMemo(() => ecnImpacts(flow), [flow])
  // 경로를 미리 보는 동안에도 오른쪽 패널이 가리키는 선택은 유지한다.
  const [peekId, setPeekId] = useState<string | null>(null)
  const focusId = pinned ?? (marks ? null : peekId)
  const peek = suppliers.find(n => n.id === focusId) ?? trace.nodes.find(n => n.id === focusId)
  const pathId = peek?.id ?? selection
  const { rows, tallest, related, shippedPath, pathNode, pathEdge } = traceLayout(trace, pathId)
  const levels = flow.stages.filter(s => s.id.startsWith('level'))
  const last = levels[levels.length - 1]
  const units = trace.nodes.filter(n => n.kind === 'unit')
  const outputIds = traceOutputIds(flow)
  const outputs = units.filter(n => n.shipped || n.shipping_status === 'restricted' || outputIds.has(n.id))
  const openClaims = flow.docs.filter(d => d.kind === 'customer_claim' && d.status === 'Open')
  const supplierPath = peek?.kind === 'supplier'
  const customers = supplierPath ? trace.nodes.filter(n => n.kind === 'customer' && related.has(n.id)) : []
  const active = (id: string) => marks ? marks.ids.has(id) : pathNode(id)
  const activeWire = (from: string, to: string) => marks ? active(from) && active(to) : pathEdge(from, to)
  const claim = (n: ImpactNode) => openClaims.find(d => d.serial === n.label)
  const badge = (n: PortNode) => {
    if (n.kind === 'supplier') return ''
    if (n.kind === 'lot') return failure ? (failure.kind === 'recheck_report' ? '재검사 불합격' : '입고 검사 불합격') : flow.lot_blocked ? '사용 중지' : '자재 LOT'
    if (n.kind === 'customer') return '출하 고객'
    if (n.shipping_status === 'restricted') return '출하 조회 제한'
    if (n.shipped) return claim(n) ? '출하 · 클레임 접수' : '출하됨'
    if (outputs.includes(n)) return '출하 기록 없음'
    return ''
  }

  const context = (n: PortNode) => {
    if (n.kind === 'supplier') {
      const destination = customers.length ? customers[0].label + (customers.length > 1 ? ' 외 ' + (customers.length - 1) + '곳' : '') : '출하 고객 미확인'
      return 'LOT ' + flow.lot + ' → ' + destination
    }
    if (n.kind === 'lot') return [n.item_code, failure?.value, failure?.date].filter(Boolean).join(' · ')
    if (n.shipped) return [n.shipped.customer, n.shipped.date?.slice(0, 10)].filter(Boolean).join(' · ')
    const linked = outputs.filter(o => related.has(o.id) && o.id !== n.id)
    if (linked.length) {
      const more = linked.length > 1 ? ' 외 ' + (linked.length - 1) + '건' : ''
      const customer = n.kind === 'unit' && linked.length === 1 && linked[0].shipped?.customer
      return ['연결 제품 ' + linked[0].label + more, customer].filter(Boolean).join(' → ')
    }
    return [n.item_name || n.item_code, n.made_at?.slice(0, 10)].filter(Boolean).join(' · ')
  }

  const port = (n: PortNode) => {
    const affected = n.kind === 'unit' && ecn.has(n.label)
    const cls = affected ? 'fault' : n.kind === 'supplier' ? 'supplier' :
      n.kind === 'lot' ? failure ? 'fault' : '' : shippedPath.has(n.id) ? 'sent' : ''
    const label = badge(n)
    const isPinned = pinned === n.id
    return <button key={n.id} data-port={n.id} data-answer={marks?.ids.has(n.id)||undefined} data-path-only={onPin ? '' : undefined}
      aria-pressed={onPin ? isPinned : n.id === selection}
      title={onPin ? (isPinned ? '경로 고정 해제' : '원본을 유지하고 영향 경로 고정') : undefined}
      className={['trace-node', cls, active(n.id) ? '' : 'dim'].join(' ')}
      onPointerEnter={e => { if (!pinned && e.pointerType !== 'touch' && !e.buttons) setPeekId(n.id) }}
      onPointerLeave={() => setPeekId(null)}
      onFocus={e => { if (!pinned && e.currentTarget.matches(':focus-visible')) setPeekId(n.id) }}
      onBlur={() => setPeekId(null)}
      onClick={() => {
        setPeekId(null)
        if (onPin) onPin(isPinned ? null : n.id)
        else if (n.kind === 'supplier') onStage('supplier')
        else onNode(n.id)
      }}>
      {affected && <small>ECN 미적용 영향</small>}{label && <small>{label}</small>}<b>{n.label}</b>
      {n.kind === 'lot' && failure?.kind === 'recheck_report' && failure.date && <time>{failure.date}</time>}
    </button>
  }

  const stageCard = (s: Stage, index: number) => {
    const event = progress.byStage.get(s.id)
    const type = stageType(s, s === last && levels.length > 1)
    const name = type === 'module' && levels.length === 1 ? '생산' : names[type]
    const missing = flow.missing.filter(m => stageOf(m.kind) === s.id)
    const limited = flow.unavailable?.some(m => stageOf(m.kind) === s.id)
    const docs = flow.docs.filter(d => d.stage === s.id).reduce((n,d) => n + d.count, 0)
    const nodes = trace.nodes.filter(n => n.kind === 'lot' ? type === 'material' :
      n.kind === 'customer' ? type === 'customer' : s.id === 'level' + n.level)
      .sort((a,b) => rows.get(a.id)! - rows.get(b.id)!)
    const groups = new Map<string, ImpactNode[]>()
    for (const n of nodes) {
      const targets = type === 'module' ? trace.edges.filter(e => e.source === n.id).map(e => e.target) : []
      const key = targets.length ? JSON.stringify(targets) : n.id
      if (!groups.has(key)) groups.set(key, [])
      groups.get(key)!.push(n)
    }
    const quantities = [
      flow.received_qty != null ? '입고 ' + flow.received_qty.toLocaleString('ko-KR') + (flow.received_uom || '개') : '',
      flow.stock_qty != null ? '재고 ' + flow.stock_qty.toLocaleString('ko-KR') + '개' : '',
    ].filter(Boolean)
    const shipped = outputs.filter(n => n.shipped).length
    const restricted = outputs.some(n => n.shipping_status === 'restricted')
    const count = s.items.length
    const fact = type === 'supplier' ? (count ? '공급사 ' + count + '곳' : '공급사 미확인') :
      type === 'material' ? quantities.join(' · ') || s.detail || '' :
      type === 'customer' ? (restricted ? '출하 조회 제한' : shipped ? '출하 ' + shipped + (levels.length > 1 ? '대' : '개') : '출하 기록 미확인') :
      count ? count + (type === 'product' ? '대' : '개') + ' 생산' : '생산 기록 미확인'
    const title = type === 'material' ? flow.item_code : ['module','product'].includes(type) && count ? s.label : null
    const unknown = !count && !docs
    const issue = type === 'material' && failure
    // 한 곳만 출하한 경우 그 제품 쪽으로 고객 카드를 맞춘다.
    const offset = type === 'customer' && nodes.length === 1 ? (rows.get(nodes[0].id)! - (tallest - 1) / 2) * 36 : 0
    const lift = Math.min(155, Math.abs(offset) * 2)
    const style = offset < 0 ? { marginBottom: lift } : { marginTop: lift }
    return <div role="listitem" key={s.id} style={style}
      className={['process-step', type, selectedStage === s.id ? 'inspected' : '', issue ? 'fault' : '', unknown ? 'unknown' : ''].join(' ')}>
      <button className="step-body" onClick={() => onStage(s.id)} aria-label={name + ' 문서 보기'}>
        <span className="step-name">
          <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true"><path d={symbols[type]} /></svg>
          <span><span className="step-index">{String(index + 1).padStart(2, '0')}</span> {name}</span>
        </span>
        {title && <strong>{title}</strong>}
        <span className="step-fact">{fact}</span>
        <span className="step-date">{type === 'material' && s.date && '입고일 '}{s.date || '날짜 미확인'}
          {s.gap_days != null && s.gap_days >= 0 && flow.stages[index - 1]?.date && ' · +' + s.gap_days + '일'}
        </span>
      </button>
      <div className="stage-ports">
        {type === 'supplier' && suppliers.map(port)}
        {[...groups].map(([key, group]) => <div key={key} className="port-group">{group.map(port)}</div>)}
        {!nodes.length && !(type === 'supplier' && count) && <span className="unlinked">
          {s.items.length ? s.items.join(' · ') : '연결 기록 없음'}
        </span>}
      </div>
      <div className="step-docs">
        {event && event.type !== '처리' && <button className={'progress-stage' + (event.late?' late':'')}
          title={eventTitle(event)} onClick={()=>onDoc(event.id,event.itemTask ? undefined : event.number)}>
          {event.dept} · {event.text}
        </button>}
        {marks?.documents.filter(d=>d.stage===s.id).slice(0,3).map(d=>
          <button className="answer-doc" key={JSON.stringify([d.id,d.number])} data-answer-doc={d.id}
            onClick={()=>onDoc(d.id,flow.docs.find(x=>x.id===d.id)?.numbers.includes(d.number)?d.number:undefined)}>
            {d.label}<small>{d.number}</small>
          </button>)}
        <button className="step-count" aria-label={name + ' 문서 ' + docs + '건'} onClick={() => onStage(s.id)}>문서 {docs}건 ›</button>
        {missing.length ? <button className="step-missing" aria-label={name + ' 누락 ' + missing.length + '건 ' + missing.map(m => m.label).join(', ')} onClick={() => onStage(s.id,true)}>
          <b>누락 {missing.length}건</b><span>{missing.map(m => m.label).join(' · ')}</span>
        </button> : <span className="step-ok">{limited ? '일부 조회 제한' : unknown ? '기록 미확인' : '✓ 누락 없음'}</span>}
      </div>
    </div>
  }

  const paths = new Map<string, Wire>()
  for (const w of wires) {
    if (!paths.has(w.d) || activeWire(w.from, w.to)) paths.set(w.d, w)
  }
  return <section className="trace-panel" aria-label="업무 흐름과 제품별 영향 범위">
    <div className="trace-legend">
      {marks && <span style={{color:'#007861',fontWeight:700}}>◆ 답변 관련 항목</span>}
      {failure && <span className="fault-key">문제 발견</span>}
      {outputs.some(n => n.shipped) && <span className="sent-key">고객 출하 경로</span>}
      <span className="other-key">그 외 연결</span>
      {failure && <span className="trace-note">{units.length ? '연결된 제품은 개별 불량 여부를 확인해야 합니다.' : '이 LOT에 연결된 생산 기록이 없습니다.'}</span>}
      {peek && <div className="trace-peek" role="status">
        <strong>{pinned && <span className="trace-pin">경로 고정</span>}{peek.label}</strong>
        <b>{supplierPath ? '공급사' : badge(peek) || peek.item_name || peek.item_code}</b>
        <span>{context(peek)}</span>
      </div>}
    </div>
    <div className="trace-scroll">
      <div className="trace-map" role="list" ref={map}>
        <svg className="trace-lines" aria-hidden="true">
          <defs>
            {['sent','other','answer'].map(key => <marker id={'end-' + key} key={key} markerWidth="5" markerHeight="5" refX="4.6" refY="2.5" orient="auto">
              <path d="M0 0 L5 2.5 L0 5 Z" fill={key==='answer'?'#008870':key === 'sent' ? '#d05916' : '#6984af'} />
            </marker>)}
          </defs>
          {[...paths.values()].map(({from,to,d}) => {
            const hot = shippedPath.has(to) && (!from.startsWith('supplier:') || from === pathId)
            const lit = activeWire(from, to)
            const answered=marks && lit
            return <path key={d} data-answer={answered||undefined} data-wire={from+'>'+to} className={'trace-wire' + (hot ? ' sent' : '')}
              opacity={lit ? 1 : 0.13} d={d}
              markerEnd={answered?'url(#end-answer)':hot ? 'url(#end-sent)' : 'url(#end-other)'} />
          })}
        </svg>
        {flow.stages.map(stageCard)}
      </div>
    </div>
    <div className="trace-detail">
      {selection && <button className="trace-reset" data-path-only={onPin || pinned ? '' : undefined}
        onClick={onReset}>{pinned ? '고정 해제' : '전체 경로'}</button>}
      <span>{pinned && supplierPath && suppliers.length > 1 ? '여러 공급사가 납품한 LOT입니다. 제품별 공급사는 구분할 수 없습니다.' :
        pinned ? '같은 LOT에서 다른 문서를 열어도 경로가 유지됩니다.' :
        onPin && (suppliers.length || trace.nodes.length) ? '공급사·LOT·제품·고객을 눌러 경로를 고정하세요.' :
        units.length ? '문서나 제품을 선택하면 상세 정보가 열립니다.' : '단계를 선택하면 문서와 누락 사유가 표시됩니다.'}</span>
      {openClaims.map(c => <button key={c.id} onClick={() => onDoc(c.id)}>고객 클레임 · {c.serial || c.number} ›</button>)}
    </div>
  </section>
}
