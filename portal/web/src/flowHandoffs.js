import {inject,onMounted,onScopeDispose,provide,ref} from 'vue'
import {api,session} from './api'

const key=Symbol('flow handoffs')
export const useFlowHandoffs=()=>inject(key,null)
export const stages={
  pending:{label:'승인 대기',color:'#ffca72'},
  approved:{label:'접수 대기',color:'#93caff'},
  received:{label:'접수 완료',color:'#69e5c4'},
  rejected:{label:'반려',color:'#ff949b'},
  cancelled:{label:'취소',color:'#c2cddb'}
}

export function provideFlowHandoffs(dim){
  if(session.mode!=='showcase'||session.nist_only)return
  const items=ref(null),error=ref(''),pending=ref(false)
  let timer,sequence=0
  async function reload(){
    const token=++sequence
    pending.value=true
    try{
      const result=await api('handoffs/?flow=1')
      if(sequence!==token)return
      items.value=result.items
      error.value=''
    }catch(e){
      if(sequence===token){
        error.value=e.message
        items.value=[]
      }
    }finally{
      if(sequence===token)pending.value=false
    }
  }
  function submitted(row,measurement){
    const item=row.drawing_run?{...row,part:row.evidence.part,group:row.drawing_run,characteristic:'도면 미적용'}
      :{...row,part:measurement.part,group:measurement.group_number,
      characteristic:measurement.characteristic_name||measurement.characteristic_type}
    items.value=[item,...(items.value||[]).filter(r=>r.measurement!==row.measurement||r.drawing_run!==row.drawing_run||r.kind!==row.kind)]
    reload()
  }
  function sync(){
    if(!document.hidden&&!pending.value)reload()
  }
  onMounted(()=>{
    reload()
    timer=setInterval(sync,30000)
    document.addEventListener('visibilitychange',sync)
    window.addEventListener('focus',sync)
  })
  onScopeDispose(()=>{
    sequence++
    clearInterval(timer)
    document.removeEventListener('visibilitychange',sync)
    window.removeEventListener('focus',sync)
  })
  const flow={items,dim,error,pending,reload,submitted}
  provide(key,flow)
  return flow
}
