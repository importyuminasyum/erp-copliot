<script setup>
import {computed,nextTick,onMounted,ref} from 'vue'
import {api,useLoad,link} from './api'
import {provideFlowHandoffs,useFlowHandoffs} from './flowHandoffs'
import HandoffForm from './HandoffForm.vue'
import HandoffTrail from './HandoffTrail.vue'

const props=defineProps({runId:String})
const emit=defineEmits(['close'])
const flow=useFlowHandoffs()||provideFlowHandoffs(ref('2D'))
const requests=computed(()=>(flow?.items.value||[]).filter(r=>r.drawing_run===props.runId))
const {data:report,pending,error,run}=useLoad()
const panel=ref()
async function check(){
  await run(()=>api('agent/drawing-impact/?'+new URLSearchParams({run:props.runId})))
  await nextTick()
  panel.value?.scrollIntoView({block:'nearest'})
}
onMounted(check)
</script>

<template>
  <section ref="panel" class="drawing-impact" aria-label="AI 에이전트 도면 영향 분석">
    <div class="line">
      <strong>AI 에이전트 · {{runId}} 영향 분석</strong>
      <button @click="emit('close')">분석 닫기</button>
    </div>
    <p v-if="pending" role="status">제조 전표와 출하 시리얼을 대조하고 있습니다…</p>
    <p v-else-if="error" role="alert">{{error}} <button @click="check">다시 조회</button></p>
    <template v-else-if="report">
      <p class="reason">{{report.evidence.reason}}</p>
      <p>{{report.summary}}</p>
      <article v-for="p in report.paths" :key="p.entry+':'+p.serial">
        <small>{{p.parts.join(' · ')}} → 제조 전표 {{p.entry}}</small>
        <b>{{p.product}} · {{p.serial||'완제품 시리얼 미확인'}}</b>
        <template v-if="p.delivery">
          <RouterLink :to="link(p.delivery)">출하 고객 {{p.delivery.customer||'미기재'}} · {{p.delivery.date}} · {{p.delivery.number}} →</RouterLink>
          <small>출하된 제품은 고객 대응과 추가 출하 예정분을 확인하세요.</small>
        </template>
        <template v-else>
          <strong>출하 고객 미확인{{p.stage?' · '+p.stage:''}}</strong>
          <small>{{p.gap}} 미출하를 뜻하지 않습니다.</small>
        </template>
      </article>
      <p>품질팀은 기준 도면과 대조해 재검사하고, 영업팀은 출하 예정분의 보류 여부를 검토하세요.</p>
      <HandoffTrail v-if="requests.length" :requests="requests"/>
      <HandoffForm v-if="flow" :drawing="report" :steps="report.steps" :initial="requests"/>
      <small>가상 생산 건 · 현재 ERP 열람 범위에서 확인한 경로</small>
      <button class="reload" @click="check">영향 다시 조회</button>
    </template>
  </section>
</template>

<style scoped>
.drawing-impact{padding:14px;border:1px solid #8dcac3;border-radius:12px;background:white;color:var(--navy);font-size:14px;margin:10px 0;line-height:1.5;overflow-wrap:anywhere}
.drawing-impact p{margin:6px 0}
.drawing-impact .line strong{font-size:16px;color:#06665c}
.reason,.drawing-impact article strong{color:#993f19}
.drawing-impact article{background:#f2f6f9;border-radius:8px;display:grid;gap:4px;padding:12px}
.drawing-impact article b{font-size:16px}
.drawing-impact small{font-size:13px}
.reload,.line button{padding:4px 8px;min-height:28px;font-size:13px}
.reload{margin-left:6px}
</style>
