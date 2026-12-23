<script setup>
import {computed,onMounted,ref,watch} from 'vue'
import {api,isERP,session} from './api'
import InspectionDraft from './InspectionDraft.vue'
import Paper from './Paper.vue'
const props=defineProps({initial:File,example:Boolean,notice:String})
const emit=defineEmits(['close','inspect','transfer','ask','updated','busy'])
const diagnostics=ref(null)
const input=ref(),file=ref(null),result=ref(),busy=ref(''),error=ref(''),saved=ref('')
const active=ref(0),original=ref([]),page=ref(0),reviewed=ref(false),sourceOpen=ref(false),all=ref(false)
const group=computed(()=>result.value?.tables[active.value])
const source=computed(()=>/\.(pdf|jpe?g|png)$/i.test(file.value?.name||''))
const visibleRows=computed(()=>group.value?.rows.slice(page.value*12,page.value*12+12)||[])
const chosen=computed(()=>all.value?result.value.tables:[group.value])
const edits=computed(()=>result.value?.tables.reduce((count,t,i)=>count+t.rows.reduce((n,row,j)=>n+row.filter((v,k)=>v!==original.value[i].rows[j][k]).length,0),0)||0)
const lookup=computed(()=>{
  const items=new Set(),lots=new Set()
  for(const table of result.value?.tables||[]){
    table.rows.forEach((row,i)=>row.forEach((v,j)=>{
      const key=v.toLowerCase().replace(/[\s._]/g,'')
      const list=/^(품번|품목코드|itemcode|제품품번)$/.test(key)?items:/^(lot|lot번호|lotno|로트번호)$/.test(key)?lots:null
      if(!list)return
      const right=row[j+1]?.trim()
      const candidates=right&&/^(?=.*\d)[\w./-]{2,100}$/.test(right)?[right]:i===0?table.rows.slice(1).map(r=>r[j].trim()):[]
      for(const value of candidates)if(/^(?=.*\d)[\w./-]{2,100}$/.test(value))list.add(value)
    }))
  }
  return {item:items.size===1?[...items][0]:'',lot:lots.size===1?[...lots][0]:''}
})
watch(busy,v=>emit('busy',!!v))
watch(active,()=>{page.value=0;changed()})
function changed(){diagnostics.value=null;reviewed.value=false;saved.value='';error.value=''}
function reset(){
  result.value=null;file.value=null;original.value=[];active.value=page.value=0;all.value=sourceOpen.value=false
  changed()
}
async function read(next,sheet='',sample=false){
  if(busy.value)return
  if(!sheet)reset()
  busy.value='원본을 읽고 표와 항목을 확인하고 있습니다…'
  try{
    if(sample)next=new File([await api('agent/convert/sample/')],'QC-2412-003_재검사_불합격.pdf',{type:'application/pdf'})
    if(!next)return
    file.value=next
    if(!next.size||next.size>8*1024**2)throw Error('8MB 이하의 문서를 선택하세요.')
    const body=new FormData()
    body.set('file',next)
    if(sheet)body.set('sheet',sheet)
    const data=await api('agent/convert/read/','POST',body)
    original.value=JSON.parse(JSON.stringify(data.tables))
    result.value=data
    active.value=page.value=0;sourceOpen.value=source.value;all.value=data.tables.length>1
    changed();emit('updated')
  }catch(e){error.value=e.message}
  finally{busy.value='';if(input.value)input.value.value=''}
}
async function selectSheet(event){
  const select=event.target
  await read(file.value,select.value)
  if(group.value)select.value=group.value.name
}
function pick(files){
  if(!files?.length)return
  if(files.length!==1){error.value='문서를 한 번에 하나씩 선택하세요.';return}
  read(files[0])
}
async function download(format){
  if(busy.value)return
  error.value=saved.value=''
  busy.value='검토한 내용으로 파일을 만들고 있습니다…'
  try{
    const tables=chosen.value.map(({name,rows})=>({name,rows}))
    const blob=await api('agent/convert/export/','POST',{tables,format})
    if(!(blob instanceof Blob))throw Error('파일을 만들지 못했습니다. 다시 시도하세요.')
    const url=URL.createObjectURL(blob),a=document.createElement('a')
    a.href=url;a.download=file.value.name.replace(/\.[^.]+$/,'')+'_변환본.'+format;a.click()
    setTimeout(()=>URL.revokeObjectURL(url),30000)
    saved.value=chosen.value.length+'개 표 · '+a.download+' 다운로드를 시작했습니다.'
    emit('updated')
  }catch(e){error.value=e.message}
  finally{busy.value=''}
}
const canInspect=computed(()=>!source.value&&group.value?.rows.some(r=>/검사항목|측정값|백래시|backlash|실측값/i.test(r.join('').replace(/\s/g,''))))
async function inspectValues(){
  if(busy.value||!reviewed.value)return
  busy.value='검토한 셀을 품질 기준과 대조하고 있습니다…'
  error.value='';diagnostics.value=null
  try{
    const text=group.value.rows.map(r=>r.join(' ')).join('\n')
    diagnostics.value=await api('agent/scan/review/','POST',{kind:'inspection',pages:[text],confirmed:true})
    emit('updated')
  }catch(e){error.value=e.message}finally{busy.value=''}
}
function transfer(){
  const csv=group.value.rows.map(row=>row.map(v=>'"'+v.replaceAll('"','""')+'"').join(',')).join('\n')
  emit('transfer',csv)
}
function goTo(index){
  page.value=Math.floor(index/12)
  requestAnimationFrame(()=>document.querySelector('.convert [aria-label="'+(index+1)+'행 3열"]')?.focus())
}
function restore(){
  group.value.rows=JSON.parse(JSON.stringify(original.value[active.value].rows))
  changed()
}
onMounted(()=>{if(props.initial||props.example)read(props.initial,'',props.example)})
</script>

<template>
  <section class="card convert" aria-label="문서 인식과 변환">
    <div class="line">
      <div><p class="eyebrow">원본 유지 · 변환만으로 ERP에 반영되지 않습니다</p><h2>표 인식과 파일 변환</h2></div>
      <button :disabled="!!busy" @click="emit('close')">대화로 돌아가기</button>
    </div>
    <input hidden type="file" ref="input" aria-label="변환할 파일" accept=".pdf,.xlsx,.csv,.tsv,.png,.jpg,.jpeg" @change="pick($event.target.files)">
    <div v-if="!result&&!busy" class="drop" @dragover.prevent @drop.prevent="pick($event.dataTransfer.files)">
      <div class="types"><b>PDF</b> ⇄ <b>Excel</b></div>
      <h2>문서를 여기에 놓거나 파일을 선택하세요</h2>
      <p>표와 텍스트를 확인하고 수정한 뒤 새 파일로 저장합니다.</p>
      <small>PDF 5쪽 이내 · XLSX, CSV, TSV, PNG, JPG · 파일당 최대 8MB</small>
      <div class="actions">
        <button class="primary" @click="input.click()">파일 선택</button>
        <button v-if="session.mode==='showcase'&&isERP()" @click="read(null,'',true)">재검사 성적서로 체험</button>
      </div>
    </div>
    <p v-if="busy" role="status" class="tip">{{busy}}</p>
    <p v-if="error" role="alert">{{error}}</p>
    <fieldset v-if="result" :disabled="!!busy">
      <div class="line head">
        <div><b>{{file.name}}</b><small>{{result.ocr?'스캔 인식':'문서 인식'}} · 표 {{result.tables.length}}개 · 수정 {{edits}}셀</small></div>
        <div class="actions">
          <select v-if="result.sheets.length>1" aria-label="변환 시트" :value="group.name" @change="selectSheet" :disabled="!!busy">
            <option v-for="s in result.sheets" :key="s">{{s}}</option>
          </select>
          <button v-if="source" @click="sourceOpen=!sourceOpen">{{sourceOpen?'원본 접기':'원본 대조'}}</button>
          <button @click="reset">다른 파일</button>
        </div>
      </div>
      <p v-if="notice&&file===initial" class="hint">{{notice}}</p>
      <div class="inspect" :class="{split:sourceOpen}">
        <div v-if="sourceOpen" class="paper"><Paper :local-file="file"/></div>
        <div class="review">
          <div class="actions" role="group" aria-label="표 선택">
            <button v-for="(t,i) in result.tables" :key="i" :class="{active:i===active}" :aria-pressed="active===i" @click="active=i">{{t.name}}</button>
          </div>
          <div class="line mobile">
            <small>{{group.rows.length}}행 × {{group.rows[0].length}}열 · 셀을 눌러 수정하세요.</small>
            <button v-if="edits" @click="restore">현재 표 되돌리기</button>
          </div>
          <div v-if="group.review?.length" class="flagged">
            <b>원본 대조 권장 · {{group.review.length}}행</b>
            <div class="actions">
              <button v-for="r in group.review" :key="r.index" @click="goTo(r.index)">{{r.index+1}}행{{r.codes.length?' · 후보 '+r.codes.join(', '):''}}</button>
            </div>
          </div>
          <div class="scroll data">
            <table>
              <tbody><tr v-for="(row,i) in visibleRows" :key="active+'-'+page+'-'+i" :class="{flag:group.review?.some(r=>r.index===page*12+i)}">
                <th scope="row">{{page*12+i+1}}</th>
                <td v-for="(v,j) in row" :key="j" :class="{changed:v!==original[active].rows[page*12+i][j],failed:v.trim()==='불합격'||v.trim().toUpperCase()==='FAIL'}">
                  <textarea :aria-label="(page*12+i+1)+'행 '+(j+1)+'열'" :rows="Math.min(6,Math.max(1,Math.ceil(v.length/16),v.split('\n').length))"
                    maxlength="4000" v-model="row[j]" @input="changed"></textarea>
                </td>
              </tr></tbody>
            </table>
          </div>
          <div v-if="group.rows.length>12" class="actions">
            <button :disabled="!page" @click="page--">이전 행</button>
            {{page+1}} / {{Math.ceil(group.rows.length/12)}}
            <button :disabled="(page+1)*12>=group.rows.length" @click="page++">다음 행</button>
          </div>
          <small v-for="note in result.notes" :key="note">{{note}}</small>
          <div v-if="canInspect" class="actions">
            <label><input type="checkbox" v-model="reviewed" @change="diagnostics=null">수치와 단위를 대조했습니다</label>
            <button :disabled="!reviewed" @click="inspectValues">현재 시트 검사</button>
          </div>
          <div v-if="diagnostics" class="sheet-check" role="status">
            <b>시트 검사 · 검토 전용</b>
            <div v-for="(c,i) in diagnostics.checks" :key="i" :class="{warn:c.grounded&&!c.pass}">
              {{c.name}} · {{c.measured}} {{c.unit}} · {{c.spec_label}} · {{!c.grounded?'확인 필요':c.pass?'합격':'불합격'}}
            </div>
            <small v-if="!diagnostics.checks.length">판정할 항목을 찾지 못했습니다. 항목명과 측정값을 확인하세요.</small>
            <small v-if="diagnostics.missing.length">누락 · {{diagnostics.missing.join(', ')}}</small>
            <small v-for="(warning,i) in diagnostics.warnings" :key="i">{{warning.reason||warning}}</small>
            <small>현재 시트의 값만 검사했습니다. 변경 요청에는 원본 성적서가 필요합니다.</small>
          </div>
          <div v-if="isERP()&&(lookup.item||lookup.lot)" class="actions related">
            <span>인식한 번호</span>
            <button v-if="lookup.item" :disabled="result.ocr&&!reviewed"  @click="emit('ask',lookup.item+' BOM')">{{lookup.item}} BOM 질문</button>
            <RouterLink v-if="lookup.lot&&(!result.ocr||reviewed)" :to="{path:'/flow',query:{lot:lookup.lot,view:'2d'}}">{{lookup.lot}} LOT 추적 →</RouterLink>
          </div>
        </div>
      </div>
      <div class="line foot">
        <div class="actions">
          <label v-if="result.tables.length>1"><input type="checkbox" v-model="all" @change="changed">전체 표 포함</label>
          <label v-if="result.ocr"><input type="checkbox" v-model="reviewed">OCR 대조 완료</label>
          <button v-if="file.name.toLowerCase().endsWith('.pdf')" @click="emit('inspect',file)">원본 성적서 검사</button>
          <button :disabled="group.rows.length<2||result.ocr&&!reviewed" @click="transfer">현재 표로 양식 채우기</button>
        </div>
        <div class="actions">
          <InspectionDraft v-if="isERP()&&!result.ocr&&/\.(pdf|xlsx)$/i.test(file.name)" :file="file" :edits="edits"/>
          <button :disabled="result.ocr&&!reviewed" @click="download('pdf')">PDF 저장</button>
          <button class="primary" :disabled="result.ocr&&!reviewed" @click="download('xlsx')">엑셀 저장</button>
        </div>
      </div>
      <p v-if="saved" role="status" class="tip">{{saved}}</p>
      <small>내보내기 {{chosen.length}}개 표 · 문자와 번호는 텍스트로 저장됩니다. 파일을 바꾸거나 나가면 수정 내용이 사라집니다.</small>
    </fieldset>
  </section>
</template>
<style scoped>
.convert{padding:22px;overflow-wrap:anywhere}
fieldset{border:0;min-width:0;margin:0;padding:0}
.drop{margin:22px 0 4px;text-align:center;background:#f5fafb;border:2px dashed #b1ced6;padding:50px 14px;border-radius:14px}
.types{font-size:20px;margin-bottom:24px;color:#136767}
.types b{display:inline-block;background:#fff;padding:9px 16px;border:1px solid #dbe6ed;border-radius:10px;font-size:16px}
.actions{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.drop .actions{justify-content:center;margin-top:23px}
.actions button,.mobile button{font-size:14px;min-height:36px;padding:6px 11px}
.head{margin:12px 0;padding:9px 14px;border-radius:6px;background:#f0f6f8}
.inspect{display:grid;gap:16px;grid-template-columns:minmax(0,1fr)}
.split{grid-template-columns:minmax(0,38fr) minmax(0,62fr)}
.convert .line .eyebrow{margin:0}
.convert .line:has(.eyebrow){align-items:center}
.convert .line .eyebrow+h2{margin:0}
.paper{max-height:clamp(300px,calc(100dvh - 410px),520px);overflow:auto;border:1px solid var(--line);border-radius:10px}
.review{min-width:0;display:flex;flex-direction:column;gap:10px}
.data{border:1px solid var(--line);border-radius:10px;max-height:325px;overflow:auto}
.data table{border-collapse:collapse;width:100%;min-width:0}
.data th,.data td{padding:0;border:1px solid #e0e9ef;vertical-align:top}
.data th{background:#f2f6f8;color:#4d6577;text-align:center;padding:10px 6px;width:34px}
.flagged{background:#fff7e9;padding:8px 12px;border-radius:8px;font-size:13px;color:#874716}
.flagged .actions{margin-top:5px;max-height:90px;overflow:auto}
.flagged button{font-size:13px;min-height:27px;padding:3px 6px}
.data .flag th{background:#ffe3b0;color:#743f11}
 .data textarea{width:100%;min-height:42px;min-width:92px;border:0;border-radius:0;font-size:14px;line-height:20px;padding:10px 8px;resize:vertical;display:block;field-sizing:content}
.data textarea:focus{outline-offset:-2px}
.data tr:first-child textarea{font-weight:650;color:#115b60;background:#e8f4f3}
.data td.failed textarea{color:#ab321f;background:#fff1eb;font-weight:700}
.data td.changed textarea{background:#fff3d8}
.related{color:#165857;background:#edf8f6;padding:8px 12px;border-radius:9px;font-size:14px;gap:12px}
.foot .actions button{font-size:14px}
.foot{border-top:1px solid var(--line);margin:11px 0 0;padding-top:11px}
.sheet-check{background:#f4f8fa;border-radius:9px;padding:12px;font-size:14px}
.actions label{display:flex;align-items:center;gap:6px;font-size:14px}
.actions input{width:17px;min-height:17px;margin:0}
@media(max-width:840px){.split{grid-template-columns:minmax(0,1fr)}.paper{max-height:290px}.convert{padding:14px}}
</style>