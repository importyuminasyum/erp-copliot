import type { ProgressData } from './progressModel'
import type { Flow } from './FlowView'

export const tasks = {
  설계: { start: '품번', title: '도면과 설계 변경', question: '이 품번의 ECN 배포 근거와 적용 여부를 알려줘' },
  생산: { start: '작업 지시', title: '계획 대비 생산 실적', question: '목표 수량과 실제 생산 실적을 비교해 줘' },
  구매: { start: '발주서', title: '입고 수량과 발주 잔량', question: '이 발주서의 입고 수량과 잔량을 알려줘' },
  품질: { start: '검사 기록', title: '검사 판정과 자재 상태', question: '검사 판정과 주의할 항목을 알려줘' },
  영업: { start: '출하 전표', title: '수주와 고객별 출하', question: '어떤 제품이 어느 고객에게 출하됐어?' },
}
export type Team = keyof typeof tasks
export const caseTeams = Object.keys(tasks) as Team[]
export function caseTeam(value: string | null): Team | undefined {
  return caseTeams.find(t => t === value)
}
export type WorkRef = { team: Team; number: string }
export type WorkStep = {
  kind: string; label: string; number: string | null; state: 'confirmed' | 'attention' | 'unknown' | 'limited'
  facts: string[]; via: string; action: string; original?: boolean; approval_pending?: boolean
}
export type WorkFlow = WorkRef & { steps: WorkStep[]; progress?: ProgressData }
export type DocumentPage = { numbers: string[]; limited: boolean; more: boolean; page_size: number }
export const caseStates = { confirmed: '확인', attention: '검토 필요', limited: '조회 제한', unknown: '미확인' }
export function caseLink(team: Team, number?: string, page = 'flow', marked?: number[]) {
  const params = new URLSearchParams({task:team})
  if (number) params.set('record', number)
  if (marked?.length) params.set('focus', marked.join(','))
  return '#/' + page + '?' + params
}
export function caseFromDoc(d: Flow['docs'][number], selected?: string) {
  const byKind: Partial<Record<string, Team>> = {
    purchase_order:'구매', delivery:'영업', work_order:'생산', incoming_inspection:'품질',
    drawing:'설계', design_change:'설계', engineering_request:'설계',
  }
  const team = byKind[d.kind]
  if (!team) return
  const number = team === '설계' ? d.item_code : (selected && d.numbers.includes(selected) ? selected : d.count === 1 ? d.numbers[0] : undefined)
  return { team, number }
}
