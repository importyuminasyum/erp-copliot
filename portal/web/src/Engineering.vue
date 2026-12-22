<script setup>
import {computed,onMounted,ref} from 'vue'
import {api,useLoad} from './api'
import Space from './Space.vue'
import SplitPanel from './SplitPanel.vue'
import {makeSpace} from './caseSpace'
const {data,pending,error,run}=useLoad()
const dim=ref('2D'),selected=ref('LOT-A17'),focus=ref('lot'),question=ref(''),only=ref(false)
const all=computed(()=>(data.value?.products||[]).flatMap(p=>p.lots.map(l=>({...l,item:p.item,name:p.name,changes:p.changes}))))
const current=computed(()=>all.value.find(l=>l.number===selected.value))
const proof=computed(()=>current.value?.changes.find(c=>c.ecn===current.value.expected))
const affected=computed(()=>all.value.filter(l=>l.status==='미적용'))
const stamp=value=>value?.slice(0,16).replace('T',' ')||'근거 없음'
const stages=computed(()=>{
  const l=current.value,c=proof.value
  const rows=[
    ['request','sales','ECR',c?.ecr,c?.reason],
    ['approve','design','ECN 승인',l.expected,stamp(l.approved_at)+' · '+(c?.reviewer||'미확인')],
    ['mail','process','배포 메일',c?.mail,stamp(l.sent_at)+' · '+(c?.recipients?.join(', ')||'수신 부서 미확인')],
    ['order','assembly','생산 착수',l.order,stamp(l.started_at)+' · '+l.record],
    ['lot','product',l.item+' · '+l.status,l.number,'기준 '+(l.expected||'미확인')+' · 실제 '+(l.applied||'기록 없음')],
    ['ship','delivery','출하 고객',l.customer||'출하 기록 없음',l.delivery?l.delivery+' · '+stamp(l.shipped_at):'고객과 출하 전표 미확인']
  ]
  return rows.map(([id,area,dept,title,detail],i)=>({
    id,area,dept,title:title||'근거 미확인',detail,kind:'doc',search:[dept,title,detail].join(' '),
    status:i>=4&&l.status==='미적용'&&(i===4||l.delivery)?'issue':
      (!title||i===4&&l.status==='확인 필요'||i===5&&!l.delivery)?'attention':'record'
  }))
})
const model=computed(()=>makeSpace(stages.value,stages.value.slice(1).map((n,i)=>({source:stages.value[i].id,target:n.id,kind:'trace'}))))
const active=computed(()=>stages.value.find(x=>x.id===focus.value))
function choose(l){selected.value=l.number;focus.value='lot';question.value=''}
function toggle(){only.value=!only.value;if(only.value&&current.value.status!=='미적용')choose(affected.value[0])}
function answer(){
  const l=current.value
  question.value=l.item+' · '+l.number+'의 생산 착수 시점에 승인·발송된 최신 ECN은 '+(l.expected||'미확인')+
    '입니다. 실제 기록은 '+(l.applied||'미기재')+'입니다. '+ (l.status==='미적용'?
    (l.delivery?'출하 전표 '+l.delivery+'와 고객 '+l.customer+'의 영향 범위를 확인하세요.':'출하 기록이 없습니다. 출하 전 재확인하세요.'):
    l.status==='적용'?'기준과 일치합니다.':'생산 이력에서 적용 번호를 확인하세요.')
}
onMounted(()=>run(()=>api('engineering/')))
</script>
<template>
  <p v-if="pending">적용 시점을 대조하고 있습니다…</p>
  <p v-if="error" role="alert">{{error}}</p>
  <template v-if="data&&current">
    <div class="line"><h2>반도체 설계 변경 · 가상 시연</h2>
      <button :aria-pressed="only" @click="toggle">{{only?'전체 LOT 보기':'미적용만 보기'}}</button>
    </div>
    <p class="hint">미적용 {{affected.length}}건 · 출하 고객 {{[...new Set(affected.filter(l=>l.delivery).map(l=>l.customer))].join(', ')||'없음'}} · 적용 번호 확인 필요 {{all.filter(l=>l.status==='확인 필요').length}}건</p>
    <div class="lots">
      <button v-for="l in only?affected:all" :key="l.number" :class="{active:selected===l.number}" @click="choose(l)">
        <small>{{l.item}} · {{l.name}}</small><strong>{{l.number}}</strong>
        <span class="badge" :class="{bad:l.status!=='적용'}">{{l.status}}</span> {{l.customer||'출하 기록 없음'}}
      </button>
    </div>
    <SplitPanel>
      <section class="card">
        <div class="line"><h2>{{current.number}} · {{current.status}}</h2>
          <div class="tabs"><button v-for="d in ['2D','3D']" :key="d" :class="{primary:d===dim}" @click="dim=d">{{d}} 보기</button></div>
        </div>
        <Space v-if="dim==='3D'" :key="selected" :model="model" :active="focus" @pick="focus=$event.id"/>
        <div v-else class="steps" style="--steps:6">
          <button v-for="n in stages" :key="n.id" :class="{active:focus===n.id,focus:n.status==='issue'}" @click="focus=n.id">
            <small>{{n.dept}}</small><strong :class="{warn:n.status==='issue'}">{{n.title}}</strong>
          </button>
        </div>
        <p class="tip">{{stages[4].detail}} · {{current.quantity.toLocaleString('ko-KR')}}개 · {{stages[5].title}}</p>
        <button @click="answer">에이전트에 영향과 다음 조치 묻기</button>
        <p v-if="question" role="status">{{question}}</p>
      </section>
      <template #panel>
        <section class="card">
          <p class="eyebrow">{{active.dept}}</p><h2>{{active.title}}</h2><p>{{active.detail}}</p>
          <h2>품번별 배포 이력</h2>
          <small>생산 착수 {{stamp(current.started_at)}} 이전에 승인 후 발송한 변경만 비교합니다.</small>
          <div v-for="c in current.changes" :key="c.ecn" class="task">
            <b>{{c.ecr}} → {{c.ecn}}</b> <span class="badge" v-if="c.ecn===current.expected">착수 기준</span>
            <p>{{c.description}}</p>
            <small>승인 {{stamp(c.approved_at)}} · {{c.reviewer}}</small>
            <small>{{c.sent?'발송 '+stamp(c.sent_at)+' · '+c.mail:'배포 전'}}</small>
          </div>
        </section>
      </template>
    </SplitPanel>
  </template>
</template>
<style scoped>
.lots{display:grid;grid-template-columns:repeat(auto-fit,minmax(174px,1fr));gap:8px}
.lots button{display:block;text-align:left;font-size:13px}
.lots strong{display:block;margin:5px 0;font-size:16px}
.lots .active{box-shadow:inset 0 0 0 1px #08736d}
</style>
