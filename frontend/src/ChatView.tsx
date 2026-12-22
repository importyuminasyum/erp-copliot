import FileTasks from './FileTasks'
import { pageLabels } from './navigation'
import { caseLink, tasks, type WorkRef } from './workcase'
import { CaseLinks } from './CaseLinks'
import LotPicker from './LotPicker'
import { OriginCard } from './OriginResult'
import { useEffect, useRef, useState } from 'react'
import { PrivatePdf } from './AccessGate'
import { INTERNAL, agentStatus, chatStream, documentUrl, REPLAY, type ChatEvent, type ChatMode } from './api'
import { replayOnly, setReplay } from './replay'
import { examples } from './chatExamples'
import './chat.css'
import './inboxChat.css'

type Exchange = ChatEvent & { question: string; mode: ChatMode }
const modes = { auto: '자동', erp: 'ERP 조회', guide: '업무 안내', general: '일반 대화' }
const briefing = [
  ['오늘 할 일', '오늘 내가 할 일 알려줘'],
  ['인계 업무', '내가 인계받은 업무를 보여줘'],
  ['미처리 문서', '내 미처리 문서를 알려줘'],
  ['기한 지남', '기한이 지난 업무를 보여줘'],
]
const erp = [
  ['재고 조회', '이 LOT의 재고와 사용 상태를 알려줘'],
  ['출하 추적', examples.shipped],
  ['문서 연결', '누락된 문서가 있어?'],
  ['전체 승인 대기', '전체 승인 대기 중인 요청을 보여 줘'],
  ['공급사 추적', '이 LOT의 공급사와 출하 고객을 알려줘'],
  ['출하 기록 확인', '출하 기록이 없는 완제품은?'],
]
const help = [
  ['스캔 확인', '스캔 문서 인식 방법은?'],
  ['발주 잔량 조회', '발주 잔량을 확인하는 방법은?'],
  ['고객부터 역추적', '고객명으로 자재 LOT를 역추적하는 방법은?'],
  ['구매 문서 대조', '거래명세서를 ERP와 대조하는 방법은?'],
  ['발주와 입고', examples.purchase],
  ['입고 검사', '입고 검사 이력은 어디서 확인해?'],
  ['원본과 경로', '원본을 보면서 영향 경로를 고정하는 방법은?'],
  ['부분 반영', '부분 반영된 변경 요청의 재처리 절차는?'],
]
const general = [
  INTERNAL ? ['회의 준비', '품질 회의 안건을 작성하는 방법을 알려줘'] : ['발표 준비', 'ERP 시연 인사말을 두 문장으로 써줘'],
  ['용어 설명', 'ERP가 무엇인지 중학생도 이해할 수 있게 설명해 줘'],
  ['문장 다듬기', '“검토 후 회신 바랍니다”를 부드럽게 바꿔 줘'],
  ['아이디어', '회의를 짧게 진행하는 팁 세 가지를 알려줘'],
]

function ChatDocument({ run }: { run: string }) {
  const [open, setOpen] = useState(false)
  return <details onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>원본 PDF</summary>
    {open && <PrivatePdf key={run} run={run} page={1} />}
  </details>
}

function previous(key: string): Exchange[] {
  try {
    const rows = JSON.parse(sessionStorage.getItem(key) ?? '[]')
    if (Array.isArray(rows)) return rows.slice(-20)
  } catch { /* 탭 저장소가 차단돼도 대화 가능 */ }
  return []
}

export default function ChatView({ batch, run, workcase }: { batch: string; run?: string; workcase?: WorkRef }) {
  const example = new URLSearchParams(location.hash.split('?')[1]).get('example')
  const fromInbox = INTERNAL && !workcase && !run && example === 'briefing'
  const key = 'erp-chat:v1:' + (workcase ? workcase.team + '/' + workcase.number : run ?? batch)
  const [rows, setRows] = useState(() => REPLAY || INTERNAL ? [] : previous(key))
  const [mode, setMode] = useState<ChatMode>(workcase ? 'erp' : 'auto')
  const [draft, setDraft] = useState(() => {
    if (fromInbox) return briefing[0][1]
    return example === 'shipped' || example === 'purchase' ? examples[example] : ''
  })
  const [busy, setBusy] = useState(false)
  const [model, setModel] = useState('로컬 모델 확인 중')
  const controller = useRef<AbortController | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const log = useRef<HTMLDivElement>(null)
  const [lot, setLot] = useState<string>(() => workcase || fromInbox ? '' : window.history.state?.chatLot ?? batch)
  useEffect(() => {
    // 상세 화면을 봤다가 뒤로 왔을 때 해당 대화에서 마지막으로 조회한 LOT를 복원한다.
    window.history.replaceState({ ...window.history.state, chatLot: lot }, '')
  }, [lot])
  const [editingLot, setEditingLot] = useState(false)
  const [copied, setCopied] = useState<Exchange | null>(null)
  const [copyFailed, setCopyFailed] = useState<Exchange | null>(null)
  const follow = useRef(true)
  const last = rows[rows.length - 1]
  const linkedRun = rows.filter(r => !r.error && r.document && r.lot === lot).slice(-1)[0]?.document ?? (lot === batch ? run : undefined)
  const pendingPrompt = lot ? ['이 LOT 승인 대기', '이 LOT의 승인 대기 요청을 보여 줘'] : erp[3]
  const caseQuestions = workcase ? [
    ['업무 확인',tasks[workcase.team].question], ['연결 근거','문서가 어떻게 연결돼 있어?'],
    ['검토할 항목','누락되거나 제한된 기록은?'], ['다음 할 일','다음에 해야 할 일은?'],
  ] : []
  const suggestions = INTERNAL && last?.inbox_refs && mode !== 'guide' ? briefing.filter(([,q]) => q !== last.question)
    : workcase ? caseQuestions.filter(([,q]) => q !== last?.question) : last?.purchase ? [['검토 메모 초안', last.purchase.name + ' 구매 검토 메모 초안을 작성해줘']] : (mode === 'guide' || last?.guide) ? help.filter(([, q]) => q !== last?.question).slice(0, 3)
    : !lot ? [erp[3]] : last?.page === 'impact' ? [erp[0], erp[2], pendingPrompt]
    : last?.page === 'flow' ? [erp[1], pendingPrompt, ['입고 품질', '이 LOT의 입고 검사 이력을 보여줘']]
    : [erp[4], erp[5], erp[2]]
  const erpMode = mode === 'auto' || mode === 'erp'
  const prompts = workcase ? caseQuestions : mode === 'guide' ? help : mode === 'general' ? general : [
    ...(INTERNAL && !lot && !linkedRun ? briefing : []),
    ...(linkedRun ? [['성적서 근거', '이 성적서의 판정과 원문 근거를 알려줘']] : lot ? [erp[0]] : []),
    ...(lot ? [erp[1], erp[2]] : []),
    pendingPrompt,
    ...(lot && mode === 'erp' ? [erp[3]] : []),
    ...(lot && mode === 'erp' ? [erp[4], erp[5], ['설계 변경', '이 LOT의 품번별 최신 배포 ECN과 작업지시를 알려줘']] : []),
    ...(!INTERNAL && mode === 'erp' ? [['발주 잔량', 'PUR-ORD-2026-00001 입고 내역과 발주 잔량은?']] : []),
    ...(!lot && mode === 'auto' ? [help[2], help[3], help[4]] : []),
  ]
  const selectLot = (value: string) => {
    setEditingLot(false)
    if (value === lot) return
    if (run) {
      location.hash = '/chat?lot=' + encodeURIComponent(value)
      return
    }
    // 자재를 바꿔도 입력 중인 질문은 남겨 둔다. 사내 대화는 조회 대상별로 분리한다.
    if (INTERNAL) setRows([])
    setLot(value)
  }
  useEffect(() => {
    if (!REPLAY) agentStatus().then(s => setModel(s.model ?? '로컬 모델 꺼짐')).catch(() => setModel('연결 확인 필요'))
    return () => controller.current?.abort()
  }, [])
  useEffect(() => {
    if (log.current && !rows.length) log.current.scrollTop = 0
    else if (log.current && follow.current) {
      if (last?.inbox_refs) log.current.lastElementChild?.scrollIntoView({block:'start'})
      else log.current.scrollTop = log.current.scrollHeight
    }
    if (!busy && !REPLAY && !INTERNAL) {
      try {
        if (rows.length) sessionStorage.setItem(key, JSON.stringify(rows))
        else sessionStorage.removeItem(key)
      } catch { /* 저장소 이용 불가 */ }
    }
  }, [rows, busy, key, mode, last])

  async function copy(row: Exchange) {
    setCopyFailed(null)
    try {
      await navigator.clipboard.writeText(row.text ?? '')
      setCopied(row)
      window.setTimeout(() => setCopied(current => current === row ? null : current), 1800)
    } catch {
      setCopyFailed(row)
    }
  }

  async function send(value: string, selected = mode, preserveDraft = false) {
    const question = value.trim()
    if (!question || controller.current) return
    follow.current = true
    setEditingLot(false)
    const request = new AbortController()
    controller.current = request
    const before = rows.slice(-19)
    let answer: Exchange = { question, mode: selected, text: '' }
    function update(event: ChatEvent) {
      answer = { ...answer, ...event, text: event.reset ? '' : (answer.text ?? '') + (event.text ?? '') }
      setRows([...before, answer])
    }
    update({})
    setBusy(true)
    if (!preserveDraft || (fromInbox && draft.trim() === question)) setDraft('')
    try {
      // 개인 업무의 문서 번호나 근거를 후속 일반 대화의 모델 입력에 섞지 않는다.
      const history = before.filter(r => !r.error && !r.inbox_refs && r.text).slice(-3).flatMap(r => [
        { role: 'user' as const, content: r.question },
        { role: 'assistant' as const, content: r.text!.slice(0, 1800) },
      ])
      await chatStream(workcase ? {question, mode:'erp', workcase, history:[]} :
        { question, mode: selected, lot: lot || undefined, run_id: selected === 'guide' ? undefined : linkedRun, history: selected === 'guide' ? [] : history }, request.signal, update)
      if (!answer.error && (answer.trace || answer.purchase)) setLot(answer.lot || '')
      else if (!answer.error && answer.lot) setLot(answer.lot)
    } catch (error) {
      update({ error: request.signal.aborted ? '답변을 중지했습니다.' : error instanceof Error && !(error instanceof TypeError) ? error.message : '서버 연결을 확인해 주세요.' })
    } finally {
      controller.current = null
      setBusy(false)
      if (window.matchMedia('(pointer: fine)').matches) input.current?.focus()
    }
  }
  if (replayOnly) return <div className="panel">저장본에서는 채팅을 사용할 수 없습니다. 전체 설치 후 http://localhost:5173 에서 질문해 주세요.</div>
  if (REPLAY) return <div className="panel">실시간 채팅을 사용하려면 시연 재생을 꺼 주세요. <button className="link" onClick={() => setReplay(false)}>실시간으로 전환</button></div>

  return <section className="ec-chat">
    <header className="toolbar">
      <div><h2>{pageLabels.chat}</h2><p className="muted" title={model}>채팅은 ERP 데이터를 변경하지 않습니다.</p></div>
      <button className="new-chat" disabled={busy} onClick={() => { setRows([]); setDraft(''); setEditingLot(false); input.current?.focus() }}>＋ 새 대화</button>
    </header>
    {workcase && <div className="wc-chat-label">
      <strong>{workcase.team} · {workcase.number}</strong>
      <a href={caseLink(workcase.team,workcase.number)}>선택한 업무 흐름</a>
      <a href="#/chat">문서 선택 해제</a>
    </div>}
    <div className="chat-log" ref={log} role="log" aria-label="대화 기록"
      onScroll={e => {
        const el = e.currentTarget
        follow.current = el.scrollHeight - el.clientHeight - el.scrollTop < 55
      }}>
      {rows.length === 0 ? <div className="chat-start">
        <h1>{workcase ? tasks[workcase.team].title : mode === 'guide' ? '어떤 절차가 궁금하세요?' : mode === 'general' ? '무엇을 도와드릴까요?' : linkedRun ? '검사 결과를 함께 살펴볼까요?' : '어떤 업무를 확인할까요?'}</h1>
        {workcase ? <p>질문할 때마다 현재 계정으로 ERP 문서와 연결 근거를 다시 확인합니다.</p> : erpMode ? <div className="chat-scope">
          {lot ? <><span>선택한 자재 <b>LOT {lot}</b></span>
            <a href={'#/flow?lot=' + encodeURIComponent(lot)}>흐름도 보기 →</a></> :
            <><span>재고나 출하 내역은 자재를 선택한 뒤 물어보세요.</span>
              <LotPicker current={lot} onSelect={selectLot} label="자재 찾기" /></>}
        </div> : <p>{mode === 'guide' ? '업무 안내서에서 사용법을 찾습니다. ERP 데이터는 조회하지 않습니다.' : '로컬 모델과 대화합니다. ERP를 조회하지 않습니다.'}</p>}
        <p className="prompt-tip">예시를 누르면 바로 질문합니다. 직접 입력한 질문은 보내기를 눌러 주세요.</p>
        <div className="chat-prompts">{prompts.map(([name, q]) =>
          <button key={name} onClick={() => send(q, help.some(([, text]) => text === q) ? 'guide' : mode, true)}><strong>{name} <span>↗</span></strong>{q}</button>
        )}</div>
        {mode === 'auto' && <>
          <h3 className="file-heading">파일을 검토하려면 문서 종류를 선택하세요</h3>
          <FileTasks />
          <h3 className="file-heading">부서별 문서를 선택해 질문하려면</h3>
          <CaseLinks compact/>
        </>}
      </div> : rows.map((row, i) => <article className="chat-row" key={i}>
        <div className="chat-q">{row.question}</div>
        <div className="chat-by"><b>✦ Copilot</b> {row.source} {row.router && <small>{row.router}</small>}
          {row.text && !row.error && (!busy || row !== last) && <button className="copy-answer" onClick={() => copy(row)}>
            {copied === row ? '복사됨' : copyFailed === row ? '직접 선택해 복사하세요' : '답변 복사'}
          </button>}
        </div>
        <div className="chat-a">{row.trace ? <>
          {row.trace.summary}
          {row.trace.paths.map(path => <OriginCard path={path} chat key={path.lot} />)}
        </> : row.text || (!row.error && <span className="muted">{row.source ? '답변을 작성하고 있어요…' : row.router ? '관련 기록을 확인하고 있어요…' : '질문을 분석하고 있어요…'}</span>)}</div>
        {row.error && <div className="error">{row.error} <button className="link inline" disabled={busy} onClick={() => send(row.question, row.mode, true)}>다시 시도</button></div>}
        {row.guide && <div className="chat-guide">
          <b>{row.guide.manual} · {row.guide.title}</b>
          {row.guide.references.map(ref => <a key={ref.url} href={ref.url} target="_blank" rel="noreferrer">
            ERPNext 공식 문서 · {ref.name} ↗</a>)}
        </div>}
        {row.document && (INTERNAL ? <ChatDocument run={row.document} /> :
          <a href={documentUrl(row.document)} target="_blank" rel="noreferrer">원본 PDF ↗</a>)}
        {row.page === 'chat' && <button disabled={busy} onClick={() => {
          setMode('erp');setEditingLot(false)
        }}>ERP 조회 모드로 전환</button>}
        {INTERNAL && row.inbox_refs ? <div className="chat-inbox-links">
          {row.inbox_refs.map(({team,number}) =>
            <a key={team+'/'+number} href={caseLink(team,number)}>{number} 흐름도 →</a>)}
          <a href="#/home">내 업무 홈 보기 →</a>
        </div> : row.workcase ?
          <a href={caseLink(row.workcase.team,row.workcase.number,'flow',row.case_focus)}>흐름도에서 답변 근거 보기 →</a> :
          row.page === 'requests' && row.source === '변경 요청 DB' ?
          <a href={'#/requests?' + new URLSearchParams({ filter: 'pending', ...(row.lot ? {lot: row.lot} : {}) })}>
            {row.lot ?? '전체'} 승인 대기 보기 →
          </a> : !row.trace?.paths.length && row.page && row.page !== 'chat' && <a href={'#/' + row.page + '?' + new URLSearchParams({
          ...(row.lot ? {lot: row.lot} : {}),
          ...(row.engineering ? {view:'engineering'} : {}),
          ...(row.page==='flow' && row.flow_scope ? {evidence:row.flow_scope} : {}),
          ...(row.purchase ? {kind:row.purchase.kind,ref:row.purchase.name} : {}),
          ...(row.node ? {node: row.node} : {}),
          ...(row.document ? {run: row.document} : {}),
        })}>{row.engineering ? '품번·설계 변경 보기' : row.node ? '흐름도에서 경로 확인' : row.page === 'flow' ? pageLabels.flow : pageLabels[row.page] + ' 보기'} →</a>}
        {!row.trace && !row.guide && row.lot && !row.error &&
          (row.page==='flow' || row.page==='impact' || (row.flow_scope==='inspection' && row.flow_doc)) &&
          (row.page==='flow' ? ['3d'] : ['2d','3d']).map(view=>
            <a key={view} href={'#/flow?'+new URLSearchParams({
              lot:row.lot!, ...(view==='3d'?{view}:{}), ...(row.node?{node:row.node}:{}),
              ...(row.flow_scope?{evidence:row.flow_scope}:{}), ...(row.flow_doc?{doc:row.flow_doc}:{}),
            })}>{view.toUpperCase()}에서 보기 →</a>)}
        {row === last && !busy && !row.error && row.page && (!row.trace || row.lot) && mode !== 'general' &&
          <div className="follow-ups" aria-label="이어서 질문하기">{suggestions.map(([name, q]) =>
            <button key={name} onClick={() => send(q, mode, true)}>{name} ↗</button>
          )}</div>}
      </article>)}
    </div>
    <footer>
      {!workcase && erpMode && !lot && rows.length > 0 && <div className="chat-scope">
        <span>제품별 조회가 필요하면 자재를 선택하세요.</span><LotPicker current={lot} onSelect={selectLot} label="자재 찾기" />
      </div>}
      {!workcase && <div className="chat-options">
        <div>{(Object.keys(modes) as ChatMode[]).map(m => <button key={m} aria-pressed={mode === m} disabled={busy} onClick={() => { setMode(m); setEditingLot(false) }}>{modes[m]}</button>)}</div>
        {erpMode && lot && <button className="lot-switch" disabled={busy} aria-expanded={editingLot}
          onClick={() => setEditingLot(!editingLot)}>{linkedRun && '성적서 연결됨 · '}LOT <b>{lot || '미선택'}</b>  {editingLot ? '닫기' : '변경'}</button>}
      </div>}
      {editingLot && <form className="lot-picker" onSubmit={e => {
        e.preventDefault()
        const next = String(new FormData(e.currentTarget).get('lot')).trim().toUpperCase()
        if (next) selectLot(next)
      }}>
        <label htmlFor="chat-lot">다른 LOT 조회</label>
        <input id="chat-lot" name="lot" defaultValue={lot} autoFocus required pattern={INTERNAL ? undefined : '[A-Za-z]{1,3}-[0-9]{4}-[0-9]{2,3}'} maxLength={INTERNAL ? 60 : 12}
          onFocus={e => e.currentTarget.select()} onKeyDown={e => { if (e.key === 'Escape') setEditingLot(false) }} />
        <button type="submit">선택</button>
        <LotPicker current={lot} onSelect={selectLot} />
      </form>}
      <form className="composer" onSubmit={e => { e.preventDefault(); void send(draft) }}>
        <textarea ref={input} rows={2} maxLength={1500} value={draft} aria-label="메시지" placeholder={workcase ? '선택한 문서의 수량, 근거, 다음 업무를 질문하세요' : mode === 'guide' ? '업무 용어나 처리 절차를 물어보세요' : mode === 'general' ? '로컬 모델에게 메시지 보내기' : mode === 'auto' ? '업무 질문이나 문서 번호를 입력하세요' : '재고, 출하, 검사 결과를 물어보세요'} onChange={e => setDraft(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) { e.preventDefault(); void send(draft) } }} />
        <button type="submit" title={busy ? '답변 중지' : '보내기'} disabled={!busy && !draft.trim()} aria-label={busy ? '답변 중지' : '보내기'} onClick={e => { if (busy) { e.preventDefault(); controller.current?.abort() } }}>{busy ? '중지' : '보내기'}</button>
      </form>
      <p>{model} · {INTERNAL ? '화면을 벗어나면 대화가 지워집니다.' : '최근 20개 문답은 이 탭에만 보관됩니다.'}<span> · Shift + Enter 줄바꿈</span></p>
    </footer>
  </section>
}
