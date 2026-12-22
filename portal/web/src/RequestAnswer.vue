<script setup>
import {computed,ref} from 'vue'
import {api,session,useLoad,drawingLink} from './api'
import {provideFlowHandoffs} from './flowHandoffs'
import FailureAgent from './FailureAgent.vue'

const props=defineProps({answer:Object})
const demo=session.mode==='showcase'
const {data:page,pending,error,run}=useLoad()
const detail=useLoad()
const term=ref(''),show=ref(false),expanded=ref(false)
const flow=provideFlowHandoffs(ref('2D'))
const states={pending:'승인 대기',applying:'반영 중',recovering:'재확인 중',rejected:'거절',applied:'반영 완료',uncertain:'반영 확인 필요',failed:'미반영',stale:'재검사 필요'}
const review=computed(()=>detail.data.value)
const related=computed(()=>flow?.items.value?.filter(r=>r.measurement===review.value.measurement.id)??review.value.handoffs)
function search(){
  show.value=true
  return run(()=>api('measurements/?'+new URLSearchParams({characteristic_status:'FAIL',q:term.value.trim()})))
}
function choose(id){
  show.value=false
  detail.data.value=null
  return detail.run(()=>api('measurements/'+id+'/impact/'))
}
</script>
<template>
  <div class="aftercare">
    <small v-if="answer.changes.length">ERP 변경 요청 · 최근 조회 결과 중 최대 5건</small>
    <RouterLink class="task" v-for="c in answer.changes" :key="c.id" to="/changes">#{{c.id}} · {{c.document}} · {{c.lot}} · {{states[c.status]}}</RouterLink>
    <small v-if="answer.handoffs.length">시연 인계 · 질문 시점 기준</small>
    <div v-for="r in answer.handoffs.slice(0,expanded?answer.handoffs.length:4)" :key="r.id" class="request-line">
      <RouterLink :to="'/changes?handoff='+r.id">#{{r.number}} {{r.title}} → {{r.department}} · {{r.label}}</RouterLink>
      <RouterLink v-if="r.drawing_run" :to="drawingLink(r.drawing_run)">{{r.drawing_run}} · 도면 미적용 근거 →</RouterLink>
      <button v-else @click="choose(r.measurement)">{{r.part}} · {{r.characteristic}} 근거</button>
      <small v-if="r.decision">반려 사유　{{r.decision}}</small>
    </div>
    <div class="tabs">
      <button v-if="answer.handoffs.length>4" @click="expanded=!expanded">{{expanded?'접기':'모든 인계 보기'}}</button>
      <button v-if="demo" class="primary" @click="search()">불합격 항목 선택</button>
      <RouterLink to="/changes">변경 요청과 처리 이력 →</RouterLink>
    </div>
    <template v-if="show">
      <form class="filters" @submit.prevent="search()">
        <input type="search" v-model="term" aria-label="인계할 실측 검색" placeholder="부품명, 특성명, 검사 그룹" maxlength="100">
        <button :disabled="pending">실측 검색</button>
      </form>
      <p v-if="error" role="alert">{{error}}</p>
      <small v-else-if="pending">불합격 항목을 찾고 있습니다…</small>
      <template v-else-if="page">
        <small>원본 FAIL {{page.count}}건</small>
        <div class="results">
          <button v-for="r in page.results" :key="r.id" @click="choose(r.id)">
            {{r.part}} · 그룹 {{r.group_number}} · {{r.characteristic_name||r.characteristic_type}} · {{r.measured_value||'미기재'}}
          </button>
        </div>
        <RouterLink to="/measurements?characteristic_status=FAIL">전체 목록 보기 →</RouterLink>
      </template>
    </template>
    <p v-else-if="detail.pending.value">판정과 관련 요청을 확인합니다…</p>
    <p v-else-if="detail.error.value" role="alert">{{detail.error.value}}</p>
    <FailureAgent v-else-if="review" embedded :key="review.measurement.id" :report="review.agent"
      :row="review.measurement" :handoffs="related"/>
  </div>
</template>
<style scoped>
.aftercare{max-width:840px}
.request-line{display:flex;align-items:center;gap:6px 12px;justify-content:space-between;flex-wrap:wrap;border-bottom:1px solid var(--line);padding:7px 0}
.request-line small{width:100%;color:#972c25}
.request-line button,.results button{min-height:32px;padding:6px 10px;font-size:13px}
.results{display:grid;gap:5px;max-height:200px;overflow:auto;margin:7px 0}
.results button{justify-content:start;text-align:left}
</style>
