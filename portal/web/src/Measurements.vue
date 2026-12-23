<script setup>
import { reactive, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, useLoad, format, hasImpact, impactLink, session } from './api'
const route=useRoute(),router=useRouter(),{data,error,pending,run}=useLoad()
const filters=reactive({q:'',part:'',characteristic_status:'',flagged:'',unread:'',...route.query})
const page=Number(route.query.page||1)
function search(index=1) {
  const query=Object.fromEntries(Object.entries({...filters,page:index}).filter(([,v])=>v))
  router.push({path:'/measurements',query})
}
onMounted(()=>run(()=>api('measurements/?'+new URLSearchParams(route.query))))
</script>

<template>
  <div class="heading"><div><p class="eyebrow">{{session.nist_erp?'ERPNext · ':''}}NIST · 제조 실험 실측</p><h1>검사 기록 찾기</h1></div>
    <RouterLink to="/processes">생산 파일별 집계 →</RouterLink><RouterLink to="/measurements/5">Plate 117 원뿔 각도 →</RouterLink></div>
  <form class="card filters" @submit.prevent="search()">
    <button v-if="filters.group_id" type="button" @click="filters.group_id='';search()">선택한 검사 그룹 ×</button>
    <button v-if="filters.source" type="button" @click="filters.source='';search()">{{filters.source.split('/').at(-1)}} ×</button>
    <input type="search" aria-label="부품이나 검사 특성" placeholder="부품, 그룹 번호, 특성명 검색" v-model="filters.q" maxlength="100">
    <select v-model="filters.part" aria-label="부품"><option value="">모든 부품</option><option v-for="p in ['Plate','Box','Cover']" :key="p">{{p}}</option></select>
    <select v-model="filters.characteristic_status" aria-label="원본 판정"><option value="">모든 판정</option><option>FAIL</option><option>PASS</option></select>
    <label><input type="checkbox" v-model="filters.flagged" true-value="1" false-value=""> 공차 검토만</label>
    <label><input type="checkbox" v-model="filters.unread" true-value="1" false-value=""> 미검토만</label>
    <button class="primary">검색</button>
    <RouterLink v-if="session.mode==='showcase'&&!session.nist_only" :to="{path:'/measurements',query:{characteristic_status:'FAIL'}}">불합격만 보기</RouterLink><RouterLink to="/measurements">초기화</RouterLink>
  </form>
  <p role="alert" v-if="error">{{error}}</p>
  <p v-if="pending">실측 기록을 조회하고 있습니다…</p>
  <section v-if="data" class="card">
    <div class="line"><h2>측정 결과 {{format(data.count)}}건</h2><span class="muted">그룹 번호는 원본 파일별로 구분합니다.</span></div>
    <div v-if="filters.q==='117'" class="tip">Plate 117과 Cover 117은 서로 다른 검사 그룹입니다. 부품 필터에서 각각 확인하세요.</div>
    <div class="scroll"><table><thead><tr><th>부품 · 그룹</th><th>검사 특성</th><th>실측값</th><th>원본 판정</th><th>검토</th></tr></thead>
      <tbody><tr v-for="r in data.results" :key="r.id" :class="{'impact-row':hasImpact(r)}"
        @click="hasImpact(r)&&!$event.target.closest('a')&&router.push(impactLink(r))">
        <td>{{r.part}} · {{r.group_number}}<small>{{r.source.split('/')[0]}}</small></td>
        <td v-if="hasImpact(r)"><RouterLink :to="impactLink(r)">{{r.characteristic_name || r.characteristic_type}}</RouterLink>
          <small><RouterLink :to="'/measurements/'+r.id">측정 상세 →</RouterLink></small></td>
        <td v-else><RouterLink :to="'/measurements/'+r.id">{{r.characteristic_name || r.characteristic_type}} →</RouterLink></td>
        <td>{{r.measured_value||'미기재'}}</td>
        <td><RouterLink v-if="hasImpact(r)" class="badge bad" :to="impactLink(r)" :aria-label="r.part+' '+r.characteristic_name+' 불합격 영향 경로'">FAIL · 영향 경로 →</RouterLink>
          <span v-else class="badge" :class="{bad:r.characteristic_status==='FAIL'}">{{r.characteristic_status}}</span></td>
        <td>{{r.reviewed?'검토 완료':'미검토'}} <span class="warn" v-if="r.needs_check">공차 확인</span></td>
      </tr></tbody>
    </table></div>
    <p v-if="!data.count" class="muted">조건에 맞는 측정 기록이 없습니다. 필터를 줄여 보세요.</p>
    <div class="pager" v-else><button :disabled="!data.previous" @click="search(page-1)">이전</button>{{page}} / {{Math.ceil(data.count/20)}}<button :disabled="!data.next" @click="search(page+1)">다음</button></div>
  </section>
</template>

<style scoped>
.impact-row{cursor:pointer}
.impact-row:hover{background:#fff7f1}
.impact-row a.badge{white-space:nowrap;padding:7px 9px}
</style>
