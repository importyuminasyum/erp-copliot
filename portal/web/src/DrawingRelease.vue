<script setup>
import {computed,ref,watchPostEffect} from 'vue'
import {makeSpace} from './caseSpace'
import Space from './Space.vue'
import {useRoute} from 'vue-router'
import DrawingImpact from './DrawingImpact.vue'

const props=defineProps({demo:Object,dim:String,focusRun:String,presenting:Boolean})
const emit=defineEmits(['drawing','shipment','request'])
const initial=props.demo.runs.findIndex(r=>r.id===props.focusRun)
const index=ref(initial>=0?initial:Math.max(0,props.demo.runs.findIndex(r=>r.status==='미적용')))
const active=ref('product'),panel=ref()
const run=computed(()=>props.demo.runs[index.value])
const showImpact=ref(useRoute().query.impact==='1')
function selectRun(i){
  index.value=i
  active.value='product'
  showImpact.value=run.value.status==='미적용'
}
function selectNode(id){
  active.value=id
  if(id==='supply'&&props.demo.ecr)emit('request',props.demo.ecr.number)
  showImpact.value=id==='product'&&run.value.status==='미적용'
}
const date=value=>value?.slice(5)||'기록 없음'
const nodes=computed(()=>{
  const r=run.value,req=props.demo.ecr,note=r.delivery
  const linked=req&&req.ecn===r.expected
  return [
    ['supply','ECR 요청',linked?req.number:'연결 미확인',linked?req.from_team+' → '+req.to_team:'요청서 확인 필요'],
    ['material','ECN 승인',r.expected||'승인 미확인',date(r.approved_at)],
    ['assembly','도면 출도',r.expected_revision,r.sent_at?'메일 '+date(r.sent_at):'발송 미확인'],
    ['product','생산 적용',r.applied_revision+' · '+r.status,r.id],
    ['delivery','출하 고객',note?note.customer||'고객 미기재':'출하 미확인',r.output||'완제품 미확인']
  ].map(([id,dept,title,detail],i)=>({
    id,dept,title,detail,area:id,kind:i<3?'doc':'unit',
    search:[dept,title,detail,[req?.reason,r.expected,props.demo.drawing,r.applied,note?.number][i]].join(' '),
    status:i===3&&r.status!=='적용'?'issue':i===4&&!note?'attention':'record'
  }))
})
const current=computed(()=>nodes.value.find(n=>n.id===active.value))
const model=computed(()=>{
  const cells=nodes.value
  const graph=makeSpace(cells,cells.slice(1).map((n,i)=>({source:cells[i].id,target:n.id,kind:'trace'})))
  for(const zone of graph.zones){
    const i=cells.findIndex(n=>n.area===zone.key)
    zone.title=String(i+1)
    zone.detail=cells[i].dept
  }
  return graph
})
watchPostEffect(()=>{
  const world=!props.presenting&&props.dim==='3D'&&panel.value?.querySelector('.world')
  if(world&&world.getBoundingClientRect().bottom>window.innerHeight)world.scrollIntoView({block:'nearest'})
})
</script>

<template>
  <section ref="panel" class="release-path" :class="{theatre:presenting}" aria-label="ECR 요청부터 도면 출도와 생산 적용, 출하 고객까지">
    <div v-if="!presenting" class="line release-info">
      <strong>{{demo.drawing}} {{demo.target.revision}} · {{demo.released?'출도 완료':'출도 미확인'}}</strong>
      <small>가상 시연 · {{demo.as_of}} 기준 · 한국 시간</small>
    </div>
    <div class="standard">
      <b>최신 출도본 {{demo.latest}}</b>
      <span v-for="p in demo.pending" :key="p.ecn">{{p.revision}} 승인 {{p.approved_at}} · 메일 발송 대기 · 적용 대상 제외</span>
    </div>
    <div class="runs" aria-label="생산 건별 도면 적용">
      <button v-for="(r,i) in demo.runs" :key="r.id" :aria-pressed="i===index" :class="{miss:r.status!=='적용'}"
              @click="selectRun(i)">
        <strong>{{r.id}} · {{r.status}}</strong>
        <span class="revision">기준 {{r.expected_revision}} → 사용 {{r.applied_revision}}</span>
        <span>{{r.output||'완제품 미확인'}} → {{r.delivery?r.delivery.customer||'고객 미기재':'출하 미확인'}}</span>
      </button>
    </div>
    <div v-if="presenting" class="explain" aria-live="polite">
      <b :class="{warn:run.status==='미적용'}">{{run.id}} · {{run.status==='미적용'?'최신 도면 미적용':run.status==='적용'?'최신 도면 적용':'도면 확인 필요'}}</b>
      <span>기준 {{run.expected_revision}} / 사용 {{run.applied_revision}}</span>
      <span>{{run.delivery?'출하 고객 '+(run.delivery.customer||'미기재'):'출하 전표 미확인'}}</span>
    </div>
    <div v-if="dim==='2D'" class="path">
      <button v-for="(n,i) in nodes" :key="n.id" :data-node="n.id" :class="{miss:n.status==='issue',uncertain:n.status==='attention'}"
              :aria-pressed="active===n.id" @click="selectNode(n.id)">
        <small>{{i+1}} · {{n.dept}}</small>
        <strong>{{n.title}}</strong>
        <small>{{n.detail}}</small>
      </button>
    </div>
    <Space v-else linear-path :presenting="presenting" :model="model" :active="active" search-hint="ECR·ECN·도면·생산·고객 검색" @pick="selectNode($event.id)"/>
    <div class="proof">
      <strong>{{run.id}} · {{run.started_at}} 착수</strong>
      <span v-if="run.output">{{run.entry}} → {{run.product}} · {{run.output}}</span>
      <span v-else>현재 열람 범위에서 일치하는 제조 전표 미확인</span>
      <span v-if="run.delivery">→ {{run.delivery.number}} · {{run.delivery.date}} · {{run.delivery.customer||'고객 미기재'}}</span>
      <span v-else>→ 출하 고객 미확인</span>
    </div>
    <DrawingImpact v-if="showImpact&&run.status==='미적용'" :key="run.id" :run-id="run.id" @close="showImpact=false"/>
    <div v-else class="review" :class="{miss:run.status!=='적용'}">
      <b>{{current.dept}} · {{current.title}} · {{current.detail}}</b>
      <p v-if="run.status==='미적용'">생산 착수 당시 배포본은 {{run.expected_revision}}입니다.
        <button class="analyze" @click="showImpact=true">AI 영향 확인 · 부서 인계 →</button></p>
      <p v-else-if="run.status==='적용'">생산 착수 시점의 최신 출도본과 사용 도면이 일치합니다.</p>
      <p v-else>착수 시점과 적용 도면의 기록을 확인하세요.</p>
    </div>
    <div class="line">
      <button @click="$emit('drawing')">도면 원본 보기</button>
      <button v-if="run.output" @click="$emit('shipment',run.output)">{{run.output}} 출하 경로 →</button>
    </div>
    <details class="source-record">
      <summary>ECR 요청과 배포 메일 근거 · {{demo.target.ecn}}</summary>
      <p v-if="demo.ecr" class="request">
        <strong>가상 ECR · {{demo.ecr.number}}</strong> · {{demo.ecr.from_team}} → {{demo.ecr.to_team}} · {{demo.ecr.requested_at}}
        <br>{{demo.ecr.reason}}
      </p>
      <p>{{demo.target.ecn}} · 승인 {{demo.target.approved_at}} → 배포 메일 {{demo.target.sent_at||'미발송'}} · {{demo.target.mail}}</p>
    </details>
    <small>ECR·승인·메일·생산 적용은 가상 기록입니다. 도면과 제조·출하 전표는 시연 ERP의 열람 범위에서 확인합니다.</small>
  </section>
</template>

<style scoped>
.release-path{container-type:inline-size;font-size:14px;overflow-wrap:anywhere}
.release-path .line{margin:10px 0}
.release-path .line strong{font-size:17px}
.request,.proof{background:#f2f6fa;border-radius:9px;padding:9px 12px;line-height:1.55}
.request{margin:8px 0}
.proof{display:flex;gap:4px 10px;flex-wrap:wrap;margin-top:10px;font-size:13px}
.proof strong,.request strong{color:#075f66}
.source-record{padding:9px 0}
.source-record summary{cursor:pointer;color:var(--teal);font-weight:600}
.explain{display:flex;flex-wrap:wrap;gap:3px 20px;font-size:17px;align-items:center;padding:6px 0}
.explain b{font-size:19px;color:var(--teal)}.explain .warn{color:#ae3621}
.explain span+span{margin-left:auto}
.release-path button.uncertain{background:#fff9ec;color:#885115;border-color:#d5aa5b}
.release-path .path button[aria-pressed=true],.release-path .runs button[aria-pressed=true]{box-shadow:inset 0 -4px currentColor;border-color:currentColor}
.runs button{justify-items:start;justify-content:stretch;grid-template-columns:minmax(0,1fr)}
.runs button span{min-width:0;white-space:normal}
.path button strong{font-weight:720}
.path button.uncertain[aria-pressed=true]{color:#774800;background:#fff7dc;border-color:currentColor}
.runs button[aria-pressed=true] strong:before{content:"";display:inline-block;width:7px;height:7px;background:currentColor;border-radius:50%;margin:0 7px 2px 0}
.theatre{font-size:16px}
.theatre .standard{padding:6px 12px}
.theatre .standard span,.theatre .runs span,.theatre .proof{font-size:15px}
.theatre .path button{font-size:clamp(15px,1.4vw,20px);padding:18px 12px}
.theatre .path small{font-size:16px}
.theatre .runs{margin:10px 0 2px}
.theatre .runs .revision{display:none}
.theatre .standard span{color:#6b4a13}
.theatre .runs button{font-size:16px;gap:3px;padding:10px 14px 12px}
.theatre :deep(.space-tools){margin:4px 0 8px}
.theatre :deep(.world){height:clamp(325px,calc(100dvh - 388px),660px)}
.theatre :deep(.world+.muted){float:right;margin:6px 0;font-size:13px}
.theatre :deep(.legend){margin:6px 0}
.theatre .proof{clear:both}
@media(max-width:760px){
 .theatre :deep(.world){height:auto}.theatre :deep(.world+.muted){float:none}
 .theatre .path button{padding:10px}.explain span+span{margin:0}
}
@container (max-width:880px){
 .runs button{padding:9px}
 .theatre .runs button{padding:9px 8px 12px}
}
.standard,.review{border-radius:9px;background:#edf7f5;padding:10px 12px;color:#095c52}
.standard{display:flex;gap:5px 14px;flex-wrap:wrap;align-items:center}
.standard span{font-size:13px;color:#754610}
.runs,.path{display:grid;gap:9px;grid-template-columns:repeat(3,minmax(0,1fr));margin:14px 0}
.runs button,.path button{display:grid;text-align:left;gap:6px;font-size:14px;overflow-wrap:anywhere}
.runs span{font-size:13px}
.runs button[aria-pressed=true],.path button[aria-pressed=true]{box-shadow:inset 0 0 0 1px currentColor;background:#ebf8f6;color:#06675f}
.path{grid-template-columns:repeat(5,minmax(0,1fr));gap:18px}
.path button{position:relative;min-width:0;grid-template-columns:minmax(0,1fr);padding:13px 9px;align-content:start}
.path button+button:before{content:'→';position:absolute;left:-17px;top:40%;color:#137671}
.release-path .miss,.release-path button.miss[aria-pressed=true]{background:#fff1eb;color:#992e20;border-color:#d06b56}
.review{margin:10px 0;line-height:1.5}
.analyze{font-size:13px;min-height:30px;margin:4px 5px;padding:5px 9px;color:#902e1c;border-color:#e3ae97}
.review p{margin:4px 0 0}
@container(max-width:790px){
  .path button{font-size:13px;padding:9px 5px}
}
@container(max-width:630px){
  .runs,.path{grid-template-columns:1fr}
  .runs button,.path button{display:flex;align-items:center;flex-wrap:wrap;justify-content:space-between;padding:8px}
  .path button+button:before{content:'↓';top:-19px;left:12px}
}
</style>
