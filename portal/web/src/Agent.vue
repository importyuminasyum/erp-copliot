<script setup>
import {ref,nextTick} from 'vue'
import {useRoute} from 'vue-router'
import Chat from './Chat.vue'
import Paper from './Paper.vue'
import SplitPanel from './SplitPanel.vue'
import {api,isERP,useLoad,session} from './api'

const route=useRoute()
const initial=route.query.today?'오늘 할 일':({ecr:session.mode==='showcase'?'JM-3 ECR부터 출하 고객까지':'',late:'부서별 지연 현황',requests:'변경 요청 현황',review:'재검사·출하 보류 요청'})[route.query.work]
const side=ref(''),drawing=ref(null),thread=ref(0),busy=ref(false),panel=ref()
const {data:history,pending,error,run}=useLoad()
function refresh(){
  if(side.value==='history')run(()=>api('history/'))
}
function show(name,row){
  side.value=name
  drawing.value=row
  refresh()
  nextTick(()=>{
    if(name && matchMedia('(max-width:790px)').matches) panel.value?.scrollIntoView()
  })
}
</script>
<template>
  <div class="assistant" :class="{single:!side}">
    <div class="heading"><div class="line title"><h1>AI 에이전트</h1><small>{{session.nist_only?'NIST 제조 실측':isERP()?'ERPNext · 내 열람 범위':'로컬 실습'}}</small></div>
      <div class="line"><button @click="show('history')">확인 이력</button>
        <button :disabled="busy" @click="thread++;show('')">새 대화</button></div>
    </div>
    <SplitPanel>
      <Chat :key="thread" :tool="!thread?String(route.query.tool||''):''" :initial="!thread && isERP() && typeof initial==='string'?initial:''"
        @busy="busy=$event" @preview="show('drawing',$event)" @updated="refresh"/>
      <template #panel>
        <section v-if="side" ref="panel" class="card">
          <div class="line"><h2>{{drawing?'도면 원본':'내 확인 이력'}}</h2><button @click="show('')">닫기</button></div>
          <template v-if="drawing">
            <p>{{drawing.title}}</p>
            <Paper :url="'agent/drawings/original/?ref='+encodeURIComponent(drawing.preview)"/>
          </template>
          <template v-else>
            <p v-if="pending">불러오는 중…</p>
            <p v-else-if="error" role="alert">{{error}}</p>
            <p v-else-if="!history?.length">아직 확인 이력이 없습니다.</p>
            <div v-else class="task" v-for="(entry,i) in history" :key="i">
              <div class="line"><b>{{entry.action}}</b>{{entry.outcome}}</div><small>{{new Date(entry.at).toLocaleString('ko-KR')}}</small>
            </div>
          </template>
        </section>
      </template>
    </SplitPanel>
  </div>
</template>
<style scoped>
.single{max-width:1140px;margin:auto}
.title small{padding-left:12px;border-left:1px solid #bcc8d2}
@media(max-width:600px){
  .assistant .heading{display:flex;align-items:center;flex-wrap:nowrap}
  .heading .title small{display:none}
  .heading .line{gap:5px}
  .heading button{font-size:13px;padding:6px 8px;min-height:34px}
}
.single:has(.reading){max-width:1320px}
.single:has(.convert){max-width:1300px}
.single :deep(.resizable){display:block;margin-top:14px}
.single :deep(.divider),.single :deep(.side-pane){display:none}
.assistant :deep(.primary-pane){position:static;max-height:none;overflow:visible}
.single:has(.reading) .heading{display:none}
.single:has(.reading) :deep(.resizable){margin-top:0}
</style>

<style>
/* Reserve the composer and scroll only messages. Expanded answers and conversion
   still use normal document scrolling. */
#app:has(.assistant .conversation:not(.reading)):not(:has(.assistant .convert)){
  height:100dvh;min-height:520px;display:flex;flex-direction:column
}
#app:has(.assistant .conversation:not(.reading)):not(:has(.assistant .convert)) .page{
  flex:1;min-height:0;width:100%;padding-bottom:12px
}
.page .assistant:has(.conversation:not(.reading)):not(:has(.convert)){
  height:100%;display:flex;flex-direction:column;min-height:0
}
.page .assistant:has(.conversation:not(.reading)):not(:has(.convert)) .resizable{
  margin:0;min-height:0;flex:1;grid-template-rows:minmax(0,1fr)
}
.assistant .primary-pane:has(.conversation:not(.reading)):not(:has(.convert)){height:100%}
@media(min-width:791px){
  .assistant:not(.single) .side-pane{max-height:100%;overflow:auto}
}
@media(max-width:790px){
  .page .assistant:not(.single) .resizable{overflow:auto}
}
</style>
