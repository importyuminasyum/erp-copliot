<script setup>
import {computed,ref} from 'vue'
import {traceLayout,traceOutputIds} from '../../../frontend/src/traceLayout.ts'
import {makeSpace} from './caseSpace'
import Space from './Space.vue'
import ShipmentProgress from './ShipmentProgress.vue'

const {flow,dim}=defineProps({flow:Object,dim:String})
const emit=defineEmits(['evidence'])
// The batch adapter already prunes unreachable units and unverified deliveries.
const graph=flow.trace
const outputs=traceOutputIds(flow)
const pin=ref('')
const layout=computed(()=>traceLayout(graph,pin.value||null))
const names={material:'부품 LOT',assembly:'중간 조립품',product:'완제품',delivery:'출하 고객'}
const cells=graph.nodes.map(n=>{
  const area=n.kind==='lot'?'material':n.kind==='customer'?'delivery':outputs.has(n.id)?'product':'assembly'
  const detail=[n.item_name||n.item_code,n.made_by,n.shipped?.delivery_note].filter(Boolean).join(' · ')
  return {...n,area,dept:names[area],title:n.label,detail,search:[n.label,detail,n.item_code].join(' '),
    status:n.shipment_progress||n.shipping_status==='restricted'?'attention':'record',output:outputs.has(n.id)}
})
const units=cells.filter(n=>n.kind==='unit')
const waiting=units.filter(n=>n.shipment_progress)
const shipped=units.filter(n=>n.shipped)
const customers=cells.filter(n=>n.kind==='customer')
const used=new Set(graph.edges.filter(e=>e.target.startsWith('unit:')).map(e=>e.source))
const hidden=units.some(n=>n.shipping_status==='restricted')
const model=makeSpace(cells,graph.edges.map(e=>({...e,kind:'trace'})))
for(const z of model.zones){
  z.title=names[z.key]
  z.detail=String(z.blocks.length)
}
const levels=[...layout.value.byLevel.keys()].sort((a,b)=>a-b)
const width=levels.length*222-30,height=layout.value.tallest*90+8
const points=new Map(cells.map(n=>[n.id,{...n,x:levels.indexOf(n.level)*222+96,
  y:(layout.value.rows.get(n.id)||0)*90+49}]))
function line(e){
  const a=points.get(e.source),b=points.get(e.target)
  const mid=(a.x+b.x)/2
  return 'M'+(a.x+88)+' '+a.y+' C'+mid+' '+a.y+' '+mid+' '+b.y+' '+(b.x-92)+' '+b.y
}
function toggle(id){pin.value=pin.value===id?'':id}
function evidence(kind,number){
  const doc=flow.docs.find(d=>d.kind===kind&&d.numbers.includes(number)&&d.where==='erp')
  if(doc)emit('evidence',doc,number)
}
function canShow(kind,number){
  return flow.docs.some(d=>d.kind===kind&&d.numbers.includes(number)&&d.where==='erp')
}
</script>

<template>
  <section class="lot-path" aria-label="LOT 생산 및 출하 경로">
    <div class="counts">
      <strong>{{flow.lot}}</strong><span>조립품 {{units.length-outputs.size}}개</span>
      <span>완제품 {{outputs.size}}개</span><span>출하 확인 {{shipped.length}}개</span><span>고객 {{customers.length}}곳</span>
    </div>
    <div v-for="u in shipped" :key="u.id" class="shipment" :class="{dimmed:!layout.pathNode(u.id)}">
      <button @click="toggle(u.id)">{{u.item_name||u.item_code}} · {{u.label}}</button>
      <span>→</span><button @click="toggle('customer:'+u.shipped.customer)">{{u.shipped.customer}}</button>
      <small>{{u.shipped.date?.slice(0,10)}}</small>
      <button v-if="canShow('delivery',u.shipped.delivery_note)" class="proof"
        @click="evidence('delivery',u.shipped.delivery_note)">출하 전표 {{u.shipped.delivery_note}}</button>
    </div>
    <div v-for="u in waiting" :key="u.id" class="lot-pending" v-show="layout.pathNode(u.id)">
      <button :aria-pressed="pin===u.id" @click="toggle(u.id)">{{u.label}} · 출하 미확인 · {{u.shipment_progress.stage}}</button>
      <ShipmentProgress v-if="pin===u.id" :info="u.shipment_progress"/>
    </div>
    <p v-if="!units.length" class="tip">이 LOT의 생산 투입 기록을 현재 조회 범위에서 확인할 수 없습니다.</p>
    <p v-else-if="!shipped.length&&!hidden" class="tip">현재 확인된 출하 전표가 없습니다.</p>
    <p v-if="hidden" class="tip">일부 출하 내역은 권한 또는 전표 확인이 필요합니다. 확인된 고객만 표시합니다.</p>
    <div v-if="units.length" class="pin">
      <small v-if="!pin">부품·조립품·완제품·고객을 선택하면 해당 경로가 고정됩니다.</small>
      <template v-else><strong>고정 경로 · {{points.get(pin).label}}</strong>
        <button @click="pin=''">경로 고정 해제</button></template>
    </div>
    <Space v-if="dim==='3D'" :model="model" :pinned="pin" :highlight="layout.pathNode" :edge-lit="layout.pathEdge"
      :legend="['부품·제품·고객',...(hidden?['출하 확인 제한']:[])]" search-hint="품번·시리얼·고객·전표 검색" @pick="toggle($event.id)"/>
    <svg v-else class="trace" :viewBox="'0 0 '+width+' '+height" aria-label="LOT 영향 경로">
      <defs><marker id="lotArrow" markerWidth="5" markerHeight="6" refX="4" refY="3" orient="auto">
        <path d="M0 0 L5 3 L0 6Z" fill="#6bd7e5"/>
      </marker></defs>
      <path v-for="e in graph.edges" :key="e.source+e.target" :d="line(e)" fill="none" stroke-width="2.6"
        marker-end="url(#lotArrow)" stroke="#6bd7e5" :opacity="layout.pathEdge(e.source,e.target)?1:.12"/>
      <g v-for="p in points.values()" :key="p.id" :data-node="p.id" :transform="'translate('+p.x+','+p.y+')'"
        role="button" :aria-label="p.dept+' '+p.label" :aria-pressed="pin===p.id" tabindex="0"
        @keydown.enter="toggle(p.id)" @keydown.space.prevent="toggle(p.id)" @click="toggle(p.id)" :opacity="layout.pathNode(p.id)?1:.25">
        <rect x="-88" y="-34" width="176" height="68" rx="9" :fill="pin===p.id?'#076464':'#183753'"
          :stroke="pin===p.id?'#ffd07c':p.kind==='customer'?'#76efb9':'#5896c5'" :stroke-width="pin===p.id?3:1.5"/>
        <text text-anchor="middle" y="-8" font-size="13" fill="#91e7df">{{p.dept}} {{p.item_code}}</text>
        <text text-anchor="middle" y="16" font-weight="700" font-size="15" fill="white">{{p.label.length>17?p.label.slice(0,16)+'…':p.label}}</text>
        <title>{{p.label}} {{p.detail}}</title>
      </g>
    </svg>
    <details v-if="units.length" class="evidence" open>
      <summary>경로에 사용한 ERP 데이터 · {{flow.item_code}}</summary>
      <div class="scroll"><table>
        <thead><tr><th>단계</th><th>품번 · 시리얼</th><th>생산 전표</th><th>출하 고객</th></tr></thead>
        <tbody><tr v-for="u in units" :key="u.id" :class="{dimmed:!layout.pathNode(u.id)}">
          <td>{{u.dept}}</td><td><button @click="toggle(u.id)">{{u.item_code}} · {{u.label}}</button></td>
          <td><button class="proof" v-if="canShow('production',u.made_by)" @click="evidence('production',u.made_by)">{{u.made_by}}</button>
            <span v-else>{{u.made_by||'미확인'}}</span></td>
          <td>{{u.shipped?.customer||(u.shipping_status==='restricted'?'확인 제한':used.has(u.id)?'조립 투입':u.shipment_progress?.stage||'출하 미확인')}}</td>
        </tr></tbody>
      </table></div>
    </details>
  </section>
</template>

<style scoped>
.counts,.shipment,.pin{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px}
.counts{margin:12px 0;color:#365671;font-size:14px}
.counts strong{color:var(--navy)}
.shipment{background:#eaf8f4;border:1px solid #b2e0d5;border-radius:10px;padding:9px 12px;color:#00635e;margin:5px 0}
.shipment button,.evidence button{background:none;color:inherit;border:0;min-height:26px;padding:2px;text-align:left}
.shipment button:hover,.evidence button:hover,.lot-path .proof{text-decoration:underline;text-underline-offset:3px;color:#00655e}
.pin{margin-top:10px;font-size:14px}
.pin button{padding:4px 8px;min-height:28px}
.dimmed{opacity:.45}
.trace{margin:12px 0}
.trace g:focus-visible rect{stroke:#fff;stroke-width:3}
summary{color:#155555;font-weight:650;font-size:14px;cursor:pointer}
table{min-width:585px;font-size:13px}
td,th{padding:7px 4px}
.lot-path :deep(.legend span:first-child:before){background:#65bcff}
.lot-path :deep(.legend span:nth-child(2):before){background:#ffba56}
</style>
