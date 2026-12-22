import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { groupImpact, summarizeSpace, entryPage } from '../src/spaceGroups.ts'
import { buildSpace } from '../src/spaceModel.ts'
import { projector, home } from '../src/spaceProjection.ts'
import { arrangeLabels, caption } from '../src/spaceLabels.ts'
import { impactStages, positionImpact, impactWire, impactSequence } from '../src/spaceImpact.ts'
import { labelWires } from '../src/spaceWires.ts'
import { traceLayout } from '../src/traceLayout.ts'

const fixture = lot => JSON.parse(readFileSync(new URL('../src/mock/flow_' + lot + '.json', import.meta.url)))

for (const lot of ['R-2411-07','R-2412-03']) {
  const flow = fixture(lot)
  const space = buildSpace(flow)
  test(lot + ' · 공통 문서, 강약 연결, 추적 노드와 생산 전표 대응', () => {
    const { edges, blocks, byId } = space
    assert.equal(blocks.length, byId.size)
    for (const doc of flow.docs) assert.equal(byId.get(doc.id).doc, doc)
    for (const kind of ['strong','weak']) {
      assert.equal(edges.filter(e => e.kind === kind).length, flow.links.filter(l => l.strength === kind).length)
    }
    assert.ok(edges.every(e => byId.has(e.source) && byId.has(e.target)))
    for (const n of flow.trace.nodes) {
      const block = byId.get(n.id)
      assert.equal(block.title,n.label)
      if (n.made_by) {
        assert.equal(block.production.number,n.made_by)
        assert.ok(byId.get(block.production.docId).doc.numbers.includes(n.made_by))
      }
    }
  })
  test(lot + ' · 회전 및 패널 폭 변경 후 전체 노드를 화면 안으로 투영', () => {
    for (const [width,height] of [[282,284],[340,284],[836,502],[1140,655]]) {
      for (const yaw of [0,45,90,170,225,315]) {
        const cam = projector({ ...home, yaw },width,height,space.zones.map(z => z.key))
        for (const b of space.blocks) {
          const shape = cam.box(b,b.size,b.size)
          for (const poly of [shape.top,shape.left,shape.right]) {
            for (const pair of poly.split(' ')) {
              const [x,y] = pair.split(',').map(Number)
              assert.ok(x>=0 && x<=width && y>=0 && y<=height)
            }
          }
        }
      }
    }
  })
}

test('고객 경로 고정 시 미출하 제품 및 다른 조립 분기 제외', () => {
  const { trace } = buildSpace(fixture('R-2411-07'))
  const customer = trace.nodes.find(n => n.kind === 'customer')
  const { related } = traceLayout(trace, customer.id)
  assert.ok(related.has('supplier:한빛정밀(가상)'))
  assert.ok(related.has('unit:RA6-26-0278'))
  assert.ok(!related.has('unit:RA6-26-0279'))
  assert.ok(!related.has('unit:JM3-2429-4'))
})

test('추적 정보 부재 시 가상 LOT 연결을 만들지 않고 조회된 문서를 유지', () => {
  const flow = fixture('R-2411-07')
  delete flow.trace
  const { blocks, edges } = buildSpace(flow)
  assert.equal(blocks.filter(b => b.kind === 'doc').length,flow.docs.length)
  assert.ok(!edges.some(e => e.kind === 'trace'))
  assert.ok(edges.every(e => e.source !== 'stage:material' && e.target !== 'stage:material'))
})

for (const lot of ['R-2411-07','R-2412-03']) {
  const space = buildSpace(fixture(lot))
  test(lot + ' · 큐브별 이름표가 고유하고 기본 시점에서 겹치지 않음', () => {
    const { zones, blocks } = space
    for (const z of zones) {
      const names = z.blocks.map(b => caption(b,z.blocks,false))
      assert.equal(new Set(names).size,names.length)
    }
    for (const [width,height] of [[707,435],[836,501],[1120,640]]) {
      const camera = projector(home,width,height,zones.map(z=>z.key))
      const layout = arrangeLabels(zones,camera,width,height,false,true)
      assert.equal(layout?.items.size,blocks.length)
      const occupied = []
      for (const b of blocks) {
        const { point, width:w, side, text } = layout.items.get(b.id)
        assert.ok(text.includes(b.title))
        const left = point.x - side*.72, right = point.x+side*.78+w
        assert.ok(left >= 0 && right <= width && point.y > 10 && point.y+10 < height)
        assert.ok(!occupied.some(r=>left<r.right && right>r.left && Math.abs(point.y-r.y)<20))
        occupied.push({ left,right,y:point.y })
      }
    }
  })
}

test('생산 전표 보기에서는 시리얼에 연결된 원본 전표 번호를 표시', () => {
  const { zones } = buildSpace(fixture('R-2411-07'))
  const products = zones.find(z => z.key === 'product').blocks
  const robot = products.find(b => b.title === 'RA6-26-0279')
  assert.equal(caption(robot,products,false),'RA6-26-0279')
  assert.equal(caption(robot,products,true),'MAT-STE-2026-00008')
})

test('불합격 근거와 출하 고객까지의 연결만 표시하고 미출하 분기에 고객을 만들지 않음', () => {
  const flow = fixture('R-2411-07')
  const issue = flow.docs.find(d=>d.kind==='recheck_report')
  const plan = impactStages(buildSpace(flow),issue.id)
  assert.equal(plan.issue.kind,'weak')
  assert.equal(plan.issue.target, 'lot:R-2411-07')
  assert.ok(plan.ids.has(issue.id))
  assert.ok(!plan.ids.has('change_request:#1'))
  assert.deepEqual(plan.edges.filter(e=>e.target.startsWith('customer:')).map(e=>e.source),['unit:RA6-26-0278'])
  const { items } = positionImpact(plan,836,500,home)
  assert.equal(items.get('unit:RA6-26-0279').status,'출하 기록 없음')
  assert.equal(items.get('unit:RA6-26-0278').point.y,items.get('customer:세종오토부품(가상)').point.y)
  flow.links = flow.links.filter(e=>e.source!==issue.id)
  assert.equal(impactStages(buildSpace(flow),issue.id).issue,undefined)
})

test('모듈 순서를 섞어도 완제품별로 모으고 이름표 바깥에서 분기', () => {
  const flow = fixture('R-2411-07')
  const nodes = flow.trace.nodes
  ;[nodes[1],nodes[6]] = [nodes[6],nodes[1]]
  const plan = impactStages(buildSpace(flow),'recheck_report:QC-2412-003')
  for (const width of [282,340,625,836,1150]) {
    const {items} = positionImpact(plan,width,500,home)
    for (const edge of plan.edges) {
      const from = items.get(edge.source), to = items.get(edge.target)
      assert.ok(from.point.x < to.point.x)
      const lane = (from.point.x+to.point.x)/2
      assert.ok(from.point.x+from.width/2 < lane && to.point.x-to.width/2 > lane)
      assert.ok(impactWire(from,to).d.startsWith('M'))
      if (edge.target.startsWith('unit:RA6')) assert.ok(Math.abs(from.point.y-to.point.y) < 70)
    }
  }
})

test('두 시연 LOT의 전체 및 문서 보기에서 모든 연결이 이름표를 우회할 수 있음', () => {
  for (const lot of ['R-2411-07','R-2412-03']) {
    const {zones,edges} = buildSpace(fixture(lot))
    const camera = projector(home,836,501,zones.map(z=>z.key))
    for (const docs of [false,true]) {
      const layout = arrangeLabels(zones,camera,836,501,docs,true)
      const wire = labelWires(layout)
      for (const e of edges) assert.ok(wire(e.source,e.target),e.source+' → '+e.target)
    }
  }
})


test('불합격부터 출하 고객까지 연결된 노드만 단계별로 강조', () => {
  const plan = impactStages(buildSpace(fixture('R-2411-07')), 'recheck_report:QC-2412-003')
  const steps = impactSequence(plan, null)
  assert.deepEqual(steps.map(s => s.ids.length), [1,1,6,2,1])
  assert.deepEqual(steps.map(s => s.wires.length), [1,6,6,1,0])
  assert.deepEqual(steps[0].ids, ['recheck_report:QC-2412-003'])
  assert.deepEqual(steps[3].wires, ['unit:RA6-26-0278>customer:세종오토부품(가상)'])
  assert.deepEqual(steps[4].ids, ['customer:세종오토부품(가상)'])
  assert.ok(!steps.some(s => s.wires.some(w => w.startsWith('supplier:'))))
})

test('고정 경로 재생은 출하 기록이 없는 제품에서 멈추고 다른 제품의 고객을 표시하지 않음', () => {
  const plan = impactStages(buildSpace(fixture('R-2411-07')), 'recheck_report:QC-2412-003')
  const unshipped = impactSequence(plan, 'unit:RA6-26-0279')
  assert.deepEqual(unshipped.map(s => s.ids.length), [1,1,3,1])
  assert.ok(unshipped[2].ids.every(id => id.startsWith('unit:JM3-2429-')))
  assert.deepEqual(unshipped[3].wires, [])
  for (const id of ['unit:RA6-26-0278','supplier:한빛정밀(가상)','customer:세종오토부품(가상)']) {
    const shipped = impactSequence(plan,id)
    assert.deepEqual(shipped.map(s => s.ids.length), [1,1,3,1,1])
    assert.deepEqual(shipped[3].ids, ['unit:RA6-26-0278'])
  }
  assert.deepEqual(impactSequence(plan,'unit:JM3-2428-2').map(s => s.ids.length), [1,1,1,1,1])
})

test('불합격 근거가 없거나 LOT에서 끊긴 경로에는 영향 애니메이션을 만들지 않음', () => {
  const normal = impactStages(buildSpace(fixture('R-2412-03')))
  assert.deepEqual(impactSequence(normal,null), [])
  const flow = fixture('R-2411-07')
  flow.trace.edges = flow.trace.edges.filter(e => !e.source.startsWith('lot:'))
  const plan = impactStages(buildSpace(flow), 'recheck_report:QC-2412-003')
  assert.deepEqual(impactSequence(plan,null).map(s => s.name), ['문제 발생','자재 LOT'])
  assert.deepEqual(impactSequence(plan,'unit:RA6-26-0278'), [])
})


test('부서 요약은 서로 다른 방향과 강도를 보존하고 모든 전표를 찾을 수 있음', () => {
  const flow = fixture('R-2412-03')
  const doc = flow.docs.find(d => d.kind === 'production')
  doc.numbers = Array.from({length: 10000}, (_,i) => 'STOCK-' + i)
  doc.count = doc.numbers.length
  const model = buildSpace(flow)
  const data = summarizeSpace(model)
  assert.ok(data.areas.length <= 10)
  assert.equal(data.links.reduce((n,e)=>n+e.trace+e.strong+e.weak,0), model.edges.length)
  assert.equal(data.entries.filter(e=>e.block.id===doc.id).length, 10000)
  const first = entryPage(data.entries, undefined, '', '', false, 0)
  assert.equal(first.rows.length, 8)
  const last = entryPage(data.entries, undefined, doc.dept, 'STOCK-9999', false, 100)
  assert.equal(last.current,0)
  assert.equal(last.rows.length,1)
  assert.equal(last.rows[0].number, 'STOCK-9999')
  assert.equal(last.rows[0].block.doc.id, doc.id)
  assert.ok(entryPage(data.entries,undefined,'','',true,0).rows.every(r=>r.block.status!=='record'))
})

test('요약에서 고정한 완제품의 실제 연결만 강조', () => {
  const model = buildSpace(fixture('R-2411-07'))
  const issue = 'recheck_report:QC-2412-003'
  const shipped = groupImpact(model, issue, 'unit:RA6-26-0278')
  const unshipped = groupImpact(model, issue, 'unit:RA6-26-0279')
  assert.equal(shipped.shipped,1)
  assert.equal(unshipped.shipped,0)
  assert.ok(shipped.paths.has('product:delivery'))
  assert.ok(!unshipped.paths.has('product:delivery') && !unshipped.areas.has('delivery'))
  assert.equal(groupImpact(model, undefined, null).steps.length,0)
})

test('중간 단계 직접 출하와 조회 제한을 3D에서도 구별하고 고객별 연결 경로를 보존', () => {
  const flow = fixture('R-2411-07')
  const limited = flow.trace.nodes.find(n => n.label === 'RA6-26-0279')
  limited.shipping_status = 'restricted'
  const direct = { kind:'unit', id:'unit:A', level:1, label:'A', item_code:'JM-3', shipping_status:'shipped',
    shipped:{delivery_note:'DN-2',customer:'고객2',date:'2026-11-21'} }
  flow.trace.nodes.push(direct, {kind:'customer',id:'customer:고객2',level:3,label:'고객2'})
  flow.trace.edges.push({source:'lot:'+flow.lot,target:direct.id},{source:direct.id,target:'customer:고객2'})
  const model = buildSpace(flow)
  const issue = flow.docs.find(d=>d.kind==='recheck_report').id
  const plan = impactStages(model,issue)
  const {items} = positionImpact(plan,1120,600,home)
  assert.equal(model.byId.get(limited.id).detail, '출하 조회 제한')
  assert.equal(items.get(limited.id).status, '출하 조회 제한')
  assert.equal(items.get(direct.id).status, '출하 완료')
  assert.equal(groupImpact(model,issue,null).shipped,2)
  const path = groupImpact(model,issue,'customer:고객2')
  assert.equal(path.shipped,1)
  assert.ok(path.steps.some(s=>s.ids.includes('unit:A')))
  assert.ok(!path.steps.some(s=>s.ids.includes('unit:RA6-26-0278')))
})

test('같은 고객의 모듈 직출하와 완제품 출하는 두 연결을 보존하고 고객만 한 번 표시', () => {
  const flow = fixture('R-2411-07')
  const customer = flow.trace.nodes.find(n => n.kind === 'customer')
  const direct = { kind:'unit', id:'unit:DIRECT', level:1, label:'DIRECT', item_code:'JM-3',
    shipped:{ delivery_note:'DN-2', customer:customer.label, date:'2026-11-21' } }
  flow.trace.nodes.push(direct)
  flow.trace.edges.push({source:'lot:'+flow.lot, target:direct.id}, {source:direct.id, target:customer.id})
  const model = buildSpace(flow)
  const issue = flow.docs.find(d => d.kind === 'recheck_report').id
  const robot = 'unit:RA6-26-0278'
  for (const pinned of [null, customer.id, model.suppliers[0].id]) {
    const group = groupImpact(model, issue, pinned)
    assert.equal(group.shipped, 2)
    assert.deepEqual(group.steps.at(-1).ids, [customer.id])
    assert.deepEqual(group.steps.flatMap(s => s.wires).filter(w => w.endsWith('>'+customer.id)),
      [direct.id+'>'+customer.id, robot+'>'+customer.id])
  }
  for (const pinned of [direct.id, robot]) {
    const group = groupImpact(model, issue, pinned)
    assert.equal(group.shipped, 1)
    assert.deepEqual(group.steps.flatMap(s => s.wires).filter(w => w.endsWith('>'+customer.id)),
      [pinned+'>'+customer.id])
  }
})

test('모듈을 고정하면 같은 LOT에서 같은 완제품으로 바로 투입한 별도 연결은 강조하지 않음', () => {
  const flow = fixture('R-2411-07')
  const lot = 'lot:'+flow.lot, product = 'unit:RA6-26-0278', part = 'unit:JM3-2428-2'
  flow.trace.edges.push({source:lot, target:product})
  const model = buildSpace(flow)
  const issue = flow.docs.find(d => d.kind === 'recheck_report').id
  const plan = impactStages(model, issue)
  const path = impactSequence(plan, part)
  assert.deepEqual(path.flatMap(s => s.wires), [
    issue+'>'+lot, lot+'>'+part, part+'>'+product, product+'>customer:세종오토부품(가상)',
  ])
  const focus = traceLayout(model.trace, part)
  assert.equal(focus.pathEdge(lot, product), false)
  assert.equal(focus.pathEdge(lot, part), true)
  assert.equal(focus.pathEdge(part, product), true)
  for (const selected of [null, lot, product]) {
    assert.equal(traceLayout(model.trace, selected).pathEdge(lot, product), true)
    const wires = impactSequence(plan, selected).flatMap(s => s.wires)
    assert.ok(wires.includes(lot+'>'+product) && wires.includes(part+'>'+product))
  }
})

test('짧은 생산 분기에서 종료된 제품도 출하 기록이 없음을 표시하고 일반 모듈과 구분', () => {
  const flow = fixture('R-2411-07')
  const direct = { kind:'unit', id:'unit:KIT', level:1, label:'KIT', item_code:'KIT', shipping_status:'none' }
  flow.trace.nodes.push(direct)
  flow.trace.edges.push({source:'lot:'+flow.lot, target:direct.id})
  flow.outputs.push({id:direct.id, serial:direct.label, customer:null, delivery:null})
  const model = buildSpace(flow)
  const { items } = positionImpact(impactStages(model), 1120, 600, home)
  assert.equal(model.byId.get(direct.id).detail, '출하 기록 없음')
  assert.equal(items.get(direct.id).status, '출하 기록 없음')
  assert.equal(items.get('unit:JM3-2428-2').status, '')
})
