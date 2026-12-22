<script setup>
import {ref} from 'vue'
import HandoffForm from './HandoffForm.vue'
import {api} from './api'

const props=defineProps({report:Object,row:Object,handoffs:Array,embedded:Boolean})
defineEmits(['focus'])
const question=ref(''),answer=ref(null),pending=ref(false),error=ref('')
async function ask(){
  const text=question.value.trim()
  if(!text||pending.value)return
  const id=props.row.id
  pending.value=true
  error.value=''
  answer.value=null
  try{
    const result=await api('measurements/'+id+'/ask/','POST',{scope:'failure',question:text})
    if(result.measurement!==props.row.id)return
    answer.value={...result,question:text}
    question.value=''
  }catch(e){error.value=e.message}
  finally{pending.value=false}
}
</script>

<template>
  <section class="analysis" aria-label="AI 에이전트 불합격 설명">
    <div class="intro"><h2>불합격 분석</h2><small>{{report.method}}</small></div>
    <div class="finding">
      <div class="head"><span>실측 · NIST</span><b>불합격 사유</b>
        <RouterLink v-if="embedded" :to="'/measurements/'+row.id">원본 근거 →</RouterLink>
        <button v-else class="focus" @click="$emit('focus','fail')">원본 근거 →</button>
      </div>
      <p>{{report.finding.reason}}</p>
      <RouterLink :to="{path:'/measurements',query:{part:row.part,group_id:row.group,characteristic_status:'FAIL'}}">{{report.finding.group}} →</RouterLink>
    </div>
    <div class="scenario">
      <div class="head"><span>가상 시나리오</span><b>완제품과 출하 고객</b>
        <RouterLink v-if="embedded" :to="'/flow?failure='+row.id">영향 경로 →</RouterLink>
        <button v-else class="focus" @click="$emit('focus','customer')">가상 전표 →</button>
      </div>
      <p>{{report.impact.text}}</p>
      <small>{{report.impact.limit}}</small>
    </div>
    <div class="advice">
      <strong>다음에 할 일</strong>
      <ol><li v-for="step in report.actions" :key="step">{{step}}</li></ol>
      <HandoffForm :row="row" :initial="handoffs" :steps="report.actions"/>
    </div>
    <div class="follow-up">
      <div v-if="answer" class="reply" role="status">
        <strong>{{answer.question}}</strong>
        <small>{{answer.source}} · {{answer.method}}</small>
        <p>{{answer.text}}</p>
      </div>
      <p v-if="error" role="alert">{{error}}</p>
      <form class="filters" @submit.prevent="ask">
        <input aria-label="불합격 후속 질문" v-model="question" :disabled="pending" maxlength="240" required
          placeholder="이 항목의 원인이나 다음 조치를 물어보세요">
        <button class="primary" :disabled="!question.trim()||pending">{{pending?'확인 중…':'질문하기'}}</button>
      </form>
    </div>
  </section>
</template>

<style scoped>
.analysis{font-size:14px;line-height:1.5}
.intro,.head{display:flex;align-items:center;gap:6px 9px;flex-wrap:wrap}
.intro{justify-content:space-between;margin:15px 0 10px}
.intro h2{font-size:18px}
.analysis small,.analysis a{font-size:13px}
.analysis p{margin:6px 0}
.finding,.scenario{border-radius:10px;padding:11px 13px;margin-bottom:10px}
.finding{background:#eff9f6;border:1px solid #c6e9df;color:#163d3a}
.scenario{background:#fff8e9;border:1px solid #f1ddb1;color:#553b1b}
.scenario small{color:#734c1c}
.head span{background:#d4f0e7;color:#065e52;padding:3px 7px;border-radius:6px;font-size:12px;font-weight:700}
.scenario .head span{background:#ffe8bb;color:#754900}
.focus{margin-left:auto;min-height:25px;padding:0;background:none;color:inherit;border:0;font-size:13px}
.focus:hover{text-decoration:underline}
.advice{padding:4px}
.advice ol{margin:6px 0;padding-left:21px}
.advice li{padding:2px 0 2px 4px}
.advice li::marker{color:var(--teal);font-weight:700}
.follow-up{border-top:1px solid var(--line);margin-top:9px;padding-top:12px}
.follow-up .reply{padding:10px;background:#f0f6fb;border-radius:9px;margin-bottom:10px}
.follow-up input{font-size:14px;padding:8px}
</style>
