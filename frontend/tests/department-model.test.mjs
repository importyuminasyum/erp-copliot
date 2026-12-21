import test from 'node:test'
import assert from 'node:assert/strict'
import { departmentModel, material } from '../src/departmentModel.ts'

const document = (id,dept,kind=id,count=1) => ({id,dept,kind,count})
const link = (source,target,via='link') => ({source,target,via,strength:via==='text'?'weak':'strong'})
const fixture = {
  docs:[document('ec1','설계','design_change'),document('ec2','설계','design_change'),
    document('make','생산','production',3),document('order','영업'),document('qa','품질'),document('po','구매')],
  links:[link('ec1','make','item'),link('ec2','make','item'),link('order','make'),link('make','order','serial'),
    link('order','make','text'),link('ec1','ec2','text'),link('qa',material,'text'),link('po','qa')],
  actions:[{owner:'자재·품질',what:'확인'}], depts:['설계','생산','구매','품질','영업','자재'],
  missing:[{dept:'생산',label:'작업 지시'}],
}
test('부서와 문서 묶음, 누락, 공동 권장 업무를 따로 집계한다',()=>{
  const {departments}=departmentModel(fixture)
  assert.equal(departments.get('생산').count,3)
  assert.equal(departments.get('설계').groups.get('design_change').length,2)
  assert.deepEqual(departments.get('생산').gaps,fixture.missing)
  assert.equal(departments.get('자재').count,0)
  assert.equal(departments.get('품질').actions.length,1)
  assert.equal(departments.get('자재').actions.length,1)
  assert.equal(departments.get('생산').actions.length,0)
})
test('동일한 부서 간에도 방향과 근거 강도를 구분하고 중복만 제거한다',()=>{
  const {routes,departments}=departmentModel({...fixture,links:[...fixture.links,fixture.links[0]]})
  assert.equal(routes.length,5)
  assert.equal(routes.find(r=>r.from==='설계').links.length,2)
  assert.deepEqual(routes.filter(r=>r.from==='영업').map(r=>r.strength),['strong','weak'])
  assert.equal(routes.find(r=>r.from==='생산').to,'영업')
  assert.equal(departments.get('설계').internal.length,1)
  assert.equal(departments.get('품질').lotLinks.length,1)
  assert.ok(!routes.some(r=>r.from==='품질'&&r.to==='생산'))
})
test('조회 결과에 없는 전표를 부서 연결로 노출하지 않는다',()=>{
  const {routes}=departmentModel({...fixture,docs:fixture.docs.filter(d=>d.id!=='make')})
  assert.deepEqual(routes.map(r=>[r.from,r.to]),[['구매','품질']])
})
test('기본 배치 외 부서와 기존 부서의 실제 연결을 보존한다',()=>{
  const model=departmentModel({...fixture,docs:[...fixture.docs,document('std','생산기술')],links:[link('std','make')]})
  assert.equal(model.routes[0].from,'생산기술')
  assert.equal(model.routes[0].to,'생산')
})
