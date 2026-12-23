<script setup>
import { ref, onMounted, onUnmounted, computed, nextTick } from 'vue'
import { useRoute,useRouter } from 'vue-router'
import { api,session,useLoad,teams } from './api'
import { assignmentStatus } from '../../../frontend/src/progressModel.ts'
import Icon from './Icon.vue'
import SplitPanel from './SplitPanel.vue'
import Space from './Space.vue'
import {caseSpace} from './caseSpace'
import Engineering from './Engineering.vue'
import Overview from './Overview.vue'
import {provideFlowHandoffs} from './flowHandoffs'
import ProductSearch from './ProductSearch.vue'
const productActive=ref(false)
import ERPReviewStrip from './ERPReviewStrip.vue'
import Trace from './Trace.vue'
const route=useRoute(),router=useRouter()
const initial=session.user.teams.map(t=>t.replace(/^시연 /,'')).find(t=>teams.includes(t))
const all=(route.query.all==='1'||!route.query.team)&&!route.query.number&&!route.query.lot
const team=ref(all?'':route.query.team||initial||'구매'), number=route.query.number
const lot=ref(route.query.lot||''), q=ref(route.query.q||''),offset=ref(Number(route.query.offset||0))
const {data,error,pending,run}=useLoad()
const dim=ref(route.query.view==='3d'?'3D':'2D')
if(!number&&!route.query.lot&&!route.query.ecn)provideFlowHandoffs(dim)
const model=computed(()=>caseSpace(data.value))
const selected=ref(0),step=computed(()=>data.value?.steps?.[selected.value])
const answer=ref(null),question=ref('다음에 해야 할 일과 확인할 문서를 알려줘'),asking=ref(false)
const original=ref(''),note=ref(''),printing=ref(false)
const states={confirmed:'확인',limited:'조회 제한',attention:'검토 필요',unknown:'미확인'}
let sequence=0
function choose(i){selected.value=i;original.value='';note.value='';printing.value=false;sequence++}
function find(n=0){
  router.push({path:'/flow',query:{...(dim.value==='3D'?{view:'3d'}:{}),...(all&&!team.value?{all:'1'}:{team:team.value}),q:q.value,offset:n}})
}
function getLot(){if(lot.value.trim()) router.push({path:'/flow',query:{lot:lot.value.trim(),...(dim.value==='3D'?{view:'3d'}:{})}})}
function load(){
  if (session.mode==='showcase'&&route.query.failure&&!number&&!route.query.lot&&!route.query.ecn) return
  if (session.mode==='local'||(route.query.ecn&&session.mode==='showcase')) return
  if (all) return run(()=>api('workcases/overview/?'+new URLSearchParams({q:q.value,offset:offset.value})))
  if (route.query.lot) return run(()=>api('batch/?'+new URLSearchParams({lot:route.query.lot})))
  if (number) return run(()=>api('workcases/flow/?'+new URLSearchParams({team:team.value,number})))
  run(()=>api('workcases/documents/?'+new URLSearchParams({team:team.value,q:q.value,offset:offset.value})))
}
async function print(){
  const ticket=++sequence
  printing.value=true;note.value=''
  try {
    const result=await api('workcases/original/?'+new URLSearchParams({team:team.value,number,index:selected.value,kind:step.value.kind,step_number:step.value.number}))
    if(ticket===sequence) original.value=result.print
  } catch(e){if(ticket===sequence) note.value=e.message} finally{if(ticket===sequence)printing.value=false}
}
async function ask() {
  asking.value=true;answer.value=null
  try {answer.value=await api('agent/ask/','POST',{question:question.value,team:team.value,number})}
  catch(e){answer.value={text:e.message}}finally{asking.value=false}
}
const expanded=ref(false), expandControl=ref()
function escapeBoard(event){
  if(event.key==='Escape' && expanded.value)toggleBoard()
}
function toggleBoard(){
  expanded.value=!expanded.value
  if(expanded.value)window.addEventListener('keydown',escapeBoard)
  else window.removeEventListener('keydown',escapeBoard)
  nextTick(()=>{
    window.scrollTo(0,0)
    expandControl.value?.focus({preventScroll:true})
  })
}
onUnmounted(()=>window.removeEventListener('keydown',escapeBoard))
onMounted(load)
</script>
<template>
  <div class="heading flow-heading" :class="{expanded}"><div class="line"><h1>업무 흐름</h1><small>{{session.mode==='local'?'연습용 문서 · 가상 데이터':'ERPNext · 부서별 문서 진행 상황'}}</small></div>
    <div class="line view-switch" v-if="session.mode!=='local'&&!number&&!route.query.lot&&!route.query.ecn">
      <button v-if="data?.groups&&!productActive" class="expand-board" ref="expandControl" :aria-pressed="expanded" @click="toggleBoard">
        <Icon name="zoom"/>{{expanded?'확대 종료':'흐름도 확대'}}
      </button>
      <button v-for="m in ['2D','3D']" :key="m" :class="{primary:dim===m}" :aria-pressed="dim===m" @click="dim=m">{{m}} 보기</button>
    </div>
    <RouterLink v-if="session.mode!=='local'&&!all&&(number||route.query.lot)" to="/flow?all=1">전체 업무 흐름</RouterLink>
    <RouterLink v-if="session.mode!=='local'&&(number||route.query.lot||route.query.ecn)" :to="{path:'/flow',query:{team}}">문서 목록으로</RouterLink></div>
  <ProductSearch v-if="session.mode!=='local'&&!number&&!route.query.lot&&!route.query.ecn" :dim="dim" @active="productActive=$event" @dimension="dim=$event"/>
  <template v-if="!productActive">
  <Engineering v-if="session.mode==='local'||(route.query.ecn && session.mode==='showcase')"/>
  <div v-else-if="!number&&!route.query.lot" class="card find-panel">
    <div class="tabs"><RouterLink class="button" :class="{primary:all}" :to="{path:'/flow',query:{all:'1',view:dim.toLowerCase()}}">전체 흐름</RouterLink>
      <button v-for="t in teams" :key="t" :class="{primary:!all&&t===team}" @click="team=t;q='';find()">{{t}}</button></div>
    <form class="filters" @submit.prevent="find()">
      <input v-model="q" aria-label="문서 검색" placeholder="문서 번호나 품번의 일부" maxlength="100"><button class="primary">문서 검색</button>
    </form>
    <form class="filters" @submit.prevent="getLot">
      <input v-model="lot" aria-label="LOT" placeholder="LOT 번호로 공급사부터 출하 고객까지 추적" maxlength="140" required><button>LOT 추적</button>
      <button v-if="session.mode==='showcase'" type="button" @click="lot='R-2412-03';getLot()">시연 LOT 보기</button>
      <RouterLink v-if="session.mode==='showcase'" class="button" to="/flow?ecn=1">반도체 ECN 시연</RouterLink>
    </form>
  </div>
  <p v-if="error" role="alert">{{error}} <button @click="load">다시 확인</button></p>
  <p v-if="pending">ERP 문서와 연결 관계를 확인하고 있습니다…</p>
  <ERPReviewStrip v-if="session.mode==='erp'&&(data?.docs||data?.groups&&(all||team==='품질'))" :lot="route.query.lot"/>
  <Overview v-if="data?.groups" class="card" :data="data" :dim="dim" :expanded="expanded"/>
  <Trace v-if="data?.docs" :flow="data" :initial-dimension="dim"/>
  <template v-if="data?.steps">
    <div class="line"><h2>{{team}} · {{number}}</h2><span>단계를 선택하면 근거가 열립니다.</span></div>
    <RouterLink v-if="data.drawing_demo_item" class="button" :to="{path:'/flow',query:{productSearch:data.drawing_demo_item,release:'1',view:dim.toLowerCase()}}">
      도면 출도와 생산 적용 · 가상 시연 →
    </RouterLink>
    <div v-for="(task,i) in data.progress.tasks" :key="i" class="tip">
      {{assignmentStatus(data.progress,task).route}} · {{task.number}} · <b :class="{warn:assignmentStatus(data.progress,task).late}">{{assignmentStatus(data.progress,task).text}}</b>
    </div>
    <div v-if="data.progress.limited||data.progress.error" class="hint">일부 배정 정보를 확인할 수 없습니다.</div>
    <SplitPanel>
    <div class="tabs"><button v-for="m in ['2D','3D']" :key="m" :class="{primary:m===dim}" @click="dim=m">{{m}} 보기</button></div>
    <Space v-if="dim==='3D'" :model="model" :active="String(selected)" :marks="answer?.case_focus?.map(String)" @pick="choose(Number($event.id))"/>
    <section v-else class="steps" :style="{'--steps':data.steps.length}">
      <button v-for="(s,i) in data.steps" :key="i" :class="{active:i===selected,focus:answer?.case_focus?.includes(i)}" @click="choose(i)">
        <small>{{String(i+1).padStart(2,'0')}} · {{s.label}}</small><strong>{{s.number||states[s.state]}}</strong>
        <span class="badge" :class="{bad:s.state!=='confirmed'||s.approval_pending}">{{s.approval_pending?'승인 대기':states[s.state]}}</span>
      </button>
    </section>
      <aside class="card">
        <h2>문서에 질문하기</h2>
        <form class="stack" @submit.prevent="ask">
          <textarea aria-label="문서 질문" required v-model.trim="question" maxlength="500"></textarea>
          <button class="primary" :disabled="asking||!question">{{asking?'ERP 확인 중…':'근거와 함께 답변 받기'}}</button>
        </form>
        <template v-if="answer"><p class="eyebrow">{{answer.source}}</p><p class="preserve">{{answer.text}}</p></template>
      </aside>
    <template #panel>
      <section class="card" v-if="step">
        <div class="line"><h2>{{step.label}}</h2><button v-if="step.original" :disabled="printing" @click="original?original='':print()">{{printing?'조회 중…':original?'원본 닫기':'ERP 원본 보기'}}</button></div>
        <p v-if="step.via" class="muted">{{step.via}}</p>
        <p v-for="(fact,i) in step.facts" :key="i">{{fact}}</p>
        <div class="tip" v-if="step.action">{{step.action}}</div>
        <p v-if="note" role="alert">{{note}}</p>
        <!-- The shared ERP print parser only emits allowlisted formatting and escaped text. -->
        <div v-if="original" class="printed" v-html="original"></div>
      </section>
    </template>
    </SplitPanel>
  </template>
  </template>
</template>

<style scoped>
.flow-heading{margin-bottom:12px}
.find-panel{display:grid;gap:10px;padding:12px 16px;margin-bottom:12px}
.find-panel .filters{margin:0}
@media(min-width:1080px){
  .find-panel{grid-template-columns:minmax(0,4fr) minmax(0,5fr)}
  .find-panel .tabs{grid-column:1/-1}
  .find-panel :is(input,button,.button){padding:7px 12px;min-height:35px}
  .find-panel .filters>input{flex:1 1 155px}
}
.view-switch{gap:0}
.view-switch .expand-board{margin-right:12px}
.view-switch button:nth-last-child(2){border-radius:6px 0 0 6px}
.view-switch button:last-child{border-radius:0 6px 6px 0}
.find-panel .tabs{gap:4px}
.find-panel .tabs :is(button,.button){border:none;background:none;color:var(--grey);border-radius:0;padding:5px 13px;border-bottom:2px solid transparent}
.find-panel .tabs .primary,.find-panel .tabs :is(button,.button):hover{border-color:var(--teal);color:var(--teal);background:#f1f7f7;text-decoration:none}
.find-panel .tabs{border-bottom:1px solid var(--line)}
@media(max-width:600px){.find-panel .tabs :is(button,.button){padding:6px 7px}}
.flow-heading.expanded~.find-panel{display:none}
:global(.flow-heading.expanded~.product-search){display:none}
:global(.mast:has(+ .page .flow-heading.expanded)){display:none}
.flow-heading.expanded{background:#f4f6f9;position:sticky;top:0;z-index:2;padding-block:7px}
@media(max-width:540px){.flow-heading.expanded{position:static}.view-switch button{font-size:13px;padding:7px 10px}}
</style>
