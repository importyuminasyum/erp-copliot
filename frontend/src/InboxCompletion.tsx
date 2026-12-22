import { useEffect, useRef, useState } from 'react'
import { type Assignment, type TodoTarget, type TodoResult, todoChoices, uncertain, updateTodo } from './inboxTodo'

type Props = {
  doc: Assignment
  unresolved?: TodoTarget
  onResult: (target: TodoTarget, result: TodoResult) => void
  onClose: () => void
}

const titles = {
  completed: '배정 완료 확인',
  already_closed: '이미 완료된 배정',
  unverified: '처리 결과 확인 필요',
  changed: '배정 변경됨',
  unavailable: '배정 확인 불가',
  open: '아직 열려 있는 배정',
}

export default function InboxCompletion({ doc, unresolved, onResult, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const choices = todoChoices(doc)
  const [selected, select] = useState(unresolved?.todo ?? (choices.length === 1 ? choices[0] : undefined))
  const [result, setResult] = useState<TodoResult | undefined>(unresolved && uncertain)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const modal = dialog.current!
    modal.showModal()
    return () => modal.close()
  }, [])

  const check = result?.status === 'unverified'
  const done = result?.status === 'completed' || result?.status === 'already_closed'
  const act = async () => {
    if (!selected || busy || (result && !check)) return
    setBusy(true)
    const target = { doc, todo: selected }
    const response = await updateTodo(target, check ? 'check' : 'complete')
    setBusy(false)
    setResult(response)
    onResult(target, response)
  }
  return <dialog ref={dialog} className="inbox-dialog" aria-labelledby="todo-title"
    onCancel={event => { event.preventDefault(); if (!busy) onClose() }}>
    <h2 id="todo-title">{result ? titles[result.status] : '이 배정을 완료할까요?'}</h2>
    {result?.status !== 'unavailable' && <>
      <div className="todo-subject">{doc.team} · {doc.title}<strong>{doc.number}</strong></div>
      {!result && choices.length > 1 ? <fieldset disabled={busy}>
        <legend>완료할 배정 1건을 선택하세요.</legend>
        {choices.map(t => <label key={t.todo_id}>
          <input type="radio" name="todo" checked={selected === t} onChange={() => select(t)} />
          <span><b>{t.todo_id}</b>
            <small>{t.from_team ? t.from_team + '에서 인계' : t.kind === 'handoff' ? '인계받음' : '배정됨'}
              {t.priority === 'high' && ' · 긴급'} · {t.due ?? '기한 없음'}</small></span>
        </label>)}
      </fieldset> : selected && <p>배정 번호 <b>{selected.todo_id}</b>
        {!result && <small>{selected.from_team && selected.from_team + '에서 인계 · '}
          {selected.priority === 'high' && '긴급 · '}{selected.due ? '기한 ' + selected.due : '기한 없음'}</small>}
      </p>}
    </>}
    <div aria-live="polite">
      {result ? <p className={'todo-result ' + (done ? 'done' : 'review')}>
        {result.message}
        {check && <small>상태 조회는 ERP를 변경하지 않습니다.</small>}
      </p> : <p className="todo-result">
        선택한 배정 1건만 ERP에서 완료로 표시합니다. 원본 문서의 승인·제출 상태는 유지되며 처리 결과는 코파일럿 감사 기록에 남습니다.
      </p>}
    </div>
    <div className="todo-buttons">
      <button disabled={busy} onClick={onClose}>{!result ? '취소' : check || done ? '닫기' : '최신 목록 보기'}</button>
      {(!result || check) && <button className="primary" disabled={busy || !selected} onClick={act}>
        {busy ? 'ERP 확인 중…' : check ? 'ERP 상태 다시 확인' : '배정 1건 완료'}
      </button>}
    </div>
  </dialog>
}
