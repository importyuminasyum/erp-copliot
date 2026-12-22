<script setup>
import {ref} from 'vue'
import {api,isERP} from './api'
const emit=defineEmits(['updated'])
const result=ref(null),busy=ref(false),error=ref(''),file=ref(null),reviewed=ref(null)
const sources=ref([]),pages=ref([]),kind=ref(''),confirmed=ref(false),number=ref('')
function reset(){confirmed.value=false;reviewed.value=null;error.value=''}
async function send(){
  reset();busy.value=true;result.value=null
  try{
    const data=new FormData();data.set('file',file.value)
    const read=await api('agent/scan/','POST',data)
    pages.value=read.pages.map(p=>p.embedded||p.lines.map(l=>l.text).join('\n'))
    sources.value=read.pages.map(p=>p.embedded?'PDF 내장 문자':'OCR')
    kind.value=read.kind||'';number.value='';result.value=read
    emit('updated')
  }catch(e){error.value=e.message}finally{busy.value=false}
}
async function inspect(){
  error.value='';busy.value=true
  try{
    reviewed.value=await api('agent/scan/review/','POST',{kind:kind.value,pages:pages.value,number:number.value,confirmed:confirmed.value})
    emit('updated')
  }catch(e){error.value=e.message}finally{busy.value=false}
}
</script>
<template>
  <p class="muted">Apple Vision · PNG, JPG, PDF 5쪽 이내 · 최대 8MB</p>
  <form class="stack" @submit.prevent="send">
    <input aria-label="스캔 파일" type="file" accept=".jpg,.jpeg,.png,.pdf" required :disabled="busy" @change="file=$event.target.files[0];result=null;reset()">
    <button class="primary" :disabled="busy||!file">문자 인식</button>
  </form>
  <p v-if="busy" role="status">문서를 처리하고 있습니다…</p>
  <form v-if="result" class="stack" @submit.prevent="inspect">
    <label>문서 유형<select v-model="kind" @change="reset" required :disabled="busy">
      <option value="">선택하세요</option><option value="inspection">품질 성적서</option>
      <option v-if="isERP()" value="order">발주서</option><option v-if="isERP()" value="receipt">거래명세서</option>
    </select></label>
    <input v-if="kind!=='inspection'" v-model.trim="number" placeholder="대조할 ERP 번호 (선택)" maxlength="140" :disabled="busy" @input="reset">
    <div v-for="(p,i) in result.pages" :key="i">
      <img :src="'data:image/jpeg;base64,'+p.preview" style="width:100%" :alt="(i+1)+'쪽 미리보기'">
      <div v-if="p.embedded" class="tabs">
        <button type="button" :disabled="busy" v-for="s in ['PDF 내장 문자','OCR']" :class="{primary:sources[i]===s}" :key="s"
          @click="reset();sources[i]=s;pages[i]=s==='OCR'?p.lines.map(l=>l.text).join('\n'):p.embedded">{{s}} 다시 불러오기</button>
      </div>
      <p>{{sources[i]}} · 이미지와 다른 글자를 직접 수정하세요.</p>
      <p v-for="(line,j) in p.lines" :key="j"><small v-if="sources[i]==='OCR'&&line.alternatives?.length">{{j+1}}행 번호 후보 · {{line.alternatives.join(', ')}}</small></p>
      <p class="hint" v-if="sources[i]==='OCR'&&p.lines.some(l=>l.uncertain)">재확인할 행 · {{p.lines.flatMap((l,j)=>l.uncertain?[j+1]:[]).join(', ')}}</p>
      <label>{{i+1}}쪽 판독 내용<textarea :disabled="busy" style="min-height:240px" v-model="pages[i]" @input="reset"></textarea></label>
    </div>
    <label class="line"><input type="checkbox" v-model="confirmed" :disabled="busy">모든 쪽의 문서 번호, 수치, 단위를 원본과 대조했습니다.</label>
    <button :disabled="busy||!confirmed||!kind" class="primary">확인한 내용 검사</button>
  </form>
  <p v-if="error" role="alert">{{error}}</p>
  <div v-if="reviewed" class="task scan-result">
    <p>스캔 검토 결과 · 변경 요청에 사용되지 않습니다.</p>
    <template v-if="reviewed.report">
      <b>{{reviewed.report.doc_no}} · {{reviewed.report.item_code}} · {{reviewed.report.lot_no}}</b>
      <p v-for="(c,i) in reviewed.checks" :key="i">{{c.name}} · {{c.measured}} {{c.unit}} · {{!c.grounded?'확인 필요':c.pass?'합격':'불합격'}}</p>
      <p class="hint" v-if="reviewed.missing.length||reviewed.warnings.length">{{[...reviewed.missing,...reviewed.warnings].join(' · ')}}</p>
    </template>
    <template v-else><b>{{reviewed.comparison.number}} · {{reviewed.comparison.status}}</b>
      <p v-for="(c,i) in reviewed.comparison.checks" :key="i">{{c.field}} · {{c.source}} / {{c.erp}} · {{c.status}}</p></template>
  </div>
</template>
