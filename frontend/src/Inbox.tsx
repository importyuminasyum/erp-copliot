import {useEffect, useState} from 'react'
import {erpReadOnly, getInbox, INTERNAL, listChangeRequests, needsRecovery, type RequestSummary, type InboxData, type InboxDocument} from './api'
import {caseLink, caseTeams} from './workcase'
import type {ChangeRequest} from './types'
import Icon from './Icon'
import InboxCompletion from './InboxCompletion'
import InboxHistory from './InboxHistory'
import {todoChoices, type TodoTarget, type TodoResult} from './inboxTodo'
import './inbox.css'

const labels = { all:'전체', assignments:'배정 업무', pending:'미처리 문서', requests:'변경 요청' }
type Filter = keyof typeof labels
const pageSize = INTERNAL ? 8 : 3
type Props = { requests?: ChangeRequest[] | null; summary?: RequestSummary | null }
type Row = {
  key: string; rank: number; badge: string; tone: string; number: string; reason: string
  action: string; due?: string | null; from?: string | null; meta: string
  document?: InboxDocument; requestId?: number
}

function requestRow(cr: ChangeRequest, canReview?: boolean): Row {
  const recovery = needsRecovery(cr)
  return {
    key:'request/'+cr.id, requestId:cr.id, rank:recovery ? 0 : canReview ? 4 : 7,
    badge: recovery ? '재확인' : '승인 대기', tone:recovery ? 'red' : 'amber',
    meta:'변경 요청 #' + cr.id, number:cr.target.replace(/^Batch\//,''),
    reason:cr.title,
    action: erpReadOnly() ? '요청 상세에서 검사 근거와 처리 기록을 확인하세요.'
      : INTERNAL && cr.decision_restricted === true ? '등록자와 다른 승인자가 처리할 요청입니다. 검사 근거를 확인하세요.'
      : recovery ? 'LOT 상태와 이력 기록을 대조해 반영 결과를 확인하세요.'
      : canReview ? '검사 근거와 영향 범위를 확인한 뒤 승인 여부를 결정하세요.'
      : INTERNAL && canReview === false ? '승인자 검토 중입니다. 요청 상세에서 진행 상황을 확인하세요.'
      : '변경 요청에서 검사 근거와 승인 진행 상황을 확인하세요.',
  }
}

const docKey = (row: InboxDocument) => row.team + '/' + row.number
function documentRow(row: InboxDocument, today: string, alsoPending?: InboxDocument): Row {
  const handoff = row.kind === 'handoff'
  const due = [row.due, alsoPending?.due].filter((v): v is string => !!v).sort()[0]
  const urgent = row.priority === 'high'
  const late = due && due < today
  const pending = row.kind === 'pending'
  return {
    key:docKey(row), document:row, number:row.number,
    rank:late ? 1 : urgent ? 2 : due === today ? 3 : handoff ? 4 : pending ? 6 : 5,
    badge:handoff ? '인계받음' : pending ? '미처리' : '배정됨',
    tone:handoff ? 'blue' : pending ? 'amber' : 'teal',
    meta:row.team+' · '+row.title, from:row.from_team,
    reason:[row.reason, alsoPending?.reason].filter(v => v && !['내게 배정된 ERP 업무','다른 담당자가 내게 배정한 ERP 업무'].includes(v)).join(' · '),
    action:alsoPending?.action ?? row.action, due,
  }
}

function TaskRow({ row, today, teams, onComplete }: {
  row: Row; today: string; teams: string[]; onComplete?: (doc: InboxDocument) => void
}) {
  const doc = row.document
  return <li className="inbox-row">
    <div className="inbox-state">
      <span className={'inbox-kind '+row.tone}>{row.badge}</span>
      {doc?.priority === 'high' && doc.kind !== 'pending' && <b>긴급</b>}
      {row.due && <time dateTime={row.due} className={row.due <= today ? 'due-now' : ''}>
        {row.due < today ? '기한 지남' : row.due === today ? '오늘까지' : '기한'} {row.due}
      </time>}
    </div>
    <div className="inbox-doc">
      <span>{row.meta}</span><strong>{row.number}</strong>
      {doc?.kind === 'handoff' && <small>{row.from
        ? teams.length === 1 ? row.from+' → '+teams[0] : '보낸 부서 · '+row.from
        : '보낸 부서 미확인'}</small>}
    </div>
    <div className="inbox-next">
      {row.reason && <small>{row.reason}</small>}
      <div><Icon name="arrow" size={15}/><span>{row.action}</span></div>
    </div>
    <div className="inbox-links">
      {doc ? <>
        <a className="inbox-flow" href={caseLink(doc.team,doc.number)}><Icon name="flow" size={15}/>흐름도</a>
        <a className="inbox-chat" href={caseLink(doc.team,doc.number,'chat')}><Icon name="chat" size={15}/>AI 질문</a>
        {onComplete && todoChoices(doc).length > 0 && <button className="inbox-complete"
          aria-haspopup="dialog" onClick={()=>onComplete(doc)}>배정 완료</button>}
      </> : <a className="inbox-request" href={'#/requests?id='+row.requestId}>요청 상세 <Icon name="arrow" size={15}/></a>}
    </div>
  </li>
}

export default function Inbox({ requests: initialRequests, summary }: Props) {
  const [data,setData] = useState<InboxData | null>()
  const [recentRequests,setRecentRequests] = useState<ChangeRequest[] | null>()
  const [filter,setFilter] = useState<Filter>('all')
  const [cursors,setCursors] = useState<string[]>([])
  const [limit,show] = useState(pageSize)
  const [query,setQuery] = useState('')
  const [team,setTeam] = useState('')
  const [deadline,setDeadline] = useState('')
  const [selection,select] = useState<{doc:InboxDocument; retry?:TodoTarget}>()
  const [uncertain,setUncertain] = useState<TodoTarget[]>([])
  const [revision,reload] = useState(0)
  const area = filter === 'assignments' || filter === 'pending' ? filter : undefined
  const serverTeam = area === 'pending' ? team : ''
  const cursor = cursors[cursors.length-1]
  const requests = revision === 0 ? initialRequests : recentRequests
  function navigate(next:Filter, history:string[] = [], nextTeam=team) {
    // 새 응답이 오기 전에 이전 페이지의 문서·건수·완료 버튼을 지운다.
    setData(undefined)
    setRecentRequests(undefined)
    setFilter(next)
    setTeam(next === 'requests' || (next === 'pending' && nextTeam === '설계') ? '' : nextTeam)
    if (next === 'requests') setDeadline('')
    setCursors(history)
    show(pageSize)
    reload(v=>v+1)
  }
  function handleResult(target:TodoTarget, result:TodoResult) {
    setUncertain(previous => {
      const other = previous.filter(t => t.todo.todo_id !== target.todo.todo_id)
      return result.status === 'unverified' ? [...other,target] : other
    })
    if (result.status !== 'unverified') navigate(filter,cursors)
  }
  useEffect(() => {
    const controller = new AbortController()
    const signal = controller.signal
    if (filter !== 'requests') {
      getInbox(signal, area && {section:area,cursor,team:serverTeam})
        .then(value => { if (!signal.aborted) setData(value) })
        .catch(() => { if (!signal.aborted) setData(null) })
    }
    // 첫 화면의 변경 요청은 부모가 이미 조회했다. 배정·미처리 페이지는 해당 영역만 조회한다.
    if (!area && revision > 0) {
      listChangeRequests()
        .then(value => { if (!signal.aborted) setRecentRequests(value) })
        .catch(() => { if (!signal.aborted) setRecentRequests(null) })
    }
    return () => controller.abort()
  },[area,cursor,filter,revision,serverTeam])
  // 직원과 서버의 시간대가 달라도 AI 브리핑과 같은 기준일을 사용한다.
  const today = data?.today ?? new Intl.DateTimeFormat('sv-SE').format(new Date())
  const sections = data?.sections
  const assigned = sections?.assignments?.error ? [] : sections?.assignments?.items ?? []
  const pending = sections?.pending?.error ? [] : sections?.pending?.items ?? []
  const visibleUncertain = uncertain.filter(t=>assigned.some(doc=>docKey(doc)===docKey(t.doc)
    && todoChoices(doc).some(todo=>todo.todo_id===t.todo.todo_id && todo.version===t.todo.version)))
  const active = (requests ?? []).filter(r => r.status === '대기' || needsRecovery(r))
  const remaining = new Map(pending.map(v => [docKey(v),v]))
  const allocated = assigned.map(v => {
    const extra = remaining.get(docKey(v))
    remaining.delete(docKey(v))
    return documentRow(v,today,extra)
  })
  const changes = active.map(cr => requestRow(cr, INTERNAL ? data?.can_review : undefined))
  const all = [...allocated, ...Array.from(remaining.values(),v=>documentRow(v,today)), ...changes]
  const groups = {all, assignments:allocated, pending:pending.map(v=>documentRow(v,today)), requests:changes}
  const search = query.trim().toLowerCase().split(/\s+/)
  const filtered = !!(query || team || deadline)
  const rows = groups[filter].filter(row=>{
    if (team && row.document?.team !== team) return false
    if (deadline === 'late' && !(row.due && row.due < today)) return false
    if (deadline === 'today' && row.due !== today) return false
    if (deadline === 'future' && !(row.due && row.due > today)) return false
    if (deadline === 'none' && row.due) return false
    if (deadline === 'urgent' && !(row.document?.priority === 'high' && row.document.kind !== 'pending')) return false
    const fields = [row.number,row.meta,row.from,row.badge,row.reason,row.action,row.due,
      ...(row.document ? todoChoices(row.document).map(todo=>todo.todo_id) : [])].join(' ').toLowerCase()
    return search.every(word=>fields.includes(word))
  }).sort((a,b) => a.rank-b.rank || (a.due ?? 'z').localeCompare(b.due ?? 'z'))
  const requestMore = revision === 0 && summary ? summary.pending+summary.recovery > active.length : (requests?.length ?? 0) >= 100
  const partial = {
    assignments: !!sections?.assignments?.more, pending: !!sections?.pending?.more, requests: requestMore,
    all: !!sections?.assignments?.more || !!sections?.pending?.more || requestMore,
  }
  const areas = (['assignments','pending'] as const).filter(k=>filter==='all' || filter===k)
  const failed = areas.filter(k=>data===null || sections?.[k]?.error).map(k=>labels[k])
  if (!area && requests === null) failed.push(labels.requests)
  const restricted = areas.filter(k=>sections?.[k]?.limited).map(k=>labels[k])
  const busy = (filter !== 'requests' && data === undefined) || (!area && requests === undefined)
  const handoffs = rows.filter(row=>row.document?.kind === 'handoff').length
  const overdue = rows.filter(row=>row.due && row.due < today).length
  const page = area ? sections?.[area] : undefined
  const nextCursor = page?.more && !page.error ? page.next : undefined
  const moreAreas = areas.filter(k=>partial[k] && !sections?.[k]?.error && (k!=='pending' || team!=='설계'))
  function count(k: Filter) {
    if (area || (filter !== 'all' && filter !== k)) return null
    const absent = k==='all' ? busy || failed.length : k==='requests' ? !requests : !sections?.[k] || sections[k].error
    if (absent) return '–'
    const unknown = k==='all' ? restricted.length : k!=='requests' && sections?.[k]?.limited
    if (unknown && !groups[k].length) return '–'
    return String(groups[k].length) + (filter==='all' && partial[k] ? '+' : '')
  }
  return <section className="inbox" aria-label="업무 목록" aria-busy={busy}>
    <header>
      <div className="inbox-heading">
        <h3>{INTERNAL ? '내 업무' : '시연 계정 업무'}</h3>
        {handoffs > 0 && <span>인계 {handoffs}건</span>}
        {overdue > 0 && <b>기한 지남 {overdue}건</b>}
      </div>
      {INTERNAL ? <div className="inbox-shortcuts">
        {(filter==='all' || filter==='assignments') && <InboxHistory/>}
        <a className="inbox-brief" href="#/chat?example=briefing"><Icon name="chat" size={16}/>AI에게 오늘 할 일 묻기</a>
      </div>
        : <small>공용 ERP 조회 계정 기준 · 반영 재확인, 기한 초과, 긴급 순</small>}
    </header>
    <div className="inbox-filters" role="group" aria-label="업무 종류">
      {(Object.keys(labels) as Filter[]).map(k=><button key={k} aria-pressed={filter===k}
        onClick={()=>{if (k!==filter) navigate(k)}}>
        {labels[k]} <b>{count(k)}</b>
      </button>)}
    </div>
    {INTERNAL && <div className="inbox-lookup">
      <label><Icon name="search" size={17}/><input type="search" aria-label="내 업무 검색" maxLength={140}
        placeholder="이 페이지에서 문서번호·내용 검색" value={query} onChange={e=>{setQuery(e.target.value);show(pageSize)}}/></label>
      {filter !== 'requests' && <select aria-label="문서 부서" value={team} onChange={e=>{
        if (area==='pending') navigate(area,[],e.target.value)
        else {setTeam(e.target.value);show(pageSize)}
      }}>
        <option value="">모든 부서</option>
        {caseTeams.filter(t=>area!=='pending'||t!=='설계').map(t=><option key={t}>{t}</option>)}
      </select>}
      {filter !== 'requests' && <select aria-label="기한과 긴급도" value={deadline} onChange={e=>{setDeadline(e.target.value);show(pageSize)}}>
        <option value="">모든 기한</option>
        <option value="late">기한 지남</option>
        <option value="today">오늘까지</option>
        <option value="future">내일 이후</option>
        <option value="none">기한 없음</option>
        <option value="urgent">긴급 배정</option>
      </select>}
      {filtered ? <div>{!busy && !failed.length && <span role="status">{rows.length}건</span>}
        <button onClick={()=>{
          setQuery('');setDeadline('');show(pageSize)
          if (area==='pending' && team) navigate(area,[],'')
          else setTeam('')
        }}>조건 지우기</button></div>
        : <small>반영 재확인 · 기한 초과 · 긴급 순</small>}
    </div>}
    {filter==='all' && moreAreas.length > 0 && <div className="inbox-pages">
      <span>첫 페이지 기준입니다. 다음 업무는 종류별로 확인하세요.</span>
      {moreAreas.map(k=>{
        // 요약의 미처리 위치는 전체 부서 기준이다. 부서 지정 시 해당 부서의 처음부터 조회한다.
        const department = k==='pending' ? team : ''
        const next = department ? undefined : sections?.[k]?.next
        return <button key={k} onClick={()=>navigate(k,next ? [next] : [])}>
          {department && department+' '}{labels[k]} {next ? '다음 페이지' : '보기'} →
        </button>
      })}
    </div>}
    {area && <div className="inbox-pages">
      <span role="status"><b>{labels[area]} · {cursors.length + 1}페이지</b>
        {!busy && !failed.length && <> · 확인한 문서 {groups[area].length}건</>}</span>
      <nav aria-label="업무 페이지">
        <button disabled={!cursors.length || busy} onClick={()=>navigate(area,cursors.slice(0,-1))}>이전 페이지</button>
        <button disabled={!nextCursor || busy} onClick={()=>nextCursor && navigate(area,[...cursors,nextCursor])}>다음 페이지</button>
      </nav>
    </div>}
    {visibleUncertain.map(target=><div key={target.todo.todo_id} className="inbox-notice problem" role="alert">
      {target.doc.number} · {target.todo.todo_id} 처리 결과 미확인
      <button onClick={()=>select({doc:target.doc,retry:target})}>배정 상태 조회</button>
    </div>)}
    {busy && <p role="status" className="inbox-notice">업무를 확인하고 있습니다.</p>}
    {failed.length > 0 && <p className="inbox-notice problem" role="alert">{failed.join(' · ')} 내역을 불러오지 못했습니다.
      <button onClick={()=>navigate(filter,cursors)}>이 페이지 다시 조회</button></p>}
    {rows.length > 0 && <ol>{rows.slice(0,area ? rows.length : limit).map(row=><TaskRow key={row.key} row={row} today={today} teams={data?.teams ?? []}
      onComplete={data?.scope === 'personal' && !erpReadOnly() && !visibleUncertain.some(t=>docKey(t.doc)===row.key) ? doc=>select({doc}) : undefined}/>)}</ol>}
    {!busy && !rows.length && !failed.length && <p className="inbox-notice">
      {filtered ? '이 페이지에 조건과 일치하는 업무가 없습니다.' : restricted.length || partial[filter] || cursors.length ? '이 페이지에 표시할 업무가 없습니다.' : '현재 처리할 업무가 없습니다.'}</p>}
    {restricted.length > 0 && <p className="inbox-notice">조회 제한 · {restricted.join(' · ')} 중 현재 계정으로 확인 가능한 항목만 표시합니다.</p>}
    {(INTERNAL || (!area && rows.length > pageSize) || requestMore) && <footer>
      {!area && rows.length > pageSize && <button className="inbox-more" onClick={()=>show(limit >= rows.length ? pageSize : limit+10)}>
        {limit >= rows.length ? '접기' : '더 보기 · 남은 '+ (rows.length-limit)+'건'}</button>}
      {INTERNAL ? <a href="#/requests">{filter==='requests' ? '변경 요청 전체 보기' : data?.can_review ? '검토할 변경 요청' : '내 요청 진행 상황'} <Icon name="arrow" size={15}/></a>
        : requestMore && <a href="#/requests">변경 요청 전체 보기 →</a>}
    </footer>}
    {selection && <InboxCompletion doc={selection.doc} unresolved={selection.retry} onResult={handleResult} onClose={()=>select(undefined)}/>}
  </section>
}
