import type { Flow } from './FlowView'
import type { Source } from './types'
import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import FlowInspector, { type InspectionTarget } from './FlowInspector'
import FlowTrace from './FlowTrace'
import { useFlowSplit } from './useFlowSplit'
import './process-overview.css'

const FlowSpace = lazy(() => import('./FlowSpace'))

type Props = {
  initialDoc?: string
  spatial: boolean
  flow: Flow
  source: Source | null
  pending: Flow['docs']
  pinnedPath: string | null
  onPin: (id: string | null) => void
  stageOf: (kind: string) => string
}

function outputUnit(flow: Flow) {
  return flow.stages.filter(s => s.id.startsWith('level') && s.items.length).length > 1 ? '대' : '개'
}

export default function ProcessOverview(props: Props) {
  const { flow, source, pending, stageOf, pinnedPath, onPin, spatial } = props
  const [stack, setStack] = useState<InspectionTarget[]>(() => {
    const number = props.initialDoc
    const doc = number && flow.docs.find(d => d.numbers.includes(number))
    return doc ? [{ type: 'doc', id: doc.id, number }] : []
  })
  const target = stack[stack.length - 1]
  const original = target?.type === 'doc' && !!target.original
  const split = useFlowSplit(original)
  // 고정 해제 직후에는 현재 문서의 자동 강조 대신 전체 경로를 보여 준다.
  const [clearedTarget, setClearedTarget] = useState<InspectionTarget>()
  const changePin = (id: string | null) => {
    setClearedTarget(id === null ? target : undefined)
    onPin(id)
  }
  const origin = useRef<HTMLElement | null>(null)
  const [dockTop, setDockTop] = useState(false)
  const show = (next: InspectionTarget) => setStack([next])
  const close = () => {
    setStack([])
    const el = origin.current
    if (el?.isConnected) el.focus({ preventScroll: true })
  }
  const open = !!target
  useEffect(() => {
    if (!open) return
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented && !document.querySelector('dialog[open]')) close()
    }
    document.addEventListener('keydown', escape)
    return () => document.removeEventListener('keydown', escape)
  }, [open])
  const onStage = (stage: string, onlyGaps = false) => show({ type: 'list', stage, mode: onlyGaps ? 'missing' : 'all' })
  const onDoc = (id: string, number?: string) => show({ type: 'doc', id, number })
  const onNode = (id: string) => target?.type === 'node' && target.id === id ? close() : show({ type: 'node', id })
  // 제품에서 관련 문서를 열어도 선택한 제품의 앞뒤 경로는 그대로 유지한다.
  const product = [...stack].reverse().find(t => t.type === 'node')
  const doc = target?.type === 'doc' ? flow.docs.find(d => d.id === target.id) : undefined
  const stage = target?.type === 'list' ? target.stage : doc ? doc.stage : undefined
  const inferredPath = product?.id ?? (doc && flow.trace?.nodes.find(n =>
    (doc.serial && n.label === doc.serial) || (doc.stage === 'material' && n.kind === 'lot'))?.id) ?? null
  const selection = pinnedPath ?? (clearedTarget === target ? null : inferredPath)
  const results = flow.outputs ?? []
  const sent = results.filter(r => r.delivery || r.customer)
  const pendingCount = pending.length
  const failed = flow.docs.filter(d =>
    ['incoming_inspection', 'recheck_report'].includes(d.kind) && d.status === '불합격')
  const failure = failed.sort((a,b) => (b.date ?? '').localeCompare(a.date ?? ''))[0]
  const notice = failure ?? flow.docs.find(d => d.kind === 'nonconformance' && d.status === 'Open')
    ?? flow.docs.find(d => d.kind === 'customer_claim' && d.status === 'Open')
  const unit = outputUnit(flow)
  const traceProps = {
    flow, failure, onDoc, stageOf, onStage, onNode, selection, selectedStage: stage,
    pinned: pinnedPath, onPin: original ? changePin : undefined,
    onReset: original || pinnedPath ? () => changePin(null) : close,
  }
  return <div ref={split.grid} style={split.style} className={'process-overview' + (dockTop ? ' dock-top' : '')} onClickCapture={e => {
    const trigger = (e.target as Element).closest('button')
    if (!trigger || trigger.closest('.flow-inspector.active, [data-path-only]')) return
    origin.current = trigger
    const rect = trigger.getBoundingClientRect()
    setDockTop(rect.top + rect.height / 2 > window.innerHeight / 2)
  }}>
    <section className={'overview-panel flow-board' + (spatial ? ' spatial-board' : '')}>
      <header className="process-title">
        <div><h3>{flow.lot}</h3><span className={'pill ' + (flow.lot_blocked ? 'red' : failure ? 'amber' : 'green')}>{flow.lot_blocked ? 'ERP 사용 중지' : 'ERP 사용 가능'}</span></div>
        <div className="process-totals">
          <button onClick={() => onStage('')}>문서 <b>{flow.summary.docs}건</b> ›</button>
          <button className={'gap-filter' + (flow.missing.length ? ' has-gap' : '')} onClick={() => onStage('', true)}>누락 <b>{flow.missing.length}건</b> ›</button>
          {pendingCount > 0 && <button onClick={() => show({ type: 'list', mode: 'pending', stage: '' })}>승인 대기 <b>{pendingCount}건</b> ›</button>}
        </div>
      </header>
      {notice && <div className={'trace-alert' + (failure ? ' fault' : '')}>
        <button onClick={() => onDoc(notice.id)}>
          <strong>{failure ? failure.kind === 'recheck_report' ? '자재 재검사 불합격' : '입고 검사 불합격' :
            notice.kind === 'customer_claim' ? '고객 클레임 접수' : '부적합 보고 · 본문 연결'}</strong>
          <span>{notice.value || notice.note}</span>
          <small>{[notice.date, notice.number].filter(Boolean).join(' · ')} ›</small>
        </button>
        {failed.length > 1 && <button onClick={() => onStage('material')}>불합격 문서 {failed.length}건 보기 ›</button>}
        {results.length > 0 && <b>{failure ? '확인 대상' : '연결 제품'} {results.length}{unit} · 출하 {sent.length}{unit}</b>}
      </div>}
      {spatial ? <Suspense fallback={<p role="status">3D 업무 흐름 준비 중…</p>}>
        <FlowSpace {...traceProps} selectedDoc={doc?.id} onChangePin={changePin} />
      </Suspense> : <FlowTrace {...traceProps} />}
    </section>
    {split.divider}
    <FlowInspector split={split.previewSplit} flow={flow} source={source} pending={pending} stageOf={stageOf} target={target}
      onOpen={next => setStack(prev => [...prev, next])}
      onSwitch={id => setStack(prev => [...prev.slice(0, -2), { type: 'doc', id }, { type: 'doc', id, original: true }])}
      onBack={stack.length > 1 ? () => setStack(prev => prev.slice(0,-1)) : undefined} onClose={close} />
    <div className="process-foot">문서 연결 · 강한 연결 {flow.summary.strong}건 · 약한 연결 {flow.summary.weak}건 · 첨부·외부 파일 {flow.summary.outside}건</div>
  </div>
}
