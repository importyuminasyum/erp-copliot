import { useLayoutEffect, useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'

const STORAGE_KEY = 'erp-copilot.flow.inspector-width'
const GUTTER = 20
const MIN_BOARD = 340
const MIN_PANEL = 238

export type PreviewSplit = { wide: boolean; toggle: () => void }

function loadWidth() {
  try {
    const value = Number(localStorage.getItem(STORAGE_KEY))
    return Number.isFinite(value) && value >= MIN_PANEL ? value : null
  } catch { return null }
}

function saveWidth(value: number | null) {
  try {
    if (value === null) localStorage.removeItem(STORAGE_KEY)
    else localStorage.setItem(STORAGE_KEY, String(value))
  } catch { /* 저장 공간이 차단된 경우 현재 화면에서만 적용한다. */ }
}

export function useFlowSplit(preview: boolean) {
  const grid = useRef<HTMLDivElement>(null)
  const drag = useRef<{ pointer: number; x: number; start: number; last: number } | null>(null)
  const [bounds, setBounds] = useState({ total: 0, viewport: 0 })
  const [preferred, setPreferred] = useState(loadWidth)
  const [expanded, setExpanded] = useState(false)
  const [dragging, setDragging] = useState(false)

  useLayoutEffect(() => {
    const element = grid.current!
    const measure = () => {
      const total = element.clientWidth
      const viewport = window.innerWidth
      setBounds(prev => prev.total === total && prev.viewport === viewport ? prev : { total, viewport })
    }
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    window.addEventListener('resize', measure)
    measure()
    return () => { observer.disconnect(); window.removeEventListener('resize', measure) }
  }, [])

  useLayoutEffect(() => {
    if (!preview) setExpanded(false)
  }, [preview])

  const enabled = bounds.viewport >= 680
  const max = Math.max(MIN_PANEL, bounds.total - GUTTER - MIN_BOARD)
  const limit = (px: number) => Math.round(Math.min(max, Math.max(MIN_PANEL, px)))
  const standard = bounds.viewport <= 1060 ? Math.min(276, bounds.viewport * 0.26)
    : Math.min(340, Math.max(276, bounds.viewport * 0.214))
  const width = limit(expanded && preview ? max : preferred ?? standard)

  const apply = (value: number | null) => {
    setExpanded(false)
    setPreferred(value)
    saveWidth(value)
  }
  const startDrag = (e: PointerEvent<HTMLDivElement>) => {
    if (!e.isPrimary || e.button !== 0) return
    e.currentTarget.setPointerCapture(e.pointerId)
    drag.current = { pointer: e.pointerId, x: e.clientX, start: width, last: width }
    setDragging(true)
  }
  const move = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current
    if (!d || d.pointer !== e.pointerId) return
    const next = limit(d.start + d.x - e.clientX)
    if (next === d.last) return
    d.last = next
    setExpanded(false)
    setPreferred(next)
  }
  const finish = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current
    if (!d || d.pointer !== e.pointerId) return
    if (d.last !== d.start) saveWidth(d.last)
    drag.current = null
    setDragging(false)
  }
  const keyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.shiftKey ? 64 : 16
    switch (e.key) {
      case 'ArrowLeft': apply(limit(width + step)); break
      case 'ArrowRight': apply(limit(width - step)); break
      case 'Home': apply(MIN_PANEL); break
      case 'End': apply(max); break
      case 'Enter': apply(null); break
      default: return
    }
    e.preventDefault()
  }
  const previewSplit: PreviewSplit | undefined = enabled ? {
    wide: width === max,
    toggle: () => {
      if (width === max && limit(preferred ?? standard) === max) apply(null)
      else setExpanded(width !== max)
    },
  } : undefined

  return {
    grid, previewSplit,
    style: enabled ? { gridTemplateColumns: 'minmax(0,1fr) ' + GUTTER + 'px ' + width + 'px' } : undefined,
    divider: <div role="separator" tabIndex={0} aria-orientation="vertical"
      aria-label="상세 패널 너비" aria-controls="flow-inspector"
      aria-valuemin={MIN_PANEL} aria-valuemax={max} aria-valuenow={width} aria-valuetext={width + '픽셀'}
      title="좌우로 드래그하거나 방향키로 너비 조절 · 두 번 클릭하면 초기화"
      className={'flow-divider' + (dragging ? ' dragging' : '')}
      onPointerDown={startDrag} onPointerMove={move} onPointerUp={finish}
      onPointerCancel={finish} onLostPointerCapture={finish}
      onDoubleClick={() => apply(null)} onKeyDown={keyDown}>
      <span aria-hidden="true" data-size={width + ' px'}><svg viewBox="0 0 18 18" width="18" height="18" fill="none" stroke="currentColor"
        strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="m6.5 5-4 4 4 4m5-8 4 4-4 4" />
      </svg></span>
    </div>,
  }
}
