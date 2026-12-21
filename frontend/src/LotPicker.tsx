import { lotStatus } from './lotStatus'
import { useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { LOT_LIMIT, lotDirectory, REPLAY, type Lot } from './api'
import Icon from './Icon'
import './lot-picker.css'

type Props = {
  current: string
  onSelect: (lot: string) => void
  label?: string
}

const normalize = (value: string) => value.replace(/[\s_-]/g, '').toLowerCase()

export default function LotPicker({ current, onSelect, label = 'LOT 찾기' }: Props) {
  const [open, setOpen] = useState(false)
  const trigger = useRef<HTMLButtonElement>(null)
  const dismiss = () => {
    setOpen(false)
    requestAnimationFrame(() => trigger.current?.focus({preventScroll: true}))
  }
  return <>
    <button ref={trigger} type="button" className="find-lot" aria-haspopup="dialog" onClick={() => setOpen(true)}>
      <Icon name="search" size={16} />{label}
    </button>
    {open && createPortal(<LotDialog current={current} onSelect={onSelect} close={dismiss} />, document.body)}
  </>
}

function LotDialog({ current, onSelect, close }: Props & { close: () => void }) {
  const modal = useRef<HTMLDialogElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const title = useId()
  const [items, setItems] = useState<Lot[]>([])
  const [limited, setLimited] = useState(false)
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [refresh, setRefresh] = useState(0)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('전체')

  useEffect(() => {
    const dialog = modal.current!
    dialog.showModal()
    input.current?.focus()
    return () => dialog.close()
  }, [])

  useEffect(() => {
    const abort = new AbortController()
    const signal = AbortSignal.any([abort.signal, AbortSignal.timeout(8000)])
    lotDirectory(signal).then(({ items, limited }) => {
      if (abort.signal.aborted) return
      setItems(items)
      setLimited(limited)
      setState('ready')
    }).catch(() => { if (!abort.signal.aborted) setState('error') })
    return () => abort.abort()
  }, [refresh])

  const matches = items.filter(item =>
    (filter === '전체' || filter === lotStatus(item.disabled)) &&
    [item.batch_no, item.item_code].some(value => normalize(value).includes(normalize(query)))
  ).sort((a, b) => Number(b.batch_no === current) - Number(a.batch_no === current) ||
    b.batch_no.localeCompare(a.batch_no, 'ko', { numeric: true }))
  const choose = (item: Lot) => {
    close()
    onSelect(item.batch_no)
  }
  return <dialog className="lot-dialog" ref={modal} aria-labelledby={title} onCancel={close}
    onClick={e => { if (e.target === e.currentTarget) close() }}>
    <div className="lot-content">
      <header>
        <div><h2 id={title}>자재 묶음(LOT) 찾기</h2><p>ERP의 사용 중지 설정을 표시합니다. 검사 결과는 흐름도에서 확인하세요.</p></div>
        <button type="button" className="lot-close" aria-label="닫기" onClick={close}>×</button>
      </header>
      <label className="lot-search"><Icon name="search" />
        <input type="search" ref={input} aria-label="LOT 번호 또는 품목 코드" placeholder="자재 번호나 품목 코드의 일부 입력" value={query}
          onChange={e => setQuery(e.target.value)}
          onKeyDown={e => {
            if (e.nativeEvent.isComposing) return
            if (e.key === 'Escape') {
              e.preventDefault()
              close()
            }
            if (e.key === 'Enter' && matches.length === 1) {
              e.preventDefault()
              choose(matches[0])
            }
            if (e.key === 'ArrowDown') {
              e.preventDefault()
              modal.current?.querySelector<HTMLButtonElement>('.lot-choice')?.focus()
            }
          }} />
      </label>
      <div className="lot-tabs">
        {['전체', lotStatus(false), lotStatus(true)].map(name => <button key={name} type="button" aria-pressed={filter === name}
          onClick={() => setFilter(name)}>{name}</button>)}
        <span role="status">{state === 'ready' && matches.length + '개'}</span>
      </div>
      {state === 'loading' && <p role="status">목록을 불러오는 중…</p>}
      {state === 'error' && <div role="alert">LOT 목록을 불러오지 못했어요.
        <button className="link inline" onClick={() => { setState('loading'); setRefresh(n => n + 1) }}>다시 시도</button>
      </div>}
      {state === 'ready' && !matches.length && <p>일치하는 LOT가 없어요.
        <button className="link inline" onClick={() => { setFilter('전체'); setQuery(''); input.current?.focus() }}>전체 보기</button>
      </p>}
      <div className="lot-results" key={query + filter}>
        {matches.map(item => <button type="button" key={item.batch_no} className="lot-choice" onClick={() => choose(item)}
          onKeyDown={e => {
            if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
            e.preventDefault()
            const target = e.key === 'ArrowUp' ? e.currentTarget.previousElementSibling ?? input.current : e.currentTarget.nextElementSibling
            if (target instanceof HTMLElement) target.focus()
          }}>
          <span><b>{item.batch_no}</b>{item.batch_no === current && <small>현재 선택</small>}
            <span className="lot-meta">{item.item_code}{item.qty != null && ' · 재고 ' + item.qty.toLocaleString('ko-KR')}</span></span>
          <span className={item.disabled ? 'pill red' : 'pill gray'}>{lotStatus(item.disabled)}</span>
          <Icon name="arrow" size={16} />
        </button>)}
      </div>
      <footer>{REPLAY ? '시연 재생에 저장된 LOT만 표시합니다.' : limited ? '상태별 최대 ' + LOT_LIMIT + '개를 표시합니다. 목록 밖의 번호는 업무 흐름에서 직접 조회하세요.' : 'ERPNext에서 읽은 목록입니다. 선택해도 ERP 데이터는 바뀌지 않습니다.'}</footer>
    </div>
  </dialog>
}
