import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { documentTrail, progressModel, timing } from '../src/progressModel.ts'
import { buildSpace } from '../src/spaceModel.ts'
import { summarizeSpace } from '../src/spaceGroups.ts'

const example = () => JSON.parse(readFileSync(new URL('../src/mock/flow_R-2411-07.json', import.meta.url)))
const record = (overrides={}) => ({scope:'personal',today:'2026-12-22',tasks:[],...overrides})

test('서버 달력일 기준으로 오늘은 지연에서 제외하고 누락·오류 날짜도 구분',()=>{
  assert.equal(timing('2026-12-22','2026-12-22').days,0)
  assert.equal(timing('2026-12-22','2026-12-22').late,false)
  assert.equal(timing('2026-12-22','2026-12-23').late,false)
  assert.equal(timing('2024-03-01','2024-02-28').days,2)
  for (const due of ['2026-02-29','2026-13-01','2025-1-01','',null,undefined]) {
    assert.equal(timing('2026-12-22',due).days,undefined)
  }
  assert.equal(timing('2026-12-22',null,'2026-12-23',0).elapsed,undefined)
})

test('승인 대기와 승인 지연을 분리하고 결정된 요청은 제외',()=>{
  const flow=example()
  flow.progress=record()
  const q=progressModel(flow)
  assert.equal(q.late.length,0)
  assert.equal(q.pending.length,2)
  assert.equal(q.pending[0].text,'승인 대기 6일')
  flow.progress.approval_days=4
  const current=progressModel(flow)
  assert.equal(current.pending[1].text,'승인 오늘까지')
  assert.equal(current.late[0].text,'승인 2일 지연')
  const doc=flow.docs.find(d=>d.id===current.late[0].id)
  for (const status of ['거절','승인·반영','반영 확인 필요','반영 실패']) {
    doc.status=status
    assert.equal(progressModel(flow).late.length,0)
  }
})

test('동일 번호라도 문서 종류·배정 단위로 구분하고 2D·3D의 기한이 일치',()=>{
  const flow=example(), d=flow.docs.find(d=>d.kind==='customer_claim')
  const task={kind:d.kind,number:d.number,handoff:true,from_team:'영업',to_team:'품질',due:'2026-12-20'}
  flow.progress=record({tasks:[task,{...task,due:null},{...task,kind:'delivery'},{...task,number:'미열람'}]})
  const q=progressModel(flow)
  assert.equal(q.late.length,1)
  assert.equal(q.late[0].route,'영업 → 품질')
  assert.equal(q.late[0].dept,'품질')
  assert.equal(q.byStage.get(d.stage).id,d.id)
  assert.equal(q.byDoc.get(d.id).text,'인계 2일 지연')
  const model=buildSpace(flow,q)
  assert.equal(model.byId.get(d.id).late,true)
  assert.equal(summarizeSpace(model).areas.find(a=>a.key==='service').overdue,1)
  assert.ok(!JSON.stringify(q.events).includes('미열람'))
  assert.equal(q.events.filter(e=>e.type==='인계').length,2)
})

test('부서 연결과 조회 제한만으로 지연을 만들지 않고 품번 배정은 ECN과 구분',()=>{
  const flow=example()
  flow.progress=record({limited:true,tasks:[]})
  assert.equal(progressModel(flow).late.length,0)
  const drawing=flow.docs.find(d=>d.kind==='drawing')
  drawing.item_code='JM'
  flow.progress.tasks=[{kind:'item',number:'JM',handoff:false,to_team:'생산',due:'2026-12-20'}]
  const q=progressModel(flow)
  assert.equal(q.late[0].type,'배정')
  assert.equal(q.late[0].label,'품번')
  assert.equal(q.late[0].id,drawing.id)
})

test('분기·역참조가 있어도 약한 연결이나 품번만으로 인계 경로를 이어 붙이지 않음',()=>{
  const docs=['a','b','c','d','e','f'].map(id=>({id}))
  const edge=(source,target,via='link',strength='strong')=>({source,target,via,strength})
  const flow={docs,links:[edge('a','b'),edge('b','c','serial'),edge('b','d'),edge('c','a'),edge('c','e','item'),edge('d','f','text','weak')]}
  const path=documentTrail(flow,'b')
  assert.ok(path.some(d=>d.id==='b'))
  assert.equal(new Set(path).size,path.length)
  assert.ok(path.every(d=>!['e','f'].includes(d.id)))
  assert.ok(path.every((d,i)=>i===0 || flow.links.some(e=>e.source===path[i-1].id && e.target===d.id)))
})
