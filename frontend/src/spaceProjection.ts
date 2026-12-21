import { OrthographicCamera, Vector3 } from 'three'
import { center, type Area, type Block, type Point } from './spaceModel.ts'

export type Screen = { x: number; y: number; depth: number }
export const home = { yaw: 45, elevation: 34, zoom: 1, dx: 0, dy: 0 }
export type View = typeof home
const rad = Math.PI / 180

// 직교 카메라에서 월드 좌표를 화면 픽셀로 투영한다. SVG 면을 사용해 WebGL이 꺼진 시연 환경에서도 선택 가능하다.
export function projector(view: View, width: number, height: number, keys: Area[]) {
  const { yaw, elevation, zoom, dx, dy } = view
  const az = yaw * rad, el = elevation * rad
  const camera = new OrthographicCamera(-width / 2, width / 2, height / 2, -height / 2, 1, 5000)
  camera.position.setFromSphericalCoords(2000, Math.PI / 2 - el, az)
  camera.lookAt(0, 0, 0)
  camera.updateMatrixWorld()
  const convert = ({ x, y, z }: Point) => new Vector3(x, y, z).applyMatrix4(camera.matrixWorldInverse)
  const bounds = keys.flatMap(key => {
    const c = center(key)
    return [-95, 95].flatMap(x => [-95, 95].flatMap(z =>
      [-22, 54].map(y => convert({ x: c.x + x, y, z: c.z + z }))))
  })
  if (!bounds.length) bounds.push(new Vector3())
  const xs = bounds.map(p => p.x), ys = bounds.map(p => p.y)
  const left = Math.min(...xs), right = Math.max(...xs)
  const bottom = Math.min(...ys), top = Math.max(...ys)
  const scale = Math.min((width - 28) / Math.max(1, right - left), (height - 48) / Math.max(1, top - bottom), 2)
  camera.zoom = Math.max(.1, scale) * zoom
  camera.updateProjectionMatrix()
  const project = (point: Point) => {
    const v = convert(point)
    const depth = v.z
    v.x -= (left + right) / 2
    v.y -= (top + bottom) / 2
    v.applyMatrix4(camera.projectionMatrix)
    return { x: (v.x + 1) * width / 2 + dx, y: (1 - v.y) * height / 2 + dy + 8, depth }
  }
  const box = (c: Point, side: number, h: number, anchor?: Screen) => {
    const mid = project({ ...c, y:c.y+h/2 })
    const point = (x: number, y: number, z: number) => {
      const p = project({ x: c.x + x * side / 2, y: c.y + y, z: c.z + z * side / 2 })
      if (anchor) { p.x += anchor.x - mid.x; p.y += anchor.y - mid.y }
      return p
    }
    const sx = Math.sin(az) >= 0 ? 1 : -1, sz = Math.cos(az) >= 0 ? 1 : -1
    const front = point(sx,h,sz), a = point(-sx,h,sz), b = point(sx,h,-sz)
    const foot = point(sx,0,sz)
    return {
      top: points(front,a,point(-sx,h,-sz),b),
      left: points(front,a,point(-sx,0,sz),foot),
      right: points(front,b,point(sx,0,-sz),foot),
      lid: point(0,h,0),
    }
  }
  const mid = (b: Block) => project({ ...b, y: b.y + b.size / 2 })
  return { project, box, mid, scale: camera.zoom }
}

function points(...list: Screen[]) {
  return list.map(p => p.x.toFixed(2) + ',' + p.y.toFixed(2)).join(' ')
}
