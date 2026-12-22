import { lazy, Suspense, useEffect, useState, type ReactNode } from 'react'
import { COMPANY, INTERNAL, SHOWCASE, login, restore, apiFetch, documentUrl } from './api'
import './internal.css'

const ShowcaseLogin = SHOWCASE ? lazy(() => import('./ShowcaseLogin')) : null

export default function AccessGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<'checking' | 'login' | 'offline' | 'ready'>(INTERNAL ? 'checking' : 'ready')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!INTERNAL) return
    let active = true
    restore().then(ok => { if (active) setState(ok ? 'ready' : 'login') })
      .catch(() => { if (active) setState('offline') })
    return () => { active = false }
  }, [])
  if (state === 'ready') return children
  const showcase = state === 'login' && ShowcaseLogin
  const form = <form className="panel" onSubmit={async e => {
      e.preventDefault()
      if (busy || e.currentTarget.closest('fieldset:disabled')) return
      const form = new FormData(e.currentTarget)
      setBusy(true)
      setError('')
      try {
        await login(String(form.get('usr')).trim(), String(form.get('pwd')))
        setState('ready')
      } catch (err) { setError((err as Error).message) }
      finally { setBusy(false) }
    }}>
      {!showcase && <><small>{COMPANY} · ERPNext</small>
      <h1>ERP Copilot</h1></>}
      {state === 'checking' && <p role="status">운영 서버 확인 중…</p>}
      {state === 'offline' && <><p role="alert">사내 운영 서버를 확인할 수 없습니다. 연결과 환경 설정을 확인하세요.</p>
        <button type="button" onClick={() => location.reload()}>다시 연결</button></>}
      {state === 'login' && <>
        {!showcase && <p>회사 ERP 계정으로 로그인하세요.</p>}
        <label>ERPNext 아이디<input required name="usr" autoComplete="username" /></label>
        <label>비밀번호<input required name="pwd" type="password" autoComplete="current-password" /></label>
        {error && <p className="error" role="alert">{error}</p>}
        <button disabled={busy} className="primary">{busy ? '계정 확인 중…' : '로그인'}</button>
      </>}
    </form>
  if (ShowcaseLogin && state === 'login') {
    return <Suspense fallback={<p role="status">시연 화면을 불러오고 있습니다.</p>}>
      <ShowcaseLogin manualBusy={busy} onReady={()=>setState('ready')}>{form}</ShowcaseLogin>
    </Suspense>
  }
  return <main className="gate">{form}</main>
}

export function PrivatePdf({ run, page }: { run: string; page: number }) {
  const [url, setUrl] = useState('')
  const [err, setErr] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    let src: string | undefined
    apiFetch(documentUrl(run), { signal: controller.signal }).then(async r => {
      if (!r.ok) throw new Error(r.status === 410 ? '삭제되었거나 보관 기간이 지난 원본입니다.' : '원본 열람 권한과 서버 연결을 확인하세요.')
      const blob = await r.blob()
      if (!controller.signal.aborted) {
        src = URL.createObjectURL(blob)
        setUrl(src)
      }
    }).catch(e => { if (!controller.signal.aborted) setErr(e.message) })
    return () => { controller.abort(); if (src) URL.revokeObjectURL(src) }
  }, [run])
  return url ? <iframe title="원본 문서" src={url + '#page=' + page} /> : <p role="status">{err || '원본 확인 중…'}</p>
}
