import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'
const browser = await chromium.launch({channel:'chrome'})
try {
 const p = await browser.newPage({viewport:{width:1440,height:930}})
 p.setDefaultTimeout(10000)
 const issues=[]
 p.on('pageerror',e=>issues.push(e.message))
 p.on('request',r=>{if(!['GET','OPTIONS','HEAD'].includes(r.method()) && !r.url().endsWith('/agent/chat')) issues.push(r.url())})
 const button=name=>p.getByRole('button',{name,exact:true})
 await p.goto('http://localhost:5173/#/flow?lot=R-2412-03&view=engineering')
 await p.locator('.eng-status').waitFor()
 assert.match(await p.locator('.eng-status').innerText(),/배포 이력 미연결/)
 const snap=async k=>{if(process.argv[2])await p.screenshot({path:process.argv[2]+'/'+k+'.png'})}
 await snap('engineering')
 await p.locator('.eng-doc').filter({hasText:'ECN-2612-007'}).click()
 await button('원본 보기').click()
 await p.waitForFunction(()=>document.querySelector('canvas')?.width>100)
 await snap('engineering-pdf')
 await button('RA-6').click()
 assert.equal(await p.locator('canvas').count(),0)
 assert.doesNotMatch(await p.locator('.eng-layout').innerText(),/ECN-2612-007/)
 await p.getByLabel('품번과 변경 번호 검색').fill('ECN-2611-004')
 assert.match(await p.locator('.eng-status').innerText(),/JM-3/)
 await p.locator('.eng-doc').filter({hasText:'MFG-WO-2026-00003'}).click()
 await button('원본 보기').click()
 await p.locator('iframe').first().waitFor()
 await button('부서별 흐름도').click()
 await p.locator('.dm-map').waitFor()
 await button('단계별 문서표').click()
 const select=p.getByLabel('부서 선택',{exact:true})
 assert.equal(await select.locator('option').count(),9)
 for(const d of ['생산','영업','서비스','구매','자재','설계']) {
    await select.selectOption({label:d})
    assert.equal(await p.locator('.fl-grid .fl-dept').count(),1)
 }
 await button('품번·설계 변경').click()
 for(const width of [1024,390,320]){
   await p.setViewportSize({width,height:850})
   await p.waitForTimeout(180)
   assert.equal(await p.evaluate(()=>document.body.scrollWidth-innerWidth),0)
 }
 await p.setViewportSize({width:1366,height:860})
 await p.goto('http://localhost:5173/#/chat?lot=R-2412-03')
 await button('ERP 조회').click()
 await p.locator('.chat-prompts button').filter({hasText:'설계 변경'}).first().click()
 await p.locator('.chat-a').filter({hasText:'ECN-2612-007'}).waitFor()
 await p.getByText('품번·설계 변경 보기 →').last().click()
 await p.locator('.eng-status').waitFor()
 assert.deepEqual(issues,[])
 console.log('품번, ECN 원본, 작업지시, 부서 필터, 모바일과 읽기 전용 확인')
} finally {await browser.close()}
