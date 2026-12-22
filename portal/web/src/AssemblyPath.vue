<script setup>
import {computed,ref,watchPostEffect} from 'vue'
import {link,session} from './api'
import {makeSpace} from './caseSpace'
import Space from './Space.vue'
import ShipmentProgress from './ShipmentProgress.vue'

const props=defineProps({paths:Array,code:String,dim:String,focusSerial:String})
defineEmits(['entry'])
const index=ref(Math.max(0,props.paths.findIndex(p=>p.serial===props.focusSerial)))
const active=ref(props.paths[index.value].progress?'delivery':'product')
const panel=ref()
watchPostEffect(()=>{
  if(props.dim==='3D'&&panel.value){
    const world=panel.value.querySelector('.world')
    if(world&&world.getBoundingClientRect().bottom>window.innerHeight){
      world.scrollIntoView({block:'nearest'})
    }
  }
})
const row=computed(()=>props.paths[index.value])
const count=computed(()=>props.paths.filter(r=>r.delivery).length)
const nodes=computed(()=>{
  const r=row.value
  return [
    ['supply','투입 부품',r.components.join(' · ')||props.code,r.parts.join(' · ')||'투입 시리얼 미기재'],
    ['material',r.reference?'BOM 참고':'BOM',r.bom||'버전 미확인',r.reference?'구성만 일치':r.bom?'제조 기록 연결':'제조 전표 기준',r.reference||!r.bom],
    ['assembly','제조 전표',r.entry,r.date+(r.order?' · '+r.order:'')],
    ['product','완제품',r.product,r.serial||'시리얼 미기재'],
    ['delivery',r.delivery?'출하 고객':'출하 미확인',r.delivery?.customer||r.progress?.stage||'고객 미기재',r.delivery?[r.delivery.date,r.delivery.number].join(' · '):r.progress.reason,!r.delivery]
  ].map(([id,label,title,detail,weak])=>({
    id,area:id,dept:label,label,title,detail,weak,kind:['material','assembly'].includes(id)?'doc':'unit',
    status:weak?'attention':'record',search:[label,title,detail].join(' ')
  }))
})
const current=computed(()=>nodes.value.find(n=>n.id===active.value))
const model=computed(()=>{
  const cells=nodes.value.map(n=>n.id==='product'&&row.value.serial
    ? {...n,title:row.value.serial,detail:n.title} : n)
  const graph=makeSpace(cells,cells.slice(1).map((n,i)=>({
    source:cells[i].id,target:n.id,kind:n.weak||cells[i].weak?'weak':'trace'
  })))
  for(const z of graph.zones){
    const i=cells.findIndex(n=>n.area===z.key)
    z.title=String(i+1)
    z.detail=cells[i].id==='product'?row.value.product:cells[i].label
  }
  return graph
})
</script>

<template>
  <section ref="panel" class="assembly-path" aria-label="부품 투입과 완제품 출하">
    <div class="line">
      <strong>출하 확인 {{count}}건 · 미확인 {{paths.length-count}}건</strong>
      <small>{{session.mode==='showcase'?'시연 ERP · 가상 데이터':'ERPNext'}} · 완제품 품번과 시리얼 대조</small>
    </div>
    <div class="routes" aria-label="완제품 시리얼별 경로">
      <button v-for="(p,i) in paths" :key="p.entry+':'+p.serial" :aria-pressed="index===i" @click="index=i;active=p.delivery?'product':'delivery'">
        <strong>{{p.product}} · {{p.serial||p.entry}}</strong>
        <span :class="{unknown:!p.delivery}">{{p.delivery?[p.delivery.date,p.delivery.customer||'고객 미기재'].join(' · '):'출하 미확인 · '+p.progress.stage}}</span>
      </button>
    </div>
    <ShipmentProgress v-if="row.progress" :info="row.progress"/>
    <div v-if="dim==='2D'" class="path2d">
      <button v-for="(n,i) in nodes" :key="n.id" :data-node="n.id" :class="{weak:n.weak}" :aria-pressed="active===n.id" @click="active=n.id">
        <small>{{i+1}} · {{n.label}}</small><strong>{{n.title}}</strong><small>{{n.detail}}</small>
      </button>
    </div>
    <Space v-else linear-path :model="model" :active="active" search-hint="부품·BOM·제조 전표·시리얼·고객 검색" @pick="active=$event.id"/>
    <div class="evidence">
      <strong>{{current.label}} · {{current.title}}</strong> {{current.detail}}
      <div class="line">
        <button @click="$emit('entry',row.entry)">제조 전표 {{row.entry}} 보기</button>
        <RouterLink v-if="row.delivery" :to="link(row.delivery)">{{row.delivery.customer}} · {{row.delivery.number}} 출하 근거 →</RouterLink>
      </div>
    </div>
    <small v-if="row.reference">BOM 참고는 부품 구성만 일치합니다. 실제 적용 버전은 제조 기록에서 확인되지 않습니다.</small>
    <small v-if="!row.delivery">출하 미확인은 미출하를 뜻하지 않습니다.</small>
  </section>
</template>

<style scoped>
.assembly-path{container-type:inline-size}
.routes,.path2d{display:grid;gap:10px;margin:12px 0;grid-template-columns:repeat(auto-fit,minmax(min(100%,185px),1fr))}
.routes{max-height:215px;overflow:auto;padding:2px}
.routes button,.path2d button{display:grid;gap:5px;text-align:left;min-width:0;align-content:start;overflow-wrap:anywhere}
.routes span{color:var(--teal);font-size:13px}
.routes .unknown,.weak small{color:#925408}
button[aria-pressed=true]{background:#e8f7f5;border-color:#158780;box-shadow:inset 0 0 0 1px #158780}
.path2d{grid-template-columns:repeat(5,minmax(0,1fr));gap:20px}
.path2d button{position:relative;padding:12px 9px;font-size:14px}
.path2d button+button:before{content:'→';position:absolute;left:-20px;width:18px;text-align:center;top:42%;color:var(--teal)}
.path2d .weak{border-style:dashed;background:#fff7e8;border-color:#c08635}
.evidence{background:#f1f6f8;border-radius:9px;padding:12px;margin:12px 0;overflow-wrap:anywhere;font-size:14px}
.evidence .line{margin-top:8px}
@container(max-width:610px){
  .path2d{grid-template-columns:1fr;gap:14px}
  .path2d button{grid-template-columns:85px 1fr;padding:8px}
  .path2d button small:last-child{grid-column:2}
  .path2d button+button:before{content:'↓';left:15px;top:-17px}
}
</style>
