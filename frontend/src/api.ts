import type { AgentStatus, AuditLog, BomNode, ChangeRequest, EvalResult, Impact, Run, Source } from './types'
import mockImpact from './mock/impact_R-2411-07.json'
import mockBom from './mock/bom_RA-6.json'
import mockFlow from './mock/flow_R-2411-07.json'
import mockFlowFull from './mock/flow_R-2412-03.json'
import * as R from './replay'

export const INTERNAL = import.meta.env.MODE === 'internal'
const API = import.meta.env.VITE_API_URL ?? (INTERNAL ? '/api' : 'http://localhost:8001')
const SESSION_KEY = INTERNAL ? 'erp-internal-session' : 'erp-copilot-session'
export const COMPANY = import.meta.env.VITE_COMPANY_NAME || (INTERNAL ? '사내 업무' : 'ETA 로보틱스(가상)')
export const DEFAULT_LOT = import.meta.env.VITE_DEFAULT_LOT || (INTERNAL ? '' : 'R-2411-07')
export const DEFAULT_ITEM = import.meta.env.VITE_DEFAULT_ITEM || (INTERNAL ? '' : 'RA-6')

export async function apiFetch(url: string, init: RequestInit = {}) {
  if (R.replayOnly) throw new Error('저장본에서는 서버에 연결하지 않습니다.')
  const headers = new Headers(init.headers)
  const token = session?.token
  if (INTERNAL) headers.set('X-Copilot-Environment', 'production')
  if (INTERNAL && token) headers.set('Authorization', 'Bearer ' + token)
  const response = await fetch(url, { ...init, headers })
  if (INTERNAL && token && token === session?.token && response.status === 401) {
    saveSession(null)
    window.location.replace(location.pathname)
    window.location.reload()
  }
  return response
}

/** 백엔드(ERPNext 실시간)를 먼저 읽고, 안 되면 예시 데이터로 보여 준다. */
async function load<T>(path: string, mock: T | null): Promise<{ data: T; source: Source }> {
  try {
    const r = await apiFetch(`${API}${path}`, { signal: AbortSignal.timeout(5000) })
    if (!r.ok) throw new Error(String(r.status))
    return { data: (await r.json()) as T, source: 'live' }
  } catch (e) {
    if (INTERNAL || !mock) throw e
    return { data: mock, source: 'mock' }
  }
}

export const REPLAY = !INTERNAL && R.replayOn()

export const getImpact = (batch: string) => {
  const rep = REPLAY ? R.impact(batch) : null
  if (rep) return Promise.resolve({ data: rep, source: 'replay' as Source })
  if (REPLAY) return Promise.reject(new Error('시연 재생에 해당 LOT의 영향 기록이 없습니다.'))
  return load<Impact>(`/batches/${encodeURIComponent(batch)}/impact`, batch === 'R-2411-07' ? (mockImpact as Impact) : null)
}

export const getBom = (item: string) =>
  REPLAY && item === 'RA-6' ? Promise.resolve({data: mockBom as BomNode, source: 'mock' as Source}) : load<BomNode>(`/boms/${encodeURIComponent(item)}`, item === 'RA-6' ? (mockBom as BomNode) : null)

/** 업무 흐름 (서류 연결 지도). 타입은 FlowView.tsx에 있음 */
export const getFlow = async <T,>(batch: string) => {
  const mock = batch === 'R-2411-07' ? (mockFlow as unknown as T) : batch === 'R-2412-03' ? (mockFlowFull as unknown as T) : null
  if (REPLAY) {
    if (!mock) throw new Error('재생 모드에서는 두 비교용 LOT만 조회할 수 있어요.')
    const impact = R.impact(batch)
    if (!impact) return { data: mock, source: 'replay' as const }
    // 재생 중에는 녹화 시점의 대기 요청 대신 이 탭에서 실행한 요청만 표시한다.
    const requests = await R.changeRequests()
    const data = structuredClone(mockFlow)
    data.lot_blocked = impact.batch_disabled
    data.docs = data.docs.filter(d => {
      if (d.kind !== 'change_request') return true
      const cr = requests.find(r => '#' + r.id === d.number)
      if (!cr) return false
      d.status = cr.status
      return true
    })
    const ids = new Set(data.docs.map(d => d.id))
    data.links = data.links.filter(l => !l.target.startsWith('change_request:') || ids.has(l.target))
    data.summary.docs = data.docs.reduce((sum,d) => sum + d.count, 0)
    data.summary.strong = data.links.filter(l => l.strength === 'strong').length
    if (!requests.some(r => r.status !== '거절')) data.actions = []
    return { data: data as unknown as T, source: 'replay' as const }
  }
  return load<T>(`/batches/${encodeURIComponent(batch)}/flow`, mock)
}
export const apiUrl = (path: string) => `${API}${path}`

// ---------------- AI 에이전트 (백엔드 필수, 예시 데이터 없음) ----------------

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await apiFetch(`${API}${path}`, init)
  const body = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(body.detail ?? `오류 ${r.status}`)
  return body as T
}

export const agentStatus = () => (REPLAY ? R.status() : call<AgentStatus>('/agent/status'))
export const agentSamples = () => (REPLAY ? R.samples() : call<string[]>('/agent/samples'))
export const runAgent = (input: { file?: File; sample?: string }) => {
  if (REPLAY) return R.run(input)
  const form = new FormData()
  if (input.file) form.append('file', input.file)
  if (input.sample) form.append('sample', input.sample)
  return call<Run>('/agent/runs', { method: 'POST', body: form })
}
export const getRun = (id: string) => (REPLAY ? R.get(id) : call<Run>(`/agent/runs/${id}`))
export const documentUrl = (id: string, page = 1, fileName = '') =>
  REPLAY ? R.documentUrl(fileName, page) : `${API}/agent/runs/${id}/document#page=${page}`
export const listChangeRequests = () => (REPLAY ? R.changeRequests() : call<ChangeRequest[]>('/change-requests'))
// ---- 승인자 로그인 (백엔드 AUTH_MODE=erpnext 일 때만) ----
export type AuthUser = { usr: string; name: string; roles: string[]; can_approve: boolean; can_audit?: boolean; teams?: string[] }
let session: { token: string; user: AuthUser } | null = (() => {
  try { return JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? 'null') } catch { return null }
})()
const saveSession = (v: typeof session) => {
  session = v
  try { if (v) sessionStorage.setItem(SESSION_KEY, JSON.stringify(v)); else sessionStorage.removeItem(SESSION_KEY) } catch { /* 저장 안 돼도 무방 */ }
}
export const authMode = () => REPLAY ? Promise.resolve({ mode: 'off' as const, roles: [] as string[] }) : call<{ mode: 'off' | 'erpnext'; roles: string[] }>('/auth/mode')
export const currentUser = () => session?.user ?? null
export const login = async (usr: string, pwd: string) => {
  const r = await call<{ token: string; user: AuthUser }>('/auth/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ usr, pwd }),
  })
  saveSession(r)
  return r.user
}
export async function restore() {
  const config = await call<{ environment: string; mode: string }>('/auth/mode', { signal: AbortSignal.timeout(5000) })
  if (config.environment !== 'production' || config.mode !== 'erpnext') throw new Error('사내 운영 API 설정을 확인하세요.')
  if (!session) return false
  const user = await call<AuthUser>('/auth/me')
  saveSession({ ...session, user })
  return true
}
export function logout() {
  if (INTERNAL) {
    void call('/auth/logout', { method: 'POST', keepalive: true }).catch(() => {})
    window.history.replaceState(null, '', location.pathname)
  }
  saveSession(null)
  if (INTERNAL) window.location.reload()
}
export type Recent = { run_id: string; file: string; created_at: string; expires_at: string; deleted: boolean }
export const recent = () => call<Recent[]>('/agent/recent')
export const deletePdf = (id: string) => call('/agent/runs/' + id + '/document', { method: 'DELETE' })

export const decide = (id: number, approve: boolean, by: string, reason: string, recover = false, reviewVersion = 0) =>
  REPLAY ? R.decide(id, approve, by, reason) : call<ChangeRequest>(`/change-requests/${id}/${recover ? 'recover' : approve ? 'approve' : 'reject'}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(session ? { Authorization: `Bearer ${session.token}` } : {}) },
    body: JSON.stringify({ by, reason, review_version: reviewVersion }),
  }).catch((e: Error) => {
    if (/로그인/.test(e.message)) saveSession(null)  // 만료·서버 재시작 → 다시 로그인
    throw e
  })
export const auditLogs = () => (REPLAY ? R.audit() : call<AuditLog[]>('/audit-logs'))

/** 서버 시각(UTC) → 한국 시각 'YYYY-MM-DD HH:mm' */
export const fmtTime = (iso: string | null | undefined) => {
  if (!iso) return ''
  const d = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}
export type Validation = {
  method: string; at: string; median: number
  groups: { title: string; total: number; rules: number; llm: number; rules_danger: number; llm_danger: number; seconds: number; conflicts: number; aligned?: number; initial?: number }[]
  issues: { case: string; method: string; note: string; expected: string; verdict: string; conflicts: string[]; incorrect: string[] }[]
}
export const evalValidation = () => REPLAY ? Promise.resolve(null) : call<Validation | null>('/eval/validation')
export const evalResults = () => (REPLAY ? R.evalResults() : call<EvalResult[]>('/eval/results'))
export type EvalHistory = { when: string; change: string; main: string; holdout: string; holdout2: string; hard?: string; dangerous: number; note: string }
export const evalHistory = () => (REPLAY ? (R.evalHistory() as Promise<EvalHistory[]>) : call<EvalHistory[]>('/eval/history'))

export type BlockedLot = { batch_no: string; item_code: string; qty?: number | null; changed_at?: string | null }
export type Lot = BlockedLot & { disabled: boolean }
export const LOT_LIMIT = 100
export const blockedLots = () => REPLAY ? R.blockedLots() :
  call<BlockedLot[]>('/batches?disabled=true&limit=' + (LOT_LIMIT + 1), { signal: AbortSignal.timeout(8000) })

export async function lotDetails(batch: string, signal: AbortSignal): Promise<Lot> {
  if (REPLAY) {
    const recording = R.impact(batch)
    if (!recording) throw new Error('시연 기록 없음')
    return { batch_no: batch, item_code: recording.item_code, disabled: recording.batch_disabled }
  }
  return call<Lot>('/batches/' + encodeURIComponent(batch), { signal })
}

export async function lotDirectory(signal: AbortSignal) {
  if (REPLAY) return { items: [await lotDetails(mockImpact.batch_no, signal)], limited: false }
  const groups = await Promise.all([false, true].map(async disabled => {
    const rows = await call<BlockedLot[]>('/batches?disabled=' + disabled + '&limit=' + (LOT_LIMIT + 1), { signal })
    return rows.map(row => ({ ...row, disabled }))
  }))
  return {
    items: groups.flatMap(group => group.slice(0, LOT_LIMIT)),
    limited: groups.some(group => group.length > LOT_LIMIT),
  }
}

export type Inspection = {
  inspection: string; date: string | null; supplier: string | null; item_code: string; lot: string | null
  spec: string | null; value: number | null; limit: number | null; result: string; received: boolean
  receipt: string | null; blocked_after_receipt: boolean
}
export const qualityInspections = () => (REPLAY ? R.quality() : call<Inspection[]>('/quality/inspections'))

export type ChatMode = 'auto' | 'erp' | 'guide' | 'general'
export type ChatEvent = {
  brief?: { missing: {kind:string; label:string; dept:string; why:string}[]; limited:string[]; tasks:string[] }
  check?: string
  text?: string; router?: string; source?: string; lot?: string | null; node?: string | null
  engineering?: boolean
  references?: {id:string; number:string}[]
  answer_nodes?: string[]
  flow_scope?: 'serial'|'supplier'|'unshipped'|'shipped'|'stock'|'inspection'
  flow_doc?:string
  purchase?: {name:string; kind:PurchaseKind}
  trace?: { paths: OriginPath[]; summary: string }
  guide?: { title: string; manual: string; references: { name: string; url: string }[] }
  page?: 'home' | 'scan' | 'chat' | 'compare' | 'agent' | 'impact' | 'flow' | 'quality' | 'bom' | 'requests' | null
  document?: string | null; error?: string; done?: boolean; reset?: boolean
}
type ChatRequest = {
  department?: { team: string; to?: string; strength?: 'strong'|'weak' }
  question: string; mode: ChatMode; lot?: string; focus_id?: string; focus_number?: string; run_id?: string
  history: {role: 'user' | 'assistant'; content: string}[]
}

export async function chatStream(body: ChatRequest, signal: AbortSignal, receive: (event: ChatEvent) => void) {
  if (REPLAY) throw new Error('시연 재생 중에는 채팅을 사용할 수 없습니다.')
  const response = await apiFetch(API + '/agent/chat', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal,
  })
  if (!response.ok || !response.body) throw new Error(response.status === 422 ? '질문이나 LOT 번호 형식을 확인해 주세요.' : '채팅 서버에 연결할 수 없습니다.')
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) throw new Error('연결이 중단됐습니다. 다시 시도해 주세요.')
      const lines = (buffer + value).split('\n')
      buffer = lines.pop() ?? ''
      for (const line of lines) {
        if (!line.trim()) continue
        const event: ChatEvent = JSON.parse(line)
        if (event.done) return
        receive(event)
      }
    }
  } finally {
    reader.releaseLock()
  }
}

export type Match = { trace?: boolean; kind: string; name: string; detail?: string; lot?: string; item?: string; run?: string }
export type SearchResult = { items: Match[]; unavailable: string[]; limited: boolean }
export const search = (q: string) => call<SearchResult>('/search?q=' + encodeURIComponent(q), { signal: AbortSignal.timeout(20000) })

export type OriginPath = {
  lot: string; item: string; node: string; disabled: boolean; document: string | null
  serial?: string; layers: string[][]; customer?: string | null; delivery?: string | null
}
export type Origins = { paths: OriginPath[]; limited: boolean; unavailable: string[] }
export const origins = (kind: string, name: string, signal: AbortSignal) =>
  call<Origins>('/trace/origins?' + new URLSearchParams({ kind, name }), { signal: AbortSignal.any([signal, AbortSignal.timeout(30000)]) })


export type PurchaseKind = 'order' | 'receipt'
type ComparisonStatus = '일치' | '확인 필요' | '불일치'
export type Comparison = {
  kind: PurchaseKind; name: string; target: string; number: string; status: ComparisonStatus; notes: string[]
  lines: number; erp_lines: number; counts: Partial<Record<ComparisonStatus, number>>
  checks: { field: string; item: string; status: ComparisonStatus; detail: string | null
    source: string | null; erp: string | null; erp_row: number | null; location: string | null; quote: string | null }[]
}
export function compareDocument(file: File, kind: PurchaseKind | '', number: string) {
  if (REPLAY) throw new Error('시연 재생 중에는 대조할 수 없습니다.')
  const form = new FormData()
  form.set('file', file)
  form.set('kind', kind)
  form.set('number', number)
  return call<Comparison>('/agent/compare', { method: 'POST', body: form })
}

export type ScanKind = 'inspection' | PurchaseKind
export type ScannedDocument = {
  kind: ScanKind | ''; engine: string
  pages: { preview: string; lines: { text: string; uncertain: boolean; alternatives?: string[]; boxes: number[][] }[] }[]
}
export type ScanReview = { comparison: Comparison } | {
  comparison?: undefined; report: { doc_no:string; lot_no:string; item_code:string }
  checks: import('./types').Check[]; missing: string[]; warnings:string[]
}
export function scanDocument(file: File) {
  const form = new FormData()
  form.set('file', file)
  return call<ScannedDocument>('/agent/scan', { method:'POST', body:form, signal:AbortSignal.timeout(65000) })
}
export function reviewScan(pages: string[], kind: ScanKind, number: string) {
  return call<ScanReview>('/agent/scan/review', { method:'POST', headers:{ 'Content-Type':'application/json' },
    body:JSON.stringify({ pages, kind, number, confirmed:true }) })
}

export async function engineeringIntent(question:string, signal:AbortSignal) {
  if (INTERNAL || REPLAY) return 'unknown'
  try {
    const response=await apiFetch(API+'/agent/engineering/intent',{
      method:'POST', signal:AbortSignal.any([signal,AbortSignal.timeout(12000)]),
      headers:{'Content-Type':'application/json'}, body:JSON.stringify({question}),
    })
    if (!response.ok) return 'unknown'
    const {intent}:{intent:unknown}=await response.json()
    switch(intent) {
      case 'production': case 'shipment': case 'release': case 'request': case 'change': return intent
      default: return 'unknown'
    }
  } catch {
    return 'unknown'
  }
}
