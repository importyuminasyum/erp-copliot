import Icon from './Icon'
import { pageLabels } from './navigation'
import './file-tasks.css'

const files = [
  { page: 'agent', label: '품질 성적서 PDF' },
  { page: 'compare', label: '발주서·거래명세서' },
  { page: 'scan', label: '사진·스캔한 PDF' },
] as const

export default function FileTasks({ alternatives = false }: { alternatives?: boolean }) {
  return <nav className={'file-tasks' + (alternatives ? ' alternatives' : '')} aria-label="파일 종류별 업무">
    {files.filter(f => !alternatives || f.page !== 'agent').map(f =>
      <a key={f.page} href={'#/' + f.page}>
        <Icon name={f.page} size={20} />
        <span><b>{f.label}</b><small>{pageLabels[f.page]} →</small></span>
      </a>)}
  </nav>
}
