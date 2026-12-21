import { useEffect, useRef, useState } from 'react'
import { engineeringIntent } from './api'
import { answerFor, matchIntent, type Answer } from './engineeringAnswers'
import type { Track } from './SemiconductorView'

const prompts=['판정 근거는?', '고객 출하 내역은?', '승인과 배포 시점은?', 'ECR 변경 사유는?']
type Turn = Answer & {question:string; source:string}

export default function EngineeringAssistant({track,open,show,mark}:{track:Track;open:boolean;show:(i:number)=>void;mark:(stages:number[])=>void}) {
  const [history,save]=useState<Turn[]>([])
  const [draft,setDraft]=useState('')
  const [busy,setBusy]=useState(false)
  const request=useRef<AbortController|null>(null)
  const log=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    if (!open) request.current?.abort()
    return ()=>request.current?.abort()
  },[open])
  useEffect(()=>{
    if (open && log.current) log.current.scrollTop=log.current.scrollHeight
  },[history,open,busy])
  async function ask(question:string) {
    if (!question || request.current) return
    const controller=new AbortController()
    request.current=controller
    setDraft('')
    setBusy(true)
    mark([])
    const rule=matchIntent(question,track)
    try {
      const intent=rule ?? await engineeringIntent(question,controller.signal)
      if(controller.signal.aborted) return
      const source=rule ? '규칙 기반' : intent==='unknown' ? '분류 불가' : '로컬 AI 분류'
      const answer=answerFor(intent,track)
      mark(answer.refs.map(ref=>ref.stage))
      save(rows=>[...rows.slice(-7),{question,source,...answer}])
    } finally {
      request.current=null
      setBusy(false)
    }
  }
  return <div className="sc-assistant" hidden={!open}>
    <div className="sc-part">{track.product.item} · {track.lot.number} · 가상 데이터</div>
    <div className="sc-replies" ref={log} role="log" aria-label="선택 LOT 질문 기록">
      {!history.length && <p>이 LOT의 판정이나 출하 내역을 물어보세요. 근거 번호를 누르면 흐름도에서 해당 단계를 확인할 수 있습니다.</p>}
      {history.map(({question,source,text,refs},i)=><article key={i}>
        <div className="sc-question">{question}</div>
        <small>✦ Copilot · {source}</small>
        <p>{text}</p>
        {refs.length>0 && <div className="sc-refs">
          <button onClick={()=>mark(refs.map(r=>r.stage))}>흐름도 강조</button>
          {refs.map(r=>
          <button key={r.stage} onClick={()=>show(r.stage)}>{r.label} ↗</button>)}</div>}
      </article>)}
      {busy && <p role="status">로컬 AI가 질문을 분류하고 있습니다…</p>}
    </div>
    <div className="sc-prompts">{prompts.map(q=><button key={q} disabled={busy} onClick={()=>ask(q)}>{q}</button>)}</div>
    <form onSubmit={e=>{e.preventDefault();ask(draft.trim())}}>
      <input value={draft} maxLength={300} aria-label="선택 LOT 질문" placeholder="이 LOT에 대해 질문" disabled={busy}
        onChange={e=>setDraft(e.target.value)}/>
      <button disabled={busy||!draft.trim()}>질문</button>
    </form>
    <small>읽기 전용 · 답변 수치와 문서 번호는 선택한 LOT의 기록에서 가져옵니다.</small>
  </div>
}
