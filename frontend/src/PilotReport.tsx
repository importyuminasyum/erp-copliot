import { useEffect, useRef, useState } from 'react'
import { pilotReport, SHOWCASE, type PilotDays, type PilotFigures } from './api'
import './pilot-report.css'

const labels = {
  changes: {
    created: '요청 생성', approved: '승인', rejected: '거절', blocked: '결재 차단', review_requested: '영향 변경 재검토',
    applied: 'ERP 반영', partial: '부분 반영', unverified: '반영 확인 필요', failed: '반영 실패',
  },
  recovery: {
    requested: '재확인 요청', held: '재확인 보류', applied: '반영 확인',
    partial: '부분 반영', unverified: '확인 필요', failed: '실패',
  },
  assignments: {
    requested: '완료 요청', completed: '완료 확인', unverified: '결과 미확인',
    open: '미완료 확인', denied: '권한 거절', changed: '배정 변경', blocked: '처리 전 차단',
    rechecked_closed: '재조회 시 완료', rechecked_open: '재조회 시 미완료', recheck_failed: '재조회 실패',
  },
}
const groups = { changes: '변경 요청과 최초 반영', recovery: 'ERP 반영 재확인', assignments: '개인 배정 처리' }
const kinds = Object.keys(groups) as (keyof typeof groups)[]
const caution = new Set(['held','partial','unverified','failed','denied','changed','blocked','open','rechecked_open','recheck_failed'])
const context = SHOWCASE ? '시연용 가상 회사' : '사내 운영'
const kst = (iso: string) => new Date(Date.parse(iso) + 9 * 3600000).toISOString().slice(0,19).replace('T',' ')
const amount = (value: number) => value.toLocaleString('ko-KR')

function rows(data: PilotFigures, kind: keyof typeof groups) {
  const counts: Record<string,number> = data[kind]
  return Object.entries(labels[kind]).map(([key,label])=>({key,label,value:counts[key]}))
}

function validate(data: PilotFigures, days: PilotDays) {
  const parts = [data.originals, ...kinds.flatMap(k=>rows(data,k).map(r=>r.value))]
  if (data.days !== days || !Number.isFinite(Date.parse(data.since)) || !Number.isFinite(Date.parse(data.until))
      || Math.abs(Date.parse(data.until)-Date.parse(data.since)-days*86400000) > 1
      || !parts.every(v=>Number.isSafeInteger(v) && v >= 0)
      || data.events !== parts.reduce((total,n)=>total+n,0)) throw Error()
  return data
}

function download(data: PilotFigures) {
  // 내보내는 열은 고정된 분류, 정규화한 시각, 검증된 숫자만 허용한다.
  const header = ['환경','기간(일)','시작 포함(KST)','종료 제외(KST)','구분','감사 이벤트','횟수']
  const fixed = [context,data.days,kst(data.since),kst(data.until)]
  const csv = [
    header, [...fixed,'원본','원본 등록',data.originals],
    ...kinds.flatMap(kind=>rows(data,kind).map(r=>[...fixed,groups[kind],r.label,r.value])),
  ].map(row=>row.join(',')).join('\r\n')
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob(['\uFEFF',csv],{type:'text/csv;charset=utf-8'}))
  link.download = 'ERP-Copilot-'+context.replace(/ /g,'')+'-'+kst(data.until).slice(0,10)+'-'+data.days+'일.csv'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),1000)
}

function Figures({data}:{data:PilotFigures}) {
  const summary = [
    ['원본 등록',data.originals], ['변경 요청 생성',data.changes.created],
    ['최초 ERP 반영',data.changes.applied], ['배정 완료 확인',data.assignments.completed],
  ] as const
  return <>
    <div className="pilot-period">
      <span>{kst(data.since)}부터 {kst(data.until)} 직전까지 <span className="pilot-zone">· 한국 시각</span></span>
      <button disabled={!data.events} onClick={()=>download(data)}>집계 CSV 저장</button>
    </div>
    {!data.events ? <p role="status">이 기간에 집계할 감사 기록이 없습니다. 조회 기간을 바꿔 보세요.</p> : <>
      <div className="pilot-summary">{summary.map(([label,value])=>
        <div key={label}><span>{label}</span><b>{amount(value)}<small>회</small></b></div>)}</div>
      <div className="pilot-columns">{kinds.map(kind=><section key={kind}>
        <h3>{groups[kind]}</h3>
        <dl>{rows(data,kind).map(({key,label,value})=>
          <div key={key} className={value && caution.has(key) ? 'attention' : ''}>
            <dt>{label}</dt><dd>{amount(value)}회</dd>
          </div>)}</dl>
      </section>)}</div>
      <p className="pilot-notes">선택한 기간의 감사 이벤트 {amount(data.events)}회를 집계했습니다. 같은 업무에서 요청과 결과가 각각 기록될 수 있습니다. 재확인 기록은 최초 처리와 구분합니다. 현재 미해결 건은 변경 요청에서 확인하세요.</p>
    </>}
    <p className="pilot-disclosure">전체 기간 기록에 적용하며 목록의 검색 조건과 최근 200건 제한은 적용하지 않습니다. 저장 파일은 집계와 기간만 포함합니다.</p>
  </>
}

export default function PilotReport() {
  const modal = useRef<HTMLDialogElement>(null)
  const [open, setOpen] = useState(false)
  const [days, setDays] = useState<PilotDays>(7)
  const [retry, setRetry] = useState(0)
  const [data, setData] = useState<PilotFigures>()
  const [failed, setFailed] = useState(false)
  const reset = () => { setData(undefined); setFailed(false) }

  useEffect(()=>{
    if (!open) return
    const ctrl = new AbortController()
    const timer = setTimeout(()=>{ctrl.abort(); setFailed(true)},15000)
    pilotReport(days,ctrl.signal).then(r=>validate(r,days))
      .then(r=>{if(!ctrl.signal.aborted) setData(r)})
      .catch(()=>{if(!ctrl.signal.aborted) setFailed(true)})
      .finally(()=>clearTimeout(timer))
    return ()=>{ctrl.abort(); clearTimeout(timer)}
  },[open,days,retry])

  return <>
    <button onClick={()=>{reset();setOpen(true);modal.current?.showModal()}} aria-haspopup="dialog">운영 보고서</button>
    <dialog ref={modal} className="pilot-report" aria-labelledby="pilot-title" onClose={()=>{setOpen(false);reset()}}>
      <div className="pilot-header">
        <div><small>ERP Copilot · {context}</small><h2 id="pilot-title">운영 보고서</h2></div>
        <div role="group" aria-label="감사 기록 집계 기간">
          {([7,30] as const).map(n=><button key={n} aria-pressed={days===n}
            onClick={()=>{if (n!==days) {reset();setDays(n)}}}>최근 {n}일</button>)}
        </div>
        <button onClick={()=>modal.current?.close()}>닫기</button>
      </div>
      {open && (failed ? <div className="pilot-failed">
        <p role="alert">집계를 확인하지 못했습니다. 감사 권한과 서버 연결을 확인하세요.</p>
        <button onClick={()=>{reset();setRetry(v=>v+1)}}>다시 조회</button></div>
        : data ? <Figures data={data}/> : <p role="status">감사 기록을 집계하고 있습니다…</p>)}
    </dialog>
  </>
}
