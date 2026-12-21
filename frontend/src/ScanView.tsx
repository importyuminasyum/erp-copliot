import { useEffect, useRef, useState } from 'react'
import { REPLAY, scanDocument, reviewScan, type ScannedDocument, type ScanReview, type ScanKind } from './api'
import { Result } from './CompareView'
import './scan.css'

export default function ScanView() {
  const [doc, setDoc] = useState<ScannedDocument>()
  const [name, setName] = useState('')
  const [page, setPage] = useState(0)
  const [text, setText] = useState<string[]>([])
  const [line, setLine] = useState<number>()
  const [kind, setKind] = useState<ScanKind | ''>('')
  const [ref, setRef] = useState('')
  const [checked, setChecked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<ScanReview>()
  const input = useRef<HTMLInputElement>(null)
  const editor = useRef<HTMLTextAreaElement>(null)
  const [scale, setScale] = useState(1)
  const sheet = useRef<HTMLDivElement>(null)
  const outcome = useRef<HTMLElement>(null)
  useEffect(() => {
    if (result) outcome.current?.scrollIntoView({ block:'nearest' })
  }, [result])
  if (REPLAY) return <div className="panel">스캔 인식은 실시간 연결에서 사용합니다.</div>
  function resetCheck() {
    setChecked(false); setResult(undefined); setError('')
  }
  function clear() {
    resetCheck(); setName(''); setDoc(undefined); setText([]); setRef(''); setPage(0); setLine(undefined); setScale(1); setKind('')
  }
  async function read(file?: File) {
    if (!file || busy) return
    clear()
    if (file.size > 8 * 1024 * 1024 || !file.size) { setError('8MB 이하의 문서를 선택하세요.'); return }
    setBusy(true)
    try {
      const scan = await scanDocument(file)
      setName(file.name); setDoc(scan); setKind(scan.kind)
      setText(scan.pages.map(p => p.lines.map(l => l.text).join('\n')))
    } catch (e) { setError(e instanceof Error ? e.message : '인식에 실패했습니다.') }
    finally { setBusy(false) }
  }
  async function review() {
    if (!kind || !checked || busy) return
    setBusy(true); setResult(undefined); setError('')
    try { setResult(await reviewScan(text, kind, ref)) }
    catch (e) { setError(e instanceof Error ? e.message : '검토할 수 없습니다.') }
    finally { setBusy(false) }
  }
  const current = doc?.pages[page]
  const original = current?.lines.map(l => l.text).join('\n')
  const sameLines = current?.lines.length === text[page]?.split('\n').length
  const doubtful = current?.lines.filter(l => l.uncertain).length
  function fitText() {
    const boxes = current?.lines.flatMap(l => l.boxes)
    const view = sheet.current
    if (!view || !boxes?.length) return
    const left = Math.min(...boxes.map(b => b[0]))
    const right = Math.max(...boxes.map(b => b[0]+b[2]))
    const top = Math.min(...boxes.map(b => b[1]))
    const zoom = Math.min(4, Math.max(1, .92 / (right-left)))
    setScale(zoom)
    requestAnimationFrame(() => {
      if (view === sheet.current) view.scrollTo({
        left: view.scrollWidth*(left+right)/2-view.clientWidth/2,
        top: view.scrollHeight*top-24,
      })
    })
  }
  function focusRow(i: number) {
    if (!sameLines || !editor.current) return
    const lines = text[page].split('\n')
    const start = lines.slice(0,i).reduce((n,v) => n + v.length + 1, 0)
    editor.current.focus()
    editor.current.setSelectionRange(start, start + lines[i].length)
    setLine(i)
    const first = sheet.current?.querySelector<HTMLButtonElement>('[data-row="'+i+'"]')
    first?.scrollIntoView({block:'nearest', inline:'nearest'})
  }
  return <section className="view scroll scan-view">
    <header className="toolbar"><div><h2>스캔 문서 검토</h2>
      <p className="muted">이미지에서 읽은 문자를 원본과 비교하세요. ERP 변경 요청은 생성되지 않습니다.</p>
    </div><span className="badge live">읽기 전용</span></header>
    <div className={'panel scan-upload' + (!doc ? ' empty' : '')}>
      <input type="file" hidden ref={input} accept=".pdf,.png,.jpg,.jpeg" onChange={e => { read(e.target.files?.[0]); e.target.value='' }} />
      {name ? <b>{name} · {doc?.engine}</b> : <><strong>스캔한 성적서, 발주서 또는 거래명세서</strong>
        <p className="muted">PNG · JPG · PDF 최대 5쪽 / 8MB 이내</p></>}
      <button className="primary" disabled={busy} onClick={() => input.current?.click()}>{busy && !doc ? '문자 인식 중…' : doc ? '다른 문서 선택' : '문서 선택'}</button>
      {doc && <button disabled={busy} onClick={clear}>문서 닫기</button>}
      {!doc && <p>이 서버에서 인식한 뒤 원본과 교정문을 별도 저장하지 않습니다.</p>}
    </div>
    {doc && current && <div className="scan-columns">
      <article className="panel">
        <div className="scan-tools">
          <b>원본</b>
          <select aria-label="원본 쪽" value={page} onChange={e => {setPage(Number(e.target.value)); setLine(undefined); setScale(1)}}>
            {doc.pages.map((_,i) => <option key={i} value={i}>{i+1} / {doc.pages.length}쪽</option>)}
          </select>
          <button onClick={() => setScale(v => Math.max(1,v-.25))} disabled={scale===1} aria-label="원본 축소">−</button>
          <button onClick={() => {setScale(1);sheet.current?.scrollTo(0,0)}} title="전체 너비로 보기">{Math.round(scale*100)}%</button>
          <button onClick={() => setScale(v => Math.min(4,v+.25))} disabled={scale===4} aria-label="원본 확대">＋</button>
          <button onClick={fitText}>글자 맞춤</button>
        </div>
        <div ref={sheet} className="scan-sheet" key={page}><div style={{width:scale*100+'%'}}>
          <img onLoad={fitText} alt={'원본 '+(page+1)+'쪽'} src={'data:image/jpeg;base64,'+current.preview} />
          {current.lines.map((l,i) => l.boxes.map(([x,y,w,h],k) =>
            <button data-row={i} key={i+'-'+k} title={l.text} aria-label={'원본 '+(i+1)+'행 '+(k+1)+'번째 영역'}
              disabled={!sameLines || busy} onClick={() => focusRow(i)}
              className={line===i && sameLines ? 'active' : l.uncertain ? 'uncertain' : ''}
              style={{left:x*100+'%', top:y*100+'%', width:w*100+'%', height:h*100+'%'}} />))}
        </div></div>
        <p className="muted">{sameLines ? '원본 글자를 누르면 인식 문장의 같은 행을 선택합니다.' : '행 수가 달라져 위치 표시를 멈췄습니다.'}</p>
      </article>
      <article className="panel"><div className="scan-tools">
        <b>인식 문장</b><span>{doubtful ? '확인 권장 '+doubtful+'행' : '번호와 소수점을 확인하세요'}</span>
        <button disabled={busy || text[page]===original} onClick={() => {setText(text.map((v,i)=>i===page ? original || '' : v)); resetCheck()}}>이 쪽 복원</button>
      </div>
      {current.lines.some(l => l.alternatives?.length) && <div className="scan-codes">
        <b>영문 판독과 다른 번호가 있습니다.</b> 원본을 확인하고 직접 수정하세요.
        {current.lines.map((l,i) => l.alternatives?.length
          ? <button type="button" key={i} disabled={!sameLines || busy} onClick={()=>focusRow(i)}>
            원본 {i+1}행 · 영문 판독 {l.alternatives.join(', ')}
          </button> : null)}
      </div>}
      <textarea aria-label="교정할 인식 문장" ref={editor} disabled={busy} value={text[page]} spellCheck={false}
        onSelect={e => setLine(e.currentTarget.value.slice(0,e.currentTarget.selectionStart).split('\n').length-1)}
        onChange={e => {setText(text.map((v,i)=>i===page ? e.target.value : v)); resetCheck()}} />
      <fieldset disabled={busy}>
        <label>문서 종류<select value={kind} onChange={e => {setKind(e.target.value as ScanKind); resetCheck()}}>
          <option value="">직접 선택</option><option value="inspection">성적서</option><option value="order">발주서</option><option value="receipt">거래명세서</option>
        </select></label>
        {kind && kind!=='inspection' && <>
          <label>ERP 전표 번호<input value={ref} placeholder="문서에 없는 경우 입력" onChange={e=>{setRef(e.target.value); resetCheck()}} /></label>
          <small>품목코드 수량 단위 단가 금액 순으로 열 제목을 적고 공백으로 칸을 구분하세요. 근거 행은 모든 쪽을 이어서 셉니다.</small>
        </>}
        <label><input type="checkbox" checked={checked} onChange={e=>{setChecked(e.target.checked);setResult(undefined)}} />모든 쪽의 번호·수치·단위를 원본과 확인했습니다.</label>
        <button className="primary" disabled={!checked || !kind || text.some(v => !v.trim())} onClick={review}>
          {busy ? '검토 중…' : kind==='inspection' ? '확인한 문장으로 기준 비교' : '확인한 문장으로 ERP 대조'}</button>
      </fieldset>
      </article>
    </div>}
    {error && <p className="error" role="alert">{error}</p>}
    {result && <article ref={outcome} className="panel compare-body" aria-live="polite">
      <h3>사용자 확인 문장 기준 · 참고용</h3>
      {result.comparison ? <Result result={result.comparison} compact={false} corrected /> : <>
        <p>성적서 {result.report.doc_no || '번호 미확인'} · 품목 {result.report.item_code || '미확인'} · LOT {result.report.lot_no || '미확인'}</p>
        {result.report.lot_no && <a href={'#/flow?lot='+encodeURIComponent(result.report.lot_no)}>LOT 연결 확인 →</a>}
        {result.missing.length > 0 && <p>누락 항목 · {result.missing.join(', ')}</p>}
        {result.warnings.length > 0 && <div role="alert" className="error">
          <strong>사람 확인 필요 · 아래 수치는 참고용입니다</strong>
          {result.warnings.map((v,i)=><p key={i}>{v}</p>)}
        </div>}
        {!result.checks.length && <p>수치 비교에 필요한 항목과 기준이 없습니다.</p>}
        {result.checks.map((c,i) => <p key={i}><b>{!c.grounded ? c.name+' · 근거 확인 필요' : result.warnings.length && c.pass
          ? c.reason.replace(/→ 합격$/, '→ 수치 기준 이내') : c.reason}</b>
          {c.evidence && <small>{c.evidence.page}쪽 교정문 · {c.evidence.quote}</small>}</p>)}
        <p>OCR 검토는 정식 검사나 승인으로 연결되지 않습니다.</p>
      </>}
    </article>}
  </section>
}
