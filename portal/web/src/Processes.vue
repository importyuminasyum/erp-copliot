<script setup>
import {onMounted,ref,computed} from 'vue'
import {useRoute} from 'vue-router'
import {api,useLoad,format,session} from './api'
const {run,data,pending,error}=useLoad()
const filter=ref(useRoute().query.part||'')
const shown=computed(()=>data.value?.files.filter(f=>!filter.value||f.part_type===filter.value)||[])
const total=computed(()=>shown.value.reduce((n,r)=>n+r.event_count,0))
const korean=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Seoul',dateStyle:'short',timeStyle:'medium'})
function stamp(raw) {
  const date=new Date(raw||'')
  return Number.isNaN(date.valueOf())?{text:'확인 불가'}:
    {text:korean.format(date),utc:date.toISOString().replace('T',' ').replace('Z',' UTC')}
}
onMounted(()=>run(()=>api('processes/')))
</script>

<template>
  <div class="heading"><h2>생산 파일별 집계</h2><small>{{session.nist_erp?'ERPNext · ':''}}NIST · MTConnect</small></div>
  <p role="alert" v-if="error">{{error}}</p>
  <p v-if="pending">기록을 확인하는 중입니다…</p>
  <section class="card" v-if="data">
    <div class="line"><h2>파일 {{shown.length}}개 · 이벤트 {{format(total)}}건</h2>
      <select aria-label="부품" v-model="filter"><option value="">모든 부품</option><option>Box</option><option>Cover</option><option>Plate</option></select></div>
    <p class="hint">검사 시리얼과의 대응은 확인되지 않았습니다. 이벤트 수는 생산 수량과 구분됩니다.</p>
    <div class="scroll"><table>
      <thead><tr><th>원본 파일</th><th>설비</th><th class="numeric">이벤트 수</th><th>기록 시작 (한국 시간)</th><th>마지막 기록 (한국 시간)</th></tr></thead>
      <tbody><tr v-for="r in shown" :key="r.id"><td>{{r.source_file}}</td><td>{{r.machine}}</td><td class="numeric">{{format(r.event_count)}}</td>
        <td v-for="field in ['first_timestamp_in_file','last_timestamp_in_file']" :key="field" :title="stamp(r[field]).utc">{{stamp(r[field]).text}}</td></tr></tbody>
    </table></div>
  </section>
</template>
