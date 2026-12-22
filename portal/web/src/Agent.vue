<script setup>
import { ref, onMounted } from 'vue'
import Chat from './Chat.vue'
import Scan from './Scan.vue'
import ChangeDetail from './ChangeDetail.vue'
import { api, isERP, link, session } from './api'

const mode=ref(isERP()?'내 업무 질문':'성적서 검사')
const file=ref(null), result=ref(null), error=ref(''), busy=ref(false), history=ref([])
const proposal=ref(null)
async function propose(preview){
  busy.value=true;error.value=''
  try{
    const body=new FormData()
    body.set('file',file.value)
    body.set('preview',preview?'1':'0')
    proposal.value=await api('changes/propose/','POST',body)
    await refresh()
  }catch(e){error.value=e.message}finally{busy.value=false}
}
const question=ref('오늘 할 일'),kind=ref(''),number=ref('')
async function refresh(){
  try {history.value=await api('history/')} catch(e){error.value=e.message}
}
function select(label){mode.value=label;file.value=null;error.value='';result.value=null;proposal.value=null}
async function send(){
  error.value='';busy.value=true;result.value=null;proposal.value=null
  try {
    if(mode.value==='내 업무 질문'){
      result.value=await api('agent/ask/','POST',{question:question.value})
    }else{
      const body=new FormData()
      body.set('file',file.value)
      if(mode.value==='구매 문서 대조'){body.set('kind',kind.value);body.set('number',number.value)}
      result.value=await api('agent/'+(mode.value==='성적서 검사'?'pdf/':'compare/'),'POST',body)
      await refresh()
    }
  }catch(e){error.value=e.message}finally{busy.value=false}
}
onMounted(refresh)
</script>

<template>
  <div class="heading"><div><p class="eyebrow">문서 근거 · 규칙 기반 처리</p><h1>AI 에이전트</h1></div>
    <RouterLink v-if="isERP()" to="/flow">부서 문서에 질문하기 →</RouterLink></div>
  <div class="split">
    <section class="card">
      <div class="tabs"><button :disabled="busy" v-for="label in isERP()?['내 업무 질문','일반 대화','업무 안내','성적서 검사','스캔 인식','구매 문서 대조']:['일반 대화','업무 안내','성적서 검사','스캔 인식']" :class="{primary:mode===label}" :key="label" @click="select(label)">{{label}}</button></div>
      <Chat v-if="['일반 대화','업무 안내'].includes(mode)" :key="mode" :guide="mode==='업무 안내'"/>
      <Scan v-else-if="mode==='스캔 인식'" @updated="refresh"/>
      <form v-else class="stack" @submit.prevent="send" :key="mode">
        <template v-if="mode==='내 업무 질문'">
          <p class="muted">현재 직원 계정에서 확인한 업무를 근거로 안내합니다.</p>
          <div class="tabs"><button type="button" v-for="example in ['오늘 할 일','인계받은 업무','미처리 문서','기한이 지난 업무']" :key="example" @click="question=example">{{example}}</button></div>
          <input aria-label="질문" v-model.trim="question" required maxlength="500">
        </template>
        <template v-else>
          <p class="muted">8MB까지 · 업로드 원본은 보관하지 않습니다. 검사와 대조는 ERP 자료를 변경하지 않습니다.</p>
          <label v-if="mode==='성적서 검사'">텍스트가 포함된 품질 성적서 PDF · 최대 5쪽
            <input type="file" accept=".pdf" required :disabled="busy" @change="file=$event.target.files[0];proposal=null;result=null"></label>
          <template v-else>
            <label>발주서 또는 거래명세서<input type="file" accept=".pdf,.xlsx,.csv,.tsv" required :disabled="busy" @change="file=$event.target.files[0];proposal=null;result=null"></label>
            <div class="filters"><select aria-label="문서 종류" v-model="kind"><option value="">자동 분류</option><option value="order">발주서</option><option value="receipt">거래명세서</option></select>
              <input aria-label="대조 번호" v-model.trim="number" maxlength="140" placeholder="ERP 문서 번호 (선택)"></div>
          </template>
        </template>
        <button class="primary" :disabled="busy">{{busy?'확인 중…':mode==='내 업무 질문'?'질문 보내기':mode==='성적서 검사'?'검사 시작':'ERP와 대조'}}</button>
      </form>
      <p role="alert" v-if="error">{{error}}</p>
      <section v-if="result" class="answer" aria-live="polite">
        <template v-if="result.text">
          <p class="eyebrow">{{result.source}}</p><p class="preserve">{{result.text}}</p>
          <RouterLink class="task" v-for="row in result.inbox_refs" :key="row.team+row.number" :to="link(row)">{{row.team}} · {{row.number}} 흐름도 →</RouterLink>
        </template>
        <template v-if="result.judgment">
          <h2>{{result.judgment.verdict}}</h2>
          <p>{{result.fields.doc_no||'문서 번호 미확인'}} · {{result.fields.lot_no||'LOT 미확인'}}</p>
          <div v-for="(check,i) in result.judgment.checks" :key="i" class="task">
            <b>{{check.name}}</b> · {{check.measured}} {{check.unit}} · {{!check.grounded?'확인 필요':check.pass?'합격':'불합격'}}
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
      </section>
    </section>
    <aside class="card"><h2>내 확인 이력</h2><p class="muted">최근 30건의 원본 열람과 문서 대조·검사</p>
      <p v-if="!history.length">아직 확인 이력이 없습니다.</p>
      <div class="task" v-for="(entry,i) in history" :key="i"><div class="line"><b>{{entry.action}}</b>{{entry.outcome}}</div><small>{{new Date(entry.at).toLocaleString('ko-KR')}}</small></div>
    </aside>
  </div>
</template>
