import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { chatStream, getWorkFlow, INTERNAL, listWorkDocuments } from './api'
import { assignmentStatus } from './progressModel'
import './document-progress.css'
import { CaseLinks } from './CaseLinks'
import WorkCaseOriginal from './WorkCaseOriginal'
import { caseLink, caseStates, tasks, type DocumentPage, type Team, type WorkFlow } from './workcase'
import './workcase.css'

const CaseBlock = lazy(()=>import('./CaseBlock'))
const departments: Record<string,string> = {
  purchase_order:'구매', receipt:'자재', incoming_inspection:'품질', lot:'자재',
  work_order:'생산', production:'생산', delivery:'영업', sales_order:'영업',
  drawing:'설계', design_change:'설계', item:'설계',
}

type Props = { team: Team; number?: string; focus?: string; batch: string }

function QualityLinks({lot,fallback}:{lot?:string; fallback?:boolean}) {
  const params = new URLSearchParams({from:'inspection'})
  if (lot) params.set('lot',lot)
  return <div className="wc-shortcuts">
    <a href="#/agent">성적서 검사</a>
    {INTERNAL ? <a href={'#/requests?'+params}>{lot ? 'LOT '+lot+' 변경 요청 확인' : 'LOT 미확인 · 변경 요청 전체 보기'}</a>
      : <a href="#/requests">{fallback ? '내가 볼 수 있는 변경 요청' : '변경 요청 확인'}</a>}
  </div>
}

function CaseDetail({ data, focus }: {data: WorkFlow; focus?: string}) {
  const {team,number,steps,progress} = data
  const [spatial,setSpatial] = useState(false)
  const [yaw,setYaw] = useState(45)
  const assigned = progress?.tasks.flatMap(task=>{
    const index = steps.findIndex((s,i)=>s.kind===task.kind && s.number===task.number &&
      s.state!=='limited' && (i===0 || s.state==='confirmed' && s.kind!=='item'))
    return index < 0 ? [] : [{...assignmentStatus(progress,task),index,number:task.number}]
  }).sort((a,b)=>(b.days ?? -Infinity)-(a.days ?? -Infinity)) ?? []
  const [marks, setMarks] = useState<number[]>(() => focus ? focus.split(',').map(Number).filter(i => steps[i]) : [])
  const [selected, setSelected] = useState(marks[0] ?? 0)
  const [preview,setPreview] = useState(false)
  const evidence = useRef<HTMLElement>(null)
  const originalButton = useRef<HTMLButtonElement>(null)
  const showEvidence = () => {
    if (!window.matchMedia('(max-width:760px)').matches) return
    evidence.current?.focus({preventScroll:true})
    evidence.current?.scrollIntoView({block:'start'})
  }
  useEffect(()=>{ if (marks.length) showEvidence() },[marks])
  function selectStep(index:number) {
    if (index!==selected) setPreview(false)
    setSelected(index)
  }
  function closeOriginal() {
    setPreview(false)
    requestAnimationFrame(()=>originalButton.current?.focus())
  }
  const [answer, setAnswer] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const active = useRef<AbortController | null>(null)
  useEffect(() => () => active.current?.abort(), [])
  const row = steps[selected]
  const flagged = steps.filter(s => s.state === 'attention')
  const limited = steps.filter(s => s.state === 'limited')
  const todo = steps.find(s => s.state === 'attention' && s.action) ??
    steps.find(s => s.state !== 'confirmed' && s.action) ?? steps.find(s => s.action)
  const lot = steps.find(s => s.kind === 'lot' && s.state !== 'limited' && s.state !== 'unknown')?.number
  async function ask(question: string) {
    if (active.current) return
    const controller = new AbortController()
    active.current = controller
    setPreview(false)
    setBusy(true); setError(''); setAnswer(''); setMarks([])
    try {
      await chatStream({mode:'erp', workcase:{team,number}, question, history:[]}, controller.signal, ev => {
        if (controller.signal.aborted) return
        if (ev.error) setError(ev.error)
        if (ev.text) setAnswer(prev => prev + ev.text)
        if (ev.case_focus) {
          const next = ev.case_focus.filter(i => steps[i])
          setMarks(next)
          if (next.length) selectStep(next[0])
        }
      })
    } catch (e) {
      if (!controller.signal.aborted) setError((e as Error).message)
    } finally {
      active.current = null
      if (!controller.signal.aborted) setBusy(false)
    }
  }
  if (!row) return <p role="status">확인할 수 있는 문서 단계가 없습니다.</p>
  const originalNumber = INTERNAL && row.original===true && row.state!=='limited' ? row.number : null
  return <article className="wc-detail">
    <header className="wc-title">
      <div><span>{team} · {tasks[team].start}</span><h3>{number}</h3></div>
      <div className="wc-stats">
        <span>검토 필요 <b>{flagged.length}</b></span>
        <span>미확인 <b>{steps.filter(s => s.state === 'unknown').length}</b></span>
        <span>조회 제한 <b>{limited.length}</b></span>
      </div>
    </header>
    <div className="progress-evidence wc-due">
      {steps[0].approval_pending && <div><b>{team} · 승인 대기</b><span>ERP 결재 상태 · 기한 미확인</span></div>}
      {assigned.map((e,i)=><button key={i} data-tone={e.late?'late':'wait'} onClick={()=>selectStep(e.index)}>
        <b>{e.route} · {e.text}</b><span>{e.number} · {e.why} · {progress?.today} 기준 ›</span>
      </button>)}
      {(progress?.limited || progress?.error) && <small>배정 정보를 모두 확인할 수 없습니다.</small>}
    </div>
    <div className="wc-mini wc-order">
      <div role="group" aria-label="부서 문서 표시 방식">
        <button aria-pressed={!spatial} onClick={()=>setSpatial(false)}>2D 문서</button>
        <button aria-pressed={spatial} onClick={()=>setSpatial(true)}>3D 문서</button>
      </div>
      <span>문서 확인 순서 · 단계를 누르면 아래에 근거가 표시됩니다.</span>
      {spatial && <label>시점 회전 <input type="range" min="-135" max="225" value={yaw}
        onChange={e=>setYaw(Number(e.target.value))}/></label>}
    </div>
    <ol className={'wc-track'+(spatial?' wc-spatial':'')} aria-label={team+' 문서 확인 순서'}>
      {steps.map((s,i) => {
        const event = assigned.find(e=>e.index===i)
        return <li key={i}>
        <button aria-pressed={i === selected} onClick={() => selectStep(i)}
          className={s.state + (marks.includes(i) ? ' evidence' : '')}>
          <small>{String(i+1).padStart(2,'0')} {departments[s.kind] ?? team} <span>{caseStates[s.state]}</span></small>
          {spatial && <Suspense fallback={<span>3D 준비 중…</span>}><CaseBlock step={s} late={!!event?.late}
            selected={i===selected} marked={marks.includes(i)} yaw={yaw} index={i} /></Suspense>}
          {event && <b className={'case-due'+(event.late?' late':'')}>{event.text}</b>}
          {s.approval_pending && <b className="case-due">승인 대기</b>}
          <strong>{s.label}</strong><span>{s.number || (s.state === 'limited' ? '열람 범위 제한' : s.via || '근거 확인 필요')}</span>
          {!!s.facts.length && s.state !== 'limited' && <span className="wc-brief">{s.facts[s.kind === 'purchase_order' && s.facts.length > 1 ? 1 : 0]}</span>}
        </button>
      </li>})}
    </ol>
    {limited.length > 0 && <p className="wc-note">조회 제한은 현재 계정으로 판단할 수 없는 항목입니다. 누락으로 집계하지 않습니다.</p>}
    <div className={'wc-body'+(preview ? ' with-original' : '')}>
      <section className="wc-evidence" ref={evidence} tabIndex={-1} aria-label="선택한 단계의 근거">
        <div className="wc-mini">선택한 단계 · {caseStates[row.state]}</div>
        <h4>{row.label} {row.number}</h4>
        {originalNumber && <button className="wc-open-print" aria-expanded={preview} disabled={busy}
          ref={originalButton} onClick={()=>setPreview(!preview)}>{preview ? '근거만 보기' : 'ERP 원본 보기'}</button>}
        {row.via && <p className="wc-via">연결 근거 · {row.via}</p>}
        <ul>{row.facts.map((v,i) => <li key={i}>{v}</li>)}</ul>
        {row.action && <div className="wc-next"><strong>이 단계에서 할 일</strong><p>{row.action}</p></div>}
        {lot && <div className="wc-shortcuts">
          <a href={'#/flow?lot='+encodeURIComponent(lot)}>LOT 영향 경로 보기</a>
          <a href={'#/flow?lot='+encodeURIComponent(lot)+'&view=3d'}>3D로 보기</a>
        </div>}
        {team === '품질' && <QualityLinks lot={lot ?? undefined}/>}
      </section>
      {preview && originalNumber && <WorkCaseOriginal key={selected}
        team={team} number={number} index={selected} kind={row.kind}
        label={row.label} stepNumber={originalNumber} onBack={closeOriginal}/>}
      <section className="wc-ask" aria-label="문서 질문">
        <div className="wc-mini">AI 에이전트 · 원본 재조회</div>
        <h4>이 문서에 질문하기</h4>
        <div>{[tasks[team].question, '누락되거나 확인이 필요한 기록은?', '다음에 해야 할 일은?'].map(q =>
          <button key={q} disabled={busy} onClick={() => ask(q)}>{q}</button>)}</div>
        {busy && <p role="status">ERP 원본을 다시 확인하고 있습니다.</p>}
        {error && <p role="alert" className="error">{error}</p>}
        {answer && <p className="wc-answer" aria-live="polite">{answer}</p>}
        <a href={caseLink(team,number,'chat')}>직접 질문하기 →</a>
      </section>
    </div>
    {todo && todo !== row && <button className="wc-priority" onClick={() => selectStep(steps.indexOf(todo))}>
      <b>다음 확인 · {todo.label}</b>{todo.action}</button>}
  </article>
}

export default function WorkCaseView({ team, number, focus, batch }: Props) {
  const [query,setQuery] = useState('')
  const [offset,setOffset] = useState(0)
  const [list,setList] = useState<DocumentPage>()
  const [error,setError] = useState('')
  const [docError,setDocError] = useState('')
  const [data,setData] = useState<WorkFlow>()
  const [version,refresh] = useState(0)
  const selected = number ?? list?.numbers[0]
  useEffect(() => {
    const controller = new AbortController()
    setList(undefined); setError('')
    const timer = window.setTimeout(() => {
      listWorkDocuments(team,query.trim(),offset,controller.signal)
        .then(v => { if (!controller.signal.aborted) setList(v) })
        .catch(e => { if (!controller.signal.aborted) setError(e.message) })
    },query ? 240 : 0)
    return () => { controller.abort(); clearTimeout(timer) }
  },[team,query,offset,version])
  useEffect(() => {
    setData(undefined); setDocError('')
    if (!selected || !list) return
    const controller = new AbortController()
    getWorkFlow({team,number:selected},controller.signal)
      .then(v => { if (!controller.signal.aborted) setData(v) })
      .catch(e => { if (!controller.signal.aborted) setDocError(e.message) })
    return () => controller.abort()
  },[team,selected,list,version])
  const clearNumber = () => { if (number) window.location.hash = caseLink(team) }
  const placeholder = tasks[team].start
  return <section className="view scroll wc">
    <div className="toolbar">
      <div><h2>부서별 업무 흐름</h2><p className="muted">ERP에서 열람할 수 있는 {placeholder}부터 이어지는 기록을 확인하세요.</p></div>
      <div className="page-actions">
        <a href={'#/flow' + (batch ? '?lot=' + encodeURIComponent(batch) : '')}>LOT 흐름도</a>
        <button onClick={() => refresh(n => n + 1)}>새로고침</button>
      </div>
    </div>
    <CaseLinks selected={team}/>
    {error ? <div role="alert" className="panel wc-error"><strong>{error}</strong>
      <p>다른 부서의 허용된 문서를 선택하거나 ERP 담당자에게 열람 범위를 확인하세요.</p>
      {team === '품질' && <QualityLinks fallback/>}
    </div> : <div className="wc-grid">
      <section className="wc-list" aria-label={placeholder+' 목록'}>
        <h3>{placeholder} 선택</h3>
        <input type="search" aria-label={placeholder+' 번호 검색'} placeholder="번호 검색" value={query} maxLength={100}
          onChange={e=>{ setQuery(e.target.value); setOffset(0); clearNumber() }}/>
        {list ? <>
          <div className="wc-rows">{list.numbers.map(n => <a key={n} href={caseLink(team,n)}
            aria-current={n === selected ? 'true' : undefined}>{n}</a>)}</div>
          {list.limited && <p className="wc-note">열람할 수 없는 문서는 표시하지 않습니다.</p>}
          {!list.numbers.length && <p>{query ? '일치하는 번호가 없습니다.' : '조회 가능한 문서가 없습니다.'}</p>}
          {(!!offset || list.more) && <div className="wc-pages">
            <button disabled={!offset} onClick={()=>{ setOffset(offset-list.page_size);clearNumber() }}>이전</button>
            <button disabled={!list.more} onClick={()=>{ setOffset(offset+list.page_size);clearNumber() }}>다음</button>
          </div>}
        </> : <p role="status">목록 조회 중…</p>}
      </section>
      {docError ? <p className="panel wc-error" role="alert">{docError}</p> :
        data && data.number === selected && list ? <CaseDetail key={team+selected+version+(focus || '')} data={data} focus={focus}/> :
        <p className="panel muted" role="status">{selected ? '원본과 연결 기록을 조회하고 있습니다…' : '목록에서 문서를 선택하세요.'}</p>}
    </div>}
  </section>
}
