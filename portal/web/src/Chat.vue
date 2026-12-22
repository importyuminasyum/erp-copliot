<script setup>
import {nextTick,onMounted,ref} from 'vue'
import {api,isERP,link,session} from './api'
import DocumentResult from './DocumentResult.vue'
import RequestAnswer from './RequestAnswer.vue'
import Overview from './Overview.vue'
import DrawingImpact from './DrawingImpact.vue'
import ShipmentProgress from './ShipmentProgress.vue'
import SheetEditor from './SheetEditor.vue'

const {initial}=defineProps({initial:String})
const emit=defineEmits(['preview','updated','busy'])
const records=ref([]),busy=ref(false),error=ref(''),question=ref(''),file=ref(null)
const mode=ref('auto'),kind=ref(''),number=ref(''),log=ref(),picker=ref()
const suggestions=session.nist_only?['전체 측정 결과','원본 FAIL','공차 검토 대상','Plate 초도 검사','가공 파일 집계']:isERP()?['전체 업무 흐름','부서별 지연 현황','변경 요청 현황',...(session.mode==='showcase'?['재검사·출하 보류 요청','SIM-CASE-01 제품 이력']:[]),'최근 작업 도면','설계팀 자료 리스트','도면 리스트','도면 출도 했나?','최근 납품한 제품 품번','출하 미확인 제품 진행 상황',...(session.mode==='showcase'?['JM-3 ECR부터 출하 고객까지','JM-3 최신 도면 적용 여부','JM-3가 들어간 완제품 출하 고객']:[]),'오늘 할 일','인계받은 업무','미처리 문서','기한이 지난 업무','발주서 대조 방법']:['발주서 대조 방법','승인 절차','성적서 검사 방법']
// Store only identifiers in this chat. Every follow-up is re-read under the ERP session.
const focus=ref(null),choices=ref([])
const followUps=['ECN 번호','ECR 번호','BOM','LOT','생산 이력','출하 고객']
function selectItem(item,drawing=''){
  choices.value=[]
  focus.value=item?{item,drawing}:null
}
function updateFocus(result){
  if(!isERP()||session.nist_only)return
  const rows=result.drawings||[]
  const codes=[...new Set(rows.map(r=>r.item))]
  const products=result.products?.filter(r=>r.dataset==='erp').map(r=>r.id)
  const options=products||codes
  const next=result.product_item||result.delivery_item||
    (options.length===1&&(!products||result.products.length===1)?options[0]:'')
  if(next){
    const drawing=rows.length===1&&rows[0].item===next?rows[0].title:
      (!rows.length&&!products&&next===focus.value?.item?focus.value.drawing:'')
    selectItem(next,drawing)
  }else if(products||result.drawings||result.deliveries||result.related||result.overview||result.inbox_refs){
    selectItem(null)
    choices.value=options
  }
}
function attach(value){
  file.value=value
  mode.value='auto';kind.value=number.value=error.value=''
  picker.value.value=''
}
async function append(record){
  records.value.push(record)
  question.value=''
  attach(null)
  emit('updated')
  await nextTick()
  const box=log.value
  if(box) box.scrollTop=box.lastElementChild.offsetTop
}
function sheet(){
  if(busy.value)return
  return append({q:'엑셀 양식 채우기',sheet:true,source:'엑셀 전처리',file:file.value})
}
async function send(example,drawingName='',drawingItem=''){
  const q=example||question.value.trim()
  if(busy.value||(!q&&!file.value))return
  if(file.value && (mode.value==='sheet'||(mode.value==='auto'&&/\.xlsx$/i.test(file.value.name)&&(!isERP()||/양식|채워|전처리|변환/.test(q)))))return sheet()
  busy.value=true;error.value='';emit('busy',true)
  try{
    if(file.value){
      const body=new FormData()
      body.set('file',file.value)
      body.set('mode',mode.value==='auto'&&/스캔|ocr/i.test(q)?'scan':mode.value)
      if(mode.value==='compare'){body.set('kind',kind.value);body.set('number',number.value)}
      const result=await api('agent/file/','POST',body)
      await append({q:[file.value.name,q].filter(Boolean).join(' · '),result,file:result.judgment?file.value:null,
        source:result.pages?'스캔 인식 · 원본 대조 필요':result.judgment?'품질 성적서 · 규칙 검사':'구매 문서 · ERP 대조'})
    }else{
      // Keep business records and uploaded content out of the general conversation.
      const history=records.value.filter(m=>m.conversational).slice(-3).flatMap(m=>[
        {role:'user',content:m.q},{role:'assistant',content:m.text.slice(0,2400)}])
      const item=drawingItem||focus.value?.item
      const drawing=item===focus.value?.item?focus.value?.drawing:''
      const result=await api('agent/chat/','POST',{question:q,history,mode:'auto',
        ...(drawing||records.value.at(-1)?.drawings?.length?{drawing_context:true}:{}),
        ...(item?{previous_item:item}:{}),...(drawing?{previous_drawing:drawing}:{}),
        ...(drawingName?{drawing_name:drawingName}:{})})
      updateFocus(result)
      await append({...result,q})
    }
  }catch(e){error.value=e.message}finally{busy.value=false;emit('busy',false)}
}
function enter(e){
  if(e.isComposing||e.keyCode===229)return
  e.preventDefault()
  send()
}
onMounted(()=>{if(initial)send(initial)})
</script>

<template>
  <section class="card conversation">
    <div class="transcript" ref="log" role="log" aria-label="대화 내용">
      <div v-if="!records.length" class="intro">
        <div class="eyebrow">ERP COPILOT</div><h2>어떤 업무를 도와드릴까요?</h2>
        <p v-if="session.nist_only" class="muted">NIST 검사 결과와 가공 기록을 물어보세요. 첨부한 문서는 별도로 처리합니다.</p>
        <p v-else class="muted">{{isERP()?'부서별 진행 상황과 도면을 조회하거나 ':''}}문서를 첨부해 검사하고 엑셀 양식도 채울 수 있어요.</p>
        <div class="prompts"><button v-for="q in suggestions" :key="q" :disabled="busy||!!file" @click="send(q)">{{q}}</button></div>
        <p v-if="session.mode==='showcase'&&isERP()">
          <RouterLink to="/measurements?characteristic_status=FAIL">불합격 항목 선택 후 재검사·출하 보류 요청 →</RouterLink>
        </p>
      </div>
      <article v-for="(m,i) in records" :key="i" class="exchange">
        <p class="bubble">{{m.q}}</p>
        <div class="answer">
          <div class="eyebrow">{{m.source}}</div>
          <p v-if="m.text" class="preserve">{{m.text}}</p>
          <div class="line" v-if="m.ecr_path">
            <RouterLink v-for="view in ['2d','3d']" :key="view"
              :to="{path:'/flow',query:{productSearch:m.ecr_path.ecr.number,productId:m.product_item,dataset:'erp',release:'1',view}}">
              {{view.toUpperCase()}} ECR → 출하 고객
            </RouterLink>
          </div>
          <RouterLink v-else-if="m.product_item" :to="{path:'/flow',query:{productSearch:m.product_item,productId:m.product_item,dataset:'erp'}}">{{m.product_item}} 제품 이력과 연결 문서 →</RouterLink>
          <RouterLink v-if="m.related" :to="m.related">{{m.related.path==='/flow'?'전체 흐름':m.related.path==='/processes'?'가공 기록':'관련 실측'}} 보기 →</RouterLink>
          <a v-for="r in m.guide?.references" :key="r.url" :href="r.url" target="_blank" rel="noopener noreferrer">{{r.name}} ↗ </a>
          <RouterLink class="task" v-for="row in m.inbox_refs" :key="row.team+row.number" :to="link(row)">{{row.team}} · {{row.number}} 흐름도 →</RouterLink>
          <div v-for="row in m.drawings" :key="row.title+row.parent+row.modified" class="drawing">
            <b>{{row.title}}</b><small>{{row.parent}} · {{row.description}} · {{row.modified.slice(0,16)}}</small>
            <strong v-if="m.drawings.length>1&&'drawing_ecn' in row">도면 본문 · {{row.drawing_ecn||'ECN 번호 미확인'}}</strong>
            <div v-if="row.drawing_demo" class="demo-release">
              <strong>{{row.drawing_demo.released?'출도 완료':'출도 미확인'}} · 가상 시연</strong>
              <template v-for="r in row.drawing_demo.runs" :key="r.id">
                <button v-if="r.status==='미적용'" class="apply-line miss" :aria-expanded="!!r.showImpact" @click="r.showImpact=!r.showImpact">
                  <b>{{r.id}}</b><span>{{r.started_at}} 착수</span><span>{{r.applied_revision}} 사용</span><b>미적용 · AI 영향 확인 및 인계 →</b>
                </button>
                <div v-else class="apply-line"><b>{{r.id}}</b><span>{{r.started_at}} 착수</span><span>{{r.applied_revision}} 사용</span><b>{{r.status}}</b></div>
                <DrawingImpact v-if="r.showImpact" :run-id="r.id" @close="r.showImpact=false"/>
              </template>
              <div class="line">
                <RouterLink v-for="view in ['2d','3d']" :key="view"
                  :to="{path:'/flow',query:{productSearch:row.item,productId:row.item,dataset:'erp',release:'1',run:row.focus_run||undefined,view}}">{{view.toUpperCase()}} 출도·적용 경로 →</RouterLink>
              </div>
              <small>승인·메일·적용 기록은 가상입니다. ERP 대장 기준 · {{row.release.status}}</small>
            </div>
            <div v-else-if="row.release" class="release-state" :class="{verified:row.release.status==='연결 ECN 배포 확인'}">
              <strong>{{row.release.status}}</strong><span v-if="m.drawings.length>1">{{row.release.evidence}}</span>
            </div>
            <div class="line"><button v-if="row.preview" @click="emit('preview',row)">원본 보기</button>
              <span v-else>미리보기 미지원</span>
              <button v-if="!row.release&&!('drawing_ecn' in row)" :disabled="busy||!!file" @click="send(row.item+' 도면 ECN 번호 알려줘',row.title,row.item)">ECN 번호</button>
              <button v-if="!row.release" :disabled="busy||!!file" @click="send(row.item+' 도면 출도 확인',row.title,row.item)">출도 확인</button>
              <RouterLink :to="link(row)">업무 흐름 →</RouterLink></div>
          </div>
          <div v-if="m.catalog?.length" class="design-list">
            <div v-for="(r,i) in m.catalog" :key="i">
              <b>{{r.kind}}</b>
              <RouterLink v-if="r.open" :to="{path:'/flow',query:{productSearch:r.item,productId:r.item,dataset:'erp',documentId:r.document}}">{{r.title}}{{r.title===r.item?'':' · '+r.item}} →</RouterLink>
              <span v-else>{{r.item}} · 공통 목록 · 원본 열람 제한</span>
            </div>
          </div>
          <RouterLink v-for="code in m.shared_codes" :key="code" class="task"
            :to="{path:'/flow',query:{productSearch:code,productId:code,dataset:'erp'}}">{{code}} · 공개 품번 이력 →</RouterLink>
          <div v-if="m.assembly?.length" class="evidence-notes assembly-answer">
            <small>{{session.mode==='showcase'?'시연 ERP · 가상 데이터':'ERPNext'}} · 제조 전표별 출하 근거</small>
            <div v-for="r in m.assembly" :key="r.entry+':'+r.serial" class="shipment-row">
              <strong>{{r.product}} · {{r.serial||'시리얼 미기재'}}</strong>
              <RouterLink v-if="r.delivery" :to="link(r.delivery)"> → {{r.delivery.customer||'고객 미기재'}} · {{r.delivery.date}} · {{r.delivery.number}} ↗</RouterLink>
              <b v-else> · 출하 미확인</b>
              <ShipmentProgress v-if="r.progress" :info="r.progress"/>
              <div class="line" v-if="r.progress">
                <RouterLink v-for="view in ['2d','3d']" :key="view" :to="{path:'/flow',query:{productSearch:r.tracking,productId:r.tracking,dataset:'erp',shipmentSerial:r.serial,view}}">{{view.toUpperCase()}} 진행 단계 보기 →</RouterLink>
              </div>
              <small>{{r.bom||'BOM 미확인'}}{{r.reference?' (구성 참고)':''}} · {{r.entry}} · {{r.date}}</small>
            </div>
            <div class="line" v-if="m.assembly.some(r=>r.delivery)">
              <RouterLink v-for="view in ['2d','3d']" :key="view" :to="{path:'/flow',query:{productSearch:m.assembly[0].tracking,productId:m.assembly[0].tracking,dataset:'erp',view}}">{{view.toUpperCase()}} 출하 경로 보기 →</RouterLink>
            </div>
          </div>
          <div v-if="m.deliveries?.length" class="evidence-notes">
            <small>제출된 출하 전표 · 최근 5건까지</small>
            <div v-for="r in m.deliveries" :key="r.number+':'+r.code" class="shipment-row">
              <RouterLink v-if="r.code" :to="{path:'/flow',query:{productSearch:r.code,productId:r.code,dataset:'erp'}}">{{r.code}} 이력 →</RouterLink>
              <RouterLink class="task" :to="link(r)">{{r.number}} · {{r.date||'전표일 미기재'}} · {{r.customer||'고객 미기재'}} → 영업 흐름</RouterLink>
            </div>
          </div>
          <RequestAnswer v-if="m.request_mode" :answer="m"/>
          <RouterLink class="task" v-for="r in m.products" :key="r.dataset+r.id"
            :to="{path:'/flow',query:{productSearch:m.term,productId:r.id,dataset:r.dataset}}">
            <b>{{r.name}} · {{r.code}} →</b>
            <small>{{r.matches.map(x=>x.value).join(' · ')}} · 제품 이력과 연결 문서</small>
          </RouterLink>
          <Overview v-if="m.overview" :data="m.overview" compact/>
          <SheetEditor v-if="m.sheet" :initial="m.file" @updated="emit('updated')"/>
          <DocumentResult v-if="m.result" :result="m.result" :file="m.file" @updated="emit('updated')"/>
        </div>
      </article>
    </div>
    <form class="composer" @submit.prevent="send()">
      <p v-if="error" role="alert">{{error}}</p>
      <p v-if="busy" role="status">확인하고 있습니다…</p>
      <div v-if="file" class="line">
        <strong>{{file.name}}</strong>
        <select aria-label="처리 방식" v-model="mode" :disabled="busy">
          <option value="auto">자동 분류</option><option value="inspection">성적서 검사</option>
          <option value="scan">스캔 인식</option><option v-if="isERP()" value="compare">구매 문서 대조</option>
          <option v-if="/\.xlsx$/i.test(file.name)" value="sheet">엑셀 양식 채우기</option>
        </select><button type="button" :disabled="busy" @click="attach(null)">첨부 해제</button>
        <template v-if="mode==='compare'">
          <select aria-label="문서 종류" v-model="kind"><option value="">자동 분류</option><option value="order">발주서</option><option value="receipt">거래명세서</option></select>
          <input aria-label="대조 번호" v-model.trim="number" maxlength="140" placeholder="ERP 문서 번호 (선택)">
        </template>
      </div>
      <div v-if="!file&&focus" class="follow-ups" aria-label="품번 이어서 질문">
        <strong>{{focus.item}}</strong>
        <button v-for="q in followUps" :key="q" type="button" :disabled="busy||!!question.trim()" @click="send(q)">{{q}}</button>
        <button type="button" :disabled="busy" @click="selectItem(null)">품번 해제</button>
      </div>
      <div v-else-if="!file&&choices.length" class="follow-ups">
        <strong>이어서 질문할 품번 선택</strong>
        <button v-for="code in choices" :key="code" type="button" :disabled="busy" @click="selectItem(code)">{{code}}</button>
      </div>
      <textarea v-model="question" aria-label="에이전트 질문" :disabled="busy" maxlength="600" rows="2" @keydown.enter.exact="enter"
        :placeholder="file?'보내기를 누르면 선택한 방식으로 파일을 처리합니다.':'업무나 사용법을 물어보세요. 일반 대화도 가능합니다.'"></textarea>
      <div class="line">
        <input hidden ref="picker" aria-label="파일 첨부" type="file" :accept="isERP()?'.pdf,.png,.jpg,.jpeg,.csv,.tsv,.xlsx':'.pdf,.png,.jpg,.jpeg,.xlsx'" @change="attach($event.target.files[0])">
        <button type="button" :disabled="busy" @click="picker.click()">＋ 파일 첨부</button>
        <button type="button" v-if="!file" :disabled="busy" @click="sheet">엑셀 양식 채우기</button>
        <RouterLink v-if="!file&&!busy&&(session.nist_only||session.mode!=='local')" class="button"
          :to="{path:'/flow',state:{productSearch:question.length<=140?question.trim():''}}">제품 이력 찾기</RouterLink>
        <button class="primary" :disabled="busy||(!question.trim()&&!file)">보내기</button>
      </div>
    </form>
    <small>첨부당 8MB · {{session.nist_only?'첨부는 실측 DB에 저장되지 않습니다':'ERP 변경은 별도 승인 필요'}} · 새 대화 시 이전 내용이 사라집니다.</small>
  </section>
</template>
<style scoped>
.follow-ups{display:flex;align-items:center;flex-wrap:wrap;gap:5px;grid-column:1/-1}
.follow-ups strong{font-size:14px;color:#095c52;overflow-wrap:anywhere;margin-right:5px}
.composer .follow-ups button{min-height:32px;padding:4px 9px;border-radius:16px;background:#f2f8f9;color:#155958;border-color:#d5e7e8;font-size:13px}
.follow-ups button:hover{background:#def5ef}
.conversation{display:flex;flex-direction:column;gap:12px}
.transcript{overflow:auto;overflow-anchor:none;position:relative;max-height:max(44vh,calc(100dvh - 415px));scrollbar-gutter:stable}
.intro{padding:clamp(23px,5vh,62px) 4%;text-align:center}
.intro h2{font-size:clamp(22px,3vw,30px);margin-top:6px}
.prompts{display:flex;justify-content:center;gap:9px;flex-wrap:wrap;margin:25px auto 0;max-width:650px}
.prompts button{background:#f2f8f9;border-color:#d5e7e8;color:#155958;border-radius:20px}
.prompts button:hover{background:#def5ef}
.exchange{padding:8px clamp(4px,2vw,26px) 16px}
.bubble{border-radius:16px 16px 2px;background:var(--navy);color:white;padding:10px 16px;margin-left:auto;max-width:84%;width:fit-content;white-space:pre-wrap}
.drawing{border:1px solid var(--line);border-radius:11px;padding:13px;margin:12px 0;background:#f7fafc}
.drawing .line{margin-top:8px;justify-content:start}
.composer{padding:12px;border:1px solid #b7cbd8;border-radius:14px;background:#fff;box-shadow:0 4px 12px #1838570a}
.composer:focus-within{border-color:var(--teal)}
.composer textarea{min-height:54px;border:0;padding:6px;max-height:140px;outline:none}
.composer .line{justify-content:start;gap:6px}
.composer button{padding:7px 11px;min-height:36px}
.composer .primary{margin-left:auto;padding-inline:20px}
@media(max-width:600px){.composer button{font-size:12px;padding-inline:6px}.intro{padding:15px 0}.composer{padding:8px}.conversation small{font-size:12px}}
</style>

<style scoped>
.demo-release{padding:10px 0;display:grid;gap:6px;color:#116257}
.apply-line{display:flex;flex-wrap:wrap;gap:4px 15px;font-size:14px}
.apply-line.miss{color:#9e2f22;background:#fff4ea;border-color:#e4b698;padding:7px;text-align:left;justify-content:start}
.design-list{margin-top:10px;border-top:1px solid var(--line)}
.design-list>div{display:grid;grid-template-columns:55px 1fr;gap:8px;padding:8px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
.design-list b{color:var(--grey);font-size:13px}
.release-state{display:flex;gap:10px;flex-wrap:wrap;color:#80500a;background:#fff6df;padding:6px 10px;border-radius:6px}
.release-state.verified{color:#066359;background:#e2f7ef}
.shipment-row{padding:8px 0;border-top:1px solid #87a2b13d;overflow-wrap:anywhere}
.shipment-row small{display:block;margin-top:4px}
.shipment-row b{color:var(--grey)}
</style>
