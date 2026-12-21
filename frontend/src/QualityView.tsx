import { useEffect, useMemo, useState } from 'react'
import { qualityInspections, type Inspection } from './api'

type Go = (page: 'impact', lot?: string) => void

// 공급사 색: 범주 1·2번 (검증: CVD ΔE 26.6, 주황은 대비 2.9:1이라 선 끝 이름표 + 아래 표로 보완)
const SERIES = ['#257de0', '#f47230']
const W = 960, H = 330, PAD = { l: 56, r: 150, t: 34, b: 36 }

/** 공급사·품목별 입고 검사 이력. ERPNext Quality Inspection을 그대로 읽어 정리한다. */
export default function QualityView({ go }: { go: Go }) {
  const [rows, setRows] = useState<Inspection[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [item, setItem] = useState('백래시')
  const [hover, setHover] = useState<Inspection | null>(null)

  useEffect(() => { qualityInspections().then(setRows).catch((e) => setErr(e.message)) }, [])

  const specs = useMemo(() => [...new Set((rows ?? []).map((r) => r.spec?.replace(/\s*\(.*\)/, '') ?? ''))].filter(Boolean), [rows])
  const shown = (rows ?? []).filter((r) => (r.spec ?? '').startsWith(item))
  const suppliers = [...new Set(shown.map((r) => r.supplier ?? '-'))]

  const total = rows?.length ?? 0
  const rejected = rows?.filter((r) => r.result === '불합격').length ?? 0
  const later = rows?.filter((r) => r.blocked_after_receipt).length ?? 0

  const table = useMemo(() => {
    const m = new Map<string, { supplier: string; items: Set<string>; n: number; bad: number; later: number; last?: Inspection }>()
    for (const r of rows ?? []) {
      const k = r.supplier ?? '-'
      const e = m.get(k) ?? { supplier: k, items: new Set(), n: 0, bad: 0, later: 0 }
      e.items.add(r.item_code); e.n++
      if (r.result === '불합격') e.bad++
      if (r.blocked_after_receipt) e.later++
      e.last = r
      m.set(k, e)
    }
    return [...m.values()].sort((a, b) => b.bad + b.later - (a.bad + a.later))
  }, [rows])

  return (
    <section className="view scroll">
      <div className="toolbar">
        <div>
          <h2>공급사 품질 이력</h2>
          <p className="muted">ERPNext 입고 검사 기록을 공급사·품목별로 모았어요. 모든 회사와 수치는 가상이에요.</p>
        </div>
      </div>
      {err && <p className="error">백엔드에 연결할 수 없어요: {err}</p>}
      {rows && rows.length === 0 && <p className="muted">입고 검사 기록이 없어요. <code>python erp/seed/seed_erpnext.py --history</code> 로 6개월 이력을 넣을 수 있어요.</p>}

      {rows && rows.length > 0 && <>
        <div className="kpis">
          <div className="kpi"><span>입고 검사</span><b>{total}</b><small>건 · {table.length}개 공급사</small></div>
          <div className={`kpi ${rejected ? 'warn' : ''}`}><span>입고 불합격</span><b>{rejected}</b><small>건 · {Math.round((rejected / total) * 100)}% · 입고 보류</small></div>
          <div className={`kpi ${later ? 'bad' : ''}`}><span>입고 후 사용 중지</span><b>{later}</b><small>건 · 입고 검사는 합격했지만 나중에 막힘</small></div>
          <div className="kpi"><span>기간</span><b className="small-b">{rows[0].date?.slice(0, 7)} ~ {rows[rows.length - 1].date?.slice(0, 7)}</b><small>입고일 기준</small></div>
        </div>

        <div className="panel">
          <div className="chart-head">
            <h3>{item} 측정값 추이</h3>
            <div className="seg">{specs.map((s) => <button key={s} className={s === item ? 'on' : ''} onClick={() => setItem(s)}>{s}</button>)}</div>
          </div>
          <Chart rows={shown} suppliers={suppliers} hover={hover} setHover={setHover} />
          <p className="muted small">점 하나가 입고 LOT 하나예요. 점선은 상한 기준. 빨간 테두리는 입고 불합격, 검은 테두리는 입고 후 사용 중지된 LOT.</p>
        </div>

        <div className="panel">
          <h3>공급사별</h3>
          <table className="tbl">
            <thead><tr><th>공급사</th><th>품목</th><th className="num">검사 LOT</th><th className="num">입고 불합격</th><th className="num">불합격률</th><th className="num">입고 후 중지</th><th>최근 검사</th></tr></thead>
            <tbody>{table.map((t) => (
              <tr key={t.supplier}>
                <td><b>{t.supplier}</b></td><td>{[...t.items].join(', ')}</td><td className="num">{t.n}</td>
                <td className="num">{t.bad}</td><td className="num">{Math.round((t.bad / t.n) * 100)}%</td><td className="num">{t.later}</td>
                <td className="muted small">{t.last?.date} · {t.last?.lot} · {t.last?.value} / 상한 {t.last?.limit}</td>
              </tr>))}
            </tbody>
          </table>
        </div>

        <div className="panel">
          <h3>입고 검사 기록 <span className="muted small">최근 순 · {total}건</span></h3>
          <table className="tbl">
            <thead><tr><th>입고일</th><th>공급사</th><th>품목</th><th>LOT</th><th>검사 항목</th><th className="num">측정값</th><th className="num">상한</th><th>결과</th></tr></thead>
            <tbody>{[...rows].reverse().map((r) => (
              <tr key={r.inspection}>
                <td className="nowrap">{r.date}</td><td>{r.supplier}</td><td>{r.item_code}</td>
                <td>{r.lot && r.item_code.startsWith('RD') ? <button className="link inline" onClick={() => go('impact', r.lot!)}>{r.lot}</button> : r.lot ?? '-'}</td>
                <td>{r.spec}</td><td className="num">{r.value}</td><td className="num">{r.limit}</td>
                <td>{r.result === '불합격' ? <span className="pill red">불합격 · 입고 보류</span>
                  : r.blocked_after_receipt ? <span className="pill dark">합격 → 나중에 사용 중지</span>
                  : <span className="pill green">합격</span>}</td>
              </tr>))}
            </tbody>
          </table>
        </div>
      </>}
    </section>
  )
}

function Chart({ rows, suppliers, hover, setHover }: { rows: Inspection[]; suppliers: string[]; hover: Inspection | null; setHover: (r: Inspection | null) => void }) {
  if (!rows.length) return <p className="muted">이 항목의 기록이 없어요.</p>
  const t = (d: string) => new Date(d).getTime()
  const xs = rows.map((r) => t(r.date!)), x0 = Math.min(...xs), x1 = Math.max(...xs)
  const limit = rows.find((r) => r.limit != null)?.limit ?? null
  const vals = rows.map((r) => r.value ?? 0).concat(limit ?? [])
  const span = Math.max(...vals) - Math.min(...vals)
  const step = span > 1 ? 0.5 : span > 0.4 ? 0.2 : 0.1  // 눈금은 깔끔한 간격으로
  const y0 = Math.floor((Math.min(...vals) - step / 2) / step) * step, y1 = Math.ceil((Math.max(...vals) + step / 2) / step) * step
  const X = (d: string) => PAD.l + ((t(d) - x0) / (x1 - x0 || 1)) * (W - PAD.l - PAD.r)
  const Y = (v: number) => PAD.t + (1 - (v - y0) / (y1 - y0)) * (H - PAD.t - PAD.b)
  const ticks = Array.from({ length: Math.round((y1 - y0) / step) + 1 }, (_, i) => Math.round((y0 + step * i) * 100) / 100)
  const months = [...new Set(rows.map((r) => r.date!.slice(0, 7)))]
  const unit = rows[0].spec?.match(/\((.*)\)/)?.[1] ?? ''

  return (
    <div className="chart">
      {suppliers.length > 1 && (
        <div className="legend">{suppliers.map((s, i) => <span key={s}><i style={{ background: SERIES[i % SERIES.length] }} />{s}</span>)}</div>
      )}
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${rows[0].spec} 공급사별 추이 그래프 (아래 표에 같은 값)`}>
        {ticks.map((v) => <g key={v}><line x1={PAD.l} x2={W - PAD.r} y1={Y(v)} y2={Y(v)} className="grid" />
          <text x={PAD.l - 10} y={Y(v) + 4} className="axis" textAnchor="end">{v}</text></g>)}
        <text x={PAD.l - 44} y={PAD.t - 18} className="axis">단위: {unit}</text>
        {months.map((m) => <text key={m} x={X(`${m}-15`)} y={H - 10} className="axis" textAnchor="middle">{Number(m.slice(5))}월</text>)}
        {limit != null && <g>
          <line x1={PAD.l} x2={W - PAD.r} y1={Y(limit)} y2={Y(limit)} className="limit" />
          <text x={W - PAD.r + 8} y={Y(limit) + 4} className="axis">상한 {limit}</text>
        </g>}
        {suppliers.map((s, i) => {
          const pts = rows.filter((r) => (r.supplier ?? '-') === s && r.value != null)
          const c = SERIES[i % SERIES.length]
          const last = pts[pts.length - 1]
          return <g key={s}>
            <polyline points={pts.map((r) => `${X(r.date!)},${Y(r.value!)}`).join(' ')} fill="none" stroke={c} strokeWidth={2} strokeLinejoin="round" />
            {pts.map((r) => {
              const bad = r.result === '불합격', later = r.blocked_after_receipt
              return <g key={r.inspection}>
                <circle cx={X(r.date!)} cy={Y(r.value!)} r={bad || later ? 7 : 5} fill={c}
                  stroke={bad ? '#c0262d' : later ? '#191919' : 'var(--surface, #fff)'} strokeWidth={bad || later ? 3 : 2} />
                {(bad || later) && <text x={X(r.date!)} y={Y(r.value!) - 14} className="mark-label" textAnchor="middle">
                  {r.lot} {bad ? '불합격' : '나중에 중지'}</text>}
                <circle cx={X(r.date!)} cy={Y(r.value!)} r={14} fill="transparent"
                  onMouseEnter={() => setHover(r)} onMouseLeave={() => setHover(null)} />
              </g>
            })}
            {last && <text x={W - PAD.r + 8} y={Y(last.value!) + (i ? 18 : -6)} className="series-label">
              <tspan fill={c}>●</tspan> {s.replace('(가상)', '')}</text>}
          </g>
        })}
      </svg>
      {hover && (
        <div className="tip" style={{ left: `${(X(hover.date!) / W) * 100}%`, top: `${(Y(hover.value!) / H) * 100}%` }}>
          <b>{hover.lot ?? hover.inspection}</b> · {hover.supplier}<br />
          {hover.date} · {hover.spec} <b>{hover.value}</b> (상한 {hover.limit})<br />
          {hover.result === '불합격' ? '입고 불합격 · 입고 보류' : hover.blocked_after_receipt ? '입고 합격 → 나중에 사용 중지' : '입고 합격'}
        </div>
      )}
    </div>
  )
}
