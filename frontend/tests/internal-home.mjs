// npm run build:internal 후 실행. 빌드 결과와 가상 API만 사용한다.
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { fileURLToPath } from 'node:url'

const browser = await chromium.launch({ channel: 'chrome' })
try {
  const p = await browser.newPage({ viewport: { width: 1280, height: 800 } })
  p.setDefaultTimeout(7000)
  const errors = []
  p.on('pageerror', e => errors.push(e.message))
  const user = { name: '테스트 담당자', teams: ['생산'], roles: [], can_approve: false, can_audit: false }
  const site = 'http://localhost:5189'
  await p.route('**/*', route => {
    const req = route.request()
    const url = new URL(req.url())
    const key = req.method() + ' ' + url.pathname
    if (url.origin === site) {
      if (key === 'GET /' || /^GET \/assets\/[\w.-]+$/.test(key)) {
        const path = key === 'GET /' ? '/index.html' : url.pathname
        return route.fulfill({ path: fileURLToPath(new URL('../dist-internal' + path, import.meta.url)) })
      }
      switch (key) {
        case 'GET /api/auth/mode': return route.fulfill({ json: { environment: 'production', mode: 'erpnext' } })
        case 'POST /api/auth/login': return route.fulfill({ json: { token: 'fixture', user } })
        case 'GET /api/agent/status': return route.fulfill({ json: {} })
        case 'GET /api/change-requests':
        case 'GET /api/agent/recent': return route.fulfill({ json: [] })
        case 'GET /api/batches': return route.fulfill({ json: url.searchParams.get('disabled') === 'true'
          ? [] : [{ batch_no: 'TEST-42', item_code: 'IC-1', qty: 3 }] })
      }
    }
    errors.push(key)
    return route.abort()
  })
  await p.goto(site + '/#/home')
  await p.getByLabel('ERPNext 아이디').fill('demo')
  await p.getByLabel('비밀번호').fill('fixture')
  await p.getByRole('button', { name: '로그인' }).click()
  await p.getByText('내 요청 진행 상황').waitFor()
  await p.getByRole('search').waitFor()
  assert.doesNotMatch(await p.locator('body').innerText(), /시연 및 개발 설정|감사 기록|R-2411-07|AI 정확도/)
  for (const width of [320, 390, 1024, 1280]) {
    await p.setViewportSize({ width, height: 800 })
    assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), width)
  }
  await p.locator('.question-sample').click()
  assert.equal(await p.getByLabel('메시지', { exact: true }).inputValue(), '발주서와 입고 전표의 차이는?')
  assert.doesNotMatch(await p.locator('.chat-prompts').innerText(), /이 LOT|출하 추적|재고 조회/)
  await p.getByRole('button', { name: '자재 찾기' }).click()
  await p.locator('.lot-choice').first().click()
  await p.locator('.chat-scope').getByText('LOT TEST-42').waitFor()
  assert.match(await p.locator('.chat-prompts').innerText(), /재고 조회/)
  assert.equal(await p.getByLabel('메시지', { exact: true }).inputValue(), '발주서와 입고 전표의 차이는?')
  await p.getByRole('button', { name: '업무 홈' }).click()
  await p.locator('.current-lot button').click()
  await p.locator('.lot-choice').first().click()
  await p.getByText('LOT TEST-42').waitFor()
  assert.equal(await p.getByRole('link', { name: '3D로 보기' }).getAttribute('href'), '#/flow?lot=TEST-42&view=3d')
  assert.equal(await p.getByRole('link', { name: 'AI에게 질문하기' }).getAttribute('href'), '#/chat?lot=TEST-42')
  assert.deepEqual(errors, [])
  console.log('사내 홈 모의 응답 · 권한별 메뉴, LOT 선택 전후, 질문 초안, 모바일 확인')
} finally {
  await browser.close()
}
