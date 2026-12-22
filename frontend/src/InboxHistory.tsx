import { useEffect, useRef, useState } from 'react'
import { apiFetch, apiUrl, fmtTime } from './api'
import { caseLink, caseTeam, type WorkRef } from './workcase'
import Icon from './Icon'
import './inbox-history.css'

type Entry = WorkRef & {
  title: string; todo_id: string; confirmed_at: string; method: 'completed' | 'rechecked'
}
type History = {
  items: Entry[]; days: number; limit: number; limited: boolean; more: boolean; error: boolean
}

function valid(data: History) {
  return data?.days === 30 && data.limit === 10 && Array.isArray(data.items) && data.items.length <= data.limit
    && [data.more,data.limited,data.error].every(v => typeof v === 'boolean')
    && data.items.every(row => caseTeam(row?.team) && [row.title,row.number,row.todo_id,row.confirmed_at].every(
      v => typeof v === 'string' && v.trim()) && Number.isFinite(Date.parse(row.confirmed_at))
      && (row.method === 'completed' || row.method === 'rechecked'))
}

export default function InboxHistory() {
  const dialog = useRef<HTMLDialogElement>(null)
  const request = useRef<AbortController | null>(null)
  const [data,setData] = useState<History>()
  const [error,setError] = useState('')
  useEffect(() => () => request.current?.abort(), [])

  async function load() {
    request.current?.abort()
    const controller = new AbortController()
    request.current = controller
    setError('')
    setData(undefined)
    try {
      const response = await apiFetch(apiUrl('/home/assignments/history'), {
        cache:'no-store', signal:AbortSignal.any([controller.signal,AbortSignal.timeout(20000)]),
      })
      if (response.status === 403) {
        if (!controller.signal.aborted) setError('현재 계정으로 완료 내역을 조회할 수 없습니다.')
        return
      }
      if (!response.ok) throw new Error()
      const current = await response.json()
      if (!valid(current)) throw new Error()
      if (!controller.signal.aborted) setData(current)
    } catch {
      if (!controller.signal.aborted) setError('완료 내역을 불러오지 못했습니다. 잠시 후 다시 조회하세요.')
    }
  }

  return <>
    <button className="inbox-history-open" aria-haspopup="dialog" onClick={()=>{
      dialog.current?.showModal()
      void load()
    }}><Icon name="audit" size={16}/>내 완료 내역</button>
    <dialog className="inbox-history" ref={dialog} aria-labelledby="history-heading" onClose={()=>{
      request.current?.abort()
      setData(undefined)
      setError('')
    }}>
      <div className="history-heading">
        <h2 id="history-heading">내 완료 내역</h2>
        <button onClick={()=>dialog.current?.close()}>닫기</button>
      </div>
      <p>최근 30일 동안 내가 완료를 요청한 배정 중 ERP에서 현재도 완료가 확인되는 내역을 최대 10건 표시합니다.</p>
      <p className="history-note">확인 시각은 코파일럿이 ERP에서 완료 상태를 확인한 시점입니다.</p>
      {!data && !error && <p role="status">ERP에서 배정 상태와 문서 열람 권한을 확인하고 있습니다.</p>}
      {error && <p className="history-problem" role="alert">{error}</p>}
      {data?.error && <p className="history-problem" role="alert">일부 조회에 실패해 확인된 내역만 표시합니다.</p>}
      {data?.limited && <p className="history-note">조회 제한 · 권한이나 현재 상태, 처리 근거를 확인할 수 없는 배정은 제외했습니다.</p>}
      {data?.more && <p className="history-note">조회 한도에 도달해 일부 기록이 표시되지 않을 수 있습니다.</p>}
      {data && data.items.length === 0 && !data.error && !data.limited && !data.more &&
        <p role="status">최근 30일 동안 확인된 완료 내역이 없습니다.</p>}
      {!!data?.items.length && <ol aria-label="완료가 확인된 배정">
        {data.items.map(item=><li key={item.todo_id}>
          <div>
            <small>{item.team} · {item.title}</small>
            <strong>{item.number}</strong>
            <small>배정 번호 {item.todo_id}</small>
          </div>
          <div>
            <b>{item.method === 'completed' ? '완료 요청 후 확인' : '다시 조회해 완료 확인'}</b>
            <small>확인 시각 <time dateTime={item.confirmed_at}>{fmtTime(item.confirmed_at)}</time></small>
          </div>
          <a href={caseLink(item.team,item.number)} aria-label={item.number+' 흐름도'}
            onClick={()=>dialog.current?.close()}><Icon name="flow" size={16}/>흐름도</a>
        </li>)}
      </ol>}
      {(data || error) && <button className="history-reload" onClick={load}>
        <Icon name="refresh" size={15}/>다시 조회
      </button>}
    </dialog>
  </>
}
