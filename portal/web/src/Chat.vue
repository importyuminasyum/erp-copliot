<script setup>
import {ref} from 'vue'
import {api} from './api'
const {guide}=defineProps({guide:Boolean})
const records=ref([]),question=ref(''),busy=ref(false),error=ref('')
async function submit(){
  if(!question.value||busy.value)return
  const q=question.value
  busy.value=true;error.value=''
  try{
    const history=guide?[]:records.value.slice(-3).flatMap(m=>[{role:'user',content:m.q},{role:'assistant',content:m.text.slice(0,2400)}])
    const result=await api('agent/chat/','POST',{question:q,history,mode:guide?'guide':'general'})
    records.value.push({...result,q})
    question.value=''
  }catch(e){error.value=e.message}finally{busy.value=false}
}
</script>
<template>
  <p class="muted">{{guide?'ERP 업무 안내서에서 사용 방법을 찾습니다.':'일반 대화는 이 컴퓨터의 모델을 사용합니다. ERP 자료는 내 업무 질문에서 조회하세요.'}}</p>
  <div v-for="(m,i) in records" :key="i" class="task exchange">
    <p class="tip">{{m.q}}</p><small>{{m.source}}</small><p class="preserve">{{m.text}}</p>
    <a v-for="r in m.guide?.references" :key="r.url" :href="r.url" target="_blank" rel="noopener noreferrer">{{r.name}} ↗ </a>
  </div>
  <div v-if="guide" class="tabs"><button v-for="q in ['발주서 대조 방법','LOT 역추적','승인 절차']" :key="q" @click="question=q">{{q}}</button></div>
  <p v-if="error" role="alert">{{error}}</p>
  <form class="stack" @submit.prevent="submit">
    <textarea v-model.trim="question" :aria-label="guide?'안내서 질문':'일반 질문'" maxlength="600" :disabled="busy" required placeholder="궁금한 내용을 입력하세요" @keydown.enter.exact.prevent="submit"></textarea>
    <div class="tabs"><button :disabled="busy||!question" class="primary">{{busy?'답변 중…':'보내기'}}</button><button type="button" :disabled="busy" @click="records=[];question='';error=''">대화 지우기</button></div>
  </form>
</template>
