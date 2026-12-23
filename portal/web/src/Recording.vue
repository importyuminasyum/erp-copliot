<script setup>
import {ref,onMounted} from 'vue'
import {api,session} from './api'
import InspectionDraft from './InspectionDraft.vue'
import InspectionQueue from './InspectionQueue.vue'
import Paper from './Paper.vue'

defineProps({error:String})
defineEmits(['logout'])
const take=ref(), file=ref(), failure=ref(''), busy=ref(false)
const states={pending:'승인 대기',applied:'초안 등록 완료',applying:'처리 중',uncertain:'ERP 확인 필요',rejected:'요청 반려'}
async function load(){
  if(busy.value)return
  failure.value='';busy.value=true
  try{
    const data=await api('recording/')
    const saved=!!data.saved
    const source=await api(saved?'recording/attachment/':'recording/source/')
    file.value=new File([source],data.report.document+'.pdf',{type:'application/pdf'})
    take.value=data
  }catch(e){take.value=null;failure.value=e.message}
  finally{busy.value=false}
}
onMounted(load)
</script>

<template>
  <header class="mast">
    <div class="brand"><i class="mark"></i>ERP Copilot</div>
    <span>전용 시연 ERPNext　/　품질검사 등록</span>
    <div class="account"><span>{{session.user.name}}</span>
      <button @click="$emit('logout')">계정 전환</button>
    </div>
  </header>
  <main class="page filming">
    <div class="heading">
      <div><p class="eyebrow">ETA Robotics　·　가상 성적서　/　실제 초안 저장</p>
        <h1>{{take?.saved?'ERPNext 등록 결과':take?.manager?'품질검사 승인':'입고 성적서 등록'}}</h1></div>
      <button :disabled="busy" @click="load">다시 조회</button>
    </div>
    <p v-if="error||failure" role="alert">{{error||failure}}</p>
    <p v-if="busy" role="status">ERPNext에서 기록을 확인하고 있습니다…</p>
    <div v-if="take" class="columns">
      <section class="card">
        <div class="line"><b>{{take.saved?'ERPNext 비공개 첨부':'촬영용 원본 PDF'}}</b>
          <a :href="take.saved?'/api/recording/attachment/':'/api/recording/source/'" :download="file.name">원본 저장</a>
        </div>
        <div class="preview"><Paper :local-file="file"/></div>
      </section>
      <section class="card stack panel">
        <div class="line"><b>{{take.report.document}}</b><span class="state">{{states[take.status]||'등록 전'}}</span></div>
        <div v-if="!take.manager || take.status!=='pending'" class="fields">
          <div><small>입고 초안</small>{{take.receipt}}</div>
          <div><small>검사 LOT</small>{{take.report.lot}}</div>
          <div><small>품번</small>{{take.report.item}}</div>
          <div><small>검사 표본 수</small>{{take.saved?.samples||1}}개</div>
        </div>
        <template v-if="take.saved">
          <div class="proof">
            <small>ERPNext · Quality Inspection · Draft</small>
            <h2>{{take.saved.name}}</h2>
            <p>백래시 {{take.saved.reading}} arcmin　·　검사 결과 {{take.saved.verdict==='Rejected'?'불합격':take.saved.verdict}}</p>
            <p>비공개 PDF를 다시 내려받아 원본과 일치하는지 확인했습니다.</p>
          </div>
          <p>처리 상태는 초안입니다. 입고와 재고를 확정하지 않았습니다.</p>
        </template>
        <template v-else-if="take.manager && take.status==='pending'">
          <InspectionQueue :original="file" @processed="load"/>
        </template>
        <template v-else>
          <table>
            <thead><tr><th>검사 항목</th><th>기준</th><th>측정값</th><th>판정</th></tr></thead>
            <tbody><tr v-for="c in take.report.checks" :key="c.name">
              <td>{{c.name}}</td><td>{{c.standard}}</td><td>{{c.measured}} {{c.unit==='-'?'':c.unit}}</td>
              <td><b :class="{bad:c.verdict==='불합격'}">{{c.verdict}}</b></td>
            </tr></tbody>
          </table>
          <template v-if="!take.manager&&!take.status">
            <p>품번과 LOT를 ERPNext에서 대조하고 다른 품질 담당자에게 등록을 요청합니다.</p>
            <InspectionDraft :file="file" :take="take" :edits="0" @requested="load"/>
          </template>
          <template v-else-if="!take.status||take.status==='pending'">
            <p>{{take.manager?'등록 요청이 없습니다. 품질 등록자로 먼저 요청하세요.':'요청이 접수됐습니다. 품질 승인자로 전환해 원본을 확인하세요.'}}</p>
            <button class="primary" @click="$emit('logout')">계정 선택으로 돌아가기</button>
          </template>
          <p v-else-if="take.status==='applied'">등록이 끝났습니다. 품질 승인자로 전환하면 저장 결과를 다시 볼 수 있습니다.</p>
          <p v-else-if="take.status==='rejected'">반려한 촬영 건입니다. 새 촬영을 시작하세요.</p>
          <p v-else>중복 등록하지 말고 전용 ERP에서 해당 입고 번호를 확인하세요.</p>
        </template>
      </section>
    </div>
  </main>
</template>
<style scoped>
.filming{max-width:1380px;margin:auto;padding:24px}
.columns{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.12fr);gap:20px;align-items:start}
.preview{margin-top:14px;max-height:63vh;overflow:auto}
.preview :deep(canvas){max-width:100%;height:auto}
.panel{gap:18px;min-width:0;font-size:15px}
.fields{display:grid;grid-template-columns:1fr 1fr;gap:17px;padding:18px;background:#f3f7fb;border-radius:10px;font-weight:650}
small{display:block;font-size:14px;color:#45617a;margin-bottom:5px;font-weight:400}
.filming table{width:100%;min-width:0}
.filming td,.filming th{padding:12px 6px;font-size:14px}
.bad{color:#ae2b21}
.state,.proof{color:#055c4e;background:#e3f6ef;border-radius:7px;padding:8px 14px}
.proof{padding:20px}.proof h2{font-size:25px}
.panel :deep(.trigger){background:#154f95;color:white;min-height:44px}
.panel :deep(.drafts h2){display:none}
.panel :deep(.drafts){margin:0}
.panel :deep(article.card){border:0;padding:0;box-shadow:none}
@media(max-width:950px){.columns{grid-template-columns:1fr}.preview{max-height:350px}}
</style>
