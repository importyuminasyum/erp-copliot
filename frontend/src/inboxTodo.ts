import { apiFetch, apiUrl, erpReadOnly, INTERNAL, type InboxDocument } from './api'

type Todo = {
  todo_id: string
  version: string
  kind: 'handoff' | 'assigned'
  priority: 'high' | 'normal'
  due: string | null
  from_team: string | null
}

export type Assignment = InboxDocument & { todos?: Todo[] }
export type TodoTarget = { doc: Assignment; todo: Todo }
export type TodoResult = {
  status: 'completed' | 'already_closed' | 'open' | 'unverified' | 'changed' | 'unavailable'
  message: string
}

export function todoChoices(doc: Assignment) {
  if (!INTERNAL || doc.kind === 'pending' || !Array.isArray(doc.todos)) return []
  return doc.todos.filter(t => typeof t?.todo_id === 'string' && t.todo_id.trim()
    && typeof t.version === 'string' && t.version.trim())
}

// 통신이 끊어지면 완료 여부를 알 수 없다. 사용자가 다시 확인할 때에는 조회만 한다.
export const uncertain: TodoResult = {
  status: 'unverified',
  message: 'ERP에서 처리 결과를 확인하지 못했습니다. 다시 요청하기 전에 배정 상태를 조회하세요.',
}

export async function updateTodo({ doc, todo }: TodoTarget, operation: 'complete' | 'check'): Promise<TodoResult> {
  const unavailable: TodoResult = {
    status: 'unavailable', message: '배정 또는 조회 권한을 확인할 수 없습니다. 최신 목록을 확인하세요.',
  }
  if ((operation === 'complete' && erpReadOnly()) || !todoChoices(doc).includes(todo)) return unavailable
  const body = { team: doc.team, number: doc.number, todo_id: todo.todo_id, version: todo.version }
  try {
    const res = await apiFetch(apiUrl('/home/assignments/' + operation), {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(operation === 'complete' ? { ...body, confirmed: true } : body),
      signal: AbortSignal.timeout(20000), cache: 'no-store',
    })
    if (res.status === 409) return {
      status: 'changed', message: '담당자나 업무 상태가 변경됐습니다. 최신 목록에서 배정 내용을 다시 확인하세요.',
    }
    if (res.status === 403 && operation === 'complete') return {
      status: 'unavailable', message: '현재 ERP 계정에 배정 완료 권한이 없습니다. 권한을 담당자에게 확인하세요.',
    }
    if ([401, 403, 404, 422].includes(res.status)) return unavailable
    if (res.status === 503) return { status: 'unverified',
      message: '감사 기록 저장을 확인할 수 없습니다. ERP 상태를 확인한 뒤 관리자에게 알려 주세요.' }
    if (!res.ok) return uncertain
    const result = await res.json()
    if (!['completed', 'already_closed', 'open', 'unverified'].includes(result?.status)
        || typeof result.message !== 'string' || !result.message.trim()) return uncertain
    return { status: result.status === 'open' && operation === 'complete' ? 'unverified' : result.status,
      message: result.message }
  } catch {
    return uncertain
  }
}
