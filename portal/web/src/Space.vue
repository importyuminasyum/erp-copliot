<script setup>
import {computed,reactive,ref,watch} from 'vue'
import {vCaptions} from './spaceCaptions'
import ProcessSpace from './ProcessSpace.vue'
import DepartmentSpace from './DepartmentSpace.vue'
import {center} from '../../../frontend/src/spaceModel.ts'
import {projector,home} from '../../../frontend/src/spaceProjection.ts'
import {arrangeLabels,caption} from '../../../frontend/src/spaceLabels.ts'
import {labelWires} from '../../../frontend/src/spaceWires.ts'
const props=defineProps({board:Boolean,process:Array,model:Object,active:String,pinned:String,highlight:Function,edgeLit:Function,marks:Array,legend:Array,showContext:Boolean,searchHint:String,linearPath:Boolean,presenting:Boolean})
const emit=defineEmits(['pick'])
const view=reactive({...home})
const hovered=ref(null)
const search=ref(''), filter=ref(''), pan=ref(false)
const aligned=ref(props.board||!!props.process)
watch(()=>props.model.zones, zones=>{
  hovered.value=null
  if(filter.value&&!zones.some(zone=>zone.key===filter.value))filter.value=''
})
const W=1080,H=props.linearPath?510:720
const framed=computed(()=>props.presenting && view.yaw===home.yaw && view.elevation===home.elevation && view.zoom===home.zoom && !view.dx && !view.dy)
// In the default left-to-right projection, give incoming and outgoing
// paths different sides of each cube. After rotation use the label router.
function chainWire(a,b,side){
  if(!props.linearPath||view.yaw!==home.yaw||view.elevation!==home.elevation||b.x-a.x<100||Math.abs(b.y-a.y)<55)return
  const y=a.y+Math.sign(b.y-a.y)*22,x=b.x-side*.82-6
  return {d:'M'+a.x+' '+a.y+' V'+y+' C'+(a.x+68)+' '+y+' '+(x-55)+' '+b.y+' '+x+' '+b.y,
    arrow:true,transform:'translate('+x+' '+b.y+')'}
}
const camera=computed(()=>projector(view,W,H,props.model.zones.map(z=>z.key)))
const scene=computed(()=>{
  const cam=camera.value
  const {zones,edges}=props.model
  const layout=arrangeLabels(zones,cam,W,H,false,view.zoom<=1&&!view.dx&&!view.dy)
  const route=layout&&labelWires(layout)
  const floors=zones.map(z=>({...z,poly:cam.box({...center(z.key),y:-18},169,12),p:cam.project(center(z.key))}))
    .sort((a,b)=>a.p.depth-b.p.depth)
  const heads=layout?.headers||floors.map(z=>({z,x:z.p.x,y:z.p.y-75}))
  const nodes=floors.flatMap(z=>z.blocks.map(b=>{
    const label=layout?.items.get(b.id)
    const p=label?.point||cam.mid(b)
    const side=label?.side||Math.max(12,b.size*cam.scale)
    const box=cam.box(b,side/cam.scale,side/cam.scale,p)
    const text=label?.text||caption(b,z.blocks,false)
    return {...b,p,box,side,text,fill:b.status==='issue'||b.late?'#bf4e53':b.status==='attention'?'#ba7419':b.kind==='doc'?'#15806f':'#3977bf'}
  })).sort((a,b)=>a.p.depth-b.p.depth)
  const byId=new Map(nodes.map(b=>[b.id,b]))
  const rising=new Set()
  const lines=edges.flatMap(e=>{
    const a=byId.get(e.source)?.p,b=byId.get(e.target)?.p
    if(!a||!b) return []
    const wire=chainWire(a,b,byId.get(e.target).side)
    if(wire&&a.y>b.y)rising.add(e.source)
    const path=wire||route?.(e.source,e.target)
    return [{...e,d:path?.d||('M'+a.x+','+a.y+' L'+b.x+','+b.y),arrow:path?.arrow,transform:path?.transform}]
  })
  const headers=rising.size?heads.map(h=>{
    const cell=h.z.blocks.find(b=>rising.has(b.id))
    return cell?{...h,y:byId.get(cell.id).p.y+38}:h
  }):heads
  // Leave room for the second line above or below the cube.
  const spaced=headers.map(h=>{
    if(!h.z.handoff)return h
    const centerY=byId.get(h.z.blocks[0].id).p.y
    return {...h,y:Math.min(H-24,Math.max(24,h.y+(h.y<centerY?-12:12)))}
  })
  return {floors,heads:spaced,nodes,lines,byId}
})
function visible(b){
  if(!b||filter.value&&filter.value!==b.area)return false
  if(search.value&&!b.search.toLowerCase().includes(search.value.toLowerCase().trim()))return false
  if(props.pinned)return props.marks?.includes(b.id)||props.highlight?.(b.id)===true||b.id===props.active
  return props.showContext||!props.marks?.length||props.marks.includes(b.id)
}
function lit(e){
  if(props.pinned) return e.kind==='trace'&&props.edgeLit?.(e.source,e.target)
  return visible(scene.value.byId.get(e.source))&&visible(scene.value.byId.get(e.target))
}
function zoom(k){view.zoom=Math.max(.5,Math.min(3,view.zoom*k))}
function reset(){hovered.value=null;Object.assign(view,home);filter.value=search.value='';pan.value=false}
let start=null
function begin(e){
  if(e.target.closest('[role=button]'))return
  e.currentTarget.setPointerCapture(e.pointerId)
  start={...view,x:e.clientX,y:e.clientY,scale:W/e.currentTarget.clientWidth}
}
function move(e){
  if(!start||!e.currentTarget.hasPointerCapture(e.pointerId))return
  const x=e.clientX-start.x,y=e.clientY-start.y
  if(pan.value||e.shiftKey){view.dx=start.dx+x*start.scale;view.dy=start.dy+y*start.scale}
  else {view.yaw=start.yaw+x*.38;view.elevation=Math.max(15,Math.min(82,start.elevation-y*.24))}
}
</script>
<template>
  <div class="space-tools">
    <input type="search" v-model="search" aria-label="3D 검색" :placeholder="searchHint||(legend?'부품·검사·파일 검색':'문서·품번·고객 검색')">
    <select aria-label="3D 영역" v-model="filter"><option value="">전체 영역</option><option v-for="z in model.zones" :key="z.key" :value="z.key">{{z.title}}{{linearPath?' · '+z.detail:''}}</option></select>
    <button v-if="board||process" @click="aligned=!aligned;hovered=null">{{aligned?'자유 회전':board?'부서별 정렬':'순서대로 보기'}}</button>
    <template v-if="!aligned">
    <button :aria-pressed="pan" @click="pan=!pan">{{pan?'이동 중':'회전 중'}}</button>
    <button aria-label="3D 확대" @click="zoom(1.2)">＋</button><button aria-label="3D 축소" @click="zoom(1/1.2)">－</button>
    <button @click="reset">시점 초기화</button>
    </template>
    <button v-else-if="search||filter" @click="reset">검색 초기화</button>
  </div>
  <ProcessSpace v-if="aligned&&process" :steps="process" :model="model" :active="active" :marks="marks" :visible="visible" @pick="emit('pick',$event)"/>
  <DepartmentSpace v-else-if="aligned" :model="model" :visible="visible" @pick="emit('pick',$event)"/>
  <svg v-else v-captions class="world free-view" :viewBox="framed?'-18 60 1150 466':'0 0 '+W+' '+H" aria-label="3D 업무 흐름" @pointerdown="begin" @pointermove="move"
    @lostpointercapture="start=null" @wheel.prevent="zoom($event.deltaY>0?.91:1.1)">
    <defs><pattern id="grid" patternUnits="userSpaceOnUse" width="48" height="24"><path d="M0 12L24 0 48 12 24 24Z" stroke="#d1ddee" stroke-width=".6" fill="none"/></pattern></defs>
    <rect x="-70" y="-50" width="1250" height="880" fill="url(#grid)"/>
    <g v-for="z in scene.floors" :key="z.key" :fill="z.color" :stroke="z.color" fill-opacity=".09" stroke-opacity=".74">
      <polygon :points="z.poly.left"/><polygon :points="z.poly.right"/><polygon :points="z.poly.top"/>
    </g>
    <g v-for="(e,i) in scene.lines" :key="i" :opacity="lit(e)?1:.11"
      :stroke="e.kind==='trace'?'#1b55a5':e.kind==='weak'?'#856228':'#677f95'">
      <path :d="e.d" fill="none" :stroke-width="linearPath||e.kind==='trace'?3:1.45" :stroke-dasharray="e.kind==='weak'?'5 6':null"/>
      <path v-if="e.arrow" d="M-5 -4L2 0 -5 4" :transform="e.transform" stroke-width="2" fill="none"/>
    </g>
    <g data-caption="2" v-for="{z,x,y} in scene.heads" :key="z.key" :transform="'translate('+x+' '+y+')'">
      <rect rx="5" fill="#fdfefe" :stroke="z.color"/>
      <text v-if="z.handoff" text-anchor="middle" dy="1.1em" font-weight="700" fill="#634a22">{{z.handoff.text}}</text>
      <text text-anchor="middle" :dy="z.handoff?'-0.2em':'0.36em'" font-weight="700" fill="#193958">{{z.title}} · {{z.detail}}</text>
    </g>
    <g v-for="n in scene.nodes" :key="n.id" :data-node="n.id" :opacity="visible(n)?1:.19" :aria-label="n.title+' '+n.detail"
      :role="n.locked?'img':'button'" :tabindex="n.locked?null:0" :aria-disabled="!!n.locked"
      @pointerenter="hovered=n" @pointerleave="hovered=null" @focus="hovered=n" @blur="hovered=null"
      @click="!n.locked&&emit('pick',n)" @keydown.enter="!n.locked&&emit('pick',n)" @keydown.space.prevent="!n.locked&&emit('pick',n)">
      <circle v-if="marks?.includes(n.id)" :cx="n.p.x" :cy="n.p.y" :r="n.side*.84" fill="none" stroke="#483c96" stroke-width="3"/>
      <title>{{n.dept}} · {{n.title}} · {{n.detail}}</title>
      <g data-cube :fill="n.fill"><polygon :points="n.box.left" opacity=".8"/><polygon :points="n.box.right" opacity=".62"/><polygon :points="n.box.top"/></g>
      <g :data-caption="n.id===active||n.id===pinned||marks?.includes(n.id)?0:visible(n)?1:3" :transform="'translate('+(n.p.x+n.side*.86+6)+' '+n.p.y+')'">
        <rect rx="4" fill="white" :stroke="n.id===active||n.id===pinned||marks?.includes(n.id)?'#483c96':'#c6d5e4'"/>
        <text x="2" dy="0.34em" font-weight="600" fill="#163958">{{n.text.includes(' ECN-')?n.text.split(' ').at(-1):n.text.length>19?n.text.slice(0,18)+'…':n.text}}</text>
      </g>
    </g>
  </svg>
  <p v-if="!aligned" class="muted">{{hovered?[hovered.dept,hovered.title,hovered.detail].filter(Boolean).join(' · '):'드래그로 회전 · Shift로 이동 · 휠로 확대 · 큐브에 마우스를 올리면 상세 표시'}}</p>
  <div v-if="process" class="legend"><span>확인</span><span hidden></span><span>추가 확인</span><span>검토 필요</span></div>
  <div v-else-if="legend" class="legend"><span v-for="label in legend" :key="label">{{label}}</span></div>
  <div v-else class="legend"><span>문서</span><span>제품·거래처</span><span>검토</span><span>이상·지연</span></div>
</template>
<style>
.space-tools,.legend{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0}
.space-tools>*{min-height:34px;padding:6px 10px;font-size:13px}
.space-tools input{flex:1;min-width:112px}
.world{background:#f6f9fd;border:1px solid #d5dfeb;width:100%;display:block;touch-action:none;cursor:grab;border-radius:12px}
.world [role=button]{cursor:pointer}
.world [role=button]:hover rect,.world [role=button]:focus-visible rect{stroke:#483c96;stroke-width:2}
.free-view [data-caption] text{font-size:var(--caption,14px)}
.free-view [data-caption="2"]{pointer-events:none}
.free-view [data-node]:is(:hover,:focus-visible) [data-cube]{stroke:#483c96;stroke-width:2}
.legend{gap:14px;font-size:13px}
.legend span:before{content:'';display:inline-block;width:10px;height:10px;margin-right:5px;border-radius:3px;background:#15806f}
.legend span:nth-child(2):before{background:#3977bf}.legend span:nth-child(3):before{background:#ba7419}.legend span:nth-child(4):before{background:#bf4e53}
</style>
