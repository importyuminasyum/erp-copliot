<script setup>
import {computed,ref} from 'vue'
import {drawingLink} from './api'
import {stages,useFlowHandoffs} from './flowHandoffs'

const props=defineProps({requests:Array,department:String})
const flow=useFlowHandoffs()
const expanded=ref(false)
const order={rejected:0,pending:1,approved:2,received:3,cancelled:4}
const rows=computed(()=>{
  if(props.requests)return [...props.requests].sort((a,b)=>Number(a.kind==='hold')-Number(b.kind==='hold'))
  return (flow?.items.value||[]).filter(r=>!props.department||r.department===props.department)
    .sort((a,b)=>order[a.status]-order[b.status])
})
const counts=computed(()=>Object.entries(stages).map(([state,s])=>({
  label:s.label,n:rows.value.filter(r=>r.status===state).length
})).filter(s=>s.n))
function next(r){
  switch(r.status){
    case 'pending':return '승인자 검토 필요'
    case 'approved':
    case 'received':return r.reviewer+' 승인'
    case 'rejected':return r.reviewer+' 반려'
    case 'cancelled':return '요청자 취소'
  }
}
function destination(r){
  if(r.status==='rejected')return '요청자 재검토'
  if(r.status==='cancelled')return '인계 종료'
  if(r.status==='received')return r.recipient+' 접수'
  return r.department+(r.status==='approved'?' 접수 필요':' 접수 전')
}
function path(r){
  if(r.drawing_run)return drawingLink(r.drawing_run,flow.dim.value.toLowerCase())
  return {path:'/flow',query:{failure:r.measurement,view:flow.dim.value.toLowerCase()}}
}
</script>
<template>
  <section v-if="flow&&(requests||rows.length||flow.error.value)" class="trail" :aria-label="rows.some(r=>r.drawing_run)?'도면·품질 인계 현황':'불합격 부서 인계 현황'">
    <div class="trail-head">
      <strong>부서 인계 <span>시연 · ERP 미반영</span></strong>
      <span v-if="!rows.length&&!flow.error.value">{{flow.pending.value?'조회 중…':'조회 가능한 요청 없음'}}</span>
      <span v-if="rows.length>3">{{counts.map(x=>x.label+' '+x.n).join(' · ')}}</span>
      <button type="button" :disabled="flow.pending.value" @click="flow.reload">상태 새로고침</button>
    </div>
    <p v-if="flow.error.value" role="alert">인계 현황을 확인할 수 없습니다. {{flow.error.value}}</p>
    <div v-else aria-live="polite">
      <div class="track" v-for="r in expanded?rows:rows.slice(0,3)" :key="r.id" :data-status="r.status" :data-kind="r.kind">
        <RouterLink v-if="!requests" class="source-link" :to="path(r)">
          {{r.part}} · {{r.characteristic}} · {{r.drawing_run?'생산':'검사'}} {{r.group}} ↗
        </RouterLink>
        <RouterLink class="route-link" :to="'/changes?handoff='+r.id">
          <b>#{{r.number}} {{r.title}} → {{r.department}}</b>
          <span class="chip">{{stages[r.status].label}}</span>
          <span class="route-steps">
            <span>{{r.requester}} 요청</span>
            <span>{{next(r)}}</span>
            <strong>{{destination(r)}}</strong>
          </span>
          <span class="open">상세 ›</span>
        </RouterLink>
        <div v-if="r.status==='rejected'" class="reason"><b>반려 사유</b>　{{r.decision}}</div>
      </div>
    </div>
    <button v-if="rows.length>3" class="more" @click="expanded=!expanded">{{expanded?'접기':'인계 '+rows.length+'건 모두 보기'}}</button>
  </section>
</template>
<style scoped>
.trail{container-type:inline-size;background:#f7fafc;border:1px solid #d7e2ec;border-radius:12px;margin:12px 0;padding:8px 12px;overflow-wrap:anywhere;font-size:13px;color:#1a354e;text-align:left}
.trail-head{display:flex;align-items:center;flex-wrap:wrap;gap:4px 12px;padding-bottom:6px}
.trail-head strong{font-size:14px}
.trail-head span{font-size:13px;color:#506880;font-weight:500;margin-left:5px}
.trail button{min-height:26px;padding:4px 7px;font-size:13px;background:white;margin-left:auto;display:block}
.track{--ink:#7a4600;--fill:#ffedc4;border-top:1px solid #dbe5ed;padding:7px 0 4px}
.track[data-status=approved]{--ink:#164d9b;--fill:#dfedff}
.track[data-status=received]{--ink:#065b49;--fill:#d5f5ea}
.track[data-status=rejected]{--ink:#9b2b2e;--fill:#ffe2e3}
.track[data-status=cancelled]{--ink:#41516a;--fill:#e3e9f0}
.route-link{display:grid;grid-template-columns:165px 78px 1fr auto;align-items:center;gap:4px 10px;color:inherit;font-weight:500}
.route-link:hover{text-decoration:none;background:#ecf3f8;border-radius:6px}
.route-link b{font-size:14px;letter-spacing:-.3px}
.source-link{display:inline-block;margin-bottom:4px}
.chip{font-weight:700;background:var(--fill);color:var(--ink);padding:4px;border-radius:6px;text-align:center}
.route-steps{display:flex;flex-wrap:wrap;align-items:center;gap:2px 7px;font-size:13px;color:#435d73}
.route-steps>*+*:before{content:'→';color:#64839e;margin-right:7px}
.route-steps strong{color:var(--ink)}
.open{font-weight:650;color:#006965;white-space:nowrap}
.reason{color:var(--ink);margin:4px 0}
.more{margin-top:6px}
@container(max-width:750px){
 .route-link{grid-template-columns:auto 74px auto}
 .route-steps{grid-column:1/-1;grid-row:2}
 .open{justify-self:end}
}
@container(max-width:330px){
 .route-link{grid-template-columns:1fr 68px}
 .open{display:none}
 .route-link b{font-size:13px}
}
</style>
