<script setup>
const {row}=defineProps({row:Object})
</script>
<template>
  <b>{{row.number}}</b>
  <small :class="{'badge warning':row.status==='불합격'}">{{row.status}}</small>
  <small v-if="row.due" :class="{'badge warning':row.late}">{{row.late?'기한 지남':'기한'}} {{row.due}}</small>
  <small v-for="(t,i) in row.tasks" :key="i" :class="{'badge warning':t.late}">{{t.shared?'공유 · ':''}}{{t.label}} · {{t.due||'기한 미지정'}} {{t.late?'지연':''}}</small>
  <small v-if="row.approval_due" :class="{'badge warning':row.progress.approval_late}">승인 기한 {{row.approval_due}}</small>
  <small v-if="row.progress.state==='open'" class="action">{{row.progress.action}}<strong v-if="row.progress.days" class="badge warning">{{row.progress.days}}일 경과</strong></small>
  <div class="foot">
    <small>{{row.modified?'수정 '+row.modified:''}}</small>
    <span v-if="row.can_open">열기 →</span>
    <span v-else class="lock" title="현재 ERP 계정으로는 문서를 열 수 없습니다.">
      <svg width="13" height="14" viewBox="0 0 16 18" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
        <rect x="2" y="7" width="12" height="9" rx="2"/><path d="M5 7V5a3 3 0 0 1 6 0v2M8 10v3"/>
      </svg>목록만
    </span>
  </div>
</template>
<style scoped>
.action{color:var(--category);font-weight:650;margin-top:6px}
.action strong{display:inline-block;padding:1px 5px;margin-left:4px}
b{display:block;margin-bottom:4px}
small{font-size:13px}
.foot{display:flex;align-items:center;gap:4px;justify-content:space-between;flex-wrap:wrap;margin-top:9px}
.foot small{font-size:13px}
span{color:var(--link);font-size:13px;font-weight:700;display:flex;align-items:center;gap:3px}
.lock{color:#526a80}
</style>
