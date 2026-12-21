import { useEffect, useState } from 'react'
import { currentUser, deletePdf, fmtTime, listChangeRequests, recent, search, type Recent, type SearchResult } from './api'
import type { ChangeRequest } from './types'
import Icon from './Icon'
import OriginResult from './OriginResult'
import LotPicker from './LotPicker'

export function Search() {
  const [result, setResult] = useState<SearchResult>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return <article className="panel">
    <h3><Icon name="search" />통합 검색</h3>
    <form onSubmit={async e => {
      e.preventDefault()
      setError('')
      setBusy(true)
      setResult(undefined)
      try { setResult(await search(String(new FormData(e.currentTarget).get('q')))) }
      catch (e) { setError((e as Error).message) }
      finally { setBusy(false) }
    }}>
      <input required minLength={2} maxLength={80} name="q" aria-label="통합 검색" placeholder="문서 번호, 품목, LOT, 시리얼, 고객 또는 공급사" readOnly={busy} />
      <button disabled={busy} className="primary">{busy ? '조회 중…' : '검색'}</button>
    </form>
    {error && <p className="error">{error}</p>}
    {result && <div aria-live="polite">
      <p>조회 결과 {result.items.length}건 {result.limited && '· 종류별 최대 5건 표시'}</p>
      {result.unavailable.length > 0 && <p className="muted">조회하지 못한 항목 · {result.unavailable.join(', ')}</p>}
      {result.items.map(r => <OriginResult key={r.kind + (r.run || r.name)} hit={r} />)}
    </div>}
  </article>
}

export default function InternalHome({ batch, onRefresh }: { batch: string; onRefresh: () => void }) {
  const [tasks, setTasks] = useState<ChangeRequest[]>()
  const [docs, setDocs] = useState<Recent[]>()
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)
  useEffect(() => {
    let active = true
    setTasks(undefined)
    setDocs(undefined)
    setError('')
    listChangeRequests().then(all => { if (active) setTasks(all.filter(c => ['대기', '부분 반영', '반영 확인 필요'].includes(c.status))) })
      .catch(() => { if (active) setError('변경 요청을 확인할 수 없습니다.') })
    recent().then(rows => { if (active) setDocs(rows) }).catch(() => { if (active) setError('최근 검사를 확인할 수 없습니다.') })
    return () => { active = false }
  }, [version])
  const suffix = batch ? '?lot=' + encodeURIComponent(batch) : ''
  const refresh = () => { setVersion(n => n + 1); onRefresh() }
  return <section className="view scroll"><div className="internal-home">
    <header><div><h2>업무 홈</h2>{currentUser()?.name} · {currentUser()?.teams?.join(' · ')}</div>
      <button onClick={refresh}><Icon name="refresh" size={15} />새로고침</button></header>
    <Search />
    <div className="work-pair">
      <article className="panel"><h3><Icon name="impact" size={20} />업무 가시화</h3>
        <p>{batch ? '선택한 LOT · ' + batch : '자재에서 제품과 고객까지 연결 경로를 확인하세요.'}</p>
        <div className="workline"><LotPicker current={batch} onSelect={v => { location.hash = '/home?lot=' + encodeURIComponent(v) }} />
          <a href={'#/flow' + suffix}>2D 흐름도</a><a href={'#/flow' + (suffix ? suffix + '&' : '?') + 'view=3d'}>3D 흐름도</a>
        </div>
      </article>
      <article className="panel"><h3><Icon name="chat" size={20} />AI 에이전트</h3>
        <p>ERP 데이터를 조회하거나 PDF 검사 결과와 근거를 검토하세요.</p>
        <div className="workline"><a href={'#/chat' + suffix}>에이전트 채팅</a><a href="#/agent">성적서 검사</a><a href="#/compare">문서 대조</a></div>
      </article>
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    <article className="panel"><h3>{currentUser()?.can_approve ? '검토할 변경 요청' : '내 요청 진행 상황'}</h3>
      {tasks?.length === 0 && <p className="muted">확인할 요청이 없습니다.</p>}
      {tasks && tasks.length >= 100 && <p>최근 요청 100건만 표시합니다.</p>}
      {tasks?.map(t => <div key={t.id} className="workline">
        <span className={'pill ' + (t.status === '대기' ? 'amber' : 'red')}>{t.status}</span>
        <a href={'#/requests?id=' + t.id}>#{t.id} · {t.title}</a>
        <small>{fmtTime(t.created_at)}</small>
      </div>)}
    </article>
    <article className="panel"><h3>내 최근 검사 문서</h3>
      <p className="muted">최근 10건 · 승인 대기와 반영 확인 중에는 원본이 보존됩니다.</p>
      {docs?.length === 0 && <p>등록한 문서가 없습니다.</p>}
      {docs?.map(d => <div key={d.run_id} className="workline">
        <a href={'#/agent?run=' + d.run_id}>{d.file}</a>
        <small>{d.deleted ? '원본 삭제됨' : '원본 보관 기한 ' + fmtTime(d.expires_at)}</small>
        {!d.deleted && <button onClick={async () => {
          if (!window.confirm(d.file + ' 원본 PDF를 삭제할까요? 복구할 수 없으며 추출 결과와 감사 기록은 남습니다.')) return
          try { await deletePdf(d.run_id); refresh() }
          catch (err) { window.alert((err as Error).message) }
        }}>원본 삭제</button>}
      </div>)}
    </article>
  </div></section>
}
