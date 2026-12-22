import { useEffect, useId, useMemo, useState } from 'react'
import { useCamera } from './useSpaceCamera'
import DepartmentSummary from './DepartmentSummary'
import type { Model } from './spaceGroups'
import type { TraceProps } from './FlowTrace'
import { traceLayout } from './traceLayout'
import { buildSpace, center, type Block, type Area } from './spaceModel'
import { home, projector } from './spaceProjection'
import { arrangeLabels, caption } from './spaceLabels'
import { impactStages, impactWire, positionImpact } from './spaceImpact'
import { labelWires } from './spaceWires'
import { useImpactPlayback } from './useImpactPlayback'
import './flow-space.css'

export type Props = TraceProps & {
  selectedDoc?: string
  onChangePin: (id: string | null) => void
}

const clamp = (n: number, a: number, b: number) => Math.max(a, Math.min(b, n))
const grid = Array.from({ length: 45 }, (_, i) => (i - 22) * 44)
const red = '#ff6275', cyan = '#50deff', amber = '#ffc05d', green = '#42df99'

export default function FlowSpace(props: Props) {
  const model = useMemo(() => buildSpace(props.flow, props.progress), [props.flow, props.progress])
  const [group, setGroup] = useState(() => model.blocks.length > 72 || props.flow.summary.docs > 100)
  return group
    ? <DepartmentSummary {...props} model={model} back={() => setGroup(false)} />
    : <IndividualSpace {...props} model={model} summarize={() => setGroup(true)} />
}

function IndividualSpace({ flow, failure, marks, onDoc, onNode, onPin, pinned, selection,
  selectedDoc, onChangePin, onStage, model, summarize }: Props & {model: Model; summarize: () => void}) {
  const { zones, blocks, edges, trace, byId, lotId } = model
  const cam = useCamera()
  const { width, height } = cam.size
  const [names, setNames] = useState(true)
  const camera = useMemo(() => projector(cam.view, width, height, zones.map(z => z.key)), [cam.view, width, height, zones])
  const { project, mid, box, scale } = camera
  const marker = useId()
  const [hover, setHover] = useState<string>()
  const [query, setQuery] = useState('')
  const [dept, setDept] = useState('')
  const plan = useMemo(() => {
    const base=impactStages(model, failure?.id)
    if (!base || (!marks && !selectedDoc)) return base
    // 영향 경로 레이어에 없는 전표는 별도 열에 표시한다. 새 출하 연결을 만들지 않는다.
    const extra=blocks.filter(b=>b.kind==='doc' && (marks ? marks.ids.has(b.id) : selectedDoc===b.id) && !base.ids.has(b.id))
    if (!extra.length) return base
    const rows=new Map(base.rows)
    const tallest=Math.max(base.tallest,extra.length)
    extra.forEach((b,i)=>rows.set(b.id,(i+.5)*tallest/extra.length-.5))
    return {...base,rows,tallest,ids:new Set([...base.ids,...extra.map(b=>b.id)]),
      stages:[...base.stages,{name:marks?'답변 문서':'선택 문서',blocks:extra}]}
  },[model,failure?.id,marks,blocks,selectedDoc])
  const [layer, setLayer] = useState<'all' | 'trace' | 'doc'>(plan?.issue ? 'trace' : 'all')
  const impact = layer === 'trace' && plan ? positionImpact(plan, width, height, cam.view) : null
  const [area, setArea] = useState<Area>()
  const [searching, setSearching] = useState(false)
  const term = query.trim().toLowerCase()
  const slip = (b: Block) => layer === 'doc' ? b.production : undefined
  const title = (b: Block) => slip(b)?.number ?? b.title
  const detail = (b: Block) => slip(b) ? '생산 실적 · ' + b.title : b.detail
  const matches = (b: Block) => (!dept || b.dept === dept) && (!area || b.area === area)
    && (!term || b.search.toLowerCase().includes(term))
    && (layer === 'all' || (layer === 'trace' ? (plan?.ids.has(b.id) ?? b.kind !== 'doc') : !!slip(b) || b.kind === 'doc'))
  const found = blocks.filter(matches).sort((a,b) =>
    Number(title(b).toLowerCase() === term) - Number(title(a).toLowerCase() === term))
  const filtered = !!(dept || area || term || layer === 'doc')
  const resetFilters = () => { setQuery(''); setDept(''); setArea(undefined); setLayer('all'); setSearching(false) }
  const preview = hover && byId.get(hover)
  const selected = pinned || selection
  const playback = useImpactPlayback(impact && !marks ? plan : null, selected)
  const step = playback.step
  const path = selected || (!step && preview && preview.kind !== 'doc' && !slip(preview) ? preview.id : null)
  const clockKey = (selected ?? '') + '/' + playback.index
  const { pathNode: inPath, pathEdge } = traceLayout(trace, path)
  const focusDoc = !impact && !path && (preview && preview.kind === 'doc' ? preview.id : selectedDoc)
  const neighbors = new Set<string>()
  if (focusDoc) {
    neighbors.add(focusDoc)
    for (const e of edges) {
      if (e.source === focusDoc) neighbors.add(e.target)
      if (e.target === focusDoc) neighbors.add(e.source)
    }
  }
  const affected = traceLayout(trace, failure ? lotId ?? null : null).related
  const destinations = trace.nodes.filter(n => n.kind === 'customer' && (!path || inPath(n.id)))
  const destination = destinations.length ? destinations[0].label + (destinations.length > 1 ? ' 외 ' + (destinations.length-1) + '곳' : '') : '출하 고객 미확인'
  const highlight = (b: Block) => {
    if (marks) return marks.ids.has(b.id)
    if (filtered && !matches(b)) return false
    if (filtered && (layer !== 'trace' || !path)) return true
    if (path) return inPath(b.id) || (b.id === failure?.id && !!lotId && inPath(lotId))
    if (focusDoc) return neighbors.has(b.id)
    return true
  }
  const choose = (b: Block) => {
    setSearching(false)
    setHover(undefined)
    const record = slip(b)
    if (filtered && b.kind !== 'doc' && !record) resetFilters()
    if (record) onDoc(record.docId, record.number)
    else if (b.kind === 'doc') {
      const refs=marks?.documents.filter(d=>d.id===b.id)
      const exact=refs?.length===1 && b.doc?.numbers.includes(refs[0].number) ? refs[0].number : undefined
      onDoc(b.id, exact ?? b.doc?.numbers.find(n=>n.toLowerCase()===term))
    }
    else if (onPin) onPin(b.id === pinned ? null : b.id)
    else if (b.kind === 'supplier') { onChangePin(b.id); onStage('supplier') }
    else {
      if (pinned) onChangePin(b.id)
      onNode(b.id)
    }
  }
  const layout = useMemo(() => layer !== 'trace' && names && width >= 540 ? arrangeLabels(zones, camera, width, height, layer === 'doc',
    cam.view.zoom <= 1 && !cam.view.dx && !cam.view.dy) : null, [names, width, height, layer, cam.view, zones, camera])
  const numbered = names && !layout && !impact
  const numbers = new Map(blocks.map((b,i) => [b.id, i+1]))
  const visible = impact ? blocks.filter(b => impact.items.has(b.id)) : blocks
  const positions = new Map(visible.map(b => [b.id, impact?.items.get(b.id)?.point ?? layout?.items.get(b.id)?.point ?? mid(b)]))
  const sorted = [...visible].sort((a,b) => positions.get(a.id)!.depth - positions.get(b.id)!.depth)
  const wires = useMemo(() => {
    if (!layout) return null
    const route = labelWires(layout)
    return edges.map(e => route(e.source,e.target))
  }, [layout, edges])
  const routes = (impact && plan ? plan.edges : edges).flatMap((e,index) => {
    const a = positions.get(e.source), b = positions.get(e.target)
    if (!a || !b) return []
    const isTrace = e.kind === 'trace'
    const issue = e.source === failure?.id && e.target === lotId
    const onPath = marks ? marks.ids.has(e.source) && marks.ids.has(e.target) : path && isTrace && pathEdge(e.source, e.target)
    const lit = (!isTrace || !path || onPath) && highlight(byId.get(e.source)!) && highlight(byId.get(e.target)!)
    const hot = isTrace && !!failure && affected.has(e.target) && e.target !== lotId
    const color = issue ? red : isTrace ? onPath ? cyan : hot ? red : '#8fcfff' :
      e.kind === 'weak' ? amber : '#a6bfdb'
    if (impact) {
      const offset = plan?.issue && model.suppliers.length && e.target === lotId ? (issue ? -1 : 1) : 0
      const wire = impactWire(impact.items.get(e.source)!, impact.items.get(e.target)!, offset)
      return [{ ...wire, id:e.source+'>'+e.target, lit, main:true, color, stroke:onPath ? 3 : 2.2,
        dashed:e.kind === 'weak', arrow:lit }]
    }
    const routed = wires?.[index]
    if (routed) return [{ ...routed, id:e.source+'>'+e.target, lit, main:isTrace || issue, color,
      stroke:isTrace || issue ? onPath ? 2.5 : 1.9 : 1.2, dashed:e.kind === 'weak',
      arrow:routed.arrow && lit && (isTrace || issue) }]
    const depth = Math.min(34, Math.hypot(b.x-a.x,b.y-a.y)*.14)
    // 같은 열의 위아래 큐브는 이름표 반대쪽으로 선을 빼서 연결이 가려지지 않게 한다.
    const bend = layout && Math.abs(a.x-b.x) < 45 ? Math.min(68, Math.abs(a.y-b.y)*.65) : 0
    const x = (a.x + b.x)/2 - bend, y = (a.y + b.y)/2 - depth
    const d = 'M' + a.x + ',' + a.y + ' Q' + x + ',' + y + ' ' + b.x + ',' + b.y
    const angle = Math.atan2(b.y-a.y,b.x-a.x)*180/Math.PI
    const main = isTrace || issue
    const stroke = main ? onPath ? 3 : 2.3 : 1.4
    return [{ id: e.source + '>' + e.target, lit, main, color, d, stroke,
      dashed: e.kind === 'weak', arrow: main && lit && Math.hypot(b.x-a.x,b.y-a.y) > 55,
      transform: 'translate(' + (x+bend/2) + ' ' + (y+depth/2) + ') rotate(' + angle + ')' }]
  }).sort((a,b) => Number(a.lit)-Number(b.lit) || Number(a.main)-Number(b.main))
  const pin = pinned ? byId.get(pinned) : undefined
  const tip = preview && positions.get(preview.id)
  useEffect(() => { setHover(undefined) }, [cam.view])
  const mini = layout?.compact ?? (scale < .68)
  // 작은 화면에서 이름표가 다른 구역의 큐브를 덮지 않도록 가장 가까운 빈 곳을 찾는다.
  const occupied = visible.map(b => {
    const p = positions.get(b.id)!
    return { x: p.x, y: p.y, w: b.size * scale * .58, h: b.size * scale * .65 }
  })
  const labels = impact ? [] : layout?.headers ?? zones.flatMap(z => {
    const p = project(center(z.key))
    if (p.x < 0 || p.x > width || p.y < 0 || p.y > height) return []
    const w = mini ? (z.title.length * 11 + 22) / 2 : (z.title.length * 13 + z.detail.length * 10 + 34) / 2
    const h = mini ? 11 : 15
    const left = clamp(p.x, w + 2, width - w - 2)
    const top = Math.min(...z.blocks.map(b => mid(b).y - b.size * scale * .77)) - h - 5
    let best: { x:number; y:number; cost:number } | undefined
    for (const offset of [0, -16, 16, -32, 32, -52, 52, -78, 78]) {
      const x = clamp(left + offset, w + 2, width - w - 2)
      for (let i=0; i<=32; i++) {
        const y = clamp(top + (i%2 ? -1 : 1)*Math.ceil(i/2)*7, h + 3, height - h - 3)
        const cost = Math.hypot(left-x,top-y)
        if (best && cost >= best.cost) continue
        if (!occupied.some(r => Math.abs(r.x-x) < r.w+w+1 && Math.abs(r.y-y) < r.h+h+1)) best = { x,y,cost }
      }
      if (best?.cost === 0) break
    }
    if (!best) return []
    occupied.push({ x: best.x, y: best.y, w, h })
    return [{ ...best, z, p }]
  })
  return <div className="space" data-paused={playback.paused || undefined}>
    <div className="space-tools" data-path-only="">
      <div className="space-search" onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setSearching(false) }}>
        <input type="search" value={query} placeholder="문서·시리얼 검색" aria-label="3D 노드 검색"
          onChange={e => { if (impact) setLayer('all'); setQuery(e.target.value); setSearching(true) }} onFocus={() => setSearching(true)}
          onKeyDown={e => {
            if (e.nativeEvent.isComposing) return
            if (e.key === 'Enter' && term && found.length) choose(found[0])
            if (e.key === 'Escape') { e.preventDefault(); setSearching(false); setQuery('') }
          }} />
        {searching && term && <div className="space-found">
          {!found.length && <p>일치하는 항목이 없습니다.</p>}
          {found.length > 50 && <p>{found.length}개 중 앞 50개 표시 · 검색어를 더 입력하세요.</p>}
          {found.slice(0,50).map(b => <button key={b.id} onClick={() => choose(b)}>{title(b)}<small>{detail(b)}</small></button>)}
        </div>}
      </div>
      <select value={dept} aria-label="3D 부서 필터" onChange={e => { if (impact) setLayer('all'); setDept(e.target.value); setArea(undefined) }}>
        <option value="">전체 부서</option>
        {[...new Set(blocks.map(b => b.dept))].map(d => <option key={d}>{d}</option>)}
      </select>
      <div className="space-layers" role="group" aria-label="연결 표시">
        <button onClick={summarize} aria-label="부서 요약">부서 요약</button>
        {(['all','trace','doc'] as const).map((l,i) => <button key={l} aria-pressed={l === layer}
          onClick={() => { resetFilters(); setLayer(l); cam.setView(home); cam.setPan(false) }}>{['전체','영향 경로','문서'][i]}</button>)}
      </div>
      {filtered && <button onClick={resetFilters}>필터 해제 · {found.length}개 ×</button>}
      <button className="space-names" aria-pressed={names} title="문서명과 제품 번호 표시 전환"
        onClick={() => setNames(v => !v)}>이름표</button>
      <div className="space-camera">
        <button aria-pressed={cam.pan} title="드래그로 이동 (Shift)" onClick={() => cam.setPan(!cam.pan)}>이동</button>
        <button aria-label="3D 축소" onClick={() => cam.zoom(1/1.2)}>−</button>
        <button aria-label="3D 확대" onClick={() => cam.zoom(1.2)}>＋</button>
        <button title="회전·이동·확대 초기화" onClick={() => { cam.setView(home); cam.setPan(false) }}>시점 초기화</button>
      </div>
    </div>
    {pin && <div className="space-pin"><strong>경로 고정</strong> {pin.title}
      {pin.kind !== 'customer' && ' → ' + destination}
      <button onClick={() => onChangePin(null)}>고정 해제 ×</button></div>}
    {playback.steps.length > 0 && <div className="impact-player" data-path-only="" role="group" aria-label="영향 경로 애니메이션">
      <button className="impact-play" onClick={playback.toggle}>
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" fill="currentColor">
          <path d={playback.mode === 'playing' ? 'M3 2h4v12H3zM9 2h4v12H9z' : 'M4 1l10 7-10 7z'} />
        </svg>
        {playback.mode === 'playing' ? '일시정지' : playback.mode === 'paused' ? '이어서 재생' :
          playback.mode === 'done' ? '다시 재생' : '경로 재생'}
      </button>
      <button className="impact-stop" aria-label="재생 정지" title="재생 정지" disabled={!step} onClick={playback.stop}>
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><rect x="3" y="3" width="10" height="10" rx="1" fill="currentColor"/></svg>
      </button>
      <div className="impact-meter" aria-hidden="true">
        {playback.steps.map((s,i) => <span key={s.column} className={playback.mode === 'done' || i < playback.index ? 'passed' : ''}>
          {step === s && <i key={clockKey} onAnimationEnd={playback.advance} />}
        </span>)}
      </div>
      <span className="impact-now" role="status">
        {step ? <><b>{playback.index+1} / {playback.steps.length}</b> {step.name}</> :
          playback.mode === 'done' ? '경로 확인 완료' : '영향 경로'}
      </span>
    </div>}
    <div ref={cam.frame} style={impact ? { minHeight: Math.max(378, (plan?.tallest ?? 0)*(impact.small ? 64 : 63) + 84) } : undefined}
      className={'space-frame' + (impact ? ' impact-frame' : '') + (names ? ' named' : '') + (cam.pan ? ' pan' : '')}>
      <svg width="100%" height="100%" role="group" aria-label="3D 업무 흐름" tabIndex={0}
        onPointerDown={cam.start} onPointerMove={cam.move} onPointerUp={cam.stop} onPointerCancel={cam.stop}
        onKeyDown={e => {
          if (e.target !== e.currentTarget) return
          const dx = Number(e.key === 'ArrowRight') - Number(e.key === 'ArrowLeft')
          const dy = Number(e.key === 'ArrowDown') - Number(e.key === 'ArrowUp')
          if (!dx && !dy) return
          e.preventDefault()
          cam.setView(v => cam.pan || e.shiftKey ? { ...v, dx: v.dx + dx*25, dy: v.dy + dy*25 } :
            { ...v, yaw: v.yaw + dx*10, elevation: clamp(v.elevation + dy*6,21,75) })
        }}>
        <defs>
          <radialGradient id={marker}>
            <stop stopColor="white" stopOpacity=".48" /><stop offset="1" stopColor="white" stopOpacity="0" />
          </radialGradient>
        </defs>
        <g stroke="#6182b5" opacity=".14" pointerEvents="none">
          {grid.map(i => {
            const line = (x: number,z: number) => {
              const p = project({x,y:-22,z})
              return p.x + ',' + p.y
            }
            return <path key={i} d={'M'+line(i,-1100)+' L'+line(i,1100)+' M'+line(-1100,i)+' L'+line(1100,i)} />
          })}
        </g>
        {impact && <g pointerEvents="none" className="impact-columns">
          {impact.headers.map(({name,x},i) => <g key={i} className={step?.column === i ? 'current-column' : undefined}>
            {i > 0 && <path stroke="#617ea4" strokeDasharray="3 6" opacity=".27"
              d={'M' + (x-impact.pitch*cam.view.zoom/2) + ' 42 V' + height} />}
            <text textAnchor="middle" x={x} y={26} fontSize={Math.min(14,impact.font+1)}
              fontWeight="650" fill={i === 0 && plan?.issue ? '#ff99a4' : '#e0edff'}>
              {!impact.small && <tspan fill={i === 0 && plan?.issue ? '#ff8594' : '#7eaada'}>{'0'+(i+1)+'  '}</tspan>}{name}
            </text>
          </g>)}
        </g>}
        {!impact && zones.map(z => {
          const c = center(z.key)
          const shape = box({ ...c, y: -22 }, 193, 22)
          const active = z.blocks.some(highlight)
          return <g key={z.key} fill={z.color} stroke={z.color} strokeLinejoin="round" pointerEvents="none"
            opacity={active ? 1 : .36} strokeWidth={area === z.key ? 2 : 1.1}>
            <polygon points={shape.left} fillOpacity=".15" strokeOpacity=".7" />
            <polygon points={shape.right} fillOpacity=".09" strokeOpacity=".7" />
            <polygon points={shape.top} fillOpacity=".13" />
          </g>
        })}
        <g fill="none" pointerEvents="none">
          {routes.map((r,i) => <g key={r.id+i} opacity={r.lit ? r.main || focusDoc ? 1 : .65 : .13}
            data-wire={r.id} data-answer={marks && r.lit || undefined} data-phase={playback.phase(r.id,'wires')} stroke={r.color} strokeLinejoin="round" strokeLinecap="round">
            {r.lit && r.main && <path d={r.d} strokeWidth="8" opacity=".13" />}
            <path d={r.d} strokeWidth={r.stroke} strokeDasharray={r.dashed ? '5 5' : undefined} />
            {r.arrow && <path d="M-4 -4L2 0L-4 4" transform={r.transform} strokeWidth="2.6" />}
          </g>)}
        </g>
        {step && <g key={clockKey} className="impact-travel" fill="none" pointerEvents="none" strokeLinecap="round">
          {routes.filter(r => step.wires.includes(r.id)).map(r => <g key={r.id} data-travel={r.id}>
            {!r.dashed && <path className="impact-tail" d={r.d} pathLength="1" stroke={r.color} strokeWidth="3" />}
            <path className="impact-ray" d={r.d} pathLength="1" stroke="#ffe696" strokeWidth="4" />
            <path className="impact-spark" d={r.d} pathLength="1" stroke="white" strokeWidth="6" />
          </g>)}
        </g>}
        {sorted.map(b => {
          const p = positions.get(b.id)!
          const place = impact?.items.get(b.id)
          const tag = layout?.items.get(b.id)
          const size = place ? place.side / scale : tag ? tag.side / scale : b.size
          const shape = box(b, size, size, place?.point ?? tag?.point)
          const base = place && box(b,size*1.45,size*.19,{ ...p, y:p.y+place.side*.45 })
          const answered=marks?.ids.has(b.id)
          const active = marks ? answered : b.id === selected || b.id === selectedDoc || b.id === hover
          const evidence=answered && b.doc ? marks?.documents.filter(d=>d.id===b.id) : undefined
          const bad = b.status === 'issue'
          const atRisk = b.kind !== 'supplier' && affected.has(b.id)
          const color = bad || b.late ? red : answered ? '#52f3ce' : b.status === 'attention' ? amber : slip(b) ? green : atRisk ? '#ff9278' : b.kind === 'doc' ? green : '#59c8ff'
          const r = Math.max(size * scale, 6)
          const phase = playback.phase(b.id, 'ids')
          return <g key={b.id} data-block={b.id} data-late={b.late||undefined} data-answer={answered||undefined} data-phase={phase} role="button" tabIndex={0}
            aria-label={title(b) + ' · ' + detail(b)} aria-pressed={b.id === pinned || b.id === selectedDoc}
            opacity={active || highlight(b) ? 1 : marks ? .32 : names && !filtered ? .45 : .24}
            onPointerEnter={e => { if (e.pointerType !== 'touch' && !e.buttons) setHover(b.id) }}
            onPointerLeave={() => setHover(undefined)}
            onFocus={e => { if (e.currentTarget.matches(':focus-visible')) setHover(b.id) }} onBlur={() => setHover(undefined)}
            onClick={() => { if (!cam.moved.current) choose(b) }}
            onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(b) } }}>
            <circle cx={p.x} cy={p.y} r={Math.max(6,r*.68)} fill="transparent" />
            {place && names && <rect x={p.x-r*.75} y={p.y} width={1.5*r}
              height={place.labelY-p.y+13} fill="transparent" />}
            <ellipse cx={p.x} cy={p.y+r*.35} rx={r*1.14} ry={r*.68} fill={'url(#'+marker+')'} opacity=".3"/>
            {phase === 'current' && <g key={clockKey} className="impact-halo" pointerEvents="none">
              <ellipse cx={p.x} cy={p.y+r*.32} rx={r*1.18} ry={r*.61} fill="#ffda78" fillOpacity=".16"
                stroke="#ffe39b" strokeWidth="2.2" />
            </g>}
            {base && <g fill={color} stroke={color} strokeWidth="1" strokeLinejoin="round" fillOpacity=".18" strokeOpacity=".74">
              <polygon points={base.left} /><polygon points={base.right} /><polygon points={base.top} />
            </g>}
            {(active || bad || b.late) && <ellipse cx={p.x} cy={p.y+r*.39} rx={r*1.04} ry={r*.54}
              fill="none" stroke={answered ? '#65ffde' : active ? '#fff' : red} strokeWidth={answered ? 3 : 2} />}
            <g className="space-cube" fill={color} stroke={color} strokeWidth=".7" strokeLinejoin="round">
              <polygon points={shape.left} />
              <polygon points={shape.right} />
              <polygon points={shape.right} fill="#06152b" fillOpacity=".32" />
              <polygon points={shape.top} />
              <polygon points={shape.top} fill="white" fillOpacity=".29" stroke={active ? 'white' : color} />
            </g>
            {place && impact && names && <foreignObject x={p.x-place.width/2} y={place.labelY}
              width={place.width} height={place.sub || place.status ? 78 : 36} className="impact-caption">
              <div style={{fontSize:impact.font}}>
                <strong className={bad || b.late ? 'is-bad' : ''}>{b.title}</strong>
                {place.sub && <small>{evidence?.length===1 ? evidence[0].number : place.sub}</small>}
                {place.status && <span className={bad ? 'is-bad' : place.status === '출하 완료' ? 'is-sent' : 'is-wait'}>{place.status}</span>}
              </div>
            </foreignObject>}
            {tag && <foreignObject x={p.x+r*.78} y={p.y-10} width={tag.width} height={20}>
              <span className={'space-caption' + (active ? ' active' : '')}
                style={{ fontSize:layout?.font, color:bad || b.late ? '#ffa5ad' : b.status === 'attention' ? '#ffda92' : '#f4f8ff' }}>{tag.text}</span>
            </foreignObject>}
            {numbered && <text className="space-index" x={p.x} y={p.y} dominantBaseline="central" textAnchor="middle">{numbers.get(b.id)}</text>}
            {!numbered && (bad || b.status === 'attention' || (!tag && (b.doc?.count ?? 0) > 1)) &&
              <text x={shape.lid.x} y={shape.lid.y} fill="#101b31" fontSize={clamp(r*.51,10,16)}
                textAnchor="middle" dominantBaseline="central" fontWeight="800">
                {bad || b.late ? '!' : b.status === 'attention' ? '…' : b.doc?.count}
              </text>}
          </g>
        })}
        {!layout && labels.map(({ z, p, x, y, cost }) => cost > 13 &&
          <line key={z.key} x1={x} y1={y} x2={p.x} y2={p.y} stroke={z.color} strokeDasharray="3 3" pointerEvents="none" />)}
      </svg>
      {labels.map(({ z, x, y }) => {
        return <button key={z.key} className={'space-zone' + (mini ? ' mini' : '')}
          style={{ left:x, top:y, borderColor:z.failures || z.overdue ? red : z.color + '99', opacity:z.blocks.some(highlight) ? 1 : .56 }}
          aria-pressed={area === z.key} title={z.title + ' · ' + z.detail + ' · 영역 필터'}
          onClick={() => { setArea(area === z.key ? undefined : z.key); setDept('') }}>
          <i style={{ background:z.color }} />{z.title}
          {!mini && <span style={{ color:z.failures || z.overdue ? '#ff9fa7' : undefined }}>{z.detail}</span>}
        </button>
      })}
      {!impact && preview && tip && <div className="space-tip" role="tooltip"
        style={{ left:clamp(tip.x,116,width-116), top:tip.y > 97 ? tip.y-36 : tip.y+100 }}>
        <strong>{title(preview)}</strong><span>{detail(preview)}</span>
        {onPin && preview.kind !== 'doc' && !slip(preview) && <small>클릭하면 원본을 유지하고 경로 고정</small>}
      </div>}
      {!marks && !impact && !pin && !filtered && !preview && cam.view === home && !!lotId && <div className="space-summary">
        <span>{model.suppliers.length === 1 ? model.suppliers[0].label : model.suppliers.length ? '공급사 ' + model.suppliers.length + '곳' : '공급사 미확인'}</span>
        <b>→</b>{flow.lot}<b>→</b><span>{destination}</span>
      </div>}
      {layer === 'doc' && blocks.some(b => b.production) && <span className="space-doc-note">생산 전표를 선택하면 상세 정보를 볼 수 있습니다.</span>}
      {!blocks.length && <p className="space-empty">표시할 문서나 추적 기록이 없습니다.</p>}
    </div>
    {numbered && <div className="space-directory" role="group" aria-label="큐브 번호별 이름">
      {zones.flatMap(z => z.blocks.map(b => <button key={b.id} onClick={() => choose(b)}
        onPointerEnter={() => setHover(b.id)} onPointerLeave={() => setHover(undefined)}
        data-answer={marks?.ids.has(b.id)||undefined} className={highlight(b) || hover === b.id ? '' : 'dim'}>
        <b style={{ color:z.color }}>{numbers.get(b.id)}</b>{caption(b,z.blocks,layer === 'doc')}
      </button>))}
    </div>}
    {impact && preview && !step ? <div className="space-key impact-note" role="tooltip">
      <strong>{preview.title}</strong> {preview.detail}
      {onPin && preview.kind !== 'doc' && <small>클릭하면 원본을 유지하고 경로 고정</small>}
    </div> : <div className="space-key">
      {!impact && <span><i style={{background:green}}/>문서</span>}
      <span><i style={{background:'#59c8ff'}}/>추적 대상</span>
      {failure && <span><i style={{background:red}}/>불합격</span>}
      {failure && <span><i style={{background:'#ff9278'}}/>영향 범위</span>}
      {!impact && <span><i style={{background:amber}}/>확인 필요</span>}
      {(!impact || plan?.issue?.kind === 'weak') && <span><b style={impact ? { borderColor:red } : undefined} />약한 연결</span>}
      <small>드래그 회전 · Shift 이동 · 휠 확대</small>
    </div>}
    {model.suppliers.length > 1 && <p>공급사가 여러 곳인 LOT입니다. 개별 제품의 공급사는 확인할 수 없습니다.</p>}
  </div>
}
