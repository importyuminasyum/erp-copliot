import { reactive, ref, onScopeDispose } from 'vue'

export const session = reactive({ user: null, password_verified:false, installer_available:false, nist_only:false, mode: '', roles: [], csrf: '' })
export const teams = ['설계','생산','구매','품질','영업']
export const isERP = () => !session.nist_only && session.mode !== 'local'
export const hasImpact = row => session.mode==='showcase' && !session.nist_only && row.characteristic_status==='FAIL'
// Shared by the existing showcase drawing shortcuts only.
export const demoProduct = 'JM-3'
export const drawingLink = (run,view='2d') => ({path:'/flow',query:{productSearch:demoProduct,release:'1',run,view,impact:'1'}})
export const impactLink = row => ({path:'/flow',query:{failure:String(row.id)}})
export const format = n => Number(n).toLocaleString('ko-KR')
export function link(row) {
  return { path:'/flow', query:{ team:row.team, number:row.number } }
}
export async function api(path, method='GET', data) {
  const headers = {}
  if (method !== 'GET') headers['X-CSRFToken'] = session.csrf
  if (data && !(data instanceof FormData)) {
    headers['Content-Type'] = 'application/json'
    data = JSON.stringify(data)
  }
  const version = session.csrf
  const response = await fetch('/api/'+path, {method,headers,body:data,cache:'no-store',signal:AbortSignal.timeout(60000)})
  if(response.ok && /^(application\/(pdf|vnd\.openxmlformats-officedocument\.spreadsheetml\.sheet)|image\/(png|jpeg))/.test(response.headers.get('content-type')||'')) return response.blob()
  const result = response.status === 204 ? null : await response.json().catch(()=>null)
  if (!response.ok) {
    if (response.status===401 && version===session.csrf && session.user) {
      session.user = null
      await refresh()
    }
    const message = Array.isArray(result) ? result[0] : result?.detail || Object.values(result||{}).flat()[0]
    const error=Error(String(message || '요청을 처리하지 못했습니다. 로그인 상태와 연결을 확인하세요.'))
    error.status=response.status
    throw error
  }
  return result
}
export async function refresh() {
  Object.assign(session,await api('session/'))
}
// Only the latest search can update a view.
export function useLoad() {
  const pending = ref(false), error = ref(''), data = ref(null)
  let seq=0
  onScopeDispose(()=>{seq++})
  async function run(work) {
    const id=++seq
    pending.value=true
    error.value=''
    try { const value=await work(); if (id===seq) data.value=value }
    catch(e) { if (id===seq) {data.value=null;error.value=e.message} }
    finally {if (id===seq) pending.value=false}
  }
  return {pending,error,data,run}
}
