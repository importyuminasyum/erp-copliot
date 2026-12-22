// Only run in a clean, disposable showcase portal. These tests create internal requests.
import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'

const base='http://127.0.0.1:18350'
assert.equal(process.env.DISPOSABLE_HANDOFF_TEST,'1','Use an isolated, temporary portal database.')
const mode=await fetch(base+'/api/session/').then(r=>r.json())
assert(mode.mode==='showcase'&&!mode.nist_only)
const b=await chromium.launch({channel:'chrome',headless:true})
const context=await b.newContext({viewport:{width:1480,height:1040}})
const p=await context.newPage()
p.setDefaultTimeout(12000)
const errors=[]
p.on('pageerror',e=>errors.push(e.message))
const btn=name=>p.getByRole('button',{name,exact:true})
const nav=name=>p.getByRole('navigation').getByText(name,{exact:true}).click()
const queue=p.locator('.handoff-queue')
const trail=p.locator('.impact .trail')
const home=p.locator('.handoff-brief')
const shot=async name=>{
  if(process.env.CAPTURE)await p.screenshot({path:process.env.CAPTURE+'/'+name+'.png'})
}
async function login(role){
  await p.getByRole('button',{name:role}).click()
  await p.locator('.feature').waitFor()
}
const impact=p.locator('.drawing-impact')
const run='SIM-JM-02'
async function handoff(name){
  await impact.getByRole('button',{name:new RegExp(name+' →')}).click()
  await impact.locator('textarea').fill('시연 '+name+' 확인')
  await btn('요청 생성 및 인계').click()
  await impact.getByText(/부서에 인계했습니다/).waitFor()
}
async function open(name){
  await home.locator('a.task').filter({hasText:run}).filter({hasText:name}).first().click()
  await queue.locator('article').waitFor()
  assert.match(await queue.innerText(),/도면 미적용 근거/)
  assert.doesNotMatch(await queue.innerText(),/NIST 실측|한강정밀기계|세종오토부품/)
}
try{
  await p.goto(base+'/home')
  await login(/구매 담당자/)
  await nav('AI 에이전트')
  await p.getByLabel('에이전트 질문').fill('JM-3 최신 도면 적용 여부')
  await btn('보내기').click()
  await p.locator('button.apply-line.miss').click()
  await impact.getByText(/완제품과 출하 고객은 미확인/).waitFor()
  assert.doesNotMatch(await impact.innerText(),/RA6-26-/)
  await handoff('재검사 요청')
  await shot('drawing-handoff-agent')
  await p.getByText('2D 출도·적용 경로 →').click()
  await p.locator('.runs .miss').click()
  await impact.locator('[data-kind=reinspect][data-status=pending]').waitFor()
  await handoff('출하 보류 요청')
  await btn('3D 보기').click()
  await impact.locator('[data-kind=hold][data-status=pending]').waitFor()
  await shot('drawing-handoff-trail')
  await btn('로그아웃').click()
  await login(/품질 승인자/)
  for(const name of ['재검사 요청','출하 보류 요청']){
    await open(name)
    await btn('인계 승인').click()
    await p.getByLabel('처리 사유').fill('도면 미적용 범위 검토')
    await btn('인계 승인 확정').click()
    await queue.getByText(/승인 · 인계 확인 대기 · ERP 미반영/).waitFor()
    await nav('내 업무')
  }
  await btn('로그아웃').click()
  for(const [role,name] of [[/영업 담당자/,'출하 보류 요청'],[/품질 등록자/,'재검사 요청']]){
    await login(role)
    await open(name)
    await btn('인계 접수').click()
    await btn('인계 접수 확정').click()
    await queue.getByText(/인계 확인 완료 · ERP 미반영/).waitFor()
    await btn('로그아웃').click()
  }
  await login(/품질 승인자/)
  await p.goto(base+'/flow?productSearch=JM-3&release=1&impact=1&run=SIM-JM-02')
  await impact.locator('[data-kind=hold][data-status=received]').waitFor()
  assert.equal(await impact.locator('[data-status=received]').count(),2)
  await p.setViewportSize({width:390,height:850})
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
  await impact.locator('.trail').scrollIntoViewIfNeeded()
  await shot('drawing-handoff-mobile')
  await btn('로그아웃').click()
  assert.deepEqual(errors,[])
  console.log('Drawing handoff PASS: role-scoped chat, 2D/3D, approval and both receipts')
}catch(e){
  console.error(errors,(await p.locator('body').innerText()).slice(-680))
  await shot('drawing-handoff-error')
  throw e
}finally{await b.close()}
