<script setup>
import {ref,computed} from 'vue'
import {withSuppliers,traceLayout} from '../../../frontend/src/traceLayout.ts'
import FlowQuestion from './FlowQuestion.vue'
import SplitPanel from './SplitPanel.vue'
import Paper from './Paper.vue'
import Space from './Space.vue'
import {buildSpace} from '../../../frontend/src/spaceModel.ts'
import {progressModel} from '../../../frontend/src/progressModel.ts'

const {flow,initialDimension}=defineProps({flow:Object,initialDimension:String})
const dimension=ref(initialDimension||'2D'), original=ref('')
const model=computed(()=>buildSpace(flow,progressModel(flow)))
function pickDoc(doc){selected.value=doc;original.value=''}
function pick(block){if(block.doc)pickDoc(block.doc);else toggle(block.id)}
const marks=ref([])
const pin=ref(null), selected=ref(flow.docs.find(d=>d.kind==='incoming_inspection')||flow.docs[0])
const changes=computed(()=>progressModel(flow).events)
const {suppliers,trace}=withSuppliers(flow)
const graph={nodes:[...suppliers.map(s=>({...s,level:-1})),...trace.nodes],edges:trace.edges}
const focus=computed(()=>pin.value?points.value.get(pin.value):null)
const target=computed(()=>{
  if(focus.value?.kind==='supplier')return {id:model.value.lotId,label:flow.lot+' · 공급사와 연결된 LOT 전체'}
  return focus.value||{id:selected.value?.id,label:selected.value?.number||selected.value?.label}
})
function selectReference(id){
  const d=flow.docs.find(doc=>doc.id===id)
  if(d)pickDoc(d)
}
const layout=computed(()=>traceLayout(graph,pin.value))
const points=computed(()=>{
  const map=new Map()
  for(const node of graph.nodes){
    const row=layout.value.rows.get(node.id)||0, x=(node.level+1)*202+95
    const y=48+row*84
    map.set(node.id,{...node,x,y})
  }
  return map
})
const width=computed(()=>Math.max(750,...Array.from(points.value.values(),p=>p.x+100)))
const height=computed(()=>Math.max(200,...Array.from(points.value.values(),p=>p.y+55)))
function path(edge){
  const a=points.value.get(edge.source),b=points.value.get(edge.target)
  const x=(a.x+b.x)/2
  return 'M'+a.x+','+a.y+' C'+x+','+a.y+' '+x+','+b.y+' '+b.x+','+b.y
}
const originalLink=computed(()=>'batch/original/?'+new URLSearchParams({lot:flow.lot,id:selected.value.id,number:original.value}))
function toggle(id){pin.value=pin.value===id?null:id}
</script>

<template>
  <SplitPanel>
  <section class="card">
    <div class="line"><h2>{{flow.lot}} · {{flow.item_code}}</h2><button v-if="pin" @click="pin=null">경로 고정 해제</button></div>
    <div class="tabs"><button v-for="d in ['2D','3D']" :key="d" :class="{primary:dimension===d}" @click="dimension=d">{{d}} 보기</button></div>
    <small>공급사·LOT·제품·고객을 선택하면 경로가 고정됩니다.</small>
    <div class="events"><button v-for="e in changes" :key="e.id+e.number" :class="{warn:e.late}" :title="e.why" @click="pickDoc(flow.docs.find(d=>d.id===e.id)||selected)">{{e.route}} · {{e.text}}</button></div>
    <Space v-if="dimension==='3D'" :model="model" :active="selected?.id" :pinned="pin" :marks="marks" :highlight="layout.pathNode" :edge-lit="layout.pathEdge" @pick="pick"/>
    <svg class="trace" v-else-if="graph.nodes.length" :viewBox="'0 0 '+width+' '+height" aria-label="LOT 영향 경로">
      <path v-for="edge in graph.edges" :key="edge.source+edge.target" :d="path(edge)" fill="none" stroke-width="3" stroke="#3aafc2"
        :opacity="layout.pathEdge(edge.source,edge.target)?1:.1"/>
      <g v-for="p in points.values()" :key="p.id" :transform="'translate('+p.x+','+p.y+')'"
        role="button" tabindex="0" :aria-label="p.label" @keydown.enter="toggle(p.id)" @click="toggle(p.id)" :opacity="layout.pathNode(p.id)?1:.28">
        <rect x="-85" y="-27" width="170" height="54" rx="9" :fill="pin===p.id?'#0f766e':'#193651'" :stroke="marks.includes(p.id)?'#ffb428':pin===p.id?'white':'#5099b1'" :stroke-width="marks.includes(p.id)?5:1"/>
        <text text-anchor="middle" y="-5" font-size="11" fill="#96f5df">{{p.item_code||({supplier:'공급사',lot:'LOT',customer:'출하 고객',unit:'제품'}[p.kind])}}</text>
        <text text-anchor="middle" y="14" font-size="13" fill="white">{{p.label.length>21?p.label.slice(0,20)+'…':p.label}}</text>
        <title>{{p.label}}</title>
      </g>
    </svg>
    <p v-else>현재 권한에서 확인한 영향 경로가 없습니다.</p>
    <p v-if="pin" class="tip">고정 경로 · {{points.get(pin).label}}</p>
    <p v-if="flow.unavailable?.length" class="hint">일부 문서의 ERP 열람이 제한됐습니다.</p>
  </section>

    <FlowQuestion v-if="target.id" :flow="flow" :focus="target.id" :label="target.label" :number="pin?'':original" @mark="marks=$event" @select="selectReference"/>
    <section class="card"><h2>연결 문서 {{flow.docs.length}}건</h2>
      <div class="doclist"><button v-for="d in flow.docs" :key="d.id" :class="{active:d.id===selected?.id,marked:marks.includes(d.id)}" @click="pickDoc(d)">
        <small>{{d.dept}} · {{d.label}}</small>{{d.number||d.status}}</button></div>
    </section>
    <template #panel>
    <aside v-if="selected" class="card"><p class="eyebrow">{{selected.dept}}</p><h2>{{selected.label}}</h2>
      <p>{{selected.numbers.join(' · ')}}</p><p>{{selected.status}} {{selected.date}}</p>
      <p>{{selected.note}}</p><p>{{selected.value}}</p>
      <div v-if="['erp','erp_file'].includes(selected.where)" class="tabs">
        <button v-for="number in selected.numbers" :key="number" :class="{primary:original===number}"
          @click="original=number===original?'':number">{{original===number?'원본 닫기':'원본 보기'}} {{number}}</button>
      </div>
      <RouterLink to="/changes" v-if="selected.kind==='change_request'">승인 및 반영 기록 확인 →</RouterLink>
      <Paper v-if="original" :url="originalLink"/>
      <div v-for="edge in flow.links.filter(e=>e.source===selected.id || e.target===selected.id)" :key="edge.source+edge.target" class="task">
        {{flow.docs.find(d=>d.id===(edge.source===selected.id?edge.target:edge.source))?.label}} · {{edge.via_label}}
        <small>{{edge.strength==='strong'?'직접 연결':'간접 연결'}}</small>
      </div>
    </aside>
    </template>
  </SplitPanel>
</template>
<style scoped>
.marked{box-shadow:inset 0 0 0 3px #f0a222}
</style>
