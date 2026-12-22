import { useId, useMemo, useState } from 'react'
import type { Props } from './FlowSpace'
import { groupImpact, entryPage, summarizeSpace, type Model } from './spaceGroups'
import { center, type Area, type Block } from './spaceModel'
import { home, projector } from './spaceProjection'
import { useCamera } from './useSpaceCamera'

const red = '#ff8796', amber = '#ffd28a', cyan = '#53ecff'

export default function DepartmentSummary({ model, failure, marks, onDoc, onNode, onChangePin, onPin, pinned, onStage, back }: Props & { model: Model; back: () => void }) {
  const cam = useCamera()
  const { width, height } = cam.size
  const { areas, entries, links } = useMemo(() => summarizeSpace(model), [model])
  const impact = useMemo(() => groupImpact(model, failure?.id, pinned), [model, failure?.id, pinned])
  const restricted = impact.steps.some(s => s.ids.some(id => model.trace.nodes.some(n => n.id === id && n.shipping_status === 'restricted')))
  const answerAreas=new Set(areas.filter(z=>z.blocks.some(b=>marks?.ids.has(b.id))).map(z=>z.key))
  const answerEdges=new Set(marks ? model.edges.filter(e=>marks.ids.has(e.source)&&marks.ids.has(e.target))
    .map(e=>model.byId.get(e.source)?.area+':'+model.byId.get(e.target)?.area) : [])
  const [area, setArea] = useState<Area>()
  const [dept, setDept] = useState('')
  const [term, setTerm] = useState('')
  const [alerts, setAlerts] = useState(false)
  const [page, setPage] = useState(0)
  const [marked, setMarked] = useState('')
  const marker = useId()
  const map = projector(cam.view, width, height, areas.map(a => a.key))
  const chosen = areas.find(z => z.key===area)
  const result = useMemo(() => entryPage(entries, area, dept, term, alerts, page), [entries, area, dept, term, alerts, page])
  const touching = links.filter(e => e.source===area || e.target===area)
  const pick = (key?: Area) => { setArea(key === area ? undefined : key); setPage(0); setDept(''); setTerm(''); setAlerts(false) }
  const open = (b: Block, number: string) => {
    setMarked(b.id+number)
    if (b.doc) onDoc(b.id,number || undefined)
    else if (onPin) onPin(pinned === b.id ? null : b.id)
    else if (b.kind === 'supplier') { onChangePin(b.id); onStage('supplier') }
    else { if (pinned) onChangePin(b.id); onNode(b.id) }
  }
  const group = areas.map((z,i) => {
    const c = center(z.key)
    const point = map.project(c)
    const height = 10 + Math.min(5, Math.ceil(Math.log2(1 + z.docs))) * 6
    const box = map.box({...c,y:-12},158,height)
    const count = z.docs ? z.docs+'건' : z.blocks.length+'개'
    return { ...z, box, point, count, index:i+1 }
  })
  const index = new Map(group.map(z => [z.key,z]))
  const narrow = width < 570 || group.some((z,i) => group.slice(i+1).some(other =>
    Math.abs(z.point.x-other.point.x)<122 && Math.abs(z.point.y-other.point.y)<52))
  return <div className="space department-view">
    <div className="space-tools">
      <button onClick={back}>← 개별 3D 보기</button>
      <b>부서 요약</b><span>문서 {group.reduce((n,z)=>n+z.docs,0)}건 · 업무 영역 {group.length}개</span>
      <div className="space-camera">
        <button aria-pressed={cam.pan} onClick={()=>cam.setPan(!cam.pan)}>이동</button>
        <button aria-label="요약 축소" onClick={()=>cam.zoom(1/1.2)}>−</button>
        <button aria-label="요약 확대" onClick={()=>cam.zoom(1.2)}>＋</button>
        <button onClick={()=>{cam.setView(home);cam.setPan(false)}}>시점 초기화</button>
      </div>
    </div>
    {pinned && <div className="space-pin">경로 고정 · {model.byId.get(pinned)?.title}
      <button onClick={()=>onChangePin(null)}>고정 해제 ×</button></div>}
    {impact.steps.length > 0 && <div className="department-impact" aria-label="확인된 영향 경로">
      {impact.steps.map(s => <span key={s.column}>{s.name} <b>{s.ids.length===1
        ? model.byId.get(s.ids[0])?.doc?.number || model.byId.get(s.ids[0])?.title
        : s.ids.length+(s.name==='완제품'?'대':s.name==='출하 고객'?'곳':'개')}
        </b></span>)}
      {impact.shipped > 0 && <span>출하 확인 <b>{impact.shipped}건</b></span>}
      {restricted && <span>출하 조회 제한</span>}
      {!restricted && impact.steps[impact.steps.length-1]?.name === '완제품' && <span>출하 연결 미확인</span>}
    </div>}
    <div className="space-frame department-frame" ref={cam.frame}>
      <svg width="100%" height="100%" role="group" aria-label="부서별 3D 문서 묶음"
        onPointerDown={cam.start} onPointerMove={cam.move} onPointerUp={cam.stop} onPointerCancel={cam.stop}>
        <defs><marker id={marker} markerUnits="userSpaceOnUse" viewBox="0 0 6 6" markerWidth="10" markerHeight="10" refX="5" refY="3" orient="auto">
          <path d="M0 0L6 3L0 6Z" fill="#bde9ff" /></marker></defs>
        {group.map(z => <polygon key={z.key} points={map.box({...center(z.key),y:-24},199,2).top}
          stroke={z.color} strokeOpacity=".47" fill={z.color} fillOpacity=".06" />)}
        {links.filter(e=>e.source!==e.target).map(e=>{
          const a=index.get(e.source)!.point, b=index.get(e.target)!.point
          const lit=marks ? answerEdges.has(e.source+':'+e.target) : !area || area===e.source || area===e.target
          const affected=impact.paths.has(e.source+':'+e.target)
          const weak=!e.strong && !e.trace
          const d=Math.max(1,Math.hypot(b.x-a.x,b.y-a.y))
          const tx=(b.x-a.x)/d, ty=(b.y-a.y)/d
          const gap=Math.min(d*.45,Math.min((narrow?22:59)/Math.max(.001,Math.abs(tx)),
            (narrow?14:24)/Math.max(.001,Math.abs(ty)))+4)
          return <path key={e.source+e.target} opacity={lit ? 1 : .12} data-impact={affected || undefined} fill="none"
            d={['M',a.x+tx*gap,a.y+ty*gap,'Q',(a.x+b.x)/2-ty*21,(a.y+b.y)/2+tx*21,b.x-tx*gap,b.y-ty*gap].join(' ')}
            data-answer={marks && lit || undefined} stroke={marks && lit ? "#52f3ce" : affected?red:weak?amber:e.trace?cyan:'#aac7ff'} strokeWidth={affected ? 3.1 : area && lit ? 2.6:1.6}
            strokeDasharray={weak?'5 5':undefined} markerEnd={'url(#'+marker+')'} />
        })}
        {[...group].sort((a,b)=>a.point.depth-b.point.depth).map(z=>{
          const color=answerAreas.has(z.key)?"#52f3ce":z.issues||z.overdue?red:z.pending?amber:z.color
          const w=narrow?44:118, h=narrow?28:48
          const lit=marks ? answerAreas.has(z.key) : !area || z.key===area || touching.some(e=>e.source===z.key||e.target===z.key)
          return <g key={z.key} data-block={z.key} data-answer={marks && lit || undefined} role="button" tabIndex={0} aria-pressed={area===z.key}
            data-late={z.overdue || undefined} aria-label={z.title+' · '+z.count+(z.overdue?' · 지연 '+z.overdue:'')} opacity={lit?1:.45}
            onClick={()=>{ if(!cam.moved.current) pick(z.key) }}
            onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();pick(z.key)}}}>
            {impact.areas.has(z.key) && <polygon points={z.box.top} fill="none" stroke={red} strokeWidth="2.5"/>}
            <g fill={color} stroke={color} strokeLinejoin="round" strokeWidth={area===z.key?2.5:1}>
              <polygon points={z.box.left} fillOpacity=".35"/><polygon points={z.box.right} fillOpacity=".21"/>
              <polygon points={z.box.top} fillOpacity=".29"/>
            </g>
            <g transform={'translate('+z.point.x+' '+z.point.y+')'} textAnchor="middle">
              <rect x={-w/2} y={-h/2} width={w} height={h} rx="8" fill="#0b1529" stroke={area===z.key?'white':color}/>
              <text y={narrow?5:-4} fontSize="13" fontWeight="700" fill="#fff">{narrow?z.index:z.title}</text>
              {!narrow && <text y="14" fill={color} fontSize="12">{z.count}{z.overdue?' · 지연 '+z.overdue:z.issues?' · 이상 '+z.issues:z.pending?' · 확인 '+z.pending:''}</text>}
            </g>
          </g>
        })}
      </svg>
    </div>
    <div className="department-key"><span>실선 · 직접 연결</span><span>점선 · 간접 연결</span>
      {impact.steps.length>0 && <span style={{color:red}}>분홍색 · 확인할 영향 경로</span>}
    </div>
    <div className="department-chips">
      <button aria-pressed={!area} onClick={()=>pick()}>전 영역</button>
      {group.map(z=><button key={z.key} aria-pressed={area===z.key} onClick={()=>pick(z.key)}>
        <b style={{color:z.issues?red:z.color}}>{z.index}</b> {z.title} · {z.count}{!!z.overdue && ' · 지연 '+z.overdue}</button>)}
    </div>
    {chosen && <div className="department-links">
      <b>{chosen.title}</b>
      {!touching.length && ' 연결 근거 없음'}
      {touching.map(e=>{
        const target=e.source===area?e.target:e.source
        return <button key={e.source+e.target} onClick={()=>pick(target)}>
          {e.source===e.target?'영역 내부':(e.source===area?'→ ':'← ')+index.get(target)?.title}
          <small>{[e.strong && '강한 '+e.strong,e.weak && '약한 '+e.weak,e.trace && '추적 '+e.trace].filter(Boolean).join(' · ')}</small>
        </button>
      })}
    </div>}
    <div className="department-directory">
      <div className="space-tools">
        <input type="search" aria-label="부서 요약 검색" placeholder="번호·업무 검색" value={term} onChange={e=>{setTerm(e.target.value);setPage(0)}} />
        <select aria-label="요약 부서 필터" value={dept} onChange={e=>{setDept(e.target.value);setPage(0)}}>
          <option value="">전체 부서</option>
          {[...new Set((chosen?[chosen]:areas).flatMap(z=>z.departments))].map(d=><option key={d}>{d}</option>)}
        </select>
        <button aria-pressed={alerts} onClick={()=>{setAlerts(!alerts);setPage(0)}}>이상·확인 대상</button>
        <span role="status">문서·추적 항목 {result.count}개</span>
        <div className="space-camera"><button disabled={!result.current} onClick={()=>setPage(result.current-1)}>이전</button>
          {result.current+1} / {result.pages}
          <button disabled={result.current+1===result.pages} onClick={()=>setPage(result.current+1)}>다음</button>
        </div>
      </div>
      <div className="department-list">{result.rows.map(({block:b,number,title})=>
        <button key={b.id+':'+number} data-answer={marks && (b.doc?marks.documents.some(d=>d.id===b.id && (d.number===number || d.number===b.doc?.number)):marks.ids.has(b.id)) || undefined}
          aria-pressed={marked===b.id+number || pinned===b.id} onClick={()=>open(b, number)}>
          <small style={{color:b.status==='issue'?red:b.status==='attention'?amber:index.get(b.area)?.color}}>
            {b.dept} · {b.doc?b.title:b.detail}{b.doc?.status?' · '+b.doc.status:''}</small>
          <strong>{title}</strong>
        </button>)}</div>
      {!result.count && <p>해당 조건에 맞는 항목이 없습니다.</p>}
    </div>
  </div>
}
