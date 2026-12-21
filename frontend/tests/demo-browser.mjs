// 로컬 시연 서버에서만 실행한다. 허용한 두 읽기 요청 외에는 POST도 차단한다.
import { chromium } from 'playwright-core'
import { fileURLToPath } from 'node:url'
import assert from 'node:assert/strict'

const site = 'http://localhost:5173'
const api = 'http://localhost:8001'
const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 1366, height: 850 } })
  page.setDefaultTimeout(15000)
  const errors = []
  const button = name => page.getByRole('button', { name, exact: true })
  const goto = route => page.goto(site + '/#/' + route)
  page.on('pageerror', error => errors.push(error.message))
  await page.route('**/*', route => {
    const r = route.request()
    const url = new URL(r.url())
    const local = [site, api].includes(url.origin)
    if (local && ['GET', 'HEAD', 'OPTIONS'].includes(r.method())) return route.continue()
    if (url.origin === api && r.method() === 'POST' && ['/agent/compare', '/agent/chat'].includes(url.pathname)) {
      return route.continue()
    }
    errors.push(r.method() + ' ' + url.pathname)
    return route.abort()
  })
  assert.equal((await (await page.request.get(api + '/auth/mode')).json()).environment, 'demo')
  async function search(query, kind) {
    await goto('home')
    await page.locator('.home-lookup summary').click()
    await page.getByLabel('통합 검색', { exact: true }).fill(query)
    await button('검색').click()
    const hit = page.locator('.origin-result').filter({ has: page.getByText(kind, { exact: true }) }).first()
    await hit.getByText('LOT 역추적').click()
    await hit.locator('.origin-path').first().waitFor()
    return hit
  }

  const serial = await search('RA6-26-0278', '제품')
  assert.match(await serial.innerText(), /JM3-2428-4/)
  await serial.getByText('2D 경로').click()
  await page.locator('.trace-pin').waitFor()
  await button('원본 보기').click()
  await page.frameLocator('.original-surface iframe').locator('body').filter({ hasText: 'MAT-STE-2026-00007' }).waitFor()
  const customer = await search('세종오토부품', '고객')
  await customer.getByText('3D 경로').first().click()
  await page.locator('.space-pin').filter({ hasText: '0278' }).waitFor()
  assert.match(await page.locator('#flow-inspector').innerText(), /MAT-DN-2026-00001/)
  console.log('시리얼 → 2D 원본, 고객 → 3D 출하 전표 확인')

  await goto('compare')
  for (const [file, expected] of [['demo-order-difference.csv', '불일치'], ['demo-receipt-match.csv', '일치']]) {
    await page.locator('.compare-body input[type=file]').setInputFiles(
      fileURLToPath(new URL('../../docs/p2-examples/' + file, import.meta.url)))
    await button('ERP와 대조').click()
    await page.locator('.compare-heading').getByText(expected, { exact: true }).waitFor()
    assert.equal(await page.locator('.compare-check').count(), expected === '불일치' ? 2 : 9)
    if (expected === '불일치') {
      const table = await page.locator('.compare-grid').innerText()
      for (const value of ['29 Nos', '30 Nos', '11,948,000 KRW', '12,360,000 KRW']) assert.ok(table.includes(value))
    }
    await page.getByText('원문 근거 · 6행').first().click()
    const quote = page.locator('.compare-check details[open] blockquote')
    await quote.waitFor()
    assert.ok((await quote.innerText()).includes(expected === '불일치' ? '11948000' : '24720000'))
  }
  await button('LOT 역추적').click()
  await page.getByText('2D 경로').first().click()
  await page.locator('.trace-pin').waitFor()
  assert.match(page.url(), /lot=R-2411-07/)
  console.log('발주서 차이 2건, 거래명세서 일치, 원문 근거와 LOT 이동 확인')

  await goto('chat')
  await button('업무 안내').click()
  await page.locator('.chat-prompts button').filter({ hasText: '발주와 입고' }).click()
  await page.locator('.chat-guide').waitFor()
  assert.equal(await page.locator('.chat-guide a').count(), 2)
  await page.setViewportSize({ width: 390, height: 844 })
  const second = await search('RA6-26-0279', '제품')
  assert.match(await second.innerText(), /직접 출하 기록 미확인/)
  assert.equal(await page.evaluate(() => document.body.scrollWidth - innerWidth), 0)
  console.log('업무 안내 출처, 모바일 미출하 제품 확인')
  const validation = await (await page.request.get(api + '/eval/validation')).json()
  if (validation) {
    const total = validation.groups.reduce((n, group) => n + group.total, 0)
    await goto('accuracy')
    const panel = page.locator('.validation-report')
    await panel.getByText('전체 회귀 검증 · 가상 성적서 ' + total + '건').waitFor()
    assert.equal(await panel.locator('tbody tr').count(), validation.groups.length)
    assert.equal(await panel.locator('.validation-table').evaluate(el => el.scrollWidth - el.clientWidth), 0)
    console.log('모바일 회귀 검증 표 확인')
  }
  assert.deepEqual(errors, [])
} finally {
  await browser.close()
}
