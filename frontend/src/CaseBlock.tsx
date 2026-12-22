import { home, projector } from './spaceProjection'
import type { WorkStep } from './workcase'

// 문서 목록의 순서와 버튼을 유지하고 기존 3D 흐름도의 직교 카메라로 그린다.
export default function CaseBlock({step:s,late,selected,marked,yaw,index:i}:{
  step:WorkStep; late:boolean; selected:boolean; marked:boolean; yaw:number; index:number
}) {
  const camera = projector({...home,yaw}, 128, 96, [])
  const color = late ? '#ff7386' : marked ? '#c8a3ff' :
    s.state==='limited' ? '#9aacbf' : s.state!=='confirmed' || s.approval_pending ? '#ffbb6a' : '#58d5d2'
  const origin = {x:0,y:0,z:0}
  const plane = camera.box(origin,33,2,{x:64,y:72,depth:0})
  const block = camera.box(origin,17,17,{x:64,y:47,depth:0})
  return <svg className="case-block" aria-hidden="true" viewBox="0 0 128 100">
    <g fill={color} stroke={color} strokeLinejoin="round">
      <polygon points={plane.left} fillOpacity=".16"/><polygon points={plane.right} fillOpacity=".25"/>
      <polygon points={plane.top} fillOpacity=".22" stroke={selected?'white':color}/>
      <polygon points={block.left} fillOpacity=".85"/><polygon points={block.right} fillOpacity=".56"/>
      <polygon points={block.top}/>
    </g>
    <text x="64" y="37" textAnchor="middle" fontSize="13" fontWeight="800" fill="#082442">{late?'!':i+1}</text>
  </svg>
}
