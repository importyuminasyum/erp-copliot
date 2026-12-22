<script setup>
import {ref,computed,watch} from 'vue'
import {api} from './api'
const props=defineProps({flow:Object,focus:String,number:String,label:String})
const emit=defineEmits(['mark','select'])
const docs=computed(()=>new Map(props.flow.docs.map(d=>[d.id,d])))
const teams=computed(()=>[...new Set(props.flow.docs.map(d=>d.dept))])
const handoffs=computed(()=>{
  const links=new Map()
  for(const edge of props.flow.links){
    const team=docs.value.get(edge.source)?.dept,to=docs.value.get(edge.target)?.dept
    if(team&&to&&team!==to)links.set(team+'-'+to+'-'+edge.strength,{team,to,strength:edge.strength})
  }
  return [...links.values()]
})
const busy=ref(false),reply=ref(null),error=ref(''),question=ref('연결된 문서와 경로를 알려줘')
let token=0
function clear(){token++;busy.value=false;reply.value=null;error.value='';emit('mark',[])}
watch(()=>[props.focus,props.number],clear)
async function ask(scope){
  clear()
  const seq=token
  busy.value=true
  try{
    const body=scope||{id:props.focus,number:props.number,question:question.value}
    const result=await api('batch/'+(scope?'explain':'ask')+'/?'+new URLSearchParams({lot:props.flow.lot}),'POST',body)
    if(seq!==token)return
    reply.value=result
    const ids=[...(result.answer_nodes||[]),...(result.references||[]).map(r=>r.id)]
    if(!scope&&ids.length)ids.push(props.focus)
    emit('mark',[...new Set(ids)])
  }catch(e){if(seq===token)error.value=e.message}finally{if(seq===token)busy.value=false}
}
</script>
<template>
  <section class="card">
    <h2>에이전트에 질문하기</h2>
    <form class="stack" @submit.prevent="ask()">
      <label>{{label}}<input aria-label="LOT 질문" maxlength="500" required v-model.trim="question" :disabled="busy"></label>
      <div class="tabs">
        <button type="button" v-for="q in ['연결 문서','출하 고객','품질 검사 결과']" :key="q" @click="question=q" :disabled="busy">{{q}}</button>
        <button class="primary" :disabled="busy||!question">{{busy?'확인 중…':'선택 항목 질문'}}</button>
      </div>
    </form>
    <details>
      <summary>부서별 인계와 누락 문서 확인</summary>
      <div class="tabs"><button v-for="team in teams" :key="team" :disabled="busy" @click="ask({team})">{{team}}</button></div>
      <div class="tabs handoffs"><button v-for="edge in handoffs" :key="JSON.stringify(edge)" :disabled="busy" @click="ask(edge)">
        {{edge.team}} → {{edge.to}} · {{edge.strength==='weak'?'간접':'직접'}}
      </button></div>
    </details>
    <p v-if="error" role="alert">{{error}}</p>
    <div v-if="reply" class="answer scope-answer">
      <div class="line"><b>{{reply.source}}</b><button @click="clear">강조 해제</button></div>
      <p class="preserve">{{reply.text}}</p>
      <p v-for="(row,i) in reply.brief?.missing" class="hint" :key="i">누락 확인 · {{row.label||row.kind}} {{row.reason}}</p>
      <p v-if="reply.brief?.limited?.length">조회 제한 · {{reply.brief.limited.join(', ')}}</p>
      <p v-for="task in reply.brief?.tasks" :key="task">{{task}}</p>
      <p v-if="reply.check">{{reply.check}}</p>
      <div class="tabs"><button v-for="(r,i) in reply.references" :key="i" @click="emit('select',r.id)">{{r.number}}</button></div>
    </div>
  </section>
</template>
<style scoped>
summary{cursor:pointer;font-weight:650;color:var(--teal);padding:14px 0}
.handoffs{margin-top:8px}
</style>
