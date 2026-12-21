import { lotStatus } from './lotStatus'
import { AnswerContext, answerMarks } from './answerMarks'
import { useContext, useEffect, useRef, useState } from 'react'
import { chatStream, type ChatEvent } from './api'
import type { Flow } from './FlowView'
import type { ImpactNode, Source } from './types'
import './flow-question.css'

type Doc = Flow['docs'][number]
type Props = {
  flow: Flow
  source: Source | null
  onDoc?: (id:string, number?:string)=>void
} & ({doc:Doc; number?:string; node?:never} | {node:ImpactNode; doc?:never; number?:never})

type Exchange = ChatEvent & {question:string}
const links = '선택한 항목의 연결 근거는?'
const summary = '이 문서의 핵심 내용과 상태는?'
const shipment = '출하된 고객과 전표는?'
const production = '생산 전표와 일시는?'
const stock = '이 LOT의 재고와 사용 상태는?'

// 저장된 예시에서 실제 ERP를 다시 조회하지 않는다.
function snapshot({flow,doc,node,number}:Props, question:string):ChatEvent {
  const source='저장된 흐름도 · 실시간 조회 아님'
  const answer_nodes=node?[node.id]:[]
  if (question===links) {
    const id=doc?.id ?? node!.id
    const names=new Map<string,string>([['stage:material',flow.lot]])
    for (const d of flow.docs) names.set(d.id,d.label+' · '+d.number)
    for (const n of flow.trace?.nodes ?? []) names.set(n.id,n.label)
    const rows=[]
    const references=[]
    for (const e of doc ? flow.links : flow.trace?.edges ?? []) {
      if (e.source!==id && e.target!==id) continue
      const forward=e.source===id
      const name=names.get(forward?e.target:e.source)
      const other=forward?e.target:e.source
      if (other==='stage:material') {
        const lot=flow.trace?.nodes.find(n=>n.kind==='lot' && n.label===flow.lot)
        if (lot) answer_nodes.push(lot.id)
      } else if (doc) {
        const d=flow.docs.find(d=>d.id===other)
        if (d) references.push({id:d.id,number:d.number})
      } else if (name) answer_nodes.push(other)
      if (name) rows.push((forward?'다음':'이전')+' · '+name+('strength' in e && e.strength==='weak'?' (약한 연결 · 확인 필요)':''))
    }
    return {source,answer_nodes,references,text:rows.join('\n') || '직접 연결 기록이 없습니다.'}
  }
  if (doc) {
    const text=number && doc.count>1 ? [doc.label,number,doc.dept] : [doc.label,doc.number,doc.status,doc.value,doc.note]
    return {source,answer_nodes,text:text.filter(Boolean).join('\n')}
  }
  if (question===stock) return {source,answer_nodes,text:['ERP ' + lotStatus(flow.lot_blocked),
    flow.stock_qty!=null?'재고 '+flow.stock_qty+'개':'재고 수량 미확인'].join(' · ')}
  const refs=(numbers:(string|undefined)[])=>flow.docs.flatMap(d=>d.numbers
    .filter(n=>numbers.includes(n)).map(n=>({id:d.id,number:n})))
  if (question===production) return {source,answer_nodes,references:refs([node.made_by]),text:[node.made_by,node.made_at].filter(Boolean).join(' · ') || '생산 전표 미확인'}
  const reachable=new Set([node.id])
  const trace=flow.trace
  if (trace) {
    for (const id of reachable) for (const e of trace.edges) {
      if (node.kind==='customer' ? e.target===id : e.source===id) reachable.add(node.kind==='customer'?e.source:e.target)
    }
  }
  const records=trace?.nodes.filter(n=>reachable.has(n.id)&&n.shipped)
  const sent=new Set(records?.map(n=>n.id))
  if(trace) {
    for (const id of sent) for (const e of trace.edges) {
      if (e.target===id && reachable.has(e.source) && node.kind!=='customer') sent.add(e.source)
    }
    for (const r of records ?? []) for (const e of trace.edges) {
      if (e.source===r.id && trace.nodes.some(n=>n.id===e.target && n.kind==='customer' && n.label===r.shipped?.customer)) sent.add(e.target)
    }
  }
  const lines = (records ?? []).map(n=>[n.label,n.shipped?.customer,n.shipped?.delivery_note].join(' · '))
  if (trace?.nodes.some(n => reachable.has(n.id) && n.shipping_status === 'restricted')) lines.push('출하 조회 제한 · 현재 계정에서 확인할 수 없는 기록이 있습니다.')
  return {source,answer_nodes:[node.id,...sent],references:refs((records??[]).map(r=>r.shipped?.delivery_note)),text:lines.join('\n') || '출하 기록 없음 · 실물 위치는 별도 확인하세요.'}
}

export default function FlowQuestion(props:Props) {
  const {flow,node,doc,number}=props
  // 같은 묶음 안의 전표를 바꿔도 이전 질문과 진행 중인 요청은 분리한다.
  return <Conversation key={JSON.stringify([flow.lot,node?.id,doc?.id,number,props.source])} {...props}/>
}

function Conversation(props:Props) {
  const {flow,source,node,doc,number,onDoc}=props
  const begin=useContext(AnswerContext)
  const [open,setOpen]=useState(false)
  const [rows,setRows]=useState<Exchange[]>([])
  const [draft,setDraft]=useState('')
  const [busy,setBusy]=useState(false)
  const request=useRef<AbortController|null>(null)
  const log=useRef<HTMLDivElement>(null)
  const input=useRef<HTMLInputElement>(null)
  const live=source==='live'
  const id=doc?.id ?? node!.id
  const name=number || doc?.number || node!.label
  const kind=doc?'문서':node?.kind==='lot'?'LOT':node?.kind==='customer'?'고객':'제품'
  const prompts=doc ? [['문서 요약',summary],['연결 근거',links],
    ...(live && ['production','delivery','customer_claim'].includes(doc.kind)?[['출하 내역',shipment]]:[])] :
    [['출하 내역',shipment],...(node.kind==='unit'?[['생산 이력',production]]:node.kind==='lot'?[['재고 상태',stock]]:[]),['연결 근거',links],
      ...(live && node.kind!=='customer'?[['품질 이력','이 LOT의 검사 결과는?']]:[])]
  useEffect(()=>()=>request.current?.abort(),[])
  useEffect(()=>{
    if (!open || !log.current) return
    const el=log.current
    el.scrollTop=el.scrollHeight
    const observer=new ResizeObserver(()=>{el.scrollTop=el.scrollHeight})
    observer.observe(el)
    return ()=>observer.disconnect()
  },[rows,busy,open])
  useEffect(()=>{
    if (open && window.matchMedia('(pointer:fine)').matches) input.current?.focus({preventScroll:true})
  },[open])

  async function ask(question:string) {
    if (!question || request.current) return
    const publish=begin?.()
    const controller=new AbortController()
    request.current=controller
    setBusy(true)
    const answer:Exchange={question}
    try {
      if (!live) Object.assign(answer,snapshot(props,question))
      else await chatStream({lot:flow.lot,focus_id:id,focus_number:number,question,mode:'erp',history:[]},
        AbortSignal.any([controller.signal,AbortSignal.timeout(35000)]),event=>Object.assign(answer,event))
      if (!answer.text && !answer.error) answer.error='응답을 확인하지 못했습니다.'
    } catch {
      answer.error='흐름도 기록을 다시 조회하지 못했습니다. 연결을 확인하고 다시 시도해 주세요.'
    } finally {
      request.current=null
      if (!controller.signal.aborted) {
        publish?.(answerMarks(flow,answer,id,number))
        setRows(old=>[...old.slice(-7),answer])
        setBusy(false)
      }
    }
  }

  return <div className="flow-ask">
    <button className="ask-toggle" title={name} type="button" aria-expanded={open} onClick={()=>setOpen(!open)}>
      <span>✦ 이 {kind} 질문하기</span><span aria-hidden="true">{open?'−':'＋'}</span>
    </button>
    {open && <div className="ask-box">
      <small>{name} · {live?'ERP 조회 전용':'저장된 기록'}</small>
      <div className="ask-log" role="log" ref={log} aria-label="에이전트 답변">
        {rows.map((r,i)=><article key={i}>
          <div className="ask-query">{r.question}</div>
          <small>✦ {r.source || 'Copilot'}</small>
          <p className={r.error?'error':''}>{r.error || r.text}</p>
          {begin && !r.error && r.answer_nodes && <button className="ask-mark" type="button"
            onClick={()=>begin()(answerMarks(flow,r,id,number))}>흐름도 강조</button>}
          {onDoc && !r.error && r.references?.map(ref=>{
            const d=flow.docs.find(item=>item.id===ref.id)
            if (!d || ref.id===id || (d.number!==ref.number && !d.numbers.includes(ref.number))) return null
            return <button className="ask-ref" key={JSON.stringify(ref)} onClick={()=>onDoc(d.id,d.numbers.includes(ref.number)?ref.number:undefined)}>
              {d.label} · {ref.number} ›
            </button>
          })}
        </article>)}
        {busy && <p role="status">선택한 항목을 조회하고 있습니다…</p>}
      </div>
      {!rows.length && !busy && <small className="ask-hint">아래 항목을 누르면 바로 조회합니다.</small>}
      <div className="ask-prompts">{prompts.map(([label,q])=>
        <button key={q} type="button" disabled={busy} onClick={()=>ask(q)}>{label}</button>)}</div>
      {live ? <form onSubmit={e=>{e.preventDefault();if(!busy&&draft.trim()){ask(draft.trim());setDraft('')}}}>
        <input ref={input} aria-label="선택 항목 질문" placeholder={'이 '+kind+'에 대해 질문'} value={draft} maxLength={500} onChange={e=>setDraft(e.target.value)}/>
        <button type="submit" disabled={busy||!draft.trim()}>보내기</button>
      </form> : <small>실시간 ERP 연결 시 직접 입력할 수 있습니다.</small>}
    </div>}
  </div>
}
