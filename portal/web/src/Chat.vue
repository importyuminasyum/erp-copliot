<script setup>
import {nextTick,onMounted,ref} from 'vue'
import {api,isERP,link,session} from './api'
import DocumentResult from './DocumentResult.vue'
import RequestAnswer from './RequestAnswer.vue'
import Overview from './Overview.vue'
import DrawingImpact from './DrawingImpact.vue'
import ShipmentProgress from './ShipmentProgress.vue'
import ConvertPanel from './ConvertPanel.vue'
import SheetEditor from './SheetEditor.vue'

const {initial,tool}=defineProps({initial:String,tool:String})
const converter=ref(null),more=ref(false)
const emit=defineEmits(['preview','updated','busy'])
const records=ref([]),busy=ref(false),error=ref(''),question=ref(''),file=ref(null)
const mode=ref('auto'),kind=ref(''),number=ref(''),log=ref(),picker=ref()
const suggestions=session.nist_only?['전체 측정 결과','원본 FAIL','공차 검토 대상','Plate 초도 검사','가공 파일 집계']:isERP()?['오늘 할 일','전체 업무 흐름','부서별 지연 현황','변경 요청 현황',...(session.mode==='showcase'?['재검사·출하 보류 요청','SIM-CASE-01 제품 이력']:[]),'최근 작업 도면','설계팀 자료 리스트','도면 리스트','도면 출도 했나?','최근 납품한 제품 품번','출하 미확인 제품 진행 상황',...(session.mode==='showcase'?['JM-3 ECR부터 출하 고객까지','JM-3 최신 도면 적용 여부','JM-3가 들어간 완제품 출하 고객']:[]),'인계받은 업무','미처리 문서','기한이 지난 업무','발주서 대조 방법']:['발주서 대조 방법','승인 절차','성적서 검사 방법']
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
function convert(input=null,example=false){
  if(busy.value)return
  converter.value={file:input,example}
  if(input===file.value&&input)attach(null)
}
async function checkSource(input){
  converter.value=null
  attach(input);mode.value='inspection'
  await send('성적서 검사')
}
function importTable(sourceText){
  converter.value=null
  return append({q:'인식한 표로 엑셀 양식 채우기',sheet:true,sourceText,source:'표 인식 · 엑셀 전처리'})
}
function askTable(q){
  converter.value=null
  attach(null)
  return send(q)
}
function sheet(){
  if(busy.value)return
  return append({q:'엑셀 양식 채우기',sheet:true,source:'엑셀 전처리',file:file.value})
}
function documentReply(q){
  const last=records.value.at(-1)
  const source=last?.result?.judgment?last.result:last?.inspection
  if(!source||!/^(?:그럼|이거|이건|이성적서|이문서|이파일|검사|판정|불합격|왜|뭐가|문제|다음|어떻게|조치|어떤항목|요약|결과|사유|근거)/.test(q.replace(/\s/g,'')))return
  if(/출하|납품|인계|변경요청|이력|부서|도면|ECR|ECN|LOT|BOM|[A-Za-z]+-\d/i.test(q))return
  if(!/판정|불합격|왜|요약|근거|문제|사유|검사결과|어떤항목|다음조치|어떻게해/.test(q.replace(/\s/g,'')))return
  const {fields,judgment:j}=source
  const fails=j.checks.filter(c=>c.grounded&&c.pass===false)
  const text=[(fields.doc_no||'첨부 성적서')+' · '+j.verdict,
    ...fails.map(c=>c.name+' 측정값 '+c.measured+' '+c.unit+' · 기준 '+(c.spec_label||c.evidence?.quote||'원본 기준 대조 필요')),
    ...(j.missing_required||[]).map(v=>'필수 항목 누락 · '+v),
    ...(j.review_reasons||[]).map(v=>v.reason||v),
    j.verdict==='불합격'?'해당 LOT의 사용 이력과 출하 범위를 확인하고 품질 담당자에게 재검사를 요청하세요.':
      j.verdict==='합격'?'확인된 검사 기준을 충족합니다. 출하 여부는 ERP 전표에서 별도로 확인하세요.':'원본 수치와 판정 근거를 다시 확인하세요.']
  return {q,source:'첨부 성적서 · 판정 근거',text:text.join('\n'),inspection:source}
}
async function send(example,drawingName='',drawingItem=''){
  const q=example||question.value.trim()
  if(busy.value||(!q&&!file.value))return
  const reply=!file.value&&documentReply(q)
  if(reply)return append(reply)
  if(file.value&&mode.value==='auto'&&/양식|채워|전처리/.test(q)&&/\.xlsx$/i.test(file.value.name))return sheet()
  if(mode.value==='convert'||mode.value==='auto'&&(/(?:pdf|엑셀|xlsx|표).*(?:변환|내보내|저장|추출)|(?:pdf|엑셀|xlsx)(?:로|으로)\s*(?:바꿔|만들|옮겨)/i.test(q)||
     file.value&&/^(?:변환|표\s*인식|표\s*추출)/.test(q)))return convert(file.value)
  if(file.value&&mode.value==='sheet')return sheet()
  busy.value=true;error.value='';emit('busy',true)
  try{
    if(file.value){
      const body=new FormData()
      body.set('file',file.value)
      body.set('mode',mode.value==='auto'&&/스캔|ocr/i.test(q)?'scan':mode.value)
      if(mode.value==='compare'){body.set('kind',kind.value);body.set('number',number.value)}
      const result=await api('agent/file/','POST',body)
      if(result.table_preview){
        converter.value={file:file.value,notice:result.notice}
        attach(null);question.value=''
        return
      }
      selectItem(isERP()&&result.judgment?result.fields?.item_code:null)
      await append({q:[file.value.name,q].filter(Boolean).join(' · '),result,file:file.value,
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
onMounted(()=>{
  if(tool==='convert'||tool==='sample')convert(null,tool==='sample'&&session.mode==='showcase'&&isERP())
  else if(initial)send(initial)
})
</script>

<template>
  <ConvertPanel v-if="converter" :initial="converter.file" :example="converter.example" :notice="converter.notice"
    @busy="emit('busy',$event)" @updated="emit('updated')" @close="converter=null"
    @inspect="checkSource" @transfer="importTable" @ask="askTable"/>
  <section v-show="!converter" class="card conversation" @dragover.prevent @drop.prevent="!busy&&attach($event.dataTransfer.files[0])">
    <div class="transcript" ref="log" role="log" aria-label="대화 내용">
      <div v-if="!records.length" class="intro">
        <div class="eyebrow">ERP COPILOT</div><h2>어떤 업무를 도와드릴까요?</h2>
        <p v-if="session.nist_only" class="muted">NIST 검사 결과와 가공 기록을 물어보세요. 첨부한 문서는 별도로 처리합니다.</p>
        <p v-else class="muted">{{isERP()?'부서별 진행 상황과 도면을 조회하거나 ':''}}문서를 첨부해 검사하고 엑셀 양식도 채울 수 있어요.</p>
        <div class="launch" v-if="isERP()">
          <button :disabled="busy||!!file" @click="convert()"><small>문서 처리</small><b>PDF ↔ 엑셀 변환</b><span>표 인식과 원본 대조 →</span></button>
          <button :disabled="busy||!!file" @click="send('부서별 지연 현황')"><small>업무 진행</small><b>어디서 지연됐나요?</b><span>부서별 승인과 인계 →</span></button>
          <button :disabled="busy||!!file" @click="send(session.mode==='showcase'?'JM-3 ECR부터 출하 고객까지':'최근 작업 도면')">
            <small>{{session.mode==='showcase'?'시연 · JM-3':'설계 자료'}}</small>
            <b>{{session.mode==='showcase'?'설계 변경부터 출하까지':'최근 작업 도면'}}</b><span>도면과 제품 이력 →</span></button>
        </div>
        <div class="prompts"><button v-for="q in (more?suggestions:suggestions.slice(0,6))" :key="q" :disabled="busy||!!file" @click="send(q)">{{q}}</button>
          <button v-if="suggestions.length>6" @click="more=!more">{{more?'접기':'질문 더 보기'}}</button>
        </div>
        <p v-if="session.mode==='showcase'&&isERP()">
          <RouterLink to="/measurements?characteristic_status=FAIL">불합격 항목 선택 후 재검사·출하 보류 요청 →</RouterLink>
        </p>
      </div>
      <article v-for="(m,i) in records" :key="i" class="exchange">
        <p class="bubble">{{m.q}}</p>
        <div class="answer">
          <div class="eyebrow">{{m.source}}</div>
          <template v-if="m.ecr_path">
            <section class="change-report">
              <div class="line">
                <strong>{{m.product_item}} · 가상 ECR 요청 · {{m.ecr_path.ecr.number}}</strong>
                <span>{{m.ecr_path.ecr.from_team}} → {{m.ecr_path.ecr.to_team}} · {{m.ecr_path.ecr.requested_at}}</span>
              </div>
              <p>{{m.ecr_path.ecr.reason}}</p>
              <div class="milestones">
                <div><small>ECN 승인</small><b>{{m.ecr_path.target.ecn}}</b><small>{{m.ecr_path.target.approved_at}}</small></div>
                <div><small>배포 메일</small><b>{{m.ecr_path.released?m.ecr_path.target.revision+' 출도 완료':'출도 미확인'}}</b><small>{{m.ecr_path.target.sent_at||'미확인'}}</small></div>
                <div><small>생산 적용</small><b>{{m.ecr_path.counts['적용']}}건 적용</b><small class="warn">미적용 {{m.ecr_path.counts['미적용']}}건</small></div>
              </div>
              <div v-for="r in m.ecr_path.runs" :key="r.id" class="run-evidence">
                <b :class="{warn:r.status==='미적용'}">{{r.id}} · {{r.applied_revision}} {{r.status==='미적용'?'사용 (최신 미적용)':r.status}}</b>
                <span>{{r.output||'완제품 미확인'}} → {{r.delivery?r.delivery.customer||'고객 미기재':'출하 고객 미확인'}}</span>
                <RouterLink v-if="r.status==='미적용'" :to="{path:'/flow',query:{productSearch:m.product_item,release:'1',run:r.id,impact:'1'}}">영향 확인 및 인계 →</RouterLink>
                <small v-else-if="r.delivery">{{r.delivery.number}}</small>
              </div>
              <small>가상 변경·생산 기록과 열람 가능한 시연 ERP 전표를 대조했습니다.</small>
              <details><summary>전체 근거 보기</summary><p class="preserve">{{m.text}}</p></details>
            </section>
          </template>
          <p v-else-if="m.text" class="preserve">{{m.text}}</p>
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
          <SheetEditor v-if="m.sheet" :source-text="m.sourceText" :initial="m.file" @updated="emit('updated')"/>
          <DocumentResult v-if="m.result" :result="m.result" :file="m.file" @updated="emit('updated')"/>
          <button v-if="m.result?.judgment&&i===records.length-1" :disabled="busy||!!file" @click="send('판정 근거와 다음 조치 알려줘')">판정 근거와 다음 조치</button>
          <button v-if="m.result&&m.file" :disabled="busy" @click="convert(m.file)">원본 표 인식 · 파일 변환</button>
        </div>
      </article>
    </div>
    <form class="composer" @submit.prevent="send()">
      <p v-if="error" role="alert">{{error}}</p>
      <p v-if="busy" role="status">확인하고 있습니다…</p>
      <div v-if="file" class="line">
        <strong>{{file.name}}</strong>
        <select aria-label="처리 방식" v-model="mode" :disabled="busy">
          <option value="auto">자동 분류</option><option value="convert">표 인식 · 파일 변환</option><option value="inspection">성적서 검사</option>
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
        <button type="button" :disabled="busy" @click="convert(file)">표 인식 · 변환</button>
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
.launch{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:20px auto 12px}
.launch button{display:grid;text-align:left;justify-content:stretch;gap:6px;background:#f6fafb;border-radius:14px;padding:16px}
.launch button:first-child{background:#eaf6f3;border-color:#acd7cd}
.launch b{font-size:17px;color:#102b42}
.launch small,.launch span{font-size:13px;color:#11645e}
.launch span{font-weight:500;color:#526a80}
.launch button:hover{border-color:#087771}
@media(max-width:690px){.launch{grid-template-columns:1fr;gap:7px}.launch button{display:flex;justify-content:space-between;align-items:center;padding:10px}.launch b{font-size:14px}.launch span{display:none}}
.intro{padding:clamp(14px,2vh,28px) 3%;text-align:center}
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
.composer .line{justify-content:start;gap:6px;overflow-wrap:anywhere}
.composer button{padding:7px 11px;min-height:36px}
.composer .primary{margin-left:auto;padding-inline:20px}
@media(max-width:600px){.composer button{font-size:12px;padding-inline:6px}.intro{padding:15px 0}.composer{padding:8px}.conversation small{font-size:12px}}
</style>

<style scoped>
.change-report{border:1px solid var(--line);border-radius:12px;padding:15px;margin:8px auto 12px}
.milestones{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.milestones>div{padding:10px 14px;background:#eef6f6;border-radius:10px}
.run-evidence{display:flex;align-items:center;gap:10px;justify-content:space-between;flex-wrap:wrap;padding:11px 0;border-bottom:1px solid var(--line);font-size:14px}
.change-report>small{margin:9px 0}
.change-report summary{font-size:13px;font-weight:600;color:#325970}
@media(max-width:560px){.milestones{grid-template-columns:1fr}.milestones>div{display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px}}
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
