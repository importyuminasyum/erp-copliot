<script setup>
import {computed,onMounted,ref} from 'vue'
import {useRoute} from 'vue-router'
import {api,useLoad,impactLink,drawingLink} from './api'

const props=defineProps({compact:Boolean})
const route=useRoute()
const {data,run,pending,error}=useLoad()
const selected=ref(null),reason=ref(''),action=ref(''),busy=ref(false),message=ref(''),problem=ref('')
const labels={approve:'인계 승인',reject:'반려',cancel:'요청 취소',receive:'인계 접수'}
const filter=ref('open')
const focus=computed(()=>!props.compact&&route.query.handoff)
const rows=computed(()=>{
  const list=data.value?.items||[]
  if(focus.value)return list.filter(r=>r.id===focus.value)
  if(filter.value==='all')return list
  const open=list.filter(r=>['pending','approved'].includes(r.status))
  const priority=r=>r.actions.includes('approve')||r.actions.includes('receive')?0:1
  return open.sort((a,b)=>priority(a)-priority(b))
})
function reload(){
  selected.value=null
  return run(()=>api('handoffs/'+(props.compact?'?open=1':'')))
}
function choose(row,key){
  selected.value=row.id
  action.value=key
  reason.value=''
  message.value=''
  problem.value=''
}
async function decide(row){
  if(busy.value)return
  busy.value=true
  const body={version:row.version,action:action.value}
  if(['approve','reject'].includes(action.value))body.reason=reason.value.trim()
  try{
    const response=await api('handoffs/'+row.id+'/','POST',body)
    message.value='#'+row.number+' '+response.title+' · '+response.label+' · ERP 미반영'
    if(!focus.value)filter.value='all'
    await reload()
  }catch(e){problem.value=e.message}
  finally{busy.value=false}
}
onMounted(reload)
defineExpose({reload})
</script>
<template>
  <p v-if="error" role="alert">부서 인계를 확인하지 못했습니다. {{error}} <button @click="reload">다시 조회</button></p>
  <section v-else-if="compact&&rows.length" class="card handoff-brief">
    <div class="line"><h2>{{rows.some(r=>r.drawing_run)?'품질·도면 후속 업무':'불합격 후속 업무'}} <b class="count">{{rows.length}}</b></h2><RouterLink to="/changes">부서 인계 전체 보기 →</RouterLink></div>
    <RouterLink v-for="item in rows.slice(0,3)" :key="item.id" class="task" :to="'/changes?handoff='+item.id">
      <div class="line"><b>시연 #{{item.number}} · {{item.title}} → {{item.department}} {{item.mine?'· 내 요청':''}}</b>
        <span class="badge">{{item.actions.includes('approve')?'승인 검토 필요':item.actions.includes('receive')?'인계 접수 필요':item.label}}</span></div>
      <small>{{item.evidence.reason}}</small>
    </RouterLink>
  </section>
  <section v-else-if="!compact" class="handoff-queue card" :aria-label="rows.some(r=>r.drawing_run)?'품질·도면 후속 요청':'불합격 후속 요청'">
    <div class="line">
      <h2>{{rows.some(r=>r.drawing_run)?'품질·도면 후속 요청':'불합격 후속 요청'}} <b class="count">{{rows.length}}</b></h2>
      <RouterLink v-if="focus" to="/changes">인계 목록 보기 →</RouterLink>
      <div v-else class="line">
        <button :class="{active:filter==='open'}" @click="filter='open'">진행 중</button>
        <button :class="{active:filter==='all'}" @click="filter='all'">처리 이력 포함</button>
      </div>
    </div>
    <p class="muted">시연용 부서 인계 · 요청자와 다른 승인자가 검토하고 담당 부서가 접수합니다. 실제 ERP에는 반영되지 않습니다.</p>
    <p role="status" v-if="message" class="tip">{{message}}</p>
    <p v-if="pending">요청을 확인하고 있습니다…</p>
    <p v-else-if="!rows.length">{{focus?'현재 계정에서 확인할 수 없는 요청입니다.':'확인할 인계 요청이 없습니다.'}}
      <RouterLink to="/measurements?characteristic_status=FAIL">불합격 목록 →</RouterLink></p>
    <article class="task" v-for="row in rows" :key="row.id">
      <div class="line">
        <h3>#{{row.number}} · {{row.title}} → {{row.department}} {{row.mine?'· 내 요청':''}}</h3>
        <span class="badge">{{row.label}}</span>
      </div>
      <small>{{row.requester}} 요청 · {{new Date(row.updated).toLocaleString('ko-KR')}} 갱신</small>
      <template v-if="row.drawing_run">
        <div class="evidence">
          <div><b>가상 도면 · {{row.evidence.drawing}}</b><br>{{row.evidence.reason}}</div>
          <div>기준 {{row.evidence.expected}} · 배포 {{row.evidence.sent_at}}<br>사용 {{row.evidence.applied}} · 생산 착수 {{row.evidence.started_at}}</div>
        </div>
        <RouterLink :to="drawingLink(row.drawing_run)">도면 미적용 근거와 영향 경로 →</RouterLink>
        <p v-if="row.kind==='hold'">출하 여부와 미출하 잔량을 확인한 뒤 출하 예정분의 보류를 검토하세요.</p>
      </template>
      <template v-else>
      <div class="evidence">
        <div><b>NIST 실측 · 그룹 {{row.evidence.group}}</b><br>{{row.evidence.reason}}</div>
        <div><b>가상 연결 · {{row.evidence.delivery}}</b><br>{{row.evidence.scenario}}</div>
      </div>
      <RouterLink :to="impactLink({id:row.measurement})">불합격 근거와 영향 경로 →</RouterLink>
      <p v-if="row.kind==='hold'">가상 출하 완료 건입니다. 추가 출하분의 보류 여부를 검토하세요.</p>
      </template>
      <p><b>인계 내용</b>　{{row.note}}</p>
      <p v-if="row.reviewer"><b>{{row.status==='rejected'?'반려':'승인'}} · {{row.reviewer}}</b>　{{row.decision}}</p>
      <p v-if="row.recipient"><b>{{row.department}} 접수 · {{row.recipient}}</b>　인계 확인만 완료되었습니다.</p>
      <form v-if="selected===row.id" class="stack" @submit.prevent="decide(row)">
        <label v-if="['approve','reject'].includes(action)">처리 사유<input maxlength="300" v-model.trim="reason" required :disabled="busy"></label>
        <strong>{{labels[action]}} 처리하시겠습니까? 시연 기록만 변경됩니다.</strong>
        <p v-if="problem" role="alert">{{problem}}</p>
        <div class="tabs">
          <button class="primary" :disabled="busy||(['approve','reject'].includes(action)&&!reason)">{{labels[action]}} 확정</button>
          <button type="button" :disabled="busy" @click="selected=null">돌아가기</button>
        </div>
      </form>
      <div v-else-if="row.actions.length" class="tabs">
        <button v-for="key in row.actions" :key="key" :class="{primary:['approve','receive'].includes(key)}"
          :disabled="busy||pending" @click="choose(row,key)">{{labels[key]}}</button>
      </div>
    </article>
  </section>
</template>
<style scoped>
.handoff-queue,.handoff-brief{border-top:3px solid var(--teal)}
h3{margin:0;font-size:17px}
.evidence{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(310px,100%),1fr));gap:10px;margin:12px 0;font-size:14px}
.evidence div{background:#eff9f6;color:#163d3a;padding:12px;border-radius:9px}
.evidence div+div{background:#fff8e9;color:#674415}
.task p b{color:var(--navy)}
</style>
