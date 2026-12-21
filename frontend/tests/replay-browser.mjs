// A clean browser should be able to explore both LOTs without any ERP or model server.
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { createServer } from 'vite'

const server = await createServer({ mode: 'replay', server: { host: '127.0.0.1', port: 0 } })
let browser
try {
  await server.listen()
  const base = 'http://127.0.0.1:' + server.httpServer.address().port
  browser = await chromium.launch({channel: 'chrome'})
  const p = await browser.newPage()
  p.setDefaultTimeout(12000)
  const errors = []
  p.on('pageerror', e => errors.push(e.message))
  await p.route('**/*', route => {
    const req = route.request()
    if (new URL(req.url()).origin === base && req.method() === 'GET') return route.continue()
    errors.push(req.url())
    return route.abort()
  })
  // Even a previous preference for live mode should not start a live request.
  await p.addInitScript(() => localStorage.setItem('replay', 'off'))
  await p.goto(base)
  await p.locator('.replay-bar').waitFor()
  await p.getByRole('link', {name: '부서별 흐름도', exact: true}).click()
  const button = name => p.getByRole('button', {name, exact:true})
  await button('구매 부서 상세').click()
  assert.match(await p.locator('.dm-brief').innerText(), /발주서 누락/)
  await button('부서 선택 해제').click()
  await p.getByLabel('시연 예시 선택').selectOption('R-2412-03')
  await p.locator('.dm-details .dm-pair').filter({hasText:'설계'}).filter({hasText:'생산'}).first().click()
  await p.locator('.dm-details').getByText(/ECN-2612-007/).first().waitFor()
  await button('3D 보기').click()
  await p.getByRole('group', {name:'3D 업무 흐름', exact:true}).waitFor()
  assert.deepEqual(errors, [])
  console.log('저장본 2개 LOT와 부서별 설명, 3D 전환 확인. 외부 요청 없음.')
} finally {
  await browser?.close()
  await server.close()
}
