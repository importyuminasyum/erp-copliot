import { chromium } from 'playwright-core'
import assert from 'node:assert/strict'
const base='http://127.0.0.1:18350'
const b=await chromium.launch({channel:'chrome',headless:true})
const p=await b.newPage({viewport:{width:1500,height:940}})
const errors=[]
p.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(0,160))})
p.on('pageerror',e=>{console.log(e.message);errors.push(e.message)})
p.setDefaultTimeout(10000)
const btn=name=>p.getByRole('button',{name,exact:true})
const snap=async name=>p.screenshot({path:'../.state/ui/'+name+'.png'})
async function login(rx) {
  await p.getByRole('button',{name:rx}).click()
  await p.locator('.feature').waitFor()
}
try {
  await p.goto(base)
  await login(/품질 승인자/)
  const nav=name=>p.getByRole('navigation').getByText(name,{exact:true}).click()
  await nav('AI 에이전트')
  await btn('성적서 검사').click()
  await p.locator('input[type=file]').setInputFiles('../../backend/samples/QC-2412-003_재검사_불합격.pdf')
  await btn('검사 시작').click()
  await btn('변경 요청 미리보기').click()
  await p.getByText('읽기 전용 · ERP에 반영되지 않습니다.').waitFor()
  assert.match(await p.locator('.answer').innerText(),/LOT R-2411-07/)
  console.log((await p.locator('.answer .tip').innerText()))
  assert.equal(await btn('다른 승인자에게 변경 요청하기').count(),0)
  await nav('변경 요청')
  await p.getByText('표시할 요청이 없습니다.').waitFor()
  assert.deepEqual(errors,[])
  console.log('read-only approval preview OK')
}finally{await b.close()}
