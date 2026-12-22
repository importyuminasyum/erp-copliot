<script setup>
import {ref} from 'vue'
import {api,isERP,session} from './api'
import ChangeDetail from './ChangeDetail.vue'
import Scan from './Scan.vue'
const {result,file}=defineProps({result:Object,file:File})
const emit=defineEmits(['updated'])
const error=ref(''),busy=ref(false)
const proposal=ref(null)
async function propose(preview){
  busy.value=true;error.value=''
  try{
    const body=new FormData()
    body.set('file',file)
    body.set('preview',preview?'1':'0')
    proposal.value=await api('changes/propose/','POST',body)
    emit('updated')
  }catch(e){error.value=e.message}finally{busy.value=false}
}
</script>
<template>
  <Scan v-if="result.pages" :read="result" @updated="emit('updated')"/>
  <template v-if="result.judgment">
    <div class="inspection-head" :class="{failed:result.judgment.verdict==='불합격'}">
      <div><small>성적서 · 규칙 판정</small><h2>{{result.judgment.verdict}}</h2></div>
      <div><strong>{{result.fields.doc_no||'문서 번호 미확인'}}</strong><small>{{result.fields.item_code||'품번 미확인'}} · {{result.fields.lot_no||'LOT 미확인'}}</small></div>
      <RouterLink v-if="isERP()&&result.fields.lot_no" :to="{path:'/flow',query:{lot:result.fields.lot_no}}">LOT 영향 경로 →</RouterLink>
    </div>
    <div v-for="(check,i) in result.judgment.checks" :key="i" class="task">
      <b>{{check.name}}</b> · {{check.measured}} {{check.unit}} · {{!check.grounded?'확인 필요':check.pass?'합격':'불합격'}}
      <small v-if="check.spec_label">기준 · {{check.spec_label}}</small>
      <small v-if="check.evidence?.quote">{{check.evidence.quote}}</small>
    </div>
    <p v-if="result.judgment.missing_required.length" class="hint">누락 · {{result.judgment.missing_required.join(', ')}}</p>
    <p v-for="(reason,i) in result.judgment.review_reasons" :key="i" class="hint">{{reason.reason||reason}}</p>
    <div v-if="isERP()&&result.judgment.verdict==='불합격'" class="task">
      <button v-if="!proposal" :disabled="busy" @click="propose(true)">변경 요청 미리보기</button>
      <template v-else>
        <ChangeDetail :row="proposal"/>
        <RouterLink v-if="proposal.id" to="/changes">요청 #{{proposal.id}} · 승인 대기 →</RouterLink>
        <p v-else-if="session.mode!=='erp'||session.user.erp_read_only">읽기 전용 · ERP에 반영되지 않습니다.</p>
        <button v-else :disabled="busy" @click="propose(false)">다른 승인자에게 변경 요청하기</button>
      </template>
    </div>
  </template>
  <template v-if="result.counts"><h2>{{result.status}} · {{result.number}}</h2>
    <p v-for="note in result.notes" :key="note">{{note}}</p>
    <div class="scroll"><table><thead><tr><th>항목</th><th>업로드</th><th>ERP</th><th>결과</th></tr></thead>
      <tbody><tr v-for="(c,i) in result.checks" :key="i"><td>{{c.field}}</td><td>{{c.source}}</td><td>{{c.erp}}</td><td :class="{warn:c.status!=='일치'}">{{c.status}}</td></tr></tbody></table></div>
  </template>
  <p v-if="error" role="alert">{{error}}</p>
</template>

<style scoped>
.inspection-head{display:flex;align-items:center;flex-wrap:wrap;justify-content:space-between;gap:10px;background:#e9f5f3;color:#095c52;border-radius:12px;padding:12px 16px;margin-block:10px}
.inspection-head.failed{background:#fff0e9;color:#9e3b14}
</style>