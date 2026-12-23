<script setup>
import {computed} from 'vue'
import HandoffTrail from './HandoffTrail.vue'
import Space from './Space.vue'
import {makeSpace} from './caseSpace'
import {format} from './api'

const {product,dim,stage}=defineProps({product:Object,dim:String,stage:String})
const emit=defineEmits(['pick'])
const chain=computed(()=>product.chain)
const totals=computed(()=>Object.fromEntries(['measurements','failed','flagged','files','events'].map(field=>
  [field,chain.value.stats.reduce((sum,row)=>sum+row[field],0)])))
const nodes=computed(()=>{
  const c=chain.value
  const area=['design','material','supply','quality','assembly','sales','service','product']
  const titles=[c.ecn,'부품 '+c.components.length+'종','LOT '+c.components.length+'건',product.documents.find(d=>d.id===c.components[0]?.inspection)?.status,c.serial,c.customer,
    format(totals.value.measurements)+'건',totals.value.files+'개 파일']
  return [...c.stages,...c.references].map((id,i)=>{
    const docs=product.documents.filter(d=>d.stage===id)
    return {id,area:area[i],title:titles[i],detail:id+' · '+docs.length+'건',dept:id,kind:i<6?'unit':'doc',
      status:'record',search:[id,titles[i],...docs.map(d=>d.title)].join(' '),count:docs.length,
      origin:i<6?'가상':'실측'}
  })
})
const model=computed(()=>{
  const stages=chain.value.stages
  const edges=stages.slice(1).map((target,i)=>({source:stages[i],target,kind:'trace'}))
  chain.value.references.forEach((source,i)=>{
    if(nodes.value[i+6].count)edges.push({source,target:stages[i+3],kind:'weak'})
  })
  const result=makeSpace(nodes.value,edges)
  for(const z of result.zones){
    const n=nodes.value.find(x=>x.area===z.key)
    const index=stages.indexOf(n.id)
    z.title=index>=0?(index+1)+' '+n.id:n.id==='MTConnect 가공'?'MTConnect':'QIF'
    z.detail=n.origin
  }
  return result
})
function pick(id){emit('pick',id===stage?'':id)}
</script>
<template>
  <section class="journey" aria-label="실측과 가상 업무 연결">
    <div class="intro-line"><strong>{{product.provider==='ERPNext'?'ERPNext · ':''}}가상 제품 · {{product.code}} · {{product.documents.find(d=>d.id===chain.delivery)?.status}}</strong><span>{{chain.serial}} → {{chain.customer}}</span></div>
    <p>{{chain.components.map(c=>c.part+' '+c.quantity+'개').join(' · ')}}로 구성한 시연용 제품입니다.</p>
    <HandoffTrail/>
    <div class="keys"><span>가상 업무</span><span>NIST 실측</span><small>점선은 부품 종류별 참고 관계입니다.</small></div>
    <div v-if="dim==='2D'" class="route2d">
      <button v-for="(n,i) in nodes.slice(0,6)" :key="n.id" :data-step="n.id" :aria-pressed="stage===n.id" @click="pick(n.id)">
        <span>{{i+1}} · {{n.id}}</span><small>가상</small><b>{{n.title}}</b>
      </button>
    </div>
    <Space v-else :model="model" :active="stage" :legend="['NIST 실측','가상 업무']"
      search-hint="단계·문서·시리얼·고객 찾기" @pick="pick($event.id)"/>
    <div class="references" :class="{connected:dim==='2D'}">
      <div v-if="dim==='2D'" class="evidence-info"><b>실측 참고 자료</b><small>선택하면 연결된 원본 기록을 볼 수 있습니다.</small></div>
      <button v-for="(n,i) in nodes.slice(6)" :key="n.id" :aria-pressed="stage===n.id" @click="pick(n.id)">
        <span>실측 · {{n.id}}</span>
        <b>{{n.title}} · {{i?format(totals.events)+' 이벤트':'원본 FAIL '+format(totals.failed)+'건'}}</b>
        <small>{{i?'생산 단계의 참고 자료':'품질 단계의 참고 자료'}}</small>
      </button>
    </div>
    <RouterLink class="fail-link" :to="{path:'/measurements',query:{characteristic_status:'FAIL'}}" v-if="totals.failed">원본 불합격 {{format(totals.failed)}}건 · 영향 경로 확인 →</RouterLink>
    <p class="notice">NIST 검사와 가공 기록은 개별 시리얼로 대응되지 않습니다. 실제 FAIL은 가상 제품의 검사·출하 판정에 사용하지 않았습니다.</p>
    <div class="scroll"><table>
      <thead><tr><th>부품</th><th>가상 입고 LOT</th><th>실측값</th><th>FAIL</th><th>가공 파일</th></tr></thead>
      <tbody><tr v-for="r in chain.stats" :key="r.part"><td>{{r.part}}</td>
        <td>{{chain.components.find(c=>c.part===r.part).lot}}</td><td>{{format(r.measurements)}}</td><td>{{r.failed}}</td><td>{{r.files}}</td>
      </tr></tbody>
    </table></div>
  </section>
</template>
<style scoped>
.journey{container-type:inline-size}
.journey p,.keys small{font-size:13px;color:var(--grey)}
.intro-line,.keys{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;font-size:14px}
.intro-line{margin-top:12px;background:#edf4ff;border-radius:9px;padding:10px 12px;color:#154a8a}
.keys span{font-size:13px;font-weight:700}
.keys span:before{content:'';display:inline-block;border-radius:3px;width:10px;height:10px;background:#3986df;margin-right:5px}
.keys span+span:before{background:#0a9076}
.route2d,.references{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:22px;margin:14px 0}
.journey :is(.route2d,.references) button{text-align:left;display:grid;grid-template-columns:1fr auto;gap:5px;position:relative;
  border:1px solid #adc8ee;background:#f4f8ff;color:#18598e;padding:11px 12px;font-size:14px}
.journey button b{grid-column:1/-1;color:#132e4b;font-size:15px}
.route2d small{font-size:13px;color:#28659b}
.route2d button:nth-child(4){grid-column:3;grid-row:2}
.route2d button:nth-child(5){grid-column:2;grid-row:2}
.route2d button:nth-child(6){grid-column:1;grid-row:2}
.route2d button:after{position:absolute;content:'→';width:22px;text-align:center;left:100%;top:calc(50% - 13px);font-size:18px}
.route2d button:nth-child(3):after{content:'↓';top:100%;left:calc(50% - 11px)}
.route2d button:nth-child(n+4):after{content:'←';left:auto;right:100%}
.route2d button:last-child:after{display:none}
.journey .references{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.journey .references button{display:block;color:#096b5d;background:#ecfaf6;border:1px dashed #239884}
.journey .references.connected{grid-template-columns:repeat(3,minmax(0,1fr));gap:22px;margin-top:22px}
.evidence-info{padding:6px 0;color:#075d59;font-size:14px}
.connected button:first-of-type{grid-column:3;grid-row:1}
.connected button:last-of-type{grid-column:2;grid-row:1}
.connected button:before{content:'';height:22px;border-left:2px dashed #249481;position:absolute;bottom:100%;left:50%}
.references b{display:block;margin:4px 0}
.journey :is(.route2d,.references) button:is([aria-pressed=true],:hover){box-shadow:0 0 0 2px currentColor}
.fail-link{color:#a12b23;font-size:14px}
.journey .notice{margin-bottom:12px}
table{min-width:490px;font-size:13px}
td,th{padding:7px 5px}
@container (max-width:565px){
  .route2d{grid-template-columns:1fr;gap:12px}
  .journey .route2d button:nth-child(n){grid-row:auto;grid-column:auto;display:flex;flex-wrap:wrap;padding:8px}
  .route2d button:nth-child(n):after{content:'↓';top:100%;left:48%;font-size:13px}
  .route2d button b{font-size:13px;margin-left:auto}
  .journey .references,.journey .references.connected{grid-template-columns:1fr;gap:8px}
  .connected button:nth-child(n){grid-row:auto;grid-column:auto}
  .connected button:before,.evidence-info{display:none}
}
</style>
