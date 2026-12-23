<script setup>
import {computed,onMounted} from 'vue'
import {api,useLoad} from './api'

const props=defineProps({lot:String})
const {data,error,run}=useLoad()
const tasks=computed(()=>(data.value?.items||[]).filter(r=>
  (!props.lot||props.lot===r.lot)&&['pending','applying','recovering','uncertain'].includes(r.status)))
const emit=defineEmits(['loaded'])
async function refresh(){
  await run(()=>api('changes/'))
  emit('loaded',error.value?null:data.value)
}
onMounted(refresh)
</script>
<template>
  <p v-if="error" role="alert">ERP 승인 내역을 확인하지 못했습니다. <button @click="refresh">다시 조회</button></p>
  <section class="tip" v-else-if="tasks.length">
    <div class="line"><b>품질 · ERP 변경 요청 {{tasks.length}}건</b><RouterLink to="/changes">승인 내역 확인 →</RouterLink></div>
    <div class="line" v-for="r in tasks.slice(0,3)" :key="r.id">
      <RouterLink :to="{path:'/flow',query:{lot:r.lot}}">{{r.document}} · LOT {{r.lot}}</RouterLink>
      <strong>{{r.status==='pending'?'승인 대기':r.status==='uncertain'?'반영 확인 필요':'처리 중'}} {{r.mine?'· 내 요청':''}}</strong>
    </div>
    <small>현재 열람 가능한 최근 30건 중 처리할 요청입니다.</small>
  </section>
</template>