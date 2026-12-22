import { useMemo, useState } from 'react'
import type { Flow } from './FlowView'
import { documentTrail, type ProgressEvent, type Progress } from './progressModel'
import './document-progress.css'

type Open = (id: string, number?: string) => void
function tone(item?: ProgressEvent) {
  return !item ? 'record' : item.late ? 'late' : item.type === '처리' ? 'open' : 'wait'
}

export function eventTitle(e: ProgressEvent) {
  return [e.route, e.text, e.label + ' ' + e.number, e.why].join(' · ')
}

export function ProgressRail({flow, progress, onDoc, selected}: {
  flow:Flow; progress:Progress; onDoc:Open; selected?:string
}) {
  const {events,late,groups,pending} = progress
  const [expanded,setExpanded] = useState(false)
  const [onlyLate,setLate] = useState(false)
  const trail = useMemo(()=>documentTrail(flow,selected),[flow,selected])
  const current = events[0]
  const data = flow.progress
  const personal = data?.scope === 'personal'
  const partial = data?.limited || data?.error || !!flow.unavailable?.length
  const scope = data?.scope === 'example' ? '가상 인계 예시' : personal ? '내 배정 · 열람 문서' : '열람 문서 기준'
  const open = (e: ProgressEvent) => onDoc(e.id,e.itemTask ? undefined : e.number)
  if (!groups.length) return null
  return <section className="doc-progress" aria-label="부서별 문서 진행 현황">
    <div className="progress-line">
      <strong>문서 진행</strong>
      {late.length > 0 && <button className="progress-late" aria-pressed={expanded && onlyLate}
        onClick={()=>{setExpanded(!(expanded && onlyLate)); setLate(true)}}>지연 {late.length}건</button>}
      {current ? <button className="progress-current" data-tone={tone(current)} title={eventTitle(current)}
        onClick={()=>open(current)}><b>{current.route} · {current.text}</b>
        <span>{current.label} {current.number}{current.due && ' · 기한 '+current.due}</span></button> : <span>{partial ? '대기 업무 확인 제한' : '확인된 대기 업무 없음'}</span>}
      <button className="progress-more" aria-expanded={expanded} onClick={()=>{setExpanded(!expanded || onlyLate);setLate(false)}}>
        {expanded && !onlyLate ? '접기 −' : '진행 근거 ' + events.length + '건 ›'}
      </button>
    </div>
    <div className="progress-teams">
      {groups.map(({dept,doc,status,label,items})=><button key={dept} data-tone={tone(status)}
        aria-pressed={selected === doc.id} title={status ? eventTitle(status) : doc.label+' · '+doc.number}
        onClick={()=>status ? open(status) : onDoc(doc.id)}>
        <b>{dept}{items.length > 1 && <small>+{items.length-1}</small>}</b>
        <span>{label}</span>
      </button>)}
    </div>
    {trail.length>1 && <div className="progress-trail" role="group" aria-label="ERP 전표 연결 경로">
      <span title="참조 번호·LOT·시리얼로 확인한 연결 한 경로입니다. 인계 순서와 다를 수 있습니다.">전표 연결</span>
      {trail.map((d,i)=><span key={d.id}>
        {i>0 && <i aria-hidden="true">→</i>}
        <button aria-pressed={selected===d.id} title={d.dept+' · '+d.label+' · '+d.number}
          onClick={()=>onDoc(d.id)}>{trail[i-1]?.dept!==d.dept && !d.label.startsWith(d.dept) && <b>{d.dept} </b>}{d.label}{d.count>1 && ' ×'+d.count}</button>
      </span>)}
    </div>}
    <div className="progress-scope">
      <span>{scope}{data?.today && ' · '+data.today+' 기준'}</span>
      {partial && <b>{data?.error ? '배정 조회 실패' : '일부 조회 제한'}</b>}
      {pending.length > 0 && <span>승인 {pending.length}건{data?.approval_days == null && ' · 기한 미설정'}</span>}
      {data?.scope === 'example' && <span>기한·부서는 시연용</span>}
    </div>
    {expanded && <div className="progress-events">
      <p>전표 연결은 참조 번호·LOT·시리얼로 확인한 한 경로입니다. 인계는 별도 배정 기록에서 확인합니다. {personal && '인계는 내게 배정된 미완료 업무만 표시합니다. '}
        기한 다음 날부터 지연으로 셉니다.{data?.approval_days != null && ' 변경 요청 승인 기한은 요청일로부터 '+data.approval_days+'일입니다.'}</p>
      {(onlyLate ? late : events).map((e,i)=><button key={i} onClick={()=>open(e)} data-tone={tone(e)}>
        <b>{e.route} · {e.text}</b><span>{e.label} {e.number}</span><small>{e.why} ›</small>
      </button>)}
    </div>}
  </section>
}

export function ProgressEvidence({items}: {items: ProgressEvent[]}) {
  return items.length ? <div className="progress-evidence">
    {items.map((e,i)=><div key={i} data-tone={tone(e)}>
      <b>{e.route} · {e.text}</b>
      <span>{e.label} {e.number} · {e.why}</span>
      {e.itemTask && <small>이 품번에 대한 배정입니다. 파일 자체의 승인 여부는 따로 확인하세요.</small>}
      {e.type==='인계' && <small>인계받은 업무의 처리 기한입니다. 원본 문서의 마감과 별개입니다.</small>}
    </div>)}
  </div> : null
}
