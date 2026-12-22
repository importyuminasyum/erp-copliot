<script setup>
import {ref} from 'vue'
import {link} from './api'
const {data,compact}=defineProps({data:Object,compact:Boolean})
const onlyLate=ref(false)
const overdue=row=>row.late||row.tasks.some(t=>t.late)
function page(offset){return {path:'/flow',query:{all:'1',q:data.query,offset}}}
</script>
<template>
  <section class="overview" :class="{compact}">
    <div class="line">
      <h2>전체 업무 흐름</h2>
      <RouterLink v-if="compact" :to="page(0)">전체 화면에서 보기 →</RouterLink>
    </div>
    <div class="line">
      <p>이 화면의 문서 <b>{{data.count}}건</b> · <b :class="{warn:data.late}">기한 지남 {{data.late}}건</b></p>
      <label class="line"><input type="checkbox" v-model="onlyLate">기한 지난 문서만</label>
    </div>
    <small>{{data.today}} 기준 · 열람 가능한 문서를 부서별로 최근 수정순 {{data.size}}건씩 조회합니다. 문서를 선택해 실제 연결 경로를 확인하세요.</small>
    <p v-if="data.tasks_limited" class="hint">일부 배정·인계 정보를 확인할 수 없어 지연 건수에서 제외했습니다.</p>
    <div class="departments">
      <div v-for="g in data.groups" :key="g.team" class="department">
        <RouterLink :to="{path:'/flow',query:{team:g.team}}">{{g.team}} · {{g.title}} →</RouterLink>
        <small v-if="g.notice" class="warn">{{g.notice}}</small>
        <small v-else-if="!g.rows.length">조회된 문서 없음</small>
        <small v-if="onlyLate && g.rows.length && !g.rows.some(overdue)">확인된 지연 없음</small>
        <RouterLink class="entry" v-for="row in g.rows.filter(r=>!onlyLate||overdue(r))" :key="row.number" :to="link(row)" :class="{late:overdue(row)}">
          <b>{{row.number}}</b>
          <small :class="{warn:row.status==='불합격'}">{{row.status}}</small>
          <small v-if="row.due" :class="{warn:row.late}">{{row.late?'기한 지남':'기한'}} {{row.due}}</small>
          <small v-for="(t,i) in row.tasks" :key="i" :class="{warn:t.late}">{{t.label}} · {{t.due||'기한 미지정'}} {{t.late?'지연':''}}</small>
          <small v-if="row.modified">수정 {{row.modified}}</small>
        </RouterLink>
      </div>
    </div>
    <div class="pager" v-if="!compact">
      <RouterLink class="button" v-if="data.offset" :to="page(Math.max(0,data.offset-data.size))">이전 문서</RouterLink>
      <RouterLink class="button" v-if="data.groups.some(g=>g.more)" :to="page(data.offset+data.size)">다음 문서</RouterLink>
    </div>
  </section>
</template>
<style scoped>
.departments{display:grid;gap:10px;grid-template-columns:repeat(5,minmax(0,1fr));margin:12px 0}
.department{background:#f2f6f8;border-radius:12px;padding:10px;overflow-wrap:anywhere}
.department>a:first-child{display:block;padding:4px 0 10px;font-size:14px}
.entry{display:block;background:white;border:1px solid var(--line);border-radius:8px;margin:6px 0;padding:10px;color:var(--navy);font-size:14px}
.entry:hover{border-color:var(--teal);text-decoration:none}
.entry small{font-size:13px}
.entry.late{background:#fff6ef;border-color:#efb294}
.overview{container-type:inline-size}
@container (max-width:870px){.departments{grid-template-columns:repeat(auto-fit,minmax(min(172px,100%),1fr))}}
</style>
