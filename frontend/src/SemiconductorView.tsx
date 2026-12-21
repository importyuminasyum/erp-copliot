import { useEffect, useRef, useState } from 'react'
import Icon from './Icon'
import EngineeringAssistant from './EngineeringAssistant'
import { time, qty } from './engineeringAnswers'
import SemiconductorSpace from './SemiconductorSpace'
import demo from './mock/semiconductor.json'
import secom from './mock/secom.json'
import './semiconductor.css'

type Product = typeof demo.products[number]
type Lot = Product['lots'][number]
type Change = Product['changes'][number]
export type Track = { product:Product; lot:Lot; change:Change }
const stages = ['영업 · 변경 요청','설계 · ECN 승인','배포 메일 발송','생산 · 적용 확인','출하 · 고객']
const statuses = ['미적용','확인 필요','적용']
const tone = (value:string) => value==='미적용' ? 'bad' : value==='적용' ? 'ok' : 'check'
const tracks:Track[] = demo.products.flatMap(product => product.lots.map(lot => ({
  product,lot,change:product.changes.find(c=>c.ecn===lot.expected)!,
})))

function PublicSources() {
  const all = secom.months.reduce((n,m)=>n+m.pass+m.fail,0)
  const fails = secom.months.reduce((n,m)=>n+m.fail,0)
  return <section className="sc-public" aria-label="공개 자료">
    <p>공개 자료는 반도체 공정과 변경 통지 사례를 설명하는 참고 자료입니다. 시연 속 회사·품번·LOT 및 ECN과는 연결되지 않습니다.</p>
    <div>
      <article>
        <h3>반도체 생산 검사 · UCI SECOM</h3>
        <p>검사 {all.toLocaleString('ko-KR')}건 중 불합격 {fails}건 · {(100*fails/all).toFixed(2)}%</p>
        <table>
          <thead><tr><th>검사 월</th><th>합격</th><th>불합격</th><th>불합격률</th></tr></thead>
          <tbody>{secom.months.map(m=><tr key={m.month}>
            <td>{m.month}</td><td>{m.pass}</td><td>{m.fail}</td>
            <td>{(100*m.fail/(m.pass+m.fail)).toFixed(2)}%</td>
          </tr>)}</tbody>
        </table>
        <p>공개된 검사 시각과 판정값을 월별로 집계했습니다. ECN 미적용률이나 변경에 따른 불량률을 의미하지 않습니다.</p>
        <small>{secom.source}</small>
        <a href={secom.doi} target="_blank" rel="noreferrer">SECOM 원자료 ↗</a>
        <a href={secom.license} target="_blank" rel="noreferrer">CC BY 4.0 ↗</a>
      </article>
      <article>
        <h3>생산처 변경 통지 · Texas Instruments</h3>
        <p>PCN 20200109000.1 · 2020년 1월 16일</p>
        <dl><dt>변경 유형</dt><dd>웨이퍼 생산처 추가</dd>
          <dt>기존 생산처</dt><dd>TSMC-F14</dd>
          <dt>추가 생산처</dt><dd>DMOS6</dd>
          <dt>최초 출하 예정일</dt><dd>2020년 4월 16일</dd></dl>
        <p>고객에게 제품 변경 내용을 알린 공개 사례입니다. 이 주제를 참고해 전원관리 IC의 가상 변경 요청을 구성했습니다. 사내 결재·메일 발송 이력은 가상입니다.</p>
        <a href="https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/14/PCN20200109000.pdf#page=3" target="_blank" rel="noreferrer">TI 변경 통지서 원문 ↗</a>
      </article>
    </div>
  </section>
}

function Evidence({track,step,go,close,asking,setAsking,mark}:{
  mark:(stages:number[])=>void
  track:Track;step:number;go:(n:number)=>void;close:()=>void;asking:boolean;setAsking:(value:boolean)=>void
}) {
  const {product,lot,change} = track
  const pending = product.changes.filter(c=>c.approved && !c.sent)
  const facts = [
    [['요청 번호',change.ecr],['요청 일시',time(change.requested_at)],['담당 부서','영업 → 설계'],['요청 사유',change.reason]],
    [['통지 번호',change.ecn],['상태','승인 완료'],['승인자',change.reviewer],['승인 일시',time(change.approved_at)],['변경 내용',change.description]],
    [['발송 이력',change.mail],['상태','발송 성공 · 가상'],['보낸 시각',time(change.sent_at)],['수신 부서',change.recipients.join(' · ')],['제목',product.item+' '+change.ecn+' 변경 통지'],['첨부 표준서',change.standard]],
    [['작업지시',lot.order],['생산 기록',lot.record],['생산 시작',time(lot.started_at)],['생산 수량',qty(lot.quantity)],['기준 메일',change.mail],['기준 발송',time(change.sent_at)]],
    [['출하 전표',lot.delivery || '미출하'],['출하 일시',lot.shipped_at ? time(lot.shipped_at):'—'],['출하 고객',lot.customer || '해당 없음'],['출하 수량',qty(lot.delivery ? lot.quantity : 0)]],
  ]
  const explanation = lot.status==='미적용' ? (lot.customer
    ? '구버전으로 생산한 LOT가 출하됐습니다. 품질 담당자가 출하 전표와 고객 영향 범위를 확인하세요.'
    : '배포 이후 구버전으로 생산했습니다. 출하 전에 적용 이력과 재작업 필요 여부를 확인하세요.')
    : lot.status==='확인 필요' ? '생산 기록에 적용 번호가 없습니다. 작업 표준서와 생산 실적을 대조하세요.'
    : product.latest!==lot.expected ? '새 ECN을 배포하기 전에 생산했습니다. 생산 당시 기준에 맞습니다.' : '생산 시작 시점의 최신 배포 번호와 일치합니다.'
  return <aside className="sc-evidence" aria-label="선택 경로 상세">
    <header>
      <b>{asking?'에이전트':'선택 경로 상세'}</b>
      <button className="sc-toggle" aria-pressed={asking} onClick={()=>{go(step);setAsking(!asking)}}>
        {asking?'← 경로 상세':'✦ 이 LOT 질문'}
      </button>
      <button aria-label="상세 닫기" onClick={close}>×</button>
    </header>
    <EngineeringAssistant mark={mark} track={track} open={asking} show={go}/>
    <div className="sc-inside" hidden={asking} aria-live="polite">
      <div className="sc-part">{product.name} · {product.item}</div>
      <div className="sc-lot"><strong>{lot.number}</strong><span className={'sc-tag '+tone(lot.status)}>{lot.status}</span></div>
      <div className={'sc-diff '+tone(lot.status)}>
        <div>생산 당시 기준<b>{lot.expected}</b></div>
        <div>실제 적용<b>{lot.applied || '기록 없음'}</b></div>
      </div>
      <p>{explanation}</p>
      {lot.status==='미적용' && <div className="sc-reason">변경 항목 · {change.subject}</div>}
      <div className="sc-jump">{['ECR','승인','메일','생산','출하'].map((title,i)=>
        <button key={title} onClick={()=>go(i)} aria-pressed={step===i}>{title}</button>)}</div>
      <h3>{stages[step]}</h3>
      <dl>{facts[step].map(([key,value])=><div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
      <div className="sc-current">현재 최신 배포 <b>{product.latest}</b>
        {pending.map(c=><p key={c.ecn}>{c.ecn} 승인 완료 · 메일 미발송으로 적용 기준에서 제외</p>)}</div>
    </div>
  </aside>
}

export default function SemiconductorView({spatial}:{spatial:boolean}) {
  const layout=useRef<HTMLDivElement>(null)
  const [filter,setFilter] = useState('전체')
  const [query,setQuery] = useState('')
  const [selection,select] = useState<Track|null>(tracks.find(t=>t.lot.status==='미적용') ?? null)
  const [stage,setStage] = useState(3)
  const [playing,play] = useState(false)
  const [sources,showSources] = useState(false)
  const [asking,setAsking] = useState(false)
  const [marked,mark] = useState<number[]>([])
  const visible = tracks.filter(({product,change,lot})=>
    (filter==='전체'||lot.status===filter) && [product.item,product.name,lot.number,lot.applied,lot.order,lot.customer,
      lot.delivery,change.ecn,change.ecr,change.mail,change.subject].join(' ').toLowerCase().includes(query.trim().toLowerCase()))
  const summary = ['전체',...statuses].map(status=>({status,rows:tracks.filter(t=>status==='전체'||t.lot.status===status)}))
  const chosen = selection && visible.includes(selection) ? selection : null
  const groups = [...new Set(visible.map(t=>t.change))].map(change=>visible.filter(t=>t.change===change))
  function focus(row:Track|null,i:number) {play(false);mark([]);setAsking(false);select(row);setStage(i)}
  function inspect(row:Track,i:number) {
    focus(row,i)
    requestAnimationFrame(()=>{
      if(layout.current && layout.current.clientWidth<=920) {
        layout.current.querySelector('.sc-evidence')?.scrollIntoView({block:'nearest'})
      }
    })
  }
  function dismiss() {
    focus(null,3)
    if(layout.current && layout.current.clientWidth<=920) layout.current.scrollIntoView({block:'start'})
  }
  useEffect(()=>{
    if (!playing) return
    const id=setTimeout(()=>{if(stage===4)play(false);else setStage(stage+1)},1550)
    return ()=>clearTimeout(id)
  },[stage,playing])
  const missed = visible.filter(t=>t.lot.status==='미적용')
  return <div className="sc-demo">
      <div className="sc-counts">
        {summary.map(({status,rows})=><button key={status} className={status==='전체'?'all':tone(status)}
          aria-pressed={filter===status} onClick={()=>{setFilter(status);setQuery('');focus(rows[0]??null,3)}}>
          <span>{status==='전체'?'전체 생산':status}</span>
          <strong>{rows.length}<small> LOT</small></strong>
          <em>{status==='미적용'?qty(rows.reduce((n,t)=>n+t.lot.quantity,0))+' · 출하 '+rows.filter(r=>r.lot.delivery).length+'건':qty(rows.reduce((n,t)=>n+t.lot.quantity,0))}</em>
        </button>)}
      </div>
      <div className="sc-tools">
        <label><Icon name="search" size={16}/><input type="search" value={query} aria-label="반도체 이력 검색" placeholder="품번, LOT, ECN, 고객 검색"
          onChange={e=>{setQuery(e.target.value);focus(null,3)}}/></label>
        <small>{time(demo.asOf)} 기준 · 한국 시간</small>
        <button aria-expanded={sources} onClick={()=>{showSources(!sources);play(false)}}>{sources?'← 흐름도로 돌아가기':'반도체 공개 자료'}</button>
        <button onClick={()=>{setFilter('전체');setQuery('');focus(null,3)}}>전체 경로</button>
        <button className="sc-play" disabled={!visible.length} onClick={()=>{
          if(playing) {play(false);return}
          mark([]);setAsking(false);select(chosen||visible[0]);setStage(0);play(true)
        }}>{playing?'Ⅱ 재생 정지':'▶ 경로 재생'}</button>
      </div>
      {sources && <PublicSources/>}
      {!!missed.length && <div className="sc-alerts" aria-label="ECN 미적용 경로">
        <strong>미적용</strong>
        {missed.map(row=><button key={row.lot.number} aria-pressed={row===chosen}
          onClick={()=>inspect(row,row.lot.delivery?4:3)}>
          <b>{row.product.item}</b> · {row.lot.number} → {row.lot.customer || '미출하'} {qty(row.lot.quantity)}
        </button>)}
      </div>}
      {chosen && marked.length>0 && <div className="answer-strip" role="region" aria-label="답변 근거">
        <strong>✦ 답변 근거</strong><div className="answer-items">
          {marked.map(i=><span key={i}>{stages[i]}</span>)}
        </div>
        <button className="answer-clear" onClick={()=>mark([])}>강조 해제</button>
      </div>}
      <div ref={layout} data-answering={!!marked.length||undefined} className={'sc-layout'+(chosen?' selected':'')+(playing?' playing':'')}>
        {spatial && groups.length ? <SemiconductorSpace marked={marked} groups={groups} chosen={chosen} stage={stage}
          inspect={inspect} stages={stages} qty={qty} tone={tone}/> : <div className="sc-map">
          <div className="sc-head">{stages.map(title=><span key={title}>{title}</span>)}</div>
          {groups.map(group=>{
            const {product,change} = group[0]
            const active=chosen && group.includes(chosen)
            const pick=active ? chosen : group[0]
            const mainStage=(i:number)=>'sc-node sc-common '+(active && stage===i?'current ':'')+(active?'within':'')
            return <div className={'sc-track'+(active?' active':'')} key={change.ecn}>
              <button className={mainStage(0)} data-answer={active && marked.includes(0) || undefined} onClick={()=>inspect(pick,0)}>
                <small>{product.name}</small><b>{product.item}</b><span>{change.ecr}</span>
              </button>
              <button className={mainStage(1)} data-answer={active && marked.includes(1) || undefined} onClick={()=>inspect(pick,1)}>
                <small>승인 완료</small><b>{change.ecn}</b><span>{time(change.approved_at)}</span>
              </button>
              <button className={mainStage(2)} data-answer={active && marked.includes(2) || undefined} onClick={()=>inspect(pick,2)}>
                <small>발송 완료</small><b>{change.mail}</b><span>{time(change.sent_at)}</span>
              </button>
              <div className="sc-branches">{group.map(track=>{
                const {lot}=track
                const line=chosen===track
                return <div key={lot.number} className={'sc-branch '+tone(lot.status)+(line?' chosen':'')}>
                  <button data-answer={line && marked.includes(3) || undefined} className={'sc-node sc-product'+(line && stage===3?' current':'')} onClick={()=>inspect(track,3)}>
                    <small>{lot.number}</small><b>{lot.applied || '번호 미기록'}</b>
                    <span>{lot.status==='적용'?'✓ ':lot.status==='미적용'?'! ':''}{lot.status}
                      {lot.status==='적용' && lot.expected!==product.latest && ' · 배포 전'}</span>
                  </button>
                  <button data-answer={line && marked.includes(4) || undefined} className={'sc-node sc-end'+(line && stage===4?' current':'')} onClick={()=>inspect(track,4)}>
                    <small>{lot.delivery ? '출하 완료' : '미출하'}</small><b>{lot.customer||'사내 재고'}</b><span>{qty(lot.quantity)}</span>
                  </button>
                </div>
              })}</div>
            </div>
          })}
          {!visible.length && <div className="sc-empty">조회 조건에 맞는 LOT가 없습니다. <button onClick={()=>{setFilter('전체');setQuery('')}}>조건 초기화</button></div>}
          <footer>각 단계를 눌러 근거를 확인하세요. 모든 승인·발송·생산 기록은 가상이며 실제 ERP 변경이나 메일 발송은 없습니다.</footer>
        </div>}
        {chosen && <Evidence mark={mark} key={chosen.lot.number} asking={asking} setAsking={setAsking} track={chosen} step={stage} go={n=>focus(chosen,n)} close={dismiss}/>}
      </div>
  </div>
}
