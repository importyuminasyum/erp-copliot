import { useEffect, useRef, useState } from 'react'
import { apiFetch, apiUrl } from './api'
import { printPage } from './printPage'
import type { WorkRef } from './workcase'

type Props = WorkRef & {
  index: number; kind: string; label: string; stepNumber: string; onBack: () => void
}

export default function WorkCaseOriginal({team,number,index,kind,label,stepNumber,onBack}: Props) {
  const [body,setBody] = useState('')
  const [error,setError] = useState('')
  const [zoom,setZoom] = useState(100)
  const [retry,setRetry] = useState(0)
  const panel = useRef<HTMLElement>(null)
  useEffect(()=>{
    const controller = new AbortController()
    const query = new URLSearchParams({team,number,index:String(index),kind,step_number:stepNumber})
    setBody('')
    setError('')
    panel.current?.focus({preventScroll:true})
    panel.current?.scrollIntoView({block:'nearest'})
    async function load() {
      const res = await apiFetch(apiUrl('/workcases/original?' + query), {
        cache:'no-store',signal:AbortSignal.any([controller.signal,AbortSignal.timeout(20000)]),
      })
      if (controller.signal.aborted) return
      if (res.status===403) return setError('현재 ERP 계정으로 원본을 열람할 수 없습니다.')
      if (res.status===404 || res.status===422) {
        return setError('문서나 연결 단계가 달라졌을 수 있습니다. 업무 흐름을 새로고침해 확인하세요.')
      }
      if (!res.ok) throw new Error()
      const data = await res.json()
      if (typeof data?.print !== 'string' || !data.print.trim()) throw new Error()
      if (!controller.signal.aborted) setBody(data.print)
    }
    load().catch(()=>{
      if (!controller.signal.aborted) setError('ERP 인쇄본을 불러오지 못했습니다. 잠시 후 다시 조회하세요.')
    })
    return ()=>controller.abort()
  },[team,number,index,kind,stepNumber,retry])

  return <section className="wc-original" aria-label="ERP 원본" ref={panel} tabIndex={-1}>
    <div className="wc-original-tools">
      <button onClick={onBack}>← 원본 닫기</button>
      {body && <div role="group" aria-label="인쇄본 배율">
        <button aria-label="축소" disabled={zoom<=50} onClick={()=>setZoom(zoom-25)}>−</button>
        <button aria-label="기본 배율" onClick={()=>setZoom(100)}>{zoom}%</button>
        <button aria-label="확대" disabled={zoom>=350} onClick={()=>setZoom(zoom+25)}>＋</button>
      </div>}
    </div>
    <h4>{label} · {stepNumber}</h4>
    <p>ERP 인쇄본에서 문서명과 번호, 승인 여부를 대조하세요.</p>
    {error ? <div role="alert"><p>{error}</p><button onClick={()=>setRetry(n=>n+1)}>다시 조회</button></div>
      : body ? <iframe title="ERP 원본 인쇄본" sandbox="" srcDoc={printPage(body,zoom)}/>
      : <p role="status">ERP에서 원본을 확인하고 있습니다.</p>}
  </section>
}
