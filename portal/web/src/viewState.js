import {ref,watch} from 'vue'
import {useRouter} from 'vue-router'

// Only view controls belong to this history entry. Always fetch ERP data again.
export function useViewState(key,initial,enabled=true){
  const router=useRouter()
  const history=router.options.history
  const entry=history.state.position
  const field='copilot_'+key
  const value=ref(enabled?history.state[field]??initial:initial)
  if(enabled)watch(value,current=>{
    if(entry===history.state.position)history.replace(history.location,{[field]:current})
  },{flush:'sync'})
  return value
}
