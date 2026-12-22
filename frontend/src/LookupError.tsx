import { INTERNAL, REPLAY } from './api'
import { setReplay } from './replay'

type Props = { message: string; onRetry: () => void; hasRecording: boolean }

export default function LookupError({ message, onRetry, hasRecording }: Props) {
  return <div className="panel lookup-error" role="alert">
    <strong>{message}</strong>
    {!REPLAY && <div className="page-actions">
      <button type="button" onClick={onRetry}>다시 조회</button>
      {!INTERNAL && hasRecording && <button type="button" onClick={() => setReplay(true)}>
        저장된 시연으로 전환
      </button>}
    </div>}
  </div>
}
