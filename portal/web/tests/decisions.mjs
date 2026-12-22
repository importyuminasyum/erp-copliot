import { chromium } from 'playwright-core'
import { strict as assert } from 'node:assert'

const base=process.env.TEST_BASE
assert.ok(/^http:\/\/localhost:\d+$/.test(base))
const browser=await chromium.launch({channel:'chrome',headless:true})
const page=await browser.newPage()
page.setDefaultTimeout(8500)
const problems=[]
page.on('pageerror',e=>problems.push(e.message))
const button=(name)=>page.getByRole('button',{name,exact:true})
async function login(name) {
  await page.getByLabel('아이디').fill(name)
  await page.getByLabel('비밀번호').fill(process.env.TEST_PASSWORD)
  await button('로그인').click()
  await button('로그아웃').waitFor()
}
async function logout(){
  await button('로그아웃').click()
  await button('로그인').waitFor()
}
try {
  await page.goto(base+'/agent')
  await login('author')
  await button('성적서 검사').click()
  await page.locator('input[type=file]').setInputFiles('../../backend/samples/QC-2412-003_재검사_불합격.pdf')
  await button('검사 시작').click()
  await button('변경 요청 미리보기').click()
  await button('다른 승인자에게 변경 요청하기').click()
  await page.getByText(/승인 대기 →/).click()
  await page.getByText(/내 요청/).waitFor()
  assert.equal(await button('승인 검토').count(),0)
  await logout()
  await page.goto(base+'/changes')
  await login('approver')
  await button('승인 검토').click()
  assert(await button('승인하고 ERP 반영').isDisabled())
  await page.getByLabel('처리 사유').fill('재검사 성적서와 LOT 일치')
  await button('승인하고 ERP 반영').click()
  await button('반영 내역 재확인').click()
  await page.getByLabel('처리 사유').fill('누락된 코멘트 확인')
  await button('ERP 확인 후 누락 기록만 반영').click()
  await page.getByRole('status').filter({hasText:'반영 완료'}).waitFor()
  await page.getByRole('navigation').getByText('운영 및 감사').click()
  await page.getByText('ERP 재확인 결과',{exact:true}).waitFor()
  await logout()
  assert.deepEqual(problems,[])
  console.log('2-account approval, interrupted write and recovery OK')
}catch(e){console.error((await page.locator('body').innerText()).slice(-400),problems);throw e}
finally{await browser.close()}
