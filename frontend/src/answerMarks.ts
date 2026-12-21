import { createContext } from 'react'
import { traceLayout } from './traceLayout.ts'
import type { ChatEvent } from './api'
import type { Flow } from './FlowView'

export type AnswerMarks = {
  ids:Set<string>
  documents:{id:string; number:string; label:string; stage:string}[]
  nodes:NonNullable<Flow['trace']>['nodes']
}

export type BeginAnswer = () => (marks:AnswerMarks|null)=>void
export const AnswerContext=createContext<BeginAnswer|null>(null)

// 응답을 기다리는 동안 권한이나 데이터가 바뀔 수 있으므로 화면과 일치하는 근거만 표시한다.
export function answerMarks(flow:Flow, answer:ChatEvent, id:string, number?:string):AnswerMarks|null {
  if (answer.error || !answer.text || !answer.answer_nodes || (answer.lot && flow.lot!==answer.lot)) return null
  const docById=new Map(flow.docs.map(d=>[d.id,d]))
  const selected=docById.get(id)
  const refs=[...(answer.references ?? [])]
  if (selected) refs.unshift({id,number:number || selected.number})
  const documents=refs.flatMap((ref,i)=>{
    const d=docById.get(ref.id)
    if (!d || (ref.number!==d.number && !d.numbers.includes(ref.number))) return []
    if (refs.findIndex(r=>r.id===ref.id && r.number===ref.number)!==i) return []
    return [{...ref,label:d.label,stage:d.stage}]
  })
  const requested=new Set(answer.answer_nodes)
  const nodes=(flow.trace?.nodes ?? []).filter(n=>requested.has(n.id))
  const ids=new Set([...documents,...nodes].map(item=>item.id))
  return ids.has(id) ? {ids,documents,nodes} : null
}

// 채팅에서 열면 URL의 조회 유형만 사용하고 실제 항목과 연결은 이번 LOT 조회에서 다시 확인한다.
export function chatMarks(flow:Flow, scope:string|null, node?:string|null, doc?:string):AnswerMarks|null {
  if (!scope) return null
  const trace=flow.trace ?? {nodes:[],edges:[]}
  const {nodes}=trace
  const lot=nodes.find(n=>n.kind==='lot' && n.label===flow.lot)
  const serial=nodes.find(n=>n.id===node)
  const requested=new Set<string>()
  const slips=new Set<string>()
  if (scope==='serial' && serial) {
    for (const id of traceLayout(trace,serial.id).related) requested.add(id)
    if (doc) slips.add(doc)
  } else if (scope==='unshipped') {
    for (const product of flow.outputs??[]) {
      if (!product.delivery && !product.customer && (!node || product.id===node)) requested.add(product.id)
    }
  } else if (scope==='shipped' || scope==='supplier') {
    const {shippedPath}=traceLayout(trace,null)
    for (const n of nodes) if (shippedPath.has(n.id)) requested.add(n.id)
    if (scope==='supplier') for (const d of flow.docs) if (d.kind==='receipt') slips.add(d.number)
  } else if (scope==='stock' && lot) requested.add(lot.id)
  else if (scope==='inspection' && doc) slips.add(doc)
  else return null
  for (const n of nodes) if (requested.has(n.id) && n.shipped) slips.add(n.shipped.delivery_note)
  const documents=flow.docs.flatMap(d=>d.numbers.filter(no=>slips.has(no)).map(number=>({
    id:d.id, number, label:d.label, stage:d.stage,
  })))
  const selected=nodes.filter(n=>requested.has(n.id))
  const ids=new Set([...documents,...selected].map(item=>item.id))
  if (scope==='supplier' && node && flow.stages.some(s=>s.id==='supplier' && s.items.some(name=>'supplier:'+name===node))) ids.add(node)
  return ids.size ? {ids,documents,nodes:selected} : null
}
