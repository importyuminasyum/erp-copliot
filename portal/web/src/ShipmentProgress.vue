<script setup>
defineProps({info:Object})
</script>

<template>
  <section class="shipment-progress" aria-label="출하 미확인 근거와 다음 조치">
    <strong>마지막 확인 단계 · {{info.stage}}</strong>
    <div class="facts">{{info.facts.join(' → ')}}</div>
    <p><b>출하 근거</b> {{info.gap}}</p>
    <p><b>사유</b> {{info.reason}}</p>
    <p><b>다음 조치</b> {{info.action}}</p>
  </section>
</template>

<style scoped>
.shipment-progress{border:1px solid #ebd4a4;border-left:4px solid #c58219;border-radius:9px;padding:10px 13px;background:#fff9ee;color:#493a27;font-size:14px;line-height:1.55;margin:9px 0;overflow-wrap:anywhere}
.shipment-progress strong{color:#814509;font-size:15px}
.shipment-progress .facts{font-size:13px;color:#695d4a;margin:2px 0 6px}
.shipment-progress p{margin:3px 0}
.shipment-progress b{display:inline-block;min-width:68px;color:#70451c}
</style>
