/**
 * 시연 재생 모드: 녹화한 실제 실행 결과(mock/demo_replay.json)를 같은 화면 흐름으로 다시 보여 준다.
 * ERPNext·백엔드·LLM이 시연 중 멈춰도 발표를 이어 가기 위한 것. ERP는 바뀌지 않는다.
 * 녹화: python scripts/record_demo.py
 */
import type { AgentStatus, AuditLog, ChangeRequest, EvalResult, Impact, Run } from './types'
import type { Inspection } from './api'
import demo from './mock/demo_replay.json'

type Rec = {
  sample: string
  frames: { t: number; run: Run }[]
  change_request: ChangeRequest | null
  approved: { change_request: ChangeRequest; run: Run } | null
}
const D = demo as unknown as {
  recorded_at: string; status: AgentStatus; samples: string[]; runs: Rec[]
  impact_before: Impact; impact_after: Impact; audit_logs: AuditLog[]
  eval_results: EvalResult[]; eval_history: unknown[]; quality?: Inspection[]
}

export const replayOnly = import.meta.env.MODE === 'replay'
const KEY = 'replay'
export const replayOn = (): boolean => {
  if (replayOnly) return true
  try { const v = localStorage.getItem(KEY); if (v !== null) return v === 'on' } catch { /* 무시 */ }
  return import.meta.env.VITE_REPLAY === 'on'
}
export const setReplay = (on: boolean) => {
  try { localStorage.setItem(KEY, on ? 'on' : 'off') } catch { /* 무시 */ }
  window.location.reload()
}
export const recordedAt = D.recorded_at

const STEP_MS = 900  // 단계가 하나씩 보이는 간격 (발표 속도)
const started: Record<string, { at: number; rec: Rec }> = {}
const decided: Record<number, ChangeRequest> = {}
const finished = new Set<number>()  // 끝까지 본 실행의 변경 요청 id
const wait = (ms: number) => new Promise((ok) => setTimeout(ok, ms))

export const status = async (): Promise<AgentStatus> => D.status
export const samples = async () => D.samples

export async function run(input: { file?: File; sample?: string }): Promise<Run> {
  const name = input.sample ?? input.file?.name ?? ''
  const rec = D.runs.find((r) => r.sample === name)
  if (!rec) throw new Error(`시연 재생 모드에서는 녹화된 예시 문서만 볼 수 있어요: ${D.samples.join(', ')}`)
  const id = `replay-${Date.now().toString(36)}`
  started[id] = { at: Date.now(), rec }
  return get(id)
}

/** 걸린 시간만큼 단계를 하나씩 보여 준다. 값·판정·영향은 해당 단계가 보일 때 나타난다. */
export async function get(id: string): Promise<Run> {
  const s = started[id]
  if (!s) throw new Error('실행 기록이 없어요')
  const crId = s.rec.change_request?.id
  if (crId && decided[crId]) {
    const after = decided[crId].status === '승인·반영' ? s.rec.approved!.run : rejectedRun(s.rec)
    return { ...after, run_id: id }
  }
  const full = s.rec.frames[s.rec.frames.length - 1].run
  const n = Math.min(full.steps.length, Math.floor((Date.now() - s.at) / STEP_MS))
  const steps = full.steps.slice(0, n)
  const has = (name: string) => steps.some((x) => x.name === name)
  const done = n >= full.steps.length
  if (done && crId) finished.add(crId)
  return {
    run_id: id, file_name: full.file_name, engine: full.engine, steps,
    extraction: has('값 추출') ? full.extraction : undefined,
    judgment: has('판정 (코드)') ? full.judgment : undefined,
    erp: has('ERP 조회·영향 분석') ? full.erp : undefined,
    impact: has('ERP 조회·영향 분석') ? full.impact : undefined,
    change_request_id: has('변경 요청') ? full.change_request_id : undefined,
    outcome: done ? full.outcome : undefined,
    waiting_for_approval: done && full.waiting_for_approval,
    status: done ? 'done' : 'running', error: null,
  }
}

function rejectedRun(rec: Rec): Run {
  const full = rec.frames[rec.frames.length - 1].run
  const cr = decided[rec.change_request!.id]
  return {
    ...full, waiting_for_approval: false,
    steps: [...full.steps, { name: '결정', status: '거절', detail: `${cr.decided_by} · ${cr.decision_reason ?? ''} — ERP는 바꾸지 않았어요`, at: cr.decided_at ?? '' }],
  }
}

export async function changeRequests(): Promise<ChangeRequest[]> {
  return D.runs.flatMap((r) => (r.change_request && finished.has(r.change_request.id) ? [decided[r.change_request.id] ?? r.change_request] : []))
}

export async function decide(id: number, approve: boolean, by: string, reason: string): Promise<ChangeRequest> {
  const rec = D.runs.find((r) => r.change_request?.id === id)
  if (!rec?.change_request || !rec.approved) throw new Error('변경 요청이 없어요')
  await wait(600)
  const now = new Date().toISOString()
  decided[id] = approve
    ? { ...rec.approved.change_request, decided_by: by || rec.approved.change_request.decided_by, decision_reason: reason || rec.approved.change_request.decision_reason, decided_at: now }
    : { ...rec.change_request, status: '거절', decided_by: by || '담당자', decision_reason: reason, decided_at: now, erp_result: null }
  return decided[id]
}

const approvedAny = () => Object.values(decided).some((c) => c.status === '승인·반영')
export const impact = (batch: string): Impact | null =>
  batch === D.impact_before.batch_no ? (approvedAny() ? D.impact_after : D.impact_before) : null

export async function audit(): Promise<AuditLog[]> {
  return D.audit_logs.flatMap((a): AuditLog[] => {
    const cr = (a.detail as { change_request_id?: number }).change_request_id
    if (cr === undefined || !finished.has(cr)) return []
    if (a.action === '변경 요청 생성') return [a]
    const decision = decided[cr]
    if (!decision) return []
    const at = decision.decided_at ?? a.at
    if (a.action === '변경 요청 승인') {
      const actor = decision.decided_by || a.actor
      if (decision.status === '거절') return [{ ...a, actor, at, action: '변경 요청 거절',
        detail: { change_request_id: cr, reason: decision.decision_reason } }]
      return [{ ...a, actor, at }]
    }
    return decision.status === '승인·반영' ? [{ ...a, at }] : []
  })
}

export const evalResults = async () => D.eval_results
export const evalHistory = async () => D.eval_history
export const documentUrl = (fileName: string, page: number) => `${import.meta.env.BASE_URL}demo/${encodeURIComponent(fileName)}#page=${page}`
export const blockedLots = async () =>
  approvedAny() ? [{ batch_no: D.impact_after.batch_no, item_code: D.impact_after.item_code, qty: null, changed_at: null }] : []
/** 품질 이력: 승인하면 R-2411-07 이 '입고 후 사용 중지'로 바뀐다 */
export const quality = async (): Promise<Inspection[]> =>
  (D.quality ?? []).map((q) => (q.lot === D.impact_before.batch_no ? { ...q, blocked_after_receipt: approvedAny() } : q))
