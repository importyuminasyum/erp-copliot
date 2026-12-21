import type { Flow } from './FlowView'

type Doc = Flow['docs'][number]
type Link = Flow['links'][number]
export type Pair = { from: string; to: string; strength: Link['strength']; links: Link[] }
export type Department = {
  name: string
  docs: Doc[]
  count: number
  gaps: Flow['missing']
  groups: Map<string, Doc[]>
  actions: Flow['actions']
  internal: Link[]
  lotLinks: Link[]
}

// 배치는 고정하되 연결 여부와 방향은 조회한 문서로만 결정한다.
export const teams = ['구매', '자재', '품질', '설계', '생산', '영업', '서비스']
export const material = 'stage:material'

export function departmentModel(flow: Flow) {
  const docs = new Map(flow.docs.map(d => [d.id, d]))
  const departments = new Map<string, Department>()
  function ensure(name: string) {
    let team = departments.get(name)
    if (!team) {
      team = { name, docs: [], count: 0, groups: new Map(), gaps: [], internal: [], lotLinks: [],
        actions: flow.actions.filter(action => action.owner.split('·').some(owner => owner.trim() === name)) }
      departments.set(name, team)
    }
    return team
  }
  for (const name of teams) if (flow.depts.includes(name)) ensure(name)
  for (const d of docs.values()) {
    const team = ensure(d.dept)
    team.docs.push(d)
    team.count += d.count
    const group = team.groups.get(d.kind) ?? []
    group.push(d)
    team.groups.set(d.kind, group)
  }
  for (const gap of flow.missing) ensure(gap.dept).gaps.push(gap)

  const pairs = new Map<string, Pair>()
  const seen = new Set<string>()
  for (const link of flow.links) {
    const { source, target, strength } = link
    const identity = JSON.stringify([source, target, strength, link.via])
    if (seen.has(identity) || source === target) continue
    seen.add(identity)
    const a = docs.get(source), b = docs.get(target)
    // LOT는 문서 소유 부서가 아니므로 부서 간 인계로 집계하지 않는다.
    if (source === material && b) ensure(b.dept).lotLinks.push(link)
    if (target === material && a) ensure(a.dept).lotLinks.push(link)
    if (!a || !b) continue
    if (a.dept === b.dept) {
      ensure(a.dept).internal.push(link)
      continue
    }
    const key = JSON.stringify([a.dept, b.dept, strength])
    const pair = pairs.get(key) ?? { from: a.dept, to: b.dept, strength, links: [] as Link[] }
    pair.links.push(link)
    pairs.set(key, pair)
  }
  const order = ['구매', '자재', '설계', '생산기술', '생산', '영업', '서비스', '품질']
  const routes = [...pairs.values()].sort((a, b) =>
    Number(a.strength === 'weak') - Number(b.strength === 'weak') || order.indexOf(a.from) - order.indexOf(b.from))
  return { docs, departments, routes }
}

export type DepartmentModel = ReturnType<typeof departmentModel>
