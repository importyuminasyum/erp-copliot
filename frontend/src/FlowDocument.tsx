import { useState } from 'react'
import FlowQuestion from './FlowQuestion'
import { caseFromDoc, caseLink } from './workcase'
import { DocumentCompare } from './CompareView'
import OriginalPreview from './OriginalPreview'
import { ProgressEvidence } from './DocumentProgress'
import { progressModel } from './progressModel'
import type { Flow } from './FlowView'
import type { Source } from './types'

type FlowDoc = Flow['docs'][number]
type FlowLink = Flow['links'][number]

type Props = {
  flow: Flow
  source: Source | null
  doc: FlowDoc
  onSelect: (id: string, number?:string) => void
  onClose?: () => void
  onPreview?: () => void
  selectedNumber?: string
}

export default function FlowDocument({ flow, source, doc: d, onSelect, onClose, onPreview, selectedNumber }: Props) {
  const [preview, setPreview] = useState(false)
  if (preview) return <div className="fl-panel">
    <OriginalPreview question={number=><FlowQuestion flow={flow} source={source} doc={d} number={number}/>} lot={flow.lot} doc={d} source={source} initialNumber={selectedNumber} onBack={() => setPreview(false)} />
  </div>
  const work = source === 'live' ? caseFromDoc(d,selectedNumber) : undefined
  const byId = new Map(flow.docs.map(doc => [doc.id, doc]))
  const name = (id: string) => id === 'stage:material' ? 'LOT ' + flow.lot : byId.get(id)?.label ?? id
  const ins = flow.links.filter((l) => l.target === d.id)
  const outs = flow.links.filter((l) => l.source === d.id)
  const line = (l: FlowLink, other: string, dir: string) => (
    <li key={`${l.source}-${l.target}-${l.via}`} className={l.strength === 'weak' ? 'error' : undefined}>
      {dir} {byId.has(other)
        ? <button className="neighbor" onClick={() => onSelect(other)}>{name(other)} · {byId.get(other)?.number}</button>
        : name(other)} · {l.via_label}{l.strength === 'weak' ? ' (약한 연결)' : ''}
    </li>
  )
  return (
    <div className="fl-panel">
      <h3>{d.label}{d.count > 1 ? ` ×${d.count}` : ''}</h3>
      <span className="muted">{d.dept} · {d.where_label}</span>
      <div className="row">
        {(d.url || d.kind === 'change_request') && <button className="go" onClick={onPreview ?? (() => setPreview(true))}>원본 보기</button>}
        {onClose && <button onClick={onClose}>닫기</button>}
      </div>
      <ProgressEvidence items={progressModel(flow).events.filter(item=>item.id===d.id && (!selectedNumber || item.number===selectedNumber || item.itemTask))} />
      {work && <a className="wc-open" href={caseLink(work.team,work.number)}>{work.team} 업무 흐름 확인 →</a>}
      <FlowQuestion flow={flow} source={source} doc={d} number={selectedNumber} onDoc={onSelect} />
      <dl>
        {selectedNumber && d.numbers.includes(selectedNumber) && d.count > 1 &&
          <><dt>선택 전표</dt><dd className="mono"><strong>{selectedNumber}</strong></dd></>}
        {d.item_code && <><dt>제품 품번</dt><dd>{d.item_code}</dd></>}
        {d.reference && <><dt>관리 번호</dt><dd>{d.reference}</dd></>}
        <dt>번호</dt><dd className="mono">{d.numbers.join(', ')}</dd>
        {d.date && <><dt>날짜</dt><dd>{d.date}</dd></>}
        {d.status && <><dt>상태</dt><dd>{d.status === 'Open' ? '진행 중' : d.status === 'Closed' ? '종료' : d.status}</dd></>}
        {d.value && <><dt>내용</dt><dd>{d.value}</dd></>}
        {d.note && <><dt>메모</dt><dd>{d.note}</dd></>}
        {d.place && <><dt>올린 곳</dt><dd>{d.place}</dd></>}
      </dl>
      {!!d.rows?.length && <details className="compare-inline">
        <summary>이 LOT에 연결된 전표 행 {d.rows.length}건</summary>
        <ul>{d.rows.map((r,i) => <li key={r.row_id || i}>
          <strong>{r.item_code} · {r.qty ?? '수량 미확인'} {r.uom}</strong>
          {r.order_number && ' · 발주 ' + r.order_number}{r.request_number && ' · 구매 요청 ' + r.request_number}
          {r.row_id && <div className="muted small">행 번호 {r.row_id}</div>}
        </li>)}</ul>
      </details>}
      {source === 'live' && (d.kind === 'purchase_order' || d.kind === 'receipt') &&
        <details className="compare-inline"><summary>외부 문서와 대조</summary>
          <DocumentCompare compact initialKind={d.kind === 'receipt' ? 'receipt' : 'order'} initialNumber={selectedNumber || d.numbers[0]} />
        </details>}
      <b>이어진 서류</b>
      {ins.length + outs.length === 0 ? <p className="muted">연결 없음</p> : (
        <ul>{ins.map((l) => line(l, l.source, '←'))}{outs.map((l) => line(l, l.target, '→'))}</ul>
      )}

    </div>
  )
}
