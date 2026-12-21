import { useEffect, useLayoutEffect, useMemo, useState } from 'react'
import { impactSequence, type impactStages } from './spaceImpact'

type Mode = 'idle' | 'playing' | 'paused' | 'done'
type State = { mode: Mode; index: number }
const media = '(prefers-reduced-motion: reduce)'
const idle: State = { mode: 'idle', index: 0 }
const start: State = { mode: 'playing', index: 0 }

export function useImpactPlayback(plan: ReturnType<typeof impactStages>, selected: string | null) {
  const steps = useMemo(() => impactSequence(plan, selected), [plan, selected])
  const [state, setState] = useState<State>(idle)
  const [hidden, setHidden] = useState(document.hidden)

  useLayoutEffect(() => {
    setState(steps.length && !window.matchMedia(media).matches ? start : idle)
  }, [steps])

  useEffect(() => {
    const motion = window.matchMedia(media)
    const visibility = () => setHidden(document.hidden)
    const reduce = () => { if (motion.matches) setState(idle) }
    document.addEventListener('visibilitychange', visibility)
    motion.addEventListener('change', reduce)
    return () => {
      document.removeEventListener('visibilitychange', visibility)
      motion.removeEventListener('change', reduce)
    }
  }, [])

  const { mode, index } = state
  const active = (mode === 'playing' || mode === 'paused') && !!steps[index]
  const step = active ? steps[index] : null
  const toggle = () => setState(mode === 'playing' ? { mode:'paused', index } :
    mode === 'paused' ? { mode:'playing', index } : start)
  // CSS 진행 막대와 이동하는 빛이 같은 시간을 쓴다. 매 프레임 그래프를 다시 계산하지 않는다.
  const advance = () => setState(s => {
    if (s.mode !== 'playing' || s.index !== index) return s
    return index+1 < steps.length ? { mode:'playing', index:index+1 } : { mode:'done', index }
  })
  const phase = (key: string, kind: 'ids' | 'wires') => {
    if (!step) return undefined
    const at = steps.findIndex(item => item[kind].includes(key))
    return at < 0 ? 'outside' : at < index ? 'past' : at === index ? 'current' : 'waiting'
  }
  return { steps, step, mode, index, paused: hidden || mode === 'paused', toggle, advance,
    stop: () => setState(idle), phase }
}
