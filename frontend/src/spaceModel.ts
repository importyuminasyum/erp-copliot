import type { Progress } from './progressModel'
import type { Flow } from './FlowView'
import { ecnImpacts, traceOutputIds, withSuppliers } from './traceLayout.ts'

// 각 업무 구역의 월드 좌표. 카메라 방향이나 필터가 바뀌어도 위치를 유지한다.
export const areas = {
  supply: { title: '구매·공급', x: -1, z: 1, color: '#639cff' },
  material: { title: '입고·자재', x: -1, z: 0, color: '#9484ff' },
  quality: { title: '품질 검사', x: 0, z: 1, color: '#21d7ab' },
  process: { title: '생산기술', x: -2, z: -1, color: '#68dcca' },
  service: { title: '서비스', x: 1, z: 1, color: '#fea076' },
  design: { title: '설계', x: -1, z: -1, color: '#55baff' },
  assembly: { title: '모듈 조립', x: 0, z: 0, color: '#23cce8' },
  product: { title: '완제품 조립', x: 1, z: 0, color: '#c388ff' },
  sales: { title: '영업', x: 0, z: -1, color: '#f5b24e' },
  delivery: { title: '출하·고객', x: 1, z: -1, color: '#f578a7' },
}

export type Area = keyof typeof areas
export type Point = { x: number; y: number; z: number }
type Doc = Flow['docs'][number]
type Cell = {
  id: string; area: Area; title: string; detail: string; search: string
  kind: 'doc' | 'supplier' | 'lot' | 'unit' | 'customer'
  status: 'issue' | 'attention' | 'record'
  dept: string; doc?: Doc
  late?: boolean
  production?: { docId: string; number: string }
  output?: boolean
}
export type Block = Cell & Point & { size: number }
type Edge = { source: string; target: string; kind: 'trace' | 'weak' | 'strong' }

export const pitch = 222
export const center = (key: Area) => ({ x: areas[key].x * pitch, y: 0, z: areas[key].z * pitch })

function department(d: Doc, last: string): Area {
  if (d.kind === 'delivery') return 'delivery'
  if (d.kind === 'maintenance_visit' || d.kind === 'customer_claim') return 'service'
  if (d.kind === 'work_standard') return 'process'
  if (d.dept === '영업') return 'sales'
  if (d.dept.includes('설계')) return 'design'
  if (d.dept.includes('품질')) return 'quality'
  if (d.stage === 'supplier') return 'supply'
  if (d.stage === 'customer') return 'sales'
  if (d.stage.startsWith('level')) return d.stage === last ? 'product' : 'assembly'
  return 'material'
}

export function place(key: Area, cells: Cell[]): Block[] {
  const origin = center(key)
  const cols = Math.ceil(Math.sqrt(cells.length))
  const rows = Math.ceil(cells.length / cols)
  const step = Math.min(76, 170 / cols)
  const size = Math.min(36, step * .52)
  return cells.map((cell, index) => {
    const row = Math.floor(index / cols)
    const n = Math.min(cols, cells.length - row * cols)
    const x = (index % cols - (n - 1) / 2) * step
    const z = (row - (rows - 1) / 2) * step
    return { ...cell, size: cell.kind === 'doc' ? size * .82 : size,
      x: origin.x + x, z: origin.z + z, y: 3 }
  })
}

export function buildSpace(flow: Flow, progress?: Progress) {
  const { suppliers, trace } = withSuppliers(flow)
  const outputIds = traceOutputIds(flow)
  const ecn = ecnImpacts(flow)
  const levels = flow.stages.filter(s => s.id.startsWith('level'))
  const last = levels[levels.length - 1]?.id
  const productionDocs = new Map<string, Doc>()
  for (const doc of flow.docs) {
    if (doc.kind === 'production') for (const number of doc.numbers) {
      if (!productionDocs.has(number)) productionDocs.set(number, doc)
    }
  }
  const cells: Cell[] = []
  const lot = trace.nodes.find(n => n.kind === 'lot' && n.label === flow.lot)
  for (const n of suppliers) {
    cells.push({ ...n, area: 'supply', title: n.label, detail: '공급사', search: n.label,
      status: 'record', dept: '구매' })
  }
  for (const n of trace.nodes) {
    const area = n.kind === 'lot' ? 'material' : n.kind === 'customer' ? 'delivery' :
      'level' + n.level === last ? 'product' : 'assembly'
    const affected = n.kind === 'unit' && ecn.has(n.label)
    const output = outputIds.has(n.id)
    const state = n.kind === 'lot' ? flow.item_code + (flow.lot_blocked ? ' · 사용 중지' : ' · 사용 가능') :
      n.kind === 'customer' ? '출하 고객' : n.shipping_status === 'restricted' ? '출하 조회 제한' : n.shipped ? '출하 · ' + n.shipped.customer :
        output ? '출하 기록 없음' : n.item_name || n.item_code || '생산'
    // 시리얼과 생산 전표의 실제 연결을 보존한다. 그룹 내 정렬 순서로 전표를 추정하지 않는다.
    const detail = affected ? 'ECN 미적용 영향 · ' + state : state
    const number = n.made_by
    const group = number && productionDocs.get(number)
    const production = group && number ? { docId: group.id, number } : undefined
    cells.push({ id: n.id, kind: n.kind, title: n.label, detail, area, production, output,
      dept: area === 'material' ? '자재' : area === 'delivery' ? '영업' : '생산',
      status: affected ? 'issue' : n.shipping_status === 'restricted' || (n.kind === 'lot' && flow.lot_blocked) ? 'attention' : 'record',
      search: [n.label, n.item_code, n.item_name, n.made_by, detail].join(' ') })
  }
  for (const doc of flow.docs) {
    const event = progress?.byDoc.get(doc.id)
    const status = doc.status === '불합격' || doc.status === '반영 실패' || doc.status === '부분 반영' || doc.status === '반영 확인 필요' ? 'issue' :
      event || doc.status === '대기' || doc.status === 'Open' ? 'attention' : 'record'
    const state = doc.status === 'Open' ? '진행 중' : doc.status === 'Closed' ? '종료' : doc.status
    cells.push({ id: doc.id, area: department(doc, last), title: doc.label, kind: 'doc', status,
      dept: doc.dept, doc, late:event?.late, detail: [doc.number, state, event?.text].filter(Boolean).join(' · '),
      search: [doc.label, doc.item_code, doc.reference, doc.number, doc.numbers.join(" "), state, event?.text, event?.route, doc.note, doc.value, doc.dept].join(' ') })
  }
  const zones = (Object.keys(areas) as Area[]).flatMap(key => {
    const items = cells.filter(c => c.area === key)
    if (!items.length) return []
    const units = items.filter(c => c.kind === 'unit').length
    const count = items.reduce((sum, c) => sum + (c.doc?.count ?? 0), 0)
    const failures = items.filter(c => c.status === 'issue').length
    const overdue = items.filter(c=>c.late).length
    const detail = overdue ? '지연 ' + overdue + '건' : failures ? '이상 ' + failures + '건' :
      units ? units + (key === 'product' && levels.length > 1 ? '대' : '개') :
      key === 'material' && flow.stock_qty != null ? '재고 ' + flow.stock_qty :
      key === 'delivery' ? items.filter(c => c.kind === 'customer').length + '곳' :
      count ? '문서 ' + count : items.length + '곳'
    return [{ key, ...areas[key], detail, failures, overdue, blocks: place(key, items) }]
  })
  const blocks = zones.flatMap(z => z.blocks)
  const byId = new Map(blocks.map(b => [b.id, b]))
  const edges: Edge[] = trace.edges.map(e => ({ ...e, kind: 'trace' }))
  // 공통 모델에서 LOT를 가리키는 앵커만 치환한다. 공간상 가까운 문서를 임의로 연결하지 않는다.
  const endpoint = (id: string) => id === 'stage:material' ? lot?.id : id
  for (const link of flow.links) {
    const source = endpoint(link.source), target = endpoint(link.target)
    if (source && target && byId.has(source) && byId.has(target)) {
      edges.push({ source, target, kind: link.strength })
    }
  }
  return { zones, blocks, byId, edges, trace, lotId: lot?.id, suppliers }
}
