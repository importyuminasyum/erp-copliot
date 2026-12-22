import { caseLink, caseTeams, tasks, type Team } from './workcase'
import { REPLAY } from './api'
import './workcase.css'

export function CaseLinks({ selected, compact = false }: { selected?: Team; compact?: boolean }) {
  if (REPLAY) return null
  return <nav className={'wc-tabs' + (compact ? ' compact' : '')} aria-label="부서별 업무 문서">
    {caseTeams.map(t => <a key={t} href={caseLink(t)} aria-current={selected === t ? 'page' : undefined}>
      <strong>{t}</strong>
      {!compact && <span>{tasks[t].title}</span>}
    </a>)}
  </nav>
}

export function CasePicker() {
  return REPLAY ? null : <select className="wc-picker" aria-label="부서 업무 선택" value=""
    onChange={e => { if (e.target.value) location.hash = caseLink(e.target.value as Team) }}>
    <option value="" disabled>부서 업무로 보기</option>
    {caseTeams.map(t => <option key={t} value={t}>{t} · {tasks[t].title}</option>)}
  </select>
}
