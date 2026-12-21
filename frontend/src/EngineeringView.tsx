import { useState } from 'react'
import type { Flow } from './FlowView'
import type { Source } from './types'
import FlowDocument from './FlowDocument'
import './engineering.css'

type Doc = Flow['docs'][number]
type ProductionProof = {
  order: string; started_at: string | null; applied: string | null; expected: string | null
  approved_at: string | null; sent_at: string | null; status: '적용' | '미적용' | '확인 필요'
  products: { item: string; serial: string; customer: string | null; delivery: string | null; shipping_status: string }[]
}
export type Register = {
  proof_state?: 'unconfigured' | 'limited' | 'ready'
  proofs?: ProductionProof[]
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
    ...r.orders.flatMap(o=>[o.number,o.ecn]),...r.production,
    ...(r.proofs ?? []).flatMap(p => [p.applied,p.expected,...p.products.flatMap(r=>[r.serial,r.customer])])].join(' ').toLowerCase().includes(term))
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
      onClick={()=>{setItem(r.item);setOpen(undefined)}}>{r.item}
      {r.proofs?.some(p => p.status === '미적용') && ' · 미적용'}</button>)}</div>
    {!row && <div className="panel muted">{term?'일치하는 품번이나 문서가 없습니다.':'이 LOT에서 조회할 수 있는 설계·생산 연결 기록이 없습니다.'}</div>}
    {row && <div className={'eng-layout'+(selected?' reading':'')}>
      <div>
        <div className="eng-status">
          <div><small>제품 품번</small><h3>{row.item}</h3></div>
          <div><small>조회 범위 내 최신 배포 ECN</small><h3>{row.latest?.number || row.state}</h3></div>
          <div><small>승인 후 배포 메일 발송</small><h3>{row.latest?.sent_at || '발송 시각 미확인'}</h3></div>
        </div>
        <p className="eng-note">승인 후 배포 메일 발송이 확인된 ECN만 생산 기준으로 표시합니다. 생산 시작 당시의 기준과 실적에 기록된 적용 번호를 대조합니다.</p>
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
          {row.proofs?.length ? row.proofs.map(p =>
            <article key={p.order} className="eng-proof">
              <b className={'pill '+(p.status==='미적용'?'red':p.status==='적용'?'green':'amber')}>{p.status}</b>
              <strong>{p.order}</strong>
              <p>생산 당시 기준 <b>{p.expected || '미확인'}</b> · 실제 적용 <b>{p.applied || '미확인'}</b></p>
              <small>승인 {p.approved_at || '미확인'} → 메일 발송 {p.sent_at || '미확인'} → 생산 시작 {p.started_at || '미확인'}</small>
              {p.products.map(product => <p key={product.serial}>{product.item} · {product.serial} → {
                product.shipping_status === 'restricted' ? '출하 조회 제한' :
                  product.delivery ? [product.customer,product.delivery].filter(Boolean).join(' · ') : '출하 기록 없음'
              }</p>)}
            </article>) : <p className="muted small">{row.proof_state==='limited' ? '생산 증빙 조회 제한' : '실제 적용 ECN 미확인'} · 생산 시작 시각과 적용 번호가 필요합니다.</p>}
          <div>{row.orders.length ? row.orders.map(o=>record(o.number,'작업지시 기재 · '+(o.ecn || 'ECN 미확인'))) :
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
