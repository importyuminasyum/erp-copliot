// 모의 API 이외의 호출은 막는다. 복구 화면을 확인할 때도 실제 ERP에는 쓰지 않는다.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { chromium } from 'playwright-core'
import { createServer } from 'vite'

const fixture = name => JSON.parse(readFileSync(new URL('../src/mock/' + name + '.json', import.meta.url), 'utf8'))
const seed = fixture('demo_replay').runs[1].change_request
const flow = fixture('flow_R-2411-07')
flow.progress = {scope:'documents',today:'2026-12-22',approval_days:4,tasks:[]}
const empty = {items:[], more:false, limited:false, error:false}
const when = '2026-12-01T02:00:00Z'
const results = seed.actions.map(({label}, i) => ({ action: label, ok: i === 0, detail: i ? '기록 미확인' : '중지 확인' }))
const recovery = { ...seed, id: 120, status: '부분 반영', decided_by: '검토자', decided_at: when, erp_result: results }
const rows = [recovery, ...Array.from({length: 110}, (_, i) => ({...seed, id: 119 - i})),
  { ...seed, id: 2, status: '승인·반영', title: '과거 요청', erp_result: results.slice(0, 1) }]
const audit = [
  { id: 4, at: when, actor: '검토자', action: 'ERP 부분 반영', target: seed.target, detail: {change_request_id: 120, results} },
  { id: 1, at: when, actor: '요청자', action: '원본 등록', target: seed.run_id, detail: {} },
]

process.env.VITE_API_URL = '/fixture'
const server = await createServer({mode: 'development', server: {host: '127.0.0.1', port: 0}})
let browser
try {
  await server.listen()
  const base = 'http://127.0.0.1:' + server.httpServer.address().port
  browser = await chromium.launch({channel: 'chrome'})
  const p = await browser.newPage({viewport: {width: 1366, height: 860}})
  p.setDefaultTimeout(7000)
  const errors = []
  const seen = new Set()
  let allowed = false
  p.on('pageerror', e => errors.push(e.message))
  await p.route('**/*', route => {
    const req = route.request()
    const {origin, pathname, searchParams: params} = new URL(req.url())
    const send = (json, status = 200) => route.fulfill({json, status})
    if (origin === base && req.method() === 'POST' && pathname === '/fixture/agent/chat') {
      const {lot, question} = req.postDataJSON()
      assert.equal(lot, 'R-2412-03')
      assert.match(question, /이 LOT의 승인 대기/)
      const response = {lot, page:'requests', source:'변경 요청 DB', text:'R-2412-03 승인 대기 요청은 0건입니다.'}
      return route.fulfill({contentType:'application/x-ndjson',body:JSON.stringify(response)+'\n{"done":true}\n'})
    }
    if (origin === base && req.method() === 'GET') {
      if (!pathname.startsWith('/fixture/') && !['fetch', 'xhr'].includes(req.resourceType())) return route.continue()
      seen.add(pathname + '?' + params)
      switch (pathname) {
        case '/fixture/auth/mode': return send({mode:'off', roles:[], environment:'demo'})
        case '/fixture/agent/status': return send({})
        case '/fixture/home/inbox': return send({scope:'shared', sections:{assignments:empty, pending:empty}})
        case '/fixture/batches': return send([])
        case '/fixture/batches/R-2411-07': return send({batch_no:flow.lot, item_code:'RD-80', qty:54, disabled:false})
        case '/fixture/batches/R-2411-07/flow': return allowed ? send(flow) : send({}, 403)
        case '/fixture/batches/R-2411-07/impact': return send({}, 404)
        case '/fixture/boms/RA-6': return send({}, 502)
        case '/fixture/eval/validation': return send({groups:[{llm:1,total:1}]})
        case '/fixture/audit-logs': return send(params.get('request_id') === '120' ? audit : [])
        case '/fixture/change-requests/summary': return send({pending:110, recovery:1, applied:1})
        case '/fixture/change-requests/2': return send(rows.at(-1))
        case '/fixture/change-requests/3': return send({}, 404)
        case '/fixture/change-requests': {
          const term = params.get('q')
          const kind = params.get('filter')
          const target = params.get('target')
          const start = Number(params.get('offset') ?? 0)
          const filtered = rows.filter(row => (!target || row.target === target) && (!term || term === '#' + row.id) &&
            (!kind || row.status === {pending:'대기', recovery:'부분 반영', applied:'승인·반영'}[kind]))
          return send(filtered.slice(start, start + Number(params.get('limit') ?? 100)))
        }
      }
    }
    errors.push(req.method() + ' ' + req.url())
    return route.abort()
  })
  const goto = route => p.goto(base + '/#/' + route)
  const button = name => p.getByRole('button', {name, exact: true})
  const checkWidth = async () => {
    for (const width of [320, 390, 1366]) {
      await p.setViewportSize({width, height:860})
      assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), width, p.url() + ' at ' + width)
    }
  }
  await goto('home')
  await p.getByText('ERP 반영 재확인 1건').waitFor()
  await p.locator('.dash-grid').getByText('110건', {exact:true}).waitFor()
  await p.locator('.recovery-notice a').click()
  await button('ERP 확인 후 누락 기록만 반영').waitFor()
  assert.equal(await button('승인하고 ERP 반영').count(), 0)
  await checkWidth()
  await p.getByRole('link', {name: /요청 #120 감사 기록/}).click()
  await p.locator('.audit-context').waitFor()
  assert.match(await p.locator('.audit-line').first().innerText(), /원본 등록/)
  const ledger = await p.locator('.audit-ledger').innerText()
  assert.match(ledger, /기록 미확인/)
  assert.doesNotMatch(ledger, /\[object Object\]/)
  await checkWidth()
  await p.getByRole('link', {name:'전체 기록', exact:true}).click()
  await p.getByLabel('감사 기록 검색').fill('#120')
  await button('요청 #120 이력 보기').click()
  await p.locator('.audit-context').waitFor()
  await goto('requests?id=2')
  await p.locator('.req-item.on').filter({hasText:'과거 요청'}).waitFor()
  const last = p.locator('.req-item').last()
  await last.click()
  assert.ok(await p.locator('.cr-head').evaluate(el => el.getBoundingClientRect().top >= 0))
  await button('다음 50건').click()
  await p.locator('.req-item.on').filter({hasText:'#70 '}).waitFor()
  await p.getByLabel('변경 요청 검색').fill('#10')
  await p.locator('.req-item.on').filter({hasText:'#10 '}).waitFor()
  assert.equal(await p.locator('.req-item').count(), 1)
  await button('#119 확인').click()
  await p.locator('.req-item.on').filter({hasText:'#119 '}).waitFor()
  await goto('requests?id=3')
  await p.getByText(/요청 #3의 내용을 확인할 수 없습니다/).waitFor()
  assert.equal(await p.locator('.cr').count(), 0)
  assert.ok([...seen].some(s => s.includes('target=Batch%2FR-2411-07')))
  await goto('chat?lot=R-2412-03')
  await p.locator('.chat-prompts button').filter({hasText:'이 LOT 승인 대기'}).click()
  await p.getByRole('link', {name:/R-2412-03 승인 대기 보기/}).click()
  await p.getByText('해당 상태의 요청이 없습니다.', {exact:false}).waitFor()
  assert.equal(await p.locator('.req-item').count(), 0)
  await button('전체').click()
  await p.getByText('조회 가능한 변경 요청이 없습니다.', {exact:false}).waitFor()
  await p.getByRole('link', {name:/모든 LOT 보기/}).click()
  await p.locator('.req-item.on').waitFor()
  await goto('flow?lot=R-2411-07')
  await p.locator('.lookup-error').filter({hasText:'조회 권한이 없습니다'}).waitFor()
  assert.equal(await p.locator('.process-title,.badge.live,.replay-bar').count(), 0)
  allowed = true
  await button('다시 조회').click()
  await p.locator('.process-title').waitFor()
  await p.locator('.badge.live:visible').waitFor()
  const progress = p.locator('.doc-progress')
  await progress.locator('.progress-current').filter({hasText:'승인 2일 지연'}).click()
  const detail = p.locator('#flow-inspector .progress-evidence')
  assert.match(await detail.innerText(), /승인 기한 2026-12-20/)
  await button('3D 보기').click()
  await p.locator('g[data-block="change_request:#1"][data-late=true]').waitFor()
  assert.match(await detail.innerText(), /승인 2일 지연/)
  await progress.locator('.progress-late').click()
  assert.equal(await progress.locator('.progress-events button').count(),1)
  await goto('impact?lot=R-2411-07')
  await p.locator('.lookup-error').filter({hasText:'자료를 찾지 못했습니다'}).waitFor()
  assert.equal(await p.locator('.react-flow__node').count(), 0)
  await goto('bom?item=RA-6')
  await p.locator('.lookup-error').filter({hasText:'실시간 자료를 불러오지 못했습니다'}).waitFor()
  await button('저장된 시연으로 전환').click()
  await p.locator('.replay-bar').waitFor()
  assert.deepEqual(errors, [])
  console.log('홈 집계, 반영 재확인, 요청별 이력, 과거 요청, 중복 경고, 조회 실패와 명시적 시연 전환 확인')
} finally {
  await browser?.close()
  await server.close()
}
