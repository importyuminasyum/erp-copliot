import { useRef, useState, type ReactNode } from 'react'
import { currentUser, erpReadOnly, INTERNAL, REPLAY, SHOWCASE, search, type Lot, type SearchResult } from './api'
import { examples } from './chatExamples'
import Icon from './Icon'
import OriginResult from './OriginResult'
import LotPicker from './LotPicker'
import { CaseLinks } from './CaseLinks'
import { caseTeam, caseTeams, tasks, type Team } from './workcase'
import './work-start.css'

const searchHints: Record<Team, string> = {
  설계: '품번 또는 품목명', 생산: '작업 지시 번호 또는 생산 품번', 구매: '발주 번호 또는 공급사',
  품질: '검사 번호 또는 품번', 영업: '출하 번호 또는 고객',
}

function Search() {
  const [team, setTeam] = useState<Team>()
  const input = useRef<HTMLInputElement>(null)
  const [result, setResult] = useState<SearchResult>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return <div className="home-lookup internal-home">
    <form role="search" onSubmit={async e => {
      e.preventDefault()
      if (busy) return
      const query = input.current?.value.trim() ?? ''
      if (query.length < 2) {
        setError('공백을 제외하고 두 글자 이상 입력하세요.')
        input.current?.focus()
        return
      }
      setError('')
      setBusy(true)
      setResult(undefined)
      try { setResult(await search(query, team)) }
      catch (e) { setError((e as Error).message) }
      finally { setBusy(false) }
    }}>
      {INTERNAL && <select aria-label="검색할 업무 문서" className="search-team" value={team ?? ''} disabled={busy}
        onChange={e => {
          setTeam(caseTeam(e.target.value))
          setResult(undefined)
          setError('')
        }}>
        <option value="">전체 자료</option>
        {caseTeams.map(t => <option key={t} value={t}>{t} · {tasks[t].start}</option>)}
      </select>}
      <Icon name="search" size={21} />
      <input ref={input} type="search" onChange={() => { setResult(undefined); setError('') }} required maxLength={80} name="q" aria-label="통합 검색" placeholder={team ? searchHints[team] : '문서·품번·고객 검색'} aria-describedby="search-help" readOnly={busy} />
      <span id="search-help">{team ? '열람할 수 있는 ' + tasks[team].start + '만 찾습니다.' : 'LOT, 시리얼, 공급사 이름도 검색할 수 있습니다.'}</span>
      {(result || error) && <button className="clear-query" type="button" onClick={() => {
        setTeam(undefined)
        setResult(undefined)
        setError('')
        if (input.current) {
          input.current.value = ''
          input.current.focus()
        }
      }}>초기화</button>}
      <button disabled={busy} className="primary">{busy ? '조회 중…' : '검색'}</button>
    </form>
    {error && <p role="alert" className="error">{error}</p>}
    {result && <div className="panel" aria-live="polite">
      <p className="search-summary"><strong>조회 결과 {result.items.length}건</strong> {result.items.length === 0 && (result.unavailable.length ? '· 현재 열람 범위에서 확인된 자료가 없습니다.' : '· 이름이나 번호의 일부만 입력해 보세요.')} {result.limited && '· 종류별 최대 5건 표시'}</p>
      {result.unavailable.length > 0 && <p className="muted">일부 조회 제한 · {result.unavailable.join(', ')}. ERP 권한과 연결을 확인하세요.</p>}
      {result.items.map(r => <OriginResult key={r.kind + (r.run || r.name)} hit={r} />)}
    </div>}
  </div>
}

function Guide() {
  const dialog = useRef<HTMLDialogElement>(null)
  return <>
    <button aria-haspopup="dialog" onClick={() => dialog.current?.showModal()}><Icon name="help" size={17} />사용 안내</button>
    <dialog className="work-guide" aria-labelledby="guide-title" ref={dialog}>
      <div><h2 id="guide-title">ERP Copilot 사용 안내</h2>
        <button onClick={() => dialog.current?.close()}>닫기</button></div>
      <p>기존 ERP의 자료를 찾아보고, 연결된 업무를 확인하거나 AI에게 질문할 수 있습니다.</p>
      {!REPLAY && <>
        {INTERNAL && <><h3>문서 번호나 품번으로 바로 찾으려면</h3>
          <p>홈 검색창에서 <b>전체 자료</b>를 원하는 부서의 문서로 바꾸고 번호나 이름의 일부를 검색하세요. 결과에서 <b>업무 흐름</b>이나 <b>AI 질문</b>을 누르면 그 문서를 기준으로 열립니다.</p></>}
        <h3>고객 이름만 알고 있다면</h3>
        <p>홈에서 고객 이름을 두 글자 이상 검색하세요. 결과에서 <b>제품·자재 경로 보기</b>을 누르면 출하 제품에 쓰인 자재를 찾을 수 있습니다. 연결된 경로를 2D나 3D로 열어 보세요.</p>
      </>}
      <h3>특정 자재가 어디에 쓰였는지 보려면</h3>
      <p><b>LOT 찾기</b>에서 자재를 선택하고 흐름도를 여세요. 제품이나 문서를 누르면 상세 정보가 열립니다. 원본을 열어 둔 채 제품을 선택하면 해당 경로가 고정됩니다.</p>
      {!REPLAY && <><h3>인계받은 업무를 확인하려면</h3>
        <p><b>배정 업무</b>에서 열린 ERP 배정을, <b>미처리 문서</b>에서 직접 작성한 초안과 진행 중인 작업 지시·발주를 봅니다. 같은 문서는 전체에서 한 번만 표시합니다. 문서에 표시된 부서는 업무 유형이며, 보낸 부서는 ERP에서 확인된 경우에만 따로 표시합니다.</p></>}
      <h3>다른 부서와 이어지는 문서를 찾으려면</h3>
      <p><b>부서별 흐름도</b>에서 부서명을 누르면 이전·다음 업무와 누락 문서가 보입니다. 화살표를 눌러 두 문서를 비교하세요. 점선은 원본 확인이 필요한 연결입니다.</p>
      <h3>AI에게 업무를 맡기려면</h3>
      {REPLAY ? <p>실시간 검색과 AI 질문은 ERP에 연결한 화면에서 사용할 수 있습니다.</p> :
        <p><b>AI에게 질문하기</b>에서 질문을 보내거나 흐름도에서 항목을 선택해 질문하세요. 파일을 검토하려면 AI 에이전트 메뉴에서 문서 종류에 맞는 작업을 고르세요.</p>}
      {erpReadOnly() ? <p className="guide-note">ERP 조회 전용입니다. 변경 요청의 근거와 배정 업무를 열람할 수 있습니다. 승인·거절이나 ERP 반영, 배정 상태 변경은 처리할 수 없습니다.</p>
        : <p className="guide-note">채팅은 조회 전용입니다. 품질 관련 변경은 <b>변경 요청</b>에서 근거를 확인한 뒤 권한이 있는 담당자가 승인합니다.{INTERNAL && <> 내 할 일은 <b>배정 완료</b>에서 한 건씩 확인합니다. 원본의 승인·제출 상태는 그대로 유지됩니다.</>}</p>}
      <dl>
        <dt>LOT</dt><dd>같이 입고하거나 생산한 자재 묶음의 관리 번호</dd>
        <dt>시리얼</dt><dd>개별 제품을 구분하는 고유 번호</dd>
        <dt>BOM</dt><dd>제품을 만드는 데 필요한 부품과 수량 목록</dd>
        <dt>ECN</dt><dd>설계 변경 내용을 생산 등 관련 부서에 알리는 문서</dd>
      </dl>
    </dialog>
  </>
}

type Props = {
  inbox?: ReactNode
  batch: string
  lot?: Lot | null
  status?: string
  loading?: boolean
  onRefresh: () => void
}

export default function WorkStart({ inbox, batch, lot, status, loading, onRefresh }: Props) {
  const suffix = batch ? '?lot=' + encodeURIComponent(batch) : ''
  const user = INTERNAL ? currentUser() : undefined
  const chat = '#/chat' + suffix
  const example = batch ? 'shipped' : 'purchase'
  return <>
    <div className="work-intro">
      <h2>ERP 업무 도우미</h2>
      <div className="work-tools">
        <Guide />
        <button aria-label="새로고침" title="새로고침" disabled={loading} onClick={onRefresh}><Icon name="refresh" size={16} /><span>새로고침</span></button>
      </div>
      <p>{SHOWCASE && !batch ? '내 업무에서 문서 옆 흐름도나 AI 질문을 선택하세요. LOT 추적은 품질 계정 또는 생산 책임자로 시연할 수 있습니다.'
        : '회사 ERP의 문서와 제품을 흐름도로 살펴보고, AI에게 조회와 문서 검토를 요청하세요.'}</p>
      {user && <small>{user.name} · {user.teams?.join(' · ')}</small>}
    </div>
    {erpReadOnly() && <div className="audit-context" role="note">
      <b>ERP 조회 전용</b>
      <span>등록한 문서, 분석 결과, 생성한 변경 요청과 처리 기록은 코파일럿에 저장됩니다. ERP 데이터는 변경할 수 없습니다.</span>
    </div>}
    {INTERNAL && inbox}
    {!REPLAY && <Search key={batch} />}
    <section className="start-work" aria-label="업무 시작">
      <div className="current-lot">
        {batch ? <>
          <div className="lot-label"><span>선택한 자재</span><strong>LOT {batch}</strong></div>
          <div className="lot-facts">
            {status && <span className={'pill ' + (lot?.disabled ? 'red' : 'gray')} role="status">{status}</span>}
            {lot && <span>품목 <b>{lot.item_code}</b></span>}
            {lot?.qty != null && <span>재고 <b>{lot.qty.toLocaleString('ko-KR')}</b></span>}
          </div>
        </> : <span>자재 묶음(LOT)을 선택하면 흐름도와 AI 조회에 함께 적용됩니다.</span>}
        <LotPicker current={batch} onSelect={value => { location.hash = '/home?lot=' + encodeURIComponent(value) }} />
      </div>
      <div className="start-options">
        <article className="start-flow">
          <h3><Icon name="flow" size={23} />업무 흐름 보기</h3>
          <p>자재가 어떤 제품에 쓰였고 어느 고객에게 출하됐는지 확인하세요.</p>
          <div className="flow-stages" aria-label="업무 흐름 예시">
            <span><Icon name="bom" />자재</span><Icon name="arrow" size={15} />
            <span><Icon name="factory" />생산</span><Icon name="arrow" size={15} />
            <span><Icon name="product" />제품</span><Icon name="arrow" size={15} />
            <span><Icon name="customer" />고객</span>
          </div>
          <div className="work-actions">
            {batch ? <>
              <a href={'#/flow' + suffix}>2D 흐름도 열기 <Icon name="arrow" /></a>
              <a href={'#/flow' + suffix + '&view=3d'}>3D로 보기</a>
              <a href={'#/flow' + suffix + '&view=departments'}>부서별 흐름도</a>
            </> : <>
              <LotPicker current={batch} label="2D 보기" onSelect={value => { location.hash = '/flow?lot=' + encodeURIComponent(value) }} />
              <LotPicker current={batch} label="3D 보기" onSelect={value => { location.hash = '/flow?lot=' + encodeURIComponent(value) + '&view=3d' }} />
              <LotPicker current={batch} label="부서별 흐름도" onSelect={value => { location.hash = '/flow?lot=' + encodeURIComponent(value) + '&view=departments' }} />
            </>}
          </div>
        </article>
        <article className="start-ai">
          <h3><Icon name="chat" size={23} />AI 에이전트</h3>
          <p>재고와 출하 내역을 물어보거나 문서를 올려 검사하세요.</p>
          {REPLAY ? <p>ERP에 연결한 화면에서 질문할 수 있습니다.</p> :
            <a className="question-sample" href={chat + (suffix ? '&' : '?') + 'example=' + example}>
              <span>질문 예시</span>{examples[example]}<Icon name="arrow" size={16} />
            </a>}
          <div className="work-actions">
            {!REPLAY && <a href={chat}>AI에게 질문하기 <Icon name="arrow" /></a>}
            <a href="#/agent">성적서 검사</a>
          </div>
        </article>
      </div>
    </section>
    {!INTERNAL && !REPLAY && inbox}
    {!REPLAY && <section className="wc-launch">
      <h3>부서 업무로 시작<small>LOT 번호 없이 ERP 문서에서 바로 확인하세요.</small></h3>
      <CaseLinks />
    </section>}
  </>
}
