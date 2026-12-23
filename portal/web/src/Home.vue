<script setup>
import { onMounted, ref, computed } from 'vue'
import { demoProduct, session, api, useLoad, isERP, format, link } from './api'
import {useRouter} from 'vue-router'
import {useViewState} from './viewState'
import Icon from './Icon.vue'
import ERPReviewStrip from './ERPReviewStrip.vue'
import HandoffQueue from './HandoffQueue.vue'
import { timing } from '../../../frontend/src/progressModel.ts'
const {data:inbox,run,error,pending}=useLoad()
const {data:requests, pending:loadingRequests, run:loadRequests}=useLoad()
const waiting=computed(()=>requests.value?.items?.filter(r=>r.status==='pending').length)
const stats=ref(null), notice=ref(''), loading=ref('')
async function load() {
  if (isERP()) {
    run(()=>api('home/inbox/'))
    if(session.mode==='showcase') loadRequests(()=>api('changes/'))
  }
  try {stats.value=await api('summary/')} catch(e){notice.value=e.message}
}
async function more(section) {
  const list=inbox.value.sections[section]
  loading.value=section
  try {
    const page=await api('home/inbox/?'+new URLSearchParams({section,cursor:list.next}))
    Object.assign(list,page,{items:[...list.items,...page.items]})
  } catch (e) {notice.value=e.message} finally {loading.value=''}
}
function due(row) {
  const t=timing(inbox.value.today,row.due)
  return t.late?t.days+'일 지연':t.days===0?'오늘까지':row.due || '기한 미지정'
}
const filter=useViewState('inbox','')
const product=ref('')
const router=useRouter()
function lookup(){
  if(product.value)router.push({path:'/flow',query:{productSearch:product.value}})
}
const lists=computed(()=>Object.entries(inbox.value?.sections||{}))
const label=key=>key==='assignments'?'인계받은 업무와 배정':'미처리 문서'
const delayed=row=>timing(inbox.value.today,row.due).late
const overdue=computed(()=>lists.value.flatMap(([,list])=>list.items.filter(delayed)))
const partial=computed(()=>lists.value.some(([,list])=>list.more||list.limited||list.error))
function visible(list) {
  const rows=filter.value==='late'?list.items.filter(delayed):list.items
  return [...rows].sort((a,b)=>(a.due||'9999').localeCompare(b.due||'9999'))
}
onMounted(load)
</script>
<template>
  <div class="heading home-title">
    <div><h1>{{session.nist_only?'내 업무 · NIST 공개 제조 실측 자료':'내 업무'}}</h1>
      <p v-if="session.nist_only" class="muted">NIST 공개 제조 실측 자료에서 검사 결과와 검토할 항목을 확인하세요.</p>
      <p v-else class="muted">{{session.user.teams?.join(' · ')}}<template v-if="inbox">　/　{{inbox.today}} 기준</template>
        <span v-if="session.mode==='showcase'">　/　시연 ERP · 읽기 전용</span></p>
    </div>
    <div class="line">
      <RouterLink class="button" to="/flow"><Icon name="flow"/>{{session.nist_only?'실측 흐름 보기':'전체 업무 흐름'}}</RouterLink>
      <RouterLink class="button primary" :to="isERP()?'/agent?today=1':'/agent'"><Icon name="chat"/>{{isERP()?'오늘 할 일 묻기':'에이전트에 질문'}}</RouterLink>
    </div>
  </div>
  <div v-if="isERP()" class="desk">
    <div class="inbox">
      <section class="card mail" aria-label="내 문서함">
        <p v-if="pending" role="status">ERP에서 내 업무를 확인하고 있습니다…</p>
        <p v-else-if="error" role="alert">{{error}} <button @click="load">다시 조회</button></p>
        <template v-else-if="inbox">
          <div class="line inbox-top">
            <h2>업무 목록</h2>
            <div class="line"><small v-if="partial">조회된 문서 기준</small>
              <button @click="load" :disabled="!!loading" aria-label="업무 새로고침" title="업무 새로고침"><Icon name="refresh"/></button>
            </div>
          </div>
          <div class="kpis" role="group" aria-label="업무 필터">
            <button v-for="[key,list] in lists" :key="key" :aria-pressed="filter===key"
              @click="filter=filter===key?'':key">
              {{key==='assignments'?'인계·배정':'미처리 문서'}}
              <strong>{{(list.error||list.limited)&&!list.items.length?'확인 불가':list.items.length+(list.more||list.limited?'+':'')}}</strong>
            </button>
            <button class="urgent" :class="{late:overdue.length}" :aria-pressed="filter==='late'" @click="filter=filter==='late'?'':'late'">
              <span :class="{'badge warning':overdue.length}">기한 지남</span><strong>{{partial&&!overdue.length?'확인 불가':overdue.length+(partial?'+':'')}}</strong>
            </button>
            <RouterLink to="/changes" class="approval-count" title="최근 열람 가능한 ERP 변경 요청 최대 30건 기준">
              <span>승인 대기<small>ERP 요청 · 최근 30건 내</small></span>
              <strong>{{loadingRequests?'…':waiting??'확인 불가'}}</strong>
            </RouterLink>
          </div>
          <div v-if="filter" class="line reset"><b>{{filter==='late'?'기한 지난 업무':label(filter)}}</b>
            <button @click="filter=''">전체 보기</button>
          </div>
          <p v-if="filter==='late'&&!overdue.length" class="muted empty">현재 확인한 문서 중 기한이 지난 업무가 없습니다.</p>
          <template v-for="[key,list] in lists" :key="key">
            <section v-if="!filter||filter===key||filter==='late'" class="list">
              <h3 v-if="filter!==key&&(filter!=='late'||visible(list).length)">{{label(key)}}</h3>
              <p v-if="list.error" role="alert">ERP에서 가져오지 못했습니다. <button @click="load">다시 조회</button></p>
              <p v-if="list.limited" class="hint">열람이 제한된 문서는 제외했습니다.</p>
              <p v-if="!list.items.length&&!list.error&&filter!=='late'" class="muted empty">조회 가능한 업무가 없습니다.</p>
              <RouterLink class="task work-row" v-for="row in visible(list)" :key="row.team+row.number" :to="link(row)">
                <div><strong>{{row.number}}</strong><small>{{row.from_team?row.from_team+' → ':''}}{{row.team}} · {{row.title}}</small></div>
                <div class="action">{{row.action}}<small>{{row.reason}}</small></div>
                <div class="due"><b :class="{'badge warning':delayed(row)}">{{due(row)}}</b><small v-if="delayed(row)||row.due===inbox.today">{{row.due}}</small></div>
                <Icon name="right"/>
              </RouterLink>
              <button v-if="list.more && list.next" :disabled="!!loading" @click="more(key)">더 보기</button>
            </section>
          </template>
        </template>
      </section>
      <ERPReviewStrip v-if="session.mode==='erp'" @loaded="requests=$event"/>
      <HandoffQueue v-if="session.mode==='showcase'" compact/>
    </div>
    <aside class="tools">
      <section class="card shortcuts">
        <h2>제품 이력 찾기</h2>
        <form class="product-jump" @submit.prevent="lookup">
          <input type="search" v-model.trim="product" aria-label="제품 이력 바로 검색" placeholder="제품명, 품번, ECN, LOT 등" maxlength="140" required>
          <button class="primary" aria-label="이력 검색" title="이력 검색"><Icon name="search"/></button>
        </form>
      </section>
      <section class="card shortcuts">
        <h2>부서 간 업무</h2>
        <RouterLink to="/agent?work=late"><Icon name="clock"/>부서별 미처리·지연 분석<Icon name="right"/></RouterLink>
        <RouterLink to="/agent?work=requests"><Icon name="flow"/>승인·인계 확인<Icon name="right"/></RouterLink>
        <RouterLink v-if="session.mode==='showcase'" to="/agent?work=review"><Icon name="document"/>재검사·출하 보류 요청<Icon name="right"/></RouterLink>
        <RouterLink v-else to="/agent?tool=convert"><Icon name="table"/>PDF ↔ 엑셀 변환<Icon name="right"/></RouterLink>
      </section>
      <section class="card start-actions" v-if="session.mode==='showcase'">
        <h2>시연 자료 <small>가상 사례</small></h2>
        <RouterLink to="/agent?tool=sample"><Icon name="table"/><div>성적서 → 엑셀<small>재검사 성적서 예시</small></div><Icon name="right"/></RouterLink>
        <RouterLink to="/agent?work=ecr"><Icon name="chat"/><div>설계 변경 이력<small>도면 승인과 생산 적용 대조</small></div><Icon name="right"/></RouterLink>
        <RouterLink :to="{path:'/flow',query:{productSearch:demoProduct,release:'1',view:'3d'}}"><Icon name="cube"/><div>출하 경로 보기<small>생산 건별 3D 추적</small></div><Icon name="right"/></RouterLink>
      </section>
    </aside>
  </div>
  <p v-if="notice" role="alert">{{notice}}</p>
  <section class="feature lab" v-if="stats">
    <div class="line"><div><p class="eyebrow">NIST · 공개 제조 실험</p><h2>검사 기록 검토</h2></div>
      <RouterLink class="button" to="/measurements">실측 검색 →</RouterLink></div>
    <div class="numbers">
      <RouterLink to="/measurements">전체 측정<strong>{{format(stats.total)}}</strong></RouterLink>
      <RouterLink to="/measurements?characteristic_status=FAIL">원본 FAIL<strong>{{format(stats.failed)}}</strong></RouterLink>
      <RouterLink to="/measurements?flagged=1">공차 검토 필요<strong>{{format(stats.flagged)}}</strong></RouterLink>
      <RouterLink to="/reviews?open=1">미해결 검토 글<strong>{{format(stats.open)}}</strong></RouterLink>
    </div>
    <p>검사 그룹 {{stats.groups}}개 · 내 검토 완료 {{stats.reviewed}}건 · 공개 실측 자료</p>
  </section>
  <div v-if="!isERP()" class="line tip"><span>업무 흐름에서 부품별 검사 기록과 가공 파일을 비교하세요.</span>
    <RouterLink to="/flow">업무 흐름 보기 →</RouterLink></div>
</template>

<style scoped>
.home-title p{margin:4px 0 0}
.desk{display:grid;grid-template-columns:minmax(0,1fr) minmax(300px,27%);gap:20px}
.mail{padding:0;overflow:hidden}
.mail .hint{border-radius:0;margin:0;padding:7px 20px;color:#7e511a;background:#fffaef;font-size:13px}
.mail .inbox-top>.line,.mail .inbox-top+.kpis{margin-top:0}
.inbox-top{padding:14px 20px 10px}
.inbox-top button{min-height:32px;padding:5px;border:none}
.approval-count{display:flex;align-items:center;justify-content:space-between;gap:6px;border-left:1px solid var(--line);background:#f6f8fb;padding:10px 15px;color:var(--link)}
.approval-count small{font-size:13px;color:var(--grey)}
.approval-count strong{font-size:22px}
@media(max-width:860px){.mail .kpis{display:grid;grid-template-columns:1fr 1fr}.approval-count{padding:6px 10px}.approval-count small{display:none}}
.kpis{display:flex;margin:0 20px 12px;border:1px solid var(--line);border-radius:6px;overflow:hidden}
.kpis button{flex:1;justify-content:space-between;padding:11px 17px;border:0;border-radius:0;background:#f6f8fb;font-size:15px;font-weight:500}
.kpis button+button{border-left:1px solid var(--line)}
.kpis strong{font-size:24px;line-height:1.4}
.kpis .badge{white-space:nowrap;padding:3px 5px}
.kpis button:hover,.kpis button[aria-pressed=true]{background:var(--selected-bg);box-shadow:inset 0 -3px var(--selection)}

.list h3,.reset{font-size:15px;margin:0;padding:10px 20px;color:#43596d}
.reset button{min-height:32px;padding:4px 10px}
.empty{padding:0 20px 14px}
.work-row,.work-row:last-child{display:grid;align-items:center;grid-template-columns:minmax(168px,28%) minmax(0,1fr) 98px 16px;gap:14px;padding:15px 20px;font-size:15px}
.work-row strong{font-size:16px;color:var(--navy)}
.work-row small{font-size:13px;margin-top:3px;color:var(--grey)}
.work-row .action{font-weight:550}
.work-row>.ui-icon{color:#798c9d}
.due{text-align:right;font-size:14px}
.list+.list{border-top:1px solid var(--line)}
.list>button{margin:8px 20px}
.tools h2+.product-jump{display:flex;gap:6px;margin:0 0 16px}
.product-jump input{flex:1;font-size:14px}
.product-jump button{padding:8px 10px}
.tools .card{padding:0 19px}
@media(min-width:1081px){
 .tools{background:white;align-self:start;margin-bottom:18px;border:1px solid var(--line);border-radius:5px}
 .tools .card{margin:0;border:0;border-radius:0;background:none;padding-bottom:8px}
 .tools .card+.card{border-top:1px solid var(--line)}
 .tools .card h2{padding:14px 0 10px}
}
.tools h2{display:flex;justify-content:space-between;align-items:center;font-size:17px;padding:17px 0 12px;margin:0}
.tools h2 small{font-size:13px}
.tools a{margin:0;display:grid;grid-template-columns:21px 1fr 16px;gap:12px;padding:11px 0;border-top:1px solid var(--line);align-items:center;color:var(--navy)}
.tools a:hover{text-decoration:none;color:var(--teal);background:#f6fbfb}
.tools a svg:first-child{color:var(--teal);width:20px;height:20px}
.tools a svg:last-child{color:#8091a3}
.lab{background:white;color:var(--navy);padding:17px 21px}
.lab p,.lab .numbers a{color:var(--grey)}
.lab .numbers strong{color:var(--navy);font-size:24px}
.lab .numbers{margin:12px 0}
.lab .eyebrow{color:var(--teal)}
@media(max-width:1080px){
 .desk{display:flex;flex-direction:column;gap:0}
 .tools{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:0 14px}
}
@media(max-width:710px){
 .home-title .line{gap:6px}.home-title .button{font-size:13px;padding:7px}
 .home-title .button svg{display:none}
 .work-row,.work-row:last-child{grid-template-columns:1fr auto;gap:7px;padding:13px 15px}
 .action{grid-area:2/1/3/3}.work-row>.ui-icon{display:none}
 .kpis{margin:0 12px 8px}.kpis button{display:grid;gap:1px;font-size:13px;padding:9px 3px;justify-content:center}
 .kpis strong{font-size:20px}.list h3,.inbox-top{padding:12px 14px}
}
</style>
