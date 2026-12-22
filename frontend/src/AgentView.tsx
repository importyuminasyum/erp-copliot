import { lotStatus } from './lotStatus'
import FileTasks from './FileTasks'
import { useEffect, useRef, useState } from 'react'
import ChangeRequestCard from './ChangeRequestCard'
import { PrivatePdf } from './AccessGate'
import { INTERNAL, REPLAY, agentSamples, agentStatus, documentUrl, erpReadOnly, getRun, getChangeRequest, runAgent } from './api'
import { setReplay } from './replay'
import type { AgentStatus, ChangeRequest, Run } from './types'

const STEP_ORDER = ['문서 읽기', '값 추출', '판정 (코드)', 'ERP 조회·영향 분석', '변경 요청', 'ERP 반영']

export default function AgentView({ initialRun, onOpenLot, onChange }: { initialRun?: string; onOpenLot: (lot: string) => void; onChange: () => void }) {
  const [status, setStatus] = useState<AgentStatus | null>(null)
  const [samples, setSamples] = useState<string[]>([])
  const [run, setRun] = useState<Run | null>(null)
  const [cr, setCr] = useState<ChangeRequest | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [docPage, setDocPage] = useState<number | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    agentStatus().then(setStatus).catch(() => setErr('백엔드에 연결할 수 없어요. 백엔드를 켠 뒤 새로고침해 주세요.'))
    agentSamples().then(setSamples).catch(() => {})
  }, [])

  // 기존 검사 링크는 읽기만 한다. 새 검사나 변경 요청을 만들지 않는다.
  useEffect(() => {
    if (!initialRun || REPLAY) return
    let active = true
    setBusy('기존 검사 기록')
    getRun(initialRun).then(async result => {
      if (!active) return
      setRun(result)
      if (result.change_request_id) {
        const request = await getChangeRequest(result.change_request_id)
        if (active) setCr(request)
      }
    }).catch(() => {
      if (active) setErr('저장된 검사 결과를 열 수 없습니다. 실행 기록을 확인하세요.')
    }).finally(() => { if (active) setBusy(null) })
    return () => { active = false }
  }, [initialRun])

  const start = async (input: { file?: File; sample?: string }) => {
    setErr(null); setRun(null); setCr(null); setDocPage(null)
    setBusy(input.file?.name ?? input.sample ?? '')
    try {
      let r = await runAgent(input)  // 바로 돌아오고, 뒤에서 진행
      setRun(r)
      while (r.status === 'running') {  // 단계가 끝날 때마다 화면에 보이도록 1초마다 확인
        await new Promise((ok) => setTimeout(ok, 1000))
        r = await getRun(r.run_id)
        setRun(r)
      }
      if (r.status === 'error') throw new Error(r.error ?? '에이전트 실행 중 오류')
      if (!REPLAY) {
        window.history.replaceState(null, '', '#/agent?run=' + r.run_id)
      }
      if (r.change_request_id) {
        onChange()
        setCr(await getChangeRequest(r.change_request_id))
      }
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  const f = run?.extraction?.fields
  const ev = run?.extraction?.evidence
  const j = run?.judgment
  const held = run?.outcome === '사람 확인 필요'
  const request = cr && run?.decision_restricted === true && run.change_request_id === cr.id
    ? { ...cr, decision_restricted:true } : cr

  return (
    <section className="view scroll">
      <div className="toolbar">
        <div>
          <h2>성적서 검사 {run && j && !REPLAY && <a className="link inline" href={'#/chat?run=' + run.run_id + (f?.lot_no ? '&lot=' + encodeURIComponent(f.lot_no) : '')}>이 결과 질문하기 ↗</a>}</h2>
          <p className="muted">{erpReadOnly()
            ? 'ERP 조회 전용입니다. 등록한 성적서와 분석 결과, 생성한 변경 요청은 코파일럿에 저장됩니다. ERP에는 반영할 수 없습니다.'
            : 'PDF에서 측정값을 추출해 기준과 비교합니다. ERP 변경은 승인 후에만 반영됩니다.'}</p>
        </div>
        {status && (
          <span className={`badge ${REPLAY ? 'replay' : status.llm ? 'live' : 'mock'}`} title={status.llm ? '로컬 LLM이 값을 추출해요' : 'LLM이 꺼져 있어 규칙(정규식)으로 추출해요'}>
            <i />{status.llm ? `LLM ${status.model}` : 'LLM 꺼짐 · 규칙 기반'}
          </span>
        )}
      </div>

      <div className={'panel input-card' + (!run ? ' agent-start' : '')}>
        {!run && <div className="agent-intro">
          <strong>{REPLAY ? '재생할 예시를 선택하세요' : '문자를 선택할 수 있는 성적서 PDF를 올려 주세요'}</strong>
          <p className="muted">{REPLAY ? '녹화된 검사 결과를 보여 줍니다.' : '파일이나 예시를 선택하면 바로 검사합니다. 불합격 시 승인 대기 요청이 생길 수 있습니다.'}</p>
        </div>}
        {!REPLAY && <button className="primary" disabled={!!busy} onClick={() => fileRef.current?.click()}>성적서 PDF 선택 후 검사</button>}
        {!INTERNAL && samples.length > 0 && <div className="sample-files">
          <span className="muted">예시로 검사하기</span>
          {samples.map(s =>
            <button key={s} disabled={!!busy} onClick={() => start({ sample: s })}>{s.replace('.pdf', '').replace(/_/g, ' · ')}</button>)}
        </div>}
        {!REPLAY && run && <a href="#/scan">이미지·스캔 PDF 검토 →</a>}
        <input ref={fileRef} type="file" accept="application/pdf" hidden
          onChange={(e) => { const file = e.target.files?.[0]; if (file) start({ file }); e.target.value = '' }} />
        {busy && <span className="muted">⏳ {busy} 처리 중…</span>}
      </div>
      {err && <p className="error">{err}
        {!INTERNAL && !REPLAY && /연결|fetch|Failed|오류/.test(err) && <> <button className="link inline" onClick={() => setReplay(true)}>시연 재생 모드로 보기 →</button></>}</p>}

      {!run && !busy && !err && <div className="check-preview">
        <div><b>01 · 측정값 추출</b><p>문서 번호, LOT, 측정값과 원문 위치를 찾습니다.</p></div>
        <div><b>02 · 품질 판정</b><p>측정값과 검사 기준을 비교하고 근거를 대조합니다.</p></div>
        <div><b>03 · 영향 확인</b><p>관련 제품과 출하 고객을 확인한 후 변경 여부를 결정합니다.</p></div>
      </div>}
      {!REPLAY && !busy && !run && <div>
        <h3 className="file-heading">다른 종류의 문서인가요?</h3>
        <FileTasks alternatives />
      </div>}
      {run && (
        <div className="agent-grid">
          <div className="panel">
            <h3>진행 단계</h3>
            <ol className="steps">
              {STEP_ORDER.map((name) => {
                const s = run.steps.filter((x) => x.name === name || (name === 'ERP 반영' && (x.name === "결정" || x.name === "결과"))).slice(-1)[0]
                const st = s?.status === '승인 대기' && !run.waiting_for_approval ? '처리됨' : s?.status
                const running = !s && run.status === 'running' && STEP_ORDER.slice(0, STEP_ORDER.indexOf(name)).every((n) => run.steps.some((x) => x.name === n))
                const cls = running ? 'now' : !s ? 'todo' : st === '불합격' || st === '실패' || st === '거절' || st === '판정 불가' ? 'bad' : st === '승인 대기' || st === '확인 필요' ? 'wait' : 'ok'
                return (
                  <li key={name} className={cls}>
                    <span className="dot" />
                    <div>
                      <strong>{s?.name ?? name}</strong> {s && <span className="step-status">{st}</span>}
                      {running && <span className="step-status">진행 중…</span>}
                      {s && <p className="muted">{s.detail}</p>}
                    </div>
                  </li>
                )
              })}
            </ol>
          </div>

          <div className="stack">
            {j && (
              <div className={`panel verdict v-${held ? 'unk' : j.verdict === '불합격' ? 'bad' : j.verdict === '합격' ? 'ok' : 'unk'}`}>
                <div className="verdict-head">
                  <span className="muted">판정 (코드로 계산)</span>
                  <strong>{held ? '확인 필요' : j.verdict}</strong>
                  {j.agrees_with_doc !== null && (
                    <span className="muted">문서에 적힌 종합 판정 “{j.doc_overall}” — {j.agrees_with_doc ? '일치' : '불일치, 확인 필요'}</span>
                  )}
                </div>
                {held && <p className="error">{run.steps[run.steps.length - 1]?.detail} 변경 요청을 만들지 않았어요. 아래 값은 원본과 대조해 주세요.</p>}
                <table className="tbl">
                  <thead><tr><th>항목</th><th className="num">측정값</th><th className="num">기준</th><th>결과</th><th>문서 근거</th></tr></thead>
                  <tbody>
                    {j.checks.map((c, i) => {
                      // 이전 버전의 시연 녹화에는 판정별 근거가 없다.
                      const quote = c.evidence === undefined ? ev?.measurements[i] : c.evidence
                      return <tr key={`${c.name}-${i}`}>
                        <td>{c.name}</td>
                        <td className={`num ${c.pass ? '' : 'neg'}`}>{c.measured} {c.unit}</td>
                        <td className="num">{c.spec_label || [c.limit, c.op].join(" ")}</td>
                        <td>{!c.grounded ? '판정 제외' : held && c.pass ? <span className="pill amber">수치 기준 이내</span> : c.pass ? <span className="pill green">합격</span> : <span className="pill red">불합격</span>}</td>
                        <td className="quote">
                          {quote
                            ? <button className="quote-link" title="원본 문서에서 보기" onClick={() => setDocPage(quote.page)}>p.{quote.page} “{quote.quote}”</button>
                            : <span className="error">근거 없음 — 판정에서 제외</span>}
                        </td>
                      </tr>
                    })}
                  </tbody>
                </table>
              </div>
            )}

            {docPage !== null && (
              <div className="panel doc-panel">
                <div className="doc-head">
                  <h3>원본 문서 · {run.file_name} · {docPage}쪽</h3>
                  <button className="link" onClick={() => setDocPage(null)}>닫기 ✕</button>
                </div>
                {INTERNAL ? <PrivatePdf key={run.run_id} run={run.run_id} page={docPage} /> :
                  <iframe key={docPage} title="원본 문서" src={documentUrl(run.run_id, docPage, run.file_name)} />}
              </div>
            )}

            {f && (
              <div className="panel">
                <h3>문서에서 옮긴 값 <span className="muted small">— {run.extraction!.extracted_by}</span>
                  {docPage === null && <button className="link inline" onClick={() => setDocPage(1)}>원본 문서 보기</button>}</h3>
                <dl className="fields">
                  {([['문서', `${f.doc_title ?? ''} ${f.doc_no ?? ''}`], ['검사일', f.inspected_at], ['발행처', f.supplier], ['품목', f.item_code], ['LOT', f.lot_no], ['LOT 수량', f.lot_qty], ['비고', f.note]] as const)
                    .filter(([, v]) => v).map(([k, v]) => (<div key={k}><dt>{k}</dt><dd>{v}</dd></div>))}
                </dl>
              </div>
            )}

            {run.erp?.found && (
              <div className="panel">
                <h3>ERP 확인</h3>
                <div className="chips">
                  <span className="chip">LOT <b>{run.erp.batch_no}</b></span>
                  <span className="chip">재고 <b>{run.erp.qty}</b></span>
                  <span className={`chip ${run.erp.disabled ? 'warn' : ''}`}>조회 당시 <b>{lotStatus(run.erp.disabled)}</b></span>
                  {run.impact && (<>
                    <span className="chip"><b>{run.impact.summary.intermediate}</b>{INTERNAL ? "중간품" : "관절 모듈"}</span>
                    <span className="chip"><b>{run.impact.summary.finished}</b>{INTERNAL ? "완제품" : "로봇"}</span>
                    <span className="chip warn"><b>{run.impact.summary.shipped}</b>출하됨</span>
                  </>)}
                </div>
                {run.impact && <button className="link" onClick={() => onOpenLot(run.erp!.batch_no!)}>제품·고객 추적 →</button>}
                {run.erp.item_matches === false && <p className="error">문서 품목과 ERP의 LOT 품목이 달라요. 확인이 필요해요.</p>}
              </div>
            )}

            {run.erp && !run.erp.found && <div className="panel error">ERPNext에 문서의 LOT({f?.lot_no})가 없어요. 문서의 LOT 번호가 맞는지 확인해 주세요. ERP는 바꾸지 않았어요.</div>}
            {run.existing_request_id && <div className="duplicate-note" role="status">
              같은 LOT와 문서 번호로 진행 중이거나 이미 반영된 요청이 있어 새로 만들지 않았습니다.
              <a href={'#/requests?id=' + run.existing_request_id}>기존 요청 #{run.existing_request_id} 근거 확인 →</a>
            </div>}
            {request && <ChangeRequestCard cr={request} onOpenLot={onOpenLot} onDecided={(c) => { setCr(c); onChange(); getRun(run.run_id).then(setRun).catch(() => {}) }} />}
            {run.outcome === '조치 없음' && !run.erp?.disabled && <div className="panel muted">합격 문서라 ERP를 바꿀 일이 없어요.</div>}
            {run.outcome === '조치 없음' && run.erp?.disabled && <div className="panel muted">합격 문서지만 ERP에서 이 LOT는 이미 <b>사용 중지</b> 상태예요. 다시 쓸지는 담당자가 ERPNext에서 판단해요 (AI는 해제를 제안하지 않아요).</div>}
          </div>
        </div>
      )}
    </section>
  )
}
