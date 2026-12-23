<script setup>
import {computed,nextTick,ref,watch} from 'vue'
import {api,useLoad} from './api'
import {makeSpace} from './caseSpace'
import HandoffTrail from './HandoffTrail.vue'
import {stages,useFlowHandoffs} from './flowHandoffs'
import Space from './Space.vue'
import FailureAgent from './FailureAgent.vue'
import SplitPanel from './SplitPanel.vue'

const props=defineProps({measurement:{type:[Number,String],required:true},dim:String,inline:Boolean})
defineEmits(['close'])
const {data,error,pending,run}=useLoad()
const active=ref('fail'),panel=ref('agent')
const details=ref(null)
async function focusNode(id,tab='proof'){
  active.value=id
  panel.value=tab
  await nextTick()
  if(window.matchMedia('(max-width:790px)').matches){
    details.value?.scrollIntoView({block:'start'})
  }
}
function pickNode(id){
  focusNode(id,id==='fail'?'agent':'proof')
}
function load(){
  active.value='fail'
  panel.value='agent'
  data.value=null
  run(()=>api('measurements/'+encodeURIComponent(props.measurement)+'/impact/'))
}
watch(()=>props.measurement,load,{immediate:true})
const row=computed(()=>data.value.measurement)
const flow=useFlowHandoffs()
const requests=computed(()=>flow?.items.value?.filter(r=>r.measurement===row.value.id)??data.value.handoffs)
const badges=computed(()=>Object.fromEntries(requests.value.map(r=>[
  r.kind==='reinspect'?'part':'unit',
  {text:r.department+' · '+stages[r.status].label,color:stages[r.status].color}
])))
const product=computed(()=>data.value.nodes.find(n=>n.id==='unit'))
const customer=computed(()=>data.value.nodes.find(n=>n.id==='customer'))
const selected=computed(()=>data.value.nodes.find(n=>n.id===active.value))
const model=computed(()=>{
  const areas={fail:'supply',part:'material',lot:'assembly',unit:'product',customer:'delivery'}
  const cells=data.value.nodes.map(n=>({
    ...n,area:areas[n.id],kind:n.origin==='nist'?'doc':'unit',dept:n.label,
    status:n.id==='fail'?'issue':'record',search:[n.title,n.label,n.detail].join(' ')
  }))
  const graph=makeSpace(cells,data.value.edges.map(e=>({...e,kind:e.basis==='nist'?'trace':'weak'})))
  for(const zone of graph.zones){
    const index=cells.findIndex(n=>n.area===zone.key)
    zone.title=String(index+1)
    zone.detail=cells[index].label
    zone.handoff=badges.value[cells[index].id]
  }
  return graph
})
</script>

<template>
  <section class="impact" aria-label="불합격 영향 경로">
    <div class="line">
      <h2>불합격 영향 경로</h2>
      <button @click="$emit('close')">영향 경로 닫기</button>
    </div>
    <p v-if="pending" role="status">원본 판정과 부품 연결을 확인하고 있습니다…</p>
    <p v-if="error" role="alert">{{error}} <button @click="load">다시 확인</button></p>
    <SplitPanel v-if="data">
      <section class="card map-card">
        <div class="origin">
          <div><small v-if="data.erp_group">ERPNext · {{data.erp_group}}</small><span class="fail">실측 FAIL</span> <strong>{{row.part}} · {{row.characteristic_name||row.characteristic_type}}</strong></div>
          <strong>{{row.measured_value||'미기재'}}</strong>
        </div>
        <div class="limit"><strong>가상 영향 시나리오</strong> {{data.basis}}</div>
        <HandoffTrail :requests="requests"/>
        <div class="key"><span>원본에서 확인</span><span>가상 연결</span></div>
        <div class="steps2d" v-if="dim==='2D'">
          <template v-for="(n,i) in data.nodes" :key="n.id">
            <i v-if="i" :class="data.edges[i-1].basis" aria-hidden="true"></i>
            <button :data-node="n.id" :class="[n.id,n.origin]" :aria-pressed="active===n.id"
              @click="pickNode(n.id)">
              <small>{{i+1}} · {{n.label}}</small>
              <strong>{{n.title}}</strong>
              <span>{{n.detail}}</span>
              <b v-if="badges[n.id]" class="stage-mark" :style="{background:badges[n.id].color}">{{badges[n.id].text}}</b>
            </button>
          </template>
        </div>
        <Space v-else linear-path :model="model" :active="active" :legend="['실측 부품','가상 업무','','원본 FAIL']"
          search-hint="부품·LOT·완제품·고객 검색" @pick="pickNode($event.id)"/>
        <div class="result">
          <small>가상 출하 경로 · {{data.product}}</small>
          <strong>{{product.detail}} · {{product.title}} → {{customer.title}}</strong>
          <span>{{customer.detail}} · 가상 출하 전표</span>
        </div>
        <small>불합격 항목을 누르면 AI 설명이, 다른 단계에서는 해당 근거가 열립니다.</small>
      </section>
      <template #panel>
        <div ref="details" class="card side">
        <div class="panel-tabs" aria-label="불합격 정보">
          <button :aria-pressed="panel==='agent'" @click="panel='agent'">AI 에이전트</button>
          <button :aria-pressed="panel==='proof'" @click="panel='proof'">선택 근거</button>
        </div>
        <FailureAgent v-show="panel==='agent'" :key="row.id" :report="data.agent" :handoffs="requests" :row="row" @focus="focusNode"/>
        <section v-if="panel==='proof'" class="proof">
          <span class="tag" :class="selected.origin">{{selected.origin==='nist'?'NIST 원본':'가상 업무'}}</span>
          <h2>{{selected.label}}</h2>
          <template v-if="selected.origin==='nist'">
            <p><strong>{{row.part}} · {{row.characteristic_name||row.characteristic_type}}</strong></p>
            <dl>
              <dt>원본 판정</dt><dd><span class="fail">{{row.characteristic_status}}</span></dd>
              <dt>실측값</dt><dd>{{row.measured_value||'미기재'}}</dd>
              <dt>검사 그룹</dt><dd>{{row.group_number}} · 특성 {{row.characteristic_id}}</dd>
              <dt>원본 시리얼</dt><dd>{{row.serial||'미기재'}}</dd>
              <dt>원본 파일</dt><dd>{{row.source}}</dd>
            </dl>
            <p class="hint">{{row.reason}}</p>
            <RouterLink :to="'/measurements/'+row.id">측정 상세와 검토 기록 →</RouterLink>
          </template>
          <template v-else>
            <p><strong>{{selected.title}}</strong> · {{selected.detail}}</p>
            <div v-for="d in selected.docs" :key="d.id" class="reference">
              <small>{{d.date}} · {{d.label}} · 가상</small>
              <strong>{{d.number}}</strong>
              <p>{{d.note}}</p>
            </div>
            <p class="hint">실측 부품과 가상 LOT 간의 연결은 시연용 가정입니다.</p>
            <button v-if="inline" @click="$emit('close')">검사 그룹으로 돌아가기</button>
            <RouterLink v-else :to="{path:'/flow',query:{productSearch:data.product,view:dim.toLowerCase()}}">가상 제품 전체 이력 →</RouterLink>
          </template>
        </section>
        </div>
      </template>
    </SplitPanel>
  </section>
</template>
<style scoped>
.impact{margin-top:14px}
.panel-tabs{display:grid;grid-template-columns:1fr 1fr;gap:4px;background:#ecf2f6;border-radius:10px;padding:4px}
.panel-tabs button{border:0;background:none;min-height:35px;padding:6px 8px}
.panel-tabs button[aria-pressed=true]{background:#fff;color:#00665e;box-shadow:0 1px 4px #102b4220}
.proof{padding:16px 4px 0}
@media(max-width:790px){
  .impact :deep(.primary-pane){position:static}
  .impact :deep(.resizable){display:flex;flex-direction:column}
  .impact :deep(.resizable>*){width:100%}
  .impact :deep(.side-pane){order:-1}
  .impact:has(.track) :deep(.side-pane){order:0}
}
.map-card{container-type:inline-size}
.origin,.key,.result{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.origin{justify-content:space-between;color:#972c25;font-size:17px}
.fail,.tag{font-size:13px;border-radius:6px;font-weight:700;padding:4px 7px}
.fail{background:#ffebe8;color:#9f3023}
.tag.nist{background:#e2f6f0;color:#00675a}
.tag.simulated{background:#fff0ce;color:#815000}
.limit{margin:14px 0;padding:11px 14px;background:#fff6df;border-radius:10px;font-size:14px;color:#724700}
.limit strong{margin-right:5px}
.key{gap:18px;font-size:13px;color:#365369}
.key span:before{content:'';display:inline-block;vertical-align:middle;margin-right:6px;border-top:3px solid #008579;width:26px}
.key span+span:before{border-top:3px dashed #c18415}
.steps2d{display:grid;grid-template-columns:1fr 22px 1fr 22px 1fr 22px 1fr 22px 1fr;margin:18px 0 22px;align-items:stretch}
.steps2d button{display:flex;flex-direction:column;align-items:flex-start;text-align:left;gap:9px;padding:14px 8px;
  background:#effaf6;border-color:#3a9f8b;color:#165049;overflow-wrap:anywhere}
.steps2d .fail{color:#962b27;background:#fff1ef;border-color:#e99288}
.steps2d .simulated{border:1.5px dashed #bd8320;background:#fffaf0;color:#6e4708}
.steps2d small,.steps2d span{font-size:12px;font-weight:550;color:inherit}
.stage-mark{padding:3px 6px;border-radius:6px;color:#182f43;font-size:12px;line-height:1.45}
.steps2d strong{font-size:clamp(13px,1.65cqw,17px)}
.steps2d button:is(:hover,[aria-pressed=true]){box-shadow:0 0 0 2px currentColor}
.steps2d i{position:relative;align-self:center;border-top:2px solid #048579;color:#048579}
.steps2d i:not(.nist){border-top:2px dashed #bd8320;color:#bd8320}
.steps2d i:after{content:'';position:absolute;right:1px;top:-5px;border-right:2px solid;border-top:2px solid;width:6px;height:6px;transform:rotate(45deg)}
.result{margin:14px 0;background:#102b42;color:white;padding:14px;border-radius:10px;gap:5px}
.result small,.result span{width:100%;font-size:13px;color:#bdd8ed}
.proof h2{margin-top:10px}
.reference{border-top:1px solid var(--line);padding:12px 0 0}
.impact :deep(.legend span:empty){display:none}
@container(max-width:720px){
  .steps2d{grid-template-columns:1fr}
  .steps2d button{flex-direction:row;flex-wrap:wrap;padding:9px;align-items:center}
  .steps2d i{width:16px;place-self:center;transform:rotate(90deg);margin:7px}
}
</style>
