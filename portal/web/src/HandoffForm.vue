<script setup>
import {nextTick,ref} from 'vue'
import {api} from './api'
import {useFlowHandoffs} from './flowHandoffs'

const props=defineProps({row:Object,initial:Array,steps:Array,drawing:Object})
const flow=useFlowHandoffs()
const options=[
  {kind:'reinspect',title:'재검사 요청',team:'품질',note:props.steps[0]},
  {kind:'hold',title:'출하 보류 요청',team:'영업',note:props.drawing?.steps[1]||'가상 전표는 출하 완료 상태입니다. 동일 LOT의 추가 출하 예정분을 확인하고 보류 여부를 검토해 주세요.'}
]
const draft=ref(null),note=ref(''),busy=ref(false),error=ref(''),field=ref(null),sent=ref('')
const existing=kind=>props.initial?.find(x=>x.kind===kind&&!['cancelled','rejected'].includes(x.status))
async function start(option){
  draft.value=option
  note.value=option.note
  error.value=''
  sent.value=''
  await nextTick()
  field.value?.focus({preventScroll:true})
  field.value?.form?.scrollIntoView({block:'nearest'})
}
async function submit(){
  if(!draft.value||existing(draft.value.kind)||!note.value.trim()||busy.value)return
  busy.value=true
  error.value=''
  try{
    const target=props.drawing?{drawing_run:props.drawing.run,ticket:props.drawing.ticket}:{measurement:props.row.id}
    const item=await api('handoffs/','POST',{...target,kind:draft.value.kind,note:note.value.trim()})
    flow.submitted(item,props.row)
    sent.value='#'+item.number+' '+item.title+'을 '+item.department+' 부서에 인계했습니다.'
    draft.value=null
  }catch(e){error.value=e.message;flow.reload()}
  finally{busy.value=false}
}
</script>
<template>
  <div class="handoff">
    <div class="choices">
      <template v-for="option in options" :key="option.kind">
        <RouterLink v-if="existing(option.kind)" class="button" :to="'/changes?handoff='+existing(option.kind).id">
          {{option.title}} · {{existing(option.kind).label}} →
        </RouterLink>
        <button v-else :disabled="busy" :aria-pressed="draft?.kind===option.kind" @click="start(option)">
          {{option.title}} <span>→ {{option.team}}</span>
        </button>
      </template>
    </div>
    <form v-if="draft&&!existing(draft.kind)" @submit.prevent="submit">
      <strong>{{draft.title}} · {{draft.team}} 부서</strong>
      <p v-if="drawing">{{drawing.evidence.reason}} · 가상 시연</p>
      <p v-else>NIST 실측 · {{row.part}} / {{row.characteristic_name||row.characteristic_type}} · 그룹 {{row.group_number}}</p>
      <p v-if="!drawing&&draft.kind==='hold'">가상 전표는 출하 완료 상태입니다. 추가 출하분을 대상으로 검토합니다.</p>
      <label>인계 내용<textarea ref="field" v-model="note" required maxlength="300" :disabled="busy"/></label>
      <small v-if="drawing">도면 개정과 생산 건을 인계합니다. 고객 정보와 전표는 담당자가 본인 ERP 권한으로 조회합니다. 승인 후 접수할 수 있습니다.</small>
      <small v-else>실측 근거와 가상 경로를 첨부합니다. 담당 부서는 승인 후 접수할 수 있습니다.</small>
      <div class="line">
        <button class="primary" :disabled="!note.trim()||busy">{{busy?'인계 중…':'요청 생성 및 인계'}}</button>
        <button type="button" :disabled="busy" @click="draft=null;error=''">취소</button>
      </div>
    </form>
    <p v-if="sent" class="tip" role="status">{{sent}}</p>
    <p v-if="error" role="alert">{{error}} <RouterLink to="/changes">변경 요청 보기 →</RouterLink></p>
    <small>시연용 인계입니다. 승인해도 실제 ERP 변경이나 고객 통지는 없습니다.</small>
  </div>
</template>
<style scoped>
.choices{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(155px,100%),1fr));gap:8px;margin:10px 0}
.choices>*{padding:8px;color:var(--teal);border-color:#98c7c2;gap:6px;font-size:13px;text-align:center}
.choices [aria-pressed=true]{background:#dff4f0}
.choices span{font-weight:500}
form{padding:12px;margin-bottom:8px;background:#f0f6f9;border-radius:10px}
form small{margin:6px 0 10px}
small{font-size:13px}
textarea{font-weight:400;min-height:80px}
</style>
