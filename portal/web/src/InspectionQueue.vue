<script setup>
import {ref,onMounted} from 'vue'
import {api,useLoad} from './api'
const props=defineProps({original:File})
const emit=defineEmits(['processed'])
const {data,error,run}=useLoad()
const status={pending:'승인 대기',applying:'처리 중 · 장시간 지속되면 ERP 확인',rejected:'반려',applied:'초안·첨부 확인',uncertain:'반영 확인 필요 · 다시 등록하지 마세요'}
const note=ref(''),selected=ref(),file=ref(),busy=ref(false),message=ref('')
function load(){
  return run(()=>api('inspection-drafts/'))
}
defineExpose({load})
onMounted(load)
function select(row){
  selected.value=row.id;file.value=props.original||null;note.value=message.value=''
}
async function decide(row,action){
  if(busy.value)return
  const form=new FormData()
  form.set('action',action);form.set('reason',note.value)
  if(action==='approve')form.set('file',file.value)
  busy.value=true
  try{
    const reply=await api('inspection-drafts/'+row.id+'/','POST',form)
    message.value='품질검사 #'+row.id+' · '+status[reply.status]
    selected.value=null
    emit("processed",reply)
  }catch(e){message.value=e.message}
  finally{await load();busy.value=false}
}
</script>
<template>
  <p v-if="error" role="alert">{{error}}</p>
  <section v-if="data?.length||message" class="stack drafts">
    <h2>품질검사 초안 등록</h2>
    <p v-if="message" role="status">{{message}}</p>
    <article v-for="row in data" :key="row.id" class="card stack">
      <div v-if="!original" class="line"><b>#{{row.id}} · {{row.report.document}}　{{row.report.verdict}}</b>
        <strong>{{status[row.status]}} {{row.name}}</strong></div>
      <div>{{row.report.day}} · 입고 {{row.report.receipt}} · {{row.report.item}} · LOT {{row.report.lot}} · 표본 {{row.report.size}}개</div>
      <template v-if="row.decide">
        <button v-if="selected!==row.id" :disabled="busy" @click="select(row)">검사 근거 검토</button>
        <template v-else>
          <div v-for="(c,i) in row.report.checks" :key="c.name">{{c.name}} · {{c.measured}} {{c.unit}} · {{c.standard}} · {{c.verdict}} · {{i?'비고':'측정값'}}</div>
          <p v-if="original">대조 원본 · {{original.name}}　승인하면 ERPNext에 비공개로 첨부됩니다.</p>
          <label v-else>요청자와 같은 원본을 선택하세요. 승인하면 품질검사 초안에 비공개로 첨부됩니다.
            <input type="file" accept=".pdf,.xlsx" @change="file=$event.target.files[0]">
          </label>
          <label>처리 사유<input v-model.trim="note" maxlength="300"></label>
          <div class="tabs">
            <button class="primary" :disabled="busy||!file||!note" @click="decide(row,'approve')">승인하고 ERP 초안 저장</button>
            <button :disabled="busy||!note" @click="decide(row,'reject')">반려</button>
            <button :disabled="busy" @click="selected=null">취소</button>
          </div>
        </template>
      </template>
    </article>
  </section>
</template>
<style scoped>.drafts{margin-bottom:24px}.drafts label{display:grid;gap:6px}</style>
