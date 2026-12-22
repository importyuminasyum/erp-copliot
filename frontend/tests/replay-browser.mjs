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
  const originals = new Set()
  p.on('pageerror', e => errors.push(e.message))
  await p.route('**/*', route => {
    const req = route.request()
    const url = new URL(req.url())
    const file = decodeURIComponent(url.pathname)
    const local = url.origin === base && req.method() === 'GET'
    if (local && file.startsWith('/demo/')) {
      originals.add(file)
      return route.continue()
    }
    if (local && !['fetch', 'xhr'].includes(req.resourceType())) return route.continue()
    errors.push(req.url())
    return route.abort()
  })
  // Even a previous preference for live mode should not start a live request.
  await p.addInitScript(() => localStorage.setItem('replay', 'off'))
  await p.goto(base)
  await p.locator('.replay-bar').waitFor()
  const button = name => p.getByRole('button', {name, exact:true})
  await p.getByRole('link', {name: '2D 흐름도 열기', exact: true}).click()
  const progress = p.locator('.doc-progress')
  await progress.waitFor()
  assert.match(await progress.innerText(), /영업 → 서비스 · 인계 2일 지연/)
  await progress.locator('.progress-late').click()
  assert.equal(await progress.locator('.progress-events button').count(),1)
  await progress.locator('.progress-events button').click()
  assert.match(await p.locator('#flow-inspector .progress-evidence').innerText(),/기한 2026-12-20/)
  const statusBefore = await progress.innerText()
  await button('3D 보기').click()
  await p.locator('g[data-block^="customer_claim:"][data-late=true]').waitFor()
  assert.equal(await progress.innerText(), statusBefore)
  await button('한눈에 보기').click()
  await button('상세 정보 닫기').click()
  await progress.locator('.progress-late').click()
  for (const number of ['QC-2411-009', 'QC-2412-003']) {
    await p.locator('#flow-inspector .inspect-all').click()
    await p.locator('#flow-inspector .event-line').filter({hasText: number}).click()
    await button('원본 보기').click()
    await p.locator('.original-surface canvas, .original-view [role=alert]').waitFor()
    assert.equal(await p.locator('.original-view [role=alert]').count(), 0, number)
    await p.waitForFunction(() => {
      const canvas = document.querySelector('.original-surface canvas')
      if (!canvas || canvas.width < 500) return false
      // Check for printed ink, not just a newly allocated or blank canvas.
      const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data
      for (let i = 0; i < pixels.length; i += 16) {
        if (pixels[i + 3] && pixels[i] < 180) return true
      }
      return false
    })
    await button('상세 정보 닫기').click()
  }
  await button('업무 홈').click()
  await p.getByRole('link', {name: '부서별 흐름도', exact: true}).click()
  await button('구매 부서 상세').click()
  assert.match(await p.locator('.dm-brief').innerText(), /발주서 누락/)
  await button('부서 선택 해제').click()
  await p.getByLabel('시연 예시 선택').selectOption('R-2412-03')
  await progress.getByText('설계 → 생산 · 인계 1일 지연',{exact:true}).waitFor()
  assert.equal(await p.locator('[data-department="생산"] .dm-late').count(),1)
  await p.locator('.dm-details .dm-pair').filter({hasText:'설계'}).filter({hasText:'생산'}).first().click()
  await p.locator('.dm-details').getByText(/ECN-2612-007/).first().waitFor()
  await button('3D 보기').click()
  await p.getByRole('group', {name:'3D 업무 흐름', exact:true}).waitFor()
  await button('한눈에 보기').click()
  await p.locator('#flow-inspector .inspect-all').click()
  await p.locator('#flow-inspector .event-line').filter({hasText:'QC-2412-011'}).click()
  await button('원본 보기').click()
  assert.match(await p.locator('.original-view [role=alert]').innerText(), /저장된 예시에 이 원본이 없습니다/)
  assert.deepEqual(originals, new Set(['/demo/QC-2411-009_합격.pdf', '/demo/QC-2412-003_재검사_불합격.pdf']))
  await p.goto(base + '/#/impact?lot=R-2412-03')
  await p.locator('.react-flow__node').filter({ hasText: 'RA6-26-0301' }).first().waitFor()
  await p.locator('.react-flow__node').filter({ hasText: '한강정밀기계' }).first().waitFor()
  assert.deepEqual(errors, [])
  console.log('저장본 2개 LOT와 원본 PDF 2개, 부서별 설명, 3D 전환 확인. 외부 요청 없음.')
} finally {
  await browser?.close()
  await server.close()
}
