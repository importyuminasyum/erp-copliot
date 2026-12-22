<script setup>
import {nextTick, onBeforeUnmount, ref, watch} from 'vue'
import {api} from './api'
const {url,localFile}=defineProps({url:String,localFile:File})
const html=ref(''), photo=ref(''),page=ref(1),total=ref(0),canvas=ref(),message=ref('')
let seq=0, pdf, task, drawing
function clear(){
  if(photo.value) URL.revokeObjectURL(photo.value)
  drawing?.cancel()
  task?.destroy()
  task=drawing=pdf=null
  photo.value=html.value=''
  total.value=0;page.value=1
}
onBeforeUnmount(()=>{seq++;clear()})
async function render(n,token=seq){
  page.value=n
  const sheet=await pdf.getPage(n)
  await nextTick()
  if(seq!==token||page.value!==n)return
  drawing?.cancel()
  const viewport=sheet.getViewport({scale:Math.min(3,2200/Math.max(...sheet.view.slice(2)))})
  canvas.value.width=viewport.width
  canvas.value.height=viewport.height
  drawing=sheet.render({canvas:canvas.value,viewport})
  try {await drawing.promise} catch(e){if(e.name!=='RenderingCancelledException')message.value='페이지를 표시할 수 없습니다.'}
}
watch(()=>localFile||url,async value=>{
  const token=++seq
  clear();message.value='원본을 불러오는 중입니다…'
  try{
    const body=value instanceof File?value:await api(value)
    if(token!==seq)return
    if(body.print)html.value=body.print
    else if(body.type==='application/pdf'||/\.pdf$/i.test(body.name||'')){
      const lib=await import('pdfjs-dist')
      const worker=await import('pdfjs-dist/build/pdf.worker.min.mjs?url')
      lib.GlobalWorkerOptions.workerSrc=worker.default
      const data=await body.arrayBuffer()
      if(token!==seq)return
      task=lib.getDocument({data,isEvalSupported:false})
      const loaded=await task.promise
      if(token!==seq)return
      pdf=loaded;total.value=pdf.numPages
      await render(1,token)
    }else if(body.type==='image/png'||body.type==='image/jpeg')photo.value=URL.createObjectURL(body)
    else throw Error('표시 가능한 원본이 없습니다.')
    if(token===seq)message.value=''
  } catch(e){if(token===seq)message.value=e.message}
},{immediate:true})
</script>
<template>
  <p v-if="message" role="status">{{message}}</p>
  <div v-if="html" class="printed" v-html="html"></div>
  <img v-if="photo" :src="photo" alt="ERP 첨부 원본" style="width:100%">
  <div v-if="total" class="pager"><button :disabled="page<=1" @click="render(page-1)">이전</button>
    {{page}} / {{total}}<button :disabled="page>=total" @click="render(page+1)">다음</button>
  </div>
  <canvas v-if="total" ref="canvas" style="width:100%" aria-label="ERP 원본 PDF"/>
</template>
