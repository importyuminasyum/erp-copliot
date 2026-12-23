<script setup>
import {ref,computed} from 'vue'
import {api} from './api'
const props=defineProps({file:File,edits:Number,take:Object})
const emit=defineEmits(['requested'])
const panel=ref(null), data=ref(), stage=ref(0), error=ref(''), busy=ref(false)
const reviewed=ref(false), receipt=ref(''), size=ref(''), result=ref()
const report=computed(()=>data.value?.report)
const steps=computed(()=>['자료 변환','ERP 대조','승인 검토',data.value?.demo?'초안 확인':'승인 대기'])
async function prepare(send=false){
  if(busy.value)return
  if(!send){
    reviewed.value=false;data.value=result.value=null;stage.value=0;receipt.value=props.take?.receipt||'';size.value=props.take?1:''
    panel.value.showModal()
  }
  busy.value=true;error.value=''
  try{
    const body=new FormData()
    body.set('file',props.file)
    body.set('action',send?'request':'preview')
    if(send){
      body.set('confirmed',reviewed.value?'1':'0')
      body.set('receipt',receipt.value);body.set('size',size.value)
    }
    const response=await api('inspection-drafts/prepare/','POST',body)
    if(send){
      result.value=response;stage.value=3
      if(props.take){panel.value.close();emit('requested')}
    }
    else{data.value=response;stage.value=1}
  }catch(e){error.value=e.message}
  finally{busy.value=false}
}
</script>
<template>
  <button type="button" class="trigger" @click="prepare()" title="RD-80 성적서 원본 기준">ERP 등록 검토</button>
  <dialog ref="panel" class="inspection" aria-labelledby="inspection-title" @cancel="busy&&$event.preventDefault()">
    <header>
      <div><small>ERPNext　/　품질검사</small><h2 id="inspection-title">입고 검사 초안</h2></div>
      <button :disabled="busy" @click="panel.close()">닫기</button>
    </header>
    <ol><li v-for="(s,i) in steps" :key="s" :class="{here:i===stage,past:i<stage}">
      <b>{{i<stage?'✓':i+1}}</b>{{s}}</li></ol>
    <p v-if="busy" role="status">{{report?'요청을 확인하고 있습니다…':'성적서 원본과 ERP 품번·LOT를 대조하고 있습니다…'}}</p>
    <p v-if="error" role="alert">{{error}}</p>
    <template v-if="report">
      <div v-if="data.demo" class="notice">시연 · ERP 읽기 전용　|　승인과 초안 저장을 연습하며 실제 전표는 생성되지 않습니다.</div>
      <div v-else-if="!data.writable" class="notice">읽기 전용 · 품질 담당자에게 등록을 요청하세요.</div>
      <div v-if="stage===3" role="status" class="final">
        <strong>{{data.demo?'모의 승인 완료 · 초안 미리보기':'요청 #'+result.id+' · 승인 대기'}}</strong>
        <span>{{data.demo?'ERP 미반영 · ERP에 원본을 첨부하지 않았습니다.':'다른 품질 승인자가 동일한 원본으로 검토합니다.'}}</span>
      </div>
      <div class="summary">
        <div><small>성적서 번호</small><b>{{report.document}}</b></div>
        <div><small>검사일</small><b>{{report.day}}</b></div>
        <div><small>품번 · 일치</small><b>{{report.item}}</b></div>
        <div><small>LOT · 일치</small><b>{{report.lot}}</b></div>
      </div>
      <div class="sheet">
        <table><thead><tr><th>검사 항목</th><th>기준</th><th>측정값</th><th>판정</th><th>ERP 입력 위치</th></tr></thead>
          <tbody><tr v-for="(c,i) in report.checks" :key="c.name"><th>{{c.name}}</th><td>{{c.standard}}</td>
            <td><b>{{c.measured}}</b> {{c.unit==='-'?'':c.unit}}</td>
            <td><span :class="['tag',{failed:c.verdict==='불합격'}]">{{c.verdict}}</span></td>
            <td>{{i?'비고':'검사 측정값'}}</td></tr></tbody>
        </table>
      </div>
      <div class="source">{{file.name}} · {{data.demo?'비공개 첨부 예시':'승인 시 비공개 첨부'}}</div>
      <p v-if="edits" role="alert">화면에서 수정한 {{edits}}개 셀은 제외됩니다. 변경하려면 저장한 사본을 다시 여세요.</p>
      <template v-if="stage===1&&(data.writable||data.demo)">
        <div v-if="data.writable" class="inputs">
          <label>입고 초안 번호<input :readonly="!!take" v-model.trim="receipt" maxlength="140" placeholder="Purchase Receipt"></label>
          <label>검사 표본 수<input :readonly="!!take" v-model="size" type="number" step="1" min="1" max="999999" placeholder="실제 검사한 수량"></label>
        </div>
        <label class="confirm"><input type="checkbox" v-model="reviewed">원본의 품번, LOT, 측정값과 단위를 확인했습니다.</label>
      </template>
      <div v-if="stage===2" class="review-note">
        <b>검사 결과 {{report.verdict}} · 초안만 검토합니다.</b>
        <div v-if="data.demo">입고 전표와 표본 수 확인은 실제 등록 시 필요합니다. LOT 사용 중지나 재고 변경은 없습니다.</div>
        <div v-else>{{receipt}} · 표본 {{size}}개 · 승인 후 ERP에 초안과 원본이 저장됩니다. 최종 제출은 별도입니다.</div>
      </div>
      <footer>
        <template v-if="stage===1&&(data.writable||data.demo)">
          <button :disabled="busy" @click="panel.close()">원본 다시 보기</button>
          <button class="primary" @click="stage=2" :disabled="!reviewed||busy||data.writable&&(!receipt||!Number.isInteger(size)||size<1||size>999999)">승인 내용 확인</button>
        </template>
        <template v-if="stage===2">
          <button :disabled="busy" @click="stage=1;error=''">이전</button>
          <button v-if="data.demo" class="primary" @click="stage=3">모의 승인 후 초안 보기</button>
          <button v-else-if="data.writable" class="primary" :disabled="busy" @click="prepare(true)">품질 승인 요청</button>
        </template>
        <template v-if="stage===3">
          <RouterLink v-if="result" to="/changes">요청·승인 보기</RouterLink>
          <RouterLink :to="{path:'/flow',query:{lot:report.lot,view:'2d'}}" class="next">기존 LOT 흐름 보기 →</RouterLink>
        </template>
      </footer>
    </template>
  </dialog>
</template>
<style scoped>
.trigger{border:1px solid #245dae;color:#174d94;background:#f2f7ff;font-weight:700}
.inspection{box-sizing:border-box;max-width:95vw;width:790px;padding:26px 30px;border:0;border-radius:16px;color:#192e46;box-shadow:0 24px 80px #10243c38;max-height:94dvh;font-size:15px;margin:auto}
.inspection::backdrop{background:#12294178}
header,footer,.confirm,.inputs,.final{display:flex;align-items:center;gap:12px}
header,.final{justify-content:space-between}
h2{margin:4px 0 0;font-size:23px}
small,.source{font-size:14px;color:#4b6279}
ol,.summary{display:grid;grid-template-columns:repeat(4,1fr);padding:0;margin:18px 0;gap:6px}
li{display:flex;align-items:center;justify-content:center;gap:8px;background:#f1f4f7;color:#536780;padding:10px 2px;font-size:14px}
li b{font-size:13px}
.here{background:#154f95;color:white;font-weight:700}
.past,.final{background:#e7f6f0;color:#086044}
.notice,.source,.review-note,.final{padding:10px 14px;border-radius:7px;font-size:14px}
.notice{background:#fff4de;color:#764510}
.final{margin-top:8px;flex-wrap:wrap}
.summary div{display:grid;gap:5px}
.summary b{font-size:17px;overflow-wrap:anywhere}
.sheet{overflow:auto}
table{border-collapse:collapse;width:100%;min-width:550px}
.inspection :is(th,td){font-size:14px;padding:11px 9px;white-space:nowrap;text-align:left;border-bottom:1px solid #e2e9f0;font-variant-numeric:tabular-nums}
thead{background:#f4f6fa}
.tag{padding:3px 9px;background:#dcf5ec;color:#095539;border-radius:5px;font-weight:700}
.failed{background:#ffe5e1;color:#a3291d}
.source,.review-note{margin-top:12px;background:#f4f7fb}
.confirm,.inputs{margin-top:16px;font-size:14px}
.confirm input{width:18px;height:18px;min-height:18px;margin:0}
footer{justify-content:flex-end;margin-top:16px}
.next{background:#144f92;color:white;padding:10px 16px;border-radius:8px}
@media(max-width:650px){.inspection{padding:16px}.summary,ol{grid-template-columns:1fr 1fr}.inputs,.final{display:grid}}
</style>
