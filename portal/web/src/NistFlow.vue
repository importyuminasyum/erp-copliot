<script setup>
import {computed,onMounted,ref} from 'vue'
import {useRoute} from 'vue-router'
import {api,format,useLoad} from './api'
import {makeSpace} from './caseSpace'
import Space from './Space.vue'
import ProductSearch from './ProductSearch.vue'
const productActive=ref(false)

const route=useRoute()
const dim=computed(()=>route.query.view==='3d'?'3D':'2D')
const {data,error,pending,run}=useLoad()
const selection=ref('')
const load=()=>run(()=>api('inspection-flow/'))
onMounted(load)
const targets=computed(()=>{
  const rows=[]
  for(const p of data.value.parts){
    rows.push({...p,id:p.part,area:'assembly',title:p.part,query:{part:p.part}})
    for(const f of p.files){
      rows.push({...f,part:p.part,id:f.source,title:p.part+' · '+f.label,
        area:f.source.startsWith('FAIR/')?'material':'product',query:{source:f.source}})
    }
  }
  for(const p of data.value.processes){
    rows.push({...p,id:'process-'+p.part_type,title:p.part_type+' · '+p.files+'개',area:'quality',
      query:{part:p.part_type}})
  }
  return rows
})
const current=computed(()=>targets.value.find(t=>t.id===selection.value))
function pick(id){selection.value=selection.value===id?'':id}
const model=computed(()=>{
  const titles={assembly:'부품',material:'초도 검사',product:'입고 검사',quality:'가공 파일'}
  const cells=targets.value.map(r=>({
    id:r.id,area:r.area,title:r.title,dept:titles[r.area],kind:r.events!=null?'unit':'doc',
    detail:r.events!=null?format(r.events)+' 이벤트':format(r.total)+'건 · FAIL '+r.failed+'건',
    search:[r.title,r.source,titles[r.area]].join(' '),
    status:r.flagged?'attention':r.failed?'issue':'record'
  }))
  // These are source membership edges. No process-file to inspection joins.
  const edges=targets.value.filter(t=>t.source).map(t=>({source:t.part,target:t.id,kind:'strong'}))
  const graph=makeSpace(cells,edges)
  for(const z of graph.zones){
    z.title=titles[z.key]
    z.detail=z.key==='quality'?data.value.files+'개':z.blocks.length+'개'
  }
  return graph
})
function destination(row,extra={}){
  return {path:row.events!=null?'/processes':'/measurements',query:{...row.query,...extra}}
}
</script>

<template>
  <div class="heading nist-title">
    <div class="line"><h1>업무 흐름{{dim==='3D'?' · 3D 개요':''}}</h1><small>NIST 공개 제조 실측 자료{{dim==='3D'?' · 2D와 같은 자료':''}}</small></div>
    <div class="line" aria-label="보기 방식">
      <RouterLink class="button" :class="{primary:dim==='2D'}" :to="{path:'/flow',query:{...route.query,view:'2d'}}">2D 보기</RouterLink>
      <RouterLink class="button" :class="{primary:dim==='3D'}" :to="{path:'/flow',query:{...route.query,view:'3d'}}">3D 보기</RouterLink>
    </div>
  </div>
  <ProductSearch :dim="dim" @active="productActive=$event"/>
  <p v-if="pending&&!productActive" role="status">검사 기록을 불러오고 있습니다…</p>
  <p v-else-if="error&&!productActive" role="alert">{{error}} <button @click="load">다시 확인</button></p>
  <div v-else-if="data&&!productActive" class="nist">
    <section class="strip">
      <RouterLink to="/measurements">측정값 <b>{{format(data.total)}}</b></RouterLink>
      <RouterLink to="/measurements?characteristic_status=FAIL">원본 FAIL <b>{{format(data.failed)}}</b></RouterLink>
      <RouterLink to="/measurements?flagged=1">공차 검토 <b>{{format(data.flagged)}}</b></RouterLink>
      <RouterLink to="/processes">가공 파일 <b>{{format(data.files)}}</b></RouterLink>
    </section>
    <div class="board">
      <section class="card">
        <div class="line"><h2>부품별 검사 기록</h2><span>QIF · 검사 그룹 {{format(data.groups)}}개</span></div>
        <template v-if="dim==='2D'">
          <p class="muted">부품이나 검사 파일을 선택하면 원본 판정과 측정값을 확인할 수 있습니다.</p>
          <div class="branches" v-for="p in data.parts" :key="p.part">
            <button class="part" :aria-pressed="selection===p.part" @click="pick(p.part)">
              <strong>{{p.part}}</strong><small>{{format(p.total)}}건 · 그룹 {{p.groups}}개</small>
            </button>
            <div class="files">
              <button v-for="f in p.files" :key="f.source" :aria-pressed="selection===f.source" @click="pick(f.source)">
                <span>{{f.label}} <small>{{format(f.total)}}건</small></span>
                <span class="counts"><span v-if="f.flagged" class="check">공차 검토 {{f.flagged}}</span>
                  <span class="badge" :class="{bad:f.failed}">FAIL {{f.failed}}</span></span>
              </button>
            </div>
          </div>
        </template>
        <Space v-else :model="model" :active="selection" @pick="pick($event.id)"
          :legend="['검사 기록','가공 파일','공차 검토 포함','원본 FAIL 포함']"/>
      </section>
      <aside>
        <section v-if="current" class="card detail">
          <div class="line"><h2>{{current.title}}</h2><button @click="selection=''">닫기</button></div>
          <template v-if="current.events==null">
            <p>{{current.groups}}개 그룹 · 측정 {{format(current.total)}}건</p>
            <small v-if="current.source">{{current.source}}</small>
            <div class="actions">
              <RouterLink :to="destination(current)">전체 측정값 →</RouterLink>
              <RouterLink v-if="current.failed" :to="destination(current,{characteristic_status:'FAIL'})">원본 FAIL {{current.failed}}건 →</RouterLink>
              <RouterLink v-if="current.flagged" :to="destination(current,{flagged:1})">공차 검토 {{current.flagged}}건 →</RouterLink>
            </div>
          </template>
          <template v-else><p>이벤트 {{format(current.events)}}건</p><RouterLink :to="destination(current)">가공 기록 보기 →</RouterLink></template>
        </section>
        <section class="card process">
          <p class="eyebrow">MTConnect</p>
          <h2>가공 이벤트 {{format(data.events)}}건</h2>
          <p class="muted">검사 시리얼과 가공 파일의 대응이 확인되지 않아 따로 집계합니다.</p>
          <RouterLink class="task" v-for="p in data.processes" :key="p.part_type" :to="{path:'/processes',query:{part:p.part_type}}">
            <div class="line"><b>{{p.part_type}} · {{p.files}}개</b><span>{{format(p.events)}}건 →</span></div>
          </RouterLink>
        </section>
        <RouterLink class="button primary ask" to="/agent">AI 에이전트에 질문하기 →</RouterLink>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.nist-title{margin-bottom:18px}
.strip{display:grid;grid-template-columns:repeat(4,1fr);background:var(--navy);border-radius:8px;margin-bottom:18px;padding:15px 0}
.strip a{display:flex;align-items:center;justify-content:space-between;gap:6px;color:#d5e7f5;padding:0 24px;border-right:1px solid #385166;flex-wrap:wrap}
.strip a:last-child{border:0}
.strip b{font-size:26px;color:white}

.board{display:grid;grid-template-columns:minmax(0,2.25fr) minmax(285px,1fr);gap:18px;align-items:start}
.branches{display:grid;grid-template-columns:minmax(130px,30%) minmax(0,1fr);align-items:center;gap:40px;padding:14px 0;border-top:1px solid var(--line)}
.branches:last-child{padding-bottom:0}
.files{display:grid;gap:8px;position:relative}
.files:before,.files button:before,.part:after{content:"";position:absolute;background:#99b6c8;height:2px;top:50%;width:20px}
.files:before{left:-20px;top:25%;height:50%;width:2px}
.files button:before{right:100%}
.files button:first-child:before{transform:translateY(2px)}
.files button:last-child:before{transform:translateY(-2px)}
.part:after{left:100%}
.branches button{position:relative;min-height:48px;text-align:left;justify-content:space-between;gap:6px;flex-wrap:wrap}
.branches button[aria-pressed=true]{border-color:var(--selection);box-shadow:0 0 0 1px var(--selection);background:var(--selected-bg)}
.part{background:#eff6fa;flex-direction:column;align-items:flex-start;padding:15px}
.part strong{font-size:19px}
.files small{display:inline-block;margin-left:6px}
.counts{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.check{font-size:13px;color:#815008;border-radius:5px;padding:4px 7px;background:#fff1ce}
.ask{width:100%}.actions{display:grid;gap:9px;margin-top:14px}
.detail{border-top:3px solid var(--teal)}
.detail button{padding:4px 10px;min-height:30px}
@media(max-width:950px){.board{grid-template-columns:1fr}.strip a{padding:0 14px}.strip b{font-size:20px}}
@media(max-width:650px){.strip{grid-template-columns:repeat(2,1fr);gap:8px 0}.strip a{font-size:13px}.strip a:nth-child(2){border:0}.branches{grid-template-columns:29% 1fr;gap:24px}.branches button{padding:8px}.files small{font-size:13px}.files:before{left:-12px}.files button:before,.part:after{width:12px}.part strong{font-size:15px}.part small{font-size:13px}}
</style>
