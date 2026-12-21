import { useEffect, useRef, useState } from 'react'
import type { PDFDocumentProxy, PDFDocumentLoadingTask, RenderTask } from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url'
import { apiFetch, apiUrl, listChangeRequests } from './api'
import type { PreviewSplit } from './useFlowSplit'
import type { Flow } from './FlowView'
import type { ChangeRequest, Source } from './types'
import './original-preview.css'

type Doc = Flow['docs'][number]
type Props = { question?:(number:string)=>React.ReactNode; lot: string; doc: Doc; source: Source | null; initialNumber?: string; split?: PreviewSplit; onBack: () => void }
type Content = { pdf: PDFDocumentProxy } | { image: string } | { print: string } | { request: ChangeRequest }

function originalUrl(lot: string, doc: Doc, number: string, source: Source | null) {
  if (source !== 'live') {
    const file = doc.kind === 'recheck_report' ? doc.note : number
    if (file && ['QC-2411-009_합격.pdf', 'QC-2412-003_재검사_불합격.pdf'].includes(file)) {
      return import.meta.env.BASE_URL + 'demo/' + encodeURIComponent(file)
    }
    throw new Error('저장된 예시에 이 원본이 없습니다. 실시간 연결에서 확인해 주세요.')
  }
  if (doc.kind === 'recheck_report' && doc.url?.startsWith('/agent/runs/')) return apiUrl(doc.url)
  const params = new URLSearchParams({ doc_id: doc.id, number })
  return apiUrl('/batches/' + encodeURIComponent(lot) + '/flow/original?' + params)
}

// 서버에서 본문과 표만 추린 ERP 인쇄본을 앱과 격리된 읽기 전용 문서로 표시한다.
function printPage(body: string, zoom: number) {
  return `<!doctype html><html lang="ko"><head><meta charset="utf-8">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <style>
      body{margin:0;padding:14px;color:#172941;font:13px/1.5 system-ui,sans-serif;zoom:${zoom}%}
      h2{font-size:17px;margin:0 0 12px;border-bottom:2px solid #344967;padding-bottom:8px}
      h2 small{font:12px monospace} .section-break{display:flex;flex-wrap:wrap;gap:8px 16px;margin-bottom:10px}
      .column-break{flex:1 1 180px;min-width:0;overflow-wrap:anywhere}
      .data-field{color:#51617a;margin-bottom:8px}.value{color:#101c2c;font-weight:550}
      table{border-collapse:collapse;width:100%;font-size:12px;overflow-wrap:normal}
      .column-break:has(table){overflow:auto;flex-basis:100%}
      th,td{padding:5px;border:1px solid #ccd6e3;vertical-align:top}th{background:#edf3fc}
      .text-right{text-align:right}.text-center{text-align:center}p{margin:4px 0}
    </style></head><body>${body}</body></html>`
}

function RequestOriginal({ data }: { data: ChangeRequest }) {
  return <article className="original-request">
    <h4>{data.title}</h4><p>#{data.id} · {data.status}</p><p>{data.summary}</p>
    <h4>처리 항목</h4>{data.actions.map((a,i) => <p key={i}>{a.label}</p>)}
    {data.evidence?.document && <p>근거 문서 · {data.evidence.document.doc_no}</p>}
    {data.decision_reason && <p>처리 사유 · {data.decision_reason}</p>}
  </article>
}

export default function OriginalPreview({ question, lot, doc, source, initialNumber, split, onBack }: Props) {
  const [number, setNumber] = useState(initialNumber && doc.numbers.includes(initialNumber) ? initialNumber : doc.numbers[0])
  const [content, setContent] = useState<Content>()
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const [page, setPage] = useState(1)
  const [zoom, setZoom] = useState(100)
  const [overlay, setOverlay] = useState(false)
  const wide = split?.wide ?? overlay
  const canvas = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    let task: PDFDocumentLoadingTask | undefined
    let imageUrl: string | undefined
    async function load(): Promise<Content> {
      if (doc.kind === 'change_request' && (source === 'live' || source === 'replay')) {
        const request = (await listChangeRequests()).find(c => '#' + c.id === number && c.target === 'Batch/' + lot)
        if (!request) throw new Error('연결된 변경 요청을 찾지 못했습니다.')
        return { request }
      }
      const url = originalUrl(lot, doc, number, source)
      const options: RequestInit = {
        signal: AbortSignal.any([signal, AbortSignal.timeout(20000)]), cache: 'no-store',
      }
      // 저장본은 originalUrl에서 허용한 동봉 PDF만 세션 정보 없이 읽는다.
      const res = source === 'live'
        ? await apiFetch(url, options)
        : await fetch(url, { ...options, mode: 'same-origin', credentials: 'omit', redirect: 'error' })
      if (!res.ok) throw new Error(res.status === 404 ? '원본 문서를 찾지 못했습니다.' :
        res.status === 410 ? '삭제되었거나 보관 기간이 지난 원본입니다.' :
        res.status === 415 ? '이 파일 형식은 미리보기를 지원하지 않습니다.' : '원본을 불러오지 못했습니다. 연결과 열람 권한을 확인해 주세요.')
      const type = res.headers.get('content-type')?.split(';')[0]
      if (type === 'application/json') {
        const data = await res.json()
        if (typeof data.print === 'string') return { print: data.print }
      }
      if (type === 'image/jpeg' || type === 'image/png') {
        const blob = await res.blob()
        signal.throwIfAborted()
        imageUrl = URL.createObjectURL(blob)
        return { image: imageUrl }
      }
      if (type !== 'application/pdf') throw new Error('지원하는 원본 형식이 아닙니다.')
      const [pdfjs, data] = await Promise.all([import('pdfjs-dist/legacy/build/pdf.mjs'), res.arrayBuffer()])
      signal.throwIfAborted()
      pdfjs.GlobalWorkerOptions.workerSrc = workerUrl
      task = pdfjs.getDocument({ data, useSystemFonts: true })
      try {
        return { pdf: await task.promise }
      } catch {
        throw new Error('PDF를 열 수 없습니다. 파일 손상이나 암호 설정을 확인해 주세요.')
      }
    }
    load().then(result => { if (!signal.aborted) setContent(result) })
      .catch(e => { if (!signal.aborted) setError(e.name === 'Error' ? e.message : '원본을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.') })
    return () => {
      controller.abort()
      void task?.destroy()
      if (imageUrl) URL.revokeObjectURL(imageUrl)
    }
  }, [lot, doc, number, source, retry])

  const pdf = content && 'pdf' in content ? content.pdf : undefined
  useEffect(() => {
    if (!pdf) return
    let render: RenderTask | undefined
    let active = true
    pdf.getPage(page).then(async p => {
      if (!active || !canvas.current) return
      const { width, height } = p.getViewport({ scale: 1 })
      const view = p.getViewport({ scale: Math.min(1750 / width, 3000 / height) })
      const el = canvas.current
      el.width = Math.ceil(view.width)
      el.height = Math.ceil(view.height)
      render = p.render({ canvas: el, viewport: view })
      await render.promise
    }).catch(() => { if (active) setError('이 페이지를 표시할 수 없습니다.') })
    return () => { active = false; render?.cancel() }
  }, [pdf, page])

  function reset() {
    setContent(undefined)
    setError('')
    setPage(1)
    setZoom(100)
  }
  return <section className={'original-view' + (!split && overlay ? ' original-wide' : '')} aria-label="원본 문서">
    <div className="original-top">
      <button onClick={onBack}>← 문서 상세</button>
      <button onClick={split?.toggle ?? (() => setOverlay(!overlay))} aria-pressed={wide}>{wide ? '기본 너비' : '넓게 보기'}</button>
    </div>
    <strong>{doc.label}{content && 'print' in content && ' · ERP 인쇄본'}</strong>
    {doc.numbers.length > 1 ? <select aria-label="원본 전표 선택" value={number} onChange={e => { reset(); setNumber(e.target.value) }}>
      {doc.numbers.map(n => <option key={n}>{n}</option>)}
    </select> : <small>{number}</small>}
    {question?.(number)}
    {error ? <div role="alert"><p>{error}</p><button onClick={() => { reset(); setRetry(v => v + 1) }}>다시 시도</button></div> :
      !content ? <p role="status">원본을 불러오는 중…</p> : <>
        {!('request' in content) && <div className="original-tools">
          <button aria-label="축소" disabled={zoom <= 50} onClick={() => setZoom(zoom - 25)}>−</button>
          <button aria-label="기본 배율" onClick={() => setZoom(100)}>{zoom}%</button>
          <button aria-label="확대" disabled={zoom >= 350} onClick={() => setZoom(zoom + 25)}>＋</button>
          {pdf?.numPages === 1 && <span className="single-page">1 / 1쪽</span>}
          {pdf && pdf.numPages > 1 && <><button aria-label="이전 쪽" disabled={page === 1} onClick={() => setPage(page - 1)}>‹</button>
            <span>{page} / {pdf.numPages}</span>
            <button aria-label="다음 쪽" disabled={page === pdf.numPages} onClick={() => setPage(page + 1)}>›</button></>}
        </div>}
        <div className="original-surface" key={page}>
          {pdf && <canvas ref={canvas} style={{ width: zoom + '%' }} aria-label={number + ' ' + page + '쪽'} />}
          {'image' in content && <img style={{ width: zoom + '%' }} src={content.image} alt={number}
            onError={() => setError('이미지를 표시할 수 없습니다.')} />}
          {'print' in content && <iframe title="ERP 원본 인쇄본" sandbox="" srcDoc={printPage(content.print, zoom)} />}
          {'request' in content && <RequestOriginal data={content.request} />}
        </div>
      </>}
  </section>
}
