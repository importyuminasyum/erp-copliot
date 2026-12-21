import { useEffect, useState } from 'react'
import { evalHistory, evalResults, evalValidation, type Validation, type EvalHistory } from './api'
import type { EvalResult } from './types'

const LAYOUT: Record<string, string> = { table: '표준 표', swapped: '열 순서가 다른 표', english: '영어 성적서', memo: '표 없는 메모' }

const names: Record<string, string> = { lot: 'LOT', doc: '문서 번호', backlash: '백래시', failed: '불합격 항목', verdict: '판정', evidence: '근거' }

function ValidationReport({ data }: { data: Validation }) {
  const sum = (key: 'total' | 'llm' | 'conflicts' | 'llm_danger') => data.groups.reduce((n, row) => n + row[key], 0)
  return <article className="panel validation-report">
    <div className="acc-head"><h3>전체 회귀 검증 · 가상 성적서 {sum('total')}건</h3><span className="muted small">{data.at}</span></div>
    <p className="muted small">{data.method} · 캐시 사용 및 규칙 대체 0건 · 건당 중앙값 {data.median}초</p>
    <div className="acc-big">
      <div><span>최종 판정 정답</span><b>{sum('llm')}<small> / {sum('total')}건</small></b></div>
      <div className={sum('llm_danger') ? 'bad' : 'good'}><span>위험한 오답</span><b>{sum('llm_danger')}<small>건</small></b></div>
      <div className={sum('conflicts') ? 'review' : ''}><span>AI·규칙 불일치</span><b>{sum('conflicts')}<small>건</small></b></div>
    </div>
    <div className="validation-table">
      <table className="tbl">
        <thead><tr><th>평가 양식</th><th>규칙 정답</th><th>교차 확인 정답</th><th>AI·규칙 불일치</th><th>교차 확인 총시간</th></tr></thead>
        <tbody>{data.groups.map(g => <tr key={g.title}>
          <td>{g.title}</td><td data-label="규칙 정답">{g.rules}/{g.total}{g.rules_danger > 0 && ' · 위험 ' + g.rules_danger + '건'}</td>
          <td data-label="교차 확인 정답">{g.llm}/{g.total}{g.llm_danger > 0 && ' · 위험 ' + g.llm_danger + '건'}</td><td data-label="AI·규칙 불일치">{g.conflicts}건</td><td data-label="교차 확인 총시간">{g.seconds}초</td>
        </tr>)}</tbody>
      </table>
    </div>
    <p className="muted small">판정이 맞아도 AI와 규칙이 다르면 사람이 확인합니다. 표 머리글·재측정 순서를 원문과 대조해 정리한 문서 {data.groups.reduce((n,g)=>n+(g.aligned ?? 0),0)}건 포함. 개발용 가상 문서 기준입니다.</p>
    {data.groups.some(g=>g.initial != null) && <p className="muted small">
      수정 전 첫 교차 확인 · {data.groups.filter(g=>g.initial != null).map(g=>g.title+' '+g.initial+'/'+g.total).join(' · ')}
      <br />위 표는 같은 문서를 수정 후 다시 평가한 결과입니다. 실제 공급사 문서와 스캔 인식은 별도 검증이 필요합니다.
    </p>}
    {data.issues.length > 0 && <details><summary>불일치와 오답 확인 · {data.issues.length}건</summary>
      {data.issues.map(x => <p key={x.method + x.case}>
        <b>{x.case} · {x.method === 'llm' ? '교차 확인' : '규칙'} · {x.verdict}</b> (정답 {x.expected}) · {x.note}
        <br />{[...x.conflicts, ...x.incorrect.map(k => (names[k] || k) + ' 오답')].join(' · ')}
      </p>)}
    </details>}
  </article>
}

export default function AccuracyView() {
  const [res, setRes] = useState<EvalResult[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [validation, setValidation] = useState<Validation | null>(null)
  const [validationError, setValidationError] = useState(false)
  useEffect(() => { evalValidation().then(setValidation).catch(() => setValidationError(true)) }, [])
  const [hist, setHist] = useState<EvalHistory[]>([])
  useEffect(() => { evalResults().then(setRes).catch((e) => setErr(e.message)); evalHistory().then(setHist).catch(() => {}) }, [])

  return (
    <section className="view scroll">
      <div className="toolbar"><div>
        <h2>AI 정확도</h2>
        <p className="muted">불합격 또는 판정 불가 문서를 합격으로 판단하면 <b>위험한 오답</b>으로 집계합니다.</p>
      </div></div>
      {validation && <ValidationReport data={validation} />}
      {validationError && <p role="alert" className="error">전체 회귀 검증 결과를 가져오지 못했습니다.</p>}
      <h3>기본 평가 기록 · 20건</h3>
      {err && <p className="error">{err}</p>}
      {res && res.length === 0 && (
        <div className="panel muted">아직 결과가 없어요. 터미널에서 <code>backend/.venv/bin/python scripts/evaluate.py</code> 를 실행하세요.</div>
      )}
      {res && res.length > 0 && (<>
        <div className="acc-cards">
          {res.map((r) => (
            <div key={r.method} className="panel">
              <div className="acc-head"><h3>{r.method}</h3><span className="muted small">{r.at} · {r.seconds}초</span></div>
              {!!(r.fallbacks || r.cached) && <p className="error">규칙 대체 {r.fallbacks ?? 0}건 · 캐시 사용 {r.cached ?? 0}건 포함</p>}
              <div className="acc-big">
                <div><span className="muted small">최종 판정</span><b>{r.scores['최종 판정']}<small>/{r.total}</small></b></div>
                <div className={r.dangerous ? 'bad' : 'good'}><span className="muted small">위험한 오답</span><b>{r.dangerous}<small>건</small></b></div>
              </div>
              {Object.entries(r.scores).map(([k, v]) => (
                <div key={k} className="bar-row">
                  <span>{k}</span>
                  <div className="bar"><i style={{ width: `${(v / r.total) * 100}%` }} /></div>
                  <span className="num">{v}/{r.total}</span>
                </div>
              ))}
            </div>
          ))}
        </div>

        {hist.length > 0 && (
          <div className="panel">
            <h3>개선 기록 — 처음 보는 양식으로 따로 잰 점수</h3>
            <p className="muted small">기본 세트(20건)에만 맞추면 점수가 부풀 수 있어요. 그래서 고치기 전에 다른 양식 세트를 만들어 먼저 재고, 고친 뒤 다시 쟀어요.</p>
            <table className="tbl">
              <thead><tr><th>변경</th><th className="num">기본 20건</th><th className="num">holdout 10건</th><th className="num">holdout2 6건</th><th className="num">어려운 8건</th><th className="num">위험한 오답</th><th>메모</th></tr></thead>
              <tbody>{hist.map((h, i) => (
                <tr key={i}><td>{h.change}</td><td className="num">{h.main}</td><td className="num">{h.holdout}</td><td className="num">{h.holdout2}</td><td className="num">{h.hard ?? '-'}</td>
                  <td className="num">{h.dangerous}</td><td className="muted small">{h.note}</td></tr>))}
              </tbody>
            </table>
          </div>
        )}

        <div className="panel">
          <h3>양식별 최종 판정</h3>
          <table className="tbl">
            <thead><tr><th>양식</th>{res.map((r) => <th key={r.method} className="num">{r.method}</th>)}</tr></thead>
            <tbody>
              {Object.keys(LAYOUT).filter((l) => res.some((r) => r.by_layout[l])).map((l) => (
                <tr key={l}><td>{LAYOUT[l]}</td>
                  {res.map((r) => { const v = r.by_layout[l]; return <td key={r.method} className="num">{v ? `${v.correct}/${v.total}` : '-'}</td> })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="panel">
          <h3>건별 결과</h3>
          <table className="tbl">
            <thead><tr><th>건</th><th>양식</th><th>내용</th><th>정답</th>{res.map((r) => <th key={r.method}>{r.method}</th>)}</tr></thead>
            <tbody>
              {res[0].cases.map((c) => (
                <tr key={c.case}>
                  <td className="mono">{c.case}</td><td>{LAYOUT[c.layout] ?? c.layout}</td><td className="muted small">{c.note}</td><td>{c.expected}</td>
                  {res.map((r) => { const x = r.cases.find(row => row.case === c.case)
                    if (!x) return <td key={r.method}>미평가</td>
                    const ok = x.verdict === x.expected
                    const danger = x.verdict === '합격' && x.expected !== '합격'
                    return <td key={r.method}><span className={`pill ${ok ? 'green' : danger ? 'red' : 'gray'}`}>{x.verdict}</span></td> })}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted small">초록 = 정답 · 회색 = 틀렸지만 안전한 쪽(판정 불가 등) · 빨강 = 위험한 오답</p>
        </div>
      </>)}
    </section>
  )
}
