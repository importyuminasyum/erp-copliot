import type { buildSpace, Block } from './spaceModel'
import type { Screen, View } from './spaceProjection'
import { traceLayout } from './traceLayout.ts'

type Space = ReturnType<typeof buildSpace>
type Stage = { name: string; blocks: Block[] }
type Place = { point: Screen; side: number; width: number; labelY: number; sub: string; status: string }

// 불합격 문서에서 LOT까지 확인된 연결만 사용한다. 약한 연결도 원래 강도를 유지한다.
export function issueLink(model: Space, id?: string) {
  if (!id || !model.lotId) return
  const direct = model.edges.find(e => e.source === id && e.target === model.lotId)
  if (direct) return direct
  // 입고 검사는 ERP에서 LOT 또는 해당 LOT의 입고 전표가 검사 문서를 가리킨다.
  if (model.byId.get(id)?.doc?.kind !== 'incoming_inspection') return
  const inbound = model.edges.find(e => e.target === id &&
    (e.source === model.lotId || model.byId.get(e.source)?.doc?.kind === 'receipt'))
  if (inbound) return { source:id, target:model.lotId, kind:inbound.kind }
}

export function impactStages(model: Space, failureId?: string) {
  const { trace, byId, lotId, suppliers } = model
  if (!lotId) return null
  const issue = issueLink(model, failureId)
  const source = [...suppliers.map(n => byId.get(n.id)!)]
  if (issue) source.unshift(byId.get(issue.source)!)
  // 하위 제품부터 역순으로 정렬해 ERP가 모듈을 섞어서 보내도 같은 제품의 부품을 모은다.
  const levels = [...new Set(trace.nodes.filter(n => n.kind === 'unit').map(n => n.level))].sort((a,b) => a-b)
  const columns = levels.map(level => trace.nodes.filter(n => n.kind === 'unit' && n.level === level))
  const rank = new Map<string, number>()
  const downstream = new Map<string,string[]>()
  for (const {source,target} of trace.edges) {
    const targets = downstream.get(source) ?? []
    targets.push(target)
    downstream.set(source, targets)
  }
  const order = (id: string) => Math.min(...(downstream.get(id) ?? []).map(t => rank.get(t) ?? Infinity))
  for (const column of [...columns].reverse()) {
    column.sort((a,b) => order(a.id)-order(b.id))
    column.forEach((n,i) => rank.set(n.id,i))
  }
  const units = columns.flat()
  const { rows, tallest } = traceLayout({ ...trace, nodes:[...trace.nodes.filter(n => n.kind !== 'unit'), ...units] }, null)
  const customers = trace.nodes.filter(n => n.kind === 'customer')
  const stages: Stage[] = []
  if (source.length) stages.push({ name:issue ? '문제 발생' : '공급사', blocks:source })
  stages.push({ name:'자재 LOT', blocks:[byId.get(lotId)!] })
  columns.forEach((column,i) => stages.push({
    name:i === columns.length-1 ? '완제품' : levels.length === 2 ? '모듈' : '중간 조립 ' + (i+1),
    blocks: column.map(n => byId.get(n.id)!),
  }))
  if (customers.length) stages.push({ name:'출하 고객', blocks:customers.map(n => byId.get(n.id)!) })
  const ids = new Set(stages.flatMap(s => s.blocks.map(b => b.id)))
  const edges = model.edges.filter(e => e.kind === 'trace' && ids.has(e.source) && ids.has(e.target))
  if (issue) edges.push(issue)
  return { stages, rows, tallest, ids, edges, issue, lotId, nodes:new Map(trace.nodes.map(n => [n.id,n])) }
}

type Impact = NonNullable<ReturnType<typeof impactStages>>

// 불합격 근거에서 실제로 도달 가능한 가지에만 불을 켠다. 공급사→LOT는 입고 이력이다.
export function impactSequence(plan: Impact | null, selected: string | null) {
  if (!plan?.issue) return []
  const { issue, stages, edges, lotId } = plan
  const trace = { nodes: [...plan.nodes.values()], edges: edges.filter(e => e.kind === 'trace') }
  const { related, shippedPath } = traceLayout(trace, selected)
  const customerOnly = selected?.startsWith('supplier:') &&
    trace.nodes.some(n => n.kind === 'customer' && related.has(n.id))
  const included = (id: string) => !selected || (related.has(id) && (!customerOnly || shippedPath.has(id)))
  if (!included(lotId)) return []
  const reached = new Set([issue.source])
  const steps = stages.map((stage, column) => {
    const ids = stage.blocks.map(b => b.id).filter(id => reached.has(id))
    const currentIds = new Set(ids)
    const wires = edges.filter(e => currentIds.has(e.source) && included(e.target) && !reached.has(e.target))
    for (const wire of wires) reached.add(wire.target)
    return { column, name: stage.name, ids, wires: wires.map(e => e.source+'>'+e.target) }
  }).filter(step => step.ids.length)
  if (selected && !selected.startsWith('supplier:') && !reached.has(selected)) return []
  return steps
}

// 경로는 화면을 향하고 큐브와 받침대는 카메라 방향에 따라 회전한다.
// 이름은 큐브 아래에 두고 수직 분기선은 열 사이의 빈 공간에만 그린다.
export function positionImpact(plan: Impact, width: number, height: number, view: View) {
  const { stages, tallest, rows, nodes, issue, lotId } = plan
  const pitch = width/stages.length
  const small = pitch < 112
  const font = Math.max(9,Math.min(13.5,pitch/9))
  const items = new Map<string,Place>()
  const step = (height-88)/Math.max(tallest, 3)
  const center = (height+6)/2
  const zoom = view.zoom
  const projectX = (x: number) => width/2 + (x-width/2)*zoom + view.dx
  const projectY = (y: number) => center + (y-center)*zoom + view.dy
  const headers = stages.map((s,i) => {
    const x = projectX((i+.5)*pitch)
    s.blocks.forEach((b,k) => {
      const short = b.area === 'assembly'
      const many = s.blocks.length > 1
      const index = rows.get(b.id) ?? (tallest-1)/2
      const row = b.kind === 'supplier' || b.id === issue?.source
        ? many ? (k-(s.blocks.length-1)/2) * Math.min(142,(height-114)/s.blocks.length) : 0
        : (index-(tallest-1)/2)*step
      const y = projectY(center + row)
      const side = Math.min(pitch*.26, short ? 21 : 35, many ? step*.48 : 40) * zoom
      const point = { x, y, depth:0 }
      const node = nodes.get(b.id)
      const sub = b.kind === 'unit' && b.status === 'issue' ? 'ECN 미적용 영향' : b.doc?.number ?? (b.kind === 'supplier' ? '공급사' : b.id === lotId ? node?.item_code ?? '' : '')
      const status = node?.shipping_status === 'restricted' ? '출하 조회 제한' :
        node?.shipped ? '출하 완료' : b.area === 'product' ? '출하 기록 없음' : b.id === issue?.source ? '불합격' : ''
      items.set(b.id, { point, side, width:Math.min(pitch*zoom-4, pitch*1.4), labelY:y+side*1.08+5, sub, status })
    })
    return { name:s.name, x }
  })
  return { items, headers, small, font:font*Math.min(1.24, zoom), pitch }
}

// 노드에서 수평으로 나간 후 열 사이의 공용 세로선을 따라간다.
// 화살표는 도착 큐브 바로 앞에 놓아 세 개 모듈이 합쳐지는 방향을 표시한다.
type WireEnd = Pick<Place, 'point' | 'side'>
export function impactWire(a: WireEnd, b: WireEnd, offset = 0) {
  const x1 = a.point.x + a.side*.78 + 1
  const x2 = b.point.x - b.side*.78 - 3
  const y1 = a.point.y, y2 = b.point.y + offset*b.side*.26
  const x = (a.point.x + b.point.x)/2
  const r = Math.max(0, Math.min(9,Math.abs(y2-y1)/2,x-x1-2,x2-x-5))
  const dir = Math.sign(y2-y1)
  const d = y1 === y2 ? `M${x1} ${y1} H${x2}` :
    `M${x1} ${y1} H${x-r} Q${x} ${y1} ${x} ${y1+r*dir} V${y2-r*dir} Q${x} ${y2} ${x+r} ${y2} H${x2}`
  return { d, transform:'translate(' + (x2-2) + ' ' + y2 + ')' }
}
