import type { arrangeLabels } from './spaceLabels'

type Bounds = { left:number; top:number; right:number; bottom:number }
type Point = { x:number; y:number }

// 전체·문서 보기. 이름표 오른쪽 끝은 문구 길이에 따라 달라지므로 항상 큐브 왼쪽을 연결한다.
// 큐브와 이름표, 영역 제목의 가장자리를 따라 통로를 만들고 꺾임이 적은 경로를 찾는다.
export function labelWires(layout: NonNullable<ReturnType<typeof arrangeLabels>>) {
  const { items, headers, compact } = layout
  const obstacles: Bounds[] = []
  const ports = new Map<string, Point>()
  for (const [id,{point:p,width,side}] of items) {
    const h = Math.max(10, side*.71)
    const left = p.x-side*.73
    obstacles.push({left, right:p.x+side*.78+width, top:p.y-h, bottom:p.y+h})
    ports.set(id,{x:left-3,y:p.y})
  }
  for (const { z, x, y } of headers) {
    const w = (compact ? z.title.length*11+25 : z.title.length*13+z.detail.length*11+37)/2
    const h = compact ? 11 : 15
    obstacles.push({left:x-w, right:x+w, top:y-h, bottom:y+h})
  }
  const sorted = (values:number[]) => [...new Set(values)].sort((a,b)=>a-b)
  const xs = sorted(obstacles.flatMap(r=>[r.left-3,r.right+3]))
  const ys = sorted([...ports.values()].map(p=>p.y).concat(obstacles.flatMap(r=>[r.top-2,r.bottom+2])))
  const index = (p:Point) => ys.indexOf(p.y)*xs.length+xs.indexOf(p.x)
  const point = (i:number) => ({x:xs[i%xs.length],y:ys[Math.floor(i/xs.length)]})
  const clear = (a:Point,b:Point) => !obstacles.some(r =>
    a.x < r.right+1 && b.x > r.left-1 && a.y < r.bottom+1 && b.y > r.top-1)
  // 이웃 칸 사이의 통과 가능 여부는 화면이 바뀔 때 한 번만 계산한다.
  const graph = Array.from({length:xs.length*ys.length},()=>[] as number[])
  graph.forEach((links,i)=>{
    for (const j of [i+1,i+xs.length]) {
      if (j>=graph.length || (j===i+1 && j%xs.length===0)) continue
      if (clear(point(i),point(j))) {
        links.push(j)
        graph[j].push(i)
      }
    }
  })
  const distance = (a:Point,b:Point) => Math.abs(a.x-b.x)+Math.abs(a.y-b.y)
  return (from:string,to:string) => {
    const start = ports.get(from), goal = ports.get(to)
    if (!start || !goal) return null
    const source = index(start), target = index(goal)
    const prev = new Map<number,number>()
    const costs = new Map([[source,0]])
    const queue = [{i:source, score:0}]
    while (queue.length) {
      const {i} = queue.pop()!
      if (i === target) break
      const p = point(i)
      const before = prev.get(i)
      for (const j of graph[i]) {
        const q = point(j)
        const turn = before !== undefined && Math.abs(i-before)!==Math.abs(j-i)
        const cost = costs.get(i)!+distance(p,q)+(turn ? 17 : 0)
        if (cost >= (costs.get(j) ?? Infinity)) continue
        costs.set(j,cost)
        prev.set(j,i)
        const score = cost+distance(q,goal)
        let k = queue.length
        while (k && queue[k-1].score < score) k--
        queue.splice(k,0,{i:j,score})
      }
    }
    if (!prev.has(target)) return null
    const points: Point[] = []
    for (let i:number|undefined=target; i!==undefined; i=prev.get(i)) {
      const p = point(i)
      const [a,b] = points
      if (a && b && ((p.x===a.x && a.x===b.x) || (p.y===a.y && a.y===b.y))) points.shift()
      points.unshift(p)
    }
    let longest = 0, transform = ''
    for (let i=1; i<points.length; i++) {
      const a=points[i-1], b=points[i]
      const length = distance(a,b)
      if (length <= longest) continue
      longest = length
      transform = `translate(${(a.x+b.x)/2} ${(a.y+b.y)/2}) rotate(${Math.atan2(b.y-a.y,b.x-a.x)*180/Math.PI})`
    }
    const d = 'M'+(start.x+3)+','+start.y+' L'+points.map(p=>p.x+','+p.y).join(' L')+' h3'
    return { d, transform, arrow:longest > 42 }
  }
}
