import { lotStatus } from './lotStatus'
import { traceLayout } from './traceLayout'
import LotPicker from './LotPicker'
import LookupError from './LookupError'
import { useEffect, useMemo, useState } from 'react'
import { Background, Controls, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from '@xyflow/react'
import { getImpact, REPLAY } from './api'
import type { Impact, ImpactNode, Source } from './types'

const COL_W = 198
const ROW_H = 83
const COLUMN_NAMES = ['LOT', '관절 모듈', '로봇', '출하 고객']

type Data = { n: ImpactNode; disabled: boolean; selected: boolean }

function Card({ data }: NodeProps<Node<Data>>) {
  const { n, disabled, selected } = data
  const cls = ['card', n.kind, disabled && n.kind === 'lot' ? 'blocked' : '', n.shipped ? 'shipped' : '', selected ? 'sel' : '']
  return (
    <div className={cls.join(' ')}>
      <Handle type="target" position={Position.Left} />
      <div className="card-top">
        <span className="kind">{n.kind === 'lot' ? `LOT · ${n.item_code}` : n.kind === 'customer' ? '출하 고객' : n.item_code}</span>
        {n.kind === 'lot' && <span className={`pill ${disabled ? 'red' : 'amber'}`}>{lotStatus(disabled)}</span>}
        {n.shipped && <span className="pill red">출하됨</span>}
        {n.shipping_status === 'restricted' && <span className="pill amber">출하 조회 제한</span>}
        {n.kind === 'unit' && !n.shipped && n.shipping_status !== 'restricted' && n.level >= 2 && <span className="pill gray">{n.warehouse ? '창고 기록 있음' : '출하 미확인'}</span>}
      </div>
      <div className="card-label">{n.label}</div>
      <Handle type="source" position={Position.Right} />
    </div>
  )
}

function ColumnHead({ data }: NodeProps<Node<{ text: string }>>) {
  return <div className="col-head">{data.text}</div>
}

const nodeTypes = { card: Card, head: ColumnHead }

function layout(g: Impact, selected: string | null): { nodes: Node<Data | { text: string }>[]; edges: Edge[] } {
  const { related, byLevel, rows, shippedPath, pathEdge } = traceLayout(g, selected)
  const nodes: Node<Data | { text: string }>[] = COLUMN_NAMES.slice(0, byLevel.size).map((text, i) => ({
    id: `head:${i}`, type: 'head', position: { x: i * COL_W, y: -56 }, data: { text }, selectable: false,
  }))
  for (const n of g.nodes) {
    nodes.push({
      id: n.id,
      type: 'card',
      ariaLabel: n.label,
      style: { opacity: selected && !related.has(n.id) ? 0.34 : 1 },
      position: { x: n.level * COL_W, y: (rows.get(n.id) ?? 0) * ROW_H },
      data: { n, disabled: g.batch_disabled, selected: n.id === selected },
    })
  }
  const edges: Edge[] = g.edges.map((e) => {
    const hot = shippedPath.has(e.target) || e.target.startsWith('customer:')
    const lit = pathEdge(e.source, e.target)
    const stroke = hot ? '#c2410c' : selected ? '#315acb' : '#8497b2'
    const strokeWidth = selected ? 2.4 : hot ? 2 : 1.6
    return {
      markerEnd: { type: MarkerType.ArrowClosed, color: stroke, width: 17 / strokeWidth, height: 17 / strokeWidth },
      id: `${e.source}->${e.target}`,
      source: e.source,
      target: e.target,
      animated: hot && lit,
      style: {
        stroke,
        strokeWidth,
        opacity: lit ? 1 : 0.16,
      },
    }
  })
  return { nodes, edges }
}

export default function ImpactView({ batch, initialNode, onBatch, onSource }: { batch: string; initialNode?: string; onBatch: (b: string) => void; onSource: (s: Source) => void }) {
  const [live, setLive] = useState(false)
  const [g, setG] = useState<Impact | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [sel, setSel] = useState<string | null>(null)
  const [input, setInput] = useState(batch)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let active = true
    setG(null)
    setErr(null)
    setSel(null)
    setInput(batch)
    if (!batch) { setErr('조회할 LOT를 선택하세요.'); return }
    getImpact(batch)
      .then(({ data, source }) => {
        if (!active) return
        setLive(source === 'live')
        setG(data)
        if (initialNode && data.nodes.some(n => n.id === initialNode)) setSel(initialNode)
        onSource(source)
      })
      .catch(e => {
        if (!active) return
        setG(null)
        setErr(e.message)
      })
    return () => { active = false }
  }, [batch, initialNode, onSource, retry])

  const flow = useMemo(() => (g ? layout(g, sel) : null), [g, sel])
  const selected = g?.nodes.find((n) => n.id === sel)
  function connections(direction: 'source' | 'target', title: string) {
    if (!g || !selected) return null
    const ids = new Set(g.edges.filter(e => e[direction] === selected.id).map(e => direction === 'source' ? e.target : e.source))
    if (!ids.size) return null
    return <><dt>{title}</dt><dd className="path-links">{g.nodes.filter(n => ids.has(n.id)).map(n =>
      <button key={n.id} onClick={() => setSel(n.id)}>{n.label}</button>
    )}</dd></>
  }

  return (
    <section className="view impact-view">
      <div className="toolbar">
        <h2>제품·고객 추적</h2>
        <div className="page-actions">
          <a href={'#/flow?lot=' + encodeURIComponent(batch)}>업무 흐름과 함께 보기 →</a>
          {!REPLAY && live && g && <a href={'#/chat?lot=' + encodeURIComponent(batch)}>이 LOT 질문하기 →</a>}
        </div>
      </div>
      <div className="toolbar">
        <form onSubmit={(e) => { e.preventDefault(); onBatch(input.trim()) }}>
          <label htmlFor="impact-lot">LOT 번호</label>
          <input id="impact-lot" required pattern=".*\S.*" value={input} onChange={(e) => setInput(e.target.value)} />
          <button>조회</button>
          <LotPicker current={batch} onSelect={value => { setInput(value); onBatch(value) }} />
        </form>
        {g && (
          <div className="chips impact-counts">
            <span className="chip">관절 모듈 <b>{g.summary.intermediate}개</b></span>
            <span aria-hidden="true">→</span>
            <span className="chip">로봇 <b>{g.summary.finished}대</b></span>
            <span aria-hidden="true">→</span>
            <span className="chip warn">출하 <b>{g.summary.shipped}대</b></span>
            {!!g.summary.shipping_restricted && <span className="chip">출하 조회 제한 {g.summary.shipping_restricted}건</span>}
            <span aria-hidden="true">→</span>
            <span className="chip">고객사 <b>{g.summary.customers}곳</b></span>
          </div>
        )}
      </div>
      {err && (batch ? <LookupError message={err} onRetry={() => setRetry(n => n + 1)}
        hasRecording={batch === 'R-2411-07' || batch === 'R-2412-03'} /> : <p className="muted">{err}</p>)}
      {!err && !g && <div className="panel muted" role="status">영향 경로를 불러오는 중…</div>}
      {g && flow && (
        <div className="split">
          <div className="canvas">
            <ReactFlow
              key={g.batch_no}
              nodes={flow.nodes}
              edges={flow.edges}
              nodeTypes={nodeTypes}
              minZoom={0.2}
              fitView
              fitViewOptions={{ padding: 0.05, maxZoom: 1.25 }}
              nodesDraggable={false}
              onNodeClick={(_, n) => n.type === 'card' && setSel(n.id)}
              onPaneClick={() => setSel(null)}
              proOptions={{ hideAttribution: true }}
            >
              <Background gap={24} color="#e2e8f0" />
              <Controls showInteractive={false} />
            </ReactFlow>
          </div>
          <aside className="detail" aria-live="polite">
            <select className="impact-picker" aria-label="영향 경로에서 항목 선택" value={sel ?? ''} onChange={e => setSel(e.target.value || null)}>
              <option value="">전체 경로</option>
              {COLUMN_NAMES.map((name, level) => {
                const nodes = g.nodes.filter(n => n.level === level)
                return nodes.length ? <optgroup label={name} key={name}>
                  {nodes.map(n => <option key={n.id} value={n.id}>{n.label}{n.shipped && ' · 출하됨'}</option>)}
                </optgroup> : null
              })}
            </select>
            {!selected ? (
              <>
                <h3>LOT {g.batch_no}</h3>
                <p className="muted">{g.item_code} 자재에서 완제품과 출하 고객까지 연결된 경로입니다.</p>
                <dl>
                  <dt>LOT 상태</dt><dd><span className={'pill ' + (g.batch_disabled ? 'red' : 'gray')}>{lotStatus(g.batch_disabled)}</span></dd>
                  <dt>들어간 관절 모듈</dt><dd>{g.summary.intermediate}개</dd>
                  <dt>들어간 로봇</dt><dd>{g.summary.finished}대</dd>
                  <dt>이미 출하</dt><dd>{g.summary.shipped}대</dd>
                </dl>
                <p className="hint">카드를 누르면 관련 경로만 진하게 표시됩니다.</p>
              </>
            ) : (
              <>
                <button className="back-lot" onClick={() => setSel(null)}>← LOT 요약</button>
                <h3>{selected.label}</h3>
                <p className="muted">{selected.item_name ?? (selected.kind === 'customer' ? '출하 고객' : selected.item_code)}</p>
                <dl>
                  {selected.made_at && (<><dt>생산 일시</dt><dd>{selected.made_at.slice(0, 16)}</dd></>)}
                  {selected.made_by && (<><dt>생산 기록</dt><dd className="mono">{selected.made_by}</dd></>)}
                  {selected.warehouse && !selected.shipped && (<><dt>위치</dt><dd>{selected.warehouse}</dd></>)}
                  {selected.shipping_status === 'restricted' && <><dt>출하</dt><dd>출하 조회 제한</dd></>}
                  {selected.shipped && (<><dt>출하</dt><dd>{selected.shipped.customer}<br /><span className="mono">{selected.shipped.delivery_note}</span> · {selected.shipped.date?.slice(0, 10)}</dd></>)}
                  {connections('target', '이전 단계')}
                  {connections('source', '다음 단계')}
                </dl>
              </>
            )}
            {!!g.summary.shipped && <p className="hint" style={{ color: '#ad3c0b' }}>주황색 점선은 고객까지 출하된 경로입니다.</p>}
          </aside>
        </div>
      )}
    </section>
  )
}
