// Only run in a clean, disposable showcase portal. These tests create internal requests.
import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'

const base='http://127.0.0.1:18350'
assert.equal(process.env.DISPOSABLE_HANDOFF_TEST,'1','Use an isolated, temporary portal database.')
const mode=await fetch(base+'/api/session/').then(r=>r.json())
assert(mode.mode==='showcase'&&!mode.nist_only)
const b=await chromium.launch({channel:'chrome',headless:true})
const p=await b.newPage({viewport:{width:1480,height:1040}})
p.setDefaultTimeout(12000)
const errors=[]
p.on('pageerror',e=>errors.push(e.message))
const btn=name=>p.getByRole('button',{name,exact:true})
const nav=name=>p.getByRole('navigation').getByText(name,{exact:true}).click()
const queue=p.locator('.handoff-queue')
const home=p.locator('.handoff-brief')
const shot=async name=>{
  if(process.env.CAPTURE)await p.screenshot({path:process.env.CAPTURE+'/'+name+'.png'})
}
async function login(role){
  await p.getByRole('button',{name:role}).click()
  await p.locator('.feature').waitFor()
}
async function open(item){
  await home.locator('a.task').filter({hasText:item}).click()
  await queue.locator('article').waitFor()
}
try{
  await p.goto(base+'/home')
  await login(/품질 등록자/)
  await nav('AI 에이전트')
  await p.getByRole('link',{name:/불합격 항목 선택 후/}).click()
  await p.getByRole('link',{name:'Cone Angle 3',exact:true}).first().click()
  await btn('재검사 요청 → 품질').click()
  await p.getByLabel('인계 내용').fill('같은 조건에서 재검사 바랍니다.')
  await btn('3D 보기').click()
  await p.locator('.impact .world').waitFor()
  assert.equal(await p.getByLabel('인계 내용').inputValue(),'같은 조건에서 재검사 바랍니다.')
  await shot('handoff-draft')
  await btn('요청 생성 및 인계').click()
  await p.getByText(/재검사 요청을 품질 부서에 인계/).waitFor()
  await btn('출하 보류 요청 → 영업').click()
  await btn('요청 생성 및 인계').click()
  await p.getByText(/출하 보류 요청을 영업 부서에 인계/).waitFor()
  await p.reload()
  await p.getByRole('link',{name:/출하 보류 요청 · 승인 대기/}).click()
  await btn('요청 취소').waitFor()
  assert.equal(await btn('인계 승인').count(),0)
  await btn('로그아웃').click()
  await login(/영업 담당자/)
  await open('출하 보류 요청')
  assert.equal(await btn('인계 접수').count(),0)
  assert.equal(await btn('인계 승인').count(),0)
  await btn('로그아웃').click()
  await login(/품질 승인자/)
  await home.locator('a.task').first().waitFor()
  assert.equal(await home.locator('a.task').count(),2)
  await shot('handoff-inbox')
  for(const name of ['재검사 요청','출하 보류 요청']){
    await open(name)
    assert.match(await queue.innerText(),/0.047/)
    assert.match(await queue.innerText(),/DN-SIM-001/)
    await btn('인계 승인').click()
    await p.getByLabel('처리 사유').fill('실측과 가상 출하 근거 검토 완료')
    if(name.startsWith('출하'))await shot('handoff-approve')
    await btn('인계 승인 확정').click()
    await queue.getByText(/승인 · 인계 확인 대기 · ERP 미반영/).waitFor()
    await nav('내 업무')
  }
  await btn('로그아웃').click()
  for(const [role,name] of [[/영업 담당자/,'출하 보류 요청'],[/품질 등록자/,'재검사 요청']]){
    await login(role)
    await open(name)
    await p.setViewportSize({width:390,height:850})
    await btn('인계 접수').click()
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
    await btn('인계 접수 확정').click()
    await queue.getByText(/인계 확인 완료 · ERP 미반영/).waitFor()
    await p.setViewportSize({width:1480,height:1040})
    await btn('로그아웃').click()
  }
  await login(/생산 책임자/)
  const audit=await p.request.get(base+'/api/audit/?days=all&action='+encodeURIComponent('담당 부서 인계 확인'))
  assert(audit.ok())
  assert.match(await audit.text(),/시연 인계/)
  await btn('로그아웃').click()
  assert.deepEqual(errors,[])
  console.log('Handoffs PASS: pending, approval, 2 departments, receipt, mobile, audit')
}catch(e){
  console.error(errors,(await p.locator('body').innerText()).slice(0,800))
  await shot('handoff-error')
  throw e
}finally{await b.close()}
