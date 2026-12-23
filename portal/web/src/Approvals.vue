<script setup>
import {onMounted,ref} from 'vue'
import {api,useLoad,isERP,session} from './api'
import HandoffQueue from './HandoffQueue.vue'
import InspectionQueue from './InspectionQueue.vue'
import ChangeDetail from './ChangeDetail.vue'
const inspections=ref(null)
const {run,data,error,pending}=useLoad()
const reason=ref(''),selected=ref(null),action=ref(''),busy=ref(false),message=ref('')
const states={pending:'승인 대기',applying:'반영 중',recovering:'재확인 중',rejected:'거절',applied:'반영 완료',uncertain:'반영 확인 필요',failed:'미반영 · 새 요청 필요',stale:'ERP 변경 · 재검사 필요'}
const buttons={approve:'승인하고 ERP 반영',reject:'요청 거절',recover:'ERP 확인 후 누락 기록만 반영'}
const handoffs=ref(null)
function refresh(){
  handoffs.value?.reload()
  inspections.value?.load()
  selected.value=null
  if(isERP())return run(()=>api('changes/'))
}
function choose(row,key){
  selected.value=row.id;action.value=key;reason.value='';message.value=''
}
async function decide(row){
  busy.value=true
  try{
    const result=await api('changes/'+row.id+'/','POST',{action:action.value,version:row.version,reason:reason.value})
    message.value='#'+row.id+' · '+states[result.status]
  }catch(e){message.value=e.message}
  finally{await refresh();busy.value=false}
}
onMounted(()=>{if(isERP())run(()=>api('changes/'))})
</script>
<template>
  <div class="heading"><div><p class="eyebrow">부서 인계와 ERP 반영 이력</p><h1>요청·승인</h1></div>
    <button @click="refresh" :disabled="busy||pending">새로고침</button></div>
  <HandoffQueue v-if="session.mode==='showcase'&&isERP()" ref="handoffs"/>
  <InspectionQueue v-if="isERP()&&session.mode==='erp'" ref="inspections"/>
  <h2>ERP 변경 · 품질 성적서와 LOT 사용 중지</h2>
  <p role="alert" v-if="error">{{error}}</p>
  <p v-if="message" role="status" class="tip">{{message}}</p>
  <p v-if="pending">현재 ERP 열람 권한을 확인하고 있습니다…</p>
  <section v-else-if="data" class="stack">
    <p v-if="!data.writable" class="tip">읽기 전용입니다. AI 에이전트에서 불합격 성적서로 변경 요청을 미리 볼 수 있습니다.</p>
    <p class="muted">현재 열람 가능한 최근 30건 · 작성자와 같은 부서의 다른 승인자가 확인합니다.</p>
    <RouterLink to="/agent">AI 에이전트에서 성적서 검사 →</RouterLink>
    <div v-if="!data.items.length" class="card">표시할 요청이 없습니다.</div>
    <article class="card" v-for="row in data.items" :key="row.id">
      <div class="line"><b>#{{row.id}} · {{states[row.status]}} {{row.mine?' · 내 요청':''}}</b><small>{{new Date(row.updated).toLocaleString('ko-KR')}}</small></div>
      <ChangeDetail :row="row"/>
      <div v-if="row.can_decide&&selected!==row.id" class="tabs">
        <template v-if="row.status==='pending'">
          <button :disabled="busy" @click="choose(row,'approve')">승인 검토</button>
          <button :disabled="busy" @click="choose(row,'reject')">거절 검토</button>
        </template>
        <button v-if="row.can_recover" :disabled="busy" @click="choose(row,'recover')">반영 내역 재확인</button>
      </div>
      <form v-if="selected===row.id" @submit.prevent="decide(row)" class="stack">
        <p v-if="action!=='reject'" class="hint">확정하면 ERPNext에 변경 사항이 기록됩니다. 대상과 근거를 확인하세요.</p>
        <label>처리 사유<input v-model.trim="reason" required maxlength="300" :disabled="busy"></label>
        <div class="tabs"><button class="primary" :disabled="busy||!reason">{{buttons[action]}}</button>
          <button type="button" :disabled="busy" @click="selected=null">취소</button></div>
      </form>
    </article>
  </section>
</template>
