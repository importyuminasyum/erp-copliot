// 시연 환경에서 문서와 연결을 읽고 선택 항목에만 질문한다.
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'

const browser = await chromium.launch({channel:'chrome'})
try {
  const p = await browser.newPage({viewport:{width:1440,height:900}, reducedMotion:'reduce'})
  p.setDefaultTimeout(14000)
  const errors = []
  p.on('pageerror', error => errors.push(error.message))
  await p.route('**/*', route => {
    const r = route.request(), url = new URL(r.url())
    if (['localhost','127.0.0.1'].includes(url.hostname) && (['GET','HEAD','OPTIONS'].includes(r.method()) ||
      (r.method()==='POST' && url.pathname==='/agent/chat'))) return route.continue()
    errors.push(r.url())
    return route.abort()
  })
  const button = name => p.getByRole('button',{name,exact:true})
  const screen = p.locator('#flow-inspector')
  const sheet = p.locator('.dm-details')
  const brief = sheet.locator('.dm-brief')
  const map = p.locator('.dm-chart')
  const wire = name => map.locator('[data-handoff="'+name+'"]')
  async function clickWire(name) {
    // 수평선은 SVG 경계 상자의 높이가 0이므로 실제 선의 중점을 눌러 검증한다.
    const {x,y} = await wire(name).locator('.dm-hit').evaluate(el => {
      const point = el.getPointAtLength(el.getTotalLength()/2).matrixTransform(el.getScreenCTM())
      return {x:point.x, y:point.y}
    })
    await p.mouse.click(x,y)
  }
  const snap = async name => {
    if (!process.argv[2]) return
    await p.mouse.move(1,1)
    await p.screenshot({path:process.argv[2]+'/ERP-Copilot-P1-'+name+'.png'})
  }
  await p.goto('http://localhost:5173/#/home?lot=R-2412-03')
  await p.getByRole('link',{name:'부서별 흐름도'}).click()
  await map.waitFor()
  await p.waitForURL(/view=departments/)
  for(const dept of ['설계','생산','구매','품질','영업']) await button(dept+' 부서 상세').waitFor()
  await snap('departments')
  assert.equal(await wire('품질→생산').count(),0)
  assert.match(await wire('영업→설계').getAttribute('class'),/weak/)
  await clickWire('설계→생산')
  await sheet.getByText('설계 → 생산',{exact:true}).waitFor()
  assert.match(await sheet.innerText(),/실제 적용 여부/)
  await brief.getByText(/다음 할 일/).waitFor()
  assert.match(await brief.innerText(),/설계 변경 통지/)
  await snap('design')
  await sheet.locator('.dm-jump').filter({hasText:'ECN-2612-007'}).click()
  await button('원본 보기').click()
  await p.waitForFunction(()=>document.querySelector('canvas')?.width>100)
  await button('상세 정보 닫기').click()
  await button('부서 선택 해제').click()
  await button('생산 부서 상세').click()
  assert.match(await screen.innerText(),/이전 부서/)
  assert.match(await screen.innerText(),/다음 부서/)
  await button('부서 선택 해제').click()
  await clickWire('구매→자재')
  assert.match(await sheet.innerText(),/PUR-ORD-2026-00001/)
  assert.match(await sheet.innerText(),/MAT-PRE-2026-00023/)
  await button('부서 선택 해제').click()
  await p.getByLabel('시연 예시 선택').selectOption('R-2411-07')
  await map.locator('.dm-gap').first().waitFor()
  assert.equal(await wire('구매→자재').count(),0)
  await button('구매 부서 상세').click()
  assert.match(await sheet.innerText(),/발주서 누락/)
  await brief.getByText(/입고 전표에서 발주 번호/).waitFor()
  assert.doesNotMatch(await brief.innerText(),/수주 누락|작업 지시 누락/)
  await brief.getByText('근거 문서 보기').click()
  assert.ok(await brief.locator('button').count() >= 2)
  await snap('gaps')
  await button('부서 선택 해제').click()
  await map.locator('.dm-kind').filter({hasText:'재검사 성적서'}).click()
  await button('✦ 이 문서 질문하기').click()
  await button('문서 요약').click()
  await p.locator('.ask-log article').filter({hasText:'불합격'}).waitFor()
  await p.locator('.answer-strip').waitFor()
  await button('3D 보기').click()
  await p.getByRole('group',{name:'3D 업무 흐름',exact:true}).waitFor()
  await button('부서별 흐름도').click()
  await p.locator('.answer-strip').waitFor()
  await button('상세 정보 닫기').click()
  for(const width of [1280,1024,768,390,320]) {
    await p.setViewportSize({width,height:844})
    await p.waitForTimeout(150)
    assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0)
    if (width<=390) {
      await p.locator('.dm-mobile .dm-pair').filter({hasText:'생산 실적 → 출하'}).click()
      assert.match(await screen.innerText(),/MAT-DN-2026-00001/)
      await button('부서 선택 해제').click()
    }
  }
  await p.setViewportSize({width:1440,height:900})
  await p.route('**/agent/chat', route => route.fulfill({status:503}))
  await button('영업 부서 상세').click()
  await brief.getByRole('alert').waitFor()
  await p.unroute('**/agent/chat')
  await button('다시 시도').click()
  await brief.getByText(/다음 할 일/).waitFor()
  assert.doesNotMatch(await brief.innerText(),/발주서 누락/)
  assert.deepEqual(errors,[])
  console.log('부서 간 연결, ECN 원본, 누락, AI 근거, 3D 전환 및 모바일 확인')
} finally { await browser.close() }
