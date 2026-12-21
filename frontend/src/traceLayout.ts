import type { Flow } from './FlowView'
import type { Impact } from './types'

export type Trace = Pick<Impact, 'nodes' | 'edges'>

export function traceLayout(g: Trace, selected: string | null) {
  const parents = new Map<string, string[]>()
  const children = new Map<string, string[]>()
  for (const e of g.edges) {
    if (!parents.has(e.target)) parents.set(e.target, [])
    if (!children.has(e.source)) children.set(e.source, [])
    parents.get(e.target)!.push(e.source)
    children.get(e.source)!.push(e.target)
  }
  // 선택한 품목의 상위 경로와 하위 경로를 따로 추적해 다른 조립 분기를 제외한다.
  const related = new Set<string>()
  if (selected) {
    for (const links of [parents, children]) {
      const seen = new Set([selected])
      for (const id of seen) {
        related.add(id)
        for (const neighbor of links.get(id) ?? []) seen.add(neighbor)
      }
    }
  }
  const byLevel = new Map<number, Trace['nodes']>()
  for (const node of g.nodes) {
    if (!byLevel.has(node.level)) byLevel.set(node.level, [])
    byLevel.get(node.level)!.push(node)
  }
  const tallest = Math.max(1, ...[...byLevel.values()].map((l) => l.length))
  // 같은 제품에 들어간 모듈의 중앙에 제품을 두고, 출하처도 해당 제품과 같은 높이에 맞춘다.
  const rows = new Map<string, number>()
  for (const [level, list] of [...byLevel].sort(([a], [b]) => a - b)) {
    const slots = list.map((n, i) => {
      const upstream = (parents.get(n.id) ?? []).flatMap(id => rows.has(id) ? [rows.get(id)!] : [])
      const target = level > 1 && upstream.length
        ? upstream.reduce((sum, row) => sum + row, 0) / upstream.length
        : (tallest - list.length) / 2 + i
      return { n, target }
    }).sort((a, b) => a.target - b.target)
    let previous = -1
    slots.forEach(({ n, target }, i) => {
      const row = Math.min(tallest - list.length + i, Math.max(previous + 1, target))
      rows.set(n.id, row)
      previous = row
    })
  }
  const shippedPath = new Set(g.nodes.filter(n => n.shipped || n.kind === 'customer').map(n => n.id))
  for (const id of shippedPath) {
    for (const parent of parents.get(id) ?? []) shippedPath.add(parent)
  }
  return { rows, tallest, related, shippedPath, byLevel }
}

// 입고 기록의 공급사마다 현재 LOT에 연결한다. 같은 LOT 안의 개별 제품 출처는 구분하지 않는다.
export function withSuppliers(flow: Flow) {
  const { nodes, edges } = flow.trace ?? { nodes: [], edges: [] }
  const lot = nodes.find(n => n.kind === 'lot' && n.label === flow.lot)
  const names = flow.stages.find(s => s.id === 'supplier')?.items ?? []
  const suppliers = names.map(label => ({ kind: 'supplier' as const, id: 'supplier:' + label, label }))
  const incoming = lot ? suppliers.map(s => ({ source: s.id, target: lot.id })) : []
  return { suppliers, trace: { nodes, edges: [...incoming, ...edges] } }
}

// 생산 시작 당시의 실제 미적용 근거가 있는 하위 제품만 표시한다.
export function ecnImpacts(flow: Flow) {
  type Proof = NonNullable<NonNullable<Flow['engineering']>[number]['proofs']>[number]
  const affected = new Map<string, { item: string; proof: Proof }[]>()
  for (const row of flow.engineering ?? []) {
    for (const proof of row.proofs ?? []) {
      if (proof.status !== '미적용' || !proof.expected || !proof.applied) continue
      for (const product of proof.products) {
        const entries = affected.get(product.serial) ?? []
        entries.push({ item: row.item, proof })
        affected.set(product.serial, entries)
      }
    }
  }
  return affected
}
