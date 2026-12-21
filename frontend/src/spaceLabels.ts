import type { Block, buildSpace } from './spaceModel'
import { center } from './spaceModel.ts'
import type { projector, Screen } from './spaceProjection'

type Zones = ReturnType<typeof buildSpace>['zones']
type Rect = { x: number; y: number; w: number; h: number }
export type Caption = { text: string; width: number; side: number; point: Screen }

// 문서 그룹은 종류와 건수를, 같은 영역의 동명 문서는 식별 가능한 번호를 덧붙인다.
export function caption(b: Block, siblings: Block[], documents: boolean) {
  if (documents && b.production) return b.production.number
  if (!b.doc) return b.title
  if (b.doc.count > 1) return b.title + ' ×' + b.doc.count
  const peers = siblings.filter(other => other.title === b.title)
  if (peers.length === 1) return b.title
  const number = b.doc.number
  const code = number.split('_')[0] || number
  return b.title + ' ' + (peers.filter(other => other.doc?.number.split('_')[0] === code).length === 1 ? code : number)
}

// 각 영역의 이름표가 항상 카메라를 향하도록 한다. 영역의 투영 위치에 가장 가까운 빈 자리를 찾는다.
export function arrangeLabels(zones: Zones, camera: ReturnType<typeof projector>, width: number,
  height: number, documents: boolean, fit: boolean) {
  const compact = width < 780
  const font = compact ? 11.5 : 12.5
  const side = Math.max(13, Math.min(24, camera.scale * 18))
  const row = Math.ceil(side * 1.43) + 4
  const head = compact ? 26 : 34
  const taken: Rect[] = []
  const items = new Map<string, Caption>()
  const headers = []
  const groups = zones.map(z => {
    const p = camera.project(center(z.key))
    const names = z.blocks.map(b => caption(b, z.blocks, documents))
    const cols = z.blocks.length > 5 ? 2 : 1
    const rows = Math.ceil(names.length / cols)
    const longest = Math.max(...names.map(text => [...text].reduce((n,c) =>
      n + (/[가-힣]/.test(c) ? 1 : /[. ·-]/.test(c) ? .34 : .64), 0)))
    const line = Math.ceil(Math.min(155, longest * font + 12)) + Math.ceil(side * 1.5) + 4
    const header = compact ? z.title.length * 11 + 25 : z.title.length * 13 + z.detail.length * 11 + 37
    return { z, p, names, rows, cols, line, w: Math.max(header, cols * line), h: head + row * rows }
  }).sort((a,b) => Number(b.z.key === 'assembly') - Number(a.z.key === 'assembly') || b.h - a.h || b.w - a.w)

  for (const { z, p, names, rows, cols, line, w, h } of groups) {
    const left = p.x - w/2, top = p.y - h/2 - head/2
    const pad = 5
    const xs = [left], ys = [top]
    if (fit) { xs.push(pad, width-w-pad); ys.push(32, height-h-pad) }
    for (const r of taken) {
      xs.push(r.x-w-pad, r.x+r.w+pad)
      ys.push(r.y-h-pad, r.y+r.h+pad)
    }
    let best: Rect | undefined
    let cost = Infinity
    for (const x of xs) for (const y of ys) {
      if (fit && (x < 0 || x+w > width || y < 28 || y+h > height)) continue
      const d = (x-left)**2 + (y-top)**2
      if (d >= cost || taken.some(r => x < r.x+r.w+4 && x+w+4 > r.x && y < r.y+r.h+4 && y+h+4 > r.y)) continue
      best = { x, y, w, h }
      cost = d
    }
    // 영역 전체를 둘 공간이 없으면 원래의 입체 배치와 번호별 목록을 사용한다.
    if (!best || (fit && cost > 120**2)) return null
    taken.push(best)
    const x = best.x + w/2
    const y = best.y + head/2
    headers.push({ z, x, y, p, cost: Math.sqrt(cost) })
    z.blocks.forEach((b, i) => {
      // 두 조립 분기를 나란히 두고 공통 생산 실적은 마지막 행 가운데 둔다.
      const paired = cols === 2 && names.length % 2 === 1
      const last = paired && i === names.length - 1
      const perColumn = paired ? rows - 1 : rows
      const col = last ? .5 : Math.floor(i / perColumn)
      const px = x - cols*line/2 + col*line + side*.75
      const py = best.y + head + ((last ? rows-1 : i % perColumn) + .5) * row
      items.set(b.id, { text: names[i], width: line - side*1.5 - 7, side,
        point: { x:px, y:py, depth: p.depth } })
    })
  }
  return { headers, items, font, compact }
}
