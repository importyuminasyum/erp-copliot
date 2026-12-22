import { useEffect, useState } from 'react'
import { INTERNAL, getBom } from './api'
import LookupError from './LookupError'
import type { BomNode, Source } from './types'

function Row({ n, depth, mult, onLot }: { n: BomNode; depth: number; mult: number; onLot: (b: string) => void }) {
  const [open, setOpen] = useState(true)
  const total = n.qty * mult
  const has = n.children.length > 0
  return (
    <>
      <tr>
        <td style={{ paddingLeft: 12 + depth * 22 }}>
          <button className="twisty" disabled={!has} onClick={() => setOpen(!open)}>{has ? (open ? '▾' : '▸') : '·'}</button>
          <strong>{n.item_code}</strong> <span className="muted">{n.item_name}</span>
        </td>
        <td className="num">{n.qty}</td>
        <td className="num">{total}</td>
        <td><span className={`tag t-${n.tracking}`}>{n.tracking}</span></td>
        <td className="num">{n.stock}</td>
        <td>
          {n.batches?.map((b) => (
            <button key={b.batch_no} className={`lot ${b.disabled ? 'off' : ''}`} onClick={() => onLot(b.batch_no)} title="제품·고객 추적">
              {b.batch_no} · {b.qty}개 {b.disabled ? '· 사용 중지' : ''}
            </button>
          ))}
          {n.bom && <span className="mono muted">{n.bom}</span>}
        </td>
      </tr>
      {open && n.children.map((c) => <Row key={c.item_code} n={c} depth={depth + 1} mult={total} onLot={onLot} />)}
    </>
  )
}

export default function BomView({ item, onSource, onLot }: { item: string; onSource: (s: Source) => void; onLot: (b: string) => void }) {
  const [tree, setTree] = useState<BomNode | null>(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    let active = true
    setTree(null)
    setError('')
    if (!item) return
    getBom(item).then(({ data, source }) => {
      if (!active) return
      setTree(data)
      onSource(source)
    }).catch(e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [item, onSource, retry])

  return (
    <section className="view">
      <div className="toolbar">
        <div>
          <h2>{item} 부품 구성표 (BOM)</h2>
          <p className="muted">{INTERNAL ? '제품 한 개를' : '로봇 1대를'} 만드는 데 들어가는 부품을 끝까지 펼쳤어요. 자재 묶음(LOT)을 누르면 연결된 제품과 고객을 볼 수 있어요.</p>
        </div>
        {INTERNAL && <form onSubmit={e => {
          e.preventDefault()
          location.hash = '/bom?item=' + encodeURIComponent(String(new FormData(e.currentTarget).get('item')).trim())
        }}><input key={item} name="item" required defaultValue={item} placeholder="품목 코드" /><button>조회</button></form>}
      </div>
      {error && <LookupError message={error} onRetry={() => setRetry(n => n + 1)} hasRecording={item === 'RA-6'} />}
      {item && !tree && !error && <p role="status">부품 구성표를 불러오는 중…</p>}
      {tree && (
        <div className="table-wrap">
          <table className="bom">
            <thead>
              <tr><th>품목</th><th className="num">단위 수량</th><th className="num">{INTERNAL ? '제품당' : '로봇 1대당'}</th><th>추적</th><th className="num">현재 재고</th><th>LOT · BOM</th></tr>
            </thead>
            <tbody><Row n={tree} depth={0} mult={1} onLot={onLot} /></tbody>
          </table>
        </div>
      )}
    </section>
  )
}
