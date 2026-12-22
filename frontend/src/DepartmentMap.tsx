import type { Progress } from './progressModel'
import type { CSSProperties } from 'react'
import { material, teams, type Department, type DepartmentModel, type Pair } from './departmentModel'
import type { Flow } from './FlowView'
import type { AnswerMarks } from './answerMarks'
import { DepartmentBrief } from './DepartmentBrief'
import { caseLink, caseTeam } from './workcase'
import type { Source } from './types'
import './department-map.css'

type Doc = Flow['docs'][number]
type Link = Flow['links'][number]
export type Focus = { team: Department; kind?: string } | { pair: Pair } | null
type Props = {
  flow: Flow
  model: DepartmentModel
  focus: Focus
  onFocus: (value: Focus) => void
  onDoc: (id: string, number?: string) => void
}

const palettes = ['#875007', '#0d736b', '#ac3041', '#6545b0', '#2359bd', '#086886', '#4b5e7f']
const tint = (name: string) => ({ '--dept': palettes[teams.indexOf(name)] ?? '#475978' } as CSSProperties)
const short = (doc: Doc) => doc.kind === 'design_change' ? '설계 변경 (ECN)' : doc.kind === 'engineering_request' ? '변경 요청 (ECR)' : doc.label
const via = (link: Link) => link.via === 'link' ? '전표 참조' : link.via === 'item' ? '동일 품번' : link.via_label
const reason = (pair: Pair) => [...new Set(pair.links.map(via))].join(' · ')

// 1000 × 460 좌표계. 상단은 조달·검사, 하단은 설계·생산·출하, 오른쪽은 서비스.
// 표준 구간 밖의 부서와 복수 근거도 아래 목록과 상세 패널에서 빠지지 않는다.
const lanes = new Map<string, string>([
  ['구매→품질', 'M115 42 V30 Q115 14 131 14 H609 Q625 14 625 30 V37'],
  ['자재→생산', 'M370 192 V253'],
  ['영업→설계', 'M625 408 V418 Q625 427 615 427 H157 Q145 427 145 415 V413'],
  ['서비스→설계', 'M880 298 V430 Q880 446 864 446 H96 Q80 446 80 430 V413'],
])
const adjacent = new Set(['구매→자재','자재→품질','설계→생산','생산→영업','영업→생산','서비스→품질'])
const labelPosition = new Map([
  ['구매→품질', [37, 3]], ['자재→생산', [37, 48]], ['영업→설계', [32, 93]], ['서비스→설계', [70, 97]],
])
const routeName = (pair: Pair) => pair.from + '→' + pair.to
const routeKey = (pair: Pair) => JSON.stringify([pair.from, pair.to, pair.strength])

function caption(pair: Pair, model: DepartmentModel) {
  const label = (id: string) => {
    const doc = model.docs.get(id)!
    return doc.kind === 'design_change' ? 'ECN' : doc.label
  }
  const types = new Set(pair.links.map(l => label(l.source) + ' → ' + label(l.target)))
  const names = [...types]
  return names.length > 2 ? names[0] + ' 외 ' + (names.length - 1) + '종' : names.join(' · ')
}

function RouteButton({ pair, model, active, choose }: { model: DepartmentModel; pair: Pair; active?: boolean; choose: () => void }) {
  return <button type="button" className={'dm-pair ' + pair.strength} onClick={choose} aria-pressed={active}>
    <b style={tint(pair.from)}>{pair.from}</b><span aria-hidden="true">→</span>
    <b style={tint(pair.to)}>{pair.to}</b>
    <small>{pair.strength === 'weak' ? '확인 필요 · ' : ''}{reason(pair)}</small>
    <span className="dm-caption">{caption(pair, model)}</span>
  </button>
}

export function DepartmentMap({ model, progress, focus, onFocus, onDoc, selected, marks }: Props & {
  progress: Progress; selected?: string; marks: AnswerMarks | null
}) {
  const { departments, routes, docs } = model
  const drawn = new Set<string>()
  const extra = new Set<Pair>()
  const team = focus && 'team' in focus ? focus.team : undefined
  const chosen = focus && 'pair' in focus ? focus.pair : undefined
  const pairActive = (pair: Pair) => selected ? pair.links.some(l => [l.source, l.target].includes(selected))
    : chosen ? pair === chosen : !!team && (pair.from === team.name || pair.to === team.name)
  const active = routes.filter(pairActive)
  const linked = new Set(active.flatMap(p => p.links
    .filter(link => !selected || link.source === selected || link.target === selected)
    .flatMap(link => [link.source, link.target])))
  const lit = new Set(active.flatMap(p => [p.from, p.to]))
  if (selected) lit.add(docs.get(selected)?.dept ?? '')
  else if (team) lit.add(team.name)
  const button = (pair: Pair) => <RouteButton model={model} key={routeKey(pair)} pair={pair} active={pairActive(pair)} choose={() => onFocus({pair})} />
  // 정렬과 누락 표시로 문서의 줄이 바뀌어도 연결선은 해당 문서의 위치를 따라간다.
  const positions = new Map<string, {left:number; top:number; shown:Doc[][]}>()
  for (const [index, name] of teams.entries()) {
    const d = departments.get(name)
    if (!d) continue
    const left = index === 6 ? 780 : 15 + index % 3 * 255
    const top = index === 6 ? 148 : index < 3 ? 42 : 258
    const priority = (group: Doc[]) => group.some(x=>progress.byDoc.get(x.id)?.late) ? 4 : group.some(x => x.status === '불합격') ? 3 :
      ['material_request','work_order','sales_order','inspection_standard'].includes(group[0].kind) ? 1 : 0
    const groups = [...d.groups.values()].sort((a,b) => priority(b) - priority(a))
    const take = d.gaps.length ? 2 : 3
    const shown = groups.slice(0, take)
    const hidden = groups.slice(take).find(group => group.some(x => x.id === selected || marks?.ids.has(x.id) || linked.has(x.id)))
    if (hidden) shown[take - 1] = hidden
    positions.set(name, {left,top,shown})
  }
  function lane(pair: Pair) {
    const key = routeName(pair)
    const a = positions.get(pair.from), b = positions.get(pair.to)
    if (!a || !b) return
    if (lanes.has(key)) return lanes.get(key)
    const row = (position: typeof a, side: 'source'|'target') => {
      const ids = new Set(pair.links.map(l => l[side]))
      const ys = position.shown.flatMap((group, i) => group.some(doc => ids.has(doc.id)) ? [54 + 36*i] : [])
      return position.top + (ys.length ? (ys[0]+ys[ys.length-1])/2 : 20)
    }
    const start = row(a,'source'), end = row(b,'target')
    if (key === '영업→서비스') return 'M725 ' + start + ' Q780 ' + start + ' 821 302'
    if (!adjacent.has(key)) return
    const forward = a.left < b.left
    const left = a.left + (forward ? 200 : 0), right = b.left + (forward ? -5 : 205)
    const mid = (left + right) / 2
    return 'M' + left + ' ' + start + ' C' + mid + ' ' + start + ' ' + mid + ' ' + end + ' ' + right + ' ' + end
  }
  const paths = routes.flatMap(pair => {
    const key = routeName(pair)
    const path = lane(pair)
    if (!path || drawn.has(key)) { extra.add(pair); return [] }
    drawn.add(key)
    return [{pair,path}]
  })
  const card = (d: Department) => {
    const {left,top,shown} = positions.get(d.name)!
    const style = { ...tint(d.name), left: left / 10 + '%', top: top / 4.6 + '%' }
    const late = progress.late.filter(e => e.dept===d.name).length
    const picked = d.docs.some(doc => doc.id === selected || marks?.ids.has(doc.id)) || (!selected && team === d)
    return <section key={d.name} data-department={d.name} style={style}
      className={'dm-team' + (picked ? ' picked' : '') + (lit.size && !lit.has(d.name) && !picked ? ' quiet' : '')}>
      <button className="dm-team-name" onClick={() => onFocus({ team: d })} aria-label={d.name + ' 부서 상세'}>
        <b>{d.name}</b>{late > 0 && <strong className="dm-late">지연 {late}</strong>}<span>{d.count}건{d.groups.size > shown.length ? ' · 더보기' : ''} ›</span>
      </button>
      {shown.map(group => {
        const doc = group[0]
        const count = group.reduce((n, doc) => n + doc.count, 0)
        const fault = group.some(x => x.status === '불합격')
        const highlighted = group.some(x => x.id === selected || marks?.ids.has(x.id) || linked.has(x.id))
        const number = doc.reference || doc.numbers[0] || doc.number
        return <button key={doc.kind} className={'dm-kind' + (fault ? ' fault' : '')} aria-pressed={highlighted}
          title={group.map(x => x.reference ?? x.number).join(' · ')}
          onClick={() => group.length === 1 ? onDoc(doc.id) : onFocus({ team:d, kind:doc.kind })}>
          <span>{short(doc)}<em>{number}</em></span><small>{fault ? '불합격' : count > 1 ? count + '건' : '›'}</small>
        </button>
      })}
      {!!d.gaps.length && <button className="dm-gap" onClick={() => onFocus({ team:d })}>누락 {d.gaps.length}건 · {d.gaps[0].label}{d.gaps.length > 1 ? ' 외' : ''}</button>}
      {!d.count && !d.gaps.length && <p>조회된 문서 없음</p>}
    </section>
  }
  return <div className="dm-map">
    <div className="dm-key">
      <span>부서 이름이나 연결선을 눌러 다음 할 일을 확인하세요.</span>
      <b>ERP 기록</b><b className="weak">본문·AI 추정</b>
    </div>
    <div className="dm-chart">
      <svg viewBox="0 0 1000 460" preserveAspectRatio="none" aria-hidden="true">
        <defs>{['strong','weak','active'].map(id =>
          <marker key={id} id={'dm-' + id} markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto">
            <path d="M0 0 L7 4 L0 8Z" fill={id === 'weak' ? '#b97617' : id === 'active' ? '#154ccb' : '#547395'} />
          </marker>)}</defs>
        {paths.map(({pair,path}) => {
          const highlight = pairActive(pair)
          const color = highlight ? 'active' : pair.strength
          return <g key={routeKey(pair)} data-handoff={routeName(pair)}
            className={pair.strength + (highlight ? ' active' : lit.size ? ' quiet' : '')} onClick={() => onFocus({pair})}>
            <title>{routeName(pair)} · {reason(pair)}</title>
            <path className="dm-wire" d={path} markerEnd={'url(#dm-' + color + ')'} />
            <path d={path} className="dm-hit" />
          </g>
        })}
      </svg>
      {paths.map(({pair}) => {
        const position = labelPosition.get(routeName(pair))
        return position && <button key={routeKey(pair)} onClick={() => onFocus({pair})}
          style={{left:position[0] + '%',top:position[1] + '%'}}
          className={'dm-path-label ' + pair.strength + (lit.size && !pairActive(pair) ? ' quiet' : '')}>
          {pair.from === '자재' ? reason(pair) : caption(pair, model)}
        </button>
      })}
      {teams.map(name => departments.get(name)).map(d => d && card(d))}
    </div>
    <div className="dm-mobile">
      {[...departments.values()].map(d => <button key={d.name} style={tint(d.name)} aria-pressed={team === d || d.docs.some(x => x.id === selected)} onClick={() => onFocus({team:d})}>
        <b>{d.name} · {d.count}건</b>{!!d.gaps.length && <small>누락 {d.gaps.length}</small>}
      </button>)}
      {routes.map(button)}
    </div>
    <div className="dm-extra">
      {[...departments.values()].filter(d => !teams.includes(d.name)).map(d =>
        <button key={d.name} onClick={() => onFocus({team:d})}>{d.name} · {d.count}건 ›</button>)}
      {[...extra].map(button)}
    </div>
    {!routes.length && <p className="dm-note">조회된 문서에서 부서 간 연결을 확인할 수 없습니다.</p>}
    <div className="dm-foot">화살표는 문서의 참조 방향을 표시합니다. 품번 연결만으로 설계 변경의 생산 적용을 판단할 수 없습니다.</div>
  </div>
}

export function DepartmentDetails({ flow, model, focus, onFocus, onDoc, source }: Props & { source: Source | null }) {
  const {docs, routes} = model
  const team = focus && 'team' in focus ? focus.team : undefined
  const pair = focus && 'pair' in focus ? focus.pair : undefined
  const kind = focus && 'kind' in focus ? focus.kind : undefined
  const jump = (id: string) => {
    const doc = docs.get(id)
    return doc ? <button className="dm-jump" style={tint(doc.dept)} onClick={() => onDoc(id)}>
      <strong>{doc.dept} · {doc.label}</strong>
      <span>{doc.reference || doc.number}</span>
    </button> : id === material && <span>자재 LOT · {flow.lot}</span>
  }
  const connection = (l: Link, i: number) => <div className="dm-link" key={i}>
    {jump(l.source)}
    <small className={l.strength}>↓ {via(l)}{l.strength === 'weak' && ' · 확인 필요'}</small>
    {jump(l.target)}
  </div>
  const group = (title: string, list: Pair[]) => list.length > 0 && <>
    <h4>{title}</h4>
    {list.map(p => <RouteButton model={model} key={routeKey(p)} pair={p} choose={() => onFocus({pair:p})}/>)}
  </>
  const task = team && source === 'live' ? caseTeam(team.name) : undefined
  const title = pair ? pair.from + ' → ' + pair.to : team ? team.name + ' 부서' : '부서 간 문서 연결'
  return <aside id="flow-inspector" className={'overview-panel flow-inspector dm-details' + (focus ? ' active' : '')} aria-label="부서별 연결 정보">
    <header><h3>{title}</h3>
      {focus && <button className="inspect-close" aria-label="부서 선택 해제" onClick={() => onFocus(null)}>×</button>}
    </header>
    <div className="inspect-body" key={(pair ? routeKey(pair) : title) + (kind || '')}>
      {!focus && <>
        <p>부서 이름이나 연결선을 누르면 관련 문서와 누락 항목, 다음 할 일을 볼 수 있습니다.</p>
        {group('ERP 기록으로 연결', routes.filter(p => p.strength === 'strong'))}
        {group('확인이 필요한 연결', routes.filter(p => p.strength === 'weak'))}
        {!routes.length && <p>확인된 부서 간 기록이 없습니다.</p>}
      </>}
      {task && <a className="wc-open" href={caseLink(task)}>{task} 업무 문서에서 시작 →</a>}
      {focus && <DepartmentBrief key={flow.lot + source} flow={flow} source={source} team={team} pair={pair} onDoc={onDoc} />}
      {pair && pair.links.map(connection)}
      {team && <>
        {kind && <h4>{team.groups.get(kind)?.[0].label}</h4>}
        {kind && team.groups.get(kind)?.map(d => <div key={d.id}>{jump(d.id)}</div>)}
        {group('이전 부서', routes.filter(p => p.to === team.name))}
        {group('다음 부서', routes.filter(p => p.from === team.name))}
        {!kind && <><h4>부서 문서 · {team.count}건</h4>
          {team.docs.map(d => <div key={d.id}>{jump(d.id)}</div>)}</>}
        {team.internal.length > 0 && <><h4>부서 안에서 이어진 문서</h4>{team.internal.map(connection)}</>}
        {team.lotLinks.length > 0 && <><h4>자재와 연결된 문서</h4>{team.lotLinks.map(connection)}</>}
      </>}
    </div>
  </aside>
}
