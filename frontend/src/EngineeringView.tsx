import { useState } from 'react'
import type { Flow } from './FlowView'
import type { Source } from './types'
import FlowDocument from './FlowDocument'
import './engineering.css'

type Doc = Flow['docs'][number]
export type Register = {
  item: string; state:string; latest:{number:string; sent_at:string} | null
  files:string[]; production:string[]; orders:{number:string; ecn:string|null}[]
}

export default function EngineeringView({flow,source}:{flow:Flow;source:Source|null}) {
  const [item, setItem] = useState('')
  const [open, setOpen] = useState<{id:string; number?:string}>()
  const [query,setQuery] = useState('')
  const docs = new Map(flow.docs.map(d => [d.id,d]))
  const numbers = new Map(flow.docs.flatMap(d => d.numbers.map(n => [n,d] as const)))
  const term = query.trim().toLowerCase()
  const rows = (flow.engineering ?? []).filter(r => [r.item,r.latest?.number,...r.files,
    ...r.orders.flatMap(o=>[o.number,o.ecn]),...r.production].join(' ').toLowerCase().includes(term))
  const row = rows.find(r=>r.item===item) ?? rows[0]
  const selected = open && docs.get(open.id)
  const linked = row?.files.flatMap(id=>docs.get(id) ?? []) ?? []
  const unassigned = flow.docs.filter(d=>d.kind==='engineering_request' && !d.item_code)
  function file(d:Doc, label?:string, detail?:string) {
    return <button key={label ?? d.id} className="eng-doc" aria-pressed={open?.id===d.id && open?.number===label}
      onClick={()=>setOpen({id:d.id,number:label})}>
      <b>{label || d.reference || d.number}</b>
      <small>{detail || d.label}</small>
    </button>
  }
  function record(number:string, detail:string) {
    const d = numbers.get(number)
    return d ? file(d,number,detail) : null
  }
  function files(kinds:string[], fallback:string) {
    const found = linked.filter(d=>kinds.includes(d.kind))
    return found.length ? found.map(d=>file(d)) : <small>{fallback}</small>
  }
  return <section className="eng-view">
    <div className="eng-toolbar">
      <strong>품번별 설계 변경</strong>
      <input type="search" aria-label="품번과 변경 번호 검색" placeholder="품번, ECR, ECN, 작업지시 검색" value={query}
        onChange={e=>{setQuery(e.currentTarget.value);setOpen(undefined)}}/>
      <span>{source==='live' ? '현재 ERP 계정의 조회 범위' : '저장된 예시'} · LOT {flow.lot}</span>
    </div>
    <div className="eng-choices">{rows.map(r=><button key={r.item} aria-pressed={r.item===row.item}
      onClick={()=>{setItem(r.item);setOpen(undefined)}}>{r.item}</button>)}</div>
    {!row && <div className="panel muted">{term?'일치하는 품번이나 문서가 없습니다.':'이 LOT에서 조회할 수 있는 설계·생산 연결 기록이 없습니다.'}</div>}
    {row && <div className={'eng-layout'+(selected?' reading':'')}>
      <div>
        <div className="eng-status">
          <div><small>제품 품번</small><h3>{row.item}</h3></div>
          <div><small>조회 범위 내 최신 배포 ECN</small><h3>{row.latest?.number || row.state}</h3></div>
          <div><small>승인 후 배포 메일 발송</small><h3>{row.latest?.sent_at || '발송 시각 미확인'}</h3></div>
        </div>
        <p className="eng-note">승인 후 배포 메일 발송이 확인된 ECN만 생산 기준으로 표시합니다. 과거 생산에 사용된 버전은 작업지시에서 별도로 확인하세요.</p>
        <section className="eng-step">
          <h4>영업 ↔ 설계 <span>설계 변경 요청 · ECR</span></h4>
          <div>{files(['engineering_request'],'이 품번에 연결된 ECR 미확인')}</div>
        </section>
        <section className="eng-step">
          <h4>설계 <span>설계 변경 통지 · ECN / 도면</span></h4>
          <div>{files(['design_change','drawing'],'연결된 설계 문서 미확인')}</div>
        </section>
        <section className="eng-step">
          <h4>생산기술 <span>작업 표준</span></h4>
          <div>{files(['work_standard'],'작업 표준서 연결 미확인')}</div>
        </section>
        <section className="eng-step">
          <h4>생산 <span>작업지시와 생산 실적</span></h4>
          <div>{row.orders.length ? row.orders.map(o=>record(o.number,'작업지시 · '+(o.ecn || '적용 ECN 미확인'))) :
            <small>연결된 작업지시 미확인</small>}</div>
          {!!row.production.length && <details><summary>생산 전표 {row.production.length}건</summary>
            <div>{row.production.map(n=>record(n,'생산 실적'))}</div></details>}
        </section>
        {!!unassigned.length && <section className="eng-step"><h4>품번 연결 미확인 <span>LOT 내 요청 문서</span></h4>
          <div>{unassigned.map(d=>file(d))}</div></section>}
      </div>
      {selected && <FlowDocument key={selected.id+(open?.number ?? '')} flow={flow} doc={selected} source={source}
        selectedNumber={open?.number} onSelect={(id,number)=>setOpen({id,number})} onClose={()=>setOpen(undefined)} />}
    </div>}
  </section>
}
