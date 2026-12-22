import type { DocumentPage, Team, WorkFlow, WorkRef } from './workcase'
import type { AgentStatus, AuditLog, BomNode, ChangeRequest, EvalResult, Impact, Run, Source } from './types'
import mockBom from './mock/bom_RA-6.json'
import mockFlow from './mock/flow_R-2411-07.json'
import mockFlowFull from './mock/flow_R-2412-03.json'
import * as R from './replay'

export const SHOWCASE = import.meta.env.MODE === 'showcase'
export const INTERNAL = import.meta.env.MODE === 'internal' || SHOWCASE
const API = SHOWCASE ? '/api' : import.meta.env.VITE_API_URL ?? (INTERNAL ? '/api' : 'http://localhost:8001')
const SESSION_KEY = SHOWCASE ? 'erp-showcase-session' : INTERNAL ? 'erp-internal-session' : 'erp-copilot-session'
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

/** 조회 실패와 저장본 재생은 구분한다. 예시 데이터는 명시적으로 재생할 때만 읽는다. */
async function load<T>(path: string): Promise<{ data: T; source: Source }> {
  let r: Response
  try {
    r = await apiFetch(`${API}${path}`, { signal: AbortSignal.timeout(20000) })
  } catch (e) {
    throw new Error(e instanceof Error && e.name === 'TimeoutError'
      ? 'ERP 응답이 지연되고 있습니다. 잠시 후 다시 조회하세요.'
      : '서버에 연결할 수 없습니다. 네트워크와 코파일럿 서버를 확인하세요.')
  }
  if (r.status === 401) throw new Error('ERP 세션이 종료됐습니다. 다시 로그인하세요.')
  if (r.status === 403) throw new Error('현재 ERP 계정에 필요한 문서 또는 보고서 조회 권한이 없습니다.')
  if (r.status === 404) throw new Error('ERP에서 해당 자료를 찾지 못했습니다. 입력한 번호를 확인하세요.')
  if (r.status === 409) throw new Error('ERP 기록이 일치하지 않습니다. 원본과 연결 정보를 확인하세요.')
  if (!r.ok) throw new Error('실시간 자료를 불러오지 못했습니다. ERP 연결과 조회 권한을 확인하세요.')
  const data = await r.json().catch(() => null)
  if (!data) throw new Error('서버 응답을 확인할 수 없습니다. 연결 설정을 확인하세요.')
  return { data, source: 'live' }
}

export const REPLAY = !INTERNAL && R.replayOn()

function recordedImpact(batch: string): Impact | null {
  if (batch !== mockFlowFull.lot) return R.impact(batch)
  const { lot, item_code, lot_blocked, trace, outputs } = mockFlowFull
  const units = trace.nodes.filter(n => n.kind === 'unit')
  return {
    batch_no: lot, item_code, batch_disabled: lot_blocked,
    nodes: trace.nodes as Impact['nodes'], edges: trace.edges,
    summary: {
      intermediate: units.length - outputs.length,
      finished: outputs.length,
      shipped: units.filter(n => n.shipped).length,
      customers: new Set(units.flatMap(n => n.shipped ? [n.shipped.customer] : [])).size,
    },
  }
}

export const getImpact = (batch: string) => {
  const rep = REPLAY ? recordedImpact(batch) : null
  if (rep) return Promise.resolve({ data: rep, source: 'replay' as Source })
  if (REPLAY) return Promise.reject(new Error('시연 재생에 해당 LOT의 영향 기록이 없습니다.'))
  return load<Impact>(`/batches/${encodeURIComponent(batch)}/impact`)
}

export const getBom = async (item: string) => {
  if (!REPLAY) return load<BomNode>(`/boms/${encodeURIComponent(item)}`)
  if (item !== 'RA-6') throw new Error('시연 재생은 RA-6 부품 구성표만 제공합니다.')
  return { data: mockBom as BomNode, source: 'replay' as const }
}

/** 업무 흐름 (서류 연결 지도). 타입은 FlowView.tsx에 있음 */
export const getFlow = async <T,>(batch: string) => {
  const mock = batch === 'R-2411-07' ? (mockFlow as unknown as T) : batch === 'R-2412-03' ? (mockFlowFull as unknown as T) : null
  if (REPLAY) {
    if (!mock) throw new Error('재생 모드에서는 두 비교용 LOT만 조회할 수 있어요.')
    const impact = R.impact(batch)
    // 저장본에만 고정된 가상 배정 예시를 사용한다. 실제 ERP 및 사내 화면에는 주입하지 않는다.
    const progress = {scope:'example', today:'2026-12-22', approval_days:3, tasks: impact ? [
      {kind:'customer_claim', number:'SER-WRN-2026-00001', handoff:true, from_team:'영업', to_team:'서비스', due:'2026-12-20'},
    ] : [
      {kind:'work_order', number:'MFG-WO-2026-00003', handoff:true, from_team:'설계', to_team:'생산', due:'2026-12-21'},
      {kind:'purchase_order', number:'PUR-ORD-2026-00001', handoff:true, from_team:'생산', to_team:'구매', due:'2026-12-22'},
    ]}
    if (!impact) return { data: {...mock,progress}, source: 'replay' as const }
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
    return { data: {...data,progress} as T, source: 'replay' as const }
  }
  return load<T>(`/batches/${encodeURIComponent(batch)}/flow`)
}
export const apiUrl = (path: string) => `${API}${path}`

// ---------------- AI 에이전트 (백엔드 필수, 예시 데이터 없음) ----------------

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await apiFetch(`${API}${path}`, init)
  const body = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(body.detail ?? `오류 ${r.status}`)
  return body as T
}

export type InboxDocument = WorkRef & {
  kind: 'handoff' | 'assigned' | 'pending'; title: string; reason: string; action: string
  from_team: string | null; priority: 'high' | 'normal'; due: string | null
}
type InboxArea = 'assignments' | 'pending'
type InboxSection = { items: InboxDocument[]; more: boolean; limited: boolean; error: boolean; next?: string | null }
export type InboxData = {
  scope: 'personal' | 'shared'
  today?: string
  teams: string[]; can_review: boolean
  sections: Partial<Record<InboxArea, InboxSection>>
}
type InboxPage = { section: InboxArea; cursor?: string; team?: string }
export async function getInbox(signal: AbortSignal, page?: InboxPage): Promise<InboxData> {
  const init = { signal:AbortSignal.any([signal,AbortSignal.timeout(20000)]),cache:'no-store' as const }
  const scope = INTERNAL ? 'personal' : 'shared'
  const invalid = '업무 조회 범위를 확인할 수 없습니다.'
  if (page) {
    const params = new URLSearchParams({section:page.section})
    if (page.cursor) params.set('cursor',page.cursor)
    if (page.section === 'pending' && page.team) params.set('team',page.team)
    type ResponsePage = Omit<InboxData,'sections'> & InboxSection & {section:InboxArea; team:Team|null}
    const part = await call<ResponsePage>('/home/inbox/page?' + params,init)
    if (part.scope !== scope || part.section !== page.section || part.team !== params.get('team')
      || !Array.isArray(part.items) || typeof part.more !== 'boolean'
      || (part.more && (typeof part.next !== 'string' || !part.next || part.next === page.cursor))
      || part.items.some(item => part.section === 'pending'
        ? item.kind !== 'pending' || (part.team && part.team !== item.team)
        : item.kind !== 'assigned' && item.kind !== 'handoff')) throw new Error(invalid)
    return {scope,today:part.today,teams:part.teams,can_review:part.can_review,sections:{[page.section]:part}}
  }
  const data = await call<InboxData>('/home/inbox',init)
  if (data.scope !== scope || !Array.isArray(data.sections?.assignments?.items)
      || !Array.isArray(data.sections?.pending?.items)) throw new Error(invalid)
  return data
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
export type RequestFilter = 'pending' | 'applied' | 'recovery'
export function needsRecovery(cr: ChangeRequest) {
  return cr.status === '부분 반영' || cr.status === '반영 확인 필요'
}
export type RequestSummary = Record<RequestFilter, number>
export async function requestSummary(): Promise<RequestSummary> {
  if (!REPLAY) return call<RequestSummary>('/change-requests/summary')
  const rows = await R.changeRequests()
  return {
    pending: rows.filter(c => c.status === '대기').length,
    recovery: rows.filter(needsRecovery).length,
    applied: rows.filter(c => c.status === '승인·반영').length,
  }
}
type RequestSearch = { filter?: RequestFilter; target?: string; q?: string; limit?: number; offset?: number }
export async function listChangeRequests({ filter, target, q, limit, offset }: RequestSearch = {}) {
  if (REPLAY) {
    const term = q?.trim().toLowerCase()
    const rows = (await R.changeRequests()).filter(c => {
      if (target && c.target !== target) return false
      if (filter === 'recovery' && !needsRecovery(c)) return false
      if (filter === 'pending' && c.status !== '대기') return false
      if (filter === 'applied' && c.status !== '승인·반영') return false
      if (term?.startsWith('#')) return '#' + c.id === term
      return !term || [c.title, c.target, c.evidence?.document?.doc_no].some(v => v?.toLowerCase().includes(term))
    })
    return rows.slice(offset ?? 0, limit ? (offset ?? 0) + limit : undefined)
  }
  const params = new URLSearchParams()
  if (filter) params.set('filter', filter)
  if (target) params.set('target', target)
  if (q?.trim()) params.set('q', q.trim())
  if (limit) params.set('limit', String(limit))
  if (offset) params.set('offset', String(offset))
  return call<ChangeRequest[]>('/change-requests' + (params.size ? '?' + params : ''))
}
export async function getChangeRequest(id: number) {
  if (!REPLAY) return call<ChangeRequest>('/change-requests/' + id)
  const found = (await R.changeRequests()).find(c => c.id === id)
  if (!found) throw new Error('재생 기록에 이 요청이 없습니다.')
  return found
}
// ---- 승인자 로그인 (백엔드 AUTH_MODE=erpnext 일 때만) ----
export type AuthUser = { usr: string; name: string; roles: string[]; can_approve: boolean; can_audit?: boolean; teams?: string[]; erp_read_only?: boolean }
let session: { token: string; user: AuthUser } | null = (() => {
  try { return JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? 'null') } catch { return null }
})()
const saveSession = (v: typeof session) => {
  session = v
  try { if (v) sessionStorage.setItem(SESSION_KEY, JSON.stringify(v)); else sessionStorage.removeItem(SESSION_KEY) } catch { /* 저장 안 돼도 무방 */ }
}
export const authMode = () => REPLAY ? Promise.resolve({ mode: 'off' as const, roles: [] as string[] }) : call<{ mode: 'off' | 'erpnext'; roles: string[] }>('/auth/mode')
export const currentUser = () => session?.user ?? null
export const erpReadOnly = () => INTERNAL && currentUser()?.erp_read_only === true
export const login = async (usr: string, pwd: string) => {
  const r = await call<{ token: string; user: AuthUser }>('/auth/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ usr, pwd }),
  })
  saveSession(r)
  return r.user
}
export async function loginShowcase(key: string) {
  if (!SHOWCASE) throw new Error('시연용 화면에서만 사용할 수 있습니다.')
  const result = await call<{ token: string; user: AuthUser }>('/showcase/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({key}),
    signal: AbortSignal.timeout(23000),
  })
  if (!result.token || result.user?.usr !== `eta-${key}@example.com`) throw new Error('ERP 계정을 확인할 수 없습니다.')
  saveSession(result)
}
export async function restore() {
  const config = await call<{ environment: string; mode: string; showcase?: boolean }>('/auth/mode', { signal: AbortSignal.timeout(5000) })
  if (config.environment !== 'production' || config.mode !== 'erpnext' || (config.showcase === true) !== SHOWCASE) throw new Error('사내 운영 API 설정을 확인하세요.')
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
export type PilotDays = 7 | 30
export type PilotFigures = {
  days: PilotDays; since: string; until: string; events: number; originals: number
  changes: Record<'created' | 'approved' | 'rejected' | 'blocked' | 'review_requested' | 'applied' | 'partial' | 'unverified' | 'failed', number>
  recovery: Record<'requested' | 'held' | 'applied' | 'partial' | 'unverified' | 'failed', number>
  assignments: Record<'requested' | 'completed' | 'unverified' | 'open' | 'denied' | 'changed' | 'blocked' | 'rechecked_closed' | 'rechecked_open' | 'recheck_failed', number>
}
export const pilotReport = (days: PilotDays, signal: AbortSignal) =>
  call<PilotFigures>('/audit-logs/pilot-report?days=' + days, { signal })
export const auditLogs = async (requestId?: number) => {
  if (REPLAY) return (await R.audit()).filter(a => !requestId || a.detail.change_request_id === requestId)
  return call<AuditLog[]>('/audit-logs' + (requestId ? '?request_id=' + requestId : ''))
}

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
    const recording = recordedImpact(batch)
    if (!recording) throw new Error('시연 기록 없음')
    const snapshot = batch === mockFlowFull.lot ? mockFlowFull : mockFlow
    return { batch_no: batch, item_code: recording.item_code, disabled: recording.batch_disabled, qty: snapshot.stock_qty }
  }
  return call<Lot>('/batches/' + encodeURIComponent(batch), { signal })
}

export async function lotDirectory(signal: AbortSignal) {
  if (REPLAY) return {
    items: await Promise.all([mockFlow.lot, mockFlowFull.lot].map(lot => lotDetails(lot, signal))),
    limited: false,
  }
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
async function workRead<T>(path: string, params: URLSearchParams, signal: AbortSignal): Promise<T> {
  if (REPLAY) throw new Error('부서 업무는 실시간 ERP에서 확인하세요.')
  let res: Response
  try {
    res = await apiFetch(API + '/workcases/' + path + '?' + params,
      {signal:AbortSignal.any([signal,AbortSignal.timeout(25000)])})
  } catch { throw new Error('ERP 응답을 받지 못했습니다. 연결 상태를 확인하고 새로고침하세요.') }
  if (res.status === 403) throw new Error('현재 ERP 계정으로 이 문서를 열람할 수 없습니다.')
  if (res.status === 404 || res.status === 422) throw new Error('문서를 확인할 수 없습니다. 번호와 ERP 열람 범위를 확인하세요.')
  if (!res.ok) throw new Error('ERP 조회에 실패했습니다. 잠시 후 새로고침하세요.')
  return res.json()
}
export const listWorkDocuments = (team: Team,q:string,offset:number,signal:AbortSignal) =>
  workRead<DocumentPage>('documents',new URLSearchParams({team,q,offset:String(offset)}),signal)
export const getWorkFlow = (ref: WorkRef,signal:AbortSignal) =>
  workRead<WorkFlow>('flow',new URLSearchParams({...ref}),signal)

export type ChatEvent = {
  inbox_refs?: WorkRef[]
  workcase?: WorkRef
  case_focus?: number[]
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
  workcase?: WorkRef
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

export type Match = { team?: Team; trace?: boolean; kind: string; name: string; detail?: string; lot?: string; item?: string; run?: string }
export type SearchResult = { items: Match[]; unavailable: string[]; limited: boolean }
export const search = (q: string, team?: Team) => {
  const params = new URLSearchParams({ q })
  if (team) params.set('team', team)
  return call<SearchResult>('/search?' + params, { signal: AbortSignal.timeout(20000) })
}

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
