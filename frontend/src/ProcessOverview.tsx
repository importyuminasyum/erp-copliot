import { ProgressRail } from './DocumentProgress'
import { progressModel } from './progressModel'
import { lotStatus } from './lotStatus'
import type { Flow } from './FlowView'
import type { Source } from './types'
import { DepartmentDetails, DepartmentMap, type Focus } from './DepartmentMap'
import { departmentModel } from './departmentModel'
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import FlowInspector, { type InspectionTarget } from './FlowInspector'
import FlowTrace from './FlowTrace'
import { useFlowSplit } from './useFlowSplit'
import './process-overview.css'
import { AnswerContext, chatMarks, type AnswerMarks, type BeginAnswer } from './answerMarks'
import './answer-marks.css'

const FlowSpace = lazy(() => import('./FlowSpace'))

type Props = {
  initialDoc?: string
  departments: boolean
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
  const [focus, setFocus] = useState<Focus>(null)
  const progress = useMemo(() => progressModel(flow), [flow])
  const model = useMemo(() => departmentModel(flow), [flow])
  const [marks,setMarks]=useState<AnswerMarks|null>(()=>source==='live'
    ? chatMarks(flow,new URLSearchParams(location.hash.split('?')[1]).get('evidence'),pinnedPath,props.initialDoc) : null)
  const lastSelection=useRef({target,pinnedPath})
  const generation=useRef(0)
  const clearMarks=()=>{
    generation.current++
    setMarks(null)
    // 채팅에서 넘어온 최초 강조가 다른 보기에서 돌아올 때 되살아나지 않게 한다.
    const [path,query]=location.hash.split('?')
    const params=new URLSearchParams(query)
    if (params.has('evidence')) {
      params.delete('evidence')
      history.replaceState(history.state,'',path+(params.size?'?'+params:''))
    }
  }
  const beginAnswer:BeginAnswer=()=>{
    clearMarks()
    const current=generation.current
    return next=>{if (generation.current===current) setMarks(next)}
  }
  useEffect(()=>{
    if (lastSelection.current.target!==target || lastSelection.current.pinnedPath!==pinnedPath) clearMarks()
    lastSelection.current={target,pinnedPath}
  },[target,pinnedPath])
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
  const close = useCallback(() => {
    if (!target) setFocus(null)
    setStack([])
    const el = origin.current
    if (el?.isConnected) el.focus({ preventScroll: true })
  }, [target])
  const open = !!target || !!(props.departments && focus)
  useEffect(() => {
    if (!open) return
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented && !document.querySelector('dialog[open]')) close()
    }
    document.addEventListener('keydown', escape)
    return () => document.removeEventListener('keydown', escape)
  }, [open, close])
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
  const restricted = results.filter(r => r.shipping_status === 'restricted').length
  const pendingCount = pending.length
  const failed = flow.docs.filter(d =>
    ['incoming_inspection', 'recheck_report'].includes(d.kind) && d.status === '불합격')
  const failure = failed.sort((a,b) => (b.date ?? '').localeCompare(a.date ?? ''))[0]
  const shippedEarlier = failure?.kind === 'recheck_report' && failure.date && flow.trace?.nodes.some(n =>
    n.shipped?.date && n.shipped.date.slice(0, 10) < failure.date!.slice(0, 10))
  const notice = failure ?? flow.docs.find(d => d.kind === 'nonconformance' && d.status === 'Open')
    ?? flow.docs.find(d => d.kind === 'customer_claim' && d.status === 'Open')
  const unit = outputUnit(flow)
  const status = 'ERP ' + lotStatus(flow.lot_blocked)
  const issue = failure ? failure.kind === 'recheck_report' ? '자재 재검사 불합격' : '입고 검사 불합격' :
    notice?.kind === 'customer_claim' ? '고객 클레임 접수' : '부적합 보고 접수'
  const departmentProps = {
    flow, model, focus, onDoc,
    onFocus: (next: Focus) => { clearMarks(); setStack([]); setFocus(next) },
  }
  const traceProps = {
    flow, progress, failure, marks, onDoc, stageOf, onStage, onNode, selection, selectedStage: stage,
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
        <div><h3>{flow.lot}</h3><span className={'pill ' + (flow.lot_blocked ? 'red' : failure ? 'amber' : 'gray')}>{status}</span></div>
        <div className="process-totals">
          <button onClick={() => onStage('')}>문서 <b>{flow.summary.docs}건</b> ›</button>
          <button className={'gap-filter' + (flow.missing.length ? ' has-gap' : '')} onClick={() => onStage('', true)}>누락 <b>{flow.missing.length}건</b> ›</button>
          {pendingCount > 0 && <button onClick={() => show({ type: 'list', mode: 'pending', stage: '' })}>승인 대기 <b>{pendingCount}건</b> ›</button>}
        </div>
      </header>
      <ProgressRail flow={flow} progress={progress} onDoc={onDoc} selected={doc?.id} />
      {notice && !props.departments && <div className={'trace-alert' + (failure ? ' fault' : '')}>
        <button data-answer={marks?.ids.has(notice.id)||undefined} onClick={() => onDoc(notice.id)}>
          <strong>{issue}{shippedEarlier && ' · 출하 후 발견'}</strong>
          <span>{notice.value || notice.note}</span>
          <small>{[notice.date, notice.number].filter(Boolean).join(' · ')} · 근거 보기 ›</small>
        </button>
        {failed.length > 1 && <button onClick={() => onStage('material')}>불합격 문서 {failed.length}건 보기 ›</button>}
        {results.length > 0 && <b>{failure ? '확인 대상' : '연결 제품'} {results.length}{unit} · {restricted ? '출하 확인 ' : '출하 '}{sent.length}{unit}
          {restricted > 0 && ' · 조회 제한 ' + restricted + unit}</b>}
      </div>}
      {marks && <div className="answer-strip" role="region" aria-label="답변 근거" data-path-only="">
        <strong>✦ 답변 근거</strong>
        <div className="answer-items">
          {marks.documents.map(d=><button key={JSON.stringify([d.id,d.number])} data-answer-doc={d.id}
            onClick={()=>onDoc(d.id,flow.docs.find(x=>x.id===d.id)?.numbers.includes(d.number)?d.number:undefined)}>{d.label} · {d.number}</button>)}
          {marks.nodes.map(n=><span key={n.id}>{n.label}</span>)}
        </div>
        <button className="answer-clear" onClick={clearMarks}>강조 해제</button>
      </div>}
      {props.departments ? <DepartmentMap {...departmentProps} progress={progress} selected={doc?.id} marks={marks} /> :
      spatial ? <Suspense fallback={<p role="status">3D 업무 흐름 준비 중…</p>}>
        <FlowSpace {...traceProps} selectedDoc={doc?.id} onChangePin={changePin} />
      </Suspense> : <FlowTrace {...traceProps} />}
    </section>
    {split.divider}
    <AnswerContext.Provider value={beginAnswer}>
    {props.departments && !target ? <DepartmentDetails source={source} {...departmentProps} /> :
    <FlowInspector notice={notice} issue={issue} onProduct={id => {
      if (pinnedPath) changePin(id)
      onNode(id)
    }} pinnedPath={pinnedPath} split={split.previewSplit} flow={flow} source={source} pending={pending} stageOf={stageOf} target={target}
      onOpen={next => setStack(prev => [...prev, next])}
      onSwitch={id => setStack(prev => [...prev.slice(0, -2), { type: 'doc', id }, { type: 'doc', id, original: true }])}
      onBack={stack.length > 1 ? () => setStack(prev => prev.slice(0,-1)) : undefined} onClose={close} />}
    </AnswerContext.Provider>
    <div className="process-foot">문서 연결 · 강한 연결 {flow.summary.strong}건 · 약한 연결 {flow.summary.weak}건 · 첨부·외부 파일 {flow.summary.outside}건</div>
  </div>
}
