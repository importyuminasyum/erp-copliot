import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import AccuracyView from './AccuracyView'
import Icon from './Icon'
import ChatView from './ChatView'
import CompareView from './CompareView'
import AgentView from './AgentView'
import ScanView from './ScanView'
import BomView from './BomView'
import DashboardView from './DashboardView'
import QualityView from './QualityView'
import ErrorBoundary from './ErrorBoundary'
import FlowView from './FlowView'
import { AuditView, RequestsView } from './RequestsView'
import InternalHome from './InternalHome'
import { COMPANY, DEFAULT_ITEM, DEFAULT_LOT, INTERNAL, currentUser, logout, REPLAY, listChangeRequests } from './api'
import { recordedAt, setReplay } from './replay'
import type { Source } from './types'

const ImpactView = lazy(() => import('./ImpactView'))

/** 주소 뒤 #/화면 으로 메뉴를 고른다. ERPNext 메뉴에서 바로 열 때도 이 주소를 쓴다. */
type Page = 'home' | 'impact' | 'flow' | 'quality' | 'bom' | 'chat' | 'agent' | 'compare' | 'scan' | 'requests' | 'audit' | 'accuracy'
const PAGES: Page[] = ['home', 'impact', 'flow', 'quality', 'bom', 'chat', 'agent', 'compare', 'scan', 'requests', 'audit', 'accuracy']
const ERP_URL = import.meta.env.VITE_ERP_URL ?? (INTERNAL ? '' : 'http://localhost:8080')

/** 개발용 영역 색: 어느 기능(영역)의 어느 파일인지 화면에서 바로 보이게. 시연 땐 왼쪽 아래 스위치로 끔 */
type Area = 'home' | 'viz' | 'agent' | 'approve' | 'eval'
const AREAS: Record<Area, { name: string; color: string }> = {
  home: { name: '홈', color: '회색' },
  viz: { name: '시각화', color: '파랑' },
  agent: { name: 'AI 에이전트', color: '보라' },
  approve: { name: '승인·기록', color: '주황' },
  eval: { name: '평가', color: '초록' },
}
const META: Record<Page, { area: Area; file: string; api: string }> = {
  quality: { area: 'viz', file: 'QualityView.tsx', api: 'GET /quality/inspections' },
  home: { area: 'home', file: 'DashboardView.tsx', api: 'GET /change-requests, /batches?disabled=true, /audit-logs, /eval/results' },
  impact: { area: 'viz', file: 'ImpactView.tsx', api: 'GET /batches/{lot}/impact' },
  flow: { area: 'viz', file: 'FlowView.tsx', api: 'GET /batches/{lot}/flow · backend/app/flow/' },
  bom: { area: 'viz', file: 'BomView.tsx', api: 'GET /boms/{item}' },
  chat: { area: 'agent', file: 'ChatView.tsx', api: 'POST /agent/chat' },
  scan: { area: 'agent', file: 'ScanView.tsx', api: 'POST /agent/scan' },
  compare: { area: 'agent', file: 'CompareView.tsx', api: 'POST /agent/compare' },
  agent: { area: 'agent', file: 'AgentView.tsx', api: 'POST /agent/runs · backend/app/agent/' },
  requests: { area: 'approve', file: 'RequestsView.tsx', api: 'GET /change-requests · POST …/approve' },
  audit: { area: 'approve', file: 'RequestsView.tsx (AuditView)', api: 'GET /audit-logs' },
  accuracy: { area: 'eval', file: 'AccuracyView.tsx', api: 'GET /eval/results, /eval/history · scripts/evaluate.py' },
}
const devColorsDefault = (import.meta.env.VITE_DEV_COLORS ?? 'off') === 'on'
const readDevColors = () => {
  try { const v = localStorage.getItem('dev-colors'); return v === null ? devColorsDefault : v === 'on' } catch { return devColorsDefault }
}

function readHash(): { page: Page; semiconductor: boolean; lot?: string; item?: string; run?: string; node?: string; doc?: string; requestId?: number; filter?: 'pending' | 'applied' } {
  if (!INTERNAL && /^#\/?semiconductor(?:\?|$)/.test(location.hash)) {
    history.replaceState(history.state, '', '#/flow?scenario=semiconductor')
  }
  const [path, query] = window.location.hash.replace(/^#\/?/, '').split('?')
  const page = (PAGES.includes(path as Page) ? path : 'home') as Page
  const params = new URLSearchParams(query)
  const lot = params.get('lot') ?? undefined
  const run = params.get('run') ?? ''
  const id = Number(params.get('id'))
  const requestId = Number.isSafeInteger(id) && id > 0 ? id : undefined
  const status = params.get('filter')
  const filter = status === 'pending' || status === 'applied' ? status : undefined
  const restricted = INTERNAL && (page === 'accuracy' || (page === 'audit' && !currentUser()?.can_audit))
  const semiconductor = !INTERNAL && page === 'flow' && params.get('scenario') === 'semiconductor'
  return { semiconductor, page: restricted ? 'home' : page, lot, item: params.get('item') || undefined, doc: params.get('doc') || undefined, node: params.get('node') ?? undefined, requestId, filter, run: /^[a-f0-9]{12}$/.test(run) ? run : undefined }
}

export default function App() {
  const menu = useRef<HTMLDialogElement>(null)
  const [route, setRoute] = useState(readHash)
  const [batch, setBatch] = useState(route.lot ?? DEFAULT_LOT)
  const [source, setSource] = useState<Source | null>(null)
  const [pending, setPending] = useState(0)
  const [dev, setDev] = useState(() => !INTERNAL && readDevColors())
  const toggleDev = () => setDev((d) => { try { localStorage.setItem('dev-colors', d ? 'off' : 'on') } catch { /* 무시 */ } return !d })
  const meta = META[route.page]

  useEffect(() => {
    const on = () => {
      const r = readHash()
      menu.current?.close()
      setRoute(r)
      if (r.lot) setBatch(r.lot)
      setSource(null)
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])

  const refreshPending = useCallback(() => {
    listChangeRequests().then((l) => setPending(l.filter((c) => c.status === '대기').length)).catch(() => {})
  }, [])
  useEffect(() => { refreshPending() }, [refreshPending, route.page])

  const go = (page: Page, lot?: string) => { window.location.hash = `/${page}${lot ? `?lot=${encodeURIComponent(lot)}` : ''}` }
  const openLot = (lot: string) => go('impact', lot)
  const isViz = route.page === 'impact' || route.page === 'flow' || route.page === 'bom'

  const item = (page: Page, label: string, extra?: React.ReactNode) => (
    <button className={`${route.page === page ? 'on' : ''} area-${META[page].area}`} aria-current={route.page === page ? 'page' : undefined}
      onClick={() => {
        menu.current?.close()
        if (page !== route.page || route.semiconductor || (page === 'agent' && route.run) || (page === 'requests' && (route.requestId || route.filter))) {
          const activeLot = route.page === 'chat' ? window.history.state?.chatLot ?? batch : batch
          go(page, ['home', 'chat', 'flow', 'impact'].includes(page) ? activeLot : undefined)
        }
      }}>
      <Icon name={page} />
      {label}{extra}
    </button>
  )
  const group = (area: Area, label?: string) => <p className={`group area-${area}`}><i className="area-dot" />{label ?? AREAS[area].name}</p>

  const sidebar = (
      <aside className="side">
        <div className="brand">
          <span className="logo" aria-hidden="true"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round"><path d="M12 2 2 7l10 5 10-5zM2 12l10 5 10-5M2 17l10 5 10-5" /></svg></span>
          <div><strong>ERP Copilot</strong><small>{COMPANY}</small></div>
        </div>
        <nav aria-label="주 메뉴">
          {item('home', '업무 홈')}
          {group('viz')}
          {item('flow', '업무 흐름과 영향 범위')}
          {item('impact', '영향 연결')}
          {item('quality', '공급사 품질 이력')}
          {item('bom', 'BOM 트리')}
          {group('agent')}
          {item('chat', '에이전트 채팅')}
          {item('agent', '성적서 검사')}
          {!REPLAY && item('compare', '구매 문서 대조')}
          {!REPLAY && item('scan', '스캔 문서 검토')}
          {group('approve')}
          {item('requests', '변경 요청', pending > 0 ? <span className="count">{pending}</span> : null)}
          {(!INTERNAL || currentUser()?.can_audit) && item('audit', '감사 기록')}
          {!INTERNAL && group('eval')}
          {!INTERNAL && item('accuracy', 'AI 정확도')}
        </nav>
        {isViz && source && (
          <span className={`badge ${source}`} title={source === 'live' ? '백엔드를 거쳐 ERPNext에서 읽음' : source === 'replay' ? '녹화한 실제 결과' : '백엔드에 연결되지 않아 저장된 예시를 보여 줌'}>
            <i />{source === 'live' ? 'ERPNext 실시간' : source === 'replay' ? '시연 재생' : '예시 데이터'}
          </span>
        )}
        {INTERNAL ? <button className="dev-toggle" onClick={logout}>{currentUser()?.name} · 로그아웃</button> : <>
        <button className={`dev-toggle ${REPLAY ? 'replay-on' : ''}`} onClick={() => setReplay(!REPLAY)}
          title="시연 중 ERPNext·백엔드·LLM이 멈추면 켜기: 녹화한 실제 결과를 같은 흐름으로 보여 줌 (ERP는 안 바뀜)">
          시연 재생 {REPLAY ? '켜짐' : '꺼짐'}
        </button>
        <button className="dev-toggle" onClick={toggleDev} title="개발할 때 영역별 색과 파일 이름 표시. 시연 땐 끄기">
          개발 색상 {dev ? '켜짐' : '꺼짐'}
        </button>
        </>}
        {ERP_URL && <a className="erp-link" href={`${ERP_URL}/desk/erp-copilot`} target="_blank" rel="noreferrer">ERPNext에서 열기 ↗</a>}
      </aside>
  )

  return (
    <div className={`shell ${dev ? 'dev-colors' : ''}`}>
      {sidebar}
      <div className="mobile-top">
        <button aria-label="메뉴 열기" aria-haspopup="dialog" onClick={() => menu.current?.showModal()}>☰</button>
        <strong>ERP Copilot</strong>
        {isViz && source && <small>{source === 'live' ? 'ERPNext 실시간' : source === 'mock' ? '예시 데이터' : '시연 재생'}</small>}
      </div>
      <dialog className="menu-dialog" aria-label="페이지 이동" ref={menu} onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close() }}>
        <button className="close-menu" aria-label="메뉴 닫기" onClick={() => menu.current?.close()}>×</button>
        {sidebar}
      </dialog>
      <div className={`main area-${meta.area}`}>
        {dev && (
          <div className="dev-bar">
            <span className="dev-area"><i className="area-dot" />{AREAS[meta.area].name}</span>
            <span className="mono">frontend/src/{meta.file}</span>
            <span className="mono muted">{meta.api}</span>
          </div>
        )}
        {REPLAY && (
          <div className="replay-bar">
            ▶ 시연 재생 모드 — {recordedAt}에 녹화한 실제 실행 결과를 다시 보여 주는 중이에요. ERPNext는 바뀌지 않아요.
            <button className="link inline" onClick={() => setReplay(false)}>끄기</button>
          </div>
        )}
        <main><ErrorBoundary resetKey={route.page}>
          {route.page === 'home' && INTERNAL && <InternalHome batch={batch} onRefresh={refreshPending} />}
          {route.page === 'home' && !INTERNAL && <DashboardView go={go} batch={batch} onRefresh={refreshPending} />}
          {route.page === 'quality' && <QualityView go={go} />}
          {route.page === 'impact' && <Suspense fallback={<p role="status">영향 연결을 준비하는 중…</p>}>
            <ImpactView batch={batch} initialNode={route.node} onBatch={(b) => go('impact', b)} onSource={setSource} />
          </Suspense>}
          {route.page === 'flow' && <FlowView key={route.semiconductor ? 'demo' : 'erp'} semiconductor={route.semiconductor} initialDoc={route.doc} initialNode={route.node} batch={batch} onBatch={(b) => go('flow', b)} onSource={setSource} />}
          {route.page === 'bom' && <BomView item={route.item ?? DEFAULT_ITEM} onSource={setSource} onLot={openLot} />}
          {route.page === 'chat' && <ChatView key={route.run ?? batch} batch={batch} run={route.run} />}
          {route.page === 'scan' && <ScanView />}
          {route.page === 'compare' && <CompareView key={location.hash} />}
          {route.page === 'agent' && <AgentView key={route.run} initialRun={route.run} onOpenLot={openLot} onChange={refreshPending} />}
          {route.page === 'requests' && <RequestsView key={route.filter ?? 'all'} filter={route.filter} initialId={route.requestId} onOpenLot={openLot} onChange={refreshPending} />}
          {route.page === 'audit' && <AuditView />}
          {route.page === 'accuracy' && <AccuracyView />}
        </ErrorBoundary></main>
      </div>
    </div>
  )
}
