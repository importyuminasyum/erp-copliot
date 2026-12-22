<script setup>
import { onMounted, ref } from 'vue'
import { session, api, useLoad, isERP, format, link } from './api'
import ERPReviewStrip from './ERPReviewStrip.vue'
import HandoffQueue from './HandoffQueue.vue'
import { timing } from '../../../frontend/src/progressModel.ts'
const {data:inbox,run,error,pending}=useLoad()
const stats=ref(null), notice=ref(''), loading=ref('')
async function load() {
  if (isERP()) run(()=>api('home/inbox/'))
  try {stats.value=await api('summary/')} catch(e){notice.value=e.message}
}
async function more(section) {
  const list=inbox.value.sections[section]
  loading.value=section
  try {
    const page=await api('home/inbox/?'+new URLSearchParams({section,cursor:list.next}))
    Object.assign(list,page,{items:[...list.items,...page.items]})
  } catch (e) {notice.value=e.message} finally {loading.value=''}
}
function due(row) {
  const t=timing(inbox.value.today,row.due)
  return t.late?t.days+'일 지연':t.days===0?'오늘까지':row.due || '기한 미지정'
}
onMounted(load)
</script>
<template>
  <div class="heading"><div><p class="eyebrow">{{session.mode==='showcase'?'시연 ERPNext':isERP()?'ERPNext':'NIST'}} · {{session.user.teams.join(' · ')}}</p>
    <h1>내 업무</h1></div><div v-if="isERP()" class="line">
      <RouterLink class="button" to="/flow?all=1">전체 업무 흐름</RouterLink>
      <RouterLink class="button" to="/flow?view=3d">3D 흐름</RouterLink>
      <RouterLink class="button primary" to="/agent?today=1">오늘 할 일 묻기 →</RouterLink></div></div>
  <ERPReviewStrip v-if="session.mode==='erp'"/>
  <div class="line shortcuts" v-if="isERP()">
    <RouterLink to="/agent?work=late">부서별 미처리·지연 분석 →</RouterLink>
    <RouterLink to="/agent?work=requests">승인·인계 확인 →</RouterLink>
    <RouterLink v-if="session.mode==='showcase'" to="/agent?work=review">재검사·출하 보류 요청 →</RouterLink>
  </div>
  <HandoffQueue v-if="session.mode==='showcase'&&isERP()" compact/>
  <div v-if="isERP()" class="cols">
    <div v-if="pending" class="card">ERP에서 내 업무를 확인하고 있습니다…</div>
    <p v-else-if="error" role="alert">{{error}} <button @click="load">다시 조회</button></p>
    <template v-else-if="inbox">
      <section class="card" v-for="(list,key) in inbox.sections" :key="key">
        <h2>{{key==='assignments'?'인계받은 업무와 배정':'미처리 문서'}} <b class="count">{{list.items.length}}{{list.more?'+':''}}</b></h2>
        <p v-if="list.error" role="alert">ERP에서 가져오지 못했습니다. <button @click="load">다시 조회</button></p>
        <p v-if="list.limited" class="hint">열람이 제한된 문서는 제외했습니다.</p>
        <p v-if="!list.items.length&&!list.error" class="muted">조회 가능한 업무가 없습니다.</p>
        <RouterLink class="task" v-for="row in list.items" :key="row.team+row.number" :to="link(row)">
          <div class="line"><span>{{row.from_team?row.from_team+' → ':''}}{{row.team}} · {{row.title}}</span>
            <span class="badge" :class="{bad:timing(inbox.today,row.due).late}">{{due(row)}}</span></div>
          <strong>{{row.number}}</strong><p>{{row.reason}}</p><em>{{row.action}} →</em>
        </RouterLink>
        <button v-if="list.more && list.next" :disabled="!!loading" @click="more(key)">더 보기</button>
      </section>
    </template>
  </div>
  <p v-if="notice" role="alert">{{notice}}</p>
  <section class="feature" v-if="stats">
    <div class="line"><div><p class="eyebrow">NIST · 공개 제조 실험</p><h2>검사 기록 검토</h2></div>
      <RouterLink class="button" to="/measurements">실측 검색 →</RouterLink></div>
    <div class="numbers">
      <RouterLink to="/measurements">전체 측정<strong>{{format(stats.total)}}</strong></RouterLink>
      <RouterLink to="/measurements?characteristic_status=FAIL">원본 FAIL<strong>{{format(stats.failed)}}</strong></RouterLink>
      <RouterLink to="/measurements?flagged=1">공차 검토 필요<strong>{{format(stats.flagged)}}</strong></RouterLink>
      <RouterLink to="/reviews?open=1">미해결 검토 글<strong>{{format(stats.open)}}</strong></RouterLink>
    </div>
    <p>검사 그룹 {{stats.groups}}개 · 내 검토 완료 {{stats.reviewed}}건 · ERP 생산 및 출하 이력과 분리된 실측 자료입니다.</p>
  </section>
  <div class="line tip"><span>처음이라면 같은 그룹 번호의 두 부품을 비교해 보세요.</span>
    <RouterLink to="/measurements?q=117">Plate와 Cover 117 비교 →</RouterLink></div>
</template>

<style scoped>
.shortcuts{justify-content:start;gap:8px 22px;padding:12px 16px;margin:-4px 0 18px;border-left:4px solid var(--teal);background:white;border-radius:8px;font-size:14px}
</style>