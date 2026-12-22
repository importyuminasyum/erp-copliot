<script setup>
import {ref,computed,onMounted,nextTick,watch} from 'vue'
import {api} from './api'
const {initial,sourceText}=defineProps({initial:File,sourceText:String})
const emit=defineEmits(['updated'])
const target=ref(initial),origin=ref(null),paste=ref(sourceText||''),method=ref(sourceText?'paste':'manual')
const schema=ref(null),selection=ref({}),mapping=ref({}),start=ref(2)
const busy=ref(false),error=ref(''),preview=ref(null),overwrite=ref(false),result=ref(),done=ref(false)
const rules=computed(()=>Object.fromEntries(Object.entries(mapping.value).filter(([,v])=>v.from)
  .map(([key,v])=>[key,{from:v.from,clean:v.clean,...(v.from==='manual'?{value:v.value}:{})}])))
function resetPreview(){preview.value=null;overwrite.value=done.value=false;error.value=''}
function reset(){schema.value=null;mapping.value={};selection.value={};resetPreview()}
watch([mapping,start],resetPreview,{deep:true,flush:'sync'})
async function process(action,change={}){
  if(busy.value||!target.value)return
  busy.value=true;error.value=''
  if(action!=='export')resetPreview()
  try{
    const body=new FormData()
    body.set('action',action)
    body.set('template',target.value)
    if(method.value==='file'&&origin.value)body.set('source',origin.value)
    const opts={...selection.value,...change}
    if(method.value==='paste')opts.paste=paste.value
    if(action!=='inspect'){opts.start=start.value;opts.mapping=rules.value}
    if(action==='export'){
      body.set('token',preview.value.token)
      body.set('overwrite',overwrite.value?'yes':'no')
    }
    body.set('options',JSON.stringify(opts))
    const data=await api('agent/sheets/','POST',body)
    if(action==='inspect'){
      schema.value=data
      const {target:t,source:s}=data
      selection.value={targetSheet:t.sheet,targetHeader:t.header,sourceSheet:s.sheet,sourceHeader:s.header}
      start.value=t.header+1
      mapping.value=Object.fromEntries(t.columns.map(c=>[c.id,{from:c.suggested,clean:'keep',value:''}]))
    }else if(action==='preview'){
      preview.value=data
      await nextTick()
      result.value?.scrollIntoView({block:'nearest'})
    }else{
      if(!(data instanceof Blob))throw Error('파일을 만들지 못했습니다.')
      const url=URL.createObjectURL(data)
      const a=document.createElement('a')
      a.href=url;a.download=target.value.name.replace(/\.xlsx$/i,'')+'_작성본.xlsx';a.click()
      setTimeout(()=>URL.revokeObjectURL(url),30000)
      done.value=true;emit('updated')
    }
  }catch(e){
    if(action==='inspect'&&schema.value)reset()
    error.value=e.message
  }finally{busy.value=false}
}
function pick(e,isTarget){
  const selected=e.target.files[0]
  if(!selected)return
  if(isTarget)target.value=selected
  else origin.value=selected
  reset()
}
onMounted(()=>{if(initial)process('inspect')})
</script>
<template>
  <fieldset :disabled="busy" class="sheet">
    <legend>엑셀 양식 채우기</legend>
    <p class="muted">표 형식의 XLSX · 선택한 시트 500행, 64열까지 · 원본을 유지하고 사본으로 저장합니다.</p>
    <div class="cols">
      <label>1. 채울 양식<input aria-label="채울 양식" type="file" accept=".xlsx" @change="pick($event,true)">
        <small v-if="target">{{target.name}}</small></label>
      <label>2. 가져올 내용
        <select aria-label="입력 방식" v-model="method" @change="reset">
          <option value="manual">항목별 직접 입력</option><option value="file">다른 엑셀에서 가져오기</option>
          <option value="paste">텍스트 또는 표 붙여넣기</option>
        </select>
      </label>
    </div>
    <label v-if="method==='file'">가져올 원본<input aria-label="가져올 원본" type="file" accept=".xlsx" @change="pick($event,false)"></label>
    <label v-if="method==='paste'">첫 줄에 항목명이 있는 표를 붙여넣거나 한 줄에 한 항목씩 입력하세요.
      <textarea aria-label="붙여넣을 내용" maxlength="160000" v-model="paste" placeholder="품번: JM-3&#10;수량: 12&#10;비고: 출하 전 확인" @input="reset"></textarea>
    </label>
    <button v-if="!schema" class="primary" :disabled="!target||(method==='file'&&!origin)||(method==='paste'&&!paste.trim())" @click="process('inspect')">항목 불러오기</button>
    <template v-else>
      <div v-for="key in (method==='file'?['target','source']:['target'])" :key="key" class="options">
        <label>{{key==='target'?'양식':'원본'}} 시트<select :value="schema[key].sheet" @change="process('inspect',{[key+'Sheet']:$event.target.value,[key+'Header']:null})">
          <option v-for="s in schema[key].sheets" :key="s">{{s}}</option></select></label>
        <label>{{key==='target'?'양식':'원본'}} 항목명 행<input type="number" min="1" max="500" :value="schema[key].header" @change="process('inspect',{[key+'Header']:Number($event.target.value)})"></label>
        <label v-if="key==='target'">입력 시작 행<input type="number" v-model.number="start" :min="schema.target.header+1" max="500"></label>
      </div>
      <small>시트나 항목명 행을 바꾸면 연결을 다시 제안합니다. 직접 입력한 값은 입력할 {{schema.rows||1}}개 행에 공통으로 적용됩니다.</small>
      <h2>3. 항목 연결 확인</h2>
      <div v-for="col in schema.target.columns" :key="col.id" class="mapping">
        <b>{{col.id}} · {{col.name}}</b>
        <select :aria-label="col.id+'열 연결'" v-model="mapping[col.id].from">
          <option value="">그대로 두기</option><option value="manual">직접 입력</option>
          <option v-for="v in schema.source.columns" :key="v.id" :value="v.id">{{v.id}} · {{v.name}}{{v.id===col.suggested?' (추천)':''}}</option>
        </select>
        <input v-if="mapping[col.id].from==='manual'" v-model="mapping[col.id].value" maxlength="4000" placeholder="입력할 값" :aria-label="col.id+'열 입력값'">
        <select v-if="mapping[col.id].from" :aria-label="col.id+'열 전처리'" v-model="mapping[col.id].clean">
          <option value="keep">원문 유지</option><option value="trim">양끝 공백 제거</option><option value="squash">연속 공백 정리</option>
          <option value="upper">대문자</option><option value="lower">소문자</option>
        </select>
      </div>
      <p v-if="!schema.target.columns" class="hint">항목명이 있는 행을 선택하세요.</p>
      <button :disabled="!Object.keys(rules).length" @click="process('preview')">변경 내용 미리보기</button>
    </template>
    <div ref="result" v-if="preview" class="preview">
      <h2>4. {{preview.changes.length}}개 셀 변경 예정</h2>
      <small>빈 값·동일 값 {{preview.skipped}}개, 수식·링크·병합 셀 {{preview.protected}}개 제외</small>
      <div class="scroll"><table><thead><tr><th>셀</th><th>항목</th><th>출처</th><th>기존 값</th><th>입력할 값</th></tr></thead>
        <tbody><tr v-for="c in preview.changes" :key="c.cell"><td>{{c.cell}}</td><td>{{c.field}}</td><td>{{c.origin}}</td>
          <td :class="{warn:c.before}">{{c.before||'비어 있음'}}</td><td>{{c.after}}</td></tr></tbody></table></div>
      <label v-if="preview.conflicts" class="confirm"><input type="checkbox" v-model="overwrite">기존 값 {{preview.conflicts}}개를 사본에서 바꾸는 것을 확인했습니다.</label>
      <button class="primary" :disabled="!!preview.conflicts&&!overwrite" @click="process('export')">작성본 다운로드</button>
      <p v-if="done" role="status">다운로드를 요청했습니다. ERP에는 반영되지 않습니다.</p>
    </div>
    <p role="status" v-if="busy">양식을 확인하는 중입니다…</p>
    <p role="alert" v-if="error">{{error}}</p>
  </fieldset>
</template>
<style scoped>
.sheet{border:0;padding:0;min-width:0;margin:8px 0;container-type:inline-size}
legend{padding:0;font-weight:700;font-size:20px}
.sheet>*,.preview>*{margin-bottom:12px}
.sheet select,.sheet input{padding:7px;font-size:14px;width:100%}
.mapping,.options,.confirm{display:flex;gap:9px;align-items:center;flex-wrap:wrap}
.mapping{border-top:1px solid var(--line);padding-top:10px}
.mapping>*{flex:1 1 120px;min-width:0}
.options label{flex:1 1 100px;min-width:0}
.confirm{justify-content:start;color:#923619}
.confirm input{width:18px}
.scroll{max-height:270px}
.preview td{white-space:pre-wrap;max-width:220px;overflow-wrap:anywhere}
@container (max-width:530px){.sheet .cols{grid-template-columns:1fr}.mapping b{flex-basis:100%}}
</style>
