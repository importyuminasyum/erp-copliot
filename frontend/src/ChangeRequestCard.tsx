import { useEffect, useState } from 'react'
import { INTERNAL, authMode, currentUser, decide, fmtTime, login, logout } from './api'
import type { AuthUser } from './api'
import type { ChangeRequest } from './types'

/** 변경 요청 한 건: AI 제안 → 사람이 승인/거절 → ERP 반영 결과 */
export default function ChangeRequestCard({ cr, onDecided, onOpenLot }: {
  cr: ChangeRequest
  onDecided: (cr: ChangeRequest) => void
  onOpenLot?: (lot: string) => void
}) {
  const [by, setBy] = useState(() => {
    if (INTERNAL) return ""
    try { return localStorage.getItem('approver') ?? '' } catch { return '' }
  })
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [mode, setMode] = useState<{ mode: 'off' | 'erpnext'; roles: string[] } | null>(null)
  const [user, setUser] = useState<AuthUser | null>(currentUser)
  const [usr, setUsr] = useState('')
  const [pwd, setPwd] = useState('')
  const lot = cr.target.replace('Batch/', '')
  useEffect(() => { authMode().then(setMode).catch(() => setErr('승인 설정을 불러올 수 없습니다. 새로고침해 주세요.')) }, [])
  const needLogin = INTERNAL || mode?.mode === 'erpnext'
  const recovery = cr.status === '부분 반영' || cr.status === '반영 확인 필요'
  const actionable = cr.status === '대기' || recovery
  const disabled = busy || !mode || (needLogin && !user?.can_approve)

  const doLogin = async () => {
    setErr(null); setBusy(true)
    try { setUser(await login(usr.trim(), pwd)); setPwd('') } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  const submit = async (approve: boolean) => {
    setErr(null)
    if (!needLogin && !by.trim()) return setErr('승인자 이름을 적어 주세요')
    if (recovery && !reason.trim()) return setErr('재처리 사유를 적어 주세요')
    if (!approve && !reason.trim()) return setErr('거절 사유를 적어 주세요')
    setBusy(true)
    try {
      if (!needLogin) try { localStorage.setItem('approver', by) } catch { /* 저장 안 돼도 무방 */ }
      onDecided(await decide(cr.id, approve, by, reason, recovery))
    } catch (e) {
      setErr((e as Error).message)
      setUser(currentUser())
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className={`cr cr-${cr.status === '대기' ? 'wait' : cr.status === '승인·반영' ? 'done' : 'no'}`}>
      <div className="cr-head">
        <span className="mono muted">#{cr.id}</span>
        <strong>{cr.title}</strong>
        <span className={`pill ${cr.status === '대기' ? 'amber' : cr.status === '승인·반영' ? 'green' : 'gray'}`}>{cr.status}</span>
      </div>
      <p className="cr-summary">{cr.summary}</p>

      {cr.evidence?.recommendations && cr.evidence?.recommendations.length > 0 && (
        <>
          <h4>사람이 할 일 (권장 조치) — ERP 영향 분석에서 자동 정리</h4>
          <ol className="recs">
            {cr.evidence.recommendations.map(r => r.what.startsWith('재고 로봇 ') ? {
              ...r, what: r.what.split(' ')[2] + ' 출하 전표와 실물 위치 확인 후 필요 시 출하 보류·재검사',
              why: '조회된 출하 기록 없음 · 실제 재고 여부 미확인',
            } : r).map((r) => (
              <li key={r.what}>
                <span className={`pill ${r.priority === 1 ? 'red' : r.priority === 2 ? 'amber' : 'gray'}`}>{r.priority === 1 ? '긴급' : r.priority === 2 ? '이번 주' : '후속'}</span>
                <span className="owner">{r.owner}</span>
                <div><div>{r.what}</div><div className="muted small">{r.why}</div></div>
              </li>
            ))}
          </ol>
        </>
      )}

      <h4>승인하면 ERPNext에 하는 일</h4>
      <ul className="actions">
        {cr.actions.map((a) => {
          const res = cr.erp_result?.find((r) => r.action === a.label)
          return (
            <li key={a.label}>
              <span className={res ? (res.ok ? 'ok' : 'bad') : 'todo'}>{res ? (res.ok ? '✓' : '✗') : '○'}</span>
              {a.label}
              {res && <span className="mono muted"> — {res.detail}</span>}
            </li>
          )
        })}
      </ul>

      {recovery && <p role="alert" className="error">LOT 사용 중지와 기록을 ERP에서 재확인합니다. 사용 중지가 확인된 경우에만 누락된 기록을 추가합니다. 기존 승인자 {cr.decided_by}</p>}
      {actionable && needLogin && !user ? (
        <div className="decide">
          <span className="muted small">ERPNext 계정으로 로그인해야 승인할 수 있어요 (역할: {mode?.roles.join(', ')})</span>
          <input placeholder="ERPNext 아이디" value={usr} onChange={(e) => setUsr(e.target.value)} autoComplete="username" />
          <input placeholder="비밀번호" type="password" value={pwd} onChange={(e) => setPwd(e.target.value)} autoComplete="current-password"
            onKeyDown={(e) => { if (e.key === 'Enter') doLogin() }} />
          <button className="primary" disabled={busy} onClick={doLogin}>로그인</button>
          {err && <span className="error">{err}</span>}
        </div>
      ) : actionable ? (
        <div className="decide">
          {needLogin && user ? (
            <span className="who">{user.name} <span className="muted small">({user.usr}{user.can_approve ? '' : ' · 승인 권한 없음'})</span>
              <button className="link" onClick={() => { logout(); setUser(null) }}>로그아웃</button></span>
          ) : (
            <input placeholder="승인자 (예: 품질팀 홍길동)" value={by} onChange={(e) => setBy(e.target.value)} />
          )}
          <input placeholder={recovery ? "재처리 사유" : "메모 / 거절 사유"} value={reason} onChange={(e) => setReason(e.target.value)} />
          <button className="primary" disabled={disabled} onClick={() => submit(true)}>{busy ? '반영 중…' : recovery ? 'ERP 확인 후 누락 기록만 반영' : '승인하고 ERP 반영'}</button>
          {!recovery && <button disabled={disabled} onClick={() => submit(false)}>거절</button>}
          {err && <span className="error">{err}</span>}
        </div>
      ) : (
        <p className="decided muted">
          {cr.decided_by} · {fmtTime(cr.decided_at)}
          {cr.decision_reason ? ` · “${cr.decision_reason}”` : ''}
          {onOpenLot && cr.status === '승인·반영' && (
            <button className="link" onClick={() => onOpenLot(lot)}>제품·고객 추적에서 LOT 상태 보기 →</button>
          )}
        </p>
      )}
    </div>
  )
}
