import { ecnImpacts } from './traceLayout'
import { lotStatus } from './lotStatus'
import FlowQuestion from './FlowQuestion'
import { useLayoutEffect, useRef, useState } from 'react'
import type { PreviewSplit } from './useFlowSplit'
import type { Flow } from './FlowView'
import type { ImpactNode, Source } from './types'
import Icon from './Icon'
import FlowDocument from './FlowDocument'
import OriginalPreview from './OriginalPreview'
import './flow-inspector.css'

export type InspectionTarget =
  | { type: 'node'; id: string }
  | { type: 'doc'; id: string; original?: boolean; number?: string }
  | { type: 'list'; mode: 'all' | 'missing' | 'pending'; stage: string }

type Props = {
  flow: Flow
  source: Source | null
  pending: Flow['docs']
  stageOf: (kind: string) => string
  target?: InspectionTarget
  notice?: Flow['docs'][number]
  issue: string
  onProduct: (id: string) => void
  pinnedPath?: string | null
  split?: PreviewSplit
  onOpen: (next: InspectionTarget) => void
  onSwitch: (id: string) => void
  onBack?: () => void
  onClose: () => void
}

function DocumentRows({ docs, onOpen, production }: { docs: Flow['docs']; onOpen: Props['onOpen']; production?: string }) {
  return <div className="inspect-rows">
    {docs.map(d => <button key={d.id} className="event-line" onClick={() => onOpen({ type: 'doc', id: d.id, number: d.kind === 'production' ? production : undefined })}>
      <span>
        <strong>{d.label}{d.count > 1 && ' · ' + d.count + '건'}</strong>
        <small>{production && d.kind === 'production' ? production : d.number}</small>
        <small>{[d.date, d.dept, d.status === 'Open' ? '진행 중' : d.status === 'Closed' ? '종료' : d.status].filter(Boolean).join(' · ')}</small>
      </span>
      <Icon name="arrow" size={16} />
    </button>)}
  </div>
}

function NodeInfo({ node, flow, source, onOpen }: Pick<Props, 'flow' | 'source' | 'onOpen'> & { node: ImpactNode }) {
  const { nodes, edges } = flow.trace!
  const before = nodes.filter(n => edges.some(e => e.source === n.id && e.target === node.id))
  const after = nodes.filter(n => edges.some(e => e.target === n.id && e.source === node.id))
  const ecn = node.kind === 'unit' ? ecnImpacts(flow).get(node.label) : undefined
  const linked = node.kind === 'customer' ? before : [node]
  const docs = flow.docs.filter(d => node.kind === 'lot' ? d.stage === 'material' :
    linked.some(n => d.serial === n.label ||
      (d.kind === 'production' && n.made_by && d.numbers.includes(n.made_by)) ||
      (d.kind === 'delivery' && n.shipped && d.numbers.includes(n.shipped.delivery_note))))
  const links = (title: string, list: ImpactNode[]) => list.length > 0 && <div className="inspect-links">
    <h4>{title}</h4>
    {list.map(n => <button key={n.id} onClick={() => onOpen({ type: 'node', id: n.id })}>{n.label}</button>)}
  </div>
  return <>
    <div className="inspect-identity">
      <h3>{node.label}</h3>
      <span>{node.item_name || node.item_code || '출하 고객'}</span>
    </div>
    {ecn?.map(({item,proof}) => <div key={proof.order} className="inspect-gap">
      <strong>ECN 미적용 영향 · {item}</strong>
      <p>{proof.order} · 생산 당시 기준 {proof.expected} · 실제 적용 {proof.applied}</p>
      <small>배포 {proof.sent_at} → 생산 시작 {proof.started_at}</small>
    </div>)}
    <FlowQuestion flow={flow} source={source} node={node}
      onDoc={(id,number)=>onOpen({type:'doc',id,number})} />
    <dl className="inspect-values">
      {node.kind === 'lot' && <>
        <dt>ERP 상태</dt><dd>{lotStatus(flow.lot_blocked)}</dd>
        {flow.received_qty != null && <><dt>입고량</dt><dd>{flow.received_qty}{flow.received_uom || '개'}</dd></>}
        {flow.stock_qty != null && <><dt>재고</dt><dd>{flow.stock_qty}개</dd></>}
      </>}
      {node.made_at && <><dt>생산 일시</dt><dd>{node.made_at.slice(0,16)}</dd></>}
      {node.made_by && <><dt>생산 전표</dt><dd>{node.made_by}</dd></>}
      {node.shipping_status === 'restricted' ? <>
        <dt>출하</dt><dd>출하 조회 제한 · 현재 계정으로 확인할 수 없습니다</dd>
      </> : node.shipped ? <>
        <dt>출하 고객</dt><dd>{node.shipped.customer}</dd>
        {node.shipped.date && <><dt>출하일</dt><dd>{node.shipped.date.slice(0,10)}</dd></>}
        <dt>출하 전표</dt><dd>{node.shipped.delivery_note}</dd>
      </> : node.kind === 'unit' && !after.length && <>
        <dt>출하</dt><dd>출하 기록 없음 · 실물 위치 확인 필요</dd>
        {node.warehouse && <><dt>기록 창고</dt><dd>{node.warehouse}</dd></>}
      </>}
    </dl>
    {links('이전 단계', before)}
    {links('다음 단계', after)}
    {docs.length > 0 && <><h4>관련 문서</h4><DocumentRows docs={docs} onOpen={onOpen} production={node.made_by} /></>}
    {source === 'live' && <a className="inspect-expand" target="_blank" rel="noreferrer"
      href={'#/impact?lot=' + encodeURIComponent(flow.lot) + '&node=' + encodeURIComponent(node.id)}>영향 경로 확대 ↗</a>}
  </>
}

function Checkpoints({ flow, notice, issue, onProduct, onOpen }: Pick<Props, 'flow' | 'notice' | 'issue' | 'onProduct' | 'onOpen'>) {
  const [expanded, setExpanded] = useState(false)
  const ids = new Set(flow.trace?.nodes.map(n => n.id))
  const products = (flow.outputs ?? []).filter(item => ids.has(item.id))
  const shipped = products.filter(p => p.delivery || p.customer)
  const ordered = [...shipped, ...products.filter(p => !p.delivery && !p.customer)]
  return <div className="checkpoints">
    {notice && <>
      <button className="check-issue" onClick={() => onOpen({ type: 'doc', id: notice.id })}>
        <b>{issue}</b><span>{notice.number} · 근거 문서 보기 ›</span>
      </button>
      {notice.status === '불합격' && <p>{flow.lot_blocked ? 'ERP에 사용 중지가 설정되어 있습니다.' :
        '검사 결과는 불합격이지만 ERP에는 사용 중지가 설정되지 않았습니다.'} 연결 제품의 불량 여부는 별도 확인이 필요합니다.</p>}
    </>}
    {products.length > 0 && <>
      <h4>제품별 출하 기록</h4>
      {(expanded ? ordered : ordered.slice(0, 3)).map(item =>
        <button key={item.id} className="check-product" onClick={() => onProduct(item.id)}>
          <b>{item.serial}</b>
          <span>{item.shipping_status === 'restricted' ? '출하 조회 제한' : item.customer ? '→ ' + item.customer : item.delivery ? '출하 전표 있음 · 고객 미확인' : '출하 기록 없음'}</span>
          <Icon name="arrow" size={16} />
        </button>)}
      {ordered.length > 3 && <button className="check-more" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        {expanded ? '접기' : '제품 ' + ordered.length + '개 모두 보기'}
      </button>}
    </>}
    <p className="check-help">문서나 제품을 선택하면 이곳에서 상세 정보를 보고 질문할 수 있습니다.</p>
    <h4>최근 문서</h4>
  </div>
}

export default function FlowInspector({ flow, notice, issue, onProduct, source, pending, stageOf, target, split, pinnedPath, onOpen, onSwitch, onBack, onClose }: Props) {
  const body = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    if (!body.current) return
    body.current.scrollTop = 0
    if (target) body.current.focus({ preventScroll: true })
  }, [target])

  const doc = target?.type === 'doc' ? flow.docs.find(d => d.id === target.id) : undefined
  const node = target?.type === 'node' ? flow.trace?.nodes.find(n => n.id === target.id) : undefined
  const list = target?.type === 'list' ? target : undefined
  const stage = list?.stage && flow.stages.find(s => s.id === list.stage)
  const pinned = pinnedPath && flow.trace?.nodes.find(n=>n.id===pinnedPath)
  const original = target?.type === 'doc' && target.original
  const title = original ? '원본 문서' : node ? (node.kind === 'lot' ? 'LOT 상세' : node.kind === 'customer' ? '고객 상세' : '제품 상세') :
    doc ? '문서 상세' : !list ? '확인할 항목' : list.mode === 'pending' ? '승인 대기' :
    list.mode === 'missing' ? '누락 문서' : stage ? '단계별 문서' : '전체 문서'
  const docs = list?.mode === 'missing' ? [] : list?.mode === 'pending' ? pending :
    flow.docs.filter(d => !stage || d.stage === stage.id).sort((a,b) => (b.date ?? '').localeCompare(a.date ?? ''))
  const gaps = list && list.mode !== 'pending' ? flow.missing.filter(d => !stage || stageOf(d.kind) === stage.id) : []
  return <aside id="flow-inspector" className={'overview-panel flow-inspector' + (target ? ' active' : '')} aria-label="흐름도 상세 정보">
    <header>
      {onBack && !original && <button className="inspect-back" onClick={onBack} aria-label="이전 상세 정보">←</button>}
      <h3>{title}</h3>
      {original && source === 'live' && <select className="original-switch" aria-label="다른 원본 열기" value=""
        onChange={e => onSwitch(e.target.value)}>
        <option value="" disabled>원본 전환</option>
        {flow.docs.filter(d => d.id !== doc?.id && (d.url || d.kind === 'change_request')).map(d =>
          <option key={d.id} value={d.id}>{d.label} · {d.number}</option>)}
      </select>}
      {target ? <button className="inspect-close" onClick={onClose} aria-label="상세 정보 닫기" title="닫기 (Esc)">×</button>
        : <button className="inspect-all" onClick={() => onOpen({ type: 'list', mode: 'all', stage: '' })}>전체 문서 보기 →</button>}
    </header>
    <div className="inspect-body" ref={body} tabIndex={-1} role="region" aria-label={title}>
      {node && <NodeInfo node={node} flow={flow} source={source} onOpen={onOpen} />}
      {doc && target?.type === 'doc' && (original ?
        <OriginalPreview question={number=><>
          {pinned && <FlowQuestion flow={flow} source={source} node={pinned} />}
          <FlowQuestion flow={flow} source={source} doc={doc} number={number} />
        </>} split={split} key={doc.id} lot={flow.lot} doc={doc} initialNumber={target.number} source={source} onBack={onBack ?? onClose} /> :
        <FlowDocument key={doc.id} flow={flow} doc={doc} source={source} selectedNumber={target.number}
          onPreview={() => onOpen({ ...target, original: true })}
          onSelect={(id,number) => onOpen({ type: 'doc', id, number })} />)}
      {!target && <Checkpoints flow={flow} notice={notice} issue={issue} onProduct={onProduct} onOpen={onOpen} />}
      {!target && <DocumentRows docs={docs.filter(d => d.date).slice(0,5)} onOpen={onOpen} />}
      {!target && !docs.some(d => d.date) && <p>날짜가 기록된 문서가 없습니다.</p>}
      {list && <>
        {stage && <div className="inspect-identity"><h3>{stage.label}</h3>
          <span>{stage.items.join(' · ') || '연결 기록 없음'}</span></div>}
        {gaps.map(gap => <div key={gap.kind + ":" + gap.why} className="inspect-gap">
          <strong>{gap.label} · 누락</strong><small>{gap.dept}</small><p>{gap.why}</p>
          {gap.documents?.map(number => {
            const record = flow.docs.find(d => d.numbers.includes(number))
            return record && <button key={number} className="link" onClick={() => onOpen({type:'doc',id:record.id,number})}>
              {record.label} {number} 확인 ›
            </button>
          })}
        </div>)}
        <DocumentRows docs={docs} onOpen={onOpen} />
        {!docs.length && !gaps.length && <p>{list.mode === 'missing' ? '누락된 문서가 없습니다.' : '연결된 문서가 없습니다.'}</p>}
      </>}
    </div>
  </aside>
}
