export type ImpactNode = {
  id: string
  kind: 'lot' | 'unit' | 'customer'
  label: string
  item_code?: string
  item_name?: string
  made_at?: string
  made_by?: string
  warehouse?: string
  level: number
  shipping_status?: 'shipped' | 'none' | 'restricted'
  shipped?: { delivery_note: string; date: string | null; customer: string }
}

export type Impact = {
  batch_no: string
  item_code: string
  batch_disabled: boolean
  nodes: ImpactNode[]
  edges: { source: string; target: string }[]
  summary: { intermediate: number; finished: number; shipped: number; customers: number; shipping_restricted?: number }
}

export type BomNode = {
  item_code: string
  item_name: string
  qty: number
  tracking: 'LOT' | '시리얼' | '없음'
  stock: number
  bom: string | null
  batches?: { batch_no: string; disabled: boolean; qty: number; date: string }[]
  children: BomNode[]
}

export type Source = 'live' | 'replay'

export type Step = { name: string; status: string; detail: string; at: string }
export type Quote = { page: number; quote: string } | null
export type Check = {
  name: string; unit: string; measured: number; limit: number | [number, number]; op: string; spec_label?: string
  pass: boolean; grounded: boolean; evidence?: Quote; doc_verdict: string; reason: string
}
export type Measurement = { name: string; unit: string; spec: string; measured: string; doc_verdict: string }
export type Extraction = {
  extracted_by: string
  fields: {
    doc_no?: string; doc_title?: string; inspected_at?: string; supplier?: string
    item_code?: string; lot_no?: string; lot_qty?: string; doc_overall?: string; note?: string
    measurements: Measurement[]
  }
  evidence: Record<string, Quote> & { measurements: Quote[] }
}
type Shipment = { serial: string; customer: string; delivery_note: string; date?: string | null }
export type Run = {
  run_id: string
  file_name: string
  engine?: string
  extraction?: Extraction
  judgment?: { verdict: string; checks: Check[]; failed: Check[]; doc_overall: string; agrees_with_doc: boolean | null }
  erp?: { found: boolean; batch_no?: string; item_code?: string; disabled?: boolean; qty?: number; item_matches?: boolean }
  impact?: { summary: Impact['summary']; shipments?: Shipment[]; robots: { serial: string; shipped_to: string | null; modules: string[] }[]; loose_modules: string[] }
  change_request_id?: number
  decision_restricted?: boolean
  existing_request_id?: number
  outcome?: string
  steps: Step[]
  waiting_for_approval: boolean
  status?: 'running' | 'done' | 'error'
  error?: string | null
}
export type ChangeRequest = {
  id: number; run_id: string; kind: string; target: string; title: string; summary: string
  evidence: {
    document: { file: string; doc_no: string; inspected_at: string; quotes: Quote[] }
    failed_checks: Check[]
    impact: Run['impact']
    extracted_by: string
    recommendations?: Recommendation[]
    stock_qty?: number | null
    checked_at?: string
    review?: {
      version: number; previous_qty: number | null; previous_at: string
      added_paths?: string[]; removed_paths?: string[]
      before: { summary: Impact['summary']; shipments?: Shipment[] | null }
    }
  }
  actions: { type: string; label: string }[]
  status: '대기' | '승인·반영' | '거절' | '반영 실패' | '부분 반영' | '반영 확인 필요'
  decision_restricted?: boolean
  decided_by: string | null; decision_reason: string | null
  erp_result: { action: string; ok: boolean; detail: string }[] | null
  created_at: string; decided_at: string | null
}
export type AuditLog = { id: number; at: string; actor: string; action: string; target: string; detail: Record<string, unknown> }
export type AgentStatus = { llm: boolean; model: string | null; extractor: string }
export type Recommendation = { priority: number; owner: string; what: string; why: string }
export type EvalResult = {
  method: string; at: string; total: number; seconds: number
  scores: Record<string, number>; dangerous: number; fallbacks?: number; cached?: number
  by_layout: Record<string, { correct: number; total: number }>
  cases: { case: string; layout: string; expected: string; verdict: string; backlash: number | null; lot_no: string | null; note: string; ok: Record<string, boolean> }[]
}
