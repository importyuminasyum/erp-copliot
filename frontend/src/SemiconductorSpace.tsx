import { useCamera } from './useSpaceCamera'
import { home, projector } from './spaceProjection'
import { impactWire } from './spaceImpact'
import type { Track } from './SemiconductorView'

type Props = {
  groups:Track[][]
  chosen:Track|null
  stage:number
  inspect:(row:Track,stage:number)=>void
  stages:string[]
  qty:(amount:number)=>string
  marked:number[]
  tone:(status:string)=>string
}

// 기존 영향 경로와 같이 단계별 열을 고정하고 큐브만 회전해 이름표와 분기선을 분리한다.
export default function SemiconductorSpace({groups,chosen,stage,inspect,stages,qty,tone,marked}:Props) {
  const cam = useCamera()
  const {view,size:{width,height}} = cam
  const {zoom,dx,dy} = view
  const {box,scale} = projector(view,width,height,[])
  const rows = groups.flat()
  const pitch = width / stages.length
  const step = (height-36)/Math.max(rows.length,3)
  const compact = pitch<116
  const side = Math.min(compact ? 16 : 28,step*(compact ? .21 : .265))*zoom
  const font = Math.min(compact ? 12 : 14,pitch/5.7,step*.166)*zoom
  const labelHeight = font*(compact ? 3.65 : 2.45)
  const headings = compact ? ['영업 ECR','설계 승인','배포 메일','생산 LOT','출하 고객'] : stages
  const column = (i:number)=>width/2+(i-2)*pitch*zoom+dx
  function node(row:Track,i:number,index:number,title:string,sub:string) {
    const rowY = (index-(rows.length-1)/2)*step*zoom
    const point = {x:column(i),y:height/2+16+dy+rowY-labelHeight/2,depth:0}
    const origin = {x:0,y:0,z:0}
    const cube = box(origin,side/scale,side/scale,point)
    const base = box(origin,side*1.55/scale,side*.16/scale,{...point,y:point.y+side*.45})
    const active = chosen===row
    return {row,i,point,side,title,sub,cube,base,active,current:active && stage===i,
      id:row.lot.number+'-'+i, color:i<3 ? ['#8cafff','#bea5ff','#62ddf1'][i] : undefined}
  }
  type Node = ReturnType<typeof node>
  const nodes:Node[] = []
  const edges:{from:Node;to:Node}[] = []
  for(const group of groups) {
    const pick = chosen && group.includes(chosen) ? chosen : group[0]
    const {product,change} = pick
    const middle = rows.indexOf(group[0])+(group.length-1)/2
    const request = node(pick,0,middle,product.item,change.ecr)
    const approval = node(pick,1,middle,change.ecn,'승인 완료')
    const mail = node(pick,2,middle,change.mail || '발송 대기',change.mail ? '발송 완료' : '미발송')
    nodes.push(request,approval,mail)
    edges.push({from:request,to:approval},{from:approval,to:mail})
    for(const row of group) {
      const {lot}=row
      const index=rows.indexOf(row)
      const production=node(row,3,index,lot.number,lot.status+' · '+(lot.applied || '미기록'))
      const delivery=node(row,4,index,lot.customer || '사내 재고',(lot.delivery?'출하 ':'미출하 ')+qty(lot.quantity))
      nodes.push(production,delivery)
      edges.push({from:mail,to:production},{from:production,to:delivery})
    }
  }
  return <div className="sc-space">
    <div className="sc-viewport">
      <div ref={cam.frame} className="sc-world">
        <svg width="100%" height="100%" aria-label="반도체 ECN 3D 영향 경로" textAnchor="middle"
          onPointerDown={cam.start} onPointerMove={cam.move} onPointerCancel={cam.stop} onPointerUp={cam.stop}>
          {stages.map((title,i)=><g key={title}>
            <rect x={column(i)-pitch*zoom*.47} y={34} width={pitch*zoom*.94} height={Math.max(0,height-39)} rx="10"
              fill={i<3?'#8bbaff':'#9cd6d5'} fillOpacity=".045" stroke="#bdd8ff18"/>
          </g>)}
          {edges.map(({from,to})=>{
            const wire=impactWire(from,to)
            return <g key={to.id} data-answer={to.active && marked.includes(from.i) && marked.includes(to.i) || undefined} className={tone(to.row.lot.status)+(to.active?' within':'')}
              color={to.i<3 ? (to.active?'#bad9ff':'#7398c7'):'var(--line)'}>
              <path d={wire.d} stroke="currentColor" strokeWidth={to.active?2.8:1.7} fill="none"/>
              {to.current && <path className="sc-ray" d={wire.d} stroke="white" strokeWidth="3" pathLength="1" fill="none"/>}
              <path transform={wire.transform} d="M-5 -4L3 0L-5 4Z" fill="currentColor"/>
            </g>
          })}
          {nodes.map(({row,i,id,title,sub,point:{x,y},cube,base,active,current,color})=>{
            const labelY=y+side*.92+font*.78
            const lines = compact && i>=3
              ? (i===3 ? [row.lot.status,row.lot.applied || '미기록'] : [row.lot.delivery?'출하':'미출하',qty(row.lot.quantity)])
              : [sub]
            const select=()=>inspect(row,i)
            return <g key={id} role="button" tabIndex={0} data-block={id} data-answer={active && marked.includes(i) || undefined} aria-pressed={current}
              aria-label={[stages[i],row.product.item,row.lot.number,title,sub].join(' ')}
              className={'sc-block '+tone(row.lot.status)+(active?' within':'')+(current?' current':'')}
              color={color || 'var(--line)'}
              onClick={()=>{if(!cam.moved.current)select()}}
              onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select()}}}>
              <rect className="sc-hit" x={x-pitch*.46*zoom} y={y-side} rx="9" width={pitch*.92*zoom}
                height={labelY+font*(lines.length*1.24+.38)-y+side} fill={i>=3 && row.lot.status==='미적용'?'#ff52651c':'transparent'}/>
              <polygon points={base.top} fill="currentColor" fillOpacity=".17" stroke="currentColor" strokeOpacity=".55"/>
              <polygon points={cube.left} fill="currentColor" opacity=".8"/>
              <polygon points={cube.right} fill="currentColor" opacity=".53"/>
              <polygon points={cube.top} fill="currentColor"/>
              <text x={x} y={labelY} fill="white" fontSize={font*1.08} fontWeight="700">{title}</text>
              {lines.map((line,j)=><text key={j} x={x} y={labelY+font*1.24*(j+1)}
                fill={i<3?'#c0d4ef':'currentColor'} fontSize={font*.91}>{line}</text>)}
            </g>
          })}
          <rect width="100%" height="31" fill="#0d1b31"/>
          {headings.map((title,i)=><text key={title} x={column(i)} y={21} fill="#c8d9f1" fontSize={Math.min(12,pitch/5)} fontWeight="650">{title}</text>)}
        </svg>
      </div>
    </div>
    <div className="sc-camera">
      <span>드래그로 회전 · 휠로 확대</span>
      <button aria-pressed={cam.pan} onClick={()=>cam.setPan(!cam.pan)}>이동</button>
      <button aria-label="축소" onClick={()=>cam.zoom(.84)}>−</button>
      <button aria-label="확대" onClick={()=>cam.zoom(1/.84)}>＋</button>
      <button onClick={()=>{cam.setView(home);cam.setPan(false)}}>시점 초기화</button>
    </div>
  </div>
}
