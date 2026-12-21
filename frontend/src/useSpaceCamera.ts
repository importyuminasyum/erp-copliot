import { useLayoutEffect, useRef, useState, type PointerEvent } from 'react'
import { home, type View } from './spaceProjection'
const clamp = (n: number, a: number, b: number) => Math.max(a, Math.min(b, n))

export function useCamera() {
  const frame = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ width: 840, height: 480 })
  const [view, setView] = useState(home)
  const [pan, setPan] = useState(false)
  const drag = useRef<{ x: number; y: number; start: View; pan: boolean; id: number } | null>(null)
  const moved = useRef(false)
  const zoom = (factor: number) => setView(v => ({ ...v, zoom: clamp(v.zoom * factor, .55, 4) }))
  useLayoutEffect(() => {
    const el = frame.current!
    const observer = new ResizeObserver(() => setSize({ width: el.clientWidth, height: el.clientHeight }))
    observer.observe(el)
    const wheel = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey) return
      e.preventDefault()
      zoom(Math.exp(-clamp(e.deltaY, -150, 150) * .002))
    }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => { observer.disconnect(); el.removeEventListener('wheel', wheel) }
  }, [])
  const start = (e: PointerEvent<SVGSVGElement>) => {
    if (!e.isPrimary || e.button > 1) return
    moved.current = false
    drag.current = { x: e.clientX, y: e.clientY, start: view, pan: pan || e.shiftKey || e.button === 1, id: e.pointerId }
    const target = (e.target as Element).closest('[data-block]') ?? e.currentTarget
    target.setPointerCapture(e.pointerId)
  }
  const move = (e: PointerEvent<SVGSVGElement>) => {
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    const x = e.clientX - d.x, y = e.clientY - d.y
    if (!moved.current && Math.hypot(x,y) < 4) return
    moved.current = true
    const v = d.start
    setView(d.pan ? { ...v, dx: v.dx + x, dy: v.dy + y } :
      { ...v, yaw: v.yaw - x * .35, elevation: clamp(v.elevation + y * .22, 21, 75) })
  }
  const stop = () => { drag.current = null }
  return { frame, size, view, setView, pan, setPan, zoom, start, move, stop, moved }
}
