<script setup>
import {ref,computed} from 'vue'
import {link} from './api'
import {useRouter} from 'vue-router'
import HandoffTrail from './HandoffTrail.vue'
import Space from './Space.vue'
import {makeSpace} from './caseSpace'
import ProgressEntry from './ProgressEntry.vue'
const {data,compact,dim,expanded}=defineProps({data:Object,compact:Boolean,dim:String,expanded:Boolean})
const router=useRouter()
const onlyLate=ref(false),onlyOpen=ref(false),focus=ref(''),bucket=ref('')
const filtered=computed(()=>data.groups.filter(g=>!focus.value||g.team===focus.value))
const filters=[['open','미처리'],['approval','승인 대기'],['handoff','인계 대기'],['approval_late','승인 지연'],['handoff_late','인계 지연']]
function clear(){focus.value=bucket.value='';onlyLate.value=onlyOpen.value=false}
const single=computed(()=>data.groups.length===1)
const overdue=row=>row.progress.days>0
const matches=row=>(!bucket.value||row.progress.state===bucket.value||row.progress[bucket.value])&&(!onlyLate.value||overdue(row))&&(!onlyOpen.value||row.can_open)
const priorities=computed(()=>filtered.value.flatMap(group=>group.rows
  .filter(row=>matches(row)&&overdue(row)).map(row=>({row,team:group.team})))
  .sort((a,b)=>b.row.progress.days-a.row.progress.days).slice(0,3))
const model=computed(()=>{
  const areas={설계:'design',구매:'supply',품질:'quality',생산:'product',영업:'sales'}
  const nodes=filtered.value.flatMap(g=>g.rows.filter(matches).map(row=>({
    area:areas[g.team],id:g.team+'-'+row.number,kind:'doc',dept:g.team,
    title:(row.can_open?'':'🔒 ')+row.number,detail:row.status+(row.can_open?'':' · 목록만'),
    search:[g.team,row.status,row.number,row.progress.action].join(' '),locked:!row.can_open,
    status:overdue(row)||row.status==='불합격'?'issue':row.progress.state==='open'?'attention':'record',
    row
  })))
  const model=makeSpace(nodes,[])
  for(const zone of model.zones){
    zone.title=zone.blocks[0].dept
    const late=zone.blocks.filter(n=>overdue(n.row)).length
    zone.detail=late?'지연 '+late+'건':zone.blocks.length+'건'
    if(late)zone.color='#ffa68c'
  }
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
  <section class="overview" :class="{single,expanded,spatial:dim==='3D'}">
    <div class="line overview-title">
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
    <div class="scoreboard" v-if="!single" aria-label="부서별 문서 처리 현황">
      <button v-for="g in data.groups" :key="g.team" :aria-pressed="focus===g.team"
        :class="{urgent:g.metrics.late}" @click="focus=focus===g.team?'':g.team">
        <b>{{g.team}}</b><strong>{{g.metrics.percent==null?'집계 전':g.metrics.percent+'%'}}</strong>
        <i><i :style="{width:(g.metrics.percent||0)+'%'}"/></i>
        <small>미처리 {{g.metrics.open}} · 지연 {{g.metrics.late}}</small>
        <small>완료 {{g.metrics.done}} · 미확인 {{g.metrics.unknown}}</small>
      </button>
    </div>
    <div class="work-filter">
      <button v-for="[key,label] in filters" :key="key" :aria-pressed="bucket===key" :class="{active:bucket===key,needs:key.endsWith('_late')&&data.metrics[key]>0}"
        @click="bucket=bucket===key?'':key">{{label}} {{data.metrics[key]}}</button>
      <button v-if="bucket||focus||onlyOpen||onlyLate" @click="clear">필터 초기화</button>
    </div>
    <small class="basis">현재 페이지의 완료율 · 중지·취소 {{data.metrics.excluded}}건과 미확인 {{data.metrics.unknown}}건 제외 · 원본은 ERP 권한 기준 <span v-if="data.published">· 공통 목록 {{data.published}}</span></small>
    <p v-if="data.warning" class="hint">{{data.warning}}</p>
    <p v-if="data.tasks_limited" class="hint">일부 배정·인계 정보를 확인할 수 없어 확인된 기한만 집계했습니다.</p>
    <div class="overview-body">
    <div class="priorities" v-if="!compact&&priorities.length">
      <b>지연 업무 · 기한순</b>
      <component v-for="{row,team} in priorities" :key="team+row.number" :is="row.can_open?'RouterLink':'span'"
        :to="row.can_open?link(row):undefined">
        <strong>{{team}} · {{row.progress.days}}일 경과</strong> {{row.number}}
        <small>{{row.progress.approval_late?'승인 지연':row.progress.handoff_late?'인계 지연':'기한 경과'}} · {{row.can_open?'문서 확인 →':'목록만'}}</small>
      </component>
    </div>
    <HandoffTrail v-if="!compact" :department="single?data.groups[0].team:focus"/>
    <div v-if="dim==='3D'" class="spatial-map">
      <p v-if="!model.zones.length" class="muted">표시할 문서가 없습니다.</p>
      <Space v-else :legend="['문서','','미처리','지연·불합격']" :model="model" @pick="open"/>
      <small>부서별 문서를 표시합니다. 자물쇠가 있는 문서는 목록에서만 볼 수 있습니다. 연결 근거는 열 수 있는 문서에서 확인하세요.</small>
    </div>
    <div v-else class="departments" :class="{focused:focus}">
      <div v-for="g in filtered" :key="g.team" class="department">
        <RouterLink v-if="!single" class="section-link" :to="{path:'/flow',query:{team:g.team,q:data.query}}">{{g.team}} · {{g.title}} →</RouterLink>
        <small v-if="g.notice" class="warn">{{g.notice}}</small>
        <small v-if="!g.rows.length&&!g.notice">{{data.query?'검색 결과 없음':'이 페이지에 문서 없음'}}</small>
        <small v-if="g.rows.length&&!g.rows.some(matches)">필터에 맞는 문서 없음</small>
        <div :class="{doclist:single||focus}">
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
    </div>
    <div class="pager" v-if="!compact">
      <RouterLink class="button" v-if="data.offset" :to="page(Math.max(0,data.offset-data.size))">이전 문서</RouterLink>
      <RouterLink class="button" v-if="data.groups.some(g=>g.more)" :to="page(data.offset+data.size)">다음 문서</RouterLink>
    </div>
  </section>
</template>
<style scoped>
.priorities{display:flex;align-items:center;flex-wrap:wrap;gap:8px;background:#fff6ec;border:1px solid #ecd9c1;padding:9px 13px;border-radius:12px;margin:12px 0}
.priorities b{color:#823e17;font-size:14px;margin-right:9px}
.priorities :is(a,span){flex:1 1 200px;padding:2px 12px;border-left:2px solid #e6b786;overflow-wrap:anywhere;font-size:13px}
.priorities strong{color:#963c16;margin-right:5px}
.priorities small{font-size:12px}
.overview.card{padding:16px}
.overview .basis{font-size:13px}
.overview .priorities{border-radius:6px}
.overview .priorities :is(strong,small){font-size:14px}
.work-filter button.needs:not(.active){color:#a32f19;border-color:#dbab99;background:#fff7f4}
.overview .work-filter .active{background:var(--navy);color:white;border-color:var(--navy)}
.overview-title+.summary{margin-top:0}
@container(min-width:960px){
  .overview-title{float:left;min-height:42px;margin-right:18px}
  .scoreboard{clear:both}
}
.scoreboard{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(146px,100%),1fr));gap:8px;margin:10px 0}
.scoreboard button{display:grid;grid-template-columns:1fr auto;text-align:left;gap:5px;padding:12px;background:white;border-color:var(--line);gap:4px}
.scoreboard button:hover{background:#f4faf9;border-color:var(--teal)}
.scoreboard b,.scoreboard strong{font-size:17px;color:var(--navy)}
.scoreboard i,.scoreboard small{grid-column:1/-1;font-size:14px}
.scoreboard i{height:6px;border-radius:6px;display:block;background:#dae6e9}
.scoreboard i i{background:#17847d}
.scoreboard .urgent small:first-of-type{color:#a63b18;font-weight:700}
.scoreboard button[aria-pressed=true]{border-color:#006e6b;box-shadow:inset 0 0 0 1px #006e6b;background:#e5f5f3}
.work-filter{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0}
.work-filter button{min-height:33px;padding:6px 10px;font-size:13px}
.departments.focused{grid-template-columns:1fr}
.focused .doclist{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(min(210px,100%),1fr))}
.overview :deep(.legend span:empty){display:none}
.summary label{display:flex;align-items:center;gap:6px;font-size:14px}
.overview{container-type:inline-size}
.departments{display:grid;gap:10px;grid-template-columns:repeat(5,minmax(0,1fr));margin:12px 0}
.department{background:#f2f6f8;border-radius:6px;padding:10px;overflow-wrap:anywhere}
.section-link{display:block;padding:4px 0 10px;font-size:15px}
.entry{display:block;background:white;border:1px solid var(--line);border-radius:9px;margin:7px 0;padding:11px;color:var(--navy);font-size:14px;font-weight:400}
a.entry:hover{border-color:var(--teal);text-decoration:none}
.entry.locked{border-style:dashed;border-color:#bfcdd6;background:#f8fafc}
.entry.late{background:#fff6ef;border-color:#efb294}
.single .departments{display:block}
.single .doclist{gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(245px,100%),1fr))}
.single .entry{margin:0;height:100%}
@container (max-width:900px){.departments{grid-template-columns:repeat(auto-fit,minmax(min(181px,100%),1fr))}}
.expanded .department .section-link{font-size:17px}
.expanded .scoreboard small{font-size:15px}
.expanded .work-filter button{font-size:15px;min-height:36px}
.expanded .scoreboard strong{font-size:21px}
.expanded .scoreboard b{font-size:19px}
.spatial-map{min-width:0}
@container(min-width:940px){
  .expanded.spatial .scoreboard button{padding:6px 10px;gap:2px}
  .expanded.spatial .scoreboard small:last-child{display:none}
  .expanded.spatial .work-filter{margin:6px 0}
  .expanded.spatial .overview-body{display:grid;grid-template-columns:minmax(0,1fr) minmax(290px,28%);align-items:start;gap:12px;margin-top:12px}
  .expanded.spatial .spatial-map{grid-row:1/4;grid-column:1}
  .expanded.spatial .spatial-map:only-child{grid-column:1/-1}
  .expanded.spatial .overview-body .priorities{display:grid;gap:12px;margin:0;padding:14px;grid-column:2}
  .expanded.spatial .priorities :is(a,span){font-size:15px;display:grid;gap:3px}
  .expanded.spatial :deep(.trail){margin:0;grid-column:2;min-width:0}
  .expanded.spatial :deep(.space-tools){margin-top:0}
  .expanded.spatial :deep(.world){height:clamp(360px,calc(100dvh - 374px),700px)}
}
</style>
