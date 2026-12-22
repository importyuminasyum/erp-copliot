<script setup>
import {ref,computed} from 'vue'
import {link} from './api'
import {useRouter} from 'vue-router'
import HandoffTrail from './HandoffTrail.vue'
import Space from './Space.vue'
import {makeSpace} from './caseSpace'
import ProgressEntry from './ProgressEntry.vue'
const {data,compact,dim}=defineProps({data:Object,compact:Boolean,dim:String})
const router=useRouter()
const onlyLate=ref(false),onlyOpen=ref(false)
const single=computed(()=>data.groups.length===1)
const overdue=row=>row.late||row.tasks.some(t=>t.late)
const matches=row=>(!onlyLate.value||overdue(row))&&(!onlyOpen.value||row.can_open)
const model=computed(()=>{
  const areas={설계:'design',구매:'supply',품질:'quality',생산:'product',영업:'sales'}
  const nodes=data.groups.flatMap(g=>g.rows.filter(matches).map(row=>({
    area:areas[g.team],id:g.team+'-'+row.number,kind:'doc',dept:g.team,
    title:(row.can_open?'':'🔒 ')+row.number,detail:row.status+(row.can_open?'':' · 목록만'),
    search:[g.team,row.status,row.number].join(' '),locked:!row.can_open,
    status:overdue(row)||row.status==='불합격'?'issue':row.status==='제출 전'?'attention':'record',
    row
  })))
  const model=makeSpace(nodes,[])
  for(const zone of model.zones) zone.title=zone.blocks[0].dept
  return model
})
function open(n){
  if(n.row?.can_open)router.push(link(n.row))
}
function page(offset){
  const selection=single.value?{team:data.groups[0].team}:{all:'1'}
  return {path:'/flow',query:{...selection,q:data.query,offset,view:dim?.toLowerCase()}}
}
</script>
<template>
  <section class="overview" :class="{single}">
    <div class="line">
      <h2>{{single?data.groups[0].team+' · '+data.groups[0].title+' 목록':'전체 업무 흐름'}}</h2>
      <RouterLink v-if="compact" :to="page(0)">전체 화면에서 보기 →</RouterLink>
    </div>
    <div class="line summary">
      <p>이 화면 <b>{{data.count}}건</b> · 열기 가능 <b>{{data.open_count}}건</b> · <b :class="{warn:data.late}">기한 지남 {{data.late}}건</b></p>
      <div class="filters">
        <label><input type="checkbox" v-model="onlyOpen">열 수 있는 문서만</label>
        <label><input type="checkbox" v-model="onlyLate">기한 지난 문서만</label>
      </div>
    </div>
    <small>{{dim==='3D'?'문서를 선택해 연결된 흐름을 확인하세요.':'부서별 진행 상황은 목록에서 확인하세요. ‘열기’가 표시된 문서만 선택할 수 있습니다.'}}</small>
    <small v-if="data.published">공통 목록 기준일 {{data.published}} · 문서 열기는 현재 ERP 권한을 따릅니다.</small>
    <p v-if="data.warning" class="hint">{{data.warning}}</p>
    <p v-if="data.tasks_limited" class="hint">일부 배정·인계 정보를 확인할 수 없어 확인된 기한만 집계했습니다.</p>
    <HandoffTrail v-if="!compact" :department="single?data.groups[0].team:''"/>
    <template v-if="dim==='3D'">
      <p v-if="!model.zones.length" class="muted">표시할 문서가 없습니다.</p>
      <Space v-else :model="model" @pick="open"/>
      <small>부서별 문서를 표시합니다. 자물쇠가 있는 문서는 목록에서만 볼 수 있습니다. 연결 근거는 열 수 있는 문서에서 확인하세요.</small>
    </template>
    <div v-else class="departments">
      <div v-for="g in data.groups" :key="g.team" class="department">
        <RouterLink v-if="!single" class="section-link" :to="{path:'/flow',query:{team:g.team,q:data.query}}">{{g.team}} · {{g.title}} →</RouterLink>
        <small v-if="g.notice" class="warn">{{g.notice}}</small>
        <small v-if="!g.rows.length&&!g.notice">{{data.query?'검색 결과 없음':'이 페이지에 문서 없음'}}</small>
        <small v-if="g.rows.length&&!g.rows.some(matches)">필터에 맞는 문서 없음</small>
        <div :class="{doclist:single}">
          <template v-for="row in g.rows.filter(matches)" :key="row.number">
            <RouterLink v-if="row.can_open" class="entry" :class="{late:overdue(row)}" :to="link(row)">
              <ProgressEntry :row="row"/>
            </RouterLink>
            <div v-else class="entry locked" :class="{late:overdue(row)}" aria-disabled="true">
              <ProgressEntry :row="row"/>
            </div>
          </template>
        </div>
      </div>
    </div>
    <div class="pager" v-if="!compact">
      <RouterLink class="button" v-if="data.offset" :to="page(Math.max(0,data.offset-data.size))">이전 문서</RouterLink>
      <RouterLink class="button" v-if="data.groups.some(g=>g.more)" :to="page(data.offset+data.size)">다음 문서</RouterLink>
    </div>
  </section>
</template>
<style scoped>
.summary label{display:flex;align-items:center;gap:6px;font-size:14px}
.overview{container-type:inline-size}
.departments{display:grid;gap:10px;grid-template-columns:repeat(5,minmax(0,1fr));margin:12px 0}
.department{background:#f2f6f8;border-radius:12px;padding:10px;overflow-wrap:anywhere}
.section-link{display:block;padding:4px 0 10px;font-size:14px}
.entry{display:block;background:white;border:1px solid var(--line);border-radius:9px;margin:7px 0;padding:11px;color:var(--navy);font-size:14px;font-weight:400}
a.entry:hover{border-color:var(--teal);text-decoration:none}
.entry.locked{border-style:dashed;border-color:#bfcdd6;background:#f8fafc}
.entry.late{background:#fff6ef;border-color:#efb294}
.single .departments{display:block}
.single .doclist{gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(245px,100%),1fr))}
.single .entry{margin:0;height:100%}
@container (max-width:900px){.departments{grid-template-columns:repeat(auto-fit,minmax(min(181px,100%),1fr))}}
</style>
