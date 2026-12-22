<script setup>
import {onMounted,ref,computed} from 'vue'
import {api,useLoad,session,format} from './api'
const {run,data,error,pending}=useLoad()
const days=ref('7'),action=ref(''),page=ref(1)
const query=computed(()=>new URLSearchParams({days:days.value,action:action.value,page:String(page.value)}).toString())
function refresh(next=1){
  if(!session.user.can_audit)return
  page.value=next
  run(()=>api('audit/?'+query.value))
}
onMounted(()=>refresh())
</script>
<template>
  <div class="heading">
    <div><p class="eyebrow">시스템 관리자 · 전환본 기록</p><h1>운영 및 감사</h1></div>
    <a v-if="data&&!pending" class="button" :href="'/api/audit/?download=csv&'+query">조회 결과 CSV 받기</a>
  </div>
  <p v-if="!session.user.can_audit" role="alert">시스템 관리자만 볼 수 있습니다.</p>
  <template v-else>
    <div class="filters">
      <select v-model="days" aria-label="조회 기간" @change="action='';refresh()">
        <option value="7">최근 7일</option><option value="30">최근 30일</option><option value="all">전체 기간</option>
      </select>
      <select v-model="action" aria-label="조회 업무" @change="refresh()">
        <option value="">모든 업무</option>
        <option v-for="row in data?.counts" :key="row.action" :value="row.action">{{row.action}} · {{format(row.count)}}건</option>
      </select>
      <button @click="refresh()" :disabled="pending">새로고침</button>
    </div>
    <p v-if="error" role="alert">{{error}}</p>
    <p v-if="pending" role="status">기록을 확인하고 있습니다…</p>
    <template v-else-if="data">
      <div class="totals">
        <div class="card" v-for="[label,value] in [['조회 건수',data.total],['참여 계정',data.people],['현재 승인 대기',data.pending],['현재 반영 확인 필요',data.uncertain]]" :key="label">
          <small>{{label}}</small><strong :class="{warn:value&&label.includes('필요')}">{{format(value)}}</strong>
        </div>
      </div>
      <section class="card">
        <div class="line"><h2>감사 기록</h2><small>최근 활동 순 · 승인 대기와 반영 확인 필요는 조회 조건과 무관한 현재 수치입니다.</small></div>
        <div class="scroll"><table><thead><tr><th>번호</th><th>일시 (한국)</th><th>계정</th><th>업무</th><th>대상</th><th>결과</th><th>처리 사유</th></tr></thead>
          <tbody><tr v-for="row in data.items" :key="row.id">
            <td>{{row.id}}</td><td>{{row.at.slice(0,19).replace('T',' ')}}</td><td>{{row.actor}}</td>
            <td>{{row.action}}</td><td>{{row.target||'—'}}<small v-if="row.run_id" :title="row.run_id">{{row.run_id.slice(0,8)}} · v{{row.version}}</small></td>
            <td>{{row.outcome}}<small v-if="row.step">{{row.step}}</small></td><td class="reason">{{row.reason||'—'}}</td>
          </tr></tbody>
        </table></div>
        <p v-if="!data.items.length">해당하는 기록이 없습니다.</p>
        <div v-if="data.total>30" class="pager">
          <button :disabled="page<=1" @click="refresh(page-1)">이전</button>{{page}} / {{Math.ceil(data.total/30)}}
          <button :disabled="page*30>=data.total" @click="refresh(page+1)">다음</button>
        </div>
      </section>
    </template>
  </template>
</template>
<style scoped>
.totals{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin:18px 0}
strong{font-size:28px}
.reason{white-space:normal;overflow-wrap:anywhere;min-width:7rem}
@media(max-width:760px){.totals{grid-template-columns:1fr 1fr;gap:10px}}
</style>
