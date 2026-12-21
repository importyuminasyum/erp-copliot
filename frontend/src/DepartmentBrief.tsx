import { useEffect, useState } from 'react'
import { chatStream, type ChatEvent } from './api'
import type { Flow } from './FlowView'
import type { Source } from './types'
import type { Department, Pair } from './departmentModel'

type Props = {
  flow: Flow
  source: Source | null
  team?: Department
  pair?: Pair
  onDoc: (id: string) => void
}

export function DepartmentBrief({ flow, source, team, pair, onDoc }: Props) {
  const [answer, setAnswer] = useState<ChatEvent>({})
  const [attempt, retry] = useState(0)
  const name = team?.name ?? pair?.from
  const to = pair?.to
  const strength = pair?.strength
  const live = source === 'live'
  useEffect(() => {
    if (!live || !name) return
    const controller = new AbortController()
    const {signal} = controller
    const timer = window.setTimeout(async () => {
      let received = false
      try {
        await chatStream({
          mode: 'erp', lot: flow.lot, history: [], department: {team:name, to, strength},
          question: '관련 문서와 업무 흐름, 누락 문서와 다음 할 일을 설명해 주세요.',
        }, signal, event => {
          if (signal.aborted) return
          if (event.error || event.lot !== flow.lot) throw new Error()
          if (event.brief) {
            if (event.references?.some(r => !flow.docs.some(d => d.id === r.id && d.number === r.number))) throw new Error()
            received = true
          }
          setAnswer(old => ({...old, ...event}))
        })
        if (!received) throw new Error()
      } catch {
        if (!signal.aborted) setAnswer({error:'최신 연결을 확인하지 못했습니다. 흐름도를 새로고침하거나 다시 시도하세요.'})
      }
    }, 130)
    return () => { window.clearTimeout(timer); controller.abort() }
  }, [flow, live, name, to, strength, attempt])

  const brief = answer.brief
  const missing = brief?.missing ?? flow.missing.filter(m => m.dept === name || m.dept === to)
  const tasks = brief?.tasks ?? (live ? [] : (team?.actions ?? flow.actions.filter(a =>
    a.owner.split('·').some(x => x.trim() === name || x.trim() === to))).map(a => a.what))
  const refs = answer.references ?? []
  return <section className="dm-brief" aria-label="업무 설명" aria-live="polite">
    <strong>{live ? '✦ AI 에이전트' : '저장된 흐름'} · {flow.lot}</strong>
    {answer.error ? <p role="alert">{answer.error} <button onClick={() => {
      setAnswer({}); retry(n => n + 1)
    }}>다시 시도</button></p> : live && !brief && <p>ERP에서 관련 문서를 확인하고 있습니다…</p>}
    {answer.text && <p className="dm-summary">{answer.text}</p>}
    {pair?.strength === 'weak' && <p>추정 연결입니다. 양쪽 원본을 확인하세요.</p>}
    {pair?.links.some(l => l.via === 'item') && <p>실제 적용 여부는 승인 후 배포 메일을 보낸 최신 ECN과 생산 기록을 대조해 확인하세요.</p>}
    {brief?.limited.length ? <p>조회 제한으로 제외 · {brief.limited.join(', ')}</p> : null}
    {pair && missing.length > 0 && <b>두 부서의 LOT 전체 기준</b>}
    {missing.map(m => <div className="dm-missing" key={m.kind + ":" + m.why}>
      <b>{pair && m.dept + ' · '}{m.label} 누락</b> · {m.why}
    </div>)}
    {brief && !missing.length && <p>조회 가능한 범위에서 누락 문서가 없습니다.</p>}
    {(brief || !live) && <>
      <b>다음 할 일 · {answer.router ?? (tasks.length ? '업무 규칙' : live ? '추천 중' : '저장본')}</b>
      <p>{tasks[0] || answer.check || (!live && '아래 문서의 원본과 참조 번호를 대조하세요.')}</p>
      {tasks.length > 1 && <details><summary>추가 확인 {tasks.length - 1}건</summary>
        {tasks.slice(1).map((task,i) => <p key={i}>{task}</p>)}</details>}
    </>}
    {refs.length > 0 && <details><summary>근거 문서 보기</summary>
      {refs.map(r => <button key={r.id} onClick={() => onDoc(r.id)}>{r.number}</button>)}
    </details>}
  </section>
}
