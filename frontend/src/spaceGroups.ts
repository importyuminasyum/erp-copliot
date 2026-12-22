import { impactStages, impactSequence } from './spaceImpact.ts'
import type { Area, Block, buildSpace } from './spaceModel'

export type Model = ReturnType<typeof buildSpace>
type Relation = { source: Area; target: Area; strong: number; weak: number; trace: number }
export type Entry = { block: Block; number: string; title: string; text: string }

// 문서 묶음마다 원본 번호를 펼치고, 서로 다른 방향과 강도의 연결을 분리한다.
export function summarizeSpace(model: Model) {
  const grouped = new Map<string, Relation>()
  const entries: Entry[] = []
  const areas = model.zones.map(zone => {
    let docs = 0, issues = 0, pending = 0
    const departments = new Set<string>()
    for (const block of zone.blocks) {
      departments.add(block.dept)
      const numbers = block.doc?.numbers.length ? [...new Set(block.doc.numbers)] : [block.doc?.number ?? '']
      if (block.doc) docs += numbers.length
      if (block.status === 'issue') issues += numbers.length
      if (block.status === 'attention') pending += numbers.length
      for (const number of numbers) {
        const title = number || block.title
        const text = [title, block.title, block.dept, block.doc?.item_code, block.doc?.reference, block.doc?.status,
          block.doc ? block.doc.note : block.search, block.detail].join(' ').toLowerCase()
        entries.push({ block, number, title, text })
      }
    }
    return { ...zone, docs, issues, pending, departments: [...departments] }
  })
  for (const edge of model.edges) {
    const source = model.byId.get(edge.source)?.area, target = model.byId.get(edge.target)?.area
    if (!source || !target) continue
    const key = source + ':' + target
    const link = grouped.get(key) ?? { source, target, strong:0, weak:0, trace:0 }
    link[edge.kind]++
    grouped.set(key,link)
  }
  const rank = { issue:0, attention:1, record:2 }
  entries.sort((a,b) => rank[a.block.status] - rank[b.block.status])
  return { areas, entries, links: [...grouped.values()] }
}

export function entryPage(entries: Entry[], area: Area | undefined, dept: string, query: string, alerts: boolean, page: number) {
  const term = query.toLowerCase().trim()
  const matches = entries.filter(r => (!area || r.block.area === area) && (!dept || r.block.dept === dept)
    && (!term || r.text.includes(term)) && (!alerts || r.block.status !== 'record'))
  const count = matches.length
  const pages = Math.max(1, Math.ceil(count / 8))
  const current = Math.max(0, Math.min(page, pages - 1))
  return { count, current, pages, rows: matches.slice(current * 8, current * 8 + 8) }
}

// 개별 화면에서 도달할 수 있는 전표와 시리얼의 경로만 묶어서 표시한다.
export function groupImpact(model: Model, failure: string | undefined, pinned: string | null) {
  const plan = failure ? impactStages(model, failure) : null
  const steps = impactSequence(plan, pinned)
  const wires = new Set(steps.flatMap(step => step.wires))
  const paths = new Set<string>()
  const shipped = new Set<string>()
  const areas = new Set<Area>()
  for (const step of steps) {
    for (const id of step.ids) areas.add(model.byId.get(id)!.area)
  }
  for (const edge of plan?.edges ?? []) {
    if (!wires.has(edge.source+'>'+edge.target)) continue
    if (model.byId.get(edge.target)?.kind === 'customer') shipped.add(edge.source)
    paths.add(model.byId.get(edge.source)!.area+':'+model.byId.get(edge.target)!.area)
  }
  return { steps, paths, areas, shipped: shipped.size }
}
