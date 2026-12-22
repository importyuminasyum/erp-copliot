import type { Flow } from './FlowView'

export type Assignment = {
  kind: string; number: string; handoff: boolean; from_team?: string | null
  to_team?: string | null; due?: string | null
}
export type ProgressData = {
  today: string; scope: 'personal' | 'documents' | 'example'; approval_days?: number | null
  tasks: Assignment[]; limited?: boolean; error?: boolean
}

type Doc = Flow['docs'][number]
export type ProgressEvent = {
  id: string; stage: string; dept: string; number: string; label: string; route: string
  itemTask?: boolean; type: '승인' | '인계' | '배정' | '처리' | '반영'
  text: string; due?: string; days?: number; elapsed?: number; late: boolean; why: string
}

const DAY = 86400000
function day(date?: string | null) {
  if (!date || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return
  const ms = Date.parse(date + 'T00:00:00Z')
  if (Number.isFinite(ms) && new Date(ms).toISOString().slice(0,10) === date) return ms
}

// 날짜는 서버가 정한 업무일로 비교한다. 자정·DST와 브라우저 시간대의 영향을 받지 않는다.
export function timing(today?: string, deadline?: string | null, start?: string | null, allowance?: number | null) {
  const now = day(today), first = day(start)
  const elapsed = now !== undefined && first !== undefined && first <= now ? (now-first)/DAY : undefined
  const end = allowance != null && Number.isInteger(allowance) && allowance >= 0 && allowance <= 3650 && first !== undefined
    ? first + allowance*DAY : day(deadline)
  const due = end === undefined ? undefined : new Date(end).toISOString().slice(0,10)
  const days = now !== undefined && end !== undefined ? (now-end)/DAY : undefined
  return {due, days, elapsed, late:days !== undefined && days > 0}
}

export function assignmentStatus(data: ProgressData, task: Assignment) {
  const type = task.handoff ? '인계' : '배정'
  const time = timing(data.today, task.due)
  const recipient = task.to_team || '내 업무'
  const route = task.handoff ? (task.from_team || '다른 담당자') + ' → ' + recipient : recipient
  const text = time.late ? type + ' ' + time.days + '일 지연' : type + (time.days === 0 ? ' 오늘까지' : ' 미처리')
  const why = (data.scope === 'example' ? '가상 배정' : 'ERP 미완료 배정') + ' · ' + (time.due ? '기한 ' + time.due : '기한 미확인')
  return {...time, route, type, text, why} as const
}

function statusEvent(d: Doc, data?: ProgressData): ProgressEvent | undefined {
  const base = {id:d.id, stage:d.stage, dept:d.dept, number:d.number, label:d.label, route:d.dept, late:false}
  if (d.kind === 'change_request' && d.status === '대기') {
    const time = timing(data?.today, null, d.date, data?.approval_days)
    const wait = time.elapsed ? ' ' + time.elapsed + '일' : ''
    return {...base, ...time, type:'승인',
      text:time.late ? '승인 ' + time.days + '일 지연' : time.days === 0 ? '승인 오늘까지' : '승인 대기' + wait,
      why:(day(d.date) !== undefined ? '요청 ' + d.date : '요청일 미확인') + ' · ' + (time.due ? '승인 기한 ' + time.due : '기한 미확인')}
  }
  if (d.kind === 'change_request' && ['부분 반영','반영 확인 필요','반영 실패'].includes(d.status ?? '')) {
    return {...base,type:'반영',text:'반영 확인',why:'변경 요청 · ' + d.status}
  }
  if (d.status === 'Open' || d.status === 'In Progress') {
    return {...base, type:'처리', text:'처리 중', why:'ERP 진행 상태 · ' + d.status + (d.date ? ' · 문서일 ' + d.date : '')}
  }
}

function order(e: ProgressEvent) {
  if (e.late) return 0
  if (e.days === 0) return 1
  return {반영:2,승인:3,인계:4,배정:5,처리:6}[e.type]
}
function compare(a: ProgressEvent, b: ProgressEvent) {
  return order(a) - order(b) || (a.due ?? '9999').localeCompare(b.due ?? '9999') ||
    (b.elapsed ?? 0) - (a.elapsed ?? 0)
}

const milestones: Record<string,string> = {
  customer_claim:'클레임 접수', maintenance_visit:'점검 기록', delivery:'출하 기록',
  production:'생산 실적', work_order:'작업 지시', receipt:'입고 기록', incoming_inspection:'입고 검사',
  material_request:'구매 요청', purchase_order:'발주서', design_change:'설계 변경', sales_order:'수주 기록',
}
export function progressModel(flow: Flow) {
  const data = flow.progress
  const events: ProgressEvent[] = []
  const docs = new Map<string,Doc>()
  const linked = new Map<string,Doc>()
  const depts = new Map<string,Doc[]>()
  const key = (kind:string, number:string) => JSON.stringify([kind, number])
  for (const d of flow.docs) {
    linked.set(d.id,d)
    const group = depts.get(d.dept) ?? []
    group.push(d)
    depts.set(d.dept, group)
    for (const n of d.numbers) docs.set(key(d.kind,n), d)
    if (d.item_code && ['drawing','design_change'].includes(d.kind)) {
      const k = key('item',d.item_code)
      if (!docs.has(k) || d.kind === 'drawing') docs.set(k,d)
    }
    const status = statusEvent(d,data)
    if (status) events.push(status)
  }
  if (data) for (const task of data.tasks) {
    const d = docs.get(key(task.kind,task.number))
    if (!d) continue
    const dept = task.to_team || '내 업무'
    if (!depts.has(dept)) depts.set(dept,[])
    events.push({id:d.id,stage:d.stage,dept,number:task.number,itemTask:task.kind==='item',label:task.kind === 'item' ? '품번' : d.label,
      ...assignmentStatus(data,task)})
  }
  events.sort(compare)
  const byDoc = new Map<string,ProgressEvent>(), byStage = new Map<string,ProgressEvent>()
  for (const e of events) {
    if (!byDoc.has(e.id)) byDoc.set(e.id,e)
    if (!byStage.has(e.stage)) byStage.set(e.stage,e)
  }
  // 부서 배치는 탐색용이다. 참조 방향, 문서일, 출하를 부서 간 인계나 전 과정 완료로 해석하지 않는다.
  const priority = ['구매','자재','품질','설계','생산기술','생산','영업','서비스']
  const groups = [...depts].sort(([a],[b]) => priority.indexOf(a)-priority.indexOf(b)).map(([dept, list]) => {
    const items = events.filter(e => e.dept === dept)
    const status = items[0]
    const doc = status ? linked.get(status.id)! :
      list.find(d=>d.kind === 'delivery' || d.kind === 'production') ?? list.find(d=>milestones[d.kind]) ?? list[0]
    const label = status?.text || (doc.status === 'Closed' ? '종료 기록' : milestones[doc.kind] || doc.label)
    return {dept,doc,label,status,items}
  })
  return {events, groups, byDoc, byStage, late:events.filter(e=>e.late), pending:events.filter(e=>e.type==='승인')}
}
export type Progress = ReturnType<typeof progressModel>

// 현재 화면에 보이는 원본 간의 연결 한 줄만 제시한다. 품번 일치와 추정선은 진행 증거가 아니다.
// 분기에서 한 경로에 없는 문서를 끼워 넣지 않도록 부모를 보존하며, 순환 참조도 한 번만 방문한다.
export function documentTrail(flow:Flow, selected?:string) {
  const docs = new Map(flow.docs.map(d=>[d.id,d]))
  const next = new Map<string,string[]>()
  const before = new Map<string,string[]>()
  function append(map: Map<string,string[]>, key:string, value:string) {
    const values = map.get(key) ?? []
    values.push(value)
    map.set(key,values)
  }
  for (const link of flow.links) {
    if (link.strength !== 'strong' || !['link','lot','serial'].includes(link.via) ||
        !docs.has(link.source) || !docs.has(link.target)) continue
    append(next,link.source,link.target)
    append(before,link.target,link.source)
  }
  const start = selected || ['material_request','purchase_order','receipt','work_order','production','sales_order','delivery']
    .map(kind=>flow.docs.find(d=>d.kind===kind && next.has(d.id))?.id).find(Boolean)
  if (!start || !docs.has(start)) return []
  function path(from:string, edges:Map<string,string[]>, excluded:string[]) {
    const visited = new Set([...excluded,from])
    const queue = [from], parent = new Map<string,string>()
    for (const id of queue) for (const target of edges.get(id) ?? []) {
      if (visited.has(target)) continue
      parent.set(target,id)
      visited.add(target)
      queue.push(target)
    }
    const result:string[] = []
    let cursor = queue[queue.length-1]
    while (cursor !== from) {
      result.push(cursor)
      cursor = parent.get(cursor)!
    }
    return result.reverse()
  }
  const forward = path(start,next,[])
  const ids = [...path(start,before,forward).reverse(), start, ...forward]
  return ids.map(id=>docs.get(id)!)
}
