<script setup>
import {computed} from 'vue'
import {useViewState} from './viewState'
import {link} from './api'
import {useRouter} from 'vue-router'
import HandoffTrail from './HandoffTrail.vue'
import Space from './Space.vue'
import {makeSpace} from './caseSpace'
import ProgressEntry from './ProgressEntry.vue'
const {data,compact,dim,expanded}=defineProps({data:Object,compact:Boolean,dim:String,expanded:Boolean})
const router=useRouter()
const onlyLate=useViewState('late',false,!compact)
const onlyOpen=useViewState('open',false,!compact)
const focus=useViewState('dept','',!compact)
const bucket=useViewState('status','',!compact)
const filtered=computed(()=>data.groups.filter(g=>!focus.value||g.team===focus.value))
const filters=[['open','미처리'],['approval','승인 대기'],['handoff','인계 대기'],['approval_late','승인 지연'],['handoff_late','인계 지연']]
function clear(){focus.value=bucket.value='';onlyLate.value=onlyOpen.value=false}
const single=computed(()=>data.groups.length===1)
const overdue=row=>row.progress.days>0
const matches=row=>(!bucket.value||row.progress.state===bucket.value||row.progress[bucket.value])&&(!onlyLate.value||overdue(row))&&(!onlyOpen.value||row.can_open)
const showing=computed(()=>filtered.value.map(g=>({...g,total:g.rows.length,rows:g.rows.filter(matches).sort((a,b)=>b.progress.days-a.progress.days)})))
const shownCount=computed(()=>showing.value.reduce((total,g)=>total+g.rows.length,0))
const priorities=computed(()=>filtered.value.flatMap(group=>group.rows
  .filter(row=>matches(row)&&overdue(row)).map(row=>({row,team:group.team})))
  .sort((a,b)=>b.row.progress.days-a.row.progress.days).slice(0,3))
const model=computed(()=>{
  const areas={설계:'design',구매:'supply',품질:'quality',생산:'product',영업:'sales'}
  const nodes=showing.value.flatMap(g=>g.rows.map(row=>({
    area:areas[g.team],id:g.team+'-'+row.number,kind:'doc',dept:g.team,
    title:(row.can_open?'':'🔒 ')+row.number,detail:row.status+(row.can_open?'':' · 목록만'),
    search:[g.team,row.status,row.number,row.progress.action].join(' '),locked:!row.can_open,
    status:overdue(row)||row.status==='불합격'?'issue':row.progress.state==='open'?'attention':'record',
    row
  })))
  const model=makeSpace(nodes,[])
  model.zones.sort((a,b)=>data.groups.findIndex(g=>g.team===a.blocks[0].dept)-data.groups.findIndex(g=>g.team===b.blocks[0].dept))
  for(const zone of model.zones){
    zone.title=zone.blocks[0].dept
    const late=zone.blocks.filter(n=>overdue(n.row)).length
    zone.detail=late?'지연 '+late+'건':zone.blocks.length+'건'
    if(late)zone.color='#ffa68c'
  }
  return model
})
function documentLink(row){
  const target=link(row)
  if(dim==='3D')target.query.view='3d'
  return target
}
function open(n){
  if(n.row?.can_open)router.push(documentLink(n.row))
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
      <RouterLink v-if="data.nist_erp && !compact && !single"
        :to="{path:'/flow',query:{productSearch:'SIM-CASE-01',view:dim==='3D'?'3d':'2d'}}">NIST 실측 · 가상 제품 이력 →</RouterLink>
      <RouterLink v-if="compact" :to="page(0)">전체 화면에서 보기 →</RouterLink>
    </div>
    <div class="line summary">
      <p>이 화면 <b>{{data.count}}건</b> · 열기 가능 <b>{{data.open_count}}건</b> · <b :class="{'badge warning':data.late}">기한 지남 {{data.late}}건</b></p>
      <div class="filters">
        <label><input type="checkbox" v-model="onlyOpen">열 수 있는 문서만</label>
        <label><input type="checkbox" v-model="onlyLate">기한 지난 문서만</label>
      </div>
    </div>
    <div class="scoreboard" v-if="!single" aria-label="부서별 문서 처리 현황">
      <button v-for="g in data.groups" :key="g.team" :aria-pressed="focus===g.team"
        :title="g.team+' · 완료 '+g.metrics.done+' · 미처리 '+g.metrics.open+' · 미확인 '+g.metrics.unknown+' · 지연 '+g.metrics.late" :class="{urgent:g.metrics.late}" @click="focus=focus===g.team?'':g.team">
        <b>{{g.team}}</b><strong><span>완료율 </span>{{g.metrics.percent==null?'집계 전':g.metrics.percent+'%'}}</strong>
        <i><i :style="{width:(g.metrics.percent||0)+'%'}"/></i>
        <small>미처리 {{g.metrics.open}} · 지연 {{g.metrics.late}}</small>
        <small class="mobile-delay">지연 {{g.metrics.late}}</small>
        <small class="done-count">완료 {{g.metrics.done}} · 미확인 {{g.metrics.unknown}}</small>
      </button>
    </div>
    <div class="work-filter">
      <button v-for="[key,label] in filters" :key="key" :aria-pressed="bucket===key" :class="{active:bucket===key,needs:key.endsWith('_late')&&data.metrics[key]>0}"
        @click="bucket=bucket===key?'':key">{{label}} {{data.metrics[key]}}</button>
      <template v-if="bucket||focus||onlyOpen||onlyLate">
        <span class="matches" role="status">{{focus||'전체 부서'}} · {{shownCount}}건 표시</span>
        <button @click="clear">필터 초기화</button>
      </template>
    </div>

    <p v-if="data.warning" class="hint">{{data.warning}}</p>
    <p v-if="data.tasks_limited" class="hint">일부 배정·인계 정보를 확인할 수 없어 확인된 기한만 집계했습니다.</p>
    <div class="overview-body">
    <div class="priorities" v-if="!compact&&priorities.length">
      <b>지연 업무 · 기한순</b>
      <component v-for="{row,team} in priorities" :key="team+row.number" :is="row.can_open?'RouterLink':'span'"
        :to="row.can_open?documentLink(row):undefined">
        <strong>{{team}} · {{row.progress.days}}일 경과</strong> {{row.number}}
        <small>{{row.progress.approval_late?'승인 지연':row.progress.handoff_late?'인계 지연':'기한 경과'}} · {{row.can_open?'문서 확인 →':'목록만'}}</small>
      </component>
    </div>
    <HandoffTrail v-if="!compact" :department="single?data.groups[0].team:focus"/>
    <div v-if="dim==='3D'" class="spatial-map">
      <p v-if="!model.zones.length" class="muted">표시할 문서가 없습니다.</p>
      <Space v-else board search-hint="문서 번호·상태 검색" :legend="['문서','','미처리','지연·불합격']" :model="model" @pick="open"/>
      <small>문서 선택으로 처리 단계 확인 · 자물쇠는 목록만 열람 가능</small>
    </div>
    <div v-else class="departments" :class="{focused:focus}">
      <div v-for="g in showing" :key="g.team" class="department">
        <RouterLink v-if="!single" class="section-link" :to="{path:'/flow',query:{team:g.team,q:data.query}}">{{g.team}} · {{g.title}} <span>{{g.rows.length}}건 →</span></RouterLink>
        <small v-if="g.notice" class="warn">{{g.notice}}</small>
        <small v-if="!g.rows.length&&!g.notice&&!g.total">{{data.query?'검색 결과 없음':'이 페이지에 문서 없음'}}</small>
        <small v-if="!g.rows.length&&g.total">필터에 맞는 문서 없음</small>
        <div :class="{doclist:single||focus}">
          <template v-for="row in g.rows" :key="row.number">
            <RouterLink v-if="row.can_open" class="entry" :class="{late:overdue(row)}" :to="documentLink(row)">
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
    <details class="basis"><summary>완료율 집계와 열람 기준</summary>현재 페이지에서 중지·취소 {{data.metrics.excluded}}건과 미확인 {{data.metrics.unknown}}건 제외 · 원본은 ERP 권한 기준 <span v-if="data.published">· 공통 목록 {{data.published}}</span></details>
    <div class="pager" v-if="!compact">
      <RouterLink class="button" v-if="data.offset" :to="page(Math.max(0,data.offset-data.size))">이전 문서</RouterLink>
      <RouterLink class="button" v-if="data.groups.some(g=>g.more)" :to="page(data.offset+data.size)">다음 문서</RouterLink>
    </div>
  </section>
</template>
<style scoped>
.priorities{display:flex;align-items:center;flex-wrap:wrap;gap:8px;background:#f7f9fc;border:1px solid var(--line);padding:9px 13px;border-radius:6px;margin:12px 0}
.priorities b{color:var(--navy);font-size:14px;margin-right:9px}
.priorities :is(a,span){flex:1 1 200px;padding:3px 8px;overflow-wrap:anywhere;font-size:13px}
.priorities strong{color:var(--warning);background:var(--warning-bg);border-radius:4px;padding:3px 6px;display:inline-block;margin-right:5px}
.priorities small{font-size:13px}
.overview.card{padding:16px}
.overview .basis{font-size:13px}
.overview .priorities{border-radius:6px}
.overview .priorities :is(strong,small){font-size:14px}
.work-filter button.needs:not(.active){color:var(--warning);border-color:#d6b299;background:var(--warning-bg)}
.overview .work-filter .active{background:var(--navy);color:white;border-color:var(--navy)}
.overview-title+.summary{margin-top:0}
@container(min-width:960px){
  .overview-title{float:left;min-height:42px;margin-right:18px}
  .scoreboard{clear:both}
}
.scoreboard{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(146px,100%),1fr));gap:8px;margin:10px 0}
.scoreboard button{display:grid;grid-template-columns:1fr auto;text-align:left;padding:10px;background:white;border-color:var(--line);gap:4px}
.scoreboard button:hover{background:#f4faf9;border-color:var(--teal)}
.scoreboard b,.scoreboard strong{font-size:17px;color:var(--navy)}
.scoreboard i,.scoreboard small{grid-column:1/-1;font-size:14px}
.scoreboard i{height:5px;border-radius:6px;display:block;background:#dae6e9}
.scoreboard i i{background:#547caa}
.scoreboard .urgent small:first-of-type{color:var(--warning);background:var(--warning-bg);font-weight:700;border-radius:4px;padding-inline:4px;justify-self:start}
.scoreboard button[aria-pressed=true]{border-color:var(--selection);box-shadow:inset 0 0 0 1px var(--selection);background:var(--selected-bg)}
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
.entry.late{background:white;border-color:#a8b7c9}
.single .departments{display:block}
.single .doclist{gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(245px,100%),1fr))}
.single .entry{margin:0;height:100%}
@container (max-width:900px){.departments{grid-template-columns:repeat(auto-fit,minmax(min(181px,100%),1fr))}}
.expanded .department .section-link{font-size:17px}
.expanded .scoreboard small{font-size:15px}
.expanded .work-filter button{font-size:15px;min-height:36px}
.expanded .scoreboard strong{font-size:21px}
.expanded .scoreboard b{font-size:19px}
.spatial .overview-body{display:flex;flex-direction:column}
.spatial-map{min-width:0;order:-1}
.scoreboard strong span{font-size:13px;color:var(--grey);font-weight:500}
.scoreboard .done-count{font-size:13px}
.scoreboard .mobile-delay{display:none}
.overview .basis{margin-top:10px}
.matches{font-weight:650;color:var(--teal);margin:0 6px 0 auto}
.section-link{display:flex;justify-content:space-between;gap:6px;align-items:center}
.section-link span{font-size:13px;font-weight:500}
.pager:empty{display:none}
@container(min-width:940px){
  .overview-title{min-height:32px}
  .overview-title+.summary p{margin:4px 0}
  .scoreboard button{grid-template-columns:1fr auto;padding:8px 11px;gap:3px}
  .scoreboard i{margin:2px 0}
  .scoreboard small{font-size:13px}
  .scoreboard .done-count{display:block}
  .overview .work-filter{margin:8px 0}
  .spatial-map :deep(.space-tools){margin:6px 0}
  .spatial .scoreboard .done-count{display:none}

  .spatial-map :deep(.shelves){padding:8px}
  .spatial-map :deep(.legend){margin:6px 0}
  .spatial-map :deep(svg.world){max-height:65dvh}
  .spatial .priorities{margin-bottom:0}
}
@container(max-width:740px){
  .scoreboard{grid-template-columns:repeat(5,minmax(0,1fr));gap:4px}
  .scoreboard button{display:flex;flex-direction:column;align-items:center;padding:7px 1px;text-align:center}
  .scoreboard b,.scoreboard strong,.expanded .scoreboard b,.expanded .scoreboard strong{font-size:15px}
  .scoreboard strong span,.scoreboard small{display:none}
  .scoreboard .mobile-delay{display:block;font-size:13px}
  .scoreboard .urgent .mobile-delay{color:#a83d17;font-weight:650}
  .scoreboard i{width:90%;height:4px}
  .scoreboard i i{max-width:100%}
  .work-filter{gap:5px}
  .work-filter button,.expanded .work-filter button{padding:4px 7px;font-size:13px}
  .summary p{margin:2px 0;font-size:13px}
  .summary label{font-size:13px}
  .priorities{gap:5px;padding:8px}
  .priorities :is(a,span){flex:1 0 100%;padding:4px 8px}
  .departments{grid-template-columns:1fr}
}
</style>
