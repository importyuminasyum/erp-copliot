<script setup>
import { ref, onMounted, onUnmounted, computed, nextTick } from 'vue'
import { useRoute,useRouter } from 'vue-router'
import { api,session,useLoad,teams } from './api'
import { assignmentStatus } from '../../../frontend/src/progressModel.ts'
import {useViewState} from './viewState'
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
const dim=useViewState('dimension',route.query.view==='3d'?'3D':'2D')
const show3d=computed(()=>dim.value==='3D'&&session.mode!=='local'&&!route.query.ecn)
const scope=useViewState('searchScope',route.query.q||!all?'document':'product',!route.query.productSearch&&!route.query.failure)
const previous=router.options.history.state.back?.split('?')[0]
const backLabel={'/home':'내 업무','/flow':'이전 화면','/agent':'AI 에이전트'}[previous]
const directory=computed(()=>data.value?.groups?.length>1?data.value.groups.map(g=>g.team):['설계','구매','품질','생산','영업'])
if(!number&&!route.query.lot&&!route.query.ecn)provideFlowHandoffs(dim)
const model=computed(()=>caseSpace(data.value))
const selected=ref(0),step=computed(()=>data.value?.steps?.[selected.value])
const answer=ref(null),question=ref('다음에 해야 할 일과 확인할 문서를 알려줘'),asking=ref(false)
const original=ref(''),note=ref(''),printing=ref(false)
const states={confirmed:'확인',limited:'조회 제한',attention:'검토 필요',unknown:'미확인'}
function status(s){return s.approval_pending?'승인 대기':states[s.state]||'미확인'}
const steps=computed(()=>data.value?.steps?.map((s,i)=>({
  ...s,id:String(i),status:status(s),confirmed:s.state==='confirmed'&&!s.approval_pending
}))||[])
const review=computed(()=>steps.value.filter(s=>!s.confirmed))
function nextReview(){
  if(!review.value.length)return
  const target=review.value.find(s=>Number(s.id)>selected.value)||review.value[0]
  choose(Number(target.id))
}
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
const expanded=useViewState('expanded',false), expandControl=ref()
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
onMounted(()=>{
  if(expanded.value)window.addEventListener('keydown',escapeBoard)
  load()
})
</script>
<template>
  <button v-if="backLabel&&(number||route.query.lot||productActive)" class="back-view" @click="router.back()"><Icon name="left"/>{{backLabel}}{{previous==='/flow'?'으로':'로'}} 돌아가기</button>
  <div class="heading flow-heading" :class="{expanded}"><div class="line"><h1>업무 흐름{{show3d?' · 3D 개요':''}}</h1><small>{{show3d?'2D와 같은 자료 · ':''}}{{session.mode==='local'?'연습용 문서 · 가상 데이터':productActive?'제품 이력':number?'문서별 처리 단계':'ERPNext · 부서별 문서 진행 상황'}}</small></div>
    <div class="line view-switch" v-if="session.mode!=='local'&&!number&&!route.query.lot&&!route.query.ecn">
      <button v-if="data?.groups&&!productActive" class="expand-board" ref="expandControl" :aria-pressed="expanded" @click="toggleBoard">
        <Icon name="zoom"/>{{expanded?'확대 종료':'흐름도 확대'}}
      </button>
      <button v-for="m in ['2D','3D']" :key="m" :class="{primary:dim===m}" :aria-pressed="dim===m" @click="dim=m">{{m}} 보기</button>
    </div>
    <RouterLink v-if="session.mode!=='local'&&!all&&(number||route.query.lot)" to="/flow?all=1">전체 업무 흐름</RouterLink>
    <RouterLink v-if="session.mode!=='local'&&(number||route.query.lot||route.query.ecn)" :to="{path:'/flow',query:{team}}">문서 목록으로</RouterLink></div>
  <ProductSearch v-if="session.mode!=='local'&&!number&&!route.query.lot&&!route.query.ecn" :dim="dim" :other-search="scope!=='product'"
    @active="productActive=$event" @dimension="dim=$event" @example="scope='product'">
    <template #modes="{reset}">
      <div class="modes" role="group" aria-label="검색 방식">
        <button v-for="[kind,title] in [['product','제품 이력'],['document','문서 번호'],['lot','LOT 경로']]" :key="kind"
          :aria-pressed="scope===kind" @click="scope=kind;reset(false)">{{title}}</button>
      </div>
    </template>
    <template #other>
      <form v-if="scope==='document'" class="other" @submit.prevent="find()">
        <input v-model="q" aria-label="문서 검색" placeholder="문서 번호나 품번의 일부" maxlength="100"><button class="primary">문서 검색</button>
      </form>
      <form v-else class="other" @submit.prevent="getLot">
        <input v-model="lot" aria-label="LOT" placeholder="공급사부터 출하 고객까지 추적할 LOT 번호" maxlength="140" required><button class="primary">LOT 추적</button>
      </form>
    </template>
    <template #samples>
      <button @click="lot='R-2412-03';getLot()">시연 LOT 보기</button>
      <RouterLink class="button" to="/flow?ecn=1">반도체 ECN 시연</RouterLink>
    </template>
  </ProductSearch>
  <template v-if="!productActive">
  <Engineering v-if="session.mode==='local'||(route.query.ecn && session.mode==='showcase')"/>
  <div v-else-if="!number&&!route.query.lot" class="depart-links">
    <RouterLink class="button" :class="{primary:all}" :to="{path:'/flow',query:{all:'1',view:dim.toLowerCase()}}">전체 흐름</RouterLink>
    <button v-for="t in directory" :key="t" :class="{primary:!all&&t===team}" @click="team=t;q='';find()">{{t}}</button>
    <RouterLink v-if="route.query.q" :to="{path:'/flow',query:{team:all?undefined:team,view:dim.toLowerCase()}}">‘{{route.query.q}}’ 검색 해제 ×</RouterLink>
  </div>
  <p v-if="error" role="alert">{{error}} <button @click="load">다시 확인</button></p>
  <p v-if="pending">ERP 문서와 연결 관계를 확인하고 있습니다…</p>
  <ERPReviewStrip v-if="session.mode==='erp'&&(data?.docs||data?.groups&&(all||team==='품질'))" :lot="route.query.lot"/>
  <Overview v-if="data?.groups" class="card" :data="data" :dim="dim" :expanded="expanded"/>
  <Trace v-if="data?.docs" :flow="data" :initial-dimension="dim"/>
  <template v-if="data?.steps">
    <div class="line doc-heading">
      <h2>{{team}} · {{number}}</h2>
    <RouterLink v-if="data.drawing_demo_item" class="button" :to="{path:'/flow',query:{productSearch:data.drawing_demo_item,release:'1',view:dim.toLowerCase()}}">
      도면 출도와 생산 적용 · 가상 시연 →
    </RouterLink>
    </div>
    <div v-for="(task,i) in data.progress.tasks" :key="i" class="tip">
      {{assignmentStatus(data.progress,task).route}} · {{task.number}} · <b :class="{warn:assignmentStatus(data.progress,task).late}">{{assignmentStatus(data.progress,task).text}}</b>
    </div>
    <div v-if="data.progress.limited||data.progress.error" class="hint">일부 배정 정보를 확인할 수 없습니다.</div>
    <SplitPanel class="case-document">
    <div class="line case-controls">
      <div class="view-switch line"><button v-for="m in ['2D','3D']" :key="m" :class="{primary:m===dim}" :aria-pressed="dim===m" @click="dim=m">{{m}} 보기</button></div>
      <div class="line">
        <span>전체 {{steps.length}}단계 · 확인 {{steps.length-review.length}}</span>
        <button v-if="review.length" class="attention" @click="nextReview">확인 필요 {{review.length}}건 · {{review.length>1?'다음 ':''}}단계 보기 →</button>
      </div>
    </div>
    <Space v-if="dim==='3D'" :process="steps" search-hint="단계·문서 번호 검색" :model="model" :active="String(selected)" :marks="answer?.case_focus?.map(String)" @pick="choose(Number($event.id))"/>
    <section v-else class="steps" :style="{'--steps':data.steps.length}">
      <button v-for="(s,i) in steps" :key="i" :aria-pressed="i===selected" :class="{active:i===selected,unresolved:!s.confirmed,focus:answer?.case_focus?.includes(i)}" @click="choose(i)">
        <small>{{String(i+1).padStart(2,'0')}} · {{s.label}}</small><strong v-if="s.number">{{s.number}}</strong>
        <span class="badge" :class="{bad:s.state==='attention',pending:!s.confirmed}">{{s.status}}</span>
      </button>
    </section>
      <div class="step-navigation">
        <button :disabled="!selected" @click="choose(selected-1)">이전</button>
        <b>{{selected+1}}. {{step?.label}} · {{steps[selected]?.status}}</b>
        <button :disabled="selected+1>=steps.length" @click="choose(selected+1)">다음</button>
      </div>
      <aside class="card ask-document">
        <h2>문서에 질문하기</h2>
        <form class="stack" @submit.prevent="ask">
          <textarea aria-label="문서 질문" required v-model.trim="question" maxlength="500"></textarea>
          <button class="primary" :disabled="asking||!question">{{asking?'ERP 확인 중…':'근거와 함께 답변 받기'}}</button>
        </form>
        <template v-if="answer"><p class="eyebrow">{{answer.source}}</p><p class="preserve">{{answer.text}}</p></template>
      </aside>
    <template #panel>
      <section class="card selected-step" v-if="step" aria-live="polite">
        <div class="line"><h2>{{selected+1}}. {{step.label}}</h2><button v-if="step.original" :disabled="printing" @click="original?original='':print()">{{printing?'조회 중…':original?'원본 닫기':'ERP 원본 보기'}}</button></div>
        <div class="step-state"><b>{{status(step)}}</b> {{step.number}}</div>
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
.view-switch{gap:0}
.view-switch .expand-board{margin-right:12px}
.view-switch button:nth-last-child(2){border-radius:6px 0 0 6px}
.view-switch button:last-child{border-radius:0 6px 6px 0}
.back-view{background:none;border:0;min-height:32px;padding:0;margin-bottom:6px;color:var(--teal)}
.modes,.depart-links,.other{display:flex;gap:4px;align-items:center}
.modes{padding:3px;border-radius:6px;background:#edf1f5}
.modes button{color:#475f73;border:1px solid transparent;background:none;padding:5px 12px;min-height:32px}
.modes button[aria-pressed=true]{background:white;border-color:#cddce4;color:var(--teal);box-shadow:0 1px 3px #182d4012}
.other{flex:1;gap:8px}
.other input{flex:1}
.depart-links{margin:0 0 10px;flex-wrap:wrap}
.depart-links :is(button,.button){border:0;min-height:31px;background:transparent;padding:5px 14px;color:var(--grey)}
.depart-links .primary{color:white;background:var(--navy)}
.depart-links :is(button,.button):hover{background:#dceceb;color:var(--teal)}
.flow-heading.expanded~.depart-links{display:none}
@media(max-width:920px){.other{flex:1 0 100%;order:2}}
@media(max-width:540px){
  .flow-heading .line>small{display:none}
  .flow-heading h1{font-size:21px}
  .flow-heading .view-switch .expand-board{margin-right:6px}
  .modes{gap:0}.modes button{font-size:13px;padding:4px 7px}
  .depart-links{justify-content:space-between;gap:0}
  .depart-links :is(button,.button){font-size:13px;padding:5px 7px}
}
:global(.flow-heading.expanded~.product-search){display:none}
:global(.mast:has(+ .page .flow-heading.expanded)){display:none}
.flow-heading.expanded{background:#f4f6f9;position:sticky;top:0;z-index:2;padding-block:7px}
@media(max-width:540px){.flow-heading.expanded{position:static}.view-switch button{font-size:13px;padding:7px 10px}}
.step-navigation{display:none}
.case-document :deep(.primary-pane){container-type:inline-size}
@container(max-width:600px){
  .step-navigation{display:flex;gap:6px;align-items:center;justify-content:space-between;font-size:14px;margin-bottom:10px}
}
@media(max-width:790px){
  .case-document{display:flex;flex-direction:column}
  .case-document :deep(.primary-pane){display:contents}
  .case-document .ask-document{order:2}
  .case-document .step-navigation{display:flex;align-items:center;justify-content:space-between;gap:6px;font-size:14px;margin-bottom:10px}
}
.case-controls{margin-bottom:10px}
.case-controls .attention{border-color:#ecd0a2;background:#fffaed;color:#8d4808}
.steps button{display:flex;flex-direction:column;align-items:flex-start;gap:6px}
.steps button strong{margin:0}
.steps button.unresolved:not(.active){background:#fffaf0;border-color:#e5cfab}
.steps button.active{box-shadow:inset 0 -3px var(--teal)}
.steps button.focus{box-shadow:0 0 0 3px #ffbc58}
.steps button .badge{margin-top:auto}
.steps button .pending:not(.bad){background:#ffebc7;color:#814700}
.step-state{display:flex;gap:10px;align-items:center;color:#274055;font-size:15px;overflow-wrap:anywhere;margin-top:12px;padding:10px;background:#f1f5f9;border-radius:5px}
.step-state b{flex:none}
.selected-step h2{margin:0}
.selected-step .line{gap:6px}
@media(max-width:790px){
  .case-controls .line{gap:6px}
  .case-controls .line span{font-size:13px}
  .case-controls button{font-size:13px;padding:5px 8px}
}
</style>
