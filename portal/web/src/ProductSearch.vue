<script setup>
import {computed, onMounted, onScopeDispose, ref, nextTick} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {api, format, isERP, session} from './api'
import Icon from './Icon.vue'
import {makeSpace} from './caseSpace'
import Space from './Space.vue'
import SplitPanel from './SplitPanel.vue'
import Paper from './Paper.vue'
import AssemblyPath from './AssemblyPath.vue'
import DrawingRelease from './DrawingRelease.vue'
import LotPath from './LotPath.vue'
import CaseJourney from './CaseJourney.vue'
import FailureImpact from './FailureImpact.vue'

defineProps({dim:String,otherSearch:Boolean})
const emit=defineEmits(['active','dimension','example'])
const spotlight=ref(false),stageRoot=ref(),expandButton=ref()
function toggleStage(value){
  spotlight.value=value
  nextTick(()=>{
    if(value){stageRoot.value.scrollTop=0;stageRoot.value.focus()}
    else expandButton.value?.focus({preventScroll:true})
  })
}
const route=useRoute(),router=useRouter()
const failure=ref(null)
let previousScroll=0
function showImpact(m){
  if(!demoMode||m.characteristic_status!=='FAIL')return
  previousScroll=window.scrollY
  failure.value=m.id
  nextTick(()=>window.scrollTo(0,0))
}
function closeImpact(){
  if(!history.value){
    const back=router.options.history.state.back
    if(/^\/(?:quality\/)?measurements(?:[/?]|$)/.test(back||''))router.back()
    else router.push('/flow')
    return
  }
  failure.value=null
  nextTick(()=>window.scrollTo(0,previousScroll))
}
const labels={auto:'전체 항목',name:'제품명',code:'품번',ecn:'ECN No.',ecr:'ECR No.',lot:'LOT',serial:'시리얼'}
const fieldLabels={...labels,part_number:'QIF Part Number'}
const areas={'초도 검사':'material','입고 검사':'product','가공 파일':'quality',
  설계:'design',구매:'supply',자재:'material',생산:'product',품질:'quality',영업:'sales'}
const kind=ref('auto'),q=ref(''),results=ref(null),choice=ref(null),history=ref(null)
const error=ref(''),busy=ref(''),stage=ref(''),selected=ref(null),measurements=ref(null)
const preview=ref(''),problem=ref(''),loading=ref(false),within=ref(''),onlyHits=ref(false)
const releaseView=ref(false),shipmentFocus=ref('')
const batch=ref(null),batchNote=ref(''),showPath=ref(true)
const origin=ref(''),part=ref('')
const demoMode=session.mode==='showcase'&&!session.nist_only
const examples=ref(false)
function example(){
  emit('example')
  examples.value=false
  q.value='SIM-CASE-01'
  kind.value='auto'
  search()
}
let run=0,openRun=0
function clearLot(){
  releaseView.value=false
  shipmentFocus.value=''
  batch.value=null
  batchNote.value=''
  showPath.value=true
}
async function loadLot(item,id){
  if(!isERP()||item.dataset==='nist-case')return
  const matches=[...new Set(item.matches.filter(m=>m.kind==='lot').map(m=>m.value))]
  if(!matches.length)return
  if(matches.length>1){
    batchNote.value='LOT가 여러 개입니다. 이력에서 정확한 LOT를 선택하세요.'
    return
  }
  const number=matches[0]
  batchNote.value='LOT 투입과 출하 전표를 확인하고 있습니다…'
  try{
    const data=await api('batch/?'+new URLSearchParams({lot:number}))
    if(run!==id)return
    if(data.lot!==number||![item.id,item.code].includes(data.item_code)||
        !data.trace?.nodes.some(n=>n.kind==='lot'&&n.label===number&&n.item_code===data.item_code)){
      batchNote.value='ERP에서 이 품번과 LOT의 연결을 확인하지 못했습니다.'
      return
    }
    batch.value=data
    batchNote.value=''
  }catch(e){
    if(run===id)batchNote.value='LOT 경로 조회 제한 · '+e.message
  }
}
function evidenceRow(doc,number){
  const original=number&&['erp','erp_file'].includes(doc.where)
  return {number,title:number||doc.number||doc.label,stage:doc.dept,label:doc.label,date:doc.date,
    status:doc.status,refs:[],batchUrl:original?'batch/original/?'+new URLSearchParams({lot:batch.value.lot,id:doc.id,number}):''}
}
function openEvidence(doc,number){
  close()
  selected.value=evidenceRow(doc,number)
  preview.value=selected.value.batchUrl
}
function showRequest(number){
  if(spotlight.value)toggleStage(false)
  const row=docs.value.find(d=>d.origin==='simulated'&&d.number===number)
  if(row)open(row)
}
function showDrawing(){
  if(spotlight.value)toggleStage(false)
  const d=docs.value.find(row=>row.label==='첨부'&&row.title===history.value.drawing_demo?.file&&row.preview)
  if(d){
    open(d)
    toggleOriginal()
  }
}
function shipmentFor(serial){
  if(spotlight.value)toggleStage(false)
  shipmentFocus.value=serial
  switchPath(true)
}
function switchPath(show,release=false){
  releaseView.value=release
  stage.value=within.value=''
  onlyHits.value=false
  showPath.value=show
}
onScopeDispose(()=>{run++;openRun++})
function close(){
  openRun++
  selected.value=measurements.value=null
  preview.value=problem.value=''
  loading.value=false
}
function pick(value){
  close()
  stage.value=value==='root'?'':value
  origin.value=part.value=''
  within.value=''
  onlyHits.value=false
}
function reset(clear=true){
  run++
  clearLot()
  pick('')
  results.value=history.value=choice.value=null
  busy.value=error.value=''
  emit('active',false)
  if(clear){q.value='';kind.value='auto'}
}
async function search(preferred){
  reset(false)
  if(!q.value.trim())return
  const id=run
  busy.value='제품을 찾고 있습니다…'
  try{
    const found=await api('products/?'+new URLSearchParams({kind:kind.value,q:q.value.trim()}))
    if(run!==id)return
    results.value=found
    const match=preferred?.productId&&found.candidates.find(r=>r.id===preferred.productId&&r.dataset===preferred.dataset)
    if(match)await choose(match)
    else if(found.candidates.length===1)await choose(found.candidates[0])
  }catch(e){if(run===id)error.value=e.message}
  finally{if(run===id)busy.value=''}
}
async function choose(item){
  const id=++run
  clearLot()
  pick('')
  history.value=null
  choice.value=item
  busy.value='관련 문서와 열람 권한을 확인하고 있습니다…'
  error.value=''
  emit('active',true)
  loadLot(item,id)
  try{
    const data=await api('products/history/?'+new URLSearchParams({id:item.id,...(item.dataset?{dataset:item.dataset}:{})}))
    if(run===id){
      history.value=data
      shipmentFocus.value=String(route.query.shipmentSerial||'')
      if(data.drawing_demo&&!shipmentFocus.value&&!route.query.documentId){
        const direct=route.query.release==='1'&&route.query.productSearch===q.value
        const byChange=item.matches.some(m=>(m.kind==='ecn'&&m.value===data.drawing_demo.target.ecn)||
          (m.kind==='ecr'&&m.value===data.drawing_demo.ecr?.number))
        if(direct||byChange||!data.assembly?.length)switchPath(false,true)
      }
      if(item.dataset==='erp'&&route.query.productId===item.id&&route.query.documentId){
        const target=data.documents.find(d=>d.id===route.query.documentId)
        if(target)await open(target)
      }
    }
  }catch(e){if(run===id)error.value=e.message}
  finally{if(run===id)busy.value=''}
}
onMounted(()=>{
  if(demoMode&&route.query.failure){
    failure.value=String(route.query.failure)
    emit('active',true)
    return
  }
  const initial=route.query.productSearch||window.history.state?.productSearch
  if(typeof initial==='string'&&initial){
    q.value=initial.slice(0,140)
    search(route.query)
  }
})
const warnings=computed(()=>[...new Set([results.value?.warning,history.value?.warning].filter(Boolean))])
function reason(item){return item.matches.map(m=>fieldLabels[m.kind]+' '+m.value).join(' · ')}
function matched(d){
  return d.refs.some(([k,v])=>choice.value.matches.some(m=>m.kind===k&&m.value===v))
}
const docs=computed(()=>history.value?.documents||[])
const lotView=computed(()=>!!batch.value&&showPath.value)
const entries=computed(()=>{
  if(!lotView.value)return docs.value
  const b=batch.value
  const roots=docs.value.filter(d=>d.label==='LOT'&&d.number===b.lot)
    .map(d=>({...d,status:b.lot_blocked?'사용 중지':'LOT 등록',date:''}))
  const records=b.docs.flatMap(d=>(d.numbers.length?d.numbers:['']).map(n=>evidenceRow(d,n)))
  return [...roots,...records]
})
const paths=computed(()=>{
  const all=history.value?.assembly||[]
  const serials=choice.value?.matches.filter(m=>m.kind==='serial').map(m=>m.value)||[]
  return serials.length?all.filter(p=>serials.includes(p.serial)||p.parts.some(sn=>serials.includes(sn))):all
})
function showEntry(number){
  const doc=docs.value.find(d=>d.id==='Stock Entry:'+number)
  if(doc)open(doc)
}
const journey=computed(()=>history.value?.chain)
const connections=computed(()=>{
  if(!journey.value||!selected.value)return []
  const byId=new Map(docs.value.map(d=>[d.id,d]))
  const id=selected.value.id
  return journey.value.edges.filter(e=>e.source===id||e.target===id).map(e=>({
    label:e.basis==='reference'?'참고':e.source===id?'다음':'이전',
    doc:byId.get(e.source===id?e.target:e.source)
  }))
})
function linked(d){
  pick(d.stage)
  open(d)
}
function filterSource(){
  stage.value=within.value=''
  onlyHits.value=false
}
const keys=computed(()=>['code','ecn','ecr','lot','serial'].flatMap(field=>
  (history.value?.aliases?.[field]||[]).map(value=>({field,value}))))
const aliasesExpanded=ref(false)
function followKey(key){
  kind.value=key.field
  q.value=key.value
  aliasesExpanded.value=false
  search({productId:choice.value.id,dataset:choice.value.dataset})
}
const hits=computed(()=>entries.value.filter(matched))
const summary=computed(()=>{
  const rows=docs.value.filter(d=>d.group_id)
  if(isERP())return docs.value.length+'건 · 현재 계정에서 확인 가능한 기록'
  const total=rows.reduce((n,d)=>n+d.count,0),fail=rows.reduce((n,d)=>n+d.failed,0)
  return '검사 '+rows.length+'그룹 · 측정 '+format(total)+'건 · FAIL '+format(fail)+'건'
})
const groups=computed(()=>Object.keys(areas).flatMap(key=>{
  const rows=docs.value.filter(d=>d.stage===key)
  if(!rows.length)return []
  const failed=rows.reduce((n,d)=>n+(d.failed||0),0)
  const highlight=rows.find(matched)
  const detail=key==='가공 파일'?format(rows.reduce((n,d)=>n+d.events,0))+' 이벤트':
    isERP()?[...new Set(rows.map(r=>r.label))].join(' · '):'측정 '+format(rows.reduce((n,d)=>n+d.count,0))+'건'
  return [{id:key,area:areas[key],dept:key,kind:'doc',title:highlight?.title||(rows.length===1?rows[0].title:detail),
    detail,status:failed?'issue':rows.some(r=>r.flagged)?'attention':'record',failed,hit:!!highlight,
    count:rows.length,search:[key,...rows.map(r=>[r.title,r.number,...r.refs.flat()].join(' '))].join(' ')}]
}))
const model=computed(()=>{
  const root={id:'root',area:'assembly',dept:'제품',kind:'unit',title:history.value.code||history.value.name,
    search:[history.value.name,history.value.code].join(' '),detail:summary.value,status:'record'}
  const graph=makeSpace([root,...groups.value],groups.value.map(g=>({source:'root',target:g.id,kind:g.hit||g.id===stage.value?'trace':'strong'})))
  for(const zone of graph.zones){
    const g=groups.value.find(group=>group.area===zone.key)
    zone.title=g?.id||'제품'
    zone.detail=g?g.count+'건':'전체'
  }
  return graph
})
const shown=computed(()=>{
  const term=within.value.trim().toLowerCase()
  return entries.value.filter(d=>(!origin.value||origin.value===d.origin)&&(!part.value||part.value===d.part)&&(!stage.value||d.stage===stage.value)&&(!onlyHits.value||matched(d))&&
    [d.stage,d.label,d.title,d.number,d.source,d.parent,d.status,d.part,d.note,...d.refs.flat()].join(' ').toLowerCase().includes(term))
    .sort((a,b)=>Number(matched(b))-Number(matched(a)))
})
function toggleOriginal(){
  preview.value=preview.value?'':selected.value.batchUrl||'products/original/?'+new URLSearchParams({ref:selected.value.preview})
}
async function open(d){
  close()
  selected.value=d
  if(!d.group_id)return
  const token=openRun
  loading.value=true
  try{
    const params={part:d.part||history.value.name,group_id:d.group_id}
    const page=await api('measurements/?'+new URLSearchParams(params))
    if(journey.value&&page.next&&page.results.length&&token===openRun){
      const extra=await Promise.all(Array.from({length:Math.ceil(page.count/page.results.length)-1},
        (_,i)=>api('measurements/?'+new URLSearchParams({...params,page:i+2}))))
      for(const next of extra)page.results.push(...next.results)
    }
    if(token===openRun)measurements.value=page
  }catch(e){if(token===openRun)problem.value=e.message}
  finally{if(token===openRun)loading.value=false}
}
</script>

<template>
  <FailureImpact v-if="failure" :inline="!!history" :measurement="failure" :dim="dim" @close="closeImpact"/>
  <section ref="stageRoot" v-show="!failure" class="product-search" :class="{spotlight}" :role="spotlight?'dialog':undefined" :aria-modal="spotlight||undefined" aria-label="제품 이력 검색"
    tabindex="-1" @keydown.esc="spotlight&&toggleStage(false)">
    <div class="present-bar" v-if="spotlight">
      <div><h2>{{history.name}} · 설계 변경부터 출하까지</h2>
        <small>가상 시연 · {{history.drawing_demo.as_of}} 기준　/　적용 {{history.drawing_demo.counts['적용']}}건　·　미적용 {{history.drawing_demo.counts['미적용']}}건</small>
      </div>
      <div class="line">
        <button v-for="view in ['2D','3D']" :key="view" :class="{active:dim===view}" :aria-pressed="dim===view" @click="emit('dimension',view)">{{view}}</button>
        <button @click="toggleStage(false)">발표 종료</button>
      </div>
    </div>
    <div class="search-dock" :class="{'find-panel':$slots.modes}">
      <slot name="modes" :reset="reset" v-if="!choice&&!busy"/>
      <slot v-if="otherSearch" name="other"/>
      <form v-else class="lookup" @submit.prevent="search">
      <strong v-if="!$slots.modes||choice||busy">제품 통합 검색</strong>
      <select aria-label="검색 항목" v-model="kind" @change="reset(false)">
        <option v-for="(label,key) in labels" :key="key" :value="key">{{label}}</option>
      </select>
      <input type="search" aria-label="제품 통합 검색" v-model="q" maxlength="140" required @input="reset(false)"
        placeholder="제품명 일부 또는 품번, ECN, ECR, LOT, 시리얼 전체">
      <button class="primary" :disabled="!!busy">이력 검색</button>
      <button type="button" v-if="results||error||busy" @click="reset()">검색 해제</button>
      <small v-if="choice?.dataset==='nist-case'">시연용 제품 이력입니다. 실제 측정값과 가상 문서는 오른쪽에서 출처별로 볼 수 있습니다.</small>
      <small v-else-if="!isERP()">NIST 부품명, 시리얼, 검사표의 Part Number로 찾을 수 있습니다. 사내 번호는 확인된 대응표가 필요합니다.</small>
      <small v-else-if="!history&&!$slots.modes">제품명은 일부만 입력해도 됩니다. 번호는 전체를 입력하세요.</small>
      </form>
      <button type="button" v-if="demoMode&&!results&&!busy" :aria-expanded="examples" @click="examples=!examples" class="examples">시연 예시 {{examples?'접기':'보기'}}</button>
      <div v-if="examples&&demoMode&&!results&&!busy" class="samples">
        <RouterLink class="button" :to="{path:'/flow',query:{productSearch:'JM-3',release:'1',view:dim.toLowerCase()}}">JM-3 설계 변경 → 출하</RouterLink>
        <button type="button" @click="example">NIST 실측 + 가상 제품 보기</button>
        <RouterLink class="button" to="/measurements?characteristic_status=FAIL">NIST 불합격 보기 →</RouterLink>
        <slot name="samples"/>
      </div>
    </div>
    <p v-if="busy" role="status">{{busy}}</p>
    <p v-if="error" role="alert">{{error}} <button @click="search">다시 검색</button></p>
    <p v-for="w in warnings" :key="w" class="muted">{{w}}</p>
    <div v-if="results&&!results.candidates.length" class="tip" role="status">
      연결된 제품이 없습니다. {{isERP()?'번호와 ERP 조회 범위를 확인하세요.':'Plate, Box, Cover 또는 시리얼 1로 검색해 보세요.'}}
    </div>
    <div class="matches" v-if="results?.candidates.length>1">
      <strong>제품 {{results.candidates.length}}개 중 선택</strong>
      <button v-for="item in results.candidates" :key="[item.dataset,item.id].join(':')" @click="choose(item)" :aria-pressed="item===choice"
        :class="{active:item===choice}">{{item.dataset==='nist-case'?'[가상] ':''}}{{item.name}} {{item.code}}<small>{{reason(item)}}</small></button>
    </div>
    <SplitPanel v-if="history">
      <section class="card product-map">
        <div class="line"><h2>{{history.name}} <span v-if="history.code&&!history.name.includes(history.code)">· {{history.code}}</span></h2>
          <button v-if="isERP()&&keys.length&&releaseView" class="alternate-keys" :aria-expanded="aliasesExpanded" @click="aliasesExpanded=!aliasesExpanded">
            {{reason(choice)}} · 연결 번호 {{keys.length}}개 {{aliasesExpanded?'접기':'보기'}}
          </button>
          <span v-else class="badge">{{reason(choice)}}</span></div>
        <div v-if="isERP()&&keys.length&&(!releaseView||aliasesExpanded)" class="product-keys" aria-label="연결 번호로 다시 추적">
          <button v-for="k in keys.slice(0,aliasesExpanded?undefined:7)" :key="k.field+k.value"
            :aria-pressed="choice.matches.some(m=>m.kind===k.field&&m.value===k.value)"
            @click="followKey(k)">{{k.value===history.drawing_demo?.ecr?.number?'가상 ':''}}{{fieldLabels[k.field]}} {{k.value}}</button>
          <button v-if="!releaseView&&keys.length>7" @click="aliasesExpanded=!aliasesExpanded">{{aliasesExpanded?'접기':'+ '+(keys.length-7)+'개'}}</button>
        </div>
        <CaseJourney v-if="journey" :product="history" :stage="stage" :dim="dim" @pick="pick"/>
        <small v-if="batch&&showPath" class="source-label">{{session.mode==='showcase'?'전용 ERPNext · 가상 시연 데이터':'ERPNext · 현재 계정의 생산·출하 기록'}}</small>
        <p v-if="batchNote" class="tip" role="status">{{batchNote}}</p>
        <div class="tabs" v-if="batch||paths.length||history.drawing_demo">
          <button v-if="history.drawing_demo" :class="{primary:releaseView}" :aria-pressed="releaseView" @click="switchPath(false,true)">
            도면 출도 · 미적용 {{history.drawing_demo.counts['미적용']}}건
          </button>
          <button v-if="batch||paths.length" :class="{primary:showPath}" :aria-pressed="showPath" @click="switchPath(true)">{{batch?'LOT':'부품 투입'}} → 완제품 → 고객</button>
          <button :class="{primary:!showPath&&!releaseView}" :aria-pressed="!showPath&&!releaseView" @click="switchPath(false)">부서별 이력 {{docs.length}}건</button>
        </div>
        <div class="release-tools" v-if="history.drawing_demo&&releaseView&&!spotlight">
          <button ref="expandButton" class="primary" @click="toggleStage(true)"><Icon name="zoom"/>발표 보기</button>
          <RouterLink to="/agent?work=ecr">AI 에이전트로 설명 보기 →</RouterLink>
        </div>
        <DrawingRelease v-if="history.drawing_demo&&releaseView" :demo="history.drawing_demo" :presenting="spotlight" :dim="dim" :focus-run="String(route.query.run||'')" @request="showRequest" @drawing="showDrawing" @shipment="shipmentFor"/>
        <LotPath v-if="batch" v-show="showPath" :flow="batch" :dim="dim" @evidence="openEvidence"/>
        <AssemblyPath v-if="!batch&&paths.length&&showPath" :code="history.code" :paths="paths" :dim="dim" :focus-serial="shipmentFocus" @entry="showEntry"/>
        <template v-if="!journey&&!releaseView&&(!(batch||paths.length)||!showPath)">
        <p class="muted">{{summary}}</p>
        <div v-if="dim==='2D'" class="tree">
          <button class="product-root" :aria-pressed="!stage" @click="pick('')">
            <small>제품 전체 이력</small>{{history.code||history.name}}<small>{{docs.length}}건</small>
          </button>
          <div class="streams">
            <button v-for="g in groups" :key="g.id" :aria-pressed="stage===g.id" :class="{active:g.id===stage}" @click="pick(g.id)">
              <span>{{g.id}} · {{g.count}}건 <b v-if="g.hit" class="badge">검색 일치</b></span>
              <small>{{g.detail}} <b v-if="g.failed" class="warn">· FAIL {{g.failed}}건</b></small>
            </button>
          </div>
        </div>
        <Space v-else :model="model" :active="stage||'root'" show-context search-hint="관련 문서가 있는 영역 찾기" :marks="groups.filter(g=>g.hit).map(g=>g.id)"
          :legend="['문서 묶음','제품','검토','FAIL 포함']" @pick="pick($event.id)"/>
        <small>{{isERP()?'연결선은 품번으로 확인된 관계입니다. ECN 첨부만으로 승인·배포·생산 적용을 판단하지 않습니다.':
          '같은 부품의 자료를 묶었습니다. 가공 파일과 개별 검사 시리얼의 대응은 확인되지 않았습니다.'}}</small>
        </template>
        <details><summary>{{journey?'가상 제품 식별 정보':'제품 식별 정보'}}</summary>
          <p v-for="(label,key) in fieldLabels" :key="key" v-show="history.aliases[key]?.length">
            <b>{{label}}</b> {{history.aliases[key]?.join(', ')}}
          </p>
        </details>
      </section>
      <template #panel>
        <section class="card history-panel">
          <div class="line"><h2>{{selected?.batchUrl?'LOT 연결 문서':(stage||(within||onlyHits?'검색 결과':lotView?'LOT 관련 자료':'전체 이력'))+' · '+shown.length+'건'}}</h2>
            <button v-if="stage||onlyHits||within||origin||part" @click="pick('')">전체 이력 보기</button></div>
          <template v-if="selected">
            <button @click="close">← 이력 목록</button>
            <p v-if="journey"><span class="source" :class="selected.origin">{{selected.origin==='nist'?'NIST 실측':'가상 문서'}}</span> {{selected.part}} {{selected.source_stage}}<template v-if="selected.erp_id"> · ERPNext {{selected.erp_id}}</template></p>
            <p><strong>{{selected.stage}} · {{selected.title}}</strong></p>
            <small>{{selected.label}} {{selected.status}} {{selected.date?.slice(0,19)}}</small>
            <p v-if="selected.note">{{selected.note}}</p>
            <p v-if="selected.published">공통 목록 기준일 {{selected.published}}</p>
            <p v-if="selected.parent">첨부 위치 · {{selected.parent}}</p>
            <p v-if="selected.serial?.length">시리얼 {{selected.serial.join(', ')}}</p>
            <p v-if="selected.part_numbers?.length">QIF Part Number {{selected.part_numbers.join(', ')}}</p>
            <p v-if="selected.source">{{selected.source}}</p>
            <p v-if="selected.process">{{selected.number}}<br>{{format(selected.events)}} 이벤트<br>종료 {{selected.until}} (UTC)</p>
            <p v-if="loading" role="status">측정값 확인 중…</p><p role="alert" v-if="problem">{{problem}}</p>
            <template v-if="measurements">
              <RouterLink :to="{path:'/measurements',query:{group_id:selected.group_id,part:selected.part||history.name}}">측정값 {{measurements.count}}건 모두 보기 →</RouterLink>
              <p v-if="journey&&selected.failed"><RouterLink :to="{path:'/measurements',query:{group_id:selected.group_id,part:selected.part,characteristic_status:'FAIL'}}">이 그룹의 불합격 {{selected.failed}}건 보기 →</RouterLink></p>
              <div class="scroll"><table><thead><tr><th>검사 특성</th><th>측정값</th><th>판정</th></tr></thead>
                <tbody><tr v-for="m in measurements.results" :key="m.id" :class="{'failed-row':journey&&m.characteristic_status==='FAIL'}"
                  @click="journey&&showImpact(m)"><td>{{m.characteristic_name||m.characteristic_type}}</td>
                  <td>{{m.measured_value||'미기재'}}</td><td :class="{warn:m.characteristic_status==='FAIL'}">
                    <button v-if="journey&&m.characteristic_status==='FAIL'" class="badge bad" @click.stop="showImpact(m)">FAIL · 영향 경로 →</button>
                    <template v-else>{{m.characteristic_status}}</template>
                  </td></tr></tbody>
              </table></div>
            </template>
            <template v-if="selected.preview||selected.batchUrl">
              <button @click="toggleOriginal">{{preview?'원본 닫기':'ERP 원본 보기'}}</button>
              <Paper v-if="preview" :url="preview"/>
            </template>
            <small v-else-if="!journey&&selected.origin==='simulated'">시연용 가상 요청서 · ERP 미등록</small>
            <small v-else-if="isERP()&&!journey">원본 열람 제한 · ERP 권한 또는 제출 상태를 확인하세요.</small>
            <details v-if="connections.length" class="connections" open>
              <summary>연결 자료 {{connections.length}}건</summary>
              <div class="history-list">
                <button v-for="c in connections" :key="c.doc.id" @click="linked(c.doc)">
                  <span class="source" :class="c.doc.origin">{{c.doc.origin==='nist'?'실측':'가상'}}</span>
                  {{c.label}} · {{c.doc.title}}
                  <small>{{c.doc.source_stage||c.doc.label}} {{c.doc.status}}</small>
                </button>
              </div>
            </details>
            <p v-if="selected.label==='LOT'"><RouterLink :to="{path:'/flow',query:{lot:selected.number,view:dim.toLowerCase()}}">LOT 영향 경로 보기 →</RouterLink></p>
          </template>
          <template v-else>
            <div class="filters" v-if="journey">
              <select aria-label="자료 출처" v-model="origin" @change="filterSource">
                <option value="">모든 출처</option><option value="nist">NIST 실측</option><option value="simulated">가상 업무</option>
              </select>
              <select aria-label="구성 부품" v-model="part" @change="onlyHits=false">
                <option value="">모든 부품</option>
                <option v-for="c in journey.components" :key="c.code">{{c.part}}</option>
              </select>
            </div>
            <div class="filters">
              <input type="search" aria-label="이력 내 검색" placeholder="이력에서 문서 찾기" v-model="within">
              <label v-if="hits.length&&!stage&&!part&&!origin"><input type="checkbox" v-model="onlyHits">검색 일치만 ({{hits.length}})</label>
            </div>
            <small v-if="hits.length&&!onlyHits&&!stage&&!part&&!origin" class="order">검색과 직접 연결된 기록을 먼저 표시합니다.</small>
            <div class="history-list">
              <button v-for="(d,i) in shown" :key="i" @click="open(d)" :class="{hit:matched(d)}">
                <small><span v-if="journey" class="source" :class="d.origin">{{d.origin==='nist'?'실측':'가상'}}</span> {{d.stage}} · {{d.source_stage||d.label}} {{d.date?.slice(0,10)}} <b v-if="matched(d)" class="badge">검색 일치</b></small>
                <strong>{{d.title}}</strong>
                <small v-if="d.group_id">시리얼 {{d.serial.join(', ')||'미기재'}} · 측정 {{d.count}}건 <b v-if="d.failed" class="warn">· FAIL {{d.failed}}건</b></small>
                <small v-else-if="d.process">{{format(d.events)}} 이벤트</small>
                <small v-else-if="journey">{{d.part}} {{d.status}}</small>
                <small v-else-if="d.origin==='simulated'">{{d.status}} · 시연용 가상 요청서</small>
                <small v-else>{{d.status}} {{d.parent}} {{d.published?'· 공통 목록':''}} {{d.preview||d.batchUrl?'':'· 원본 제한'}}</small>
              </button>
              <p v-if="!shown.length">이 조건에 맞는 문서가 없습니다.</p>
            </div>
          </template>
        </section>
      </template>
    </SplitPanel>
  </section>
</template>

<style scoped>
.alternate-keys{font-size:13px;min-height:30px;padding:4px 10px;color:var(--teal)}
.product-keys{display:flex;gap:5px;flex-wrap:wrap;margin:12px 0}
.product-keys button{padding:5px 9px;font-size:13px;min-height:30px;overflow-wrap:anywhere}
.product-keys button[aria-pressed=true]{border-color:var(--selection);color:var(--selection);background:var(--selected-bg)}
.failed-row{cursor:pointer;background:#fff5f0}
.failed-row:hover{background:#ffe9df}
.failed-row .badge{min-height:32px;white-space:nowrap}

.source,.case-start{background:#eaf2ff;color:#10589b;font-weight:650}
.source{display:inline-block;border-radius:5px;padding:1px 6px;font-size:13px}
.source.nist{color:#03624f;background:#d6f6ea}
.connections .history-list{max-height:32vh}

.release-tools{display:flex;align-items:center;gap:14px;margin:12px 0;flex-wrap:wrap}
.release-tools button{min-height:34px;padding:6px 12px}
.product-search.spotlight{position:fixed;inset:0;z-index:90;overflow:auto;background:#10293e;padding:0 clamp(12px,3vw,55px) 18px;outline:none;margin:0;overscroll-behavior:contain}
:global(body:has(.spotlight)){overflow:hidden}
:global(body:has(.spotlight) .mast),:global(body:has(.spotlight) .flow-heading){visibility:hidden}
.present-bar{display:flex;justify-content:space-between;gap:8px;align-items:center;flex-wrap:wrap;color:white;max-width:1510px;margin:0 auto;padding:12px 0;background:#10293e;position:sticky;top:0;z-index:2}
.present-bar h2{font-size:clamp(18px,1.8vw,25px)}
.present-bar small{color:#bbd6e4;font-size:14px}
.present-bar button{background:#173b52;border-color:#527285;color:white;font-size:16px}
.present-bar button.active{background:#a2e9da;color:#102b42}
.spotlight>:not(.present-bar,.resizable),.spotlight .product-map>:not(.release-path){display:none}
.spotlight :deep(.resizable){display:block;max-width:1510px;margin:0 auto}
.spotlight :deep(.primary-pane){position:static;max-height:none;overflow:visible}
.spotlight :deep(.side-pane),.spotlight :deep(.divider){display:none}
.spotlight .product-map{padding:12px 18px}
@media(max-width:720px){.present-bar{position:static}.spotlight .product-map{padding:10px}}
.product-search{margin-bottom:12px;overflow-wrap:anywhere}
.lookup,.matches{display:flex;gap:8px;align-items:center;flex-wrap:wrap;background:white;border:1px solid var(--line);border-radius:8px;padding:12px 16px}
.lookup strong{margin-right:6px}
.lookup input{flex:1 1 230px}
.lookup small{width:100%;font-size:13px}
.product-map .tabs{gap:5px}
.product-map .tabs button{min-height:35px;font-size:14px;padding:6px 12px}
@media(min-width:1200px){.product-map:has(.release-tools) .tabs{display:inline-flex;margin-bottom:4px}
.release-tools{float:right;margin:12px 0 4px}
.release-tools a{font-size:14px}
.release-tools+.release-path{clear:both}}
.matches{margin-top:10px;background:#f3fbfa;border-color:#b8dddb}
.matches button,.history-list button,.streams button,.product-root{display:block;text-align:left}
.product-map>.line>.badge{margin-top:0}
.source-label{font-size:13px}
.product-map .tabs{margin:12px 0}
.product-map h2 span{font-weight:500;color:var(--grey)}
.tree{display:grid;grid-template-columns:minmax(90px,32%) 1fr;align-items:center;margin:22px 0;gap:34px;position:relative}
.product-root{position:relative;background:var(--navy);color:white;border-color:var(--navy);text-align:center;font-size:18px;padding:18px 8px}
.product-root small{color:#b5dadd}
.product-root:hover{background:#164568;color:white}
.streams{display:grid;gap:8px;grid-template-columns:minmax(0,1fr)}
.streams button{position:relative;padding:10px 13px}
.streams button:before,.product-root:after{content:'';position:absolute;width:18px;height:2px;background:#76aaa9;top:50%;right:100%}
.product-root:after{right:auto;left:100%}
.streams button:after{content:'';position:absolute;right:calc(100% + 16px);width:2px;background:#76aaa9;top:-5px;bottom:-5px}
.streams button:first-child:after{top:50%}
.streams button:last-child:after{bottom:50%}
.tree button[aria-pressed=true]{box-shadow:0 0 0 2px var(--selection)}
.streams button span{font-size:16px}
details{border-top:1px solid var(--line);padding-top:12px;margin-top:16px;font-size:14px}
summary{font-weight:bold;cursor:pointer;color:var(--teal)}
.order{margin-top:9px;font-size:13px}
.history-list{margin-top:10px;max-height:58vh;overflow:auto;display:grid;gap:6px;align-content:start;grid-template-columns:minmax(0,1fr)}
.history-list button{padding:9px 12px;overflow-wrap:anywhere}
.history-list button.hit{background:#effaf7;border-color:#59ae9f}
.history-list strong{font-size:15px}
.history-panel .scroll{max-height:52vh;margin-top:12px}
.history-panel table{min-width:0}
@media(max-width:670px){
  .lookup{padding:10px}
  .lookup strong{flex:1}
  .lookup input{flex-basis:100%;font-size:14px}
  .lookup button{flex:1}
  .lookup{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr)}
  .lookup strong,.lookup input,.lookup small,.lookup>a:not(.button){grid-column:1/-1}
  .lookup select{grid-column:1/-1}

  .lookup:has(strong+select) strong{grid-column:1;grid-row:1}
  .lookup strong+select{grid-column:2;grid-row:1}
  .streams button{padding:8px}
  .product-root{font-size:15px}
}
.find-panel{display:flex;align-items:center;gap:12px;flex-wrap:wrap;background:white;border:1px solid var(--line);border-radius:8px;padding:10px 12px}
.find-panel .lookup{flex:1;min-width:0;border:none;padding:0}
.find-panel .lookup input{flex:1;min-width:120px}
.samples{display:flex;flex-wrap:wrap;gap:8px;flex-basis:100%;border-top:1px solid var(--line);padding-top:10px}
.examples{color:var(--grey);border:none;background:#f4f6f9;font-size:13px}
@media(max-width:920px){
  .find-panel{gap:8px}
  .find-panel .lookup{display:flex;order:2;flex:1 0 100%}
  .find-panel .lookup :is(button,select){flex:none}
  .samples{order:3}
  .examples{margin-left:auto;padding:5px 8px}
}
@media(max-width:560px){
  .find-panel .lookup input{flex-basis:100%;order:-1}
  .find-panel .lookup select{flex:1;max-width:100%}
  .find-panel .lookup strong{display:none}
}
</style>
