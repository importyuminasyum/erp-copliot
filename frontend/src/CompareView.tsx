import './comparison.css'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { compareDocument, REPLAY, type Comparison, type PurchaseKind } from './api'
import OriginResult from './OriginResult'

const kinds = { order: '발주서', receipt: '거래명세서' }
const labels = { order: '발주서', receipt: '입고 전표' }
const statuses = ['불일치', '확인 필요', '일치'] as const
const color = { '불일치': 'red', '확인 필요': 'amber', '일치': 'green' }
const titles = { '불일치': '차이가 있는 항목을 확인하세요', '확인 필요': '직접 확인할 항목이 있습니다', '일치': '비교한 항목이 모두 일치합니다' }

function template(kind: PurchaseKind) {
  const rows = [kinds[kind], kind === 'order' ? '발주번호,' : '입고번호,', '공급사,', '통화,', '품목코드,수량,단위,단가,금액' + (kind === 'receipt' ? ',LOT' : '')]
  return <a download={kinds[kind] + '_대조양식.csv'}
    href={'data:text/csv;charset=utf-8,' + encodeURIComponent('\ufeff' + rows.join('\r\n'))}>{kinds[kind]} CSV 양식</a>
}

// 소수부를 반올림하지 않고 화면에만 자릿수와 단위를 표시한다. 원문 근거는 그대로 둔다.
function displayValues(checks: Comparison['checks']) {
  const currency = checks.find(c => c.field === '통화')
  const units = new Map(checks.filter(c => c.field === '단위').map(c => [c.item, c]))
  return (row: Comparison['checks'][number], side: 'source' | 'erp') => {
    const raw = row[side]
    if (!raw) return '미확인'
    if (!['수량', '단가', '금액'].includes(row.field) || !/^[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?$/.test(raw)) return raw
    const [integer, decimal] = raw.replace(/,/g, '').split('.')
    const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
    const amount = decimal && /[1-9]/.test(decimal) ? grouped + '.' + decimal : grouped
    const unit = (row.field === '수량' ? units.get(row.item) : currency)?.[side]
    return unit ? amount + ' ' + unit : amount
  }
}

export function Result({ result: r, compact, corrected = false }: { result: Comparison; compact: boolean; corrected?: boolean }) {
  const [flagged, setFlagged] = useState(r.status !== '일치')
  const region = useRef<HTMLElement>(null)
  useEffect(() => {
    if (!compact || !region.current) return
    const panel = region.current.closest('.inspect-body')
    if (panel) panel.scrollTop += region.current.getBoundingClientRect().top - panel.getBoundingClientRect().top - 8
  }, [compact])
  const value = displayValues(r.checks)
  const visible = r.checks.filter(c => !flagged || c.status !== '일치')
  return <section ref={region} className="compare-result" aria-label="문서 대조 결과">
    <div className="compare-heading" role="status">
      <span className={'pill ' + color[r.status]}>{r.status}</span>
      <strong>{titles[r.status]}</strong>
    </div>
    <p>{r.name} {r.lines}행 · ERP {r.target} {r.number} {r.erp_lines}행</p>
    <div className="compare-counts">
      {statuses.map(s => <span key={s} className={'pill ' + color[s]}>{s} {r.counts[s] ?? 0}</span>)}
      {r.status !== '일치' && <label><input type="checkbox" checked={flagged} onChange={e => setFlagged(e.target.checked)} /> 확인할 항목만</label>}
    </div>
    {r.notes.length > 0 && <details><summary>제외한 행 {r.notes.length}개</summary>{r.notes.map(n => <p key={n}>{n}</p>)}</details>}
    <div className="compare-grid">
      <div className="compare-labels"><span>대조 항목</span><span>{corrected ? '교정한 문장' : '업로드 문서'}</span><span>ERP 기록</span><span>확인 결과</span></div>
      {visible.map((c, i) => <div className="compare-check" key={i}>
        <strong>{c.field}{c.item && <small>{c.item}</small>}</strong>
        <div><small>{corrected ? '교정한 문장' : '업로드 문서'}</small>{value(c, 'source')}</div>
        <div><small>ERP 기록</small>{value(c, 'erp')}{c.erp_row != null && <em> · {c.erp_row}행</em>}</div>
        <span className={'pill ' + color[c.status]}>{c.status}</span>
        {c.detail && <div className="compare-detail">{c.detail}</div>}
        {c.location && <details><summary>{corrected ? '교정문 근거' : '원문 근거'} · {c.location}</summary><blockquote>{c.quote}</blockquote></details>}
      </div>)}
    </div>
    {!compact && <OriginResult comparing hit={{ kind: r.kind === 'order' ? '발주서' : '입고', name: r.number, trace: true }} />}
    <p className="muted">표시된 항목만 대조했습니다. 세금과 합계는 원본에서 확인하세요. ERP 반영이나 변경 요청은 발생하지 않습니다.</p>
  </section>
}

export function DocumentCompare({ initialKind = '', initialNumber = '', compact = false }: {
  initialKind?: PurchaseKind | ''; initialNumber?: string; compact?: boolean
}) {
  const [kind, setKind] = useState(initialKind)
  const [number, setNumber] = useState(initialNumber)
  const [file, setFile] = useState<File>()
  const [result, setResult] = useState<Comparison>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  const clear = () => { setError(''); setResult(undefined) }
  function pick(next?: File) {
    clear()
    setFile(undefined)
    if (!next) return
    if (!/\.(pdf|csv|xlsx|tsv)$/i.test(next.name) || !next.size || next.size > 8 * 1024 * 1024) {
      setError('PDF, CSV, TSV 또는 XLSX 파일을 8MB 이하로 선택해 주세요.')
      return
    }
    setFile(next)
  }
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!file || busy) return
    clear()
    setBusy(true)
    try { setResult(await compareDocument(file, kind, number.trim())) }
    catch (e) { setError(e instanceof Error ? e.message : '대조할 수 없습니다.') }
    finally { setBusy(false) }
  }
  if (REPLAY) return <p className="panel">시연 재생을 끄면 ERP 원본과 대조할 수 있습니다.</p>
  return <div className="compare-body">
    <form onSubmit={submit}>
      <fieldset disabled={busy}>
        <div className="compare-params">
          <label>파일 종류<select value={kind} disabled={compact} onChange={e => { clear(); setKind(e.target.value as PurchaseKind | '') }}>
            <option value="">자동 분류</option><option value="order">발주서</option><option value="receipt">거래명세서</option>
          </select></label>
          <label>ERP {kind ? labels[kind] : '문서'} 번호<input readOnly={compact} value={number} maxLength={140} placeholder="파일에서 찾지 못한 경우 입력"
            onChange={e => { clear(); setNumber(e.target.value) }} /></label>
        </div>
        <input type="file" ref={fileInput} hidden accept=".pdf,.csv,.tsv,.xlsx" onChange={e => { pick(e.target.files?.[0]); e.target.value = '' }} />
        <button className="compare-file" type="button" onClick={() => fileInput.current?.click()}
          onDragOver={e => e.preventDefault()} onDrop={e => {
            e.preventDefault()
            if (busy) return
            if (e.dataTransfer.files.length !== 1) { pick(); setError('한 번에 파일 하나만 대조할 수 있습니다.') }
            else pick(e.dataTransfer.files[0])
          }}>
          <b>{file ? file.name : '파일 선택 또는 끌어놓기'}</b>
          <small>{file ? '다른 파일 선택' : '텍스트 PDF · CSV · TSV · XLSX / 최대 8MB'}</small>
        </button>
        <div className="compare-actions">
          <button type="submit" disabled={!file} className="primary">{busy ? 'ERP와 대조 중…' : 'ERP와 대조'}</button>
          {file && <button type="button" onClick={() => pick()}>파일 지우기</button>}
        </div>
      </fieldset>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
    {result && <Result result={result} compact={compact} />}
    <details className="compare-help"><summary>지원 양식과 대조 기준</summary>
      <p>발주서는 ERP 발주서, 거래명세서는 ERP 입고 전표와 비교합니다. 첫 줄에 문서 종류를 적고 발주번호 또는 입고번호, 공급사, 통화를 각각 한 줄에 적어 주세요.</p>
      <p>표에는 품목코드와 수량 열이 필요합니다. 단위는 ERP와 같아야 합니다. 단가·금액·LOT 열은 해당 값이 있을 때 사용하세요. 열이 비어 있거나 같은 품목이 여러 행이면 직접 확인이 필요합니다.</p>
      <p>한 파일에 한 문서씩, 최대 200개 품목 행을 넣어 주세요. 엑셀은 시트 한 장, 수식은 값으로 저장하세요. 이미지는 <a href="#/scan">스캔 문서 검토</a>를 이용하세요.</p>
      <div className="compare-actions">{template('order')}{template('receipt')}</div>
    </details>
  </div>
}

export default function CompareView() {
  const params = new URLSearchParams(location.hash.split('?')[1])
  const target = params.get('kind')
  return <section className="view scroll compare-view">
    <header className="toolbar"><div><h2>구매 문서 대조</h2><p className="muted">발주서와 거래명세서의 품목·수량·단가를 ERP 기록과 비교합니다.</p></div>
      <span className="badge live">읽기 전용</span></header>
    <article className="panel">
      <DocumentCompare initialKind={target === 'order' || target === 'receipt' ? target : ''} initialNumber={params.get('ref') || ''} />
    </article>
    {!REPLAY && <a href="#/scan">이미지·스캔 PDF 검토 →</a>}
    <div className="muted">원본 파일은 대조 후 서버에 보관하지 않습니다. 사내 모드에서는 처리자와 결과 건수를 감사 기록에 남깁니다.</div>
  </section>
}
