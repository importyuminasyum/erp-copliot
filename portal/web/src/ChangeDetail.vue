<script setup>
defineProps({row:Object})
</script>
<template>
  <p><b>{{row.document}}</b> · {{row.item}} · LOT {{row.lot}}</p>
  <p class="tip">요청 시점 재고 {{row.qty??'확인 필요'}} · 중간품 {{row.summary.intermediate}} · 완제품 {{row.summary.finished}} · 출하 {{row.summary.shipped}}</p>
  <p v-for="(c,i) in row.checks" :key="i">{{c.reason}}<small>{{c.quote}}</small></p>
  <ol><li v-for="(action,i) in row.actions" :key="i">{{action}}
    <small v-if="row.results[i]" :class="{warn:!row.results[i].ok}">{{row.results[i].detail}}</small>
  </li></ol>
  <p v-if="row.decision" class="muted">처리 사유 · {{row.decision}}</p>
</template>
